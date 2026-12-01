"""Build out/client_data_drafts.sql (+ reports) from the client's workbooks.

The SQL opens a DRAFT version of each list (and of the geography) whose ACTIVE entries are
exactly the client's rows, with the client's codes. Every entry of the current version that is
not in the client data is kept in the draft as RETIRED (MDS never deletes a published code).
Nothing is published: the drafts go through submit -> approve in the UI like any change.

Run (from this folder, with the workbooks in ./client-data/):
    docker run --rm -v "$PWD":/w -w /w python:3.12-slim sh -c \
      'pip install -q openpyxl && python -I build_client_drafts.py'
"""

import collections
import csv
import datetime as dt
import json
import re
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "client-data"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)
NOTE = "Client data load (MoA / Ethio-Seed / LIS workbooks, " + dt.date.today().isoformat() + ")"
report = []  # (list, item, message)


def sheet(book, name):
    ws = openpyxl.load_workbook(DATA / book, read_only=True, data_only=True)[name]
    rows = [r for r in ws.iter_rows(values_only=True) if any(c not in (None, "") for c in r)]
    head = [str(c).strip() if c is not None else "" for c in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:]]


def clean(v):
    if v is None:
        return None
    if isinstance(v, (dt.datetime, dt.date)):
        return v.date().isoformat() if isinstance(v, dt.datetime) else v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def code_of(v):
    v = clean(v)
    return None if v is None else str(v)


def snake(name):
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(name))
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").lower()
    if s and s[0].isdigit():
        m = re.match(r"(\d+)_?(.*)", s)
        s = f"{m.group(2)}_{m.group(1)}" if m.group(2) else f"n_{s}"
    return s


def value(code, display, attrs, sort):
    return {
        "value_code": code,
        "display": display,
        "sort_order": sort,
        "attributes": {k: v for k, v in attrs.items() if v is not None},
    }


def field_types(values):
    """JSON-schema type per attribute key, from the values actually present."""
    seen = collections.defaultdict(set)
    for v in values:
        for k, x in v["attributes"].items():
            seen[k].add("boolean" if isinstance(x, bool) else "integer" if isinstance(x, int)
                        else "number" if isinstance(x, float) else "string")
    out = {}
    for k, ts in seen.items():
        out[k] = ts.pop() if len(ts) == 1 else ("number" if ts <= {"integer", "number"} else "string")
    return out


TITLES = {}  # key -> title for new fields


# ---------------------------------------------------------------------------
# Crop categories, agro-ecological zones, crops (Ethio-Seed workbook)
# ---------------------------------------------------------------------------
cats = [value(code_of(r["ID"]), clean(r["Name"]), {"description": clean(r.get("Description"))}, i + 1)
        for i, r in enumerate(sheet("crop_catalog.xlsx", "Crop Categories"))]
zones = [value(code_of(r["ID"]), clean(r["Name"]), {"description": clean(r.get("Description"))}, i + 1)
         for i, r in enumerate(sheet("crop_catalog.xlsx", "Ecological Zones"))]
cat_codes = {v["value_code"] for v in cats}
zone_codes = {v["value_code"] for v in zones}

demand = collections.defaultdict(lambda: collections.defaultdict(dict))
for r in sheet("seed_catalog.xlsx", "Demand Trend by Crop"):
    demand[code_of(r["Crop ID"])][clean(r["Budget year"])][clean(r["Seed class"])] = clean(r["Quantity demanded"])


def demand_text(crop_id):
    years = demand.get(crop_id)
    if not years:
        return None
    return "; ".join(
        f"{y} (" + ", ".join(f"{cls}: {q:,} Qtl" for cls, q in classes.items()) + ")" for y, classes in sorted(years.items())
    )


