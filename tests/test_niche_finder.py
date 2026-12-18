from __future__ import annotations

from pathlib import Path

from app.crawler.ad_stack import parse_ads_txt, summarize_ad_stack, vendor_for_host
from app.crawler.profiles import normalize_country, profile_for, proxy_for
from app.crawler.service import cached_fetcher, default_country
from app.scanner.service import STAGES, _landing_pair

ROOT = Path(__file__).resolve().parents[1]


def test_raw_url_keeps_tracking_parameters():
    wrapped = "https://www.googleadservices.com/pagead/aclk?adurl=https%3A%2F%2Fnews.example.com%2Fa%3Futm_source%3Dg%26gclid%3DX%26sub%3D7"
    normalized, raw = _landing_pair(wrapped)
    assert normalized == "https://news.example.com/a?sub=7"
    assert raw == "https://news.example.com/a?utm_source=g&gclid=X&sub=7"


def test_raw_url_rejects_google_interface_hosts():
    assert _landing_pair("https://adstransparency.google.com/advertiser/AR123456789") == ("", "")


def test_country_profiles():
    assert profile_for("br").locale == "pt-BR"
    assert profile_for("AR").timezone_id == "America/Argentina/Buenos_Aires"
    assert profile_for("uk").country == "GB"
    assert normalize_country("anywhere") is None
    assert profile_for(None).locale == "en-US"


def test_proxy_template(monkeypatch):
    monkeypatch.setenv("PI_PROXY_SERVER", "http://gate.example:7000")
    monkeypatch.setenv("PI_PROXY_USERNAME", "acct")
    monkeypatch.setenv("PI_PROXY_PASSWORD", "secret")
    monkeypatch.setenv("PI_PROXY_USERNAME_TEMPLATE", "user-{username}-country-{country}-session-{session}")
    proxy = proxy_for("BR", session="abc")
    assert proxy.for_playwright() == {"server": "http://gate.example:7000",
                                      "username": "user-acct-country-br-session-abc", "password": "secret"}
    assert proxy_for(None, session="abc").username == "acct"


def test_proxy_off_without_server(monkeypatch):
    monkeypatch.setenv("PI_PROXY_SERVER", "")
    assert proxy_for("BR") is None


def test_default_country(monkeypatch):
    monkeypatch.setenv("PI_CRAWL_DEFAULT_COUNTRY", "")
    assert default_country("br") == "BR"
    assert default_country("anywhere") is None
    monkeypatch.setenv("PI_CRAWL_DEFAULT_COUNTRY", "ar")
    assert default_country("anywhere") == "AR"


def test_summarize_ad_stack_gpt_prebid_and_refresh():
    raw = {
        "gpt": {"loaded": True, "slots": [{"id": "a", "path": "/1234,5678/site/top", "sizes": ["300x250"]}]},
        "probe": {
            "renders": [{"id": "a", "path": "/1234,5678/site/top", "empty": False},
                        {"id": "a", "path": "/1234,5678/site/top", "empty": False},
                        {"id": "b", "path": "/1234/site/mid", "empty": True}],
            "bids": [{"bidder": "rubicon", "cpm": 2.0, "currency": "USD", "unit": "a", "size": "300x250"}],
            "auctions": 2,
        },
        "prebid": [{"global": "pbjs", "version": "v9", "adUnits": [{"code": "a", "bidders": ["rubicon", "ix"]}],
                    "bids": [{"bidder": "rubicon", "cpm": 2.0, "currency": "USD", "unit": "a", "size": "300x250"},
                             {"bidder": "ix", "cpm": 0.5, "currency": "USD", "unit": "a", "size": "300x250"},
                             {"bidder": "smart", "cpm": 3.0, "currency": "EUR", "unit": "a", "size": "300x250"}]}],
        "adFrames": 4, "stickyAdFrames": 1,
    }
    stack = summarize_ad_stack(raw, ["securepubads.g.doubleclick.net", "fastlane.rubiconproject.com", "cdn.site.com"])
    assert stack["gpt"]["network_codes"] == ["1234"]
    assert stack["gpt"]["refreshed_slots"] == ["a"]
    assert stack["prebid"]["usd_cpm"] == {"count": 2, "max": 2.0, "median": 1.25, "mean": 1.25}
    assert stack["prebid"]["cpm_by_currency"]["EUR"]["max"] == 3.0
    assert stack["prebid"]["bidder_count"] == 3
    assert stack["ad_load"]["ad_units_estimate"] == 4 and stack["ad_load"]["sticky_detected"]
    assert stack["vendors"] == {"Google Ad Manager": 1, "Magnite (Rubicon)": 1}
    assert stack["monetization"][:2] == ["google_ad_manager", "prebid"]


