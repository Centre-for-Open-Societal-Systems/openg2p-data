#!/usr/bin/env python3
"""Build the geography of the ETH-OAN pack: Ethiopia with the Gen 1 location codes unchanged.

    python build_eth_oan_geography.py --source sources/gen1_geography \\
        --polygons ../../packs/ETH --out ../../packs/ETH-OAN

Why the geography is built from Gen 1
-------------------------------------
ETH-OAN first re-minted Gen 1's location codes into OCHA-style P-codes (ET + two
digits per level, a child's code starting with its parent's). Gen 1 never
worked that way: its codes are labels, and the hierarchy is held by the parent
links. Re-minting collided codes (55 woredas and 10 zones) and put kebeles under
the wrong woreda, sometimes in another region. The pack now loads Gen 1 as it is:

- `level_value_id` is the Gen 1 `code`, character for character. Nothing is
  padded, prefixed or re-numbered. The parent is the Gen 1 parent link
  (`region_code`, `zone_code`, `woreda_code`).
- The only units not in Gen 1 are the country root, `ET`, which MDS needs as a
  single root, and the "Other" units (see below). No Gen 1 code is `ET` or ends
  in an "Other" suffix; the build stops if one ever does.
- `pcode` is kept equal to the id, as the pack contract (validate_pack.py)
  requires, but here it is a Gen 1 code, not an OCHA P-code. `pcode_source`
  says `Gen 1` so nobody reads it as one. Gen 1's own `pcode` column is empty.
- Codes are not required to nest. validate_pack.py skips the "child extends
  parent" rule for a pack whose manifest sets `"code_nesting": false`; every
  other check stays.

This script writes only the geography (levels.json, values.json, boundaries/,
review/, manifest.json) into --out, an existing ETH-OAN folder. Code lists,
domains, address.json, samples and the README are left alone; they come from
`build_eth_oan_pack.py --lists-only` and from hand edits.

What is taken from where
------------------------
- Hierarchy, names and codes: the four Gen 1 CSVs in --source (a PROD export,
  01_regions.csv .. 04_kebeles.csv). The manifest records their SHA-256.
- Code lists, domains, address.json and samples: not touched. The samples name
  three kebeles; their ids were changed to the Gen 1 codes by hand.
- boundaries/: OCHA polygons (--polygons, the ETH pack) re-keyed to the Gen 1
  id of the unit they were matched to. Gen 1 has no link to OCHA, so the match
  is made here, conservatively (see "Polygon matching"), and written to
  review/polygon_match.csv for a person to review. Units with no match have
  no polygon; kebeles never do (OCHA has none).

Polygon matching
----------------
A polygon is attached only when the OCHA unit's parent is the OCHA unit already
matched to the Gen 1 parent, so a child can never be drawn under the wrong
parent. Within that, a unit is matched by:
  1. `code+name`: the Gen 1 code equals the OCHA P-code (compared as written,
     no padding) AND the names are close (see NAME_RATIO). The code alone is not
     enough: reused codes are what put units under the wrong parent before.
  2. `name`: exactly one child of the matched OCHA parent has the same
     normalised name.
  3. `name+region` (woredas only, when the zone found no match): exactly one
     woreda anywhere in the matched OCHA region has the same normalised name.
     Weaker than 1 and 2, so review these first: the OCHA woreda may sit in a
     different zone than the Gen 1 one.
Anything else is left without a polygon and listed with the reason.

"Other" units
-------------
Gen 1 and its ODK form let a woreda or kebele that is not in the list be typed
("other"). A picker can offer only units, so the pack adds one "Other" woreda
under every zone and one "Other" kebele under every woreda (the "Other" woredas
included): id `<zone>_OTHER_WOREDA` and `<woreda>_OTHER_KEBELE`, so the level is
in the id; mnemonic and display name `Other`; `pcode_source` `ETH-OAN`. They have
no polygon and are not in review/.

Duplicate names
---------------
Master Data rejects two units with the same mnemonic under one parent. Gen 1
has such groups (mostly kebeles). The second and later get the code appended to
their mnemonic, as ETH-OAN does; `display_name` is unchanged.

Output is deterministic: the same inputs give a byte-identical pack.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
import os
import re
import shutil
from collections import defaultdict

LEVELS = ["country", "region", "zone", "woreda", "kebele"]
# Shown names of the levels (the mnemonic is a key, not a label), English and Amharic.
LEVEL_DISPLAY = {
    "country": {"en": "Country", "am": "አገር"},
    "region": {"en": "Region", "am": "ክልል"},
    "zone": {"en": "Zone", "am": "ዞን"},
    "woreda": {"en": "Woreda", "am": "ወረዳ"},
    "kebele": {"en": "Kebele", "am": "ቀበሌ"},
}
COUNTRY = {"id": "ET", "name": "Ethiopia"}
OWN_SOURCE = "Gen 1"
OTHER = {"name": "Other", "source": "ETH-OAN"}
# parent level -> (the level of its "Other" child, the child's id suffix)
OTHER_UNDER = {"zone": ("woreda", "_OTHER_WOREDA"), "woreda": ("kebele", "_OTHER_KEBELE")}
# Close enough to call two names the same place when the codes also agree.
NAME_RATIO = 0.75
# Words that vary between Gen 1 and OCHA without naming a different place.
NOISE = ("subcity", "zone", "ketema", "astedader", "astedadar", "town", "city",
         "special", "woreda", "wereda", "administration", "people", "peoples")
REGION_ALIASES = {"oromiya": "oromia", "ethiopiasomali": "somali", "hareri": "harari",
                  "direawa": "diredawa", "diredawaastedadar": "diredawa",
                  "benishangulgumuz": "benishangulgumuz", "southwestethiopiapeople": "southwestethiopia"}
# When two Gen 1 units propose the same OCHA unit: strongest evidence first.
METHOD_RANK = {"code+name": 0, "name": 1, "name+region": 2}
# Marks an urban unit ("Goba town", "Goba Ketema"); a rural woreda has none.
URBAN = ("town", "ketema", "astedader", "astedadar", "city", "administration")
SOURCE_FILES = ("01_regions.csv", "02_zones.csv", "03_woredas.csv", "04_kebeles.csv")


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def is_urban(name):
    s = name.lower()
    return any(w in s for w in URBAN)


def norm(name):
    s = re.sub(r"[^a-z0-9]", "", name.lower())
    for w in NOISE:
        s = s.replace(w, "")
    return REGION_ALIASES.get(s, s)


def read_source(source):
    rows = {}
    digest = hashlib.sha256()
    for fname in SOURCE_FILES:
        path = os.path.join(source, fname)
        with open(path, "rb") as fh:
            digest.update(fh.read())
        with open(path, encoding="utf-8", newline="") as fh:
            rows[fname[3:-4]] = list(csv.DictReader(fh))
    return rows, digest.hexdigest()


def gen1_units(rows):
    """[(level, code, name, parent code)] straight from the CSVs; stops on any break in the hierarchy."""
    units = []
    for r in rows["regions"]:
        units.append(("region", r["code"], r["name"], COUNTRY["id"]))
    for r in rows["zones"]:
        units.append(("zone", r["code"], r["name"], r["region_code"]))
    for r in rows["woredas"]:
        units.append(("woreda", r["code"], r["name"], r["zone_code"]))
    for r in rows["kebeles"]:
        units.append(("kebele", r["code"], r["name"], r["woreda_code"]))
    seen, level_of = set(), {COUNTRY["id"]: "country"}
    for lvl, code, _, _ in units:
        if not code or code != code.strip():
            raise SystemExit(f"{lvl} has an empty or padded code {code!r}")
        if code in seen or code == COUNTRY["id"]:
            raise SystemExit(f"code {code!r} is used twice (ids are unique across every level)")
        if any(code.endswith(suffix) for _, suffix in OTHER_UNDER.values()):
            raise SystemExit(f"{lvl} {code!r}: the code ends like the \"Other\" units this script adds")
        seen.add(code)
        level_of[code] = lvl
    for lvl, code, _, parent in units:
        want = LEVELS[LEVELS.index(lvl) - 1]
        if level_of.get(parent) != want:
            raise SystemExit(f"{lvl} {code}: parent {parent!r} is not a {want}")
    return units


def match_polygons(units, base_values, base_features):
    """{gen1 code: (ocha pcode, method, ratio)} and review rows for every region/zone/woreda."""
    ocha = {v["level_value_id"]: v for v in base_values}
    has_poly = {m: {f["properties"]["pcode"] for f in fs} for m, fs in base_features.items()}
    kids = defaultdict(list)
    for v in base_values:
        if v.get("parent_level_value_id"):
            kids[v["parent_level_value_id"]].append(v["level_value_id"])
    matched = {COUNTRY["id"]: ("ET", "root", 1.0)}
    review_by_code = {}
    for level in ("region", "zone", "woreda"):
        proposals = []  # (code, name, parent, pick, method, ratio)
        for lvl, code, name, parent in units:
            if lvl != level:
                continue
            pm = matched.get(parent)
            via_region = False
            if not pm and lvl == "woreda":
                # The zone did not match (zone names differ most between Gen 1 and OCHA):
                # fall back to the matched region, by name only, and say so.
                zone_parent = next(u[3] for u in units if u[1] == parent)
                pm = matched.get(zone_parent)
                via_region = bool(pm)
            if not pm:
                review_by_code[code] = (lvl, code, name, parent, "", "", "", "parent has no polygon")
                continue
            pcode_parent = pm[0]
            if via_region:
                cand = [w for z in kids.get(pcode_parent, []) for w in kids.get(z, []) if w in has_poly[lvl]]
            else:
                cand = [c for c in kids.get(pcode_parent, []) if c in has_poly[lvl]]
            pick, method, ratio = None, "", 0.0
            if code in cand and not via_region:
                ratio = difflib.SequenceMatcher(None, norm(name), norm(ocha[code]["level_value_mnemonic"])).ratio()
                same = norm(name) in norm(ocha[code]["level_value_mnemonic"]) or norm(ocha[code]["level_value_mnemonic"]) in norm(name)
                if ratio >= NAME_RATIO or (same and norm(name)):
                    pick, method = code, "code+name"
            if pick is None:
                same_name = [c for c in cand if norm(ocha[c]["level_value_mnemonic"]) == norm(name) and norm(name)]
                if len(same_name) == 1:
                    pick, method = same_name[0], "name+region" if via_region else "name"
                    ratio = 1.0
            if pick is None:
                why = "code matches an OCHA unit with a different name" if code in cand else "no unique match under the matched parent"
                review_by_code[code] = (lvl, code, name, parent, "", "", "", why)
                continue
            proposals.append((code, name, parent, pick, method, ratio))

        # Several Gen 1 units can propose the same OCHA unit (a town and its rural
        # woreda share a name once "Ketema" etc. are dropped). The strongest evidence
        # wins, whatever the order of the input; if two are equally strong neither gets it.
        by_pick = defaultdict(list)
        for prop in proposals:
            by_pick[prop[3]].append(prop)

        def strength(prop):
            code, name, parent, pick, method, ratio = prop
            o = ocha[pick]
            return (METHOD_RANK[method],
                    0 if is_urban(name) == is_urban(o["level_value_mnemonic"]) else 1,
                    0 if name.strip().lower() == o["level_value_mnemonic"].strip().lower() else 1,
                    0 if o.get("parent_level_value_id") == parent else 1,
                    -ratio)

        for pick, group in by_pick.items():
            group.sort(key=strength)
            best = strength(group[0])
            tied = [g for g in group if strength(g) == best]
            for g in group:
                code, name, parent, _, method, ratio = g
                if len(tied) == 1 and g is group[0]:
                    matched[code] = (pick, method, ratio)
                    why = ""
                elif g in tied:
                    why = "two Gen 1 units match this OCHA unit equally well; neither is used"
                else:
                    why = "OCHA unit already used by another Gen 1 unit"
                review_by_code[code] = (level, code, name, parent, pick, method, f"{ratio:.2f}", why)
    review = [review_by_code[code] for lvl, code, _, _ in units if lvl != "kebele"]
    return matched, review


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", required=True, help="folder with the four Gen 1 CSVs")
    ap.add_argument("--polygons", required=True, help="OCHA pack to take polygons from (packs/ETH)")
    ap.add_argument("--out", required=True, help="the ETH-OAN pack folder (packs/ETH-OAN); must already exist")
    ap.add_argument("--version", default="2026-12-24.1")
    args = ap.parse_args()

    rows, source_sha = read_source(args.source)
    units = gen1_units(rows)
    level_ids = {m: f"l{i}" for i, m in enumerate(LEVELS)}

    values = [{
        "level_value_id": COUNTRY["id"], "level_id": "l0", "level_value_mnemonic": COUNTRY["name"],
        "parent_level_value_id": None, "pcode": COUNTRY["id"], "pcode_source": OWN_SOURCE,
        "display_name": COUNTRY["name"],
    }]
    for lvl, code, name, parent in units:
        values.append({
            "level_value_id": code, "level_id": level_ids[lvl], "level_value_mnemonic": name,
            "parent_level_value_id": parent, "pcode": code, "pcode_source": OWN_SOURCE, "display_name": name,
        })
    # An "Other" woreda under every zone, then an "Other" kebele under every woreda, its own included.
    for parent_level, (child_level, suffix) in OTHER_UNDER.items():
        for parent in [v["level_value_id"] for v in values if v["level_id"] == level_ids[parent_level]]:
            code = parent + suffix
            values.append({
                "level_value_id": code, "level_id": level_ids[child_level], "level_value_mnemonic": OTHER["name"],
                "parent_level_value_id": parent, "pcode": code, "pcode_source": OTHER["source"],
                "display_name": OTHER["name"],
            })
    seen = set()
    for v in values:
        key = (v["level_id"], v["parent_level_value_id"], v["level_value_mnemonic"])
        if key in seen:
            v["level_value_mnemonic"] = f"{v['level_value_mnemonic']} ({v['level_value_id']})"
        seen.add(key)
    by_id = {v["level_value_id"]: v for v in values}

    base_values = read_json(os.path.join(args.polygons, "values.json"))
    base_features = {m: read_json(os.path.join(args.polygons, "boundaries", f"{m}.geojson"))["features"]
                     for m in LEVELS[:4]}
    matched, review = match_polygons(units, base_values, base_features)
    ocha_by_id = {v["level_value_id"]: v for v in base_values}
    # Every matched polygon is kept at every level. The manifest declares
    # boundary_coverage, so the validator accepts a parent whose children are
    # only partly drawn and still flags a parent the children overshoot.
    ocha_geom = {(m, f["properties"]["pcode"]): f for m, fs in base_features.items() for f in fs}

    if not os.path.isfile(os.path.join(args.out, "manifest.json")):
        raise SystemExit(f"{args.out}: not a pack folder; this script replaces the geography of an existing pack")
    # Only the geography is rewritten; everything else in the pack stays.
    for sub in ("boundaries", "review"):
        shutil.rmtree(os.path.join(args.out, sub), ignore_errors=True)

    write_json(os.path.join(args.out, "levels.json"), [
        {"level_id": level_ids[m], "level_mnemonic": m,
         "display": LEVEL_DISPLAY[m]["en"], "display_i18n": LEVEL_DISPLAY[m],
         "parent_level_id": level_ids[LEVELS[i - 1]] if i else None} for i, m in enumerate(LEVELS)])
    write_json(os.path.join(args.out, "values.json"), values)

    coverage = {m: 0 for m in LEVELS}
    os.makedirs(os.path.join(args.out, "boundaries"))
    for m in LEVELS[:4]:
        feats = []
        for code, (pick, _, _) in matched.items():
            if by_id[code]["level_id"] != level_ids[m] or (m, pick) not in ocha_geom:
                continue
            f = ocha_geom[(m, pick)]
            feats.append({**f, "properties": {
                "pcode": code, "area_name": by_id[code]["display_name"],
                "parent_pcode": by_id[code]["parent_level_value_id"], "level": m}})
        feats.sort(key=lambda f: f["properties"]["pcode"])
        coverage[m] = len(feats)
        with open(os.path.join(args.out, "boundaries", f"{m}.geojson"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"type": "FeatureCollection", "features": feats}, fh, ensure_ascii=False)
            fh.write("\n")

    review.sort(key=lambda r: (LEVELS.index(r[0]), r[1]))
    os.makedirs(os.path.join(args.out, "review"), exist_ok=True)
    with open(os.path.join(args.out, "review", "polygon_match.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["level", "gen1_code", "gen1_name", "gen1_parent", "gen1_parent_name",
                    "ocha_pcode", "ocha_name", "ocha_parent", "ocha_parent_name",
                    "same_code", "same_parent_code", "method", "name_ratio", "polygon_kept",
                    "reason_no_polygon", "ocha_name_at_gen1_code"])
        for lvl, code, name, parent, pick, method, ratio, why in review:
            o = ocha_by_id.get(pick, {})
            op = o.get("parent_level_value_id", "")
            # OCHA's own unit that carries this Gen 1 code, so a reader sees what the
            # code means over there even when the names disagree and no polygon was used.
            same_code_unit = ocha_by_id.get(code, {}).get("level_value_mnemonic", "")
            w.writerow([lvl, code, name, parent, by_id[parent]["level_value_mnemonic"] if parent in by_id else "",
                        pick, o.get("level_value_mnemonic", ""), op,
                        ocha_by_id.get(op, {}).get("level_value_mnemonic", ""),
                        ("yes" if pick == code else "no") if pick else "",
                        ("yes" if op == parent else "no") if pick else "",
                        method, ratio, "yes" if pick and not why else "no", why,
                        same_code_unit if not (pick and not why) else ""])

    counts = {m: sum(1 for v in values if v["level_id"] == level_ids[m]) for m in LEVELS}
    base_manifest = read_json(os.path.join(args.polygons, "manifest.json"))
    manifest_path = os.path.join(args.out, "manifest.json")
    manifest = read_json(manifest_path)
    # Keep what belongs to the lists (list_checks, licence, ...); replace what describes the geography.
    manifest.update({
        "source": "Gen 1 (ATI Odoo) PROD location lists, codes unchanged; polygons from OCHA COD-AB matched by name under a matched parent",
        "source_sha256": source_sha,
        "base_pack": "ETH",
        "base_pack_version": base_manifest.get("version"),
        "version": args.version,
        "identifier": "Gen 1 location code used as level_value_id (not an OCHA P-code; codes do not nest)",
        "code_nesting": False,
        "levels": LEVELS,
        "unit_counts": counts,
        "boundary_coverage": coverage,
    })
    write_json(manifest_path, manifest)
    print(f"ETH-OAN geography: units {counts}; polygons {coverage}")
    print(f"  review list: {os.path.join(args.out, 'review', 'polygon_match.csv')}")


if __name__ == "__main__":
    main()