seed_names = {code_of(r["ID"]): clean(r["Name"]) for r in sheet("seed_catalog.xlsx", "Seed Catalog")}
crops = []
for i, r in enumerate(sheet("crop_catalog.xlsx", "Crop Catalog")):
    code = code_of(r["ID"])
    cat, zone = code_of(r.get("Category ID")), code_of(r.get("Preferred ecological zone ID"))
    if cat and cat not in cat_codes:
        report.append(("CROP_COMMODITY", code, f"category {cat} is not in Crop Categories; left empty"))
        cat = None
    if zone and zone not in zone_codes:
        report.append(("CROP_COMMODITY", code, f"ecological zone {zone} is not in Ecological Zones; left empty"))
        zone = None
    if seed_names.get(code) not in (None, clean(r["Name"])):
        report.append(("CROP_COMMODITY", code, f"seed_catalog names it {seed_names[code]!r}"))
    crops.append(value(code, clean(r["Name"]), {
        "es_code": code,
        "description": clean(r.get("Description")),
        "category": cat,
        "known_for": clean(r.get("Known for")),
        "num_field_inspection_needed": clean(r.get("Field inspections needed")),
        "isolation_distance": clean(r.get("Isolation distance (m)")),
        "preferred_ecological_zone": zone,
        "seed_demand_trend": demand_text(code),
        "certification_status": "CERTIFIED",
    }, i + 1))
missing_seed = set(seed_names) - {c["value_code"] for c in crops}
for c in sorted(missing_seed):
    report.append(("CROP_COMMODITY", c, "in seed_catalog but not in crop_catalog; not loaded"))
crop_codes = {c["value_code"] for c in crops}


# ---------------------------------------------------------------------------
# Seed varieties (MoA portal sheet), linked to the Ethio-Seed crops by name
# ---------------------------------------------------------------------------
def crop_key(n):
    n = re.sub(r"\(.*?\)|（.*?）", " ", str(n)).lower()
    return " ".join(re.sub(r"[^a-z ]", " ", n).split())


# Names that differ between the MoA portal and Ethio-Seed but are clearly the same crop.
ALIASES = {
    "haricot bean": "common haricot bean", "common bean": "common haricot bean", "potato": "irish potato",
    "pepper": "sweet hot pepper", "grass pea": "grass pea guaya", "camelina": "camelina sativa",
    "lemon grass": "lemmon grass", "spearmint": "speare mint",
}
crop_by_key = {crop_key(c["display"]): c["value_code"] for c in crops}
VAR_FIELDS = {"cropCategoryName": "crop_category", "cropCategoryId": "moa_crop_category_id", "cropTypeName": "crop_name",
              "cropTypeId": "moa_crop_type_id", "centre": "research_centre", "year": "release_year", "url": "details_url"}
SKIP = {"cropTypeVariety"}


def slug(s):
    s = re.sub(r"\(.*?\)|（.*?）", " ", str(s))
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").upper()
    return s


varieties, used, seen_pairs = [], set(), set()
unmatched = collections.Counter()
for i, r in enumerate(sheet("crop-catalog-seed-catalog-list.xlsx", "crop-variety--seed-catalog")):
    name = clean(r["cropTypeVariety"])
    pair = (clean(r["cropTypeName"]), name)
    if pair in seen_pairs:
        report.append(("SEED_VARIETY", name, "duplicate row (same crop and variety); second one skipped"))
        continue
    seen_pairs.add(pair)
    k = crop_key(r["cropTypeName"])
    crop = crop_by_key.get(ALIASES.get(k, k))
    if not crop:
        unmatched[clean(r["cropTypeName"])] += 1
    attrs = {"crop": crop}
    for col, v in r.items():
        if col in SKIP or not col:
            continue
        key = VAR_FIELDS.get(col) or snake(col)
        TITLES.setdefault(key, col)
        attrs[key] = clean(v)
    if isinstance(attrs.get("release_year"), str) and attrs["release_year"].isdigit():
        attrs["release_year"] = int(attrs["release_year"])
    if attrs.get("release_year") is not None and not isinstance(attrs["release_year"], int):
        report.append(("SEED_VARIETY", name, f"year {attrs['release_year']!r} is not a number; kept as text in release_year_text"))
        attrs["release_year_text"] = str(attrs.pop("release_year"))
    attrs["certification_status"] = "CERTIFIED"
    # The sheet has no variety code: the code is made from the variety name (stable, readable).
    base = slug(name) or f"VARIETY_{i + 1}"
    code = base if base not in used else f"{base}__{slug(r['cropTypeName'])}"
    n = 2
    while code in used:
        code, n = f"{base}_{n}", n + 1
    used.add(code)
    # Everything as text except numbers the schema already types (release_year).
    for kk, vv in list(attrs.items()):
        if kk not in ("release_year",) and isinstance(vv, (int, float)) and not isinstance(vv, bool):
            attrs[kk] = str(vv)
    varieties.append(value(code, name, attrs, len(varieties) + 1))
