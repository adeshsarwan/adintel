from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app/scanner/service.py").read_text()
CLI = (ROOT / "app/commands/cli.py").read_text()


def test_creative_discovery_is_strict():
    assert "a[href*='/creative/']" in SOURCE
    assert "CREATIVE_PATH_RE" in SOURCE
    assert '"ServiceLogin"' not in SOURCE
    assert '"/advertiser/" not in href' not in SOURCE


def test_landing_quality_gate_exists():
    for token in ["safety.google", "blog.google", "accounts.google.com", "REDIRECT_QUERY_KEYS", "_valid_landing"]:
        assert token in SOURCE


def test_scan_metrics_use_unique_landings():
    assert '"unique_landing_pages"' in SOURCE
    assert '"creatives_with_landing"' in SOURCE
    assert '"landing_extraction_failures"' in SOURCE


def test_reset_command_is_available():
    assert '"reset-data"' in CLI
    assert "--yes" in CLI
