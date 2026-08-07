from __future__ import annotations

from app.db.connection import connect

LEGACY = {
 "advertisers": "pi_advertisers", "ingestions": "pi_scan_ingestions",
 "landings": "pi_landing_pages", "landing_obs": "pi_landing_observations",
 "creatives": "pi_creatives", "creative_obs": "pi_creative_observations",
 "links": "pi_landing_creative_links", "link_obs": "pi_landing_creative_link_observations",
 "topics": "pi_topics", "topic_obs": "pi_topic_observations",
 "topic_landings": "pi_topic_landing_links", "topic_creatives": "pi_topic_creative_links",
 "assets": "pi_alpha2_media_assets", "asset_links": "pi_alpha2_creative_asset_links"
}

def exists(conn, name: str) -> bool:
    return bool(conn.execute("SELECT to_regclass(%s) IS NOT NULL AS ok", (name,)).fetchone()["ok"])

def backfill() -> dict:
    stats = {}
    with connect() as conn:
        if exists(conn, LEGACY["advertisers"]):
            cur=conn.execute("""INSERT INTO pi_v2_advertisers(advertiser_id,display_name,advertiser_type,status,first_seen_at,last_seen_at)
              SELECT advertiser_id,display_name,advertiser_mode,status,first_seen_at,last_seen_at FROM pi_advertisers
              ON CONFLICT(advertiser_id) DO UPDATE SET display_name=COALESCE(EXCLUDED.display_name,pi_v2_advertisers.display_name),
              advertiser_type=EXCLUDED.advertiser_type,last_seen_at=GREATEST(pi_v2_advertisers.last_seen_at,EXCLUDED.last_seen_at),updated_at=now()"""); stats['advertisers']=cur.rowcount
        elif exists(conn, LEGACY["ingestions"]):
            cur=conn.execute("""INSERT INTO pi_v2_advertisers(advertiser_id,advertiser_type,first_seen_at,last_seen_at)
              SELECT advertiser_id,MAX(advertiser_mode),MIN(scanned_at),MAX(scanned_at) FROM pi_scan_ingestions GROUP BY advertiser_id
              ON CONFLICT(advertiser_id) DO NOTHING"""); stats['advertisers']=cur.rowcount
        if exists(conn, LEGACY["ingestions"]):
            cur=conn.execute("""INSERT INTO pi_v2_scan_runs(legacy_ingestion_id,source_scan_id,advertiser_id,advertiser_type,status,scanned_at,source_file,source_sha256)
              SELECT id,source_scan_id,advertiser_id,advertiser_mode,'completed',scanned_at,source_file,source_sha256 FROM pi_scan_ingestions
              ON CONFLICT(advertiser_id,source_sha256) DO NOTHING"""); stats['scan_runs']=cur.rowcount
        if exists(conn, LEGACY["creatives"]):
            cur=conn.execute("""INSERT INTO pi_v2_creatives(advertiser_id,creative_id,detail_url,format,first_seen_at,last_seen_at,first_shown_at,last_shown_at,total_observations,missing_consecutive_scans,is_active,first_source_scan_id,last_source_scan_id)
              SELECT advertiser_id,creative_external_id,detail_url,format,first_seen_at,last_seen_at,first_shown_at,last_shown_at,total_observations,missing_consecutive_scans,is_active,first_scan_id,last_scan_id FROM pi_creatives
              ON CONFLICT(advertiser_id,creative_id) DO UPDATE SET last_seen_at=GREATEST(pi_v2_creatives.last_seen_at,EXCLUDED.last_seen_at),total_observations=GREATEST(pi_v2_creatives.total_observations,EXCLUDED.total_observations),updated_at=now()"""); stats['creatives']=cur.rowcount
        if exists(conn, LEGACY["landings"]):
            cur=conn.execute("""INSERT INTO pi_v2_landing_pages(advertiser_id,landing_key,normalized_url,original_url,domain,path,first_seen_at,last_seen_at,total_observations,missing_consecutive_scans,is_active,first_source_scan_id,last_source_scan_id)
              SELECT advertiser_id,landing_key,normalized_url,latest_observed_url,domain,path,first_seen_at,last_seen_at,total_observations,missing_consecutive_scans,is_active,first_scan_id,last_scan_id FROM pi_landing_pages
              ON CONFLICT(advertiser_id,landing_key) DO UPDATE SET original_url=EXCLUDED.original_url,last_seen_at=GREATEST(pi_v2_landing_pages.last_seen_at,EXCLUDED.last_seen_at),total_observations=GREATEST(pi_v2_landing_pages.total_observations,EXCLUDED.total_observations),updated_at=now()"""); stats['landing_pages']=cur.rowcount
        if exists(conn, LEGACY["creative_obs"]):
            cur=conn.execute("""INSERT INTO pi_v2_creative_observations(scan_run_id,advertiser_id,source_scan_id,creative_id,observed_at,detail_url,format,status,metadata_fingerprint)
              SELECT r.id,o.advertiser_id,o.source_scan_id,o.creative_external_id,o.observed_at,o.detail_url,o.format,o.status,o.metadata_fingerprint FROM pi_creative_observations o JOIN pi_v2_scan_runs r ON r.advertiser_id=o.advertiser_id AND r.source_scan_id IS NOT DISTINCT FROM o.source_scan_id
              ON CONFLICT(advertiser_id,source_scan_id,creative_id) DO NOTHING"""); stats['creative_observations']=cur.rowcount
        if exists(conn, LEGACY["landing_obs"]):
            cur=conn.execute("""INSERT INTO pi_v2_landing_observations(scan_run_id,advertiser_id,source_scan_id,landing_key,observed_at,observed_url,normalized_url,status,fingerprint)
              SELECT r.id,o.advertiser_id,o.source_scan_id,o.landing_key,o.observed_at,o.observed_url,o.normalized_url,o.status,o.fingerprint FROM pi_landing_observations o JOIN pi_v2_scan_runs r ON r.advertiser_id=o.advertiser_id AND r.source_scan_id IS NOT DISTINCT FROM o.source_scan_id
              ON CONFLICT(advertiser_id,source_scan_id,landing_key) DO NOTHING"""); stats['landing_observations']=cur.rowcount
        if exists(conn, LEGACY["links"]):
            cur=conn.execute("""INSERT INTO pi_v2_landing_creative_links(advertiser_id,landing_key,creative_id,first_seen_at,last_seen_at,observation_count,is_active)
              SELECT advertiser_id,landing_key,creative_external_id,first_seen_at,last_seen_at,observation_count,is_active FROM pi_landing_creative_links
              ON CONFLICT(advertiser_id,landing_key,creative_id) DO UPDATE SET last_seen_at=GREATEST(pi_v2_landing_creative_links.last_seen_at,EXCLUDED.last_seen_at),observation_count=GREATEST(pi_v2_landing_creative_links.observation_count,EXCLUDED.observation_count),updated_at=now()"""); stats['landing_creative_links']=cur.rowcount
        if exists(conn, LEGACY["link_obs"]):
            cur=conn.execute("""INSERT INTO pi_v2_landing_creative_observations(scan_run_id,advertiser_id,source_scan_id,landing_key,creative_id,observed_at)
              SELECT r.id,o.advertiser_id,o.source_scan_id,o.landing_key,o.creative_external_id,o.observed_at FROM pi_landing_creative_link_observations o JOIN pi_v2_scan_runs r ON r.advertiser_id=o.advertiser_id AND r.source_scan_id IS NOT DISTINCT FROM o.source_scan_id
              ON CONFLICT(advertiser_id,source_scan_id,landing_key,creative_id) DO NOTHING"""); stats['landing_creative_observations']=cur.rowcount
        if exists(conn, LEGACY["topics"]):
            cur=conn.execute("""INSERT INTO pi_v2_topics(advertiser_id,topic_key,topic_type,engine_version,canonical_title,stable_identity,vertical,subvertical,title_status,first_seen_at,last_seen_at,total_observations,missing_consecutive_scans,is_active)
              SELECT advertiser_id,topic_key,topic_type,topic_engine_version,canonical_title,topic_fingerprint,vertical,subvertical,title_status,first_seen_at,last_seen_at,total_observations,missing_consecutive_scans,is_active FROM pi_topics
              ON CONFLICT(advertiser_id,topic_key) DO UPDATE SET canonical_title=EXCLUDED.canonical_title,last_seen_at=GREATEST(pi_v2_topics.last_seen_at,EXCLUDED.last_seen_at),updated_at=now()"""); stats['topics']=cur.rowcount
        if exists(conn, LEGACY["topic_obs"]):
            cur=conn.execute("""INSERT INTO pi_v2_topic_observations(scan_run_id,advertiser_id,source_scan_id,topic_key,observed_at,landing_count,creative_count,new_creative_count)
              SELECT r.id,o.advertiser_id,o.source_scan_id,o.topic_key,o.observed_at,o.landing_count,o.creative_count,o.new_creative_count FROM pi_topic_observations o JOIN pi_v2_scan_runs r ON r.advertiser_id=o.advertiser_id AND r.source_scan_id IS NOT DISTINCT FROM o.source_scan_id
              ON CONFLICT(advertiser_id,source_scan_id,topic_key) DO NOTHING"""); stats['topic_observations']=cur.rowcount
        if exists(conn, LEGACY["topic_landings"]):
            cur=conn.execute("""INSERT INTO pi_v2_topic_landing_links(advertiser_id,topic_key,landing_key,derivation_method,confidence,first_seen_at,last_seen_at,is_active) SELECT advertiser_id,topic_key,landing_key,derivation_method,confidence,first_seen_at,last_seen_at,is_active FROM pi_topic_landing_links ON CONFLICT DO NOTHING"""); stats['topic_landing_links']=cur.rowcount
        if exists(conn, LEGACY["topic_creatives"]):
            cur=conn.execute("""INSERT INTO pi_v2_topic_creative_links(advertiser_id,topic_key,creative_id,derivation_method,first_seen_at,last_seen_at,is_active) SELECT advertiser_id,topic_key,creative_external_id,derivation_method,first_seen_at,last_seen_at,is_active FROM pi_topic_creative_links ON CONFLICT DO NOTHING"""); stats['topic_creative_links']=cur.rowcount
        if exists(conn, LEGACY["assets"]):
            cur=conn.execute("""INSERT INTO pi_v2_assets(asset_key,advertiser_id,asset_type,source_url,source_platform,platform_asset_id,local_path,thumbnail_path,storage_status,download_status,sha256,mime_type,width,height,duration_seconds,filesize_bytes,first_seen_at,last_seen_at,downloaded_at,error_message,metadata) SELECT asset_key,advertiser_id,asset_type,source_url,source_platform,platform_asset_id,local_path,thumbnail_local_path,storage_status,download_status,sha256,mime_type,width,height,duration_seconds,filesize_bytes,first_seen_at,last_seen_at,downloaded_at,NULL,metadata_json FROM pi_alpha2_media_assets ON CONFLICT(asset_key) DO NOTHING"""); stats['assets']=cur.rowcount
        if exists(conn, LEGACY["asset_links"]):
            cur=conn.execute("""INSERT INTO pi_v2_creative_asset_links(advertiser_id,creative_id,asset_key,relationship_type,is_primary,first_seen_at,last_seen_at) SELECT advertiser_id,creative_external_id,asset_key,relationship_type,is_primary,first_seen_at,last_seen_at FROM pi_alpha2_creative_asset_links ON CONFLICT DO NOTHING"""); stats['creative_asset_links']=cur.rowcount
        cur=conn.execute("""UPDATE pi_v2_campaign_topic_links x SET
          evidence_scope='legacy_topic_only',legacy_derivation='topic_campaign_backfill_v1'
          FROM pi_v2_topics t
          WHERE x.advertiser_id=t.advertiser_id AND x.topic_key=t.topic_key
          AND x.campaign_key='campaign:'||md5(t.advertiser_id||'|'||t.topic_key)
          AND x.derivation_method='deterministic_backfill'"""); stats['legacy_synthetic_campaign_topic_links_marked']=cur.rowcount
        cur=conn.execute("""UPDATE pi_v2_campaigns c SET
          latest_change_summary=COALESCE(c.latest_change_summary,'Legacy synthetic campaign generated from topic identity; retained for audit'),
          updated_at=now()
          FROM pi_v2_topics t
          WHERE c.advertiser_id=t.advertiser_id
          AND c.campaign_key='campaign:'||md5(t.advertiser_id||'|'||t.topic_key)"""); stats['legacy_synthetic_campaigns_marked']=cur.rowcount
        cur=conn.execute("""WITH family_members AS (
            SELECT l.advertiser_id,
              'landing_family:'||lower(COALESCE(NULLIF(l.domain,''),'unknown')||COALESCE(NULLIF(regexp_replace(COALESCE(l.path,'/'),'/+$',''),''),'/')) AS family_identity,
              l.landing_key,l.normalized_url,l.domain,l.path,lcl.creative_id,lcl.first_seen_at,lcl.last_seen_at,lcl.observation_count,a.asset_type,lco.scan_run_id
            FROM pi_v2_landing_creative_links lcl
            JOIN pi_v2_landing_pages l ON l.advertiser_id=lcl.advertiser_id AND l.landing_key=lcl.landing_key
            LEFT JOIN pi_v2_creative_asset_links cal ON cal.advertiser_id=lcl.advertiser_id AND cal.creative_id=lcl.creative_id
            LEFT JOIN pi_v2_assets a ON a.asset_key=cal.asset_key
            LEFT JOIN pi_v2_landing_creative_observations lco ON lco.advertiser_id=lcl.advertiser_id AND lco.landing_key=lcl.landing_key AND lco.creative_id=lcl.creative_id
          ), families AS (
            SELECT advertiser_id,'campaign:'||md5(advertiser_id||'|'||family_identity) AS campaign_key,
              CASE WHEN COUNT(DISTINCT landing_key)>1 THEN 'multi_landing_family'
                   WHEN COUNT(DISTINCT creative_id)>1 THEN 'multi_creative_landing_family'
                   WHEN BOOL_OR(asset_type='video') AND BOOL_OR(asset_type='image') THEN 'mixed_media_family'
                   WHEN BOOL_OR(asset_type='video') THEN 'video_led_family'
                   WHEN BOOL_OR(asset_type='image') THEN 'image_led_family'
                   WHEN COUNT(DISTINCT landing_key)=1 AND COUNT(DISTINCT creative_id)=1 THEN 'single_landing_creative_family'
                   ELSE 'unknown' END AS campaign_type,
              COALESCE(NULLIF(MAX(domain),''),'Unknown')||COALESCE(NULLIF(MAX(path),''),'/')||' landing family' AS canonical_title,
              MIN(first_seen_at) AS first_seen_at,MAX(last_seen_at) AS last_seen_at,
              GREATEST(1,COALESCE(COUNT(DISTINCT scan_run_id),0)) AS total_observations,
              GREATEST(1,COALESCE(COUNT(DISTINCT scan_run_id),0)) AS distinct_scan_dates
            FROM family_members GROUP BY advertiser_id,family_identity
          )
          INSERT INTO pi_v2_campaigns(advertiser_id,campaign_key,campaign_type,canonical_title,first_seen_at,last_seen_at,total_observations,distinct_scan_dates,latest_change_summary)
          SELECT advertiser_id,campaign_key,campaign_type,canonical_title,first_seen_at,last_seen_at,total_observations,distinct_scan_dates,'Backfilled from landing/creative relationships'
          FROM families
          ON CONFLICT(advertiser_id,campaign_key) DO UPDATE SET
            campaign_type=EXCLUDED.campaign_type,canonical_title=EXCLUDED.canonical_title,
            last_seen_at=GREATEST(pi_v2_campaigns.last_seen_at,EXCLUDED.last_seen_at),
            latest_change_summary=EXCLUDED.latest_change_summary,updated_at=now()"""); stats['campaigns_from_relationships']=cur.rowcount
        cur=conn.execute("""WITH family_landings AS (
            SELECT lcl.advertiser_id,'campaign:'||md5(lcl.advertiser_id||'|'||'landing_family:'||lower(COALESCE(NULLIF(l.domain,''),'unknown')||COALESCE(NULLIF(regexp_replace(COALESCE(l.path,'/'),'/+$',''),''),'/'))) AS campaign_key,
              lcl.landing_key,MIN(lcl.first_seen_at) AS first_seen_at,MAX(lcl.last_seen_at) AS last_seen_at,BOOL_OR(lcl.is_active) AS is_active
            FROM pi_v2_landing_creative_links lcl
            JOIN pi_v2_landing_pages l ON l.advertiser_id=lcl.advertiser_id AND l.landing_key=lcl.landing_key
            GROUP BY lcl.advertiser_id,campaign_key,lcl.landing_key
          )
          INSERT INTO pi_v2_campaign_landing_links(advertiser_id,campaign_key,landing_key,first_seen_at,last_seen_at,is_active)
          SELECT advertiser_id,campaign_key,landing_key,first_seen_at,last_seen_at,is_active FROM family_landings
          ON CONFLICT(advertiser_id,campaign_key,landing_key) DO UPDATE SET
            last_seen_at=GREATEST(pi_v2_campaign_landing_links.last_seen_at,EXCLUDED.last_seen_at),
            is_active=EXCLUDED.is_active,updated_at=now()"""); stats['campaign_landing_links']=cur.rowcount
        cur=conn.execute("""WITH family_creatives AS (
            SELECT lcl.advertiser_id,'campaign:'||md5(lcl.advertiser_id||'|'||'landing_family:'||lower(COALESCE(NULLIF(l.domain,''),'unknown')||COALESCE(NULLIF(regexp_replace(COALESCE(l.path,'/'),'/+$',''),''),'/'))) AS campaign_key,
              lcl.creative_id,MIN(lcl.first_seen_at) AS first_seen_at,MAX(lcl.last_seen_at) AS last_seen_at,BOOL_OR(lcl.is_active) AS is_active
            FROM pi_v2_landing_creative_links lcl
            JOIN pi_v2_landing_pages l ON l.advertiser_id=lcl.advertiser_id AND l.landing_key=lcl.landing_key
            GROUP BY lcl.advertiser_id,campaign_key,lcl.creative_id
          )
          INSERT INTO pi_v2_campaign_creative_links(advertiser_id,campaign_key,creative_id,first_seen_at,last_seen_at,is_active)
          SELECT advertiser_id,campaign_key,creative_id,first_seen_at,last_seen_at,is_active FROM family_creatives
          ON CONFLICT(advertiser_id,campaign_key,creative_id) DO UPDATE SET
            last_seen_at=GREATEST(pi_v2_campaign_creative_links.last_seen_at,EXCLUDED.last_seen_at),
            is_active=EXCLUDED.is_active,updated_at=now()"""); stats['campaign_creative_links']=cur.rowcount
        cur=conn.execute("""WITH family_assets AS (
            SELECT DISTINCT lcl.advertiser_id,'campaign:'||md5(lcl.advertiser_id||'|'||'landing_family:'||lower(COALESCE(NULLIF(l.domain,''),'unknown')||COALESCE(NULLIF(regexp_replace(COALESCE(l.path,'/'),'/+$',''),''),'/'))) AS campaign_key,
              cal.asset_key
            FROM pi_v2_landing_creative_links lcl
            JOIN pi_v2_landing_pages l ON l.advertiser_id=lcl.advertiser_id AND l.landing_key=lcl.landing_key
            JOIN pi_v2_creative_asset_links cal ON cal.advertiser_id=lcl.advertiser_id AND cal.creative_id=lcl.creative_id
          )
          INSERT INTO pi_v2_campaign_asset_links(advertiser_id,campaign_key,asset_key,derivation_method)
          SELECT advertiser_id,campaign_key,asset_key,'creative_asset_overlap' FROM family_assets
          ON CONFLICT DO NOTHING"""); stats['campaign_asset_links']=cur.rowcount
        cur=conn.execute("""WITH family_topics AS (
            SELECT DISTINCT tl.advertiser_id,'campaign:'||md5(tl.advertiser_id||'|'||'landing_family:'||lower(COALESCE(NULLIF(l.domain,''),'unknown')||COALESCE(NULLIF(regexp_replace(COALESCE(l.path,'/'),'/+$',''),''),'/'))) AS campaign_key,
              tl.topic_key
            FROM pi_v2_topic_landing_links tl
            JOIN pi_v2_landing_pages l ON l.advertiser_id=tl.advertiser_id AND l.landing_key=tl.landing_key
            WHERE EXISTS (
              SELECT 1 FROM pi_v2_landing_creative_links lcl
              WHERE lcl.advertiser_id=tl.advertiser_id AND lcl.landing_key=tl.landing_key
            )
          )
          INSERT INTO pi_v2_campaign_topic_links(advertiser_id,campaign_key,topic_key,confidence,derivation_method,evidence_scope)
          SELECT advertiser_id,campaign_key,topic_key,1.0,'landing_topic_overlap','observed_relationship' FROM family_topics
          ON CONFLICT(advertiser_id,campaign_key,topic_key) DO UPDATE SET
            derivation_method=EXCLUDED.derivation_method,evidence_scope=EXCLUDED.evidence_scope"""); stats['campaign_topic_links']=cur.rowcount
        cur=conn.execute("""WITH observed AS (
            SELECT lco.scan_run_id,lco.advertiser_id,COALESCE(r.source_scan_id,r.id) AS source_scan_id,
              'campaign:'||md5(lco.advertiser_id||'|'||'landing_family:'||lower(COALESCE(NULLIF(l.domain,''),'unknown')||COALESCE(NULLIF(regexp_replace(COALESCE(l.path,'/'),'/+$',''),''),'/'))) AS campaign_key,
              MAX(lco.observed_at) AS observed_at,COUNT(DISTINCT tl.topic_key) AS topic_count,
              COUNT(DISTINCT lco.landing_key) AS landing_count,COUNT(DISTINCT lco.creative_id) AS creative_count
            FROM pi_v2_landing_creative_observations lco
            JOIN pi_v2_scan_runs r ON r.id=lco.scan_run_id
            JOIN pi_v2_landing_pages l ON l.advertiser_id=lco.advertiser_id AND l.landing_key=lco.landing_key
            LEFT JOIN pi_v2_topic_landing_links tl ON tl.advertiser_id=lco.advertiser_id AND tl.landing_key=lco.landing_key
            GROUP BY lco.scan_run_id,lco.advertiser_id,source_scan_id,campaign_key
          )
          INSERT INTO pi_v2_campaign_observations(scan_run_id,advertiser_id,source_scan_id,campaign_key,observed_at,topic_count,landing_count,creative_count,change_summary)
          SELECT scan_run_id,advertiser_id,source_scan_id,campaign_key,observed_at,topic_count,landing_count,creative_count,
            'Backfilled from landing/creative observations' FROM observed
          ON CONFLICT DO NOTHING"""); stats['campaign_observations']=cur.rowcount
        conn.commit()
    return stats