for crop_name, n in unmatched.most_common():
    report.append(("SEED_VARIETY", crop_name, f"{n} varieties: crop not found in the Ethio-Seed crop list; 'crop' left empty, name kept in crop_name"))


# ---------------------------------------------------------------------------
# Livestock species (LIS workbook)
# ---------------------------------------------------------------------------
pop = collections.defaultdict(dict)
for r in sheet("livestock_catalog.xlsx", "Population by Year"):
    pop[code_of(r["Species code"])][clean(r["Census year"])] = clean(r["Population total"])
species = []
for i, r in enumerate(sheet("livestock_catalog.xlsx", "Livestock Catalog")):
    code = code_of(r["Species code"])
    years = pop.get(code, {})
    last = max(years) if years else None
    species.append(value(code, clean(r["Name"]), {
        "description": clean(r.get("Description")),
        "icon_url": clean(r.get("Icon URL")),
        "dataset_id": clean(r.get("Dataset ID")),
        "population_by_year": "; ".join(f"{y}: {years[y]:,}" for y in sorted(years)) or None,
        "latest_census_year": last,
        "latest_population_total": years.get(last) if last else None,
    }, i + 1))

LISTS = [  # approval order matters: referenced lists first
    ("CROP_CATEGORY", cats, {}),
    ("AGRO_ECOLOGICAL_ZONE", zones, {}),
    ("CROP_COMMODITY", crops, {}),
    ("SEED_VARIETY", varieties, {"drop_required": ["crop"]}),
    ("LIVESTOCK_SPECIES", species, {}),
]


# ---------------------------------------------------------------------------
# Geography (location workbook): country, regions, zones, woredas
# ---------------------------------------------------------------------------
def geo_attrs(r, level):
    lv = {"Region": "admin1", "Zone": "admin2", "Woreda": "admin3"}
    a = {
        "object_id": clean(r.get("Object ID")),
        "pcode": clean(r.get(f"{level} P-code")),
        "ref_name": clean(r.get(f"{level} reference name")),
        "alt_name": clean(r.get(f"{level} alt. name")),
        "alt_name2": clean(r.get(f"{level} alt. name 2")),
        "admin0_name": clean(r.get("Country")),
        "admin0_pcode": clean(r.get("Country P-code")),
        "source_date": clean(r.get("Date")),
        "valid_on": clean(r.get("Valid on")),
        "valid_to": clean(r.get("Valid to")),
        "lat": clean(r.get("Latitude")),
        "long": clean(r.get("Longitude")),
        "shape_leng": clean(r.get("Shape length")),
        "shape_area": clean(r.get("Shape area")),
        f"{lv[level]}_name": clean(r.get(level)),
        f"{lv[level]}_pcode": clean(r.get(f"{level} P-code")),
    }
    if level in ("Zone", "Woreda"):
        a["admin1_name"], a["admin1_pcode"] = clean(r.get("Region")), clean(r.get("Region P-code"))
    if level == "Woreda":
        a["admin2_name"], a["admin2_pcode"] = clean(r.get("Zone")), clean(r.get("Zone P-code"))
    return {k: v for k, v in a.items() if v is not None}


regions = sheet("location_catalog.xlsx", "Regions")
zones_g = sheet("location_catalog.xlsx", "Zones")
woredas = sheet("location_catalog.xlsx", "Woredas")
country_codes = {clean(r["Country P-code"]) for r in regions}
units = [{"unit_id": c, "level": "country", "name": "Ethiopia", "parent": None,
          "attributes": {"pcode": c, "admin0_name": "Ethiopia", "admin0_pcode": c}} for c in sorted(country_codes)]
units += [{"unit_id": clean(r["Region P-code"]), "level": "region", "name": clean(r["Region"]),
           "parent": clean(r["Country P-code"]), "attributes": geo_attrs(r, "Region")} for r in regions]
region_ids = {u["unit_id"] for u in units if u["level"] == "region"}
for r in zones_g:
    if clean(r["Region P-code"]) not in region_ids:
        report.append(("GEOGRAPHY", clean(r["Zone P-code"]), f"zone's region {clean(r['Region P-code'])} not in Regions; not loaded"))
        continue
    units.append({"unit_id": clean(r["Zone P-code"]), "level": "zone", "name": clean(r["Zone"]),
                  "parent": clean(r["Region P-code"]), "attributes": geo_attrs(r, "Zone")})
