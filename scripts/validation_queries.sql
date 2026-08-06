-- Expected result for every query in section A: zero.
-- A1: orphan creative observations
SELECT count(*) AS orphan_creative_observations FROM pi_v2_creative_observations o
LEFT JOIN pi_v2_creatives c USING(advertiser_id,creative_id) WHERE c.creative_id IS NULL;
-- A2: orphan landing observations
SELECT count(*) AS orphan_landing_observations FROM pi_v2_landing_observations o
LEFT JOIN pi_v2_landing_pages l USING(advertiser_id,landing_key) WHERE l.landing_key IS NULL;
-- A3: broken bidirectional relationship evidence
SELECT count(*) AS orphan_relationships FROM pi_v2_landing_creative_links x
LEFT JOIN pi_v2_landing_pages l USING(advertiser_id,landing_key)
LEFT JOIN pi_v2_creatives c USING(advertiser_id,creative_id)
WHERE l.landing_key IS NULL OR c.creative_id IS NULL;
-- A4: duplicate immutable observations
SELECT advertiser_id,source_scan_id,creative_id,count(*) FROM pi_v2_creative_observations GROUP BY 1,2,3 HAVING count(*)>1;
SELECT advertiser_id,source_scan_id,landing_key,count(*) FROM pi_v2_landing_observations GROUP BY 1,2,3 HAVING count(*)>1;
SELECT advertiser_id,source_scan_id,landing_key,creative_id,count(*) FROM pi_v2_landing_creative_observations GROUP BY 1,2,3,4 HAVING count(*)>1;
-- B: counts for comparison with legacy reports
SELECT advertiser_id,count(*) creatives FROM pi_v2_creatives GROUP BY advertiser_id ORDER BY advertiser_id;
SELECT advertiser_id,count(*) landings FROM pi_v2_landing_pages GROUP BY advertiser_id ORDER BY advertiser_id;
SELECT advertiser_id,count(*) topics FROM pi_v2_topics GROUP BY advertiser_id ORDER BY advertiser_id;
-- C: evidence traceability
SELECT t.advertiser_id,t.topic_key,count(DISTINCT tl.landing_key) landings,count(DISTINCT tc.creative_id) creatives
FROM pi_v2_topics t LEFT JOIN pi_v2_topic_landing_links tl USING(advertiser_id,topic_key)
LEFT JOIN pi_v2_topic_creative_links tc USING(advertiser_id,topic_key)
GROUP BY 1,2 ORDER BY 1,2;
