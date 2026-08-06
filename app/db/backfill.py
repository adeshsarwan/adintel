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
        cur=conn.execute("""INSERT INTO pi_v2_campaigns(advertiser_id,campaign_key,campaign_type,canonical_title,vertical,subvertical,first_seen_at,last_seen_at,total_observations,distinct_scan_dates,missing_consecutive_scans,latest_scan_status,is_active)
          SELECT advertiser_id,'campaign:'||md5(advertiser_id||'|'||topic_key),topic_type,canonical_title,vertical,subvertical,first_seen_at,last_seen_at,total_observations,distinct_scan_dates,missing_consecutive_scans,latest_scan_status,is_active FROM pi_v2_topics
          ON CONFLICT(advertiser_id,campaign_key) DO UPDATE SET canonical_title=EXCLUDED.canonical_title,last_seen_at=GREATEST(pi_v2_campaigns.last_seen_at,EXCLUDED.last_seen_at),updated_at=now()"""); stats['campaigns']=cur.rowcount
        cur=conn.execute("""INSERT INTO pi_v2_campaign_topic_links(advertiser_id,campaign_key,topic_key) SELECT advertiser_id,'campaign:'||md5(advertiser_id||'|'||topic_key),topic_key FROM pi_v2_topics ON CONFLICT DO NOTHING"""); stats['campaign_topic_links']=cur.rowcount
        cur=conn.execute("""INSERT INTO pi_v2_campaign_landing_links(advertiser_id,campaign_key,landing_key,first_seen_at,last_seen_at,is_active) SELECT x.advertiser_id,'campaign:'||md5(x.advertiser_id||'|'||x.topic_key),x.landing_key,x.first_seen_at,x.last_seen_at,x.is_active FROM pi_v2_topic_landing_links x ON CONFLICT DO NOTHING"""); stats['campaign_landing_links']=cur.rowcount
        cur=conn.execute("""INSERT INTO pi_v2_campaign_creative_links(advertiser_id,campaign_key,creative_id,first_seen_at,last_seen_at,is_active) SELECT x.advertiser_id,'campaign:'||md5(x.advertiser_id||'|'||x.topic_key),x.creative_id,x.first_seen_at,x.last_seen_at,x.is_active FROM pi_v2_topic_creative_links x ON CONFLICT DO NOTHING"""); stats['campaign_creative_links']=cur.rowcount
        conn.commit()
    return stats
