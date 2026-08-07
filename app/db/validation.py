from __future__ import annotations

from app.db.connection import connect

CHECKS = {
    "orphan_scan_runs": "SELECT count(*) AS n FROM pi_v2_scan_runs r LEFT JOIN pi_v2_advertisers a ON a.advertiser_id=r.advertiser_id WHERE a.advertiser_id IS NULL",
    "orphan_pipeline_stage_runs": "SELECT count(*) AS n FROM pi_v2_pipeline_stage_runs s LEFT JOIN pi_v2_scan_runs r ON r.id=s.scan_run_id WHERE r.id IS NULL",
    "orphan_creatives": "SELECT count(*) AS n FROM pi_v2_creatives c LEFT JOIN pi_v2_advertisers a ON a.advertiser_id=c.advertiser_id WHERE a.advertiser_id IS NULL",
    "orphan_landing_pages": "SELECT count(*) AS n FROM pi_v2_landing_pages l LEFT JOIN pi_v2_advertisers a ON a.advertiser_id=l.advertiser_id WHERE a.advertiser_id IS NULL",
    "orphan_assets": "SELECT count(*) AS n FROM pi_v2_assets x LEFT JOIN pi_v2_advertisers a ON a.advertiser_id=x.advertiser_id WHERE a.advertiser_id IS NULL",
    "orphan_topics": "SELECT count(*) AS n FROM pi_v2_topics t LEFT JOIN pi_v2_advertisers a ON a.advertiser_id=t.advertiser_id WHERE a.advertiser_id IS NULL",
    "orphan_campaigns": "SELECT count(*) AS n FROM pi_v2_campaigns c LEFT JOIN pi_v2_advertisers a ON a.advertiser_id=c.advertiser_id WHERE a.advertiser_id IS NULL",
    "orphan_landing_content": "SELECT count(*) AS n FROM pi_v2_landing_content x LEFT JOIN pi_v2_scan_runs r ON r.id=x.scan_run_id LEFT JOIN pi_v2_landing_pages l ON l.advertiser_id=x.advertiser_id AND l.landing_key=x.landing_key WHERE r.id IS NULL OR l.landing_key IS NULL",
    "orphan_creative_observations": "SELECT count(*) AS n FROM pi_v2_creative_observations o LEFT JOIN pi_v2_scan_runs r ON r.id=o.scan_run_id LEFT JOIN pi_v2_creatives c ON c.advertiser_id=o.advertiser_id AND c.creative_id=o.creative_id WHERE r.id IS NULL OR c.creative_id IS NULL",
    "orphan_landing_observations": "SELECT count(*) AS n FROM pi_v2_landing_observations o LEFT JOIN pi_v2_scan_runs r ON r.id=o.scan_run_id LEFT JOIN pi_v2_landing_pages l ON l.advertiser_id=o.advertiser_id AND l.landing_key=o.landing_key WHERE r.id IS NULL OR l.landing_key IS NULL",
    "orphan_landing_creative_links": "SELECT count(*) AS n FROM pi_v2_landing_creative_links x LEFT JOIN pi_v2_landing_pages l ON l.advertiser_id=x.advertiser_id AND l.landing_key=x.landing_key LEFT JOIN pi_v2_creatives c ON c.advertiser_id=x.advertiser_id AND c.creative_id=x.creative_id WHERE l.landing_key IS NULL OR c.creative_id IS NULL",
    "orphan_landing_creative_observations": "SELECT count(*) AS n FROM pi_v2_landing_creative_observations x LEFT JOIN pi_v2_scan_runs r ON r.id=x.scan_run_id LEFT JOIN pi_v2_landing_creative_links l ON l.advertiser_id=x.advertiser_id AND l.landing_key=x.landing_key AND l.creative_id=x.creative_id WHERE r.id IS NULL OR l.creative_id IS NULL",
    "orphan_creative_asset_links": "SELECT count(*) AS n FROM pi_v2_creative_asset_links x LEFT JOIN pi_v2_creatives c ON c.advertiser_id=x.advertiser_id AND c.creative_id=x.creative_id LEFT JOIN pi_v2_assets a ON a.asset_key=x.asset_key AND a.advertiser_id=x.advertiser_id WHERE c.creative_id IS NULL OR a.asset_key IS NULL",
    "orphan_landing_asset_links": "SELECT count(*) AS n FROM pi_v2_landing_asset_links x LEFT JOIN pi_v2_landing_pages l ON l.advertiser_id=x.advertiser_id AND l.landing_key=x.landing_key LEFT JOIN pi_v2_assets a ON a.asset_key=x.asset_key AND a.advertiser_id=x.advertiser_id WHERE l.landing_key IS NULL OR a.asset_key IS NULL",
    "orphan_topic_observations": "SELECT count(*) AS n FROM pi_v2_topic_observations x LEFT JOIN pi_v2_scan_runs r ON r.id=x.scan_run_id LEFT JOIN pi_v2_topics t ON t.advertiser_id=x.advertiser_id AND t.topic_key=x.topic_key WHERE r.id IS NULL OR t.topic_key IS NULL",
    "orphan_topic_landing_links": "SELECT count(*) AS n FROM pi_v2_topic_landing_links x LEFT JOIN pi_v2_topics t ON t.advertiser_id=x.advertiser_id AND t.topic_key=x.topic_key LEFT JOIN pi_v2_landing_pages l ON l.advertiser_id=x.advertiser_id AND l.landing_key=x.landing_key WHERE t.topic_key IS NULL OR l.landing_key IS NULL",
    "orphan_topic_creative_links": "SELECT count(*) AS n FROM pi_v2_topic_creative_links x LEFT JOIN pi_v2_topics t ON t.advertiser_id=x.advertiser_id AND t.topic_key=x.topic_key LEFT JOIN pi_v2_creatives c ON c.advertiser_id=x.advertiser_id AND c.creative_id=x.creative_id WHERE t.topic_key IS NULL OR c.creative_id IS NULL",
    "orphan_campaign_observations": "SELECT count(*) AS n FROM pi_v2_campaign_observations x LEFT JOIN pi_v2_scan_runs r ON r.id=x.scan_run_id LEFT JOIN pi_v2_campaigns c ON c.advertiser_id=x.advertiser_id AND c.campaign_key=x.campaign_key WHERE r.id IS NULL OR c.campaign_key IS NULL",
    "orphan_campaign_topic_links": "SELECT count(*) AS n FROM pi_v2_campaign_topic_links x LEFT JOIN pi_v2_campaigns c ON c.advertiser_id=x.advertiser_id AND c.campaign_key=x.campaign_key LEFT JOIN pi_v2_topics t ON t.advertiser_id=x.advertiser_id AND t.topic_key=x.topic_key WHERE c.campaign_key IS NULL OR t.topic_key IS NULL",
    "orphan_campaign_landing_links": "SELECT count(*) AS n FROM pi_v2_campaign_landing_links x LEFT JOIN pi_v2_campaigns c ON c.advertiser_id=x.advertiser_id AND c.campaign_key=x.campaign_key LEFT JOIN pi_v2_landing_pages l ON l.advertiser_id=x.advertiser_id AND l.landing_key=x.landing_key WHERE c.campaign_key IS NULL OR l.landing_key IS NULL",
    "orphan_campaign_creative_links": "SELECT count(*) AS n FROM pi_v2_campaign_creative_links x LEFT JOIN pi_v2_campaigns c ON c.advertiser_id=x.advertiser_id AND c.campaign_key=x.campaign_key LEFT JOIN pi_v2_creatives cr ON cr.advertiser_id=x.advertiser_id AND cr.creative_id=x.creative_id WHERE c.campaign_key IS NULL OR cr.creative_id IS NULL",
    "orphan_campaign_asset_links": "SELECT count(*) AS n FROM pi_v2_campaign_asset_links x LEFT JOIN pi_v2_campaigns c ON c.advertiser_id=x.advertiser_id AND c.campaign_key=x.campaign_key LEFT JOIN pi_v2_assets a ON a.asset_key=x.asset_key AND a.advertiser_id=x.advertiser_id WHERE c.campaign_key IS NULL OR a.asset_key IS NULL",
    "orphan_story_opportunities": "SELECT count(*) AS n FROM pi_v2_story_opportunities x LEFT JOIN pi_v2_advertisers a ON a.advertiser_id=x.advertiser_id LEFT JOIN pi_v2_campaigns c ON c.advertiser_id=x.advertiser_id AND c.campaign_key=x.campaign_key LEFT JOIN pi_v2_topics t ON t.advertiser_id=x.advertiser_id AND t.topic_key=x.topic_key WHERE a.advertiser_id IS NULL OR (x.campaign_key IS NOT NULL AND c.campaign_key IS NULL) OR (x.topic_key IS NOT NULL AND t.topic_key IS NULL)",
    "orphan_game_opportunities": "SELECT count(*) AS n FROM pi_v2_game_opportunities x LEFT JOIN pi_v2_advertisers a ON a.advertiser_id=x.advertiser_id LEFT JOIN pi_v2_campaigns c ON c.advertiser_id=x.advertiser_id AND c.campaign_key=x.campaign_key LEFT JOIN pi_v2_topics t ON t.advertiser_id=x.advertiser_id AND t.topic_key=x.topic_key WHERE a.advertiser_id IS NULL OR (x.campaign_key IS NOT NULL AND c.campaign_key IS NULL) OR (x.topic_key IS NOT NULL AND t.topic_key IS NULL)",
    "orphan_landing_story_links": "SELECT count(*) AS n FROM pi_v2_landing_story_links x LEFT JOIN pi_v2_stories s ON s.id=x.story_id LEFT JOIN pi_v2_landing_pages l ON l.advertiser_id=x.advertiser_id AND l.landing_key=x.landing_key WHERE s.id IS NULL OR l.landing_key IS NULL",
    "orphan_campaign_story_links": "SELECT count(*) AS n FROM pi_v2_campaign_story_links x LEFT JOIN pi_v2_stories s ON s.id=x.story_id LEFT JOIN pi_v2_campaigns c ON c.advertiser_id=x.advertiser_id AND c.campaign_key=x.campaign_key WHERE s.id IS NULL OR c.campaign_key IS NULL",
    "orphan_story_fingerprints": "SELECT count(*) AS n FROM pi_v2_story_fingerprints f LEFT JOIN pi_v2_stories s ON s.id=f.story_id WHERE s.id IS NULL",
    "orphan_story_publications": "SELECT count(*) AS n FROM pi_v2_story_publications p LEFT JOIN pi_v2_stories s ON s.id=p.story_id WHERE s.id IS NULL",
    "duplicate_creative_observations": "SELECT count(*) AS n FROM (SELECT advertiser_id,source_scan_id,creative_id,count(*) FROM pi_v2_creative_observations GROUP BY 1,2,3 HAVING count(*)>1) q",
    "duplicate_landing_observations": "SELECT count(*) AS n FROM (SELECT advertiser_id,source_scan_id,landing_key,count(*) FROM pi_v2_landing_observations GROUP BY 1,2,3 HAVING count(*)>1) q",
    "duplicate_relationship_observations": "SELECT count(*) AS n FROM (SELECT advertiser_id,source_scan_id,landing_key,creative_id,count(*) FROM pi_v2_landing_creative_observations GROUP BY 1,2,3,4 HAVING count(*)>1) q",
    "invalid_creative_ids": "SELECT count(*) AS n FROM pi_v2_creatives WHERE creative_id !~* '^CR[0-9A-Za-z_-]{8,}$'",
    "google_interface_landings": "SELECT count(*) AS n FROM pi_v2_landing_pages WHERE lower(domain) IN ('adstransparency.google.com','accounts.google.com','support.google.com','policies.google.com','safety.google','blog.google','www.blog.google','google.com','www.google.com') OR lower(domain) ~ '^(www\\.)?google\\.[a-z.]{2,}$'",
}


COUNTS_SQL = """
SELECT
 (SELECT count(*) FROM pi_v2_advertisers) advertisers,
 (SELECT count(*) FROM pi_v2_scan_runs) scans,
 (SELECT count(*) FROM pi_v2_creatives) creatives,
 (SELECT count(*) FROM pi_v2_landing_pages) landings,
 (SELECT count(*) FROM pi_v2_landing_content) landing_content,
 (SELECT count(*) FROM pi_v2_stories) stories,
 (SELECT count(*) FROM pi_v2_topics) topics,
 (SELECT count(*) FROM pi_v2_campaigns) campaigns,
 (SELECT count(*) FROM pi_v2_assets) assets,
 (SELECT count(*) FROM pi_v2_story_publications) publications
"""


def run_checks(conn) -> dict[str, int]:
    return {name: int(conn.execute(sql).fetchone()["n"]) for name, sql in CHECKS.items()}


def runtime_counts(conn) -> dict[str, int]:
    return {key: int(value) for key, value in dict(conn.execute(COUNTS_SQL).fetchone()).items()}


def validate() -> dict:
    with connect() as conn:
        results = run_checks(conn)
        counts = runtime_counts(conn)
    return {"ok": all(v == 0 for v in results.values()), "checks": results, "counts": counts}
