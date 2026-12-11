"""两箱比对校准证与标准箱登记读数。

湿度在库内统一以 ppm 整数保存（1% = 10000 ppm，0.001% = 10 ppm），
传输层既收 ppm 整数，也收百分比文本（精确到 ppm，拒绝亚 ppm 分辨率）。
一支记录器整表共用一个修正量；读数按“测量时刻”套用当时已生效的校准证，
而不是按到达时刻，因此晚到的生效前记录仍落到原校准上。
"""
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from domain import loggers as loggers_module
from domain.contract import require_int, require_text
from runtime.errors import BusinessError

# 0.020 个百分点 = 200 ppm：非对准端允许的最大偏差。
DEFAULT_TOLERANCE_PPM = 200
MAX_BOX_READINGS = 32
FACTORY_BOX = "factory-calibration"
PPM_PER_PERCENT = 10_000


# --------------------------------------------------------------------------- #
# 数值与时刻
# --------------------------------------------------------------------------- #
def epoch(raw):
    """解析带时区的 ISO-8601 时刻为 epoch 秒；缺失时区或无法解析返回 None。"""
    try:
        value = datetime.fromisoformat(raw)
        if value.utcoffset() is not None:
            return int(value.timestamp())
    except (ValueError, OSError, OverflowError):
        pass
    return None


def require_moment(body, name):
    raw = require_text(body, name, limit=64)
    moment = epoch(raw)
    if moment is None:
        raise BusinessError(f"{name} requires a timezone-aware ISO-8601 timestamp", 400,
                            code="invalid_field")
    return moment, raw


def parse_humidity(body, name):
    """接受 `<name>_ppm` 整数或 `<name>` 百分比文本，返回 ppm 整数。

    百分比文本最多精确到 ppm（即小数点后四位），更细的分辨率无法在整数
    ppm 模型中表达，按无效输入拒绝，避免静默截断。
    """
    ppm_field = f"{name}_ppm"
    pct_field = name
    if ppm_field in body and pct_field in body:
        raise BusinessError(f"Provide only one of {ppm_field} or {pct_field}", 400,
                            code="invalid_field")
    if ppm_field in body:
        return require_int(body, ppm_field, 0, 1_000_000)
    text = require_text(body, pct_field, limit=24)
    try:
        decimal_value = Decimal(text)
        # 10^-4% = 1 ppm：超过四位小数即亚 ppm 分辨率，整数模型无法表达。
        if -decimal_value.as_tuple().exponent > 4:
            raise ValueError("sub-ppm resolution")
        scaled = decimal_value * PPM_PER_PERCENT
        value = int(scaled)
    except (ValueError, ArithmeticError):
        raise BusinessError(
            f"{pct_field} expects a percent value resolved to ppm (at most four decimals)",
            400, code="invalid_field") from None
    if not 0 <= value <= 1_000_000:
        raise BusinessError(f"{pct_field} must stay within 0% to 100%", 400,
                            code="invalid_field")
    return value


def percent3(ppm):
    """把 ppm 整数呈现为小数点后三位的百分比字符串（45.004 表示 45.004%）。"""
    value = (Decimal(ppm) / PPM_PER_PERCENT).quantize(Decimal("0.001"))
    return format(value, "f")


def relative_position(deviation):
    if deviation > 0:
        return "higher_than_standard"
    if deviation < 0:
        return "lower_than_standard"
    return "matched_standard"


# --------------------------------------------------------------------------- #
# 校准证
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Certificate:
    certificate_no: str
    loggers_ref: str
    sequence_no: int
    effective_at: int
    effective_at_iso: str
    anchor_point: str
    dry_box_ref: str
    wet_box_ref: str
    dry_reading_ppm: int
    wet_reading_ppm: int
    dry_standard_ppm: int
    wet_standard_ppm: int
    correction_ppm: int
    dry_deviation_ppm: int
    wet_deviation_ppm: int
    tolerance_ppm: int
    source: str

    def to_dict(self):
        data = dict(self.__dict__)
        data.update(
            dry_reading_percent=percent3(self.dry_reading_ppm),
            wet_reading_percent=percent3(self.wet_reading_ppm),
            dry_standard_percent=percent3(self.dry_standard_ppm),
            wet_standard_percent=percent3(self.wet_standard_ppm),
            correction_percent=format(
                (Decimal(self.correction_ppm) / PPM_PER_PERCENT).quantize(
                    Decimal("0.001")), "f"),
            dry_corrected_percent=percent3(self.dry_reading_ppm + self.correction_ppm),
            wet_corrected_percent=percent3(self.wet_reading_ppm + self.correction_ppm),
            dry_deviation_percent=percent3(abs(self.dry_deviation_ppm)),
            wet_deviation_percent=percent3(abs(self.wet_deviation_ppm)),
            dry_relative=relative_position(self.dry_deviation_ppm),
            wet_relative=relative_position(self.wet_deviation_ppm),
            tolerance_percent=percent3(self.tolerance_ppm),
        )
        return data


