-- Browser crawls of landing pages, one row per visit, with the ad stack each page runs.
CREATE TABLE IF NOT EXISTS pi_v2_landing_crawls (
  id BIGSERIAL PRIMARY KEY,
  scan_run_id BIGINT REFERENCES pi_v2_scan_runs(id) ON DELETE CASCADE,
  advertiser_id TEXT,
  landing_key TEXT,
  requested_url TEXT NOT NULL,
  final_url TEXT,
  final_domain TEXT,
  http_status INTEGER,
  country TEXT,
  device TEXT,
  locale TEXT,
  proxy_used BOOLEAN NOT NULL DEFAULT false,
  status TEXT NOT NULL,
  error_message TEXT,
  redirect_chain JSONB NOT NULL DEFAULT '[]'::jsonb,
  redirect_hops INTEGER NOT NULL DEFAULT 0,
  page_title TEXT,
  page_language TEXT,
  monetization TEXT[] NOT NULL DEFAULT '{}',
  gpt_network_codes TEXT[] NOT NULL DEFAULT '{}',
  adsense_client_ids TEXT[] NOT NULL DEFAULT '{}',
  ads_txt_google_direct TEXT[] NOT NULL DEFAULT '{}',
  ad_units_estimate INTEGER,
  refresh_detected BOOLEAN,
  sticky_detected BOOLEAN,
  prebid_bidder_count INTEGER,
  prebid_bid_count INTEGER,
  max_bid_cpm_usd NUMERIC(12,4),
  median_bid_cpm_usd NUMERIC(12,4),
  search_feed_detected BOOLEAN,
  ad_stack JSONB NOT NULL DEFAULT '{}'::jsonb,
  ads_txt JSONB NOT NULL DEFAULT '{}'::jsonb,
  request_count INTEGER,
  elapsed_ms INTEGER,
  crawled_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (advertiser_id, landing_key) REFERENCES pi_v2_landing_pages(advertiser_id, landing_key)
);

CREATE INDEX IF NOT EXISTS pi_v2_landing_crawls_landing_idx
  ON pi_v2_landing_crawls(advertiser_id, landing_key, crawled_at DESC);
CREATE INDEX IF NOT EXISTS pi_v2_landing_crawls_scan_idx ON pi_v2_landing_crawls(scan_run_id);
CREATE INDEX IF NOT EXISTS pi_v2_landing_crawls_country_idx ON pi_v2_landing_crawls(country, crawled_at DESC);
CREATE INDEX IF NOT EXISTS pi_v2_landing_crawls_domain_idx ON pi_v2_landing_crawls(final_domain);
CREATE INDEX IF NOT EXISTS pi_v2_landing_crawls_gpt_network_idx ON pi_v2_landing_crawls USING GIN(gpt_network_codes);
CREATE INDEX IF NOT EXISTS pi_v2_landing_crawls_ads_txt_google_idx ON pi_v2_landing_crawls USING GIN(ads_txt_google_direct);
