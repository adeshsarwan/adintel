from __future__ import annotations

from collections.abc import Iterable

from app.db.connection import connect

MIGRATION_TABLE = "pi_v2_schema_migrations"

PRESERVED_TABLES = {
    MIGRATION_TABLE,
    "pi_v2_config",
    "pi_v2_configuration",
    "pi_v2_settings",
}

PRESERVED_TABLE_PREFIXES = (
    "pi_v2_config_",
    "pi_v2_configuration_",
    "pi_v2_setting_",
)

PREFERRED_RUNTIME_TABLE_ORDER = [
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
    "pi_v2_story_publications",
    "pi_v2_landing_story_links",
    "pi_v2_story_fingerprints",
    "pi_v2_stories",
    "pi_v2_landing_asset_links",
    "pi_v2_creative_asset_links",
    "pi_v2_assets",
    "pi_v2_landing_content",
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


def is_runtime_table(table_name: str) -> bool:
    """Return true for owned Publisher Intelligence data tables."""
    if not table_name.startswith("pi_v2_"):
        return False
    if table_name in PRESERVED_TABLES:
        return False
    return not table_name.startswith(PRESERVED_TABLE_PREFIXES)


def ordered_runtime_tables(existing_tables: Iterable[str]) -> list[str]:
    """Return a deterministic truncate order for current and future runtime tables."""
    runtime_tables = {table for table in existing_tables if is_runtime_table(table)}
    ordered = [table for table in PREFERRED_RUNTIME_TABLE_ORDER if table in runtime_tables]
    extras = sorted(runtime_tables.difference(ordered))
    return [*ordered, *extras]


def quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def discover_runtime_tables(cur) -> list[str]:
    rows = cur.execute(
        """
        SELECT tablename
        FROM pg_tables
        WHERE schemaname='public'
          AND tablename LIKE 'pi_v2_%'
        ORDER BY tablename
        """
    ).fetchall()
    return ordered_runtime_tables(row["tablename"] for row in rows)


def reset_data() -> dict[str, object]:
    """Delete runtime data while preserving schema, migrations, and configuration."""
    with connect() as conn, conn.cursor() as cur:
        tables = discover_runtime_tables(cur)
        if tables:
            quoted = ", ".join(quote_identifier(table) for table in tables)
            cur.execute(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE")
        conn.commit()
    return {
        "reset": True,
        "tables_truncated": tables,
        "table_count": len(tables),
        "migration_history_preserved": True,
    }
