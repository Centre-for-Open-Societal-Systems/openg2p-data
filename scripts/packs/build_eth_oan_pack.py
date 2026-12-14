#!/usr/bin/env python3
"""Build the ETH-OAN pack: Ethiopia's current hierarchy down to kebele.

NOTE: the geography of packs/ETH-OAN is no longer built here. It is Gen 1's own
codes and parents, written by build_eth_oan_geography.py. Only `--lists-only`
is used now; a full build would overwrite the geography with the earlier,
re-minted one and is kept only as a record of how that version was made.

    python build_eth_oan_pack.py --source geo_level_values.json \\
        --base ../../packs/ETH --out ../../packs/ETH-OAN

Why a second Ethiopia pack
--------------------------
`ETH` is OCHA COD-AB: four levels (country -> region -> zone -> woreda), with
boundaries. A farmer registry in Ethiopia records the kebele as well, and it
uses the hierarchy as it stands after the 2021-2023 reorganisation: Sidama and
South West regions, the new Liyu zones, and woredas split since COD-AB was cut.
That catalog, 14 regions, 125 zones, 1,379 woredas and 19,535 kebeles, was
maintained by the OpenAgriNet farmer registry. This script turns it into a pack.
`ETH` stays untouched, and an environment chooses one with `geoSeed.countryPack`.

What is taken from where
------------------------
- Hierarchy and names come from the source catalog.
- Code lists, domains and address.json come from the base pack, so the two
  Ethiopia packs describe a farmer the same way. Lists only the farmer
  registry needs are added from eth_oan_additions/ and never replace a base
  list. eth_oan_additions/values/ adds values to a base list, never replacing
  one: Head, Gen1's head of household, which carries the head_of_household
  role the contract requires.
  eth_oan_additions/attributes/ adds per-value `attributes`, and the
  `attribute_schema` describing them, to a base list, never replacing a value:
  LIVESTOCK_SPECIES says per species whether an animal carries an ear tag and
  whether it is recorded as a flock. Each file is {"attribute_schema": ...,
  "values": {value_id: attributes}}; the build stops if a named value is
  missing or the base list already has a different attribute_schema.
  eth_oan_additions/recodes/ gives base-list values the code a deployed
  registry already stores (Gen1, the OpenAgriNet farmer registry: CROP_TEFF is
  "teff"). It runs first, on the base lists, and every reference follows it
  (x-list-ref attributes, parent_value_id, the sample people). Each file is
  {"values": {old value_id: {"value_id", "value_code", and any of
  "value_display", "sort_order", "display_i18n"}}}; the build stops if an old
  value is missing or the new id is taken. Every other addition is written with
  the new codes. eth_oan_additions/removals/ drops base-list values this pack
  does not offer ({"values": {value_id: reason}}), after everything else, and
  stops if a value is still referenced.
  An attributes/ schema may extend the base list's (more fields), never drop
  one of its fields.
  eth_oan_additions/displays/ sets the shown name of base-list values where
  OpenAgriNet's wording differs (LIVESTOCK_SPECIES GOATS reads "Goat"). Each
  file is {"values": {value_id:
  value_display}}; the build stops if a named value is missing. `ETH` keeps its
  own wording. Kebele moves out of address.json's sub_levels, because here it
  is a level.
- boundaries/ are the base pack's polygons for the units that are still the
  same unit, so every OAN registry and dashboard draws and looks up locations
  from Master Data rather than its own copy. A woreda keeps its polygon when
  its code is COD-AB's. A region or zone keeps it when, besides that, none of
  the base pack's woredas inside it has left it: a polygon is never larger than
  the unit now is. The new units (Sidama, South West, the Liyu zones, woredas
  split since 2021) and the kebeles have no polygon, so coverage is partial
  and the manifest says how partial (`boundary_coverage`).
- samples/ are the base pack's people, moved down one level: the kebele
  written in address_parts becomes the unit, geo_pcode = <woreda><kebele>.
  Master Data loads them into g2p_sample_individuals, which both the
  registry's sample data and the mock identity system seed from, so they must
  sit on units this pack has. A sample whose kebele is missing stops the build.

Identifiers
-----------
The pack contract requires the id to be the P-code, and each child's code to
extend its parent's code by two digits. The source ids were prefixed
("woreda-ET010101") and do not always nest, because woredas were re-parented
without their codes, or their kebeles' codes, changing. So:

- a unit whose bare code nests under its parent keeps that code;
- a woreda that does not nest is re-minted under its zone, with the lowest
  two-digit suffix that no unit in this pack or in the base pack uses. A new
  code can then never collide with a COD-AB unit, which would draw another
  woreda's polygon on a map;
- every kebele is re-minted as <woreda code><two-digit sequence>, ordered by
  source id. The largest woreda has 79 kebeles, so two digits are enough.

Duplicate names
---------------
Master Data rejects two units with the same mnemonic under one parent, and the
source has 155 such groups. Where exactly one unit in a group has children,
the others are leftovers of a re-parented unit (a woreda listed once under its
old code with no kebeles, and again under its new code with them). Those are
merged into the unit with children. Every other collision is kept as distinct
units with the same display_name; the second and later get the pack id
appended to their mnemonic, so only the internal key changes.

migration/id_map.csv maps every source id, merged ones included, to its pack id
for records that already store the old ids. Output is deterministic: re-running
on the same inputs gives a byte-identical pack.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
from collections import defaultdict

LEVELS = ["country", "region", "zone", "woreda", "kebele"]
SOURCE_LEVEL = {"level-region": "region", "level-zone": "zone",
                "level-woreda": "woreda", "level-kebele": "kebele"}
COUNTRY = {"pcode": "ET", "name": "Ethiopia"}
BASE_SOURCE = "OCHA COD-AB"
OWN_SOURCE = "OpenAgriNet"
# Code lists this pack adds to the base pack's, laid out as in a pack.
ADDITIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eth_oan_additions")
# Overlays on base lists, applied in place; every other file under ADDITIONS is a whole file.
LAYERS = ("values", "attributes", "displays", "recodes", "removals")


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def bare(source_id):
    return source_id.split("-", 1)[1]


def merge_leftovers(rows):
    """Drop childless duplicates of a unit that has children: {dropped id: kept id}."""
    kids = defaultdict(int)
    for r in rows:
        kids[r["parent_level_value_id"]] += 1
    groups = defaultdict(list)
    for r in rows:
        groups[(r["level_id"], r["parent_level_value_id"], r["level_value_mnemonic"])].append(r["level_value_id"])
    merged = {}
    for members in groups.values():
        alive = [m for m in members if kids[m]]
        if len(members) > 1 and len(alive) == 1:
            merged |= {m: alive[0] for m in members if m != alive[0]}
    return merged


def build_ids(rows, base_codes):
    """Return {source_id: pack_id}, walking the hierarchy top-down."""
    by_level = defaultdict(list)
    for r in rows:
        by_level[SOURCE_LEVEL[r["level_id"]]].append(r)
    ids: dict[str, str] = {}
    taken = set(base_codes)
    for lvl in LEVELS[1:]:
        for r in by_level[lvl]:
            if lvl != "kebele":
                taken.add(bare(r["level_value_id"]))

    for lvl in LEVELS[1:]:
        children = defaultdict(list)
        for r in sorted(by_level[lvl], key=lambda r: r["level_value_id"]):
            parent = ids[r["parent_level_value_id"]] if r["parent_level_value_id"] else COUNTRY["pcode"]
            children[parent].append(r)
        for parent, rs in sorted(children.items()):
            seq = 0
            for r in rs:
                code = bare(r["level_value_id"])
                if lvl != "kebele" and code.startswith(parent) and len(code) == len(parent) + 2:
                    ids[r["level_value_id"]] = code
                    continue
                while True:  # kebeles always land here; a non-nesting unit too
                    seq += 1
                    if seq > 99:
                        raise SystemExit(f"{parent}: more than 99 {lvl} children")
                    cand = f"{parent}{seq:02d}"
                    if lvl == "kebele" or cand not in taken:
                        break
                taken.add(cand)
                ids[r["level_value_id"]] = cand
    return ids


def carry_boundaries(base, values):
    """{level: features} from the base pack, for the units that are unchanged."""
    bdir = os.path.join(base, "boundaries")
    same = {v["level_value_id"]: v for v in values if v["pcode_source"] == BASE_SOURCE}
    level_of = {f"l{i}": m for i, m in enumerate(LEVELS)}
    layers = {m: read_json(os.path.join(bdir, f"{m}.geojson"))["features"]
              for m in LEVELS if os.path.exists(os.path.join(bdir, f"{m}.geojson"))}
    kept_woredas = {f["properties"]["pcode"] for f in layers.get("woreda", [])
                    if f["properties"]["pcode"] in same
                    and level_of[same[f["properties"]["pcode"]]["level_id"]] == "woreda"}
    base_woredas = {f["properties"]["pcode"] for f in layers.get("woreda", [])}
    out = {}
    for m, features in layers.items():
        kept = []
        for f in features:
            unit = same.get(f["properties"]["pcode"])
            if not unit or level_of[unit["level_id"]] != m:
                continue
            code = unit["level_value_id"]
            if m == "woreda" and code not in kept_woredas:
                continue
            if m in ("region", "zone") and any(w.startswith(code) and w not in kept_woredas for w in base_woredas):
                continue
            props = dict(f["properties"])
            props["area_name"] = unit["display_name"]
            props["parent_pcode"] = unit["parent_level_value_id"]
            kept.append({**f, "properties": props})
        out[m] = kept
    return out


def apply_attributes(out):
    """Add per-value attributes from eth_oan_additions/attributes/ to base lists."""
    attrs_dir = os.path.join(ADDITIONS, "attributes")
    for dirpath, _, files in os.walk(attrs_dir):
        for name in sorted(files):
            rel = os.path.relpath(os.path.join(dirpath, name), attrs_dir)
            dest = os.path.join(out, rel)
            if not os.path.exists(dest):
                raise SystemExit(f"{rel}: the base pack has no such list to add attributes to")
            doc = read_json(dest)
            overlay = read_json(os.path.join(dirpath, name))
            have = doc.get("attribute_schema")
            if have is not None and have != overlay["attribute_schema"]:
                dropped = set((have.get("properties") or {})) - set((overlay["attribute_schema"].get("properties") or {}))
                if dropped:
                    raise SystemExit(f"{rel}: the attribute_schema drops the base list's {', '.join(sorted(dropped))}")
            by_id = {v["value_id"]: v for v in doc["values"]}
            for value_id in overlay["values"]:
                if value_id not in by_id:
                    raise SystemExit(f"{rel}: the base list has no value {value_id}")
            doc["attribute_schema"] = overlay["attribute_schema"]
            for value_id, attributes in overlay["values"].items():
                by_id[value_id]["attributes"] = attributes
            # A value may go without attributes only when the schema requires none.
            missing = [v["value_id"] for v in doc["values"] if "attributes" not in v] \
                if (overlay["attribute_schema"] or {}).get("required") else []
            if missing:
                raise SystemExit(f"{rel}: no attributes for {', '.join(missing)}")
            write_json(dest, doc)


def _list_docs(out):
    docs = {}
    for sub in ("codelists", "domains"):
        for dirpath, _, files in os.walk(os.path.join(out, sub)):
            for name in files:
                if name.endswith(".json"):
                    path = os.path.join(dirpath, name)
                    docs[read_json(path)["attribute_id"]] = path
    return docs


def _list_refs(schema, path=()):
    """(attribute path, list id) for every x-list-ref in an attribute_schema."""
    if isinstance(schema, dict):
        if "x-list-ref" in schema:
            yield path, schema["x-list-ref"]
        for key, sub in (schema.get("properties") or {}).items():
            yield from _list_refs(sub, path + (key,))


def apply_recodes(out):
    """Give base-list values their deployed codes; returns {list_id: {old: new}}."""
    recodes_dir = os.path.join(ADDITIONS, "recodes")
    renames = {}
    for dirpath, _, files in os.walk(recodes_dir):
        for name in sorted(files):
            rel = os.path.relpath(os.path.join(dirpath, name), recodes_dir)
            dest = os.path.join(out, rel)
            if not os.path.exists(dest):
                raise SystemExit(f"{rel}: the base pack has no such list to recode")
            doc = read_json(dest)
            by_id = {v["value_id"]: v for v in doc["values"]}
            rn = {}
            for old, new in read_json(os.path.join(dirpath, name))["values"].items():
                if old not in by_id:
                    raise SystemExit(f"{rel}: the base list has no value {old}")
                if new["value_id"] != old and new["value_id"] in by_id:
                    raise SystemExit(f"{rel}: {old} -> {new['value_id']}, which the base list already has")
                by_id[old].update(new)
                rn[old] = new["value_id"]
            for v in doc["values"]:
                if v.get("parent_value_id") in rn:
                    v["parent_value_id"] = rn[v["parent_value_id"]]
            write_json(dest, doc)
            renames[doc["attribute_id"]] = rn
    # Values of other base lists that point at a recoded value follow it.
    for path in _list_docs(out).values():
        doc, changed = read_json(path), False
        for attr_path, target in _list_refs(doc.get("attribute_schema") or {}):
            rn = renames.get(target)
            if not rn or len(attr_path) != 1:
                continue
            for v in doc["values"]:
                a = v.get("attributes") or {}
                val = a.get(attr_path[0])
                if isinstance(val, str) and val in rn:
                    a[attr_path[0]], changed = rn[val], True
                elif isinstance(val, list) and any(x in rn for x in val):
                    a[attr_path[0]], changed = [rn.get(x, x) for x in val], True
        if changed:
            write_json(path, doc)
    return renames


def apply_removals(out):
    """Drop base-list values this pack does not offer; none may still be referenced."""
    removals_dir = os.path.join(ADDITIONS, "removals")
    gone = {}
    for dirpath, _, files in os.walk(removals_dir):
        for name in sorted(files):
            rel = os.path.relpath(os.path.join(dirpath, name), removals_dir)
            dest = os.path.join(out, rel)
            if not os.path.exists(dest):
                raise SystemExit(f"{rel}: the base pack has no such list to remove values from")
            doc = read_json(dest)
            drop = set(read_json(os.path.join(dirpath, name))["values"])
            missing = drop - {v["value_id"] for v in doc["values"]}
            if missing:
                raise SystemExit(f"{rel}: the base list has no value {', '.join(sorted(missing))}")
            doc["values"] = [v for v in doc["values"] if v["value_id"] not in drop]
            write_json(dest, doc)
            gone[doc["attribute_id"]] = drop
    for path in _list_docs(out).values():
        doc = read_json(path)
        for attr_path, target in _list_refs(doc.get("attribute_schema") or {}):
            for v in doc["values"]:
                val = (v.get("attributes") or {}).get(attr_path[0]) if len(attr_path) == 1 else None
                for x in (val if isinstance(val, list) else [val]):
                    if x in gone.get(target, ()):
                        raise SystemExit(f"{doc['attribute_id']} {v['value_id']} still points at removed {target} {x}")


# The sample people's relationship in Gen1's terms, where it is no recode: the
# head is Head (the value carrying the head_of_household role; ETH has none and
# the base samples say SELF), and Gen1 records a spouse or child by gender.
SAMPLE_RELATIONSHIP = {
    "SELF": "Head",
    "SPOUSE": {"Male": "Husband - Head", "Female": "Wife - Head"},
    "CHILD": {"Male": "Son", "Female": "Daughter"},
}


# A Fayda ID is the 16-digit FAN, which the registries require; the base samples carry
# a 12-digit number. It stays as the FAN's last 12 digits, so loads made with it still match.
SAMPLE_FAN_PREFIX = "6000"


def recode_samples(out, renames):
    """Coded fields of the sample people follow the recodes of their own list."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import validate_pack as vp
    sections = {**vp.FARM_CODED, **vp.CROP_CODED, **vp.LIVESTOCK_CODED}
    flat = {"individuals.json": vp.SAMPLE_CODED["individuals"], "households.json": vp.SAMPLE_CODED["households"]}

    def recode(val, list_id):
        rn = renames.get(list_id) or {}
        if isinstance(val, list):
            return [recode(x, list_id) for x in val]
        return rn.get(val, val) if isinstance(val, str) else val

    def rewrite(x, fmap=None):
        if isinstance(x, dict):
            return {k: (rewrite(v, sections[k]) if k in sections and isinstance(v, (dict, list))
                        else rewrite(recode(v, fmap[k])) if fmap and k in fmap else rewrite(v, fmap))
                    for k, v in x.items()}
        if isinstance(x, list):
            return [rewrite(v, fmap) for v in x]
        return x

    for name in ("individuals.json", "households.json"):
        path = os.path.join(out, "samples", name)
        if os.path.exists(path):
            write_json(path, rewrite(read_json(path), flat[name]))
    path = os.path.join(out, "samples", "individuals.json")
    if os.path.exists(path):
        people = read_json(path)
        for person in people:
            if len(person.get("national_id") or "") == 12:
                person["national_id"] = SAMPLE_FAN_PREFIX + person["national_id"]
            moves = SAMPLE_RELATIONSHIP.get(person.get("relationship_to_head"))
            if moves:
                person["relationship_to_head"] = moves if isinstance(moves, str) else moves[person["gender"]]
        write_json(path, people)


