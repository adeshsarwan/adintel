from __future__ import annotations

import json
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.intelligence import story_generation_service
from app.config import OPENAI_API_KEY_MESSAGE
from app.intelligence import story_generator as story_generator_module
from app.intelligence.story_generator import OpenAIStoryGenerator, StoryGenerationError, StoryGenerationOutput
from app.publishing.github_publisher import CommandResult, GitHubPublisher, GitPublishResult, GitPublisherError
from app.publishing import full_clean as full_clean_module
from app.publishing.publication_service import PublicationWorkflow, PublicUrlVerifier, VerificationResult, visible_live_url
from app.publishing.site_builder import RenderedSite, RenderedStory, VexulorSiteBuilder
from app.publishing.vexulor_renderer import canonical_story_url, render_homepage, render_story_page

ILLEGAL_CONTROL_CHARS = "\x00\x01\x08\x0b\x0c\x0e\x1f\x7f\x85"


def story_fixture(**overrides):
    story = {
        "id": 7,
        "story_key": "story:internal-secret",
        "canonical_headline": "How to Choose a Remote Nursing Program",
        "slug": "remote-nursing-program-guide-a1b2c3d4",
        "source_language": "en",
        "summary": "A concise guide to comparing remote nursing programs.",
        "body": "Remote nursing programs vary by accreditation.\n\nCompare costs, schedules, and placement support.",
        "seo_title": "How to Choose a Remote Nursing Program",
        "seo_description": "Compare remote nursing programs by accreditation, cost, schedule, and support.",
        "tags": ["education"],
        "status": "draft",
        "generation_status": "generated",
        "last_seen_at": datetime(2026, 8, 7, 10, 30, tzinfo=timezone.utc),
        "advertiser_id": "advertiser-should-not-render",
    }
    story.update(overrides)
    return story


def has_illegal_control_chars(value):
    if isinstance(value, str):
        return any(char in value for char in ILLEGAL_CONTROL_CHARS)
    if isinstance(value, list):
        return any(has_illegal_control_chars(item) for item in value)
    if isinstance(value, dict):
        return any(has_illegal_control_chars(key) or has_illegal_control_chars(item) for key, item in value.items())
    return False


def structured_story_fixture(**overrides):
    story = story_fixture(
        generated_content={
            "headline": "How to Choose a Remote Nursing Program",
            "slug": "remote-nursing-program-guide-a1b2c3d4",
            "deck": "A practical guide to comparing remote nursing programs before you enroll.",
            "brief": {
                "intro": [
                    "Remote nursing programs can be convenient, but the useful differences are in accreditation, placement support, and total cost.",
                    "A short review can help students separate flexible programs from weak fits.",
                ],
                "key_takeaways": [
                    "Confirm accreditation before comparing tuition.",
                    "Ask how clinical placement support works.",
                    "Compare total fees, not only headline tuition.",
                ],
            },
            "article": {
                "introduction": [
                    "Choosing a remote nursing program starts with verifying whether the program can actually support the career outcome you want."
                ],
                "sections": [
                    {
                        "heading": "Start with accreditation",
                        "body": [
                            "Accreditation affects licensing eligibility, transfer options, and whether employers will recognize the program."
                        ],
                    },
                    {
                        "heading": "Compare placement support",
                        "body": [
                            "Clinical placement details matter because remote coursework still depends on real local practice requirements."
                        ],
                    },
                    {
                        "heading": "Review total costs",
                        "body": [
                            "Students should compare fees, materials, travel, and any repeated assessment costs alongside tuition."
                        ],
                    },
                ],
                "conclusion": ["The strongest option is usually the one that makes accreditation, placement, and total cost easy to verify."],
            },
            "faq": [
                {"question": "Can nursing programs be fully remote?", "answer": "Coursework may be remote, but clinical requirements are usually in person."}
            ],
            "pros": ["Flexible coursework", "Easier schedule planning"],
            "cons": ["Clinical placement can still be local", "Costs vary by program"],
            "external_resources": [
                {
                    "label": "Program information",
                    "url": "https://example.com/remote-nursing",
                    "context": "Captured source page used for this guide.",
                }
            ],
            "tags": ["education", "nursing"],
            "image_prompts": ["Editorial desk with nursing textbooks"],
            "social_snippets": ["Compare remote nursing programs with confidence."],
        }
    )
    story.update(overrides)
    return story


class FakeOpenAIResponse:
    status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "choices": [
                {
                    "message": {
                        "content": """{
                          "headline": "Remote Nursing Program Guide",
                          "slug": "remote-nursing-program-guide",
                          "deck": "Compare remote nursing options before enrolling.",
                          "summary": "Compare remote nursing options.",
                          "brief": {
                            "intro": ["Start with accreditation before comparing program promises."],
                            "key_takeaways": ["Accreditation matters.", "Placement support matters."]
                          },
                          "article": {
                            "introduction": ["Start with accreditation."],
                            "sections": [
                              {"heading": "Compare placement support", "body": ["Then compare costs and clinical placement support."]}
                            ],
                            "conclusion": ["Choose the program with the clearest requirements."]
                          },
                          "faq": [{"question": "Can programs be remote?", "answer": "Some coursework can be remote."}],
                          "pros": ["Flexible study"],
                          "cons": ["Clinical work may be in person"],
                          "external_resources": [{"label": "Source", "url": "https://example.com/remote-nursing"}],
                          "body": "Start with accreditation. Then compare costs and clinical placement support.",
                          "seo_title": "Remote Nursing Program Guide",
                          "seo_description": "Learn how to compare remote nursing programs.",
                          "tags": ["education", "nursing"],
                          "image_prompts": ["Editorial desk with nursing textbooks"],
                          "social_snippets": ["Compare remote nursing programs with confidence."]
                        }"""
                    }
                }
            ]
        }


