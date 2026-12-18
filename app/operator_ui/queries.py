from __future__ import annotations
from app.db.connection import connect

RELATIONSHIP_FILTER_KEYS = ("advertiser_id", "campaign_key", "topic_key", "landing_key", "story_id")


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
      (SELECT COUNT(*) FROM pi_v2_stories) stories,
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
    stages = rows("SELECT * FROM pi_v2_pipeline_stage_runs WHERE scan_run_id=%s ORDER BY CASE stage_key WHEN 'discovery' THEN 1 WHEN 'metadata' THEN 2 WHEN 'landing' THEN 3 WHEN 'media_source' THEN 4 WHEN 'asset_selection' THEN 5 WHEN 'landing_content' THEN 6 WHEN 'story_engine' THEN 7 WHEN 'story_generation' THEN 8 WHEN 'vexulor_publish' THEN 9 WHEN 'media_download' THEN 10 WHEN 'video_intelligence' THEN 11 WHEN 'topic_engine' THEN 12 WHEN 'campaign_engine' THEN 13 ELSE 14 END", (scan_id,))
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


def _clean_filters(filters: dict | None) -> dict[str, str]:
    return {key: str((filters or {}).get(key) or "").strip() for key in RELATIONSHIP_FILTER_KEYS}


def landing_pages(filters: dict | None = None):
    sql, params = _landing_pages_sql(filters)
    return rows(sql, params)


