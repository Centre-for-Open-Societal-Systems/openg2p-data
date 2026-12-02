#!/usr/bin/env python3
"""Align the ETH-OAN pack with Gen1 (farmer profile production) codes and names.

Every Gen1 value ends up in the pack with its Gen1 code and Gen1 name; values only
Gen2 has are kept. Run it after build_eth_oan_pack.py, then validate_pack.py:

    python3 apply_gen1_alignment.py ../../packs/ETH-OAN sources/gen1_alignment/plan.json
    python3 validate_pack.py ../../packs/ETH-OAN

The plan (sources/gen1_alignment/plan.json) is built from the Gen1 export and the
Gen1 vs Gen2 comparison by gen1-gen2-migration/scripts/build_mapping.py; the
reviewed per-value mapping is 01_gen1_gen2_mapping_review.xlsx.

Master Data keeps versions: loading the changed pack opens a new version of each
changed list and of the geography; the previous version stays readable. A renamed
code gets a new value_id (published codes never change), so the loader retires
the old entry and adds the new one.

Safe to re-run: a rename whose old code is gone and whose new code exists is
treated as done.
"""
import csv
import json
import os
import sys

PACK, PLAN = sys.argv[1], sys.argv[2]
plan = json.load(open(PLAN))
CHANGE_NOTE = "Gen1 alignment (Gen1 farmer profile production export, 24 Nov 2026)"

# Lists the pack does not have yet: where they go and what they are called.
NEW_LIST_HOME = {
    "PRIMARY_COOPERATIVE": "domains/agriculture",
    "COOPERATIVE_UNION": "domains/agriculture",
    "CROP_DISEASE": "domains/agriculture",
    "ILLNESS_TYPE": "domains/agriculture",
    "IRRIGATION_TYPE": "domains/agriculture",
    "YES_NO": "codelists",
    "MEMBERSHIP_STATUS": "codelists",
    "GEO_REGION_ISO_CODE": "codelists",
}
NEW_LIST_TEXT = {
    "PRIMARY_COOPERATIVE": "Primary cooperatives from Gen1 (code = Gen1 code, which is the cooperative name).",
    "COOPERATIVE_UNION": "Cooperative unions from Gen1 (code = Gen1 code, which is the union name).",
    "CROP_DISEASE": "Crop diseases: the generic groups already in Master Data plus every Gen1 crop illness type.",
    "ILLNESS_TYPE": "Gen1 illness type: whether an illness affects crops or animals.",
    "IRRIGATION_TYPE": "Gen1 farmer irrigation types.",
    "YES_NO": "Yes / No answers used by Gen1 farmer profile questions.",
    "MEMBERSHIP_STATUS": "Gen1 group membership status.",
    "GEO_REGION_ISO_CODE": "ISO 3166-2 code of each region (Gen1 regions.iso_code); attribute 'region' is the geography code.",
}
NEW_LIST_DISPLAY = dict(plan.get("new_lists", {}), CROP_DISEASE="Crop disease",
                        GEO_REGION_ISO_CODE="Region ISO code")
JSON_TYPE = {bool: "boolean", int: "integer", float: "number", str: "string"}


def write_json(path, doc):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")


# ------------------------------------------------------------- code lists ----
docs, paths = {}, {}
for rel in ("codelists", "domains/agriculture"):
    for fn in sorted(os.listdir(os.path.join(PACK, rel))):
        if fn.endswith(".json"):
            p = os.path.join(PACK, rel, fn)
            d = json.load(open(p))
            docs[d["attribute_id"]], paths[d["attribute_id"]] = d, p


def new_list(list_id, seed=None):
    doc = {"attribute_id": list_id, "attribute_code": list_id,
           "attribute_display": NEW_LIST_DISPLAY.get(list_id, list_id.replace("_", " ").capitalize()),
           "description": NEW_LIST_TEXT.get(list_id, ""), "is_hierarchical": False, "values": []}
    for v in (seed or {}).get("values", []):
        doc["values"].append({k: v[k] for k in ("value_id", "value_code", "value_display", "sort_order") if k in v})
    docs[list_id] = doc
    paths[list_id] = os.path.join(PACK, NEW_LIST_HOME.get(list_id, "domains/agriculture"), f"{list_id.lower()}.json")
    return doc