def test_summarize_ad_stack_search_feed_and_empty_page():
    raw = {"scripts": ["https://www.google.com/adsense/search/ads.js"],
           "inline": "_googCsa('ads', {pubId: 'partner-pub-123', query: 'x'}, {container: 'afscontainer1'});",
           "relatedSearchBlocks": 1}
    stack = summarize_ad_stack(raw)
    assert stack["search_feed"]["present"] and stack["search_feed"]["pub_ids"] == ["partner-pub-123"]
    assert stack["monetization"] == ["search_feed_afs"]
    empty = summarize_ad_stack({})
    assert empty["monetization"] == [] and empty["prebid"]["usd_cpm"]["count"] == 0


def test_parse_ads_txt():
    text = """# comment
google.com, pub-111, DIRECT, f08c47fec0942fa0
google.com, pub-222, RESELLER
Rubiconproject.com, 9, RESELLER  # trailing
contact=ops@example.com
OWNERDOMAIN=example.com
broken line
"""
    result = parse_ads_txt(text)
    assert result["found"] and result["lines"] == 3 and result["direct"] == 1 and result["reseller"] == 2
    assert result["google_direct_pub_ids"] == ["pub-111"]
    assert result["google_reseller_pub_ids"] == ["pub-222"]
    assert result["ownerdomain"] == "example.com"
    assert parse_ads_txt("<html><body>404</body></html>")["found"] is False


def test_vendor_lookup():
    assert vendor_for_host("c.amazon-adsystem.com") == "Amazon (APS/TAM)"
    assert vendor_for_host("notdoubleclick.net") is None


def test_cached_fetcher_prefers_browser_html():
    cache = {"https://a.example/x": ("https://a.example/y", 200, "<html>browser</html>", None)}
    fetch = cached_fetcher(cache, lambda url, timeout: (url, 200, "<html>httpx</html>", None))
    assert fetch("https://a.example/x", 5)[2] == "<html>browser</html>"
    assert fetch("https://a.example/other", 5)[2] == "<html>httpx</html>"


def test_scan_pipeline_contract():
    keys = [key for key, _ in STAGES]
    assert keys.index("landing_crawl") == keys.index("landing_content") - 1
    source = (ROOT / "app/scanner/service.py").read_text()
    assert "cached_fetcher(crawl_cache, default_fetcher)" in source
    assert 'env("PI_STORY_PIPELINE", "0")' in source
    assert (ROOT / "migrations/009_landing_crawl_ad_stack.sql").exists()


def test_ad_requests_reveal_gam_and_afs():
    from app.crawler.ad_stack import summarize_ad_stack
    urls = [
        "https://securepubads.g.doubleclick.net/gampad/ads?iu_parts=22334455%2Csite%2Ctop&prev_iu_szs=300x250",
        "https://securepubads.g.doubleclick.net/gampad/ads?iu_parts=22334455%2Csite%2Ctop&prev_iu_szs=300x250",
        "https://syndicatedsearch.goog/afs/ads?client=partner-pub-9876543210&r=m&type=3",
    ]
    stack = summarize_ad_stack({"gpt": {"loaded": True, "slots": []}}, ["syndicatedsearch.goog"], urls)
    assert stack["gpt"]["network_codes"] == ["22334455"] and stack["gpt"]["ad_calls"] == 2
    assert stack["search_feed"]["present"] and stack["search_feed"]["pub_ids"] == ["partner-pub-9876543210"]
    assert "search_feed_afs" in stack["monetization"]
    assert stack["vendors"] == {"Google AdSense for Search": 1}
