# MDS COSS extensions (SQL)

**Reference data is not seeded with SQL.** Every list, schema and value (Gen1 codes, Ethio-Seed /
MoA fields, `INPUT_CATALOG`, `certification_status`, …) is in the ETH-OAN pack JSON
(`packs/ETH-OAN/codelists/`, `packs/ETH-OAN/domains/agriculture/`), loaded by the official pack
loader, which opens a DRAFT for every changed list. Add new data there, never as SQL here.

Database structure is not here either: the `table_type` column, the `mds_id` trigger and the
catalogue certification trigger are installed by the Master Data API hook (COSS mds repo,
`sitecustomize.py`) with the API's own migration.

What is left here:

| File | What it does |
|---|---|
| `03_add_geo_unit_fields.sql` | Adds `attributes` to geo units (P-code, admin names, lat/long, shape metadata from OCHA COD-AB) and a trigger (`trg_g2p_coss_geo_level_value_attributes`) that copies them when MDS materialises a geography version. No core function is replaced. Run after the geography is loaded; one transaction, safe to re-run. To be replaced by unit attributes in the pack's `values.json`. |
| `client-data/` | Builds MDS drafts from the client's workbooks (see its README). |

```bash
psql -v ON_ERROR_STOP=1 -h <host> -U <user> -d master_data -f scripts/mds-extensions/03_add_geo_unit_fields.sql
# Kubernetes
kubectl -n <env> exec -i mds-postgres-0 -- psql -v ON_ERROR_STOP=1 -U postgres -d master_data < scripts/mds-extensions/03_add_geo_unit_fields.sql
```

Removed (their content now lives in the pack JSON or the API hook): `01_seed_input_catalog.sql`,
`02_migrate_coss_extensions_to_eth.sql`, `cleanup_coss_local_catalogs.sql`, and
`scripts/install_auto_certification_triggers.sql` with `scripts/apply_certification_flag.py`.
