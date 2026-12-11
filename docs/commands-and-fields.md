# 请求字段和参照关系

- `display-cabinet` 读取 room, material, floor_rh, ceil_rh, isolated，关联 无外部记录。示例请求 `{"ref": "cabinet-jade", "room": "临江一厅", "material": "漆木", "floor_rh": 45, "ceil_rh": 57, "isolated": true}`。
- `humidity-logger` 读取 serial, protocol, scale_bp, offset_bp，关联 无外部记录。示例请求 `{"ref": "logger-09", "serial": "RH-M-09", "protocol": 2, "scale_bp": 10000, "offset_bp": 50}`。
- `logger-loan` 读取 caretaker, start, stop, active，关联 cabinets, loggers。示例请求 `{"ref": "loan-jade", "caretaker": "临江藏品组", "start": "2026-12-10T09:00:00+08:00", "stop": "2026-12-11T09:00:00+08:00", "active": true, "cabinets": "cabinet-jade", "loggers": "logger-09"}`。
- `rh-contract` 读取 request_version, expiry_minutes, quorum，关联 loans。示例请求 `{"ref": "contract-jade", "request_version": 2, "expiry_minutes": 30, "quorum": 2, "loans": "loan-jade"}`。
- `rh-roster` 读取 reviewer, alternate_rh, max_disagreement_bp，关联 schemas, cabinets。示例请求 `{"ref": "preservation-jade", "reviewer": "古材组", "alternate_rh": 55, "max_disagreement_bp": 450, "schemas": "contract-jade", "cabinets": "cabinet-jade"}`。
- `calibration-certificate` 两箱比对给在借记录器签校准证，读取 loggers, effective_at, anchor_point, dry_box, wet_box, dry_reading, wet_reading, dry_standard, wet_standard（均可用 `<字段>_ppm` 整数或百分比文本，百分比精确到 ppm、最多四位小数），关联 loggers。整表共用一个修正量；对准端（`dry` 或 `wet`，默认 `dry`）修正后与箱子定值吻合，另一端偏差不得超过 `tolerance_ppm`（默认 200ppm = 0.020 个百分点）。示例请求 `{"loggers": "logger-09", "effective_at": "2026-12-11T08:00:00+08:00", "anchor_point": "dry", "dry_box": "box-dry", "wet_box": "box-wet", "dry_reading": "45.004", "wet_reading": "57.004", "dry_standard": "45.014", "wet_standard": "56.994"}`。同一支表同一生效时刻重复提交返回原证号，不新增证。
- `inspect-calibration-certificate` 按 `certificate_no` 回查，或按 `loggers`（可带 `as_of`）取该时刻生效的证；回传两端三位小数原始示值、箱子定值、修正量及修正后各端比箱子的高低（`dry_relative`/`wet_relative` 取 `matched_standard`、`higher_than_standard`、`lower_than_standard`）。
- `list-calibration-certificate` 按 `loggers` 分页列出该设备全部校准证（含出厂零偏移证 `<loggers>-CAL-0000`）。
- `chamber-reading` 登记标准箱读数，读取 ref, box, loggers, observed_at, indication（ppm 整数或百分比文本）。每箱最多 32 笔；按“测量时刻”选取生效不晚于该时刻的最新校准证，回执 `certificate_no`、`correction_ppm`、`corrected_percent` 即该笔实际套用的修正量与湿度。晚到的生效前读数仍落到原（出厂）校准。
- `inspect-chamber-reading` 按 `ref` 回查单笔登记回执；`list-chamber-reading` 以 `scope=box`（带 `box`）或 `scope=loggers`（带 `loggers`）分页列出。