def ensure_schema(doc, attrs):
    """Typed attributes need their property in attribute_schema (additionalProperties is false)."""
    if not attrs:
        return
    schema = doc.get("attribute_schema") or {"type": "object", "properties": {}, "additionalProperties": False}
    props = schema.setdefault("properties", {})
    for k, v in attrs.items():
        if k not in props:
            props[k] = {"type": JSON_TYPE.get(type(v), "string"), "title": k.replace("_", " ").capitalize(),
                        "description": "From Gen1"}
    doc["attribute_schema"] = schema


renames = {}  # list -> {old code: new code}
stats = {}
crop_category_by_name = {}
for ch in plan["lists"].get("CROP_COMMODITY", []):
    if ch["attrs"].get("category"):
        crop_category_by_name[ch["name"].lower()] = ch["attrs"]["category"]

for list_id, changes in plan["lists"].items():
    doc = docs.get(list_id) or new_list(list_id, plan.get("crop_disease_seed") if list_id == "CROP_DISEASE" else None)
    by_code = {v["value_code"]: v for v in doc["values"]}
    next_sort = max([v.get("sort_order") or 0 for v in doc["values"]] + [0]) + 1
    rn = renames.setdefault(list_id, {})
    st = stats.setdefault(list_id, {"renamed": 0, "renamed_done_before": 0, "name_updated": 0, "added": 0,
                                    "unchanged": 0, "skipped": 0})
    for ch in changes:
        action, old, code, name, attrs = ch["action"], ch["old"], ch["code"], ch["name"], dict(ch["attrs"])
        if list_id == "CROP_COMMODITY" and action == "ADD" and not attrs.get("category"):
            attrs["category"] = crop_category_by_name.get(name.lower(), "cereals")
        if action.startswith("SAME CODE") or action.startswith("DECIDE") or action.startswith("CONFLICT"):
            st["skipped"] += 1
            continue
        ensure_schema(doc, attrs)
        if action.startswith("RENAME"):
            v = by_code.get(old)
            if v is None and code in by_code:
                st["renamed_done_before"] += 1
                v = by_code[code]
            elif v is None:
                raise SystemExit(f"{list_id}: cannot rename {old} -> {code}: {old} not in the pack")
            else:
                del by_code[old]
                st["renamed"] += 1
            rn[old] = code
            v["value_id"] = code
            v["value_code"] = code
            v["value_display"] = name
            by_code[code] = v
        elif action in ("UPDATE NAME", "NO CHANGE"):
            v = by_code[code]
            st["name_updated" if v.get("value_display") != name else "unchanged"] += 1
            v["value_display"] = name
        elif action == "ADD":
            v = by_code.get(code)
            if v is None:
                v = {"value_id": code, "value_code": code, "value_display": name, "sort_order": next_sort}
                next_sort += 1
                doc["values"].append(v)
                by_code[code] = v
                st["added"] += 1
            else:
                v["value_display"] = name
        else:
            raise SystemExit(f"{list_id}: unknown action {action}")
        if attrs:
            v.setdefault("attributes", {}).update(attrs)

# Region ISO codes (Gen1 regions.iso_code): MDS geography holds no extra fields,
# so they live in their own small lookup.
iso = plan.get("region_iso") or {}
if iso:
    doc = docs.get("GEO_REGION_ISO_CODE") or new_list("GEO_REGION_ISO_CODE")
    doc["attribute_schema"] = {"type": "object", "properties": {"region": {
        "type": "string", "title": "Region", "description": "Geography code of the region (Gen1 code)"}},
        "required": ["region"], "additionalProperties": False}
    have = {v["value_code"] for v in doc["values"]}
    for i, (region, code) in enumerate(sorted(iso.items(), key=lambda kv: kv[1]), start=1):
        if code and code not in have:
            doc["values"].append({"value_id": code, "value_code": code, "value_display": code, "sort_order": i,
                                  "attributes": {"region": region}})

# Follow renames into references: x-list-ref attributes and parent_value_id.
def list_refs(schema, path=()):
    if isinstance(schema, dict):
        if "x-list-ref" in schema:
            yield path, schema["x-list-ref"]
        for k, v in schema.get("properties", {}).items():
            yield from list_refs(v, path + (k,))


