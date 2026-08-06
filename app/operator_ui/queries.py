from __future__ import annotations
from app.db.connection import connect


def rows(sql: str, params=()):
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def one(sql: str, params=()):
    result = rows(sql, params)
    return result[0] if result else None


def dashboard():
    counts = one("""SELECT
      (SELECT COUNT(*) FROM pi_v2_advertisers) advertisers,
      (SELECT COUNT(*) FROM pi_v2_scan_runs) scans,
      (SELECT COUNT(*) FROM pi_v2_creatives) creatives,
      (SELECT COUNT(*) FROM pi_v2_landing_pages) landings,
      (SELECT COUNT(*) FROM pi_v2_assets) assets,
      (SELECT COUNT(*) FROM pi_v2_topics) topics,
      (SELECT COUNT(*) FROM pi_v2_campaigns) campaigns""")
    scans = rows("""SELECT id,advertiser_id,status,region,requested_limit,discovered_creatives,discovered_landings,
      started_at,finished_at,elapsed_seconds,error_message FROM pi_v2_scan_runs ORDER BY id DESC LIMIT 20""")
    advertisers = rows("""SELECT a.advertiser_id,a.display_name,a.status,a.first_seen_at,a.last_seen_at,
      COUNT(DISTINCT s.id) scan_count,COUNT(DISTINCT c.creative_id) creative_count,COUNT(DISTINCT l.landing_key) landing_count
      FROM pi_v2_advertisers a LEFT JOIN pi_v2_scan_runs s ON s.advertiser_id=a.advertiser_id
      LEFT JOIN pi_v2_creatives c ON c.advertiser_id=a.advertiser_id LEFT JOIN pi_v2_landing_pages l ON l.advertiser_id=a.advertiser_id
      GROUP BY a.advertiser_id ORDER BY a.last_seen_at DESC NULLS LAST""")
    return counts or {}, scans, advertisers


def scan_detail(scan_id: int):
    run = one("SELECT * FROM pi_v2_scan_runs WHERE id=%s", (scan_id,))
    stages = rows("SELECT * FROM pi_v2_pipeline_stage_runs WHERE scan_run_id=%s ORDER BY CASE stage_key WHEN 'discovery' THEN 1 WHEN 'metadata' THEN 2 WHEN 'landing' THEN 3 WHEN 'media_source' THEN 4 WHEN 'asset_selection' THEN 5 WHEN 'media_download' THEN 6 WHEN 'video_intelligence' THEN 7 WHEN 'topic_engine' THEN 8 WHEN 'campaign_engine' THEN 9 ELSE 10 END", (scan_id,))
    return run, stages


def advertiser_detail(advertiser_id: str):
    advertiser = one("SELECT * FROM pi_v2_advertisers WHERE advertiser_id=%s", (advertiser_id,))
    scans = rows("SELECT * FROM pi_v2_scan_runs WHERE advertiser_id=%s ORDER BY id DESC", (advertiser_id,))
    creatives = rows("""SELECT c.*,(SELECT COUNT(*) FROM pi_v2_creative_observations o WHERE o.advertiser_id=c.advertiser_id AND o.creative_id=c.creative_id) observation_count
      FROM pi_v2_creatives c WHERE c.advertiser_id=%s ORDER BY c.last_seen_at DESC LIMIT 200""", (advertiser_id,))
    landings = rows("""SELECT l.*,(SELECT COUNT(*) FROM pi_v2_landing_observations o WHERE o.advertiser_id=l.advertiser_id AND o.landing_key=l.landing_key) observation_count
      FROM pi_v2_landing_pages l WHERE l.advertiser_id=%s ORDER BY l.last_seen_at DESC LIMIT 200""", (advertiser_id,))
    observations = rows("""SELECT 'creative' entity_type,o.creative_id entity_key,o.scan_run_id,o.observed_at,o.status
      FROM pi_v2_creative_observations o WHERE o.advertiser_id=%s
      UNION ALL SELECT 'landing',o.landing_key,o.scan_run_id,o.observed_at,o.status FROM pi_v2_landing_observations o WHERE o.advertiser_id=%s
      ORDER BY observed_at DESC LIMIT 500""", (advertiser_id,advertiser_id))
    return advertiser, scans, creatives, landings, observations


