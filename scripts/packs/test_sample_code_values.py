"""Validate every field in packs/ETH-OAN/samples/*.json against pack lists and geography."""
import json
from pathlib import Path
import unittest

PACK = Path(__file__).resolve().parents[2] / "packs" / "ETH-OAN"
SAMPLES, PLACE_LEVELS = PACK / "samples", ("region", "zone", "woreda", "kebele")

# Loaders copy codes verbatim (Farmer, Crop, platform mds_client); no loader turns labels into codes.
# Only livestock-registry docker/db-seed/load_sample_data.py lines 177-183 (SEX_CODES) maps legacy
# MALE/FEMALE/MIXED -> SEX_MALE/SEX_FEMALE/SEX_MIXED.
# Mapping table: (file, field) -> list (from registry g2p_register_sections.sql and pack lists).
CODED_FIELDS = {
    ("individuals.json", "gender"): "GENDER", ("individuals.json", "relationship_to_head"): "RELATIONSHIP_TO_HEAD",
    ("individuals.json", "marital_status"): "MARITAL_STATUS", ("individuals.json", "education_level"): "EDUCATION_LEVEL",
    ("individuals.json", "employment_status"): "EMPLOYMENT_STATUS", ("individuals.json", "disability_status"): "DISABILITY_STATUS",
    ("households.json", "headship_type"): "HEADSHIP_TYPE", ("households.json", "dwelling_type"): "DWELLING_TYPE",
    ("households.json", "tenure_status"): "TENURE_STATUS", ("households.json", "water_source_type"): "WATER_SOURCE_TYPE",
    ("households.json", "sanitation_type"): "SANITATION_TYPE", ("households.json", "lighting_source"): "LIGHTING_SOURCE",
    ("households.json", "cooking_fuel_type"): "COOKING_FUEL_TYPE",
    ("farms.json", "farmer.language_spoken"): "LANGUAGE", ("farms.json", "farmer.local_language"): "LANGUAGE",
    ("farms.json", "farmer.phone_type"): "PHONE_NUMBER_TYPE", ("farms.json", "farmer.income_sources"): "SOURCE_OF_INCOME",
    ("farms.json", "farmer.farming_type"): "FARMING_TYPE", ("farms.json", "farmer.identity_document_type"): "IDENTITY_DOCUMENT_TYPE",
    ("farms.json", "lands.unit"): "LAND_SIZE_UNIT", ("farms.json", "lands.land_ownership_type"): "LAND_OWNERSHIP_TYPE",
    ("farms.json", "lands.current_land_use"): "CURRENT_LAND_USE", ("farms.json", "lands.farming_type"): "FARMING_TYPE",
    ("farms.json", "lands.means_of_acquisition"): "MEANS_OF_ACQUISITION", ("farms.json", "lands.soil_fertility"): "SOIL_FERTILITY",
    ("farms.json", "crops.commodity"): "CROP_COMMODITY", ("farms.json", "crops.season"): "CROP_SEASON",
    ("farms.json", "crops.water_sources"): "WATER_SOURCE", ("farms.json", "crops.end_use"): "CROP_END_USE",
    ("farms.json", "livestock.livestock_type"): "LIVESTOCK_TYPE", ("farms.json", "livestock.breed"): "LIVESTOCK_BREED",
    ("farms.json", "livestock.livestock_system"): "LIVESTOCK_SYSTEM", ("farms.json", "livestock.production_type"): "LIVESTOCK_PRODUCTION_TYPE",
    ("farms.json", "livestock.body_condition"): "LIVESTOCK_BODY_CONDITION", ("farms.json", "livestock.water_sources"): "WATER_SOURCE",
    ("farms.json", "farm_inputs.water_sources"): "WATER_SOURCE", ("farms.json", "farm_inputs.machinery_types"): "FARM_MACHINERY",
    ("farms.json", "farm_inputs.finance_access_types"): "FINANCE_ACCESS_TYPE",
    ("farms.json", "membership.primary_cooperative_name"): "PRIMARY_COOPERATIVE", ("farms.json", "membership.cooperative_union_name"): "COOPERATIVE_UNION",
    ("farms.json", "membership.farmer_cluster_role"): "FARMER_CLUSTER_ROLE", ("farms.json", "membership.primary_commodity"): "CROP_COMMODITY",
    ("livestock.json", "animals.species"): "LIVESTOCK_SPECIES", ("livestock.json", "animals.breed"): "LIVESTOCK_BREED",
    ("livestock.json", "animals.gender"): "LIVESTOCK_SEX", ("livestock.json", "animals.health_status"): "LIVESTOCK_HEALTH_STATUS",
    ("livestock.json", "animals.vaccination_status"): "LIVESTOCK_VACCINATION_STATUS",
    ("livestock.json", "health_events.species"): "LIVESTOCK_SPECIES", ("livestock.json", "health_events.event_type"): "LIVESTOCK_HEALTH_EVENT_TYPE",
    ("livestock.json", "health_events.disease_type"): "LIVESTOCK_DISEASE", ("livestock.json", "health_events.location"): "LIVESTOCK_EVENT_LOCATION",
    ("livestock.json", "vaccinations.species"): "LIVESTOCK_SPECIES", ("livestock.json", "vaccinations.vaccine_type"): "VACCINE_TYPE",
    ("livestock.json", "vital_events.species"): "LIVESTOCK_SPECIES", ("livestock.json", "vital_events.event_type"): "LIVESTOCK_VITAL_EVENT_TYPE",
    ("livestock.json", "vital_events.cause"): "LIVESTOCK_CAUSE_OF_DEATH", ("livestock.json", "vital_events.offspring_gender"): "LIVESTOCK_SEX",
    ("livestock.json", "vital_events.location"): "LIVESTOCK_EVENT_LOCATION",
    ("livestock.json", "breeding.species"): "LIVESTOCK_SPECIES", ("livestock.json", "breeding.event_type"): "LIVESTOCK_BREEDING_METHOD",
    ("livestock.json", "breeding.outcome"): "LIVESTOCK_BREEDING_OUTCOME", ("livestock.json", "breeding.location"): "LIVESTOCK_EVENT_LOCATION",
    ("crop_sown.json", "production_season"): "CROP_SEASON", ("crop_sown.json", "planning.plot_category"): "PLOT_CATEGORY",
    ("crop_sown.json", "planning.ownership_type"): "LAND_OWNERSHIP_TYPE", ("crop_sown.json", "planning.soil_fertility_type"): "SOIL_FERTILITY",
    ("crop_sown.json", "planning.planned_fertilizer_type"): "FERTILIZER_TYPE", ("crop_sown.json", "planning.seed_class"): "SEED_TYPE",
    ("crop_sown.json", "planning.seed_source"): "SEED_SOURCE", ("crop_sown.json", "cultivation.cultivation_type"): "FARM_MACHINERY",
    ("crop_sown.json", "cultivation.land_prep_method"): "LAND_PREPARATION_METHOD", ("crop_sown.json", "cultivation.actual_seed_class"): "SEED_TYPE",
    ("crop_sown.json", "cultivation.actual_seed_source"): "SEED_SOURCE", ("crop_sown.json", "cultivation.actual_fertilizer_type"): "FERTILIZER_TYPE",
    ("crop_sown.json", "sowing.cluster_status"): "CLUSTER_STATUS", ("crop_sown.json", "sowing.agro_ecological_zone"): "AGRO_ECOLOGICAL_ZONE",
    ("crop_sown.json", "sowing.cluster_season"): "CROP_SEASON", ("crop_sown.json", "sowing.season"): "CROP_SEASON",
    ("crop_sown.json", "sowing.commodity"): "CROP_COMMODITY", ("crop_sown.json", "sowing.fertilizer_type"): "FERTILIZER_TYPE",
    ("crop_sown.json", "infestations.commodity"): "CROP_COMMODITY", ("crop_sown.json", "infestations.infestation_type"): "INFESTATION_TYPE",
    ("crop_sown.json", "infestations.pest_type"): "PEST", ("crop_sown.json", "infestations.disease_type"): "CROP_DISEASE",
    ("crop_sown.json", "infestations.weed_type"): "WEED", ("crop_sown.json", "infestations.pesticide_method"): "PEST_CONTROL_ACTION",
    ("crop_sown.json", "infestations.growth_stage"): "CROP_GROWTH_STAGE", ("crop_sown.json", "infestations.severity_level"): "INFESTATION_SEVERITY",
    ("crop_sown.json", "harvest.cluster_status"): "CLUSTER_STATUS", ("crop_sown.json", "harvest.commodity"): "CROP_COMMODITY",
    ("crop_sown.json", "harvest.crop_maturity_status"): "CROP_MATURITY_STATUS", ("crop_sown.json", "harvest.cluster_crop_maturity_status"): "CROP_MATURITY_STATUS",
    ("development_agents.json", "prefix"): "PREFIX", ("development_agents.json", "education_level"): "DA_EDUCATION_LEVEL",
    ("development_agents.json", "specialisation"): "DA_SPECIALISATION", ("development_agents.json", "position"): "DA_POSITION",
    ("development_agents.json", "source"): "DA_SOURCE",
}
for _s in ("planning", "cultivation"):
    CODED_FIELDS.update({("crop_sown.json", f"{_s}.{k}"): v for k, v in (
        ("season", "CROP_SEASON"), ("commodity", "CROP_COMMODITY"), ("crop_category", "CROP_CATEGORY"), ("cropping_system", "CROPPING_SYSTEM"),
        ("seed_variety", "SEED_VARIETY"), ("water_source", "WATER_SOURCE"), ("water_source_method", "WATER_SOURCE_METHOD"), ("water_source_frequency", "WATER_SOURCE_FREQUENCY"))})