zone_ids = {u["unit_id"] for u in units if u["level"] == "zone"}
for r in woredas:
    if clean(r["Zone P-code"]) not in zone_ids:
        report.append(("GEOGRAPHY", clean(r["Woreda P-code"]), f"woreda's zone {clean(r['Zone P-code'])} not in Zones; not loaded"))
        continue
    units.append({"unit_id": clean(r["Woreda P-code"]), "level": "woreda", "name": clean(r["Woreda"]),
                  "parent": clean(r["Zone P-code"]), "attributes": geo_attrs(r, "Woreda")})
dups = [k for k, n in collections.Counter(u["unit_id"] for u in units).items() if n > 1]
assert not dups, f"duplicate geo unit ids: {dups[:5]}"
woreda_ids = {u["unit_id"] for u in units if u["level"] == "woreda"}


# ---------------------------------------------------------------------------
# Kebeles: NOT loaded (waiting for the client's mapping). Mapping report only.
# ---------------------------------------------------------------------------
kb = list(csv.DictReader(open(DATA / "Kebeles.csv", encoding="utf-8-sig")))
by_woreda = collections.defaultdict(list)
for r in kb:
    by_woreda[r["Woreda/Code"].strip()].append(r)
woreda_name = {clean(r["Woreda P-code"]): clean(r["Woreda"]) for r in woredas}
with open(OUT / "kebele_woreda_mapping_report.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["woreda_code_in_kebeles_csv", "woreda_name_in_kebeles_csv", "kebeles",
                "found_in_location_catalog_as", "location_catalog_woreda_name", "names_match"])
    for code, rows in sorted(by_woreda.items()):
        hit = code if code in woreda_name else ("ET" + code if "ET" + code in woreda_name else "")
        lname = woreda_name.get(hit, "")
        w.writerow([code, rows[0]["Woreda"], len(rows), hit, lname,
                    "yes" if hit and lname.strip().lower() == rows[0]["Woreda"].strip().lower() else ("no" if hit else "")])
found = sum(1 for c in by_woreda if c in woreda_name or "ET" + c in woreda_name)


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------
def lit(obj):
    return "'" + json.dumps(obj, ensure_ascii=False).replace("'", "''") + "'::jsonb"