ref_updates = 0
for list_id, doc in docs.items():
    for path, target in list(list_refs(doc.get("attribute_schema") or {})):
        rn = renames.get(target) or {}
        if not rn or len(path) != 1:
            continue
        for v in doc["values"]:
            a = v.get("attributes") or {}
            val = a.get(path[0])
            if isinstance(val, str) and val in rn:
                a[path[0]] = rn[val]
                ref_updates += 1
            elif isinstance(val, list):
                a[path[0]] = [rn.get(x, x) for x in val]
    rn = renames.get(list_id) or {}
    for v in doc["values"]:
        if v.get("parent_value_id") in rn:
            v["parent_value_id"] = rn[v["parent_value_id"]]
            ref_updates += 1

for list_id, doc in docs.items():
    ids = [v["value_id"] for v in doc["values"]]
    if len(ids) != len(set(ids)):
        raise SystemExit(f"{list_id}: duplicate value_id after alignment")
    write_json(paths[list_id], doc)

# --------------------------------------------------------------- geography ----
values_path = os.path.join(PACK, "values.json")
old_values = {v["level_value_id"]: v for v in json.load(open(values_path))}
geo_rn = plan["geo"]["renamed"]          # old id -> Gen1 code
old_of = {new: old for old, new in geo_rn.items()}
units = plan["geo"]["units"]             # code -> {name, parent, level}
order = {"l0": 0, "l1": 1, "l2": 2, "l3": 3, "l4": 4}
new_values = []
geo_stats = {"renamed": 0, "name_updated": 0, "added": 0, "kept": 0}
for code, u in sorted(units.items(), key=lambda kv: (order[kv[1]["level"]], kv[0])):
    # A Gen1 unit starts from the Gen2 unit it renames; a Gen2-only unit from
    # itself. A code whose old unit was renamed away to another Gen1 code is a
    # NEW unit, never a copy of that old one.
    if code in old_of:
        base = old_values.get(old_of[code])
    elif code in old_values and code not in geo_rn:
        base = old_values[code]
    else:
        base = None
    if base is None:
        v = {"level_value_id": code, "level_id": u["level"], "level_value_mnemonic": u["name"],
             "parent_level_value_id": u["parent"], "display_name": u["name"]}
        geo_stats["added"] += 1
    else:
        v = dict(base)
        was = v["level_value_id"]
        if was != code:
            geo_stats["renamed"] += 1
        elif code in old_of or v.get("level_value_mnemonic") != u["name"]:
            geo_stats["name_updated" if v.get("level_value_mnemonic") != u["name"] else "kept"] += 1
        else:
            geo_stats["kept"] += 1
        v["level_value_id"] = code
        v["level_id"] = u["level"]
        v["parent_level_value_id"] = u["parent"]
        if code in old_of or was != code:   # a Gen1 unit: Gen1 name
            v["level_value_mnemonic"] = u["name"]
            v["display_name"] = u["name"]
        if v.get("pcode") and v["pcode"] != code:  # the P-code contract: pcode is the id
            v.pop("pcode", None)
            v.pop("pcode_source", None)
    new_values.append(v)

# Master Data refuses two units with the same name under one parent (G2P-CAT-409),
# and Gen1 has such kebeles (e.g. two "3" in woreda 140303). Same convention as
# build_eth_oan_pack.py: every unit is kept, the second and later ones carry their
# code in level_value_mnemonic; display_name stays the Gen1 name.
seen_names, deduped = {}, 0
for v in new_values:
    key = (v["level_id"], v.get("parent_level_value_id"), v["level_value_mnemonic"])
    if key in seen_names:
        v["level_value_mnemonic"] = f"{v['level_value_mnemonic']} ({v['level_value_id']})"
        deduped += 1
    seen_names[(v["level_id"], v.get("parent_level_value_id"), v["level_value_mnemonic"])] = v["level_value_id"]
geo_stats["duplicate_names_suffixed"] = deduped
write_json(values_path, new_values)
geo_map = {o: n for o, n in geo_rn.items()}