def apply_displays(out):
    """Set value_display of base-list values from eth_oan_additions/displays/."""
    displays_dir = os.path.join(ADDITIONS, "displays")
    for dirpath, _, files in os.walk(displays_dir):
        for name in sorted(files):
            rel = os.path.relpath(os.path.join(dirpath, name), displays_dir)
            dest = os.path.join(out, rel)
            if not os.path.exists(dest):
                raise SystemExit(f"{rel}: the base pack has no such list to rename values in")
            doc = read_json(dest)
            by_id = {v["value_id"]: v for v in doc["values"]}
            for value_id, display in read_json(os.path.join(dirpath, name))["values"].items():
                if value_id not in by_id:
                    raise SystemExit(f"{rel}: the base list has no value {value_id}")
                by_id[value_id]["value_display"] = display
            write_json(dest, doc)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", help="source catalog (geo_level_values.json); not needed with --lists-only")
    ap.add_argument("--base", required=True, help="base Ethiopia pack (packs/ETH)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--version", default="2026-10-24")
    ap.add_argument("--lists-only", action="store_true",
                    help="rebuild code lists, domains and samples from --base and eth_oan_additions/, "
                         "keeping the geography already in --out (the source catalog is not in this repo)")
    args = ap.parse_args()
    if not args.lists_only and not args.source:
        ap.error("--source is required unless --lists-only")

    if args.lists_only:
        values = read_json(os.path.join(args.out, "values.json"))
        # Hand-written READMEs inside the list folders survive, as the pack README does.
        kept_readmes = {}
        for sub in ("codelists", "domains"):
            for dirpath, _, files in os.walk(os.path.join(args.out, sub)):
                for name in files:
                    if name == "README.md":
                        path = os.path.join(dirpath, name)
                        kept_readmes[path] = open(path, encoding="utf-8").read()
            shutil.rmtree(os.path.join(args.out, sub), ignore_errors=True)
        for dirpath, _, files in os.walk(ADDITIONS):  # whole-file additions are copied again below
            if os.path.relpath(dirpath, ADDITIONS).split(os.sep)[0] in LAYERS:
                continue
            for name in files:
                rel = os.path.relpath(os.path.join(dirpath, name), ADDITIONS)
                if os.path.exists(os.path.join(args.out, rel)):
                    os.remove(os.path.join(args.out, rel))
    else:
        with open(args.source, "rb") as fh:
            raw = fh.read()
        source_rows = json.loads(raw)
        merged = merge_leftovers(source_rows)
        rows = [r for r in source_rows if r["level_value_id"] not in merged]
        base_values = read_json(os.path.join(args.base, "values.json"))
        base_by_code = {v["level_value_id"]: v for v in base_values}
        base_depth = {lv["level_id"]: i for i, lv in enumerate(read_json(os.path.join(args.base, "levels.json")))}

        ids = build_ids(rows, base_by_code)
        ids |= {old: ids[kept] for old, kept in merged.items()}
        level_ids = {m: f"l{i}" for i, m in enumerate(LEVELS)}

        values = [{
            "level_value_id": COUNTRY["pcode"], "level_id": "l0",
            "level_value_mnemonic": COUNTRY["name"], "parent_level_value_id": None,
            "pcode": COUNTRY["pcode"], "pcode_source": BASE_SOURCE, "display_name": COUNTRY["name"],
        }]
        for r in rows:
            lvl = SOURCE_LEVEL[r["level_id"]]
            pid = ids[r["level_value_id"]]
            same_unit = pid == bare(r["level_value_id"]) and pid in base_by_code \
                and base_depth.get(base_by_code[pid]["level_id"]) == LEVELS.index(lvl)
            values.append({
                "level_value_id": pid,
                "level_id": level_ids[lvl],
                "level_value_mnemonic": r["level_value_mnemonic"],
                "parent_level_value_id": ids[r["parent_level_value_id"]] if r["parent_level_value_id"] else COUNTRY["pcode"],
                "pcode": pid,
                "pcode_source": BASE_SOURCE if same_unit else OWN_SOURCE,
                "display_name": r["display_name"],
            })
        values.sort(key=lambda v: (int(v["level_id"][1:]), v["level_value_id"]))
        seen = set()
        for v in values:
            key = (v["level_id"], v["parent_level_value_id"], v["level_value_mnemonic"])
            if key in seen:
                v["level_value_mnemonic"] = f"{v['level_value_mnemonic']} ({v['level_value_id']})"
            seen.add(key)

        # The manifest's hand-kept list checks (names kept from Gen1) survive a rebuild.
        old_manifest = os.path.join(args.out, "manifest.json")
        list_checks = read_json(old_manifest).get("list_checks") if os.path.exists(old_manifest) else None
        readme = os.path.join(args.out, "README.md")  # hand-written, survives a rebuild
        readme_text = open(readme, encoding="utf-8").read() if os.path.exists(readme) else None
        if os.path.isdir(args.out):
            shutil.rmtree(args.out)
        if readme_text is not None:
            os.makedirs(args.out)
            with open(readme, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(readme_text)
        write_json(os.path.join(args.out, "levels.json"), [
            {"level_id": level_ids[m], "level_mnemonic": m,
             "parent_level_id": level_ids[LEVELS[i - 1]] if i else None}
            for i, m in enumerate(LEVELS)])
        write_json(os.path.join(args.out, "values.json"), values)

        counts = {m: sum(1 for v in values if v["level_id"] == level_ids[m]) for m in LEVELS}
        boundaries = carry_boundaries(args.base, values)
        os.makedirs(os.path.join(args.out, "boundaries"))
        for m, features in boundaries.items():
            # One line, as the base pack writes them: these are data, not reading.
            with open(os.path.join(args.out, "boundaries", f"{m}.geojson"), "w", encoding="utf-8", newline="\n") as fh:
                json.dump({"type": "FeatureCollection", "features": features}, fh, ensure_ascii=False)
                fh.write("\n")
        base_manifest = read_json(os.path.join(args.base, "manifest.json"))
        write_json(os.path.join(args.out, "manifest.json"), {
            "country": "ETH",
            "synthetic": False,
            "source": f"{OWN_SOURCE} farmer registry location catalog; codes reused from {BASE_SOURCE} where the unit is unchanged",
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "base_pack": "ETH",
            "base_pack_version": base_manifest.get("version"),
            "license": base_manifest["license"],
            "license_note": base_manifest.get("license_note"),
            "version": args.version,
            "identifier": "P-code used as level_value_id",
            "levels": LEVELS,
            "unit_counts": counts,
            # Units with a polygon, per level; the rest have none (see the docstring).
            "boundary_coverage": {m: len(boundaries.get(m, [])) for m in LEVELS},
            **({"list_checks": list_checks} if list_checks else {}),
        })


    for sub in ("codelists", "domains"):
        src = os.path.join(args.base, sub)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(args.out, sub))
    # Deployed codes first, on the base lists, so every addition below uses them.
    renames = apply_recodes(args.out)
    # Lists only the farmer registry needs are added on top. They never replace
    # a base list, so both Ethiopia packs keep describing a farmer the same way.
    for dirpath, _, files in os.walk(ADDITIONS):
        if os.path.relpath(dirpath, ADDITIONS).split(os.sep)[0] in LAYERS:
            continue
        for name in files:
            rel = os.path.relpath(os.path.join(dirpath, name), ADDITIONS)
            dest = os.path.join(args.out, rel)
            if os.path.exists(dest):
                raise SystemExit(f"{rel}: the base pack already has this list")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(os.path.join(dirpath, name), dest)
    # Values a base list lacks but the pack contract needs, such as the value
    # that carries a role. Added, never replacing one: a base value with the
    # same id stops the build, so the addition is dropped once ETH has it.
    values_dir = os.path.join(ADDITIONS, "values")
    for dirpath, _, files in os.walk(values_dir):
        for name in files:
            rel = os.path.relpath(os.path.join(dirpath, name), values_dir)
            dest = os.path.join(args.out, rel)
            if not os.path.exists(dest):
                raise SystemExit(f"{rel}: the base pack has no such list to add values to")
            doc = read_json(dest)
            have = {v["value_id"] for v in doc["values"]}
            for value in read_json(os.path.join(dirpath, name))["values"]:
                if value["value_id"] in have:
                    raise SystemExit(f"{rel}: the base pack already has {value['value_id']}; drop the addition")
                doc["values"].append(value)
            doc["values"].sort(key=lambda v: v.get("sort_order", 0))
            write_json(dest, doc)
    apply_attributes(args.out)
    apply_displays(args.out)
    apply_removals(args.out)
    address =read_json(os.path.join(args.base, "address.json"))
    address["sub_levels"] = [s for s in address["sub_levels"] if s["id"] != "kebele"]
    address["lines"] = ["House {house_number}"]
    write_json(os.path.join(args.out, "address.json"), address)

    if args.lists_only:
        for path, text in kept_readmes.items():
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
    units = {v["level_value_id"] for v in values}
    # The sample people come from the base pack on a full build; --lists-only keeps the
    # ones in --out (they may have been edited there) and only recodes them.
    for kind in (() if args.lists_only else ("individuals", "households")):
        recs = read_json(os.path.join(args.base, "samples", f"{kind}.json"))
        for rec in recs:
            parts = dict(rec.get("address_parts") or {})
            kebele = rec["geo_pcode"] + parts.pop("kebele", "")
            if kebele not in units:
                raise SystemExit(f"sample {rec.get(kind[:-1] + '_id')}: no unit {kebele} in this pack")
            rec["geo_pcode"] = kebele
            rec["address_parts"] = parts
        write_json(os.path.join(args.out, "samples", f"{kind}.json"), recs)
    recode_samples(args.out, renames)
    if args.lists_only:
        print(f"ETH-OAN lists rebuilt; recoded {sum(len(r) for r in renames.values())} values in {len(renames)} lists")
        return

        os.makedirs(os.path.join(args.out, "migration"))
        with open(os.path.join(args.out, "migration", "id_map.csv"), "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["source_id", "pack_id", "level", "change"])
            for r in sorted(source_rows, key=lambda r: r["level_value_id"]):
                sid = r["level_value_id"]
                change = "merged" if sid in merged else "reminted" if ids[sid] != bare(sid) else "none"
                w.writerow([sid, ids[sid], SOURCE_LEVEL[r["level_id"]], change])

        remint = defaultdict(int)
        for r in rows:
            if ids[r["level_value_id"]] != bare(r["level_value_id"]):
                remint[SOURCE_LEVEL[r["level_id"]]] += 1
        print(f"ETH-OAN: {counts}; re-minted {dict(remint)}; merged {len(merged)} leftover duplicates")


if __name__ == "__main__":
    main()
