# Domain lists

Code lists that vary by **domain as well as by country**. Crops are agricultural
*and* Ethiopian; a social registry install has no use for them.

Keeping them here rather than in `../codelists/` means one artifact per country
without every install loading every domain's lists — a Farmer Registry reads
`agriculture/`, NSR ignores it. Master Data loads a domain only when its chart
names it (`geoSeed.domains: [agriculture]`); registries then read the lists live
from Master Data.

The file format is identical to `../codelists/`, and `validate_pack.py` checks
both. An `attribute_id` must be unique across `codelists/` and every domain:
Master Data holds them in one table. Roles (`../../roles.json`) apply here too if
platform logic ever needs to reason about a domain value's meaning; none do today.

## agriculture/

| Lists | Used by |
|---|---|
| `CROP_COMMODITY`, `CROP_END_USE`, `CROP_SEASON`, `CURRENT_LAND_USE`, `FARMER_CLUSTER_ROLE`, `FARMING_TYPE`, `LAND_OWNERSHIP_TYPE`, `LAND_SIZE_UNIT`, `LIVESTOCK_BREED`, `LIVESTOCK_SYSTEM`, `LIVESTOCK_TYPE`, `MEANS_OF_ACQUISITION`, `SOURCE_OF_INCOME`, `WATER_SOURCE`; from `eth_oan_additions/`: `LIVESTOCK_BODY_CONDITION`, `LIVESTOCK_PRODUCTION_TYPE`, `LAND_DOCUMENT_TYPE`, `FARMER_DOCUMENT_TYPE`, `FINANCE_ACCESS_TYPE` | Farmer Registry |
| `CROP_COMMODITY` (with `CROP_CATEGORY`), `CROP_SEASON`, `CROP_YEAR`, `SOIL_FERTILITY`, `WATER_SOURCE`, and the crop-season lists: `CROPPING_SYSTEM`, `LAND_PREPARATION_METHOD`, `IRRIGATION_SOURCE`, `IRRIGATION_METHOD`, `SEED_TYPE`, `SEED_SOURCE`, `SEED_VARIETY`, `SOWING_METHOD`, `FERTILIZER_TYPE`, `FARM_MACHINERY`, `CROP_GROWTH_STAGE`, `CROP_CONDITION`, `INFESTATION_TYPE`, `INFESTATION_AGENT`, `INFESTATION_SEVERITY`, `PEST_CONTROL_ACTION`, `CROP_DAMAGE_CAUSE`, `AGRO_ECOLOGICAL_ZONE` | Crop Sown Registry |
| `LIVESTOCK_SPECIES`, `LIVESTOCK_BREED` (per species), `LIVESTOCK_SEX` and `VACCINE_TYPE` (per species), `LIVESTOCK_DISEASE`; from `eth_oan_additions/`: `LIVESTOCK_HEALTH_STATUS`, `LIVESTOCK_VACCINATION_STATUS`, `LIVESTOCK_HEALTH_EVENT_TYPE`, `LIVESTOCK_VITAL_EVENT_TYPE`, `LIVESTOCK_BREEDING_METHOD`, `LIVESTOCK_EVENT_LOCATION`, `LIVESTOCK_CAUSE_OF_DEATH`, `LIVESTOCK_BREEDING_OUTCOME`, `LIVESTOCK_RETAG_REASON` | Livestock Registry |

**Not agriculture, so not here.** A list belongs in `agriculture/` only if it describes farming: land, crops, livestock, farm inputs, the farmer's cluster or cooperative. The Development Agent registry's lists (`DA_EDUCATION_LEVEL`, `DA_SPECIALISATION`, `DA_POSITION`, `DA_SOURCE`, `DA_RELATIONSHIP`, `DA_MARITAL_STATUS`), the Staff register's (`STAFF_DEPARTMENT`, `STAFF_POSITION`) and the record workflow's `APPROVAL_STATUS` describe people, organisations and workflow, so they live in `../codelists/`. Which folder a list is in never changes its `attribute_id`, and Master Data holds both in one table.

Seasons follow Ethiopia's CSA Agricultural Sample Survey: Meher (main rains),
Belg (short rains) and irrigated dry-season production. Each list's codes carry a
short list prefix (`SEASON_MEHER`, `SEV_HIGH`) so a code names its list on its own.
`CROP_SEASON` carries each season's window as `start_month`, `start_day`, `end_month` and
`end_day` (the same every year; the registry adds the year from the crop year, and a
window whose end comes before its start runs past the year end). The dates come from
ATI's crop calendar for Amhara, Benishangul Gumuz and Gambela (shared 24 Dec 2026): each
season runs from the earliest planting start to the latest end of harvest of any crop and
zone in it (Meher 15 Mar - 30 Dec, Belg 20 Feb - 20 Jul, Irrigation 10 Oct - 10 Mar). They come
from `scripts/packs/eth_oan_additions/attributes/domains/agriculture/crop_season.json`.

Crops follow the Ministry of Agriculture's crop variety list: `CROP_COMMODITY` has
one entry per MoA crop, plus `CROP_MALT_BARLEY` and `CROP_OTHER`. A list may carry
typed attributes: an `attribute_schema` (JSON Schema) and `attributes` per value,
where `x-list-ref` names another list (a crop's `category` is a `CROP_CATEGORY`
code; a variety's `crop` is a `CROP_COMMODITY` code). `validate_pack.py` checks
them. On an existing install, approve the `CROP_COMMODITY` draft before
`SEED_VARIETY`'s, whose varieties refer to the new crops.

`CROP_CALENDAR` says when each crop is planted, grows, matures and is harvested, by
zone and season: one value per zone, crop and season (`CAL_ET0313_MAIZE_MEHER`), with
`crop` (a `CROP_COMMODITY` code), `season` (a `CROP_SEASON` code), `region` and `zone`
(admin area codes of this pack's geography) and, for each stage (`planting`,
`vegetative`, `maturity`, `harvest`), a start and end month and day, read like the
season windows. A stage with no dates in the source is left out, and `note` says what
was read from the source and how. The dates are ATI's crop calendar for Amhara,
Benishangul Gumuz and Gambela (shared 24 Dec 2026); the other regions are not in it
yet. No registry reads the list yet. It comes from
`scripts/packs/eth_oan_additions/domains/agriculture/crop_calendar.json`.
`scripts/packs/test_crop_calendar.py` checks that each zone, crop and season has one
value, that each zone sits in its region, and that every date is a real day.

ETH-OAN also carries the COSS enrichment that used to be applied with SQL: Ethio-Seed / MoA fields
on `CROP_COMMODITY` (`es_code`, `known_for`, `isolation_distance`, …), `CROP_CATEGORY`,
`AGRO_ECOLOGICAL_ZONE`, `SEED_TYPE`, `SEED_VARIETY` and the livestock lists, `certification_status`
on the catalogues, and `INPUT_CATALOG` (`input_catalog.json`, agricultural inputs). Values follow
Gen1's codes and names (see `../README.md`); `scripts/packs/sources/gen1_alignment/crosswalk.csv`
gives each Gen1 value its code before and after, and the registries move their stored records.
All of it comes from `scripts/packs/eth_oan_additions/`; rebuild with
`build_eth_oan_pack.py`, never edit these files by hand.