# Boundaries: a renamed unit keeps its polygon under its new code.
coverage = {}
levels = {lv["level_id"]: lv["level_mnemonic"] for lv in json.load(open(os.path.join(PACK, "levels.json")))}
final_ids = {v["level_value_id"] for v in new_values}
bdir = os.path.join(PACK, "boundaries")
for lid, m in levels.items():
    path = os.path.join(bdir, f"{m}.geojson")
    if not os.path.exists(path):
        coverage[m] = 0
        continue
    fc = json.load(open(path))
    keep = []
    for f in fc.get("features", []):
        pc = f.get("properties", {}).get("pcode")
        pc = geo_map.get(pc, pc)
        if pc in final_ids:
            f["properties"]["pcode"] = pc
            keep.append(f)
    fc["features"] = keep
    coverage[m] = len(keep)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(fc, fh, ensure_ascii=False, separators=(",", ":"))

# id_map.csv: source ids now point at the Gen1-aligned pack ids.
idmap = os.path.join(PACK, "migration", "id_map.csv")
if os.path.exists(idmap):
    rows = list(csv.reader(open(idmap)))
    for r in rows[1:]:
        if len(r) > 1 and r[1] in geo_map:
            r[1] = geo_map[r[1]]
    with open(idmap, "w", newline="") as f:
        csv.writer(f).writerows(rows)

# Samples: each coded field follows the renames of ITS OWN list (the field ->
# list tables are validate_pack.py's), and every place follows the geo renames.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate_pack as vp  # noqa: E402

SECTIONS = {**vp.FARM_CODED, **vp.CROP_CODED, **vp.LIVESTOCK_CODED}
FLAT = {"individuals.json": vp.SAMPLE_CODED["individuals"], "households.json": vp.SAMPLE_CODED["households"]}
sample_updates = {"codes": 0, "places": 0}


def recode(val, list_id):
    rn = renames.get(list_id) or {}
    if isinstance(val, str) and val in rn:
        sample_updates["codes"] += 1
        return rn[val]
    if isinstance(val, list):
        return [recode(x, list_id) for x in val]
    return val


def rewrite(x, fmap=None):
    if isinstance(x, dict):
        out = {}
        for k, v in x.items():
            if k in SECTIONS and isinstance(v, (dict, list)):
                out[k] = rewrite(v, SECTIONS[k])
            elif fmap and k in fmap:
                out[k] = rewrite(recode(v, fmap[k]))
            else:
                out[k] = rewrite(v, fmap)
        return out
    if isinstance(x, list):
        return [rewrite(v, fmap) for v in x]
    if isinstance(x, str) and x in geo_map:
        sample_updates["places"] += 1
        return geo_map[x]
    return x


sdir = os.path.join(PACK, "samples")
if os.path.isdir(sdir):
    for fn in sorted(os.listdir(sdir)):
        if fn.endswith(".json"):
            p = os.path.join(sdir, fn)
            write_json(p, rewrite(json.load(open(p)), FLAT.get(fn)))

# ---------------------------------------------------------------- manifest ----
mpath = os.path.join(PACK, "manifest.json")
manifest = json.load(open(mpath))
counts = {}
for v in new_values:
    counts[levels[v["level_id"]]] = counts.get(levels[v["level_id"]], 0) + 1
manifest["unit_counts"] = {levels[l]: counts.get(levels[l], 0) for l in sorted(levels, key=order.get)}
manifest["boundary_coverage"] = {levels[l]: coverage.get(levels[l], 0) for l in sorted(levels, key=order.get)}
manifest["identifier"] = "Gen1 code used as level_value_id (Gen2-only units keep their P-code)"
manifest["nested_codes"] = False
manifest["version"] = "2026-11-30-gen1"
manifest["gen1_alignment"] = {"change_note": CHANGE_NOTE, "plan": "scripts/packs/sources/gen1_alignment/plan.json",
                              "renamed_units": len(geo_rn)}
write_json(mpath, manifest)

print(json.dumps({"lists": stats, "references_updated": ref_updates, "geography": geo_stats,
                  "unit_counts": manifest["unit_counts"], "boundary_coverage": manifest["boundary_coverage"],
                  "samples": sample_updates}, indent=1))
