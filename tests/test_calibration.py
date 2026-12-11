"""两箱比对校准证与标准箱登记读数的业务契约。"""
from runtime.errors import BusinessError
from tests.support import BusinessCase
from domain import calibration

LOGGER = "logger-09"
EFFECTIVE = "2026-12-11T08:00:00+08:00"
BODY = {
    "loggers": LOGGER,
    "effective_at": EFFECTIVE,
    "anchor_point": "dry",
    "dry_box": "chamber-dry",
    "wet_box": "chamber-wet",
    "dry_reading": "45.004",
    "wet_reading": "57.004",
    "dry_standard": "45.014",
    "wet_standard": "56.994",
}


def reading(ref, box, stamp, indication):
    return {
        "ref": ref,
        "box": box,
        "loggers": LOGGER,
        "observed_at": stamp,
        "indication": indication,
    }


class CertificateTests(BusinessCase):
    kind = "loggers"

    def test_dry_anchor_matches_dry_standard_and_keeps_wet_within_tolerance(self):
        cert = calibration.issue_certificate(self.conn, BODY, "operator")
        self.assertEqual(cert["certificate_no"], "logger-09-CAL-0001")
        # 借单登记后只剩整数百分数，但证上保留三位小数的原始示值。
        self.assertEqual(cert["dry_reading_percent"], "45.004")
        self.assertEqual(cert["wet_reading_percent"], "57.004")
        self.assertEqual(cert["dry_standard_percent"], "45.014")
        self.assertEqual(cert["wet_standard_percent"], "56.994")
        self.assertEqual(cert["correction_ppm"], 100)
        self.assertEqual(cert["correction_percent"], "0.010")
        self.assertEqual(cert["dry_relative"], "matched_standard")
        self.assertEqual(cert["dry_deviation_ppm"], 0)
        self.assertEqual(cert["wet_relative"], "higher_than_standard")
        self.assertEqual(cert["wet_deviation_ppm"], 200)
        self.assertEqual(cert["wet_deviation_percent"], "0.020")
        self.assertEqual(cert["dry_corrected_percent"], "45.014")
        self.assertEqual(cert["wet_corrected_percent"], "57.014")

    def test_wet_anchor_matches_wet_standard_and_keeps_dry_within_tolerance(self):
        body = {**BODY, "effective_at": "2026-12-11T09:00:00+08:00",
                "anchor_point": "wet"}
        cert = calibration.issue_certificate(self.conn, body, "operator")
        self.assertEqual(cert["correction_ppm"], -100)
        self.assertEqual(cert["wet_relative"], "matched_standard")
        self.assertEqual(cert["wet_deviation_ppm"], 0)
        self.assertEqual(cert["dry_relative"], "lower_than_standard")
        self.assertEqual(cert["dry_deviation_ppm"], -200)
        self.assertEqual(abs(cert["dry_deviation_ppm"]), 200)

    def test_ppm_integer_fields_match_three_decimal_percent_strings(self):
        body = {
            "loggers": LOGGER,
            "effective_at": EFFECTIVE,
            "dry_box": "chamber-dry",
            "wet_box": "chamber-wet",
            "dry_reading_ppm": 450040,
            "wet_reading_ppm": 570040,
            "dry_standard_ppm": 450140,
            "wet_standard_ppm": 569940,
        }
        cert = calibration.issue_certificate(self.conn, body, "operator")
        self.assertEqual(cert["dry_reading_ppm"], 450040)
        self.assertEqual(cert["wet_reading_ppm"], 570040)
        self.assertEqual(cert["dry_reading_percent"], "45.004")

    def test_sub_ppm_resolution_is_rejected_instead_of_silently_rounded(self):
        # 百分比四位小数恰为 1ppm 分辨率；五位小数即亚 ppm，整数模型无法表达。
        body = {**BODY, "dry_reading": "45.00405"}
        with self.assertRaises(BusinessError) as failure:
            calibration.issue_certificate(self.conn, body, "operator")
        self.assertEqual(failure.exception.status, 400)
        self.assertEqual(failure.exception.code, "invalid_field")

    def test_four_decimal_percent_is_valid_ppm_resolution(self):
        body = {**BODY, "dry_reading": "45.0040"}
        cert = calibration.issue_certificate(self.conn, body, "operator")
        self.assertEqual(cert["dry_reading_ppm"], 450040)

    def test_zero_tolerance_rejects_any_non_anchor_deviation(self):
        # 对准端必然吻合；容差收紧到 0 后，湿端 200ppm 的偏差不再被接受。
        body = {**BODY, "tolerance_ppm": 0}
        with self.assertRaises(BusinessError) as failure:
            calibration.issue_certificate(self.conn, body, "operator")
        self.assertEqual(failure.exception.code, "tolerance_exceeded")

    def test_other_end_over_tolerance_is_rejected(self):
        # 干端修正 +100ppm 后，湿端 57.024+0.010=57.034，比定值高 400ppm，超差。
        body = {**BODY, "wet_reading": "57.024"}
        with self.assertRaises(BusinessError) as failure:
            calibration.issue_certificate(self.conn, body, "operator")
        self.assertEqual(failure.exception.code, "tolerance_exceeded")

    def test_boundary_deviation_of_exactly_tolerance_is_accepted(self):
        # 湿端示值 57.004：修正后 57.014，恰比定值高 200ppm = 0.020 个百分点。
        cert = calibration.issue_certificate(self.conn, BODY, "operator")
        self.assertEqual(abs(cert["wet_deviation_ppm"]), cert["tolerance_ppm"])

    def test_repeat_issue_returns_same_certificate_number(self):
        first = calibration.issue_certificate(self.conn, BODY, "operator")
        second = calibration.issue_certificate(self.conn, BODY, "operator")
        self.assertEqual(second["certificate_no"], first["certificate_no"])
        rows = self.conn.execute(
            "SELECT COUNT(*) AS total FROM calibration_certificates "
            "WHERE loggers_ref=?", (LOGGER,)).fetchone()
        # 一张新证 + 一张出厂证。
        self.assertEqual(rows["total"], 2)

    def test_conflicting_payload_at_same_effective_moment_is_rejected(self):
        calibration.issue_certificate(self.conn, BODY, "operator")
        # 同样合法的两箱比对（湿端偏差仅 150ppm，在容差内），但湿箱定值不同
        # -> 同一支表同一生效时刻的自然键冲突且载荷不一致。
        conflicting = {**BODY, "wet_standard": "56.999"}
        with self.assertRaises(BusinessError) as failure:
            calibration.issue_certificate(self.conn, conflicting, "operator")
        self.assertEqual(failure.exception.code, "certificate_conflict")

    def test_unknown_logger_is_rejected(self):
        with self.assertRaises(BusinessError) as failure:
            calibration.issue_certificate(
                self.conn, {**BODY, "loggers": "logger-missing"}, "operator")
        self.assertEqual(failure.exception.code, "stale_reference")

    def test_lookup_by_device_and_certificate_number_replays_end_values(self):
        issued = calibration.issue_certificate(self.conn, BODY, "operator")
        by_no = calibration.inspect_certificate(
            self.conn, {"certificate_no": issued["certificate_no"]}, "viewer")
        by_device = calibration.inspect_certificate(
            self.conn, {"loggers": LOGGER}, "viewer")
        self.assertEqual(by_no["dry_reading_percent"], "45.004")
        self.assertEqual(by_device["certificate_no"], issued["certificate_no"])
        at = calibration.inspect_certificate(
            self.conn, {"loggers": LOGGER, "as_of": EFFECTIVE}, "viewer")
        self.assertEqual(at["certificate_no"], issued["certificate_no"])