def factory_certificate_no(loggers_ref):
    return f"{loggers_ref}-CAL-0000"


def ensure_factory_certificate(conn, loggers_ref):
    """出厂校准没有偏移：修正量 0，从 epoch 起生效，兜底所有生效前读数。"""
    existing = conn.execute(
        "SELECT * FROM calibration_certificates WHERE certificate_no=?",
        (factory_certificate_no(loggers_ref),),
    ).fetchone()
    if existing is not None:
        return existing
    row = (
        factory_certificate_no(loggers_ref), loggers_ref, 0,
        "1970-01-01 00:00:00", "factory", 0, "1970-01-01T00:00:00+00:00", "dry",
        FACTORY_BOX, FACTORY_BOX, 0, 0, 0, 0, 0, 0, 0, DEFAULT_TOLERANCE_PPM,
    )
    conn.execute(
        "INSERT OR IGNORE INTO calibration_certificates "
        "(certificate_no, loggers_ref, sequence_no, issued_at, source, effective_at, "
        "effective_at_iso, anchor_point, dry_box_ref, wet_box_ref, dry_reading_ppm, "
        "wet_reading_ppm, dry_standard_ppm, wet_standard_ppm, correction_ppm, "
        "dry_deviation_ppm, wet_deviation_ppm, tolerance_ppm) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        row,
    )
    return conn.execute(
        "SELECT * FROM calibration_certificates WHERE certificate_no=?",
        (factory_certificate_no(loggers_ref),),
    ).fetchone()


def _next_certificate(conn, loggers_ref, effective_at, effective_at_iso, source, anchor,
                      dry_box, wet_box, dry_reading, wet_reading, dry_standard,
                      wet_standard, tolerance):
    # 对准端：修正后示值必须与箱子定值吻合，故修正量 = 定值 - 示值。
    if anchor == "dry":
        correction = dry_standard - dry_reading
    else:
        correction = wet_standard - wet_reading
    dry_deviation = dry_reading + correction - dry_standard
    wet_deviation = wet_reading + correction - wet_standard
    anchor_deviation = dry_deviation if anchor == "dry" else wet_deviation
    other_deviation = wet_deviation if anchor == "dry" else dry_deviation
    if anchor_deviation != 0:
        raise BusinessError("Anchor end must match the chamber standard exactly",
                            code="anchor_mismatch")
    if abs(other_deviation) > tolerance:
        raise BusinessError(
            f"Other end differs by {abs(other_deviation)} ppm, over tolerance {tolerance} ppm",
            code="tolerance_exceeded")
    sequence = conn.execute(
        "SELECT COALESCE(MAX(sequence_no), 0) + 1 AS next "
        "FROM calibration_certificates WHERE loggers_ref=?",
        (loggers_ref,),
    ).fetchone()["next"]
    certificate_no = f"{loggers_ref}-CAL-{sequence:04d}"
    conn.execute(
        "INSERT INTO calibration_certificates "
        "(certificate_no, loggers_ref, sequence_no, source, effective_at, effective_at_iso, "
        "anchor_point, dry_box_ref, wet_box_ref, dry_reading_ppm, wet_reading_ppm, "
        "dry_standard_ppm, wet_standard_ppm, correction_ppm, dry_deviation_ppm, "
        "wet_deviation_ppm, tolerance_ppm) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (certificate_no, loggers_ref, sequence, source, effective_at, effective_at_iso,
         anchor, dry_box, wet_box, dry_reading, wet_reading, dry_standard, wet_standard,
         correction, dry_deviation, wet_deviation, tolerance),
    )
    return certificate_no


