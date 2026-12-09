# Client data load (MoA / Ethio-Seed / LIS workbooks) as MDS drafts

`build_client_drafts.py` reads the client's workbooks and writes one SQL file that opens a
**DRAFT** version of each list (and of the geography) whose ACTIVE entries are exactly the
client's rows, with the client's codes. Nothing is published: each draft is submitted and
approved in the UI by two different people.

The workbooks are client data and are **not** in this repository. Put them in `client-data/`
next to this folder's `out/` before running:

| Workbook | Sheets used | MDS list |
|---|---|---|
| `crop_catalog.xlsx` | Crop Categories, Ecological Zones, Crop Catalog | `CROP_CATEGORY`, `AGRO_ECOLOGICAL_ZONE`, `CROP_COMMODITY` |
| `seed_catalog.xlsx` | Seed Catalog, Demand Trend by Crop | `CROP_COMMODITY.seed_demand_trend` |
| `crop-catalog-seed-catalog-list.xlsx` | crop-variety--seed-catalog | `SEED_VARIETY` (linked to the crops by name) |
| `livestock_catalog.xlsx` | Livestock Catalog, Population by Year | `LIVESTOCK_SPECIES`; `LIVESTOCK_BREED` and `VACCINE_TYPE` re-pointed to the new species codes |
| `location_catalog.xlsx` | Regions, Zones, Woredas | Geography (country, region, zone, woreda) |
| `Kebeles.csv` | | not loaded: mapping report only, until the client confirms the woreda codes |

Rules: entries of the current version that are not in the client data stay in the draft as
RETIRED (MDS never deletes a published code); fields the client supplies are added to the
schema; fields it does not supply are no longer required.

```bash
docker run --rm -v "$PWD":/w -w /w python:3.12-slim sh -c \
  'pip install -q openpyxl && python -I build_client_drafts.py'
# out/client_data_drafts.sql, out/load_report.csv, out/kebele_woreda_mapping_report.csv
```

Run the generated SQL on a Master Data database seeded from the ETH-OAN pack, dry run first (replace the
final `COMMIT;` with `ROLLBACK;`). Approve in this order: Crop category, Agro-ecological zone,
Crop, Seed variety, Livestock species, then Livestock breed and Vaccine type; Geography any time.
