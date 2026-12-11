# Persistent state

SQLite uses WAL and foreign keys. Each successful command writes one runtime event inside the same transaction as its domain changes. The audit process appends a deterministic digest to its ordered event chain without storing request bodies.

The storage process creates a consistent SQLite backup and checks its integrity before atomically replacing `latest.snapshot`. Copy it outside the active volume before removing the volume. Restore to a separate database while the service is stopped, open the copy and run `PRAGMA integrity_check` before switching the configured path.

Schema initialization applies the root domain schema once. Ordered migration files are named by their intended application order and are applied under a write lock.

## Calibration tables and read-path reuse

Migration `060_calibration.sql` adds two tables. `calibration_certificates` holds one shared correction per logger with the dry/wet raw indications and chamber standards in ppm integers, the effective moment, and the signed end deviations. A unique index on `(loggers_ref, effective_at)` guarantees that concurrent submissions or retried receipts never create a second certificate for the same device and effective moment; certificate numbers are `<loggers>-CAL-<sequence>`, with the zero-offset factory certificate at sequence `0000`. `registered_box_readings` stores each chamber reading together with the certificate and correction actually applied, and is indexed by box (for the 32-reading cap) and by logger plus measured time.

Read-only transactions (`storage.transaction(..., write=False)`) borrow a per-thread, per-database connection that is opened once and reused, with `PRAGMA query_only=ON`, instead of reopening SQLite and rerunning migration checks on every request. Write transactions keep their own short-lived connection and `BEGIN IMMEDIATE`, so commit and lock boundaries stay explicit while the high-frequency certificate lookup stays at sub-millisecond indexed point-query cost.
