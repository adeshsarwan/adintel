from __future__ import annotations

from app.db.connection import connect

DATA_TABLES = [
    "pi_v2_campaign_story_links",
    "pi_v2_campaign_asset_links",
    "pi_v2_campaign_creative_links",
    "pi_v2_campaign_landing_links",
    "pi_v2_campaign_topic_links",
    "pi_v2_campaign_observations",
    "pi_v2_game_opportunities",
    "pi_v2_story_opportunities",
    "pi_v2_campaigns",
    "pi_v2_topic_creative_links",
    "pi_v2_topic_landing_links",
    "pi_v2_topic_observations",
    "pi_v2_topics",
    "pi_v2_landing_story_links",
    "pi_v2_story_fingerprints",
    "pi_v2_stories",
    "pi_v2_landing_asset_links",
    "pi_v2_creative_asset_links",
    "pi_v2_assets",
    "pi_v2_landing_creative_observations",
    "pi_v2_landing_creative_links",
    "pi_v2_landing_observations",
    "pi_v2_creative_observations",
    "pi_v2_landing_pages",
    "pi_v2_creatives",
    "pi_v2_pipeline_stage_runs",
    "pi_v2_scan_runs",
    "pi_v2_advertisers",
]


def reset_data() -> dict[str, object]:
    """Delete development data while preserving schema migrations."""
    with connect() as conn, conn.cursor() as cur:
        existing = {
            row["tablename"]
            for row in cur.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'pi_v2_%'"
            ).fetchall()
        }
        tables = [table for table in DATA_TABLES if table in existing]
        if tables:
            quoted = ", ".join(f'"{table}"' for table in tables)
            cur.execute(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE")
        conn.commit()
    return {"reset": True, "tables_truncated": tables, "migration_history_preserved": True}
