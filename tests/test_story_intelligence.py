from datetime import datetime, timezone
from pathlib import Path

from app.intelligence.story_engine import LocalStoryRecord, process_landing_rows_locally
from app.intelligence.story_fingerprint import build_story_fingerprint, canonicalize_url
from app.intelligence.story_generator import DeterministicStoryGenerator
from app.intelligence.story_matcher import NEW_STORY, SAME_STORY, StoryCandidate, StoryMatcher
from app.operator_ui import queries
from app.operator_ui.formatters import human_datetime

ROOT = Path(__file__).resolve().parents[1]


def landing_row(key: str, title: str = "Best Free Online Courses With Certificates", text: str | None = None):
    body = text or f"{title} Learn career skills with free certificates."
    return {
        "landing_key": key,
        "capture_status": "captured",
        "source_language": "en",
        "page_title": title,
        "h1": title,
        "meta_description": "Learn career skills with certificates.",
        "normalized_text": body,
        "content_fingerprint": "fp-" + title.casefold().replace(" ", "-"),
        "fetched_url": "https://example.com/story?utm_source=ads",
    }


class FailingGenerator:
    def __init__(self):
        self.calls = 0

    def generate(self, payload):
        self.calls += 1
        raise RuntimeError("generation unavailable")


def test_one_landing_creates_one_new_story():
    result = process_landing_rows_locally([landing_row("L1")])
    assert result.created == 1
    assert result.reused == 0
    assert result.links == {"L1": 1}


def test_rerunning_same_landing_does_not_create_another_story():
    first = process_landing_rows_locally([landing_row("L1")])
    second = process_landing_rows_locally([landing_row("L1")], existing_stories=first.stories)
    assert second.created == 0
    assert second.reused == 1
    assert len(second.stories) == 1


def test_second_matching_landing_maps_to_existing_story():
    first = process_landing_rows_locally([landing_row("L1")])
    second = process_landing_rows_locally([landing_row("L2")], existing_stories=first.stories)
    assert second.created == 0
    assert second.links["L2"] == first.stories[0].story_id


def test_one_story_can_link_multiple_landing_pages():
    first = process_landing_rows_locally([landing_row("L1")])
    second = process_landing_rows_locally([landing_row("L2")], existing_stories=first.stories)
    assert second.stories[0].landing_keys == {"L1", "L2"}


def test_same_story_does_not_invoke_generator():
    first = process_landing_rows_locally([landing_row("L1")])
    generator = DeterministicStoryGenerator()
    process_landing_rows_locally([landing_row("L2")], existing_stories=first.stories, generator=generator)
    assert generator.calls == []


def test_new_story_invokes_generator_boundary_once_when_configured():
    generator = DeterministicStoryGenerator()
    result = process_landing_rows_locally([landing_row("L1")], generator=generator)
    assert result.created == 1
    assert result.generator_calls == 1
    assert len(generator.calls) == 1


def test_generation_failure_preserves_story_and_mapping():
    generator = FailingGenerator()
    result = process_landing_rows_locally([landing_row("L1")], generator=generator)
    assert result.created == 1
    assert result.links == {"L1": 1}
    assert result.generation_failed == 1
    assert generator.calls == 1


def test_fingerprint_is_deterministic():
    left = build_story_fingerprint(landing_row("L1"))
    right = build_story_fingerprint(landing_row("L1"))
    assert left.fingerprint_hash == right.fingerprint_hash
    assert left.keyword_signature == right.keyword_signature


def test_tracking_query_parameters_do_not_change_story_identity():
    base = landing_row("L1")
    tracked = {**base, "fetched_url": "https://example.com/story?utm_source=x&gclid=123"}
    assert build_story_fingerprint(base).fingerprint_hash == build_story_fingerprint(tracked).fingerprint_hash
    assert canonicalize_url("https://example.com/story?utm_source=x&gclid=123") == "https://example.com/story"


def test_candidate_scoring_is_deterministic():
    matcher = StoryMatcher()
    fp = build_story_fingerprint(landing_row("L1"))
    candidate = StoryCandidate(1, "story:1", "Best Free Online Courses With Certificates", fp)
    assert matcher.score(fp, candidate) == matcher.score(fp, candidate)


def test_conservative_matcher_does_not_merge_different_stories():
    matcher = StoryMatcher()
    fp = build_story_fingerprint(landing_row("L1", "Best Free Online Courses With Certificates"))
    other = build_story_fingerprint(landing_row("L2", "Car Financing Guide for New Buyers"))
    result = matcher.match(fp, [StoryCandidate(2, "story:2", "Car Financing Guide for New Buyers", other)])
    assert result.decision == NEW_STORY


def test_story_matching_operates_without_openai():
    result = process_landing_rows_locally([landing_row("L1")], generator=None)
    assert result.created == 1
    assert result.generator_calls == 0


def test_media_enrichment_absence_does_not_block_story_detection():
    scanner = (ROOT / "app/scanner/service.py").read_text()
    assert "run_story_engine(scan_id, advertiser_id)" in scanner
    assert "Enrichment processor not configured; downstream intelligence can still run" in scanner


def test_video_intelligence_absence_does_not_block_story_detection():
    scanner = (ROOT / "app/scanner/service.py").read_text()
    assert scanner.index('"story_engine"') < scanner.index('"video_intelligence"')


def test_campaign_story_relationship_derives_through_canonical_links():
    engine = (ROOT / "app/intelligence/story_engine.py").read_text()
    assert "pi_v2_campaign_story_links" in engine
    assert "pi_v2_campaign_landing_links" in engine
    assert "pi_v2_landing_story_links" in engine
    assert "landing_story_overlap" in engine


def test_stories_page_relationship_filters_work():
    story_sql, story_params = queries._story_listing_sql({"campaign_key": "campaign:1"})
    landing_sql, landing_params = queries._landing_pages_sql({"story_id": "1"})
    gallery_sql, gallery_params = queries._gallery_sql(story_id="1")
    campaign_sql, campaign_params = queries._campaign_listing_sql({"story_id": "1"})
    assert "pi_v2_campaign_story_links" in story_sql and story_params == ("campaign:1",)
    assert "pi_v2_landing_story_links" in landing_sql and landing_params == ("1",)
    assert "pi_v2_landing_story_links" in gallery_sql and gallery_params[-1] == "1"
    assert "pi_v2_campaign_story_links" in campaign_sql and campaign_params == ("1",)


def test_story_timestamps_render_human_readable():
    template = (ROOT / "app/operator_ui/templates/listing.html").read_text()
    assert "row.last_seen_at|human_datetime" in template
    assert "Generation" in template
    assert "Publication" in template
    assert "Live URL" in template
    rendered = human_datetime(datetime(2026, 8, 7, 13, 9, tzinfo=timezone.utc))
    assert "7-Aug-2026" in rendered
    assert "T13:09" not in rendered
