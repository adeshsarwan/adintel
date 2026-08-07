# Alpha 2 to Beta 1 Gap Analysis

| Area | Alpha 2 finding | Beta 1 response |
|---|---|---|
| Namespace isolation | Evidence remained in legacy `pi_*`; only some derived/asset tables used `pi_v2_*`. | Canonical evidence, observations, assets, topics, campaigns, opportunities, scans, and stages are all `pi_v2_*`. |
| Existing v2 collisions | Alpha tables already occupied several proposed names. | Migration preserves them as `pi_alpha2_*` before canonical creation. |
| Migration control | SQL files were executed directly with no ledger/checksum. | Adds ordered migration discovery, ledger, and checksum drift protection. |
| Backfill scope | `backfill_v2()` only created one campaign per topic. | Backfills advertisers, scans, creatives, landings, immutable observations, relationships, topics, and Alpha 2 assets. New campaign backfill now uses actual landing/creative relationships and marks old topic-derived synthetic campaign links as legacy audit evidence. |
| Referential integrity | Most relationships had no foreign keys. | Adds composite foreign keys from observations and links to evidence masters. |
| Idempotency | Legacy partial indexes existed, but canonical v2 idempotency was not proven. | Adds explicit immutable uniqueness contracts and duplicate validation. |
| Creative without landing | Legacy ingest could preserve creatives, but v2 had no canonical proof. | Creative master and observation are independent of landing extraction. |
| Asset package | `httpx` imported but absent from requirements; paths were metadata but schema was prototype-only. | Declares `httpx`, adds canonical assets and evidence links, keeps PostgreSQL authoritative. |
| Pipeline status | Tables lacked full requested fields and scanner integration. | Canonical stage schema includes totals, failures, warnings, workers, message, timing; live scans now run deterministic asset selection, landing content capture, topic derivation, and campaign derivation when the downstream pipeline is enabled. |
| Publishable object | Topic/opportunity concepts could be confused with publishable output. | Stories are now the canonical publishable object. Landing pages are evidence, campaigns are acquisition/creative intelligence, and topics remain transitional/internal classification. |
| Opportunities | UI routes were placeholders. | Historical opportunity tables remain for compatibility; the sidebar now exposes Stories instead of Story Opportunities. |
| Tests | None. | Adds schema-contract, migration-order, namespace, and dependency tests. |
| Rollback | None documented. | Adds backup-first and archive/drop rollback notes. |

## Deduction Engine Status

Topic intelligence is landing-page content intelligence for our publishing inventory. It starts from captured advertiser landing content, keeps source-language evidence intact, derives a content fingerprint, and writes canonical topic rows plus landing and creative links. Cross-language semantic deduplication is intentionally conservative: exact/normalized matches and existing canonical matches are reused, but unsupported multilingual merges are not fabricated.

Campaign intelligence is competitor advertiser paid-acquisition and creative strategy intelligence for future Google/Meta campaign planning. It groups observed advertiser behavior by landing families, creative relationships, asset evidence, and topic overlaps. Campaign identity is advertiser-scoped and separate from topic identity.

Story intelligence is the canonical publishing path. It generates local deterministic fingerprints from landing content, searches indexed local candidates, and makes a transparent `SAME_STORY` or `NEW_STORY` decision before any generation boundary can run. OpenAI is not used for duplicate detection or similarity matching. A generator can only receive cleaned story-source evidence after `NEW_STORY` has already been decided.
