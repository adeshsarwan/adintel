-- Publisher Intelligence v2 Beta 1 canonical schema.
-- All owned tables are isolated under the pi_v2_ prefix.

-- Preserve Alpha 1/2 prototypes before claiming canonical pi_v2 names.
DO $$
DECLARE t TEXT;
BEGIN
 FOREACH t IN ARRAY ARRAY['pi_v2_campaigns','pi_v2_campaign_topic_links','pi_v2_campaign_landing_links','pi_v2_campaign_creative_links','pi_v2_pipeline_runs','pi_v2_pipeline_stage_runs','pi_v2_media_assets','pi_v2_creative_asset_links']
 LOOP
  IF to_regclass(t) IS NOT NULL AND to_regclass(replace(t,'pi_v2_','pi_alpha2_')) IS NULL THEN
   EXECUTE format('ALTER TABLE %I RENAME TO %I', t, replace(t,'pi_v2_','pi_alpha2_'));
  END IF;
 END LOOP;
END $$;


CREATE TABLE IF NOT EXISTS pi_v2_advertisers (
 advertiser_id TEXT PRIMARY KEY, display_name TEXT, advertiser_type TEXT NOT NULL DEFAULT 'unknown',
 status TEXT NOT NULL DEFAULT 'active', first_seen_at TIMESTAMPTZ, last_seen_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS pi_v2_scan_runs (
 id BIGSERIAL PRIMARY KEY, legacy_ingestion_id BIGINT, source_scan_id BIGINT, advertiser_id TEXT NOT NULL REFERENCES pi_v2_advertisers(advertiser_id),
 advertiser_type TEXT NOT NULL DEFAULT 'unknown', status TEXT NOT NULL DEFAULT 'completed', scanned_at TIMESTAMPTZ NOT NULL,
 source_file TEXT, source_sha256 TEXT NOT NULL, requested_limit INTEGER, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ,
 elapsed_seconds NUMERIC(12,3), error_message TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(advertiser_id,source_sha256)
);
CREATE UNIQUE INDEX IF NOT EXISTS pi_v2_scan_runs_source_scan_uidx ON pi_v2_scan_runs(advertiser_id,source_scan_id) WHERE source_scan_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS pi_v2_pipeline_stage_runs (
 scan_run_id BIGINT NOT NULL REFERENCES pi_v2_scan_runs(id) ON DELETE CASCADE, stage_key TEXT NOT NULL, stage_label TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending', items_total INTEGER NOT NULL DEFAULT 0, items_completed INTEGER NOT NULL DEFAULT 0,
 items_failed INTEGER NOT NULL DEFAULT 0, items_warning INTEGER NOT NULL DEFAULT 0, workers_configured INTEGER NOT NULL DEFAULT 0,
 workers_active INTEGER NOT NULL DEFAULT 0, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ, elapsed_seconds NUMERIC(12,3),
 last_message TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(scan_run_id,stage_key)
);

CREATE TABLE IF NOT EXISTS pi_v2_landing_pages (
 advertiser_id TEXT NOT NULL REFERENCES pi_v2_advertisers(advertiser_id), landing_key TEXT NOT NULL, normalized_url TEXT NOT NULL,
 original_url TEXT NOT NULL, domain TEXT, path TEXT, capture_status TEXT NOT NULL DEFAULT 'unknown', first_seen_at TIMESTAMPTZ NOT NULL,
 last_seen_at TIMESTAMPTZ NOT NULL, total_observations INTEGER NOT NULL DEFAULT 1, missing_consecutive_scans INTEGER NOT NULL DEFAULT 0,
 latest_scan_status TEXT NOT NULL DEFAULT 'observed', is_active BOOLEAN NOT NULL DEFAULT true, first_source_scan_id BIGINT,
 last_source_scan_id BIGINT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,landing_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_creatives (
 advertiser_id TEXT NOT NULL REFERENCES pi_v2_advertisers(advertiser_id), creative_id TEXT NOT NULL, detail_url TEXT, evidence_url TEXT,
 format TEXT, first_seen_at TIMESTAMPTZ NOT NULL, last_seen_at TIMESTAMPTZ NOT NULL, first_shown_at DATE, last_shown_at DATE,
 total_observations INTEGER NOT NULL DEFAULT 1, missing_consecutive_scans INTEGER NOT NULL DEFAULT 0,
 latest_scan_status TEXT NOT NULL DEFAULT 'observed', is_active BOOLEAN NOT NULL DEFAULT true, first_source_scan_id BIGINT,
 last_source_scan_id BIGINT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,creative_id)
);
CREATE TABLE IF NOT EXISTS pi_v2_landing_observations (
 scan_run_id BIGINT NOT NULL REFERENCES pi_v2_scan_runs(id) ON DELETE CASCADE, advertiser_id TEXT NOT NULL,
 source_scan_id BIGINT, landing_key TEXT NOT NULL, observed_at TIMESTAMPTZ NOT NULL, observed_url TEXT NOT NULL,
 normalized_url TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'observed', fingerprint TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 FOREIGN KEY(advertiser_id,landing_key) REFERENCES pi_v2_landing_pages(advertiser_id,landing_key),
 UNIQUE(advertiser_id,source_scan_id,landing_key), UNIQUE(scan_run_id,landing_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_creative_observations (
 scan_run_id BIGINT NOT NULL REFERENCES pi_v2_scan_runs(id) ON DELETE CASCADE, advertiser_id TEXT NOT NULL,
 source_scan_id BIGINT, creative_id TEXT NOT NULL, observed_at TIMESTAMPTZ NOT NULL, detail_url TEXT, format TEXT,
 status TEXT NOT NULL DEFAULT 'observed', metadata_fingerprint TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 FOREIGN KEY(advertiser_id,creative_id) REFERENCES pi_v2_creatives(advertiser_id,creative_id),
 UNIQUE(advertiser_id,source_scan_id,creative_id), UNIQUE(scan_run_id,creative_id)
);
CREATE TABLE IF NOT EXISTS pi_v2_landing_creative_links (
 advertiser_id TEXT NOT NULL, landing_key TEXT NOT NULL, creative_id TEXT NOT NULL, first_seen_at TIMESTAMPTZ NOT NULL,
 last_seen_at TIMESTAMPTZ NOT NULL, observation_count INTEGER NOT NULL DEFAULT 1, is_active BOOLEAN NOT NULL DEFAULT true,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,landing_key,creative_id),
 FOREIGN KEY(advertiser_id,landing_key) REFERENCES pi_v2_landing_pages(advertiser_id,landing_key),
 FOREIGN KEY(advertiser_id,creative_id) REFERENCES pi_v2_creatives(advertiser_id,creative_id)
);
CREATE TABLE IF NOT EXISTS pi_v2_landing_creative_observations (
 scan_run_id BIGINT NOT NULL REFERENCES pi_v2_scan_runs(id) ON DELETE CASCADE, advertiser_id TEXT NOT NULL, source_scan_id BIGINT,
 landing_key TEXT NOT NULL, creative_id TEXT NOT NULL, observed_at TIMESTAMPTZ NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 FOREIGN KEY(advertiser_id,landing_key,creative_id) REFERENCES pi_v2_landing_creative_links(advertiser_id,landing_key,creative_id),
 UNIQUE(advertiser_id,source_scan_id,landing_key,creative_id), UNIQUE(scan_run_id,landing_key,creative_id)
);

CREATE TABLE IF NOT EXISTS pi_v2_assets (
 asset_key TEXT PRIMARY KEY, advertiser_id TEXT NOT NULL REFERENCES pi_v2_advertisers(advertiser_id),
 asset_type TEXT NOT NULL CHECK(asset_type IN ('image','video','thumbnail','other')), source_url TEXT, source_platform TEXT,
 platform_asset_id TEXT, local_path TEXT, thumbnail_path TEXT, storage_status TEXT NOT NULL DEFAULT 'pending',
 download_status TEXT NOT NULL DEFAULT 'not_requested', sha256 TEXT, mime_type TEXT, extension TEXT, width INTEGER, height INTEGER,
 duration_seconds NUMERIC(12,3), filesize_bytes BIGINT, first_seen_at TIMESTAMPTZ, last_seen_at TIMESTAMPTZ,
 downloaded_at TIMESTAMPTZ, error_message TEXT, metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS pi_v2_assets_sha_idx ON pi_v2_assets(sha256) WHERE sha256 IS NOT NULL;
CREATE TABLE IF NOT EXISTS pi_v2_creative_asset_links (
 advertiser_id TEXT NOT NULL, creative_id TEXT NOT NULL, asset_key TEXT NOT NULL REFERENCES pi_v2_assets(asset_key),
 relationship_type TEXT NOT NULL DEFAULT 'creative_media', is_primary BOOLEAN NOT NULL DEFAULT false,
 first_seen_at TIMESTAMPTZ, last_seen_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,creative_id,asset_key), FOREIGN KEY(advertiser_id,creative_id) REFERENCES pi_v2_creatives(advertiser_id,creative_id)
);
CREATE TABLE IF NOT EXISTS pi_v2_landing_asset_links (
 advertiser_id TEXT NOT NULL, landing_key TEXT NOT NULL, asset_key TEXT NOT NULL REFERENCES pi_v2_assets(asset_key),
 relationship_type TEXT NOT NULL DEFAULT 'landing_evidence', first_seen_at TIMESTAMPTZ, last_seen_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(advertiser_id,landing_key,asset_key),
 FOREIGN KEY(advertiser_id,landing_key) REFERENCES pi_v2_landing_pages(advertiser_id,landing_key)
);

CREATE TABLE IF NOT EXISTS pi_v2_topics (
 advertiser_id TEXT NOT NULL REFERENCES pi_v2_advertisers(advertiser_id), topic_key TEXT NOT NULL, topic_type TEXT NOT NULL,
 engine_version TEXT NOT NULL, canonical_title TEXT NOT NULL, stable_identity TEXT NOT NULL, vertical TEXT, subvertical TEXT,
 title_status TEXT, title_confidence NUMERIC(5,4), first_seen_at TIMESTAMPTZ NOT NULL, last_seen_at TIMESTAMPTZ NOT NULL,
 total_observations INTEGER NOT NULL DEFAULT 1, distinct_scan_dates INTEGER NOT NULL DEFAULT 1,
 missing_consecutive_scans INTEGER NOT NULL DEFAULT 0, latest_scan_status TEXT NOT NULL DEFAULT 'observed', is_active BOOLEAN NOT NULL DEFAULT true,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(advertiser_id,topic_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_topic_observations (
 scan_run_id BIGINT NOT NULL REFERENCES pi_v2_scan_runs(id) ON DELETE CASCADE, advertiser_id TEXT NOT NULL, source_scan_id BIGINT,
 topic_key TEXT NOT NULL, observed_at TIMESTAMPTZ NOT NULL, landing_count INTEGER NOT NULL DEFAULT 0,
 creative_count INTEGER NOT NULL DEFAULT 0, new_creative_count INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 FOREIGN KEY(advertiser_id,topic_key) REFERENCES pi_v2_topics(advertiser_id,topic_key), UNIQUE(advertiser_id,source_scan_id,topic_key), UNIQUE(scan_run_id,topic_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_topic_landing_links (
 advertiser_id TEXT NOT NULL, topic_key TEXT NOT NULL, landing_key TEXT NOT NULL, derivation_method TEXT NOT NULL,
 confidence NUMERIC(5,4) NOT NULL DEFAULT 1.0, first_seen_at TIMESTAMPTZ NOT NULL, last_seen_at TIMESTAMPTZ NOT NULL,
 is_active BOOLEAN NOT NULL DEFAULT true, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,topic_key,landing_key), FOREIGN KEY(advertiser_id,topic_key) REFERENCES pi_v2_topics(advertiser_id,topic_key),
 FOREIGN KEY(advertiser_id,landing_key) REFERENCES pi_v2_landing_pages(advertiser_id,landing_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_topic_creative_links (
 advertiser_id TEXT NOT NULL, topic_key TEXT NOT NULL, creative_id TEXT NOT NULL, derivation_method TEXT NOT NULL,
 confidence NUMERIC(5,4) NOT NULL DEFAULT 1.0, first_seen_at TIMESTAMPTZ NOT NULL, last_seen_at TIMESTAMPTZ NOT NULL,
 is_active BOOLEAN NOT NULL DEFAULT true, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,topic_key,creative_id), FOREIGN KEY(advertiser_id,topic_key) REFERENCES pi_v2_topics(advertiser_id,topic_key),
 FOREIGN KEY(advertiser_id,creative_id) REFERENCES pi_v2_creatives(advertiser_id,creative_id)
);

CREATE TABLE IF NOT EXISTS pi_v2_campaigns (
 advertiser_id TEXT NOT NULL REFERENCES pi_v2_advertisers(advertiser_id), campaign_key TEXT NOT NULL, campaign_type TEXT NOT NULL,
 canonical_title TEXT NOT NULL, vertical TEXT, subvertical TEXT, first_seen_at TIMESTAMPTZ NOT NULL, last_seen_at TIMESTAMPTZ NOT NULL,
 total_observations INTEGER NOT NULL DEFAULT 1, distinct_scan_dates INTEGER NOT NULL DEFAULT 1,
 missing_consecutive_scans INTEGER NOT NULL DEFAULT 0, latest_scan_status TEXT NOT NULL DEFAULT 'observed', is_active BOOLEAN NOT NULL DEFAULT true,
 latest_change_summary TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,campaign_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_campaign_observations (
 scan_run_id BIGINT NOT NULL REFERENCES pi_v2_scan_runs(id) ON DELETE CASCADE, advertiser_id TEXT NOT NULL, source_scan_id BIGINT,
 campaign_key TEXT NOT NULL, observed_at TIMESTAMPTZ NOT NULL, topic_count INTEGER NOT NULL DEFAULT 0,
 landing_count INTEGER NOT NULL DEFAULT 0, creative_count INTEGER NOT NULL DEFAULT 0, change_summary TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), FOREIGN KEY(advertiser_id,campaign_key) REFERENCES pi_v2_campaigns(advertiser_id,campaign_key),
 UNIQUE(advertiser_id,source_scan_id,campaign_key), UNIQUE(scan_run_id,campaign_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_campaign_topic_links (
 advertiser_id TEXT NOT NULL, campaign_key TEXT NOT NULL, topic_key TEXT NOT NULL, confidence NUMERIC(5,4) NOT NULL DEFAULT 1.0,
 derivation_method TEXT NOT NULL DEFAULT 'deterministic_backfill', created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,campaign_key,topic_key), FOREIGN KEY(advertiser_id,campaign_key) REFERENCES pi_v2_campaigns(advertiser_id,campaign_key),
 FOREIGN KEY(advertiser_id,topic_key) REFERENCES pi_v2_topics(advertiser_id,topic_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_campaign_landing_links (
 advertiser_id TEXT NOT NULL, campaign_key TEXT NOT NULL, landing_key TEXT NOT NULL, first_seen_at TIMESTAMPTZ NOT NULL,
 last_seen_at TIMESTAMPTZ NOT NULL, is_active BOOLEAN NOT NULL DEFAULT true, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(advertiser_id,campaign_key,landing_key),
 FOREIGN KEY(advertiser_id,campaign_key) REFERENCES pi_v2_campaigns(advertiser_id,campaign_key),
 FOREIGN KEY(advertiser_id,landing_key) REFERENCES pi_v2_landing_pages(advertiser_id,landing_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_campaign_creative_links (
 advertiser_id TEXT NOT NULL, campaign_key TEXT NOT NULL, creative_id TEXT NOT NULL, first_seen_at TIMESTAMPTZ NOT NULL,
 last_seen_at TIMESTAMPTZ NOT NULL, is_active BOOLEAN NOT NULL DEFAULT true, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(advertiser_id,campaign_key,creative_id),
 FOREIGN KEY(advertiser_id,campaign_key) REFERENCES pi_v2_campaigns(advertiser_id,campaign_key),
 FOREIGN KEY(advertiser_id,creative_id) REFERENCES pi_v2_creatives(advertiser_id,creative_id)
);
CREATE TABLE IF NOT EXISTS pi_v2_campaign_asset_links (
 advertiser_id TEXT NOT NULL, campaign_key TEXT NOT NULL, asset_key TEXT NOT NULL REFERENCES pi_v2_assets(asset_key),
 derivation_method TEXT NOT NULL DEFAULT 'linked_evidence', created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,campaign_key,asset_key), FOREIGN KEY(advertiser_id,campaign_key) REFERENCES pi_v2_campaigns(advertiser_id,campaign_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_story_opportunities (
 id BIGSERIAL PRIMARY KEY, advertiser_id TEXT NOT NULL, campaign_key TEXT, topic_key TEXT, title TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'candidate', rationale TEXT, evidence_score NUMERIC(8,4), generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 FOREIGN KEY(advertiser_id,campaign_key) REFERENCES pi_v2_campaigns(advertiser_id,campaign_key),
 FOREIGN KEY(advertiser_id,topic_key) REFERENCES pi_v2_topics(advertiser_id,topic_key)
);
CREATE TABLE IF NOT EXISTS pi_v2_game_opportunities (
 id BIGSERIAL PRIMARY KEY, advertiser_id TEXT NOT NULL, campaign_key TEXT, topic_key TEXT, title TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'candidate', rationale TEXT, evidence_score NUMERIC(8,4), generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 FOREIGN KEY(advertiser_id,campaign_key) REFERENCES pi_v2_campaigns(advertiser_id,campaign_key),
 FOREIGN KEY(advertiser_id,topic_key) REFERENCES pi_v2_topics(advertiser_id,topic_key)
);

CREATE INDEX IF NOT EXISTS pi_v2_landing_latest_idx ON pi_v2_landing_pages(advertiser_id,last_seen_at DESC);
CREATE INDEX IF NOT EXISTS pi_v2_creative_latest_idx ON pi_v2_creatives(advertiser_id,last_seen_at DESC);
CREATE INDEX IF NOT EXISTS pi_v2_topic_latest_idx ON pi_v2_topics(advertiser_id,last_seen_at DESC);
CREATE INDEX IF NOT EXISTS pi_v2_campaign_latest_idx ON pi_v2_campaigns(advertiser_id,last_seen_at DESC);
