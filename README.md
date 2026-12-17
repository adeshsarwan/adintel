# Niche finder (branch `feature/niche-finder`)

Goal: find the niches (topic × country) in Brazil, Argentina and Europe where operators keep buying traffic into pages that run high-paying Google Ad Manager display ads.

This branch adds four things on top of Publisher Intelligence v2:

1. **Raw ad URLs.** The scanner still uses the cleaned URL as the landing key, but now stores the destination with every parameter (`utm_*`, `gclid`, `fbclid`, sub IDs) in `original_url` and `observed_url`.
2. **Browser landing crawl.** A new `landing_crawl` scan stage opens every landing page in Chromium as a mobile visitor from the scan's country (local language and timezone), through a residential proxy when one is configured. Media and fonts are blocked to save proxy traffic.
3. **Redirect chains.** Every hop (HTTP redirects and JavaScript or meta redirects) is stored per crawl.
4. **Ad-stack detection.** Per page: Google Ad Manager network codes, slots and refreshes; Prebid bidders and the CPM of every bid; AdSense client IDs; AdSense for Search / related-search units; sticky ad units; ad-tech vendors called; and the site's `ads.txt` (Google DIRECT publisher IDs often identify the operator across domains).

Results go to `pi_v2_landing_crawls` (migration `009`). The landing-content stage now reads the HTML the browser saw, so content and topics come from the page a local visitor gets rather than a bot's view.

Bid CPMs come from a visitor with no browsing history, so they are lower than real users get. Use them to compare niches, not as expected revenue. Pages using Ad Manager without Prebid show their ad stack but no prices.

AI story writing and Vexulor publishing are off unless `PI_STORY_PIPELINE=1`.

## Try it

```bash
python main.py migrate
playwright install chromium

# One page, as a Brazilian mobile visitor, without a proxy:
python main.py crawl-url --url "https://example.com/article" --country BR --no-proxy

# All known landing pages of one advertiser, as an Argentine visitor:
python main.py crawl-landings --advertiser-id AR02962269884995600385 --country AR --limit 20
```

Scans launched from the frontend with Region `BR`, `AR` or an EU country code crawl as a visitor from that country. With Region `anywhere`, the crawl uses `PI_CRAWL_DEFAULT_COUNTRY`.

Settings are listed at the end of `.env.example`. Deployment on Google Compute Engine: `docs/GCE_DEPLOYMENT.md`.

## Useful query

```sql
SELECT country, final_domain, monetization, prebid_bidder_count, max_bid_cpm_usd, median_bid_cpm_usd,
       refresh_detected, sticky_detected, ads_txt_google_direct, crawled_at
FROM pi_v2_landing_crawls
WHERE status = 'captured'
ORDER BY median_bid_cpm_usd DESC NULLS LAST
LIMIT 50;
```

---

# Publisher Intelligence v2 Beta 1 — Scan Integration

This build upgrades the canonical PostgreSQL Beta foundation with the first native operator frontend and live scan workflow.

## Included flow

1. Open the frontend.
2. Launch a scan using an advertiser ID or Google Ads Transparency URL.
3. Upsert the advertiser into `pi_v2_advertisers`.
4. Create a distinct `pi_v2_scan_runs` row.
5. Discover creatives through a Playwright Chromium browser.
6. Optionally visit creative detail pages and resolve landing/media references.
7. Write evidence and immutable observations directly to canonical `pi_v2_*` tables.
8. When downstream processing is enabled, select primary assets, capture landing content, map canonical Stories, generate new Story drafts, publish eligible Stories to Vexulor, derive compatibility topics, and derive advertiser campaign families.
9. Poll and display live stage progress.
10. Inspect advertiser scan history, creative/landing evidence, Stories, topics, campaigns, and observations.
11. Run database validation from CLI or `/validation`.

No legacy `pi_*` database is required by the scan path.

## Upgrade the already-installed Beta database

```bash
cd /Users/adeshsarwan/Code/google_transparency_debug/adintel_publisher_intelligence_v2_beta1
source .venv/bin/activate
cp .env.example .env
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python main.py migrate
python main.py migration-status
python main.py validate
```

Then edit `.env` and set:

```text
OPENAI_API_KEY=...
```

Do not commit `.env` or real credentials. Keep only placeholder values in `.env.example`.

Migration `006_story_intelligence` adds canonical Stories, local story fingerprints, landing-story mappings, and campaign-story mappings without editing earlier migrations.

## Start the frontend

```bash
python main.py serve --reload
```

Open:

```text
http://127.0.0.1:8765
```

## First scan test

Use the Launch Scan modal. Enter either:

```text
AR02962269884995600385
```

or a Google Ads Transparency advertiser URL.

Recommended initial settings:

```text
Region: US
Ad limit: 10
Fetch detail pages: enabled
Decode creative previews: enabled
Continue pipeline after import: enabled
```

Begin with 10 rather than 50 to validate browser compatibility and current Google page structure.

After completion:

```bash
python main.py validate
```

Then open the advertiser page and launch a second scan. Creative and landing entities are reused, while the second scan receives its own immutable observation rows.

## Important live-scanner status

Google Ads Transparency is a dynamic external site and may change its DOM, consent flow or anti-automation behaviour. This package contains a real Playwright collector, not a simulated scan, but the first run on your Mac is the required compatibility test. A failed run remains visible with its stage and error message in PostgreSQL and the frontend.

When **Continue pipeline after import** is disabled, downstream intelligence stages are shown as skipped. When enabled, deterministic asset selection, landing content capture, Story detection, OpenAI Story generation, Vexulor publishing, topic derivation, and campaign derivation run against PostgreSQL evidence. Generation only runs for newly created Stories. If `OPENAI_API_KEY` is not configured, new Stories remain pending with a warning instead of failing the scan. `media_download` and `video_intelligence` remain non-blocking enrichment stages and may report `not_configured`; their absence does not block Stories, topics, or campaigns.

Stories are the canonical publishable content objects. Landing pages are evidence/sources. Campaigns represent competitor advertiser paid-acquisition and creative strategy intelligence. Topics remain transitional/internal compatibility intelligence.

## Evidence extraction quality patch

This build tightens live collection before another development scan:

- only `/creative/CR...` detail URLs are accepted as creatives;
- Google account/navigation routes such as `ServiceLogin` are rejected;
- landing pages are extracted from CTA-like links and destination attributes, not every page anchor;
- redirect parameters such as `url`, `q`, `target`, `destination`, and `adurl` are unwrapped;
- Google interface domains (`safety.google`, `blog.google`, country Google domains, accounts/support/policies) are rejected as advertiser landings;
- media candidates are constrained to visible creative-sized images and video sources;
- scan `discovered_landings` now means unique normalized landing pages;
- extraction diagnostics are stored in `pi_v2_scan_runs.options->extraction_metrics`;
- `reset-data --yes` truncates development data while preserving migrations.

### Clean rerun

```bash
python main.py reset-data --yes
python main.py validate
python main.py serve --reload
```

Run 10 creatives first. Acceptance criteria:

- zero invalid creative IDs;
- zero Google interface landing domains;
- landing count represents unique normalized destinations;
- pipeline status reports creatives with destinations and extraction failures;
- validation remains green.