SQL_HEAD = r"""-- Client data load: opens DRAFT versions whose ACTIVE entries are exactly the client's data.
-- Generated by scripts/build_client_drafts.py. Nothing is published: submit and approve each
-- draft in the UI (order: Crop category, Agro-ecological zone, Crop, Seed variety, Livestock
-- species, then Livestock breed and Vaccine type; Geography independently). Stops without changes if any of these already has an
-- open draft (discard it first). One transaction: all or nothing.
\set ON_ERROR_STOP 1
SET lock_timeout = '10s';
BEGIN;

CREATE FUNCTION pg_temp.coss_client_list_draft(p_list text, p_values jsonb, p_new_fields jsonb, p_drop_required jsonb, p_note text)
RETURNS text LANGUAGE plpgsql AS $$
DECLARE
  base   g2p_list_versions%ROWTYPE;
  no     integer;
  schema jsonb;
  n_new  integer;
  n_ret  integer;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM g2p_attributes WHERE attribute_id = p_list) THEN
    RAISE EXCEPTION 'list % does not exist', p_list;
  END IF;
  IF EXISTS (SELECT 1 FROM g2p_list_versions WHERE list_id = p_list AND status IN ('DRAFT', 'SUBMITTED')) THEN
    RAISE EXCEPTION 'list % already has an open draft: discard or finish it first', p_list;
  END IF;
  SELECT * INTO base FROM g2p_list_versions
   WHERE list_id = p_list AND status = 'PUBLISHED' ORDER BY version_no DESC LIMIT 1;
  no := g2p_catalogue_next_list_version(p_list);

  -- Schema: the current one + the client's fields that are missing; fields the client does not
  -- supply are no longer required.
  schema := CASE WHEN jsonb_typeof(base.attribute_schema) = 'object' THEN base.attribute_schema ELSE '{"type": "object"}'::jsonb END;
  schema := jsonb_set(schema, '{properties}',
              COALESCE(CASE WHEN jsonb_typeof(schema->'properties') = 'object' THEN schema->'properties' END, '{}'::jsonb)
              || (SELECT COALESCE(jsonb_object_agg(k, v), '{}'::jsonb) FROM jsonb_each(p_new_fields) f(k, v)
                   WHERE NOT (COALESCE(schema->'properties', '{}'::jsonb) ? k)));
  IF jsonb_typeof(schema->'required') = 'array' THEN
    schema := jsonb_set(schema, '{required}', COALESCE((
      SELECT jsonb_agg(r) FROM jsonb_array_elements_text(schema->'required') r
       WHERE r NOT IN (SELECT jsonb_array_elements_text(p_drop_required))
         AND (SELECT bool_and(v->'attributes' ? r) FROM jsonb_array_elements(p_values) v)), '[]'::jsonb));
  END IF;

  INSERT INTO g2p_list_versions (list_id, version_no, list_code, display, display_i18n, is_hierarchical,
      attribute_schema, status, base_version_no, change_note, created_by, created_by_name, created_at,
      updated_by, updated_by_name, updated_at)
  SELECT a.attribute_id, no, COALESCE(base.list_code, a.attribute_code), COALESCE(base.display, a.attribute_display),
         COALESCE(base.display_i18n, a.display_i18n), COALESCE(base.is_hierarchical, a.is_hierarchical), schema,
         'DRAFT', base.version_no, p_note, 'client-data-load', 'Client data load', now(),
         'client-data-load', 'Client data load', now()
    FROM g2p_attributes a WHERE a.attribute_id = p_list;

  -- Current entries that are not in the client data: kept, RETIRED (published codes are never deleted).
  INSERT INTO g2p_list_version_values (list_id, version_no, value_id, value_code, display, display_i18n,
      parent_value_code, sort_order, attributes, roles, status)
  SELECT list_id, no, value_id, value_code, display, display_i18n, parent_value_code, sort_order, attributes, roles, 'RETIRED'
    FROM g2p_list_version_values
   WHERE base.version_no IS NOT NULL AND list_id = p_list AND version_no = base.version_no
     AND value_code NOT IN (SELECT v->>'value_code' FROM jsonb_array_elements(p_values) v);
  GET DIAGNOSTICS n_ret = ROW_COUNT;

  -- The client's entries, with the client's codes.
  INSERT INTO g2p_list_version_values (list_id, version_no, value_id, value_code, display, sort_order, attributes, status)
  SELECT p_list, no,
         COALESCE((SELECT o.value_id FROM g2p_list_version_values o
                    WHERE base.version_no IS NOT NULL AND o.list_id = p_list AND o.version_no = base.version_no
                      AND o.value_code = v->>'value_code'), v->>'value_code'),
         v->>'value_code', v->>'display', (v->>'sort_order')::int, v->'attributes', 'ACTIVE'
    FROM jsonb_array_elements(p_values) v;
  GET DIAGNOSTICS n_new = ROW_COUNT;

  INSERT INTO g2p_catalogue_change_log (event_type, subject_type, subject_id, version_no, actor, actor_name, at, details)
  VALUES ('list.draft.created', 'list', p_list, no, 'client-data-load', 'Client data load', now(),
          jsonb_build_object('list_code', p_list, 'base_version_no', base.version_no, 'change_note', p_note));

  RETURN format('%s: draft v%s, %s client entries ACTIVE, %s earlier entries RETIRED', p_list, no, n_new, n_ret);
END $$;
"""

