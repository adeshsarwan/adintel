# Migration and Rollback Notes

## Before migration

```bash
pg_dump "$DATABASE_URL" --format=custom --file=before_pi_v2_beta1.dump
```

## Forward migration

`python main.py migrate` first renames known Alpha prototype tables to `pi_alpha2_*`, then creates canonical tables. Legacy `pi_*` evidence is not deleted or modified by the backfill.

`python main.py backfill` uses `ON CONFLICT` guards and can be repeated. Run `python main.py validate` after every run.

## Rollback strategy

Beta 1 uses additive migration and preserved source tables. The safest rollback is restoring the pre-migration dump. A manual rollback can drop canonical `pi_v2_*` tables in dependency order, but should only be used after confirming `pi_alpha2_*` and legacy `pi_*` tables are intact.

Do not rename `pi_alpha2_*` tables back while canonical tables exist. Do not delete legacy tables until count and relationship validation passes on real data.