class FakeOpenAIClient:
    def __init__(self):
        self.requests = []

    def post(self, url, *, headers, json):
        self.requests.append({"url": url, "headers": headers, "json": json})
        return FakeOpenAIResponse()


def test_openai_story_generator_parses_structured_json_without_live_api():
    client = FakeOpenAIClient()
    generator = OpenAIStoryGenerator(api_key="test-key", model="test-model", client=client)

    source = {
        "landing_key": "L1",
        "page_title": "Remote Nursing Program Guide",
        "h1": "Remote Nursing Program Guide",
        "meta_description": "Compare remote nursing options.",
        "normalized_text": "Compare remote nursing programs.",
        "fetched_url": "https://example.com/remote-nursing",
        "source_language": "en",
    }
    output = generator.generate(
        story_generation_service.generation_input_from_row(
            source,
            story_generation_service.build_story_fingerprint(source),
        )
    )

    assert output.headline == "Remote Nursing Program Guide"
    assert output.slug == "remote-nursing-program-guide"
    assert output.deck == "Compare remote nursing options before enrolling."
    assert output.article["sections"][0]["heading"] == "Compare placement support"
    assert output.external_resources == [{"label": "Source", "url": "https://example.com/remote-nursing"}]
    assert output.tags == ["education", "nursing"]
    assert output.generation_version == "openai:test-model:vexulor-story-v2"
    assert client.requests[0]["headers"]["Authorization"] == "Bearer test-key"
    request_payload = json.loads(client.requests[0]["json"]["messages"][1]["content"])
    assert request_payload["allowed_external_resources"][0]["url"] == "https://example.com/remote-nursing"


class InventedUrlResponse(FakeOpenAIResponse):
    def json(self):
        data = super().json()
        content = json.loads(data["choices"][0]["message"]["content"])
        content["external_resources"] = [
            {"label": "Allowed", "url": "https://example.com/remote-nursing"},
            {"label": "Invented", "url": "https://invented.example/not-evidence"},
        ]
        data["choices"][0]["message"]["content"] = json.dumps(content)
        return data


class InventedUrlClient(FakeOpenAIClient):
    def post(self, url, *, headers, json):
        self.requests.append({"url": url, "headers": headers, "json": json})
        return InventedUrlResponse()


def test_openai_story_generator_rejects_invented_external_urls():
    client = InventedUrlClient()
    generator = OpenAIStoryGenerator(api_key="test-key", model="test-model", client=client)
    source = {
        "landing_key": "L1",
        "page_title": "Remote Nursing Program Guide",
        "h1": "Remote Nursing Program Guide",
        "meta_description": "Compare remote nursing options.",
        "normalized_text": "Compare remote nursing programs.",
        "fetched_url": "https://example.com/remote-nursing",
        "source_language": "en",
    }

    output = generator.generate(
        story_generation_service.generation_input_from_row(source, story_generation_service.build_story_fingerprint(source))
    )

    assert output.external_resources == [{"label": "Allowed", "url": "https://example.com/remote-nursing"}]


def test_structured_content_removes_jsonb_illegal_control_characters():
    output = StoryGenerationOutput(
        headline="Head\x00line\x01\tkeeps-tab",
        slug="slug",
        summary="Summary\x08 keeps\nnewline",
        body="Body\x0b keeps\rcarriage return",
        deck="Deck\x0c",
        brief={
            "intro": ["Intro\x00 text", "Tabbed\tline"],
            "bad\x00key": "bad\x1fvalue",
            "key_takeaways": ["Takeaway\x7f", "Return\rline"],
        },
        article={
            "introduction": ["Intro\x85 paragraph"],
            "sections": [{"heading": "Heading\x00", "body": ["Body\x01 text"]}],
            "conclusion": ["Conclusion\nline"],
        },
        faq=[{"question": "Question\x08?", "answer": "Answer\x0b."}],
        pros=["Pro\x0c"],
        cons=["Con\x0e"],
        external_resources=[{"label": "Label\x1f", "url": "https://example.com/source", "context": "Context\x7f"}],
        seo_title="SEO\x00",
        seo_description="Description\x01",
        tags=["tag\x08"],
        image_prompts=["image\x0b"],
        social_snippets=["social\x85"],
    )

    sanitized = output.sanitized()
    content = sanitized.structured_content()
    serialized = json.dumps(content)

    assert not has_illegal_control_chars(sanitized.summary)
    assert not has_illegal_control_chars(sanitized.body)
    assert not has_illegal_control_chars(content)
    assert "\\u0000" not in serialized
    assert "\\u0001" not in serialized
    assert "\\u007f" not in serialized
    assert "\\u0085" not in serialized
    assert "keeps-tab" in content["headline"]
    assert "\t" in content["headline"]
    assert "\n" in sanitized.summary
    assert "\r" in sanitized.body
    assert "\r" in content["brief"]["key_takeaways"][1]


