# Database Design

The canonical hierarchy is evidence-first and never requires a landing page for a creative to exist.

- `pi_v2_advertisers` owns advertiser identity.
- `pi_v2_scan_runs` identifies an immutable imported scan.
- `pi_v2_creatives` and `pi_v2_landing_pages` are independent evidence masters.
- `pi_v2_landing_content` stores per-scan landing-page text evidence: fetched/final URLs, HTTP status, source language, title, meta description, H1, canonical URL, normalized visible text, content fingerprint, and safe capture failure status.
- Observation tables use `(advertiser_id, source_scan_id, entity identity)` uniqueness.
- `pi_v2_landing_creative_observations` records per-scan relationship evidence.
- Stories, topics, and campaigns link back to evidence through normalized link tables.
- Assets store metadata and local file paths; media bytes are not database state.

Lifecycle fields separate latest scan status from grace-period activity. Evergreen analysis must use distinct scan dates, not scan count alone.

## Intelligence Semantics

`LANDING PAGE` means evidence/source. Landing pages and `pi_v2_landing_content` preserve advertiser source URLs, page text, language, and capture status.

`STORY` means the canonical publishable content object. `pi_v2_stories` stores the story shell/generated article fields; `pi_v2_story_fingerprints` stores deterministic local matching evidence; `pi_v2_landing_story_links` maps many landing pages to one story; `pi_v2_campaign_story_links` derives campaign relationships through landing-page evidence.

`CAMPAIGN` means competitor advertiser paid-acquisition and creative strategy intelligence used later to inform our own Google/Meta campaign setup for similar topics. A campaign is advertiser-scoped and grouped from observed landing destinations, creatives, creative assets, formats, timing, and topic overlaps. A campaign may link to topics, but its identity is not the topic identity.

`TOPIC` is transitional/internal derived classification pending the Story migration. Topics continue to work for audit and compatibility, but they are not the future publishing object.

Local intelligence decides `SAME_STORY` versus `NEW_STORY`. OpenAI or any future generation provider may run only after local matching has already returned `NEW_STORY`; it must not perform duplicate detection, candidate selection, similarity scoring, matching, or fingerprint generation.
