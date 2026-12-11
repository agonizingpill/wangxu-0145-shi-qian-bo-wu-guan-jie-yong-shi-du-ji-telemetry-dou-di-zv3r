"""Open the small SQLite store and apply local migrations atomically."""
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import threading

from runtime.errors import BusinessError

BASE = Path(__file__).resolve().parents[1]
DOMAIN = BASE / "domain"

# 高频只读查询复用每线程、每库的连接，避免每个请求都重新打开 SQLite 文件、
# 重放 PRAGMA 与迁移检查。写事务仍使用一次性连接，保证锁与提交边界清晰。
_READ_CONNECTIONS = threading.local()


def location():
    return Path(os.environ.get("SERVICE_DATABASE", "./data/service.sqlite3"))


def statements(path):
    buffer = []
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        buffer.append(line)
        value = "".join(buffer)
        if sqlite3.complete_statement(value):
            yield value.strip()
            buffer.clear()
    if any(line.strip() and not line.lstrip().startswith("--") for line in buffer):
        raise RuntimeError(f"Incomplete SQL in {path.name}")


def initialize(conn):
    schema = DOMAIN / "schema.sql"
    migrations = sorted((DOMAIN / "migrations").glob("*.sql"))
    known = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='service_metadata'"
    ).fetchone()
    if known and not migrations and conn.execute(
        "SELECT 1 FROM service_metadata WHERE name='schema:domain'"
    ).fetchone():
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        for sql in statements(BASE / "runtime" / "schema.sql"):
            conn.execute(sql)
        for key, path in [("schema:domain", schema), *((f"schema:{p.name}", p) for p in migrations)]:
            if not path.is_file() or conn.execute(
                "SELECT 1 FROM service_metadata WHERE name=?", (key,),
            ).fetchone():
                continue
            for sql in statements(path):
                conn.execute(sql)
            conn.execute("INSERT INTO service_metadata VALUES (?, 'applied')", (key,))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def connect(path=None):
    path = Path(path) if path is not None else location()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=8)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        initialize(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def _read_connection(path):
    """返回当前线程对该库复用的只读连接（惰性创建并完成一次迁移检查）。"""
    cache = getattr(_READ_CONNECTIONS, "paths", None)
    if cache is None:
        cache = {}
        _READ_CONNECTIONS.paths = cache
    key = str(Path(path).resolve())
    conn = cache.get(key)
    if conn is None:
        conn = connect(path)
        # 读连接不开启写事务，WAL 模式下不会阻塞写者，也不会被写者阻塞。
        conn.execute("PRAGMA query_only=ON")
        cache[key] = conn
    return conn


@contextmanager
def transaction(path=None, *, write=True):
    if not write and path is not None and str(path) != ":memory:":
        conn = _read_connection(path)
        try:
            # 复用连接不持有长事务；只读语句直接走自动提交，读到的都是已提交数据。
            yield conn
        except BaseException:
            raise
        return
    conn = connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        conn.commit()
    except sqlite3.IntegrityError as error:
        conn.rollback()
        raise BusinessError("This record conflicts with persistent constraints", code="constraint") from error
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