def test_missing_openai_key_uses_friendly_message(monkeypatch):
    monkeypatch.setattr(story_generator_module, "env", lambda name, default=None: default)
    monkeypatch.setattr(story_generator_module, "openai_api_key_configured", lambda: False)

    with pytest.raises(StoryGenerationError, match="OPENAI_API_KEY is not configured"):
        OpenAIStoryGenerator()

    try:
        OpenAIStoryGenerator()
    except StoryGenerationError as exc:
        assert str(exc) == OPENAI_API_KEY_MESSAGE


def test_env_template_and_gitignore_are_safe():
    root = Path(__file__).resolve().parents[1]
    env_example = (root / ".env.example").read_text()
    gitignore = (root / ".gitignore").read_text()

    assert "OPENAI_API_KEY=" in env_example
    assert "DATABASE_URL=" in env_example
    assert "VEXULOR_BASE_URL=https://vexulor.site" in env_example
    assert "ADINTEL_ADMIN_EMAIL=adesh@thebesads.com" in env_example
    assert "ADINTEL_ADMIN_PASSWORD_HASH=" in env_example
    assert "ADINTEL_SESSION_SECRET=" in env_example
    assert ".env" in gitignore.splitlines()


def test_generate_story_ids_without_openai_key_leaves_stories_pending(monkeypatch):
    monkeypatch.setattr(story_generation_service, "openai_api_key_configured", lambda: False)

    result = story_generation_service.generate_story_ids([7, 8], require_api_key=False)

    assert result["total"] == 2
    assert result["pending"] == 2
    assert result["warnings"] == 2
    assert result["stories"] == [
        {"story_id": 7, "status": "pending", "reason": "OPENAI_API_KEY is not configured"},
        {"story_id": 8, "status": "pending", "reason": "OPENAI_API_KEY is not configured"},
    ]


def test_generate_story_ids_continues_after_single_story_failure(monkeypatch):
    def fake_generate_story(story_id, *, generator):
        if story_id == 7:
            raise StoryGenerationError("source unavailable")
        return {"story_id": story_id, "status": "generated", "slug": f"story-{story_id}"}

    monkeypatch.setattr(story_generation_service, "generate_story", fake_generate_story)

    result = story_generation_service.generate_story_ids([7, 8], generator=object())

    assert result["generated"] == 1
    assert result["failed"] == 1
    assert result["stories"][0] == {"story_id": 7, "status": "generation_failed", "error": "source unavailable"}
    assert result["stories"][1] == {"story_id": 8, "status": "generated", "slug": "story-8"}


class FakeGenerationCursor:
    def __init__(self, state):
        self.state = state
        self.last = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, params=()):
        if "SELECT * FROM pi_v2_stories" in sql:
            self.last = dict(self.state["story"])
        elif "FROM pi_v2_landing_story_links" in sql:
            self.last = [dict(source) for source in self.state["sources"]]
        elif "generation_status='generating'" in sql:
            self.state["story"]["generation_status"] = "generating"
            self.last = None
        elif "generation_status='generated'" in sql:
            (
                headline,
                slug,
                summary,
                body,
                seo_title,
                seo_description,
                tags,
                image_prompts,
                social_snippets,
                generated_content,
                version,
                _story_id,
            ) = params
            self.state["raw_generated_content_json"] = generated_content
            self.state["story"].update(
                {
                    "canonical_headline": headline,
                    "slug": slug,
                    "summary": summary,
                    "body": body,
                    "seo_title": seo_title,
                    "seo_description": seo_description,
                    "tags": tags,
                    "image_prompts": image_prompts,
                    "social_snippets": social_snippets,
                    "generated_content": json.loads(generated_content),
                    "generation_status": "generated",
                    "generation_version": version,
                    "generation_error": None,
                }
            )
            self.last = None
        elif "generation_status='generation_failed'" in sql:
            self.state["story"]["generation_status"] = "generation_failed"
            self.state["story"]["generation_error"] = params[0]
            self.last = None
        else:
            raise AssertionError(sql)
        return self

    def fetchone(self):
        return self.last

    def fetchall(self):
        return self.last or []


class FakeGenerationConnection:
    def __init__(self, state):
        self.state = state
        self.commits = 0

    def cursor(self):
        return FakeGenerationCursor(self.state)

    def commit(self):
        self.commits += 1


