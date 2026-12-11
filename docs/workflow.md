# 业务操作路径

临江博物馆把便携湿度记录器借给展陈班组。值班员按出借区间和校对版本读取展柜特征，并据确认读数或保守兜底决定人工复核。

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 上游登记 | `display-cabinet` | `{"baseline": 51, "conservancy": "strict"}` |
| 上游登记 | `humidity-logger` | `{"format": "basis_points", "calibration": "RH-M-09/v2"}` |
| cabinets、loggers | `logger-loan` | `{"loan_state": "current", "first_at": 1796864400, "last_at": 1796950800}` |
| loans | `rh-contract` | `{"source_protocol": 2, "value_origin": "basis_points"}` |
| schemas、cabinets | `rh-roster` | `{"conservative_rh": 55, "route": "live_checked"}` |

先执行 `python3 -m app demo`。示例会在临时数据库内重放当前结果、传入脏输入、撤回源记录、重新读取下游结果。`fixtures/desk.json` 可作为真实输入格式示例。


`record-humidity-sample` 提交样本标识 `sample`、`roster`、`logger`、`cabinet`、`unit`、`value` 和带时区的 `observed_at`。协议 1/2/3 分别使用 `pct`、`bp`、`ppm`。读到 `fallback` 时查看 `reason` 并现场复核展柜。

## 两箱比对校准证与标准箱登记

校表员对在借湿度记录器做干箱、湿箱两箱比对。借单上的示值登记后只剩整数百分数，但校准证保留三位小数的原始示值与箱子定值。库内统一以 ppm 整数保存湿度（1% = 10000ppm，0.001% = 10ppm），百分比文本最多四位小数（10⁻⁴% = 1ppm），更细的分辨率按无效输入拒绝，避免静默截断。

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| loggers | `calibration-certificate` | 整表一个 `correction_ppm`，对准端 `matched_standard`，另一端偏差不超过 `tolerance_ppm` |
| 校准证 | `chamber-reading` | 每笔回执的 `certificate_no`、`correction_ppm`、`corrected_percent` |
| 设备号/证号 | `inspect-calibration-certificate` | 两端三位小数示值、定值与各端比箱子高低 |

题面示例（干端对准）：干箱示值 45.004% / 定值 45.014%，湿箱示值 57.004% / 定值 56.994%。修正量 = 45.014% − 45.004% = +0.010%（+100ppm）；干端修正后 45.014% 与定值吻合，湿端修正后 57.014% 比定值高 0.020 个百分点（恰在限值内），纸本可当班揭裱。改用 `anchor_point="wet"` 时修正量为 −0.010%，织物端对准、干端比定值低 0.020 个百分点。

出厂校准没有偏移：系统为每支表维护一张生效于 epoch、修正量为 0 的出厂证 `<loggers>-CAL-0000`。读数按**测量时刻**而非到达时刻选证——生效当刻及之后的读数用新证，晚到的生效前记录仍用出厂（原）校准。两名校表员并发提交同一张证、或回执断线后用同一 `Idempotency-Key` 重试，都只产生一个证号；每个标准箱最多登记 32 笔。