for _s in ("clusters", "cultivation_clusters"):
    CODED_FIELDS.update({("crop_sown.json", f"{_s}.{k}"): v for k, v in (
        ("agro_ecological_zone", "AGRO_ECOLOGICAL_ZONE"), ("season", "CROP_SEASON"), ("primary_commodity", "CROP_COMMODITY"),
        ("secondary_commodity", "CROP_COMMODITY"), ("water_source", "WATER_SOURCE"), ("water_source_method", "WATER_SOURCE_METHOD"), ("water_source_frequency", "WATER_SOURCE_FREQUENCY"))})

# Non-coded table: (file, field) -> reason (name, date, number, id, text, place).
_GROUPED_NON_CODED = {
    "individuals.json": {"id": ("individual_id", "household_id", "national_id"), "name": ("given_name", "fathers_name", "full_name"),
                         "date": ("birth_date", "birth_year"), "number": ("age",), "text": ("phone", "address_parts.house_number"),
                         "place": ("geo_pcode", "latitude", "longitude")},
    "households.json": {"id": ("household_id", "head_individual_id"), "number": ("size_total",), "text": ("address_parts.house_number",),
                        "place": ("geo_pcode", "latitude", "longitude")},
    "farms.json": {"id": ("individual_id", "lands.land_ref", "crops.land_ref", "livestock.land_ref", "farm_inputs.land_ref"),
                   "name": ("farmer.grandfathers_name", "farmer.first_name_local", "farmer.middle_name_local", "farmer.last_name_local"),
                   "date": ("lands.year_of_acquisition", "crops.planted_date"), "number": ("lands.land_size", "livestock.head_count", "farm_inputs.amount_fertilizer_utilized"),
                   "text": ("farmer.is_farmer", "farmer.is_psnp_user", "crops.is_diseased", "livestock.is_diseased",
                            "farm_inputs.fertilizer_use", "farm_inputs.improved_seed_use", "farm_inputs.pesticide_use", "farm_inputs.insecticide_use",
                            "farm_inputs.access_to_finance", "farm_inputs.access_to_machinery",
                            "membership.is_primary_cooperative_member", "membership.is_cooperative_union_member", "membership.is_farmer_cluster_member")},
    "livestock.json": {"id": ("individual_id", "animals.ear_tag_id", "animals.secondary_identifier", "health_events.ear_tag_id",
                              "vaccinations.ear_tag_id", "vaccinations.batch_number", "vital_events.ear_tag_id",
                              "breeding.ear_tag_id", "breeding.sire_or_semen_id", "breeding.semen_batch_number"),
                       "name": ("survey_personnel.surveyor_name", "survey_personnel.supervisor_name", "health_events.veterinarian_name",
                                "vaccinations.administered_by", "vital_events.reporting_officer", "breeding.ai_technician_name"),
                       "date": ("animals.date_of_birth", "animals.registration_date", "health_events.date_onset", "health_events.date_resolution",
                                "vaccinations.vaccination_date", "vital_events.event_date", "breeding.breeding_date",
                                "breeding.pregnancy_confirmation_date", "breeding.expected_calving_date"),
                       "number": ("animals.quantity", "animals.weight", "vital_events.offspring_count"),
                       "place": ("location.latitude", "location.longitude", "health_events.location_details", "vital_events.location_details", "breeding.location_details"),
                       "text": ("survey_personnel.surveyor_mobile_number", "survey_personnel.supervisor_mobile_number", "health_events.is_notifiable",
                                "health_events.treatment", "health_events.notes", "vital_events.notes", "breeding.ai_technique", "breeding.pregnancy_confirmed", "breeding.notes")},
    "development_agents.json": {"id": ("individual_id", "da_id", "fayda_fan"), "date": ("birth_year_ec", "birth_month_ec", "joined_date"),
                              "text": ("mobile_number", "email"), "place": ("geo_pcode",)},
}
NON_CODED_FIELDS = {(f, k): why for f, groups in _GROUPED_NON_CODED.items() for why, keys in groups.items() for k in keys}
NON_CODED_FIELDS.update({("crop_sown.json", "individual_id"): "id", ("crop_sown.json", "location.latitude"): "place", ("crop_sown.json", "location.longitude"): "place"})
_CROP_NON_CODED = {
    "id": ("land_ref", "land_id", "cluster_id", "cluster_land_id", "infestation_id"),
    "name": ("cluster_name", "local_name", "scientific_name", "da_name", "supervisor_name", "coordinator", "leader", "co_leader", "secretary", "pest_name", "pesticide_name", "disease_name", "fungicide_name", "weed_name"),
    "date": ("start_gc", "end_gc", "planned_date", "establishing_date", "actual_cultivation_date", "sowing_date", "observation_date", "harvest_date", "cluster_harvest_date"),
    "number": ("land_area", "planned_area", "expected_yield", "growth_duration_days", "planned_seed_qty", "planned_fertilizer_qty", "planned_labor", "cluster_area_hectare", "cluster_area_timad", "collected_land", "collected_quintal", "number_of_smallholders", "actual_crop_area", "actual_growth_duration_days", "actual_yield", "actual_seed_qty", "actual_fertilizer_qty", "area_sown", "cluster_area_sown", "fertilizer_qty", "estimated_damage_pct", "area_harvested", "cluster_area_harvested", "qty_harvested", "qty_stored", "qty_sold", "cluster_qty_harvested", "cluster_qty_stored", "cluster_qty_sold", "post_harvest_loss_pct"),
    "place": (*PLACE_LEVELS, "sub_kebele", "crop_latitude", "crop_longitude", "latitude", "longitude"),
    "text": ("da_mobile_number", "supervisor_mobile_number", "reference", "cluster_plan", "fpc_type", "collected_by_combiner", "is_planning_record_created", "is_plot_not_registered", "is_land_recorded", "is_cluster_land_recorded", "has_pest_disease", "cluster_has_pest_disease", "pesticide_type", "pesticide_frequency", "disease_control_method", "fungicide_type", "disease_frequency_of_application", "weed_control_method", "weedicide_frequency"),
}
for _s in ("planning", "clusters", "cultivation", "cultivation_clusters", "sowing", "infestations", "harvest"):
    NON_CODED_FIELDS.update({("crop_sown.json", f"{_s}.{k}"): why for why, keys in _CROP_NON_CODED.items() for k in keys})


