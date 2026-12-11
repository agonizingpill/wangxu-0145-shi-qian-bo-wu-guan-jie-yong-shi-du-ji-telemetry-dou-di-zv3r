# 湿签 · 博物馆借用湿度计遥测兜底

临江博物馆把便携湿度记录器借给展陈班组。值班员按出借区间和校对版本读取展柜特征，并据确认读数或保守兜底决定人工复核。

## 工作台命令

| 操作 | HTTP / CLI 命令 | 主输入 | 结果字段 |
|---|---|---|---|
| 展柜保存口径 | `display-cabinet` | room, material, floor_rh, ceil_rh, isolated | baseline, conservancy |
| 借用湿度记录器档案 | `humidity-logger` | serial, protocol, scale_bp, offset_bp | format, calibration |
| 湿度计跨柜借用单 | `logger-loan` | caretaker, start, stop, active | first_at, last_at, loan_state |
| 在线特征契约 | `rh-contract` | request_version, expiry_minutes, quorum | source_protocol, value_origin |
| 馆方保守读数值班配置 | `rh-roster` | reviewer, alternate_rh, max_disagreement_bp | conservative_rh, route |
| 两箱比对校准证 | `calibration-certificate` | loggers, effective_at, anchor_point, dry/wet_reading, dry/wet_standard | correction_ppm, dry/wet_relative |
| 标准箱登记读数 | `chamber-reading` | ref, box, loggers, observed_at, indication | certificate_no, correction_ppm, corrected_percent |

首次启动需要 Python 3.11.2，无需安装依赖。数据库默认写到 `data/service.sqlite3`。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app commands --role operator
python3 -m app call inspect-rh-roster --body '{"ref": "preservation-jade"}' 
python3 -m unittest
pytest -q
docker compose up -d --build --wait
```

HTTP 的 `POST /session` 接收 `role` 与 `password`，业务指令由 `POST /commands/<命令>` 执行。观测、操作、管理角色的本地开发密码依次为 `viewer-demo`、`operator-demo`、`admin-demo`。

每个业务命令都有 `inspect-`、`history-`、`withdraw-` 和 `list-` 对应入口。首次登记使用 0 版；更新携带 `expected_revision`。查询会逐层核对发布或撤回记录。只有管理角色可撤回记录，历史读取限于操作和管理角色。

运行说明见 [HTTP 命令](docs/http.md)、[持久化](docs/persistence.md)、[业务操作](docs/workflow.md)。采用 MIT 许可证。


## 在线接口

按设备协议换算并校准湿度，班组每次读取只使用本展柜、本借用版及当前时点窗口的样本。样本不足、借用冲突、值差过大及协议不兼容均返回人工复核。

```sh
python3 -m app call read-cabinet-humidity --body '{"roster": "preservation-jade", "read_version": 2, "as_of": "2026-12-10T09:35:00+08:00"}'
```

确认数据的在线传播时，查询 `inspect-rh` 可读取持久化回执。

## 两箱比对校准证

校表员对在借记录器做干箱、湿箱两箱比对并签校准证。湿度在库内以 ppm 整数保存（1% = 10000ppm），接口同时收 ppm 整数或最多四位小数的百分比文本；整表共用一个修正量，对准端修正后与箱子定值吻合，另一端偏差不超过 0.020 个百分点（默认 `tolerance_ppm=200`）。按设备号或证号可回查两端三位小数原始示值，以及修正后各端比箱子的高低。

```sh
python3 -m app call calibration-certificate --body '{"loggers":"logger-09","effective_at":"2026-12-11T08:00:00+08:00","anchor_point":"dry","dry_box":"box-dry","wet_box":"box-wet","dry_reading":"45.004","wet_reading":"57.004","dry_standard":"45.014","wet_standard":"56.994"}'
```

`chamber-reading` 登记标准箱读数（每箱最多 32 笔），按测量时刻套用当时已生效的校准证；出厂校准是一张修正量为 0 的 `<loggers>-CAL-0000` 证，晚到的生效前读数仍用它。回执可核对每笔实际使用的修正量与修正后湿度。并发提交同一张证或断线后用同一 `Idempotency-Key` 重试都不新增证号。
