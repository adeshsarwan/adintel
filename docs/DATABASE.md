# Database Design

The canonical hierarchy is evidence-first and never requires a landing page for a creative to exist.

- `pi_v2_advertisers` owns advertiser identity.
- `pi_v2_scan_runs` identifies an immutable imported scan.
- `pi_v2_creatives` and `pi_v2_landing_pages` are independent evidence masters.
- Observation tables use `(advertiser_id, source_scan_id, entity identity)` uniqueness.
- `pi_v2_landing_creative_observations` records per-scan relationship evidence.
- Topics and campaigns link back to evidence through normalized link tables.
- Assets store metadata and local file paths; media bytes are not database state.

Lifecycle fields separate latest scan status from grace-period activity. Evergreen analysis must use distinct scan dates, not scan count alone.
