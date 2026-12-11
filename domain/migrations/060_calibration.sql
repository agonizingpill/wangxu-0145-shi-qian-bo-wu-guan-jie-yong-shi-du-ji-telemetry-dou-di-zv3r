-- 校准证：两箱比对（干箱/湿箱）给在借湿度记录器签一个整表共用的修正量。
-- 所有湿度以 ppm 整数保存：1% = 10000 ppm，0.001% = 10 ppm，避免浮点丢精度。
CREATE TABLE calibration_certificates (
    certificate_no TEXT NOT NULL CHECK(length(certificate_no) BETWEEN 1 AND 80),
    loggers_ref TEXT NOT NULL CHECK(length(loggers_ref) BETWEEN 1 AND 80),
    sequence_no INTEGER NOT NULL CHECK(sequence_no >= 0),
    issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    effective_at INTEGER NOT NULL CHECK(effective_at BETWEEN 0 AND 4102444800),
    effective_at_iso TEXT NOT NULL CHECK(length(effective_at_iso) BETWEEN 1 AND 64),
    anchor_point TEXT NOT NULL CHECK(anchor_point IN ('dry', 'wet')),
    dry_box_ref TEXT NOT NULL CHECK(length(dry_box_ref) BETWEEN 1 AND 80),
    wet_box_ref TEXT NOT NULL CHECK(length(wet_box_ref) BETWEEN 1 AND 80),
    dry_reading_ppm INTEGER NOT NULL CHECK(dry_reading_ppm BETWEEN 0 AND 1000000),
    wet_reading_ppm INTEGER NOT NULL CHECK(wet_reading_ppm BETWEEN 0 AND 1000000),
    dry_standard_ppm INTEGER NOT NULL CHECK(dry_standard_ppm BETWEEN 0 AND 1000000),
    wet_standard_ppm INTEGER NOT NULL CHECK(wet_standard_ppm BETWEEN 0 AND 1000000),
    correction_ppm INTEGER NOT NULL CHECK(correction_ppm BETWEEN -1000000 AND 1000000),
    dry_deviation_ppm INTEGER NOT NULL,
    wet_deviation_ppm INTEGER NOT NULL,
    tolerance_ppm INTEGER NOT NULL CHECK(tolerance_ppm >= 0),
    PRIMARY KEY (certificate_no)
);
-- 同一支表、同一生效时刻只能有一张证：并发提交/断线重试不新增证号。
CREATE UNIQUE INDEX calibration_certificate_unique_effect
    ON calibration_certificates (loggers_ref, effective_at);
-- 按设备号回查，以及“生效时刻不晚于读数时刻的最新一张证”的时间点查询。
CREATE INDEX calibration_certificate_by_logger
    ON calibration_certificates (loggers_ref, effective_at DESC, certificate_no);

-- 箱子登记读数：每箱 32 笔。每笔落定当时实际套用的校准证与修正量。
CREATE TABLE registered_box_readings (
    reading_ref TEXT NOT NULL CHECK(length(reading_ref) BETWEEN 1 AND 80),
    box_ref TEXT NOT NULL CHECK(length(box_ref) BETWEEN 1 AND 80),
    loggers_ref TEXT NOT NULL CHECK(length(loggers_ref) BETWEEN 1 AND 80),
    observed_at INTEGER NOT NULL CHECK(observed_at BETWEEN 0 AND 4102444800),
    observed_at_iso TEXT NOT NULL CHECK(length(observed_at_iso) BETWEEN 1 AND 64),
    indication_ppm INTEGER NOT NULL CHECK(indication_ppm BETWEEN 0 AND 1000000),
    corrected_ppm INTEGER NOT NULL CHECK(corrected_ppm BETWEEN 0 AND 1000000),
    correction_ppm INTEGER NOT NULL,
    certificate_no TEXT NOT NULL,
    PRIMARY KEY (reading_ref),
    FOREIGN KEY (certificate_no) REFERENCES calibration_certificates (certificate_no)
);
-- 按箱子计数（每箱 32 笔封顶）与按箱回查。
CREATE INDEX registered_reading_by_box
    ON registered_box_readings (box_ref, reading_ref);
-- 按设备号与测量时刻回查登记回执。
CREATE INDEX registered_reading_by_logger
    ON registered_box_readings (loggers_ref, observed_at DESC, reading_ref);
