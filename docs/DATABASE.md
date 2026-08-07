# Database Design

The canonical hierarchy is evidence-first and never requires a landing page for a creative to exist.

- `pi_v2_advertisers` owns advertiser identity.
- `pi_v2_scan_runs` identifies an immutable imported scan.
- `pi_v2_creatives` and `pi_v2_landing_pages` are independent evidence masters.
- `pi_v2_landing_content` stores per-scan landing-page text evidence: fetched/final URLs, HTTP status, source language, title, meta description, H1, canonical URL, normalized visible text, content fingerprint, and safe capture failure status.
- Observation tables use `(advertiser_id, source_scan_id, entity identity)` uniqueness.
- `pi_v2_landing_creative_observations` records per-scan relationship evidence.
- Topics and campaigns link back to evidence through normalized link tables.
- Assets store metadata and local file paths; media bytes are not database state.

Lifecycle fields separate latest scan status from grace-period activity. Evergreen analysis must use distinct scan dates, not scan count alone.

## Intelligence Semantics

`TOPIC` means landing-page content intelligence used for publishing inventory. A topic is derived from page title, H1, meta description, meaningful visible text, source language, and content fingerprint evidence. Source-language evidence remains in `pi_v2_landing_content`; `pi_v2_topics` stores the canonical identity and title status. The first implementation consolidates exact and normalized duplicate evidence and reuses existing canonical links. It does not make unsupported multilingual semantic merges.

`CAMPAIGN` means competitor advertiser paid-acquisition and creative strategy intelligence used later to inform our own Google/Meta campaign setup for similar topics. A campaign is advertiser-scoped and grouped from observed landing destinations, creatives, creative assets, formats, timing, and topic overlaps. A campaign may link to topics, but its identity is not the topic identity.