SQL_GEO = r"""
CREATE FUNCTION pg_temp.coss_client_geo_draft(p_units jsonb, p_note text)
RETURNS text LANGUAGE plpgsql AS $$
DECLARE
  base  g2p_geo_versions%ROWTYPE;
  no    integer;
  n_new integer;
  n_ret integer;
  n_keb integer;
  n_keb_ret integer;
BEGIN
  IF EXISTS (SELECT 1 FROM g2p_geo_versions WHERE status IN ('DRAFT', 'SUBMITTED')) THEN
    RAISE EXCEPTION 'geography already has an open draft: discard or finish it first';
  END IF;
  SELECT * INTO base FROM g2p_geo_versions WHERE status = 'PUBLISHED' ORDER BY version_no DESC LIMIT 1;
  IF base.version_no IS NULL THEN RAISE EXCEPTION 'no published geography version'; END IF;
  no := g2p_catalogue_next_geo_version();

  INSERT INTO g2p_geo_versions (version_no, country, owner_org, boundary_objects, boundary_checksums, status,
      base_version_no, change_note, created_by, created_by_name, created_at, updated_by, updated_by_name, updated_at)
  VALUES (no, base.country, base.owner_org, base.boundary_objects, base.boundary_checksums, 'DRAFT',
      base.version_no, p_note, 'client-data-load', 'Client data load', now(), 'client-data-load', 'Client data load', now());

  INSERT INTO g2p_catalogue_change_log (event_type, subject_type, subject_id, version_no, actor, actor_name, at, details)
  VALUES ('geo.draft.created', 'geo', NULL, no, 'client-data-load', 'Client data load', now(),
          jsonb_build_object('base_version_no', base.version_no, 'change_note', p_note));

  INSERT INTO g2p_geo_version_levels (version_no, level_id, level_mnemonic, parent_level_id, display, display_i18n)
  SELECT no, level_id, level_mnemonic, parent_level_id, display, display_i18n
    FROM g2p_geo_version_levels WHERE version_no = base.version_no;

  CREATE TEMP TABLE _client_units ON COMMIT DROP AS
  SELECT u->>'unit_id' AS unit_id, u->>'level' AS level, u->>'name' AS name, u->>'parent' AS parent, u->'attributes' AS attributes
    FROM jsonb_array_elements(p_units) u;
  IF EXISTS (SELECT 1 FROM _client_units c WHERE NOT EXISTS (
       SELECT 1 FROM g2p_geo_version_levels l WHERE l.version_no = no AND lower(l.level_mnemonic) = c.level)) THEN
    RAISE EXCEPTION 'geography has no level for some client units (expected country/region/zone/woreda)';
  END IF;

  -- Levels below woreda (kebele) are not in the client data: kebeles keep their state where their
  -- woreda is still active; kebeles whose woreda is retired are retired with it.
  INSERT INTO g2p_geo_version_units (version_no, unit_id, level_id, name, name_i18n, parent_unit_id, status, valid_from, valid_to, attributes)
  SELECT no, b.unit_id, b.level_id, b.name, b.name_i18n, b.parent_unit_id,
         CASE
           WHEN lower(l.level_mnemonic) IN ('country', 'region', 'zone', 'woreda') THEN 'RETIRED'
           WHEN b.parent_unit_id IN (SELECT unit_id FROM _client_units WHERE level = 'woreda') THEN b.status
           ELSE 'RETIRED'
         END,
         b.valid_from, b.valid_to, b.attributes
    FROM g2p_geo_version_units b
    JOIN g2p_geo_version_levels l ON l.version_no = b.version_no AND l.level_id = b.level_id
   WHERE b.version_no = base.version_no AND b.unit_id NOT IN (SELECT unit_id FROM _client_units);
  SELECT count(*) FILTER (WHERE u.status = 'RETIRED' AND lower(l.level_mnemonic) IN ('country', 'region', 'zone', 'woreda')),
         count(*) FILTER (WHERE lower(l.level_mnemonic) NOT IN ('country', 'region', 'zone', 'woreda') AND u.status = 'ACTIVE'),
         count(*) FILTER (WHERE lower(l.level_mnemonic) NOT IN ('country', 'region', 'zone', 'woreda') AND u.status = 'RETIRED')
    INTO n_ret, n_keb, n_keb_ret
    FROM g2p_geo_version_units u JOIN g2p_geo_version_levels l ON l.version_no = u.version_no AND l.level_id = u.level_id
   WHERE u.version_no = no;

  INSERT INTO g2p_geo_version_units (version_no, unit_id, level_id, name, parent_unit_id, status, attributes)
  SELECT no, c.unit_id, l.level_id, c.name, c.parent, 'ACTIVE', c.attributes
    FROM _client_units c JOIN g2p_geo_version_levels l ON l.version_no = no AND lower(l.level_mnemonic) = c.level;
  GET DIAGNOSTICS n_new = ROW_COUNT;

  RETURN format('GEOGRAPHY: draft v%s, %s client units ACTIVE, %s earlier country/region/zone/woreda units RETIRED, kebeles: %s still ACTIVE, %s RETIRED (their woreda is retired)',
                no, n_new, n_ret, n_keb, n_keb_ret);
END $$;

CREATE FUNCTION pg_temp.coss_remap_species_draft(p_list text, p_note text)
RETURNS text LANGUAGE plpgsql AS $$
-- Opens a draft of a list whose entries point at LIVESTOCK_SPECIES and re-points them at the
-- client's species codes (matched by name in the species draft opened above). Entries whose
-- species the client did not supply keep the old code in previous_species; species is cleared.
DECLARE
  base   g2p_list_versions%ROWTYPE;
  sp_no  integer;
  no     integer;
  schema jsonb;
  n_map  integer;
  n_keep integer;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM g2p_attributes WHERE attribute_id = p_list) THEN
    RETURN format('%s: list not present, skipped', p_list);
  END IF;
  IF EXISTS (SELECT 1 FROM g2p_list_versions WHERE list_id = p_list AND status IN ('DRAFT', 'SUBMITTED')) THEN
    RAISE EXCEPTION 'list % already has an open draft: discard or finish it first', p_list;
  END IF;
  SELECT version_no INTO sp_no FROM g2p_list_versions WHERE list_id = 'LIVESTOCK_SPECIES' AND status = 'DRAFT';
  IF sp_no IS NULL THEN RAISE EXCEPTION 'the LIVESTOCK_SPECIES client draft must be created first'; END IF;
  SELECT * INTO base FROM g2p_list_versions WHERE list_id = p_list AND status = 'PUBLISHED' ORDER BY version_no DESC LIMIT 1;
  no := g2p_catalogue_next_list_version(p_list);

  CREATE TEMP TABLE IF NOT EXISTS _species_map (old_code text PRIMARY KEY, new_code text) ON COMMIT DROP;
  TRUNCATE _species_map;
  INSERT INTO _species_map
  SELECT o.value_code, n.value_code
    FROM g2p_list_version_values o
    JOIN g2p_list_version_values n
      ON n.list_id = o.list_id AND n.version_no = o.version_no AND n.status = 'ACTIVE'
     AND (lower(n.display) = lower(o.display) OR lower(n.value_code) = lower(o.value_code))
   WHERE o.list_id = 'LIVESTOCK_SPECIES' AND o.version_no = sp_no AND o.status = 'RETIRED'
  ON CONFLICT DO NOTHING;

  schema := CASE WHEN jsonb_typeof(base.attribute_schema) = 'object' THEN base.attribute_schema ELSE '{"type": "object"}'::jsonb END;
  schema := jsonb_set(schema, '{properties}', COALESCE(schema->'properties', '{}'::jsonb)
            || '{"previous_species": {"type": "string", "title": "Previous species code", "description": "Species code before the client data load; the client list has no such species"}}'::jsonb);

  INSERT INTO g2p_list_versions (list_id, version_no, list_code, display, display_i18n, is_hierarchical,
      attribute_schema, status, base_version_no, change_note, created_by, created_by_name, created_at,
      updated_by, updated_by_name, updated_at)
  VALUES (p_list, no, base.list_code, base.display, base.display_i18n, base.is_hierarchical, schema, 'DRAFT',
      base.version_no, p_note, 'client-data-load', 'Client data load', now(), 'client-data-load', 'Client data load', now());

  INSERT INTO g2p_list_version_values (list_id, version_no, value_id, value_code, display, display_i18n,
      parent_value_code, sort_order, attributes, roles, status)
  SELECT v.list_id, no, v.value_id, v.value_code, v.display, v.display_i18n, v.parent_value_code, v.sort_order,
         CASE
           WHEN COALESCE(v.attributes->>'species', '') = '' THEN v.attributes
           WHEN m.new_code IS NOT NULL THEN v.attributes || jsonb_build_object('species', m.new_code)
           WHEN v.attributes->>'species' IN (SELECT value_code FROM g2p_list_version_values
                                              WHERE list_id = 'LIVESTOCK_SPECIES' AND version_no = sp_no AND status = 'ACTIVE')
             THEN v.attributes
           ELSE (v.attributes - 'species') || jsonb_build_object('previous_species', v.attributes->>'species')
         END,
         v.roles, v.status
    FROM g2p_list_version_values v
    LEFT JOIN _species_map m ON m.old_code = v.attributes->>'species'
   WHERE v.list_id = p_list AND v.version_no = base.version_no;

  SELECT count(*) FILTER (WHERE attributes ? 'species' AND attributes->>'species' IN (SELECT new_code FROM _species_map)),
         count(*) FILTER (WHERE attributes ? 'previous_species')
    INTO n_map, n_keep FROM g2p_list_version_values WHERE list_id = p_list AND version_no = no;

  -- species can no longer be required: some entries have no client species.
  IF n_keep > 0 AND jsonb_typeof(schema->'required') = 'array' THEN
    UPDATE g2p_list_versions SET attribute_schema = jsonb_set(attribute_schema, '{required}',
           COALESCE((SELECT jsonb_agg(r) FROM jsonb_array_elements_text(attribute_schema->'required') r WHERE r <> 'species'), '[]'::jsonb))
     WHERE list_id = p_list AND version_no = no;
  END IF;

  INSERT INTO g2p_catalogue_change_log (event_type, subject_type, subject_id, version_no, actor, actor_name, at, details)
  VALUES ('list.draft.created', 'list', p_list, no, 'client-data-load', 'Client data load', now(),
          jsonb_build_object('list_code', p_list, 'base_version_no', base.version_no, 'change_note', p_note));

  RETURN format('%s: draft v%s, %s entries re-pointed to the client species (%s), %s kept their old species in previous_species',
                p_list, no, n_map, (SELECT string_agg(old_code || '->' || new_code, ', ' ORDER BY old_code) FROM _species_map), n_keep);
END $$;
"""