class StaticGenerator:
    def __init__(self, *, fail=False):
        self.fail = fail

    def generate(self, _payload):
        if self.fail:
            raise RuntimeError("generation unavailable")
        return StoryGenerationOutput(
            headline="Generated Headline",
            slug="generated-headline",
            summary="Generated summary",
            body="Generated body",
            deck="Generated deck",
            brief={"intro": ["Generated brief paragraph"], "key_takeaways": ["Generated takeaway"]},
            article={
                "introduction": ["Generated article introduction"],
                "sections": [{"heading": "Generated section", "body": ["Generated section body"]}],
                "conclusion": ["Generated conclusion"],
            },
            faq=[{"question": "Generated question?", "answer": "Generated answer."}],
            pros=["Generated pro"],
            cons=["Generated con"],
            external_resources=[{"label": "Source", "url": "https://example.com/source"}],
            seo_title="Generated SEO",
            seo_description="Generated description",
            tags=["tag"],
            image_prompts=["image"],
            social_snippets=["social"],
            generation_version="fake-v1",
        )


class ControlCharacterGenerator(StaticGenerator):
    def generate(self, _payload):
        return StoryGenerationOutput(
            headline="Generated\x00 Headline",
            slug="generated-headline",
            summary="Generated\x01 summary with\tallowed tab",
            body="Generated body with\nallowed newline",
            deck="Generated\x08 deck",
            brief={"intro": ["Brief\x0b paragraph"], "key_takeaways": ["Takeaway\x0c", "Return\rkept"]},
            article={
                "introduction": ["Article\x0e introduction"],
                "sections": [{"heading": "Section\x1f heading", "body": ["Section\x7f body"]}],
                "conclusion": ["Conclusion\x85 text"],
            },
            faq=[{"question": "Question\x00?", "answer": "Answer\x01."}],
            pros=["Pro\x08"],
            cons=["Con\x0b"],
            external_resources=[{"label": "Source\x0c", "url": "https://example.com/source", "context": "Context\x1f"}],
            seo_title="SEO\x7f",
            seo_description="Description\x85",
            tags=["tag\x00"],
            image_prompts=["image\x01"],
            social_snippets=["social\x08"],
            generation_version="fake-v1",
        )


def generation_state():
    return {
        "story": story_fixture(generation_status="pending", body=None),
        "sources": [
            {
            "landing_key": "L1",
            "capture_status": "captured",
            "page_title": "Source title",
            "h1": "Source title",
            "meta_description": "Source summary",
            "normalized_text": "Source body with useful words.",
            "fetched_url": "https://example.com/source",
            "source_language": "en",
            "final_url": "https://example.com/source",
            "original_url": "https://example.com/source",
            "domain": "example.com",
            "path": "/source",
            "scan_run_id": 1,
            "scanned_at": datetime(2026, 8, 7, tzinfo=timezone.utc),
            },
            {
                "landing_key": "L2",
                "capture_status": "captured",
                "page_title": "Second source",
                "h1": "Second source",
                "meta_description": "Second summary",
                "normalized_text": "Second source body.",
                "fetched_url": "https://example.com/second",
                "source_language": "en",
                "final_url": "https://example.com/second",
                "original_url": "https://example.com/second",
                "domain": "example.com",
                "path": "/second",
                "scan_run_id": 1,
                "scanned_at": datetime(2026, 8, 7, tzinfo=timezone.utc),
            },
        ],
    }


def test_generate_story_writes_structured_story_content(monkeypatch):
    state = generation_state()

    @contextmanager
    def fake_connect():
        yield FakeGenerationConnection(state)

    monkeypatch.setattr(story_generation_service, "connect", fake_connect)

    result = story_generation_service.generate_story(7, generator=StaticGenerator())

    assert result["status"] == "generated"
    assert state["story"]["generation_status"] == "generated"
    assert state["story"]["canonical_headline"] == "Generated Headline"
    assert state["story"]["body"] == "Generated body"
    assert state["story"]["generated_content"]["article"]["sections"][0]["heading"] == "Generated section"
    assert state["story"]["generated_content"]["external_resources"][0]["url"] == "https://example.com/source"
    assert state["story"]["slug"] == "remote-nursing-program-guide-a1b2c3d4"


def test_generate_story_serializes_control_character_free_structured_content(monkeypatch):
    state = generation_state()

    @contextmanager
    def fake_connect():
        yield FakeGenerationConnection(state)

    monkeypatch.setattr(story_generation_service, "connect", fake_connect)

    result = story_generation_service.generate_story(7, generator=ControlCharacterGenerator())

    assert result["status"] == "generated"
    assert not has_illegal_control_chars(state["story"]["canonical_headline"])
    assert not has_illegal_control_chars(state["story"]["summary"])
    assert not has_illegal_control_chars(state["story"]["body"])
    assert not has_illegal_control_chars(state["story"]["generated_content"])
    assert "\\u0000" not in state["raw_generated_content_json"]
    assert "\\u0001" not in state["raw_generated_content_json"]
    assert "\\u007f" not in state["raw_generated_content_json"]
    assert "\\u0085" not in state["raw_generated_content_json"]
    assert "\t" in state["story"]["summary"]
    assert "\n" in state["story"]["body"]
    assert "\r" in state["story"]["generated_content"]["brief"]["key_takeaways"][1]