def _landing_pages_sql(filters: dict | None = None) -> tuple[str, tuple[str, ...]]:
    filter_values = _clean_filters(filters)
    clauses = ["1=1"]
    params: list[str] = []
    if filter_values["advertiser_id"]:
        clauses.append("l.advertiser_id=%s")
        params.append(filter_values["advertiser_id"])
    if filter_values["landing_key"]:
        clauses.append("l.landing_key=%s")
        params.append(filter_values["landing_key"])
    if filter_values["campaign_key"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_campaign_landing_links cl
          WHERE cl.advertiser_id=l.advertiser_id AND cl.landing_key=l.landing_key AND cl.campaign_key=%s
        )""")
        params.append(filter_values["campaign_key"])
    if filter_values["topic_key"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_topic_landing_links tl
          WHERE tl.advertiser_id=l.advertiser_id AND tl.landing_key=l.landing_key AND tl.topic_key=%s
        )""")
        params.append(filter_values["topic_key"])
    if filter_values["story_id"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_landing_story_links sl
          WHERE sl.advertiser_id=l.advertiser_id AND sl.landing_key=l.landing_key AND sl.story_id=%s::bigint
        )""")
        params.append(filter_values["story_id"])
    return f"""SELECT l.landing_key,l.domain,l.original_url,l.normalized_url,
      CASE WHEN l.capture_status='captured' AND l.latest_scan_status='observed' THEN 'captured · observed'
           WHEN l.capture_status IS NOT NULL THEN l.capture_status || ' · ' || l.latest_scan_status
           ELSE l.latest_scan_status END AS status,
      l.total_observations,l.advertiser_id,l.last_seen_at,
      COUNT(DISTINCT lcl.creative_id) creative_count,
      COUNT(DISTINCT tl.topic_key) topic_count,
      COUNT(DISTINCT cl.campaign_key) campaign_count
      FROM pi_v2_landing_pages l
      LEFT JOIN pi_v2_landing_creative_links lcl ON lcl.advertiser_id=l.advertiser_id AND lcl.landing_key=l.landing_key
      LEFT JOIN pi_v2_topic_landing_links tl ON tl.advertiser_id=l.advertiser_id AND tl.landing_key=l.landing_key
      LEFT JOIN pi_v2_campaign_landing_links cl ON cl.advertiser_id=l.advertiser_id AND cl.landing_key=l.landing_key
      WHERE {' AND '.join(clauses)}
      GROUP BY l.landing_key,l.domain,l.original_url,l.normalized_url,l.capture_status,l.latest_scan_status,
        l.total_observations,l.advertiser_id,l.last_seen_at
      ORDER BY l.last_seen_at DESC LIMIT 1000""", tuple(params)


def gallery(
    asset_type: str = "all",
    search: str = "",
    advertiser: str = "",
    campaign: str = "",
    advertiser_id: str = "",
    campaign_key: str = "",
    topic_key: str = "",
    landing_key: str = "",
    story_id: str = "",
):
    sql, params = _gallery_sql(
        asset_type=asset_type,
        search=search,
        advertiser=advertiser,
        campaign=campaign,
        advertiser_id=advertiser_id,
        campaign_key=campaign_key,
        topic_key=topic_key,
        landing_key=landing_key,
        story_id=story_id,
    )
    return rows(sql, params)


def _gallery_sql(
    *,
    asset_type: str = "all",
    search: str = "",
    advertiser: str = "",
    campaign: str = "",
    advertiser_id: str = "",
    campaign_key: str = "",
    topic_key: str = "",
    landing_key: str = "",
    story_id: str = "",
) -> tuple[str, tuple[str, ...]]:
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
    if advertiser_id:
        clauses.append("a.advertiser_id=%s")
        params.append(advertiser_id)
    if campaign:
        clauses.append("COALESCE(c.campaign_titles,'') ILIKE %s")
        params.append(f"%{campaign}%")
    if campaign_key:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_creative_asset_links cal_filter
          JOIN pi_v2_campaign_creative_links ccl
            ON ccl.advertiser_id=cal_filter.advertiser_id AND ccl.creative_id=cal_filter.creative_id
          WHERE cal_filter.asset_key=a.asset_key AND ccl.campaign_key=%s
        )""")
        params.append(campaign_key)
    if topic_key:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_creative_asset_links cal_filter
          JOIN pi_v2_topic_creative_links tcl
            ON tcl.advertiser_id=cal_filter.advertiser_id AND tcl.creative_id=cal_filter.creative_id
          WHERE cal_filter.asset_key=a.asset_key AND tcl.topic_key=%s
        )""")
        params.append(topic_key)
    if landing_key:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_creative_asset_links cal_filter
          JOIN pi_v2_landing_creative_links lcl
            ON lcl.advertiser_id=cal_filter.advertiser_id AND lcl.creative_id=cal_filter.creative_id
          WHERE cal_filter.asset_key=a.asset_key AND lcl.landing_key=%s
        )""")
        params.append(landing_key)
    if story_id:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_creative_asset_links cal_filter
          JOIN pi_v2_landing_creative_links lcl
            ON lcl.advertiser_id=cal_filter.advertiser_id AND lcl.creative_id=cal_filter.creative_id
          JOIN pi_v2_landing_story_links lsl
            ON lsl.advertiser_id=lcl.advertiser_id AND lsl.landing_key=lcl.landing_key
          WHERE cal_filter.asset_key=a.asset_key AND lsl.story_id=%s::bigint
        )""")
        params.append(story_id)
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
    return sql, tuple(params)


def _campaign_listing_sql(filters: dict | None = None) -> tuple[str, tuple[str, ...]]:
    filter_values = _clean_filters(filters)
    clauses = ["1=1"]
    params: list[str] = []
    if filter_values["advertiser_id"]:
        clauses.append("c.advertiser_id=%s")
        params.append(filter_values["advertiser_id"])
    if filter_values["topic_key"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_campaign_topic_links ctl
          WHERE ctl.advertiser_id=c.advertiser_id AND ctl.campaign_key=c.campaign_key AND ctl.topic_key=%s
        )""")
        params.append(filter_values["topic_key"])
    if filter_values["landing_key"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_campaign_landing_links cl_filter
          WHERE cl_filter.advertiser_id=c.advertiser_id AND cl_filter.campaign_key=c.campaign_key AND cl_filter.landing_key=%s
        )""")
        params.append(filter_values["landing_key"])
    if filter_values["story_id"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_campaign_story_links csl
          WHERE csl.advertiser_id=c.advertiser_id AND csl.campaign_key=c.campaign_key AND csl.story_id=%s::bigint
        )""")
        params.append(filter_values["story_id"])
    return f"""SELECT c.advertiser_id,c.campaign_key,c.canonical_title,c.campaign_type,
      COUNT(DISTINCT cl.creative_id) creative_count,COUNT(DISTINCT ll.landing_key) landing_count,
      COUNT(DISTINCT tl.topic_key) topic_count,c.last_seen_at
      FROM pi_v2_campaigns c
      LEFT JOIN pi_v2_campaign_creative_links cl ON cl.advertiser_id=c.advertiser_id AND cl.campaign_key=c.campaign_key
      LEFT JOIN pi_v2_campaign_landing_links ll ON ll.advertiser_id=c.advertiser_id AND ll.campaign_key=c.campaign_key
      LEFT JOIN pi_v2_campaign_topic_links tl ON tl.advertiser_id=c.advertiser_id AND tl.campaign_key=c.campaign_key
      WHERE {' AND '.join(clauses)}
      GROUP BY c.advertiser_id,c.campaign_key,c.canonical_title,c.campaign_type,c.last_seen_at
      ORDER BY c.last_seen_at DESC LIMIT 500""", tuple(params)