with open(OUT / "client_data_drafts.sql", "w", encoding="utf-8") as f:
    f.write(SQL_HEAD)
    f.write(SQL_GEO)
    for list_id, vals, opts in LISTS:
        types = field_types(vals)
        new_fields = {k: {"type": t, "title": TITLES.get(k, k.replace("_", " ").capitalize())} for k, t in types.items()}
        if list_id in ("CROP_COMMODITY",):
            new_fields.get("category", {}).update({"x-list-ref": "CROP_CATEGORY"})
            new_fields.get("preferred_ecological_zone", {}).update({"x-list-ref": "AGRO_ECOLOGICAL_ZONE"})
        if list_id == "SEED_VARIETY":
            new_fields.get("crop", {}).update({"x-list-ref": "CROP_COMMODITY"})
        f.write(f"\n-- {list_id}: {len(vals)} client entries\n")
        note = NOTE.replace("'", "''")
        f.write(f"SELECT pg_temp.coss_client_list_draft('{list_id}', {lit(vals)}, {lit(new_fields)}, "
                f"{lit(opts.get('drop_required', []))}, '{note}');\n")
    note = NOTE.replace("'", "''")
    f.write("\n-- Lists that point at LIVESTOCK_SPECIES: re-pointed to the client species codes\n")
    for ref_list in ("LIVESTOCK_BREED", "VACCINE_TYPE"):
        f.write(f"SELECT pg_temp.coss_remap_species_draft('{ref_list}', '{note}');\n")
    f.write(f"\n-- GEOGRAPHY: {len(units)} client units (country, regions, zones, woredas)\n")
    f.write(f"SELECT pg_temp.coss_client_geo_draft({lit(units)}, '{NOTE}');\n")
    f.write("\nCOMMIT;\n")

with open(OUT / "load_report.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["list", "item", "note"])
    w.writerows(report)

summary = {
    "CROP_CATEGORY": len(cats), "AGRO_ECOLOGICAL_ZONE": len(zones), "CROP_COMMODITY": len(crops),
    "SEED_VARIETY": len(varieties),
    "SEED_VARIETY_without_crop": sum(1 for v in varieties if "crop" not in v["attributes"]),
    "LIVESTOCK_SPECIES": len(species),
    "GEO_units": collections.Counter(u["level"] for u in units),
    "KEBELES_not_loaded": len(kb), "kebele_woreda_codes": len(by_woreda),
    "kebele_woreda_codes_found_in_location_catalog": found,
    "report_rows": len(report),
}
print(json.dumps(summary, indent=1, default=str))