def issue_certificate(conn, body, role):
    loggers_ref = require_text(body, "loggers", limit=80)
    logger = loggers_module.read_live(conn, loggers_ref)
    if logger is None:
        raise BusinessError("Unavailable humidity logger reference", 409,
                            code="stale_reference")
    effective_at, effective_at_iso = require_moment(body, "effective_at")
    anchor = body.get("anchor_point", "dry")
    if anchor not in ("dry", "wet"):
        raise BusinessError("anchor_point expects 'dry' or 'wet'", 400,
                            code="invalid_field")
    source = require_text(body, "source", limit=80, default=role)
    dry_box = require_text(body, "dry_box", limit=80)
    wet_box = require_text(body, "wet_box", limit=80)
    dry_reading = parse_humidity(body, "dry_reading")
    wet_reading = parse_humidity(body, "wet_reading")
    dry_standard = parse_humidity(body, "dry_standard")
    wet_standard = parse_humidity(body, "wet_standard")
    tolerance = require_int(body, "tolerance_ppm", 0, 100_000,
                            default=DEFAULT_TOLERANCE_PPM)
    ensure_factory_certificate(conn, loggers_ref)
    try:
        certificate_no = _next_certificate(conn, loggers_ref, effective_at,
                                           effective_at_iso, source, anchor, dry_box,
                                           wet_box, dry_reading, wet_reading, dry_standard,
                                           wet_standard, tolerance)
    except sqlite3.IntegrityError as error:
        # 唯一索引 (loggers_ref, effective_at)：两名校表员并发提交同一张证。
        existing = _find_natural(conn, loggers_ref, effective_at)
        if existing is None:
            raise BusinessError("This record conflicts with persistent constraints",
                                code="constraint") from error
        if _same_payload(existing, anchor, dry_box, wet_box, dry_reading, wet_reading,
                         dry_standard, wet_standard, tolerance):
            return present(existing)
        raise BusinessError(
            "Another certificate already takes effect at that moment for this logger",
            code="certificate_conflict") from error
    return present(_must_load(conn, certificate_no))


def _find_natural(conn, loggers_ref, effective_at):
    return conn.execute(
        "SELECT * FROM calibration_certificates WHERE loggers_ref=? AND effective_at=?",
        (loggers_ref, effective_at),
    ).fetchone()


def _same_payload(row, anchor, dry_box, wet_box, dry_reading, wet_reading, dry_standard,
                  wet_standard, tolerance):
    return (row["anchor_point"] == anchor and row["dry_box_ref"] == dry_box
            and row["wet_box_ref"] == wet_box
            and row["dry_reading_ppm"] == dry_reading
            and row["wet_reading_ppm"] == wet_reading
            and row["dry_standard_ppm"] == dry_standard
            and row["wet_standard_ppm"] == wet_standard
            and row["tolerance_ppm"] == tolerance)


def _must_load(conn, certificate_no):
    row = conn.execute(
        "SELECT * FROM calibration_certificates WHERE certificate_no=?",
        (certificate_no,),
    ).fetchone()
    if row is None:
        raise BusinessError("Certificate does not exist", 404, code="not_found")
    return row


def certificate_for(conn, loggers_ref, moment):
    """返回测量时刻应当套用的校准证（生效时刻不晚于该时刻的最新一张）。"""
    row = conn.execute(
        "SELECT * FROM calibration_certificates WHERE loggers_ref=? AND effective_at<=? "
        "ORDER BY effective_at DESC, sequence_no DESC LIMIT 1",
        (loggers_ref, moment),
    ).fetchone()
    return row


def present(row):
    return Certificate(
        certificate_no=row["certificate_no"],
        loggers_ref=row["loggers_ref"],
        sequence_no=row["sequence_no"],
        effective_at=row["effective_at"],
        effective_at_iso=row["effective_at_iso"],
        anchor_point=row["anchor_point"],
        dry_box_ref=row["dry_box_ref"],
        wet_box_ref=row["wet_box_ref"],
        dry_reading_ppm=row["dry_reading_ppm"],
        wet_reading_ppm=row["wet_reading_ppm"],
        dry_standard_ppm=row["dry_standard_ppm"],
        wet_standard_ppm=row["wet_standard_ppm"],
        correction_ppm=row["correction_ppm"],
        dry_deviation_ppm=row["dry_deviation_ppm"],
        wet_deviation_ppm=row["wet_deviation_ppm"],
        tolerance_ppm=row["tolerance_ppm"],
        source=row["source"],
    ).to_dict()


def inspect_certificate(conn, body, role):
    if "certificate_no" in body:
        row = _must_load(conn, require_text(body, "certificate_no", limit=80))
        return present(row)
    loggers_ref = require_text(body, "loggers", limit=80)
    if "as_of" in body:
        moment, _ = require_moment(body, "as_of")
        row = certificate_for(conn, loggers_ref, moment)
    else:
        row = conn.execute(
            "SELECT * FROM calibration_certificates WHERE loggers_ref=? "
            "ORDER BY effective_at DESC, sequence_no DESC LIMIT 1",
            (loggers_ref,),
        ).fetchone()
    if row is None:
        raise BusinessError("No certificate exists for this logger", 404,
                            code="not_found")
    return present(row)


