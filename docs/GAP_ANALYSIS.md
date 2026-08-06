# Alpha 2 to Beta 1 Gap Analysis

| Area | Alpha 2 finding | Beta 1 response |
|---|---|---|
| Namespace isolation | Evidence remained in legacy `pi_*`; only some derived/asset tables used `pi_v2_*`. | Canonical evidence, observations, assets, topics, campaigns, opportunities, scans, and stages are all `pi_v2_*`. |
| Existing v2 collisions | Alpha tables already occupied several proposed names. | Migration preserves them as `pi_alpha2_*` before canonical creation. |
| Migration control | SQL files were executed directly with no ledger/checksum. | Adds ordered migration discovery, ledger, and checksum drift protection. |
| Backfill scope | `backfill_v2()` only created one campaign per topic. | Backfills advertisers, scans, creatives, landings, immutable observations, relationships, topics, and Alpha 2 assets. |
| Referential integrity | Most relationships had no foreign keys. | Adds composite foreign keys from observations and links to evidence masters. |
| Idempotency | Legacy partial indexes existed, but canonical v2 idempotency was not proven. | Adds explicit immutable uniqueness contracts and duplicate validation. |
| Creative without landing | Legacy ingest could preserve creatives, but v2 had no canonical proof. | Creative master and observation are independent of landing extraction. |
| Asset package | `httpx` imported but absent from requirements; paths were metadata but schema was prototype-only. | Declares `httpx`, adds canonical assets and evidence links, keeps PostgreSQL authoritative. |
| Pipeline status | Tables lacked full requested fields and scanner integration. | Canonical stage schema includes totals, failures, warnings, workers, message, timing; scanner integration remains Beta 3. |
| Opportunities | UI routes were placeholders. | Canonical tables exist; deterministic generation remains later work. |
| Tests | None. | Adds schema-contract, migration-order, namespace, and dependency tests. |
| Rollback | None documented. | Adds backup-first and archive/drop rollback notes. |
