"""Licence metadata: coverage of every profile, record validity and the clearance rule."""
import json
import re
import unittest
from dataclasses import fields

from forge_test_support import PLUGIN_ROOT

from forge.errors import ErrorCode, ForgeError
from forge.licences import (
    LICENCE_FILE,
    LicenceClearance,
    LicenceRecord,
    assess_clearance,
    licence_for_model,
    load_licence_records,
    require_clearance,
)

PROFILE_NAMES = sorted(path.stem for path in (PLUGIN_ROOT / "models").glob("*.json"))
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def record(*, weights=True, outputs=True, verified=False) -> LicenceRecord:
    return LicenceRecord(
        weights_licence="Example licence",
        source=None,
        weights_commercial_use=weights,
        outputs_commercial_use=outputs,
        outputs_note="",
        verified=verified,
        verified_on="2026-01-01" if verified else None,
    )


class LicenceFileTest(unittest.TestCase):
    def test_every_profile_has_a_record_and_no_record_is_orphaned(self):
        self.assertEqual(sorted(load_licence_records()), PROFILE_NAMES)

    def test_every_record_has_exactly_the_documented_fields(self):
        with open(LICENCE_FILE, encoding="utf-8") as licence_file:
            stored_records = json.load(licence_file)
        expected_fields = {field.name for field in fields(LicenceRecord)}
        for model_name, stored in stored_records.items():
            self.assertEqual(set(stored), expected_fields, model_name)

    def test_verified_records_carry_a_date_and_unverified_ones_do_not(self):
        for model_name, licence in load_licence_records().items():
            with self.subTest(model=model_name):
                if licence.verified:
                    self.assertRegex(licence.verified_on, ISO_DATE)
                else:
                    self.assertIsNone(licence.verified_on)

    def test_an_unstated_licence_is_recorded_as_not_commercial(self):
        for model_name in ("krea-2", "hunyuanvideo-1.5", "wan2.2-ti2v-5b"):
            licence = licence_for_model(model_name)
            self.assertFalse(licence.weights_commercial_use, model_name)
            self.assertFalse(licence.outputs_commercial_use, model_name)
            self.assertFalse(licence.verified, model_name)

    def test_flux2_dev_is_non_commercial_and_verified(self):
        licence = licence_for_model("flux2-dev")
        self.assertFalse(licence.weights_commercial_use)
        self.assertTrue(licence.verified)
        self.assertIn("Non-Commercial", licence.weights_licence)

    def test_a_model_without_a_record_is_refused(self):
        with self.assertRaises(ForgeError) as raised:
            licence_for_model("brand-new-model", records={})
        self.assertEqual(raised.exception.code, ErrorCode.LICENCE_UNRECORDED)


class ClearanceTest(unittest.TestCase):
    def assess(self, licence, *, commercial_safe=False, opt_in=False):
        return assess_clearance(licence, commercial_safe_requested=commercial_safe, non_commercial_opt_in=opt_in)

    def test_a_commercial_model_is_cleared_with_or_without_flags(self):
        for commercial_safe in (False, True):
            for opt_in in (False, True):
                clearance = self.assess(record(), commercial_safe=commercial_safe, opt_in=opt_in)
                self.assertIs(clearance, LicenceClearance.CLEARED)

    def test_a_non_commercial_model_needs_the_opt_in(self):
        licence = record(weights=False, outputs=False)
        self.assertIs(self.assess(licence), LicenceClearance.NON_COMMERCIAL_OPT_IN_REQUIRED)
        self.assertIs(self.assess(licence, opt_in=True), LicenceClearance.CLEARED)

    def test_a_commercial_safe_request_is_refused_for_a_non_commercial_model_even_with_the_opt_in(self):
        licence = record(weights=False, outputs=False)
        self.assertIs(self.assess(licence, commercial_safe=True), LicenceClearance.COMMERCIAL_USE_REFUSED)
        self.assertIs(self.assess(licence, commercial_safe=True, opt_in=True), LicenceClearance.COMMERCIAL_USE_REFUSED)

    def test_a_commercial_safe_request_is_refused_when_only_the_outputs_are_not_cleared(self):
        licence = record(weights=True, outputs=False)
        self.assertIs(self.assess(licence, commercial_safe=True), LicenceClearance.COMMERCIAL_USE_REFUSED)
        self.assertIs(self.assess(licence), LicenceClearance.CLEARED)

    def test_each_refusal_has_its_own_error_code_and_carries_the_record(self):
        licence = record(weights=False, outputs=False)
        expected_codes = {
            LicenceClearance.NON_COMMERCIAL_OPT_IN_REQUIRED: ErrorCode.NON_COMMERCIAL_OPT_IN_REQUIRED,
            LicenceClearance.COMMERCIAL_USE_REFUSED: ErrorCode.COMMERCIAL_USE_REFUSED,
        }
        for clearance, error_code in expected_codes.items():
            with self.assertRaises(ForgeError) as raised:
                require_clearance("example", licence, clearance)
            self.assertEqual(raised.exception.code, error_code)
            self.assertEqual(raised.exception.details["licence"]["weights_commercial_use"], False)

    def test_a_cleared_assessment_raises_nothing(self):
        require_clearance("example", record(), LicenceClearance.CLEARED)


if __name__ == "__main__":
    unittest.main()
