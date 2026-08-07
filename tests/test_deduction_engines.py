from pathlib import Path

from app.intelligence.asset_selection import choose_primary_asset
from app.intelligence.campaign_engine import campaign_key_for, plan_campaign_deductions
from app.intelligence.landing_content import capture_url, content_fingerprint
from app.intelligence.topic_engine import plan_topic_deductions, topic_key_for


def content_row(landing_key: str, title: str, *, language: str = "en", text: str | None = None):
    return {
        "advertiser_id": "ADV1",
        "landing_key": landing_key,
        "capture_status": "captured",
        "source_language": language,
        "page_title": title,
        "h1": title,
        "meta_description": "",
        "normalized_text": text or title,
        "content_fingerprint": content_fingerprint(title, title, "", text or title),
    }


def landing_row(landing_key: str, path: str = "/courses"):
    return {
        "advertiser_id": "ADV1",
        "landing_key": landing_key,
        "normalized_url": f"https://example.com{path}",
        "domain": "example.com",
        "path": path,
        "page_title": "Best Free Online Courses",
    }


def test_same_landing_observed_twice_does_not_duplicate_topic_observations():
    rows = [content_row("L1", "Best Free Online Courses"), content_row("L1", "Best Free Online Courses")]
    plans = plan_topic_deductions(rows)
    assert len(plans) == 1
    assert plans[0].landing_keys == {"L1"}


def test_same_normalized_topic_evidence_does_not_create_duplicate_topic_rows():
    rows = [content_row("L1", "Best Free Online Courses"), content_row("L2", "Best Free Online Courses")]
    plans = plan_topic_deductions(rows)
    assert len(plans) == 1
    assert len({plan.topic_key for plan in plans}) == 1


def test_one_topic_may_link_to_multiple_landing_pages():
    plans = plan_topic_deductions([
        content_row("L1", "Best Free Online Courses"),
        content_row("L2", "Best Free Online Courses"),
    ])
    assert plans[0].landing_keys == {"L1", "L2"}


def test_topic_can_link_landing_pages_with_different_source_languages_when_fingerprint_matches():
    fingerprint = content_fingerprint("Course certificates", "Course certificates", "", "Course certificates")
    rows = [
        {**content_row("L1", "Course certificates", language="en"), "content_fingerprint": fingerprint},
        {**content_row("L2", "Course certificates", language="de"), "content_fingerprint": fingerprint},
    ]
    plans = plan_topic_deductions(rows)
    assert len(plans) == 1
    assert plans[0].source_languages == {"en", "de"}


def test_campaign_identity_is_not_topic_identity():
    campaign_key = campaign_key_for("ADV1", "landing_family:example.com/courses")
    topic_key = topic_key_for("ADV1", "landing_content:abc")
    assert campaign_key != topic_key


def test_multiple_creatives_targeting_one_landing_form_one_campaign_family():
    plans = plan_campaign_deductions(
        [landing_row("L1")],
        creative_links={"L1": {"CR11111111", "CR22222222"}},
    )
    assert len(plans) == 1
    assert plans[0].campaign_type == "multi_creative_landing_family"


def test_one_campaign_links_multiple_creatives_and_assets():
    plans = plan_campaign_deductions(
        [landing_row("L1")],
        creative_links={"L1": {"CR11111111", "CR22222222"}},
        asset_links={"CR11111111": {"A1"}, "CR22222222": {"A2"}},
        asset_types={"A1": "image", "A2": "video"},
    )
    assert plans[0].creative_ids == {"CR11111111", "CR22222222"}
    assert plans[0].asset_keys == {"A1", "A2"}


def test_primary_asset_prefers_real_creative_media_over_weak_thumbnail():
    primary = choose_primary_asset([
        {
            "asset_key": "thumb",
            "relationship_type": "creative_media",
            "asset_type": "thumbnail",
            "source_url": "https://tpc.googlesyndication.com/thumb.jpg",
        },
        {
            "asset_key": "image",
            "relationship_type": "creative_media",
            "asset_type": "image",
            "source_url": "https://cdn.example.com/ad.jpg",
            "width": 600,
            "height": 315,
        },
    ])
    assert primary == "image"


def test_topic_and_campaign_engines_are_not_blocked_by_missing_media_enrichment():
    source = Path(__file__).resolve().parents[1].joinpath("app/scanner/service.py").read_text()
    assert "run_topic_engine(scan_id, advertiser_id)" in source
    assert "run_campaign_engine(scan_id, advertiser_id)" in source
    assert "Enrichment processor not configured; downstream intelligence can still run" in source


def test_failed_landing_content_capture_returns_warning_status():
    def failing_fetcher(_url: str, _timeout: float):
        raise RuntimeError("timeout")

    capture = capture_url("https://example.com", fetcher=failing_fetcher)
    assert capture.capture_status == "failed"
    assert "timeout" in (capture.error_message or "")
