from __future__ import annotations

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
from app.publishing.publication_service import PublicationWorkflow, VerificationResult, visible_live_url
from app.publishing.site_builder import RenderedSite, RenderedStory, VexulorSiteBuilder
from app.publishing.vexulor_renderer import canonical_story_url, render_homepage, render_story_page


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
                          "summary": "Compare remote nursing options.",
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

    output = generator.generate(
        story_generation_service.generation_input_from_row(
            {
                "landing_key": "L1",
                "page_title": "Remote Nursing Program Guide",
                "h1": "Remote Nursing Program Guide",
                "meta_description": "Compare remote nursing options.",
                "normalized_text": "Compare remote nursing programs.",
                "fetched_url": "https://example.com/remote-nursing",
                "source_language": "en",
            },
            story_generation_service.build_story_fingerprint(
                {
                    "page_title": "Remote Nursing Program Guide",
                    "h1": "Remote Nursing Program Guide",
                    "meta_description": "Compare remote nursing options.",
                    "normalized_text": "Compare remote nursing programs.",
                    "fetched_url": "https://example.com/remote-nursing",
                    "source_language": "en",
                }
            ),
        )
    )

    assert output.headline == "Remote Nursing Program Guide"
    assert output.slug == "remote-nursing-program-guide"
    assert output.tags == ["education", "nursing"]
    assert output.generation_version == "openai:test-model:vexulor-story-v1"
    assert client.requests[0]["headers"]["Authorization"] == "Bearer test-key"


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
            self.last = dict(self.state["source"])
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
                version,
                _story_id,
            ) = params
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
            seo_title="Generated SEO",
            seo_description="Generated description",
            tags=["tag"],
            image_prompts=["image"],
            social_snippets=["social"],
            generation_version="fake-v1",
        )


def generation_state():
    return {
        "story": story_fixture(generation_status="pending", body=None),
        "source": {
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
    assert state["story"]["slug"] == "remote-nursing-program-guide-a1b2c3d4"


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
    assert "No stories are published yet." in index_html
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