def _topic_listing_sql(filters: dict | None = None) -> tuple[str, tuple[str, ...]]:
    filter_values = _clean_filters(filters)
    clauses = ["1=1"]
    params: list[str] = []
    if filter_values["advertiser_id"]:
        clauses.append("t.advertiser_id=%s")
        params.append(filter_values["advertiser_id"])
    if filter_values["campaign_key"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_campaign_topic_links ctl
          WHERE ctl.advertiser_id=t.advertiser_id AND ctl.topic_key=t.topic_key AND ctl.campaign_key=%s
        )""")
        params.append(filter_values["campaign_key"])
    if filter_values["landing_key"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_topic_landing_links tl_filter
          WHERE tl_filter.advertiser_id=t.advertiser_id AND tl_filter.topic_key=t.topic_key AND tl_filter.landing_key=%s
        )""")
        params.append(filter_values["landing_key"])
    return f"""SELECT t.advertiser_id,t.topic_key,t.canonical_title,t.topic_type,
      COALESCE(t.title_status,t.latest_scan_status) AS topic_status,
      COUNT(DISTINCT tl.landing_key) landing_count,COUNT(DISTINCT tc.creative_id) creative_count,
      COUNT(DISTINCT ctl.campaign_key) campaign_count,t.last_seen_at
      FROM pi_v2_topics t
      LEFT JOIN pi_v2_topic_landing_links tl ON tl.advertiser_id=t.advertiser_id AND tl.topic_key=t.topic_key
      LEFT JOIN pi_v2_topic_creative_links tc ON tc.advertiser_id=t.advertiser_id AND tc.topic_key=t.topic_key
      LEFT JOIN pi_v2_campaign_topic_links ctl ON ctl.advertiser_id=t.advertiser_id AND ctl.topic_key=t.topic_key
      WHERE {' AND '.join(clauses)}
      GROUP BY t.advertiser_id,t.topic_key,t.canonical_title,t.topic_type,t.title_status,t.latest_scan_status,t.last_seen_at
      ORDER BY t.last_seen_at DESC LIMIT 500""", tuple(params)


