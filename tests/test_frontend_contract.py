from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def test_scan_runtime_migration_exists():
    text=(ROOT/'migrations/003_scan_runtime.sql').read_text()
    assert 'region TEXT' in text
    assert 'continue_pipeline' in text

def test_frontend_and_scanner_exist():
    for path in ['app/operator_ui/app.py','app/operator_ui/templates/base.html','app/operator_ui/static/app.css','app/scanner/service.py']:
        assert (ROOT/path).exists()

def test_serve_command_and_runtime_dependencies():
    cli=(ROOT/'app/commands/cli.py').read_text()
    req=(ROOT/'requirements.txt').read_text()
    assert 'serve' in cli
    for dep in ['fastapi','uvicorn','jinja2','playwright','python-multipart']:
        assert dep in req

def test_gallery_uses_photo_library_layout():
    template = (ROOT / "app/operator_ui/templates/gallery.html").read_text()
    css = (ROOT / "app/operator_ui/static/app.css").read_text()
    assert "photo-grid" in template
    assert "segmented" in template
    assert "photo-overlay" in template
    assert ".photo-grid" in css


def test_sidebar_uses_stories_not_story_opportunities():
    template = (ROOT / "app/operator_ui/templates/base.html").read_text()
    assert "/intelligence/stories" in template
    assert ">Stories<" in template
    assert "Story Opportunities" not in template


def test_unconfigured_pipeline_is_not_completed():
    scanner = (ROOT / "app/scanner/service.py").read_text()
    assert '"landing_content"' in scanner
    assert '"story_engine"' in scanner
    assert 'status="not_configured"' in scanner
    assert "run_story_engine(scan_id, advertiser_id)" in scanner
    assert "run_topic_engine(scan_id, advertiser_id)" in scanner
    assert "run_campaign_engine(scan_id, advertiser_id)" in scanner
    assert 'status="completed", total=0, completed=0, message="No deterministic processor configured' not in scanner


def test_backfill_does_not_create_campaigns_per_topic():
    backfill = (ROOT / "app/db/backfill.py").read_text()
    assert "'campaign:'||md5(advertiser_id||'|'||topic_key)" not in backfill
    assert "Backfilled from landing/creative relationships" in backfill
