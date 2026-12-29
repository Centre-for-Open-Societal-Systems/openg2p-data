"""Keep coded values in the ETH-OAN registry samples in their pack lists."""
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "packs" / "ETH-OAN"

# Confirmed from the Farmer Registry membership section settings: the loader
# sends primary_cooperative_name as PRIMARY_COOPERATIVE (value_code).
CODED_FIELDS = {"primary_cooperative_name": "PRIMARY_COOPERATIVE"}


class SampleCodeValuesTest(unittest.TestCase):
    def test_primary_cooperative_values_are_codes(self):
        path = PACK / "samples" / "farms.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        list_path = PACK / "domains" / "agriculture" / "primary_cooperative.json"
        codes = {item["value_code"] for item in json.loads(list_path.read_text(encoding="utf-8"))["values"]}
        errors = []
        for record in records:
            value = (record.get("membership") or {}).get("primary_cooperative_name")
            if value and value not in codes:
                errors.append(f"{path.name} record {record.get('individual_id')} field membership.primary_cooperative_name: {value!r} not in PRIMARY_COOPERATIVE")
        self.assertFalse(errors, "\n".join(errors))

    def test_coded_field_mapping_is_explicit(self):
        self.assertEqual(CODED_FIELDS["primary_cooperative_name"], "PRIMARY_COOPERATIVE")