def list_certificates(conn, body, role):
    loggers_ref = require_text(body, "loggers", limit=80)
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=25)
    rows = conn.execute(
        "SELECT * FROM calibration_certificates WHERE loggers_ref=? AND certificate_no>? "
        "ORDER BY certificate_no LIMIT ?",
        (loggers_ref, cursor, maximum),
    ).fetchall()
    entries = [present(row) for row in rows]
    return {"loggers": loggers_ref, "entries": entries,
            "after": entries[-1]["certificate_no"] if len(entries) == maximum else None}


# --------------------------------------------------------------------------- #
# 标准箱登记读数
# --------------------------------------------------------------------------- #
def register_reading(conn, body, role):
    reading_ref = require_text(body, "ref", limit=80)
    box_ref = require_text(body, "box", limit=80)
    loggers_ref = require_text(body, "loggers", limit=80)
    if loggers_module.read_live(conn, loggers_ref) is None:
        raise BusinessError("Unavailable humidity logger reference", 409,
                            code="stale_reference")
    observed_at, observed_at_iso = require_moment(body, "observed_at")
    indication = parse_humidity(body, "indication")

    previous = conn.execute(
        "SELECT * FROM registered_box_readings WHERE reading_ref=?", (reading_ref,),
    ).fetchone()
    if previous is not None:
        if (previous["box_ref"] == box_ref and previous["loggers_ref"] == loggers_ref
                and previous["observed_at"] == observed_at
                and previous["indication_ppm"] == indication):
            return reading_receipt(previous)
        raise BusinessError("Reading ID is tied to a different registration payload",
                            code="reading_collision")

    count = conn.execute(
        "SELECT COUNT(*) AS total FROM registered_box_readings WHERE box_ref=?",
        (box_ref,),
    ).fetchone()["total"]
    if count >= MAX_BOX_READINGS:
        raise BusinessError(f"Each chamber registers at most {MAX_BOX_READINGS} readings",
                            code="box_capacity_reached")

    ensure_factory_certificate(conn, loggers_ref)
    certificate = certificate_for(conn, loggers_ref, observed_at)
    corrected = indication + certificate["correction_ppm"]
    if not 0 <= corrected <= 1_000_000:
        raise BusinessError("Corrected reading falls outside 0% to 100%",
                            code="implausible_reading")
    conn.execute(
        "INSERT INTO registered_box_readings "
        "(reading_ref, box_ref, loggers_ref, observed_at, observed_at_iso, "
        "indication_ppm, corrected_ppm, correction_ppm, certificate_no) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (reading_ref, box_ref, loggers_ref, observed_at, observed_at_iso, indication,
         corrected, certificate["correction_ppm"], certificate["certificate_no"]),
    )
    return reading_receipt(conn.execute(
        "SELECT * FROM registered_box_readings WHERE reading_ref=?", (reading_ref,),
    ).fetchone())


def reading_receipt(row):
    return {
        "reading_ref": row["reading_ref"],
        "box_ref": row["box_ref"],
        "loggers_ref": row["loggers_ref"],
        "observed_at": row["observed_at"],
        "observed_at_iso": row["observed_at_iso"],
        "indication_ppm": row["indication_ppm"],
        "indication_percent": percent3(row["indication_ppm"]),
        "correction_ppm": row["correction_ppm"],
        "corrected_ppm": row["corrected_ppm"],
        "corrected_percent": percent3(row["corrected_ppm"]),
        "certificate_no": row["certificate_no"],
    }


def inspect_reading(conn, body, role):
    row = conn.execute(
        "SELECT * FROM registered_box_readings WHERE reading_ref=?",
        (require_text(body, "ref", limit=80),),
    ).fetchone()
    if row is None:
        raise BusinessError("Registered reading does not exist", 404, code="not_found")
    return reading_receipt(row)


def list_readings(conn, body, role):
    scope = body.get("scope", "box")
    if scope == "box":
        key = require_text(body, "box", limit=80)
        where, column = "box_ref=?", "box"
    elif scope == "loggers":
        key = require_text(body, "loggers", limit=80)
        where, column = "loggers_ref=?", "loggers"
    else:
        raise BusinessError("scope expects 'box' or 'loggers'", 400,
                            code="invalid_field")
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=MAX_BOX_READINGS)
    rows = conn.execute(
        f"SELECT * FROM registered_box_readings WHERE {where} AND reading_ref>? "
        f"ORDER BY reading_ref LIMIT ?",
        (key, cursor, maximum),
    ).fetchall()
    entries = [reading_receipt(row) for row in rows]
    return {column: key, "entries": entries,
            "after": entries[-1]["reading_ref"] if len(entries) == maximum else None}