def _story_listing_sql(filters: dict | None = None) -> tuple[str, tuple[str, ...]]:
    filter_values = _clean_filters(filters)
    clauses = ["1=1"]
    params: list[str] = []
    if filter_values["story_id"]:
        clauses.append("s.id=%s::bigint")
        params.append(filter_values["story_id"])
    if filter_values["advertiser_id"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_landing_story_links lsl
          WHERE lsl.story_id=s.id AND lsl.advertiser_id=%s
        )""")
        params.append(filter_values["advertiser_id"])
    if filter_values["campaign_key"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_campaign_story_links csl
          WHERE csl.story_id=s.id AND csl.campaign_key=%s
        )""")
        params.append(filter_values["campaign_key"])
    if filter_values["landing_key"]:
        clauses.append("""EXISTS (
          SELECT 1 FROM pi_v2_landing_story_links lsl
          WHERE lsl.story_id=s.id AND lsl.landing_key=%s
        )""")
        params.append(filter_values["landing_key"])
    return f"""SELECT s.id,s.story_key,s.canonical_headline,s.source_language,s.status,s.generation_status,
      COALESCE(p.status,'pending') AS publication_status,p.verification_status,p.canonical_url,
      CASE WHEN p.status='published' AND p.verification_status='verified' THEN p.canonical_url END AS live_url,
      s.created_at,s.last_seen_at,
      COUNT(DISTINCT lsl.landing_key) landing_count,
      COUNT(DISTINCT csl.campaign_key) campaign_count,
      COUNT(DISTINCT lcl.creative_id) creative_count,
      COUNT(DISTINCT lsl.advertiser_id) advertiser_count,
      MIN(lsl.advertiser_id) advertiser_id
      FROM pi_v2_stories s
      LEFT JOIN pi_v2_story_publications p ON p.story_id=s.id
      LEFT JOIN pi_v2_landing_story_links lsl ON lsl.story_id=s.id
      LEFT JOIN pi_v2_campaign_story_links csl ON csl.story_id=s.id
      LEFT JOIN pi_v2_landing_creative_links lcl ON lcl.advertiser_id=lsl.advertiser_id AND lcl.landing_key=lsl.landing_key
      WHERE {' AND '.join(clauses)}
      GROUP BY s.id,s.story_key,s.canonical_headline,s.source_language,s.status,s.generation_status,
        p.status,p.verification_status,p.canonical_url,s.created_at,s.last_seen_at
      ORDER BY s.last_seen_at DESC LIMIT 500""", tuple(params)


