"""sources/gen1_alignment/crosswalk.csv says one thing per Gen2 code.

    python -m unittest discover -s scripts/packs
"""
import csv
import os
import unittest

CROSSWALK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources", "gen1_alignment", "crosswalk.csv")


class Crosswalk(unittest.TestCase):
    def test_a_gen2_code_that_moves_is_not_also_kept(self):
        with open(CROSSWALK, encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        moved = {(r["gen2_list"], r["old_gen2_code"]) for r in rows
                 if r["old_gen2_code"] and r["new_gen2_code"] != r["old_gen2_code"]
                 and r["action"].startswith(("RENAME", "SPLIT", "REMOVE", "MAP TO malt"))}
        kept = [(r["gen2_list"], r["old_gen2_code"]) for r in rows if r["action"] == "KEEP (Gen2 only)"]
        self.assertEqual([k for k in kept if k in moved], [])


if __name__ == "__main__":
    unittest.main()