def landing_pages():
    return rows("""SELECT landing_key,domain,original_url,normalized_url,
      CASE WHEN capture_status='captured' AND latest_scan_status='observed' THEN 'captured · observed'
           WHEN capture_status IS NOT NULL THEN capture_status || ' · ' || latest_scan_status
           ELSE latest_scan_status END AS status,
      total_observations,advertiser_id,last_seen_at
      FROM pi_v2_landing_pages ORDER BY last_seen_at DESC LIMIT 1000""")


def gallery(asset_type: str = "all", search: str = "", advertiser: str = "", campaign: str = ""):
    clauses = ["1=1"]
    params: list[str] = []
    if asset_type in {"image", "video"}:
        clauses.append("a.asset_type=%s")
        params.append(asset_type)
    else:
        clauses.append("a.asset_type IN ('image','video','thumbnail','other')")
    if advertiser:
        clauses.append("a.advertiser_id ILIKE %s")
        params.append(f"%{advertiser}%")
    if campaign:
        clauses.append("COALESCE(c.campaign_titles,'') ILIKE %s")
        params.append(f"%{campaign}%")
    if search:
        clauses.append("(a.asset_key ILIKE %s OR COALESCE(a.source_url,'') ILIKE %s OR COALESCE(cl.creative_ids,'') ILIKE %s OR COALESCE(c.campaign_titles,'') ILIKE %s OR a.advertiser_id ILIKE %s)")
        params.extend([f"%{search}%"] * 5)
    sql = f"""SELECT a.asset_key,a.asset_type,a.source_url,a.local_path,a.thumbnail_path,a.download_status,
      a.mime_type,a.width,a.height,a.duration_seconds,a.filesize_bytes,a.last_seen_at,a.advertiser_id,
      COALESCE(cl.creative_ids,'') AS creative_ids,COALESCE(c.campaign_titles,'') AS campaign_titles
      FROM pi_v2_assets a
      LEFT JOIN LATERAL (
        SELECT string_agg(cal.creative_id, ', ' ORDER BY cal.creative_id) creative_ids
        FROM pi_v2_creative_asset_links cal WHERE cal.asset_key=a.asset_key
      ) cl ON true
      LEFT JOIN LATERAL (
        SELECT string_agg(pc.canonical_title, ', ' ORDER BY pc.canonical_title) campaign_titles
        FROM pi_v2_campaign_asset_links pal
        JOIN pi_v2_campaigns pc ON pc.advertiser_id=pal.advertiser_id AND pc.campaign_key=pal.campaign_key
        WHERE pal.asset_key=a.asset_key
      ) c ON true
      WHERE {' AND '.join(clauses)} ORDER BY a.last_seen_at DESC NULLS LAST LIMIT 1000"""
    return rows(sql, tuple(params))


def listing(kind: str):
    specs = {
        "campaigns": ("SELECT advertiser_id,campaign_key,canonical_title,latest_scan_status,total_observations,distinct_scan_dates,last_seen_at FROM pi_v2_campaigns ORDER BY last_seen_at DESC LIMIT 500", ()),
        "topics": ("SELECT advertiser_id,topic_key,canonical_title,topic_type,vertical,latest_scan_status,total_observations,last_seen_at FROM pi_v2_topics ORDER BY last_seen_at DESC LIMIT 500", ()),
        "story-opportunities": ("SELECT id,advertiser_id,title,status,evidence_score,generated_at FROM pi_v2_story_opportunities ORDER BY generated_at DESC LIMIT 500", ()),
        "game-opportunities": ("SELECT id,advertiser_id,title,status,evidence_score,generated_at FROM pi_v2_game_opportunities ORDER BY generated_at DESC LIMIT 500", ()),
        "scan-runs": ("""SELECT id,status,requested_limit,discovered_creatives,discovered_landings,
          started_at,finished_at,elapsed_seconds,region,advertiser_id FROM pi_v2_scan_runs ORDER BY id DESC LIMIT 500""", ()),
        "pipeline-status": ("SELECT scan_run_id,stage_key,status,items_completed,items_total,items_failed,workers_active,last_message,updated_at FROM pi_v2_pipeline_stage_runs ORDER BY updated_at DESC LIMIT 500", ()),
        "advertisers": ("SELECT advertiser_id,display_name,advertiser_type,status,first_seen_at,last_seen_at FROM pi_v2_advertisers ORDER BY last_seen_at DESC NULLS LAST LIMIT 500", ()),
    }
    if kind not in specs:
        return []
    sql, params = specs[kind]
    return rows(sql, params)