def test_failed_generation_preserves_story(monkeypatch):
    state = generation_state()
    original_slug = state["story"]["slug"]

    @contextmanager
    def fake_connect():
        yield FakeGenerationConnection(state)

    monkeypatch.setattr(story_generation_service, "connect", fake_connect)

    result = story_generation_service.generate_story(7, generator=StaticGenerator(fail=True))

    assert result["status"] == "generation_failed"
    assert state["story"]["generation_status"] == "generation_failed"
    assert state["story"]["slug"] == original_slug
    assert state["story"]["body"] is None


def test_renderer_creates_story_page_and_homepage_without_internal_data():
    story = story_fixture()
    story_html = render_story_page(story)
    homepage_html = render_homepage([story])

    assert '<link rel="canonical" href="https://vexulor.site/stories/remote-nursing-program-guide-a1b2c3d4/">' in story_html
    assert 'data-story-slug="remote-nursing-program-guide-a1b2c3d4"' in story_html
    assert "How to Choose a Remote Nursing Program" in story_html
    assert "story:internal-secret" not in story_html
    assert "advertiser-should-not-render" not in story_html
    assert "/stories/remote-nursing-program-guide-a1b2c3d4/" in homepage_html
    assert "Latest Stories" in homepage_html


def test_renderer_outputs_staged_story_article_and_ad_contract():
    story = structured_story_fixture()
    story_html = render_story_page(story)

    assert 'data-story-state="pre-content"' in story_html
    assert 'data-story-state="brief"' in story_html
    assert 'data-story-state="full"' in story_html
    assert "Continue to unlock this guide." in story_html
    assert "Story Brief" in story_html
    assert "Choosing a remote nursing program starts" in story_html
    assert "Start with accreditation" in story_html
    assert 'href="#section-1-start-with-accreditation"' in story_html
    assert '<details class="mobile-toc">' in story_html
    assert story_html.count("REWARDED AD PLACEHOLDER") == 2
    for slot, ad_format in [
        ("rewarded-unlock", "rewarded"),
        ("top-brief", "display"),
        ("rewarded-brief", "rewarded"),
        ("top-article", "display"),
        ("in-article", "display"),
        ("mid-article", "display"),
        ("bottom-article", "display"),
        ("anchor-article", "anchor"),
    ]:
        assert f'data-ad-slot="{slot}"' in story_html
        assert f'data-ad-format="{ad_format}"' in story_html


def test_renderer_keeps_full_article_in_initial_html_for_seo():
    story_html = render_story_page(structured_story_fixture())

    article_index = story_html.index("Choosing a remote nursing program starts")
    script_index = story_html.index("<script>")
    assert article_index < script_index
    assert "Clinical placement details matter" in story_html


def test_renderer_external_resources_require_valid_urls_and_render_cleanly_when_missing():
    story = structured_story_fixture()
    story["generated_content"]["external_resources"] = [
        {"label": "Bad", "url": "not-a-url"},
        {"label": "Also bad", "url": "ftp://example.com/file"},
    ]

    story_html = render_story_page(story)

    assert "External Resources" not in story_html
    assert "not-a-url" not in story_html


def test_site_builder_related_stories_are_published_local_matches(tmp_path):
    current = structured_story_fixture(id=7, status="draft")
    published = structured_story_fixture(
        id=8,
        story_key="story:published",
        slug="published-nursing-guide",
        canonical_headline="Published Nursing Guide",
        status="published",
        tags=["education", "nursing"],
    )
    unpublished = structured_story_fixture(
        id=9,
        story_key="story:unpublished",
        slug="unpublished-nursing-guide",
        canonical_headline="Unpublished Nursing Guide",
        status="draft",
        tags=["education", "nursing"],
    )
    published["generated_content"]["headline"] = "Published Nursing Guide"
    unpublished["generated_content"]["headline"] = "Unpublished Nursing Guide"

    VexulorSiteBuilder(tmp_path, base_url="https://vexulor.site").render_batch(
        [current],
        [current, unpublished, published],
    )
    story_html = (tmp_path / "dist" / "stories" / current["slug"] / "index.html").read_text()

    assert "/stories/published-nursing-guide/" in story_html
    assert "Published Nursing Guide" in story_html
    assert "unpublished-nursing-guide" not in story_html
    assert "Unpublished Nursing Guide" not in story_html


def test_site_builder_writes_story_homepage_and_css(tmp_path):
    story = story_fixture()
    result = VexulorSiteBuilder(tmp_path, base_url="https://vexulor.site").render_story(story, [story])

    assert result.story_path.exists()
    assert result.homepage_path.exists()
    assert result.css_path.exists()
    assert result.rendered_content_hash


def test_site_builder_writes_paginated_newspaper_index_and_removes_stale_pages(tmp_path):
    stories = [
        story_fixture(
            id=index,
            story_key=f"story:{index}",
            slug=f"story-{index}",
            canonical_headline=f"Story {index}",
            last_seen_at=datetime(2026, 8, 7, 12, 0, tzinfo=timezone.utc),
        )
        for index in range(1, 27)
    ]
    stale = tmp_path / "dist" / "page" / "3"
    stale.mkdir(parents=True)
    (stale / "index.html").write_text("stale", encoding="utf-8")

    site = VexulorSiteBuilder(tmp_path, base_url="https://vexulor.site").render_batch(stories, stories)
    index_html = (tmp_path / "dist" / "index.html").read_text()
    page_2_html = (tmp_path / "dist" / "page" / "2" / "index.html").read_text()
    first_story_html = (tmp_path / "dist" / "stories" / "story-1" / "index.html").read_text()

    assert len(site.index_paths) == 2
    assert index_html.count('class="story-row"') == 25
    assert "/stories/story-25/" in index_html
    assert "/stories/story-26/" not in index_html
    assert "/stories/story-26/" in page_2_html
    assert 'href="/"' in first_story_html
    assert not stale.exists()


