"""ETH-OAN's CROP_CALENDAR: one value per zone, crop and season, on real calendar days,
in a zone of the pack's own geography."""
import calendar
import json
import os
import unittest

PACK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packs", "ETH-OAN")
STAGES = ("planting", "vegetative", "maturity", "harvest")


def _load(*parts):
    with open(os.path.join(PACK, *parts), encoding="utf-8") as f:
        return json.load(f)


class CropCalendar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = _load("domains", "agriculture", "crop_calendar.json")
        areas = _load("values.json")
        areas = areas if isinstance(areas, list) else next(v for v in areas.values() if isinstance(v, list))
        cls.parent = {a["level_value_id"]: a.get("parent_level_value_id") for a in areas}

    def test_one_value_per_zone_crop_and_season(self):
        keys = [(v["attributes"]["zone"], v["attributes"]["crop"], v["attributes"]["season"]) for v in self.doc["values"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len({v["value_code"] for v in self.doc["values"]}), len(keys))

    def test_zone_is_an_admin_area_of_its_region(self):
        for v in self.doc["values"]:
            a = v["attributes"]
            self.assertEqual(self.parent.get(a["zone"]), a["region"], v["value_code"])
            self.assertEqual(self.parent.get(a["region"]), "ET", v["value_code"])

    def test_every_stage_window_is_whole_and_on_real_days(self):
        for v in self.doc["values"]:
            a = v["attributes"]
            given = [s for s in STAGES if f"{s}_start_month" in a]
            self.assertIn("planting", given, v["value_code"])
            for stage in given:
                for side in ("start", "end"):
                    month, day = a[f"{stage}_{side}_month"], a[f"{stage}_{side}_day"]
                    # A leap year, so 29 February is a real day.
                    self.assertLessEqual(day, calendar.monthrange(2024, month)[1], f"{v['value_code']} {stage} {side}")


if __name__ == "__main__":
    unittest.main()