def _records(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["development_agents"] if isinstance(data, dict) else data


def _leaves(obj, prefix=""):
    for k, v in obj.items():
        p = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            yield from _leaves(v, p)
        elif isinstance(v, list):
            for item in v:
                yield from _leaves(item, p) if isinstance(item, dict) else [(p, item)]
        else:
            yield p, v


class SampleCodeValuesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lists = {d["attribute_id"]: {v["value_code"]: v for v in d["values"]}
                     for f in ("codelists", "domains") for p in (PACK / f).rglob("*.json")
                     for d in [json.loads(p.read_text(encoding="utf-8"))] if "attribute_id" in d and "values" in d}
        cls.geo = {v["level_value_id"]: v for v in json.loads((PACK / "values.json").read_text(encoding="utf-8"))}

    def test_all_sample_fields_mapped_and_valid(self):
        errors = []
        for path in sorted(SAMPLES.glob("*.json")):
            for idx, rec in enumerate(_records(path)):
                rid = rec.get("da_id") or rec.get("individual_id") or rec.get("household_id") or idx
                for field, val in _leaves(rec):
                    key = (path.name, field)
                    if key in CODED_FIELDS:
                        if val not in (None, "") and val not in self.lists.get(CODED_FIELDS[key], {}):
                            errors.append(f"{path.name} {rid} {field}: {val!r} not in {CODED_FIELDS[key]}")
                    elif key in NON_CODED_FIELDS:
                        if NON_CODED_FIELDS[key] == "place" and val not in (None, "") and (
                            field.endswith("geo_pcode") or field.rsplit(".", 1)[-1] in PLACE_LEVELS
                        ) and val not in self.geo:
                            errors.append(f"{path.name} {rid} {field}: {val!r} not in geography")
                    else:
                        errors.append(f"{path.name} {rid} {field}: unmapped field")
        self.assertFalse(errors, "\n".join(errors))

    def test_cluster_established_within_season(self):
        """The crop registry refuses a cluster whose Establishing date lies outside its Start and End date."""
        errors = []
        for rec in _records(SAMPLES / "crop_sown.json"):
            for sec in ("clusters", "cultivation_clusters"):
                for row in rec.get(sec) or []:
                    start, day, end = row.get("start_gc"), row.get("establishing_date"), row.get("end_gc")
                    if day and ((start and day < start) or (end and day > end)):
                        errors.append(f"crop_sown.json {rec.get('individual_id')} {sec}: establishing_date {day} not in {start} to {end}")
        self.assertFalse(errors, "\n".join(errors))

    def test_dependent_lists_and_place_hierarchy(self):
        errors, comm, var = [], self.lists["CROP_COMMODITY"], self.lists["SEED_VARIETY"]
        vacc, ltype, breed = self.lists["VACCINE_TYPE"], self.lists["LIVESTOCK_TYPE"], self.lists["LIVESTOCK_BREED"]
        for rec in _records(SAMPLES / "crop_sown.json"):
            rid = rec.get("individual_id")
            for sec in ("planning", "cultivation", "clusters", "cultivation_clusters"):
                for row in rec.get(sec) or []:
                    c, cat, sv = row.get("commodity"), row.get("crop_category"), row.get("seed_variety")
                    if c and cat and (comm.get(c, {}).get("attributes") or {}).get("category") not in (None, cat):
                        errors.append(f"crop_sown.json {rid} {sec}: category {cat!r} mismatches {c!r}")
                    if c and sv and (var.get(sv, {}).get("attributes") or {}).get("crop") not in (None, c):
                        errors.append(f"crop_sown.json {rid} {sec}: seed_variety {sv!r} mismatches {c!r}")
                    for parent, child in zip(PLACE_LEVELS, PLACE_LEVELS[1:]):
                        if row.get(parent) and row.get(child) and self.geo.get(row[child], {}).get("parent_level_value_id") != row[parent]:
                            errors.append(f"crop_sown.json {rid} {sec}: {child} {row[child]!r} not under {parent} {row[parent]!r}")
        for rec in _records(SAMPLES / "livestock.json"):
            rid = rec.get("individual_id")
            for row in rec.get("vaccinations") or []:
                sp = (vacc.get(row.get("vaccine_type"), {}).get("attributes") or {}).get("species")
                if sp and row.get("species") and sp != row["species"]:
                    errors.append(f"livestock.json {rid} vaccinations: {row['vaccine_type']!r} not for {row['species']!r}")
            for row in rec.get("animals") or []:
                sp = (breed.get(row.get("breed"), {}).get("attributes") or {}).get("species")
                if sp and row.get("species") and sp.upper() != row["species"].upper():
                    errors.append(f"livestock.json {rid} animals: breed {row['breed']!r} not for {row['species']!r}")
        for rec in _records(SAMPLES / "farms.json"):
            for row in rec.get("livestock") or []:
                bsp = (breed.get(row.get("breed"), {}).get("attributes") or {}).get("species")
                tsp = (ltype.get(row.get("livestock_type"), {}).get("attributes") or {}).get("species")
                if bsp and tsp and bsp.upper() != tsp.upper():
                    errors.append(f"farms.json {rec.get('individual_id')} livestock: breed {row['breed']!r} not for {row['livestock_type']!r}")
        self.assertFalse(errors, "\n".join(errors))
