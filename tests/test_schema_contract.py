from app.db.migrations import discover

def schema_text():
    return '\n'.join(m.path.read_text() for m in discover())

def test_observation_uniqueness_contracts_exist():
    sql=schema_text()
    assert 'UNIQUE(advertiser_id,source_scan_id,creative_id)' in sql
    assert 'UNIQUE(advertiser_id,source_scan_id,landing_key)' in sql
    assert 'UNIQUE(advertiser_id,source_scan_id,landing_key,creative_id)' in sql

def test_evidence_and_intelligence_tables_exist():
    sql=schema_text()
    required=['pi_v2_creatives','pi_v2_landing_pages','pi_v2_landing_content','pi_v2_assets','pi_v2_stories','pi_v2_story_fingerprints','pi_v2_landing_story_links','pi_v2_campaign_story_links','pi_v2_story_publications','pi_v2_topics','pi_v2_campaigns','pi_v2_story_opportunities','pi_v2_game_opportunities']
    for table in required: assert table in sql

def test_structured_story_content_column_exists():
    sql=schema_text()
    assert 'generated_content JSONB' in sql

def test_campaign_legacy_audit_columns_exist():
    sql=schema_text()
    assert 'legacy_derivation' in sql
    assert 'evidence_scope' in sql

def test_alpha_tables_are_preserved():
    sql=schema_text()
    assert 'pi_alpha2_' in sql
    assert 'ALTER TABLE' in sql