def listing(kind: str, filters: dict | None = None):
    if kind == "stories":
        sql, params = _story_listing_sql(filters)
        return rows(sql, params)
    if kind == "campaigns":
        sql, params = _campaign_listing_sql(filters)
        return rows(sql, params)
    if kind == "topics":
        sql, params = _topic_listing_sql(filters)
        return rows(sql, params)
    specs = {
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


def relationship_filter_labels(filters: dict | None = None) -> dict[str, str]:
    filter_values = _clean_filters(filters)
    labels: dict[str, str] = {}
    if filter_values["advertiser_id"]:
        record = one(
            "SELECT COALESCE(display_name,advertiser_id) label FROM pi_v2_advertisers WHERE advertiser_id=%s",
            (filter_values["advertiser_id"],),
        )
        labels["advertiser_id"] = record["label"] if record else filter_values["advertiser_id"]
    if filter_values["campaign_key"]:
        record = one(
            "SELECT canonical_title label FROM pi_v2_campaigns WHERE campaign_key=%s ORDER BY last_seen_at DESC LIMIT 1",
            (filter_values["campaign_key"],),
        )
        labels["campaign_key"] = record["label"] if record else filter_values["campaign_key"]
    if filter_values["topic_key"]:
        record = one(
            "SELECT canonical_title label FROM pi_v2_topics WHERE topic_key=%s ORDER BY last_seen_at DESC LIMIT 1",
            (filter_values["topic_key"],),
        )
        labels["topic_key"] = record["label"] if record else filter_values["topic_key"]
    if filter_values["landing_key"]:
        record = one(
            """SELECT COALESCE(NULLIF(domain,''),'Landing') || ' · ' ||
                      COALESCE(NULLIF(left(original_url,90),''),landing_key) label
               FROM pi_v2_landing_pages WHERE landing_key=%s ORDER BY last_seen_at DESC LIMIT 1""",
            (filter_values["landing_key"],),
        )
        labels["landing_key"] = record["label"] if record else filter_values["landing_key"]
    if filter_values["story_id"]:
        record = one(
            "SELECT canonical_headline label FROM pi_v2_stories WHERE id=%s::bigint",
            (filter_values["story_id"],),
        )
        labels["story_id"] = record["label"] if record else filter_values["story_id"]
    return labels


def story_detail(story_id: int):
    story = one(
        """SELECT s.*,COALESCE(p.status,'pending') AS publication_status,p.deployment_status,
                  p.verification_status,p.canonical_url,p.git_commit_sha,p.rendered_content_hash,
                  p.published_at,p.last_verified_at,p.error_message AS publication_error,
                  CASE WHEN p.status='published' AND p.verification_status='verified' THEN p.canonical_url END AS live_url
           FROM pi_v2_stories s
           LEFT JOIN pi_v2_story_publications p ON p.story_id=s.id
           WHERE s.id=%s""",
        (story_id,),
    )
    if not story:
        return None, [], [], [], []
    landings = rows(
        """SELECT l.landing_key,l.domain,l.original_url,lsl.advertiser_id,lsl.match_score,lsl.match_method,
                  lsl.match_signals,lsl.first_seen_at,lsl.last_seen_at
           FROM pi_v2_landing_story_links lsl
           JOIN pi_v2_landing_pages l ON l.advertiser_id=lsl.advertiser_id AND l.landing_key=lsl.landing_key
           WHERE lsl.story_id=%s ORDER BY lsl.last_seen_at DESC""",
        (story_id,),
    )
    campaigns = rows(
        """SELECT c.advertiser_id,c.campaign_key,c.canonical_title,c.campaign_type,csl.last_seen_at
           FROM pi_v2_campaign_story_links csl
           JOIN pi_v2_campaigns c ON c.advertiser_id=csl.advertiser_id AND c.campaign_key=csl.campaign_key
           WHERE csl.story_id=%s ORDER BY csl.last_seen_at DESC""",
        (story_id,),
    )
    creatives = rows(
        """SELECT DISTINCT lcl.advertiser_id,lcl.creative_id
           FROM pi_v2_landing_story_links lsl
           JOIN pi_v2_landing_creative_links lcl
             ON lcl.advertiser_id=lsl.advertiser_id AND lcl.landing_key=lsl.landing_key
           WHERE lsl.story_id=%s ORDER BY lcl.creative_id""",
        (story_id,),
    )
    fingerprints = rows(
        """SELECT normalized_title,source_language,category,event_action,location,event_date,
                  entity_signature,keyword_signature,fingerprint_hash,fingerprint_version,created_at
           FROM pi_v2_story_fingerprints WHERE story_id=%s ORDER BY created_at DESC""",
        (story_id,),
    )
    return story, landings, campaigns, creatives, fingerprints


# --- Niche finder -----------------------------------------------------------

_LATEST_CRAWLS_CTE = """
WITH latest AS (
  SELECT DISTINCT ON (COALESCE(c.advertiser_id, ''), COALESCE(c.landing_key, c.requested_url), COALESCE(c.country, ''))
         c.*
  FROM pi_v2_landing_crawls c
  WHERE c.status = 'captured'
  ORDER BY COALESCE(c.advertiser_id, ''), COALESCE(c.landing_key, c.requested_url), COALESCE(c.country, ''), c.crawled_at DESC
), enriched AS (
  SELECT l.*,
         COALESCE(topic.canonical_title, l.page_title, l.final_domain, 'Unclassified') AS niche,
         lp.first_seen_at AS landing_first_seen, lp.last_seen_at AS landing_last_seen,
         ads.ad_days
  FROM latest l
  LEFT JOIN pi_v2_landing_pages lp ON lp.advertiser_id = l.advertiser_id AND lp.landing_key = l.landing_key
  LEFT JOIN LATERAL (
    SELECT t.canonical_title FROM pi_v2_topic_landing_links tl
    JOIN pi_v2_topics t ON t.advertiser_id = tl.advertiser_id AND t.topic_key = tl.topic_key
    WHERE tl.advertiser_id = l.advertiser_id AND tl.landing_key = l.landing_key
    ORDER BY tl.confidence DESC, tl.last_seen_at DESC LIMIT 1
  ) topic ON true
  LEFT JOIN LATERAL (
    SELECT MAX(COALESCE(cr.last_shown_at, cr.last_seen_at::date) - COALESCE(cr.first_shown_at, cr.first_seen_at::date)) AS ad_days
    FROM pi_v2_landing_creative_links lcl
    JOIN pi_v2_creatives cr ON cr.advertiser_id = lcl.advertiser_id AND cr.creative_id = lcl.creative_id
    WHERE lcl.advertiser_id = l.advertiser_id AND lcl.landing_key = l.landing_key
  ) ads ON true
)
"""


def niche_countries() -> list[str]:
    return [r["country"] for r in rows(
        "SELECT DISTINCT country FROM pi_v2_landing_crawls WHERE country IS NOT NULL ORDER BY country")]


def niche_summary(country: str = "") -> list[dict]:
    where, params = ("WHERE country = %s", (country,)) if country else ("", ())
    return rows(_LATEST_CRAWLS_CTE + f"""
      SELECT country, niche,
             COUNT(DISTINCT advertiser_id) AS operators,
             COUNT(DISTINCT final_domain) AS domains,
             COUNT(*) AS pages,
             MAX(ad_days) AS longest_ad_days,
             ROUND(100.0 * AVG(CASE WHEN 'google_ad_manager' = ANY(monetization) THEN 1 ELSE 0 END)) AS pct_gam,
             ROUND(100.0 * AVG(CASE WHEN 'prebid' = ANY(monetization) THEN 1 ELSE 0 END)) AS pct_prebid,
             ROUND(AVG(ad_units_estimate)::numeric, 1) AS avg_ad_units,
             ROUND(100.0 * AVG(CASE WHEN refresh_detected THEN 1 ELSE 0 END)) AS pct_refresh,
             ROUND(AVG(prebid_bidder_count)::numeric, 1) AS avg_bidders,
             PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY median_bid_cpm_usd) AS median_bid_usd,
             MAX(max_bid_cpm_usd) AS max_bid_usd,
             MAX(crawled_at) AS last_crawled_at
      FROM enriched {where}
      GROUP BY country, niche
      ORDER BY median_bid_usd DESC NULLS LAST, operators DESC, pages DESC
      LIMIT 300""", params)


def niche_crawls(country: str = "", niche: str = "") -> list[dict]:
    clauses, params = ["1=1"], []
    if country:
        clauses.append("country = %s"); params.append(country)
    if niche:
        clauses.append("niche = %s"); params.append(niche)
    return rows(_LATEST_CRAWLS_CTE + f"""
      SELECT id, country, niche, advertiser_id, final_domain, final_url, requested_url, redirect_hops, monetization,
             gpt_network_codes, prebid_bidder_count, prebid_bid_count, median_bid_cpm_usd, max_bid_cpm_usd,
             ad_units_estimate, refresh_detected, sticky_detected, search_feed_detected, ads_txt_google_direct,
             proxy_used, ad_days, crawled_at
      FROM enriched WHERE {' AND '.join(clauses)}
      ORDER BY median_bid_cpm_usd DESC NULLS LAST, crawled_at DESC
      LIMIT 500""", tuple(params))


def recent_crawl_failures(limit: int = 20) -> list[dict]:
    return rows("""SELECT country, requested_url, error_message, crawled_at FROM pi_v2_landing_crawls
                   WHERE status <> 'captured' ORDER BY crawled_at DESC LIMIT %s""", (limit,))


def crawl_detail(crawl_id: int):
    return one("SELECT * FROM pi_v2_landing_crawls WHERE id=%s", (crawl_id,))