def test_same_story_uses_same_canonical_url():
    first = canonical_story_url("https://vexulor.site", "remote-nursing-program-guide-a1b2c3d4")
    second = canonical_story_url("https://vexulor.site/", "remote-nursing-program-guide-a1b2c3d4")
    assert first == second == "https://vexulor.site/stories/remote-nursing-program-guide-a1b2c3d4/"


def test_github_publisher_unchanged_skips_commit_and_push(tmp_path):
    calls = []

    def runner(args, *, cwd):
        calls.append(args)
        if args == ["status", "--porcelain"]:
            return CommandResult(0, "")
        if args == ["diff", "--cached", "--quiet"]:
            return CommandResult(0, "")
        if args == ["rev-parse", "HEAD"]:
            return CommandResult(0, "abc123\n")
        return CommandResult(0, "")

    publisher = GitHubPublisher(tmp_path, runner=runner)
    publisher.prepare()
    result = publisher.commit_dist_and_push("publish(story): story x")

    assert result.changed is False
    assert result.pushed is False
    assert result.commit_sha == "abc123"
    assert ["commit", "-m", "publish(story): story x"] not in calls
    assert ["push", "origin", "main"] not in calls


def test_purge_vexulor_public_output_cleans_and_pushes_only_dist(tmp_path):
    repo = make_fake_vexulor_repo(tmp_path)
    verifier = FakePurgeVerifier()

    result = full_clean_module.purge_vexulor_public_output(
        site_repo=repo,
        base_url="https://vexulor.site",
        known_story_urls=["https://vexulor.site/stories/old-story/"],
        verifier=verifier,
    )

    assert result["git_changed"] is True
    assert result["git_pushed"] is True
    assert result["verification"]["ok"] is True
    assert verifier.calls == [("https://vexulor.site", ["https://vexulor.site/stories/old-story/"])]
    assert not (repo / "dist" / "stories").exists()
    assert not (repo / "dist" / "page").exists()
    assert (repo / "dist" / "assets" / "site.css").read_text() == "keep me\n"
    index_html = (repo / "dist" / "index.html").read_text()
    assert "No stories have been published yet." in index_html
    assert 'class="story-row"' not in index_html
    assert (repo / "package.json").read_text() == '{"name":"fake-vexulor"}\n'
    assert (repo / "wrangler.toml").read_text() == "name = \"fake\"\n"

    changed_paths = set(_git(repo, ["show", "--name-only", "--format=", "HEAD"]).splitlines())
    assert changed_paths
    assert all(path.startswith("dist/") for path in changed_paths)
    assert "dist/assets/site.css" not in changed_paths
    assert "package.json" not in changed_paths
    assert "wrangler.toml" not in changed_paths
    assert _git(repo, ["status", "--porcelain"]) == ""


def test_purge_vexulor_public_output_aborts_on_unrelated_dirty_changes(tmp_path):
    repo = make_fake_vexulor_repo(tmp_path)
    (repo / "package.json").write_text('{"name":"dirty"}\n', encoding="utf-8")
    verifier = FakePurgeVerifier()

    with pytest.raises(GitPublisherError, match="uncommitted changes"):
        full_clean_module.purge_vexulor_public_output(
            site_repo=repo,
            base_url="https://vexulor.site",
            known_story_urls=["https://vexulor.site/stories/old-story/"],
            verifier=verifier,
        )

    assert verifier.calls == []
    assert (repo / "dist" / "stories" / "old-story" / "index.html").exists()
    assert "Old story" in (repo / "dist" / "index.html").read_text()


