# MDS COSS extensions (SQL)

> **Reference data is not seeded with SQL.** The lists, schemas and values these files used to write
> are in the ETH-OAN pack JSON now (`packs/ETH-OAN/codelists/`, `packs/ETH-OAN/domains/agriculture/`,
> including `input_catalog.json` and the Ethio-Seed / MoA fields), loaded by the official pack loader,
> which opens a DRAFT for every changed list. The `mds_id` and certification triggers are installed by
> the Master Data API hook (COSS mds repo, `sitecustomize.py`). `01` and `02` are kept only for a
> database seeded before that; add new data to the pack JSON, never here.

Database changes the COSS Master Data Service extension applies on top of the **ETH** country
pack. They extend the pack's own lists in place (no `*_CATALOG` copies). Run them after the pack
has been loaded (`load_geo_pack.py --load geo,codelists --domains agriculture`), in this order:

| File | What it does |
|---|---|
| `01_seed_input_catalog.sql` | Creates `INPUT_CATALOG` (Agricultural Inputs); the ETH pack has no inputs list. |
| `02_migrate_coss_extensions_to_eth.sql` | `g2p_attributes.table_type` (catalog / lookup), the `mds_id` trigger, extended attribute schemas, and the Ethio-Seed / MoA enrichments on `CROP_COMMODITY`, `CROP_CATEGORY`, `AGRO_ECOLOGICAL_ZONE`, `SEED_VARIETY`, `SEED_TYPE`, `LIVESTOCK_SPECIES`, `LIVESTOCK_BREED`, `LIVESTOCK_BREED_NAME` and the livestock lookups. |
| `03_add_geo_unit_fields.sql` | Adds `attributes` to geo units (P-code, admin names, lat/long, shape metadata from OCHA COD-AB) and a trigger (`trg_g2p_coss_geo_level_value_attributes`) that copies them when MDS materialises a geography version. No core function is replaced. |
| `cleanup_coss_local_catalogs.sql` | Optional. Only for databases seeded with the old client scripts: deletes the legacy `CROP_CATALOG`, `SEED_CATALOG`, `LIVESTOCK_CATALOG`, … lists. Run it before `01`. |

Each file is one transaction and is idempotent, so re-running it is safe.

```bash
for f in 01_seed_input_catalog.sql 02_migrate_coss_extensions_to_eth.sql 03_add_geo_unit_fields.sql; do
  psql -v ON_ERROR_STOP=1 -h <host> -U <user> -d master_data -f "scripts/mds-extensions/$f"
done
```

Kubernetes:

```bash
for f in 01_seed_input_catalog.sql 02_migrate_coss_extensions_to_eth.sql 03_add_geo_unit_fields.sql; do
  kubectl -n <env> exec -i mds-postgres-0 -- psql -v ON_ERROR_STOP=1 -U postgres -d master_data < "scripts/mds-extensions/$f"
done
```

The API side of the extension (`sitecustomize.py` in the mds repo) reads `table_type` and the geo
`attributes`, and installs the same geo attributes trigger at start-up. None of these files replaces a core
MDS function or table: they add columns, their own functions and triggers, and data. Older versions of
`03` replaced `g2p_catalogue_materialise_geo()`; restarting the API (its start-up migration) restores the
core version.
`certification_status` is always upper case: `CERTIFIED`, `UNCERTIFIED` or `PROVISIONAL`. This is
the same as `install_auto_certification_triggers.sql` in `scripts/`, which can be installed alongside
these (different trigger names). `02` also converts older `Certified` / `Uncertified` values and
schemas to upper case.
