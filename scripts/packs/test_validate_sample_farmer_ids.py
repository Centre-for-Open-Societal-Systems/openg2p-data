"""Farmer IDs belong to the registry, not to portable sample packs."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from validate_pack import Report, check_no_farmer_ids


class SampleFarmerIdTest(unittest.TestCase):
    def check_samples(self, records):
        with TemporaryDirectory() as tmp:
            samples = Path(tmp) / "samples"
            samples.mkdir()
            (samples / "farms.json").write_text(json.dumps(records), encoding="utf-8")
            report = Report("test")
            check_no_farmer_ids(tmp, report)
            return report.errors

    def test_rejects_generated_and_legacy_farmer_ids(self):
        for value in ("FR-0123456789", "FR-012345678901"):
            with self.subTest(value=value):
                errors = self.check_samples([{"individual_id": "ETH-IND-0001", "reference": value}])
                self.assertTrue(errors)

    def test_portable_keys_and_fayda_numbers_remain_allowed(self):
        self.assertFalse(self.check_samples([
            {"individual_id": "ETH-IND-0001", "fin": "012345678901", "fan": "0123456789012345"},
        ]))

    def test_farmer_id_field_is_forbidden_regardless_of_format(self):
        self.assertTrue(self.check_samples([{"individual_id": "ETH-IND-0001", "farmer_id": None}]))
