from __future__ import annotations

from app.db.connection import connect

CHECKS = {
 "orphan_creative_observations": "SELECT count(*) AS n FROM pi_v2_creative_observations o LEFT JOIN pi_v2_creatives c USING(advertiser_id,creative_id) WHERE c.creative_id IS NULL",
 "orphan_landing_observations": "SELECT count(*) AS n FROM pi_v2_landing_observations o LEFT JOIN pi_v2_landing_pages l USING(advertiser_id,landing_key) WHERE l.landing_key IS NULL",
 "orphan_landing_creative_links": "SELECT count(*) AS n FROM pi_v2_landing_creative_links x LEFT JOIN pi_v2_landing_pages l USING(advertiser_id,landing_key) LEFT JOIN pi_v2_creatives c USING(advertiser_id,creative_id) WHERE l.landing_key IS NULL OR c.creative_id IS NULL",
 "orphan_topic_landing_links": "SELECT count(*) AS n FROM pi_v2_topic_landing_links x LEFT JOIN pi_v2_topics t USING(advertiser_id,topic_key) LEFT JOIN pi_v2_landing_pages l USING(advertiser_id,landing_key) WHERE t.topic_key IS NULL OR l.landing_key IS NULL",
 "orphan_topic_creative_links": "SELECT count(*) AS n FROM pi_v2_topic_creative_links x LEFT JOIN pi_v2_topics t USING(advertiser_id,topic_key) LEFT JOIN pi_v2_creatives c USING(advertiser_id,creative_id) WHERE t.topic_key IS NULL OR c.creative_id IS NULL",
 "orphan_landing_story_links": "SELECT count(*) AS n FROM pi_v2_landing_story_links x LEFT JOIN pi_v2_stories s ON s.id=x.story_id LEFT JOIN pi_v2_landing_pages l USING(advertiser_id,landing_key) WHERE s.id IS NULL OR l.landing_key IS NULL",
 "orphan_campaign_story_links": "SELECT count(*) AS n FROM pi_v2_campaign_story_links x LEFT JOIN pi_v2_stories s ON s.id=x.story_id LEFT JOIN pi_v2_campaigns c USING(advertiser_id,campaign_key) WHERE s.id IS NULL OR c.campaign_key IS NULL",
 "orphan_story_fingerprints": "SELECT count(*) AS n FROM pi_v2_story_fingerprints f LEFT JOIN pi_v2_stories s ON s.id=f.story_id WHERE s.id IS NULL",
 "duplicate_creative_observations": "SELECT count(*) AS n FROM (SELECT advertiser_id,source_scan_id,creative_id,count(*) FROM pi_v2_creative_observations GROUP BY 1,2,3 HAVING count(*)>1) q",
 "duplicate_landing_observations": "SELECT count(*) AS n FROM (SELECT advertiser_id,source_scan_id,landing_key,count(*) FROM pi_v2_landing_observations GROUP BY 1,2,3 HAVING count(*)>1) q",
 "duplicate_relationship_observations": "SELECT count(*) AS n FROM (SELECT advertiser_id,source_scan_id,landing_key,creative_id,count(*) FROM pi_v2_landing_creative_observations GROUP BY 1,2,3,4 HAVING count(*)>1) q",
 "assets_with_missing_creatives": "SELECT count(*) AS n FROM pi_v2_creative_asset_links x LEFT JOIN pi_v2_creatives c USING(advertiser_id,creative_id) WHERE c.creative_id IS NULL",
 "invalid_creative_ids": "SELECT count(*) AS n FROM pi_v2_creatives WHERE creative_id !~* '^CR[0-9A-Za-z_-]{8,}$'",
 "google_interface_landings": "SELECT count(*) AS n FROM pi_v2_landing_pages WHERE lower(domain) IN ('adstransparency.google.com','accounts.google.com','support.google.com','policies.google.com','safety.google','blog.google','www.blog.google','google.com','www.google.com') OR lower(domain) ~ '^(www\\.)?google\\.[a-z.]{2,}$'",
}

def validate() -> dict:
    with connect() as conn:
        results = {name: conn.execute(sql).fetchone()['n'] for name,sql in CHECKS.items()}
        counts = conn.execute("""SELECT (SELECT count(*) FROM pi_v2_advertisers) advertisers,(SELECT count(*) FROM pi_v2_scan_runs) scans,(SELECT count(*) FROM pi_v2_creatives) creatives,(SELECT count(*) FROM pi_v2_landing_pages) landings,(SELECT count(*) FROM pi_v2_stories) stories,(SELECT count(*) FROM pi_v2_topics) topics,(SELECT count(*) FROM pi_v2_assets) assets""").fetchone()
    return {"ok": all(v == 0 for v in results.values()), "checks": results, "counts": dict(counts)}
