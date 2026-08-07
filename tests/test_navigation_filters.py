from datetime import datetime, timezone
from pathlib import Path

from app.operator_ui import queries
from app.operator_ui.app import filter_url
from app.operator_ui.formatters import human_datetime, human_machine_label

ROOT = Path(__file__).resolve().parents[1]


def test_campaign_to_gallery_filter_uses_linked_creatives():
    sql, params = queries._gallery_sql(campaign_key="campaign:1")
    assert "pi_v2_campaign_creative_links" in sql
    assert "ccl.campaign_key=%s" in sql
    assert params[-1] == "campaign:1"


def test_campaign_to_landing_filter_uses_linked_landings():
    sql, params = queries._landing_pages_sql({"campaign_key": "campaign:1"})
    assert "pi_v2_campaign_landing_links" in sql
    assert "cl.campaign_key=%s" in sql
    assert params == ("campaign:1",)


def test_campaign_to_topics_filter_uses_linked_topics():
    sql, params = queries._topic_listing_sql({"campaign_key": "campaign:1"})
    assert "pi_v2_campaign_topic_links" in sql
    assert "ctl.campaign_key=%s" in sql
    assert params == ("campaign:1",)


def test_topic_to_gallery_filter_uses_linked_creatives():
    sql, params = queries._gallery_sql(topic_key="topic:1")
    assert "pi_v2_topic_creative_links" in sql
    assert "tcl.topic_key=%s" in sql
    assert params[-1] == "topic:1"


def test_topic_to_landing_filter_uses_linked_landings():
    sql, params = queries._landing_pages_sql({"topic_key": "topic:1"})
    assert "pi_v2_topic_landing_links" in sql
    assert "tl.topic_key=%s" in sql
    assert params == ("topic:1",)


def test_topic_to_campaigns_filter_uses_linked_campaigns():
    sql, params = queries._campaign_listing_sql({"topic_key": "topic:1"})
    assert "pi_v2_campaign_topic_links" in sql
    assert "ctl.topic_key=%s" in sql
    assert params == ("topic:1",)


def test_landing_to_gallery_filter_uses_landing_creatives():
    sql, params = queries._gallery_sql(landing_key="landing:1")
    assert "pi_v2_landing_creative_links" in sql
    assert "lcl.landing_key=%s" in sql
    assert params[-1] == "landing:1"


def test_landing_to_topics_filter_uses_landing_links():
    sql, params = queries._topic_listing_sql({"landing_key": "landing:1"})
    assert "pi_v2_topic_landing_links" in sql
    assert "tl_filter.landing_key=%s" in sql
    assert params == ("landing:1",)


def test_landing_to_campaigns_filter_uses_landing_links():
    sql, params = queries._campaign_listing_sql({"landing_key": "landing:1"})
    assert "pi_v2_campaign_landing_links" in sql
    assert "cl_filter.landing_key=%s" in sql
    assert params == ("landing:1",)


def test_advertiser_filters_are_exact_and_supported():
    campaign_sql, campaign_params = queries._campaign_listing_sql({"advertiser_id": "ADV1"})
    topic_sql, topic_params = queries._topic_listing_sql({"advertiser_id": "ADV1"})
    landing_sql, landing_params = queries._landing_pages_sql({"advertiser_id": "ADV1"})
    gallery_sql, gallery_params = queries._gallery_sql(advertiser_id="ADV1")
    assert "c.advertiser_id=%s" in campaign_sql and campaign_params == ("ADV1",)
    assert "t.advertiser_id=%s" in topic_sql and topic_params == ("ADV1",)
    assert "l.advertiser_id=%s" in landing_sql and landing_params == ("ADV1",)
    assert "a.advertiser_id=%s" in gallery_sql and gallery_params[-1] == "ADV1"


def test_campaign_topic_listing_templates_do_not_render_raw_timestamps():
    template = (ROOT / "app/operator_ui/templates/listing.html").read_text()
    assert "row.last_seen_at|human_datetime" in template
    assert "{{ row.last_seen_at }}" not in template


def test_human_readable_date_and_machine_labels_are_rendered():
    value = human_datetime(datetime(2026, 8, 7, 13, 9, tzinfo=timezone.utc))
    assert "7-Aug-2026" in value
    assert "T13:09" not in value
    assert human_machine_label("multi_creative_landing_family") == "Multi-creative"
    assert human_machine_label("landing_topic") == "Landing topic"


def test_gallery_filter_urls_preserve_relationship_filters_with_media_type():
    url = filter_url(
        "/evidence/gallery",
        {"type": "all", "q": "banner", "campaign_key": "campaign:1", "topic_key": "", "landing_key": "", "advertiser_id": ""},
        overrides={"type": "image"},
    )
    assert url.startswith("/evidence/gallery?")
    assert "type=image" in url
    assert "q=banner" in url
    assert "campaign_key=campaign%3A1" in url


def test_story_relationship_filters_use_canonical_links():
    story_sql, story_params = queries._story_listing_sql({"landing_key": "landing:1"})
    landing_sql, landing_params = queries._landing_pages_sql({"story_id": "1"})
    gallery_sql, gallery_params = queries._gallery_sql(story_id="1")
    campaign_sql, campaign_params = queries._campaign_listing_sql({"story_id": "1"})
    assert "pi_v2_landing_story_links" in story_sql and story_params == ("landing:1",)
    assert "pi_v2_landing_story_links" in landing_sql and landing_params == ("1",)
    assert "pi_v2_landing_story_links" in gallery_sql and gallery_params[-1] == "1"
    assert "pi_v2_campaign_story_links" in campaign_sql and campaign_params == ("1",)
