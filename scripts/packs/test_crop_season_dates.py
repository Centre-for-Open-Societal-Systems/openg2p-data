"""Every CROP_SEASON value in ETH-OAN carries a window of real calendar days."""
import calendar
import json
import os
import unittest

PACK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packs", "ETH-OAN")


class CropSeasonDates(unittest.TestCase):
    def test_each_season_has_a_real_start_and_end_day(self):
        with open(os.path.join(PACK, "domains", "agriculture", "crop_season.json"), encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual({v["value_code"] for v in doc["values"]},
                         {"SEASON_MEHER", "SEASON_BELG", "SEASON_IRRIGATION"})
        for value in doc["values"]:
            dates = value["attributes"]
            for side in ("start", "end"):
                month, day = dates[f"{side}_month"], dates[f"{side}_day"]
                # A leap year, so 29 February is a real day for a season that starts or ends on it.
                self.assertLessEqual(day, calendar.monthrange(2024, month)[1], f"{value['value_code']} {side}")


if __name__ == "__main__":
    unittest.main()