class ReadingTests(BusinessCase):
    kind = "loggers"

    def _issue(self):
        return calibration.issue_certificate(self.conn, BODY, "operator")

    def test_effective_moment_uses_new_certificate(self):
        cert = self._issue()
        receipt = calibration.register_reading(
            self.conn,
            reading("r-1", "chamber-dry", EFFECTIVE, "45.004"), "operator")
        self.assertEqual(receipt["certificate_no"], cert["certificate_no"])
        self.assertEqual(receipt["correction_ppm"], 100)
        self.assertEqual(receipt["indication_percent"], "45.004")
        self.assertEqual(receipt["corrected_percent"], "45.014")

    def test_late_arriving_pre_effective_reading_keeps_factory_calibration(self):
        self._issue()
        # 测量时刻早于生效时刻，即便这条记录是事后才登记的。
        receipt = calibration.register_reading(
            self.conn,
            reading("r-old", "chamber-dry", "2026-12-11T07:59:59+08:00", "45.004"),
            "operator")
        self.assertEqual(receipt["certificate_no"],
                         calibration.factory_certificate_no(LOGGER))
        self.assertEqual(receipt["correction_ppm"], 0)
        self.assertEqual(receipt["corrected_percent"], "45.004")

    def test_temporal_choice_uses_measured_time_not_arrival_order(self):
        self._issue()
        later = "2026-12-11T10:00:00+08:00"
        second_body = {**BODY, "effective_at": later, "anchor_point": "wet"}
        second = calibration.issue_certificate(self.conn, second_body, "operator")
        # 先登记新证生效后的读数，再补登一张生效时刻之前的读数。
        new_receipt = calibration.register_reading(
            self.conn, reading("r-new", "chamber-wet", later, "57.004"), "operator")
        old_receipt = calibration.register_reading(
            self.conn,
            reading("r-backfill", "chamber-wet", "2026-12-11T08:30:00+08:00",
                    "57.004"), "operator")
        self.assertEqual(new_receipt["certificate_no"], second["certificate_no"])
        self.assertEqual(new_receipt["correction_ppm"], -100)
        self.assertEqual(old_receipt["correction_ppm"], 100)
        self.assertNotEqual(new_receipt["certificate_no"], old_receipt["certificate_no"])

    def test_each_chamber_is_capped_at_thirty_two_registrations(self):
        self._issue()
        for index in range(32):
            stamp = f"2026-12-11T08:00:{index:02d}+08:00"
            calibration.register_reading(
                self.conn,
                reading(f"dry-{index:02d}", "chamber-dry", stamp, "45.004"),
                "operator")
        with self.assertRaises(BusinessError) as failure:
            calibration.register_reading(
                self.conn,
                reading("dry-extra", "chamber-dry",
                        "2026-12-11T08:59:30+08:00", "45.004"), "operator")
        self.assertEqual(failure.exception.code, "box_capacity_reached")
        # 另一箱仍有独立额度。
        other = calibration.register_reading(
            self.conn,
            reading("wet-00", "chamber-wet", EFFECTIVE, "57.004"), "operator")
        self.assertEqual(other["reading_ref"], "wet-00")

    def test_repeat_registration_is_idempotent_but_reused_id_rejects_new_payload(self):
        self._issue()
        payload = reading("r-dup", "chamber-dry", EFFECTIVE, "45.004")
        first = calibration.register_reading(self.conn, payload, "operator")
        second = calibration.register_reading(self.conn, payload, "operator")
        self.assertEqual(second, first)
        with self.assertRaises(BusinessError) as failure:
            calibration.register_reading(
                self.conn, {**payload, "indication": "46.000"}, "operator")
        self.assertEqual(failure.exception.code, "reading_collision")

    def test_receipt_lookup_and_box_listing(self):
        self._issue()
        calibration.register_reading(
            self.conn, reading("r-a", "chamber-dry", EFFECTIVE, "45.004"), "operator")
        fetched = calibration.inspect_reading(self.conn, {"ref": "r-a"}, "viewer")
        self.assertEqual(fetched["corrected_percent"], "45.014")
        listing = calibration.list_readings(
            self.conn, {"scope": "box", "box": "chamber-dry"}, "viewer")
        self.assertEqual([row["reading_ref"] for row in listing["entries"]], ["r-a"])
        with self.assertRaises(BusinessError) as failure:
            calibration.inspect_reading(self.conn, {"ref": "missing"}, "viewer")
        self.assertEqual(failure.exception.status, 404)

    def test_timezone_is_required_for_timestamps(self):
        self._issue()
        payload = reading("r-bad", "chamber-dry", "2026-12-11T08:00:00", "45.004")
        with self.assertRaises(BusinessError) as failure:
            calibration.register_reading(self.conn, payload, "operator")
        self.assertEqual(failure.exception.code, "invalid_field")
