CREATE TABLE IF NOT EXISTS pi_v2_landing_content (
 id BIGSERIAL PRIMARY KEY,
 advertiser_id TEXT NOT NULL,
 landing_key TEXT NOT NULL,
 scan_run_id BIGINT NOT NULL REFERENCES pi_v2_scan_runs(id) ON DELETE CASCADE,
 fetched_url TEXT NOT NULL,
 final_url TEXT,
 http_status INTEGER,
 source_language TEXT,
 page_title TEXT,
 meta_description TEXT,
 h1 TEXT,
 canonical_url TEXT,
 normalized_text TEXT,
 content_fingerprint TEXT,
 capture_status TEXT NOT NULL DEFAULT 'pending',
 captured_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 error_message TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 FOREIGN KEY(advertiser_id,landing_key) REFERENCES pi_v2_landing_pages(advertiser_id,landing_key),
 UNIQUE(scan_run_id,advertiser_id,landing_key)
);

CREATE INDEX IF NOT EXISTS pi_v2_landing_content_landing_idx
 ON pi_v2_landing_content(advertiser_id,landing_key,captured_at DESC);
CREATE INDEX IF NOT EXISTS pi_v2_landing_content_fingerprint_idx
 ON pi_v2_landing_content(advertiser_id,content_fingerprint)
 WHERE content_fingerprint IS NOT NULL;
CREATE INDEX IF NOT EXISTS pi_v2_landing_content_status_idx
 ON pi_v2_landing_content(scan_run_id,capture_status);

ALTER TABLE pi_v2_campaign_topic_links
 ADD COLUMN IF NOT EXISTS evidence_scope TEXT NOT NULL DEFAULT 'observed_relationship';

ALTER TABLE pi_v2_campaign_topic_links
 ADD COLUMN IF NOT EXISTS legacy_derivation TEXT;

CREATE INDEX IF NOT EXISTS pi_v2_campaign_topic_links_legacy_idx
 ON pi_v2_campaign_topic_links(advertiser_id,legacy_derivation)
 WHERE legacy_derivation IS NOT NULL;