def make_fake_vexulor_repo(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    repo = tmp_path / "site"
    _run(["git", "init", "--bare", str(origin)], cwd=tmp_path)
    _run(["git", "init", str(repo)], cwd=tmp_path)
    _run(["git", "checkout", "-b", "main"], cwd=repo)
    _run(["git", "config", "user.email", "test@example.com"], cwd=repo)
    _run(["git", "config", "user.name", "Test User"], cwd=repo)

    (repo / "dist" / "stories" / "old-story").mkdir(parents=True)
    (repo / "dist" / "page" / "2").mkdir(parents=True)
    (repo / "dist" / "assets").mkdir(parents=True)
    (repo / "dist" / "stories" / "old-story" / "index.html").write_text("<article>Old story</article>\n", encoding="utf-8")
    (repo / "dist" / "page" / "2" / "index.html").write_text("<article>Page 2</article>\n", encoding="utf-8")
    (repo / "dist" / "assets" / "site.css").write_text("keep me\n", encoding="utf-8")
    (repo / "dist" / "index.html").write_text("<a href=\"/stories/old-story/\">Old story</a>\n", encoding="utf-8")
    (repo / "package.json").write_text('{"name":"fake-vexulor"}\n', encoding="utf-8")
    (repo / "wrangler.toml").write_text('name = "fake"\n', encoding="utf-8")

    _run(["git", "add", "."], cwd=repo)
    _run(["git", "commit", "-m", "initial"], cwd=repo)
    _run(["git", "remote", "add", "origin", str(origin)], cwd=repo)
    _run(["git", "push", "-u", "origin", "main"], cwd=repo)
    return repo


def _git(repo: Path, args: list[str]) -> str:
    return _run(["git", *args], cwd=repo).stdout.strip()


def _run(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr or result.stdout
    return result


class FakePurgeVerifier:
    def __init__(self):
        self.calls = []

    def verify_empty_site(self, base_url, story_urls):
        self.calls.append((base_url, story_urls))
        return {
            "ok": True,
            "homepage": {"ok": True, "status_code": 200},
            "story_urls_checked": len(story_urls),
            "story_urls_gone": len(story_urls),
            "story_urls_failed": [],
        }


class FakeStore:
    def __init__(self, stories=None):
        story_rows = stories or [story_fixture()]
        self.stories = {int(story["id"]): dict(story) for story in story_rows}
        self.story = self.stories[int(story_rows[0]["id"])]
        self.publications = {
            story_id: {
                "id": 100 + story_id,
                "story_id": story_id,
                "slug": story["slug"],
                "canonical_url": "",
                "status": "pending",
                "verification_status": "pending",
            }
            for story_id, story in self.stories.items()
        }
        self.publication = self.publications[self.story["id"]]
        self.transitions = []

    def get_story(self, story_id):
        story = self.stories.get(story_id)
        return dict(story) if story else None

    def get_stories(self, story_ids):
        return [dict(self.stories[story_id]) for story_id in story_ids if story_id in self.stories]

    def publishable_story_ids(self, *, limit=None):
        story_ids = list(self.stories)
        return story_ids[:limit] if limit is not None else story_ids

    def homepage_stories(self, *, candidate_story_ids=None):
        return [dict(story) for story in self.stories.values()]

    def ensure_publication(self, story, canonical_url):
        publication = self.publications[int(story["id"])]
        publication.update({"canonical_url": canonical_url, "slug": story["slug"]})
        return dict(publication)

    def mark_rendered(self, publication_id, rendered_content_hash):
        self.transitions.append(("rendered", rendered_content_hash))
        publication = self._publication_by_id(publication_id)
        publication.update({"status": "rendered", "rendered_content_hash": rendered_content_hash})

    def mark_deploying(self, publication_id, git_commit_sha):
        self.transitions.append(("deploying", git_commit_sha))
        publication = self._publication_by_id(publication_id)
        publication.update({"status": "deploying", "git_commit_sha": git_commit_sha})

    def mark_published(self, publication_id, story_id):
        self.transitions.append(("published", story_id))
        publication = self._publication_by_id(publication_id)
        publication.update({"status": "published", "verification_status": "verified"})
        self.stories[story_id]["status"] = "published"

    def mark_failed(self, publication_id, error, *, verification_failed=False):
        self.transitions.append(("failed", error, verification_failed))
        publication = self._publication_by_id(publication_id)
        publication.update(
            {
                "status": "failed",
                "verification_status": "failed" if verification_failed else "pending",
                "error_message": error,
            }
        )

    def _publication_by_id(self, publication_id):
        for publication in self.publications.values():
            if publication["id"] == publication_id:
                return publication
        raise AssertionError(f"publication {publication_id} not found")


class FakeBuilder:
    def __init__(self, tmp_path):
        self.tmp_path = Path(tmp_path)

    def render_story(self, story, homepage_stories):
        return self.render_batch([story], homepage_stories).stories[story["id"]]

    def render_batch(self, stories, homepage_stories):
        rendered = {}
        for story in stories:
            rendered[int(story["id"])] = RenderedStory(
                slug=story["slug"],
                canonical_url=f"https://vexulor.site/stories/{story['slug']}/",
                story_path=self.tmp_path / f"{story['slug']}.html",
                homepage_path=self.tmp_path / "index.html",
                css_path=self.tmp_path / "site.css",
                rendered_content_hash=f"hash{story['id']}",
            )
        return RenderedSite(stories=rendered, index_paths=[self.tmp_path / "index.html"], css_path=self.tmp_path / "site.css")

    def render_story_old(self, story, homepage_stories):
        return RenderedStory(
            slug=story["slug"],
            canonical_url=f"https://vexulor.site/stories/{story['slug']}/",
            story_path=self.tmp_path / "story.html",
            homepage_path=self.tmp_path / "index.html",
            css_path=self.tmp_path / "site.css",
            rendered_content_hash="hash123",
        )


class FakePublisher:
    def __init__(self, *, changed=True, fail=False):
        self.changed = changed
        self.fail = fail
        self.prepared = False
        self.messages = []

    def prepare(self):
        self.prepared = True

    def commit_dist_and_push(self, message):
        self.messages.append(message)
        if self.fail:
            raise GitPublisherError("push failed")
        return GitPublishResult(changed=self.changed, pushed=self.changed, commit_sha="sha123")


class FakeVerifier:
    def __init__(self, success=True):
        self.success = success

    def verify(self, url, *, headline, slug):
        if self.success:
            return VerificationResult(True, status_code=200)
        return VerificationResult(False, status_code=404, error="not deployed")


class StaticVerifierResponse:
    status_code = 200

    def __init__(self, text):
        self.text = text


class StaticVerifierClient:
    def __init__(self, text):
        self.text = text
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        return StaticVerifierResponse(self.text)


def test_public_url_verifier_accepts_html_escaped_headline():
    client = StaticVerifierClient(
        '<main data-story-slug="story-slug"><h1>Unlock Your Marketing Potential with CIM&#x27;s Course</h1></main>'
    )
    verifier = PublicUrlVerifier(attempts=1, client=client, sleeper=lambda _seconds: None)

    result = verifier.verify(
        "https://vexulor.site/stories/story-slug/",
        headline="Unlock Your Marketing Potential with CIM's Course",
        slug="story-slug",
    )

    assert result.success is True
    assert client.urls == ["https://vexulor.site/stories/story-slug/"]


def workflow(tmp_path, *, store=None, publisher=None, verifier=None):
    return PublicationWorkflow(
        store=store or FakeStore(),
        builder=FakeBuilder(tmp_path),
        publisher=publisher or FakePublisher(),
        verifier=verifier or FakeVerifier(),
        base_url="https://vexulor.site",
    )


def test_publication_workflow_sets_deploying_then_published(tmp_path):
    store = FakeStore()
    result = workflow(tmp_path, store=store).publish_story(store.story["id"])

    assert result.status == "published"
    assert ("deploying", "sha123") in store.transitions
    assert store.transitions[-1] == ("published", store.story["id"])
    assert store.story["status"] == "published"


def test_repeat_publish_unchanged_makes_no_new_commit_but_can_verify(tmp_path):
    store = FakeStore()
    publisher = FakePublisher(changed=False)
    result = workflow(tmp_path, store=store, publisher=publisher).publish_story(store.story["id"])

    assert result.status == "published"
    assert result.changed is False
    assert publisher.messages == ["publish(story): story:internal-secret remote-nursing-program-guide-a1b2c3d4"]


def test_publish_story_ids_batches_multiple_stories_into_one_commit(tmp_path):
    stories = [
        story_fixture(id=7, story_key="story:7", slug="story-7", canonical_headline="Story 7"),
        story_fixture(id=8, story_key="story:8", slug="story-8", canonical_headline="Story 8"),
    ]
    store = FakeStore(stories)
    publisher = FakePublisher()
    result = workflow(tmp_path, store=store, publisher=publisher).publish_story_ids(
        [7, 8],
        commit_message="publish(scan): run 12 with 2 stories",
    )

    assert result["published"] == 2
    assert publisher.messages == ["publish(scan): run 12 with 2 stories"]
    assert publisher.prepared is True
    assert store.publications[7]["status"] == "published"
    assert store.publications[8]["status"] == "published"


def test_scan_pipeline_wires_generation_before_batch_publishing():
    scanner = (Path(__file__).resolve().parents[1] / "app/scanner/service.py").read_text()

    assert '("story_generation", "Story generation")' in scanner
    assert '("vexulor_publish", "Vexulor publishing")' in scanner
    assert scanner.index('"story_generation"') < scanner.index('"vexulor_publish"')
    assert "require_api_key=False" in scanner
    assert "publish(scan): " in scanner


def test_failed_verification_is_not_published(tmp_path):
    store = FakeStore()
    result = workflow(tmp_path, store=store, verifier=FakeVerifier(success=False)).publish_story(store.story["id"])

    assert result.status == "failed"
    assert store.publication["status"] == "failed"
    assert store.publication["verification_status"] == "failed"
    assert store.story["status"] == "draft"
    assert store.publication["git_commit_sha"] == "sha123"


def test_failed_git_push_preserves_story(tmp_path):
    store = FakeStore()
    result = workflow(tmp_path, store=store, publisher=FakePublisher(fail=True)).publish_story(store.story["id"])

    assert result.status == "failed"
    assert store.publication["status"] == "failed"
    assert store.story["status"] == "draft"
    assert store.story["body"].startswith("Remote nursing")


def test_live_url_shown_only_when_verified():
    assert visible_live_url({"publication_status": "published", "verification_status": "verified", "canonical_url": "https://vexulor.site/stories/x/"}) == "https://vexulor.site/stories/x/"
    assert visible_live_url({"publication_status": "deploying", "verification_status": "pending", "canonical_url": "https://vexulor.site/stories/x/"}) is None
    assert visible_live_url({"publication_status": "published", "verification_status": "failed", "canonical_url": "https://vexulor.site/stories/x/"}) is None


def test_publication_commands_are_registered():
    cli = (Path(__file__).resolve().parents[1] / "app/commands/cli.py").read_text()
    assert "generate-pending-stories" in cli
    assert "generate-story" in cli
    assert "publish-pending" in cli
    assert "publish-story" in cli
