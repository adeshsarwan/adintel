CREATE TABLE IF NOT EXISTS pi_v2_stories (
 id BIGSERIAL PRIMARY KEY,
 story_key TEXT NOT NULL UNIQUE,
 canonical_headline TEXT NOT NULL,
 slug TEXT NOT NULL UNIQUE,
 source_language TEXT,
 summary TEXT,
 body TEXT,
 seo_title TEXT,
 seo_description TEXT,
 tags TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
 image_prompts TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
 social_snippets TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
 status TEXT NOT NULL DEFAULT 'draft',
 generation_status TEXT NOT NULL DEFAULT 'pending',
 generation_version TEXT,
 generation_error TEXT,
 first_seen_at TIMESTAMPTZ NOT NULL,
 last_seen_at TIMESTAMPTZ NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS pi_v2_stories_last_seen_idx
 ON pi_v2_stories(last_seen_at DESC);
CREATE INDEX IF NOT EXISTS pi_v2_stories_status_idx
 ON pi_v2_stories(status,generation_status);

CREATE TABLE IF NOT EXISTS pi_v2_story_fingerprints (
 id BIGSERIAL PRIMARY KEY,
 story_id BIGINT NOT NULL REFERENCES pi_v2_stories(id) ON DELETE CASCADE,
 normalized_title TEXT NOT NULL,
 source_language TEXT,
 category TEXT NOT NULL DEFAULT 'other',
 event_action TEXT,
 location TEXT,
 event_date DATE,
 entity_signature TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
 keyword_signature TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
 content_fingerprint TEXT,
 fingerprint_hash TEXT NOT NULL,
 fingerprint_version TEXT NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(fingerprint_hash,fingerprint_version)
);

CREATE INDEX IF NOT EXISTS pi_v2_story_fingerprints_story_idx
 ON pi_v2_story_fingerprints(story_id);
CREATE INDEX IF NOT EXISTS pi_v2_story_fingerprints_category_idx
 ON pi_v2_story_fingerprints(category);
CREATE INDEX IF NOT EXISTS pi_v2_story_fingerprints_event_date_idx
 ON pi_v2_story_fingerprints(event_date)
 WHERE event_date IS NOT NULL;
CREATE INDEX IF NOT EXISTS pi_v2_story_fingerprints_entity_gin
 ON pi_v2_story_fingerprints USING GIN(entity_signature);
CREATE INDEX IF NOT EXISTS pi_v2_story_fingerprints_keyword_gin
 ON pi_v2_story_fingerprints USING GIN(keyword_signature);

CREATE TABLE IF NOT EXISTS pi_v2_landing_story_links (
 advertiser_id TEXT NOT NULL,
 landing_key TEXT NOT NULL,
 story_id BIGINT NOT NULL REFERENCES pi_v2_stories(id) ON DELETE CASCADE,
 scan_run_id BIGINT REFERENCES pi_v2_scan_runs(id) ON DELETE SET NULL,
 match_score NUMERIC(6,4) NOT NULL DEFAULT 1.0,
 match_method TEXT NOT NULL,
 match_signals JSONB NOT NULL DEFAULT '{}'::jsonb,
 first_seen_at TIMESTAMPTZ NOT NULL,
 last_seen_at TIMESTAMPTZ NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,landing_key),
 FOREIGN KEY(advertiser_id,landing_key) REFERENCES pi_v2_landing_pages(advertiser_id,landing_key)
);

CREATE INDEX IF NOT EXISTS pi_v2_landing_story_links_story_idx
 ON pi_v2_landing_story_links(story_id,last_seen_at DESC);

CREATE TABLE IF NOT EXISTS pi_v2_campaign_story_links (
 advertiser_id TEXT NOT NULL,
 campaign_key TEXT NOT NULL,
 story_id BIGINT NOT NULL REFERENCES pi_v2_stories(id) ON DELETE CASCADE,
 derivation_method TEXT NOT NULL DEFAULT 'landing_story_overlap',
 first_seen_at TIMESTAMPTZ NOT NULL,
 last_seen_at TIMESTAMPTZ NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(advertiser_id,campaign_key,story_id),
 FOREIGN KEY(advertiser_id,campaign_key) REFERENCES pi_v2_campaigns(advertiser_id,campaign_key)
);

CREATE INDEX IF NOT EXISTS pi_v2_campaign_story_links_story_idx
 ON pi_v2_campaign_story_links(story_id,last_seen_at DESC);
