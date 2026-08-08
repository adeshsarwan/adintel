from __future__ import annotations

import html
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx

from app.config import env
from app.db.connection import connect
from app.publishing.github_publisher import GitHubPublisher, GitPublisherError
from app.publishing.site_builder import VexulorSiteBuilder
from app.publishing.vexulor_renderer import DEFAULT_BASE_URL, canonical_story_url

DEFAULT_SITE_REPO = "/Users/adeshsarwan/Code/google_transparency_debug/adintel-vexulor-site"
PUBLISHABLE_GENERATION_STATUSES = ("generated", "completed")


@dataclass(frozen=True)
class VerificationResult:
    success: bool
    status_code: int | None = None
    error: str | None = None


@dataclass(frozen=True)
class PublishResult:
    story_id: int
    slug: str
    canonical_url: str
    status: str
    git_commit_sha: str | None = None
    changed: bool = False
    error: str | None = None


class Publisher(Protocol):
    def prepare(self) -> None:
        ...

    def commit_dist_and_push(self, commit_message: str):
        ...


class Verifier(Protocol):
    def verify(self, url: str, *, headline: str, slug: str) -> VerificationResult:
        ...


class PublicationStore(Protocol):
    def get_story(self, story_id: int) -> dict | None:
        ...

    def get_stories(self, story_ids: list[int]) -> list[dict]:
        ...

    def publishable_story_ids(self, *, limit: int | None = None) -> list[int]:
        ...

    def homepage_stories(self, *, candidate_story_ids: list[int] | None = None) -> list[dict]:
        ...

    def ensure_publication(self, story: dict, canonical_url: str) -> dict:
        ...

    def mark_rendered(self, publication_id: int, rendered_content_hash: str) -> None:
        ...

    def mark_deploying(self, publication_id: int, git_commit_sha: str) -> None:
        ...

    def mark_published(self, publication_id: int, story_id: int) -> None:
        ...

    def mark_failed(self, publication_id: int, error: str, *, verification_failed: bool = False) -> None:
        ...


class PublicUrlVerifier:
    def __init__(
        self,
        *,
        attempts: int = 18,
        interval_seconds: float = 10.0,
        timeout: float = 12.0,
        client: httpx.Client | None = None,
        sleeper=time.sleep,
    ) -> None:
        self.attempts = attempts
        self.interval_seconds = interval_seconds
        self.client = client or httpx.Client(timeout=timeout, follow_redirects=True)
        self.sleeper = sleeper

    def verify(self, url: str, *, headline: str, slug: str) -> VerificationResult:
        last_error = None
        for attempt in range(self.attempts):
            try:
                response = self.client.get(url)
                status_code = response.status_code
                body = response.text
                headline_found = headline in body or html.escape(headline) in body
                if 200 <= status_code < 300 and headline_found and f'data-story-slug="{slug}"' in body:
                    return VerificationResult(True, status_code=status_code)
                last_error = f"HTTP {status_code}; expected story marker/headline not found"
            except httpx.HTTPError as exc:
                status_code = None
                last_error = str(exc)
            if attempt + 1 < self.attempts:
                self.sleeper(self.interval_seconds)
        return VerificationResult(False, status_code=status_code, error=last_error)


class DatabasePublicationStore:
    def get_story(self, story_id: int) -> dict | None:
        with connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM pi_v2_stories WHERE id=%s", (story_id,))
            row = cur.fetchone()
            return dict(row) if row else None

    def get_stories(self, story_ids: list[int]) -> list[dict]:
        if not story_ids:
            return []
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT *
                   FROM pi_v2_stories
                   WHERE id = ANY(%s)
                   ORDER BY last_seen_at DESC,id""",
                (story_ids,),
            )
            return [dict(row) for row in cur.fetchall()]

    def publishable_story_ids(self, *, limit: int | None = None) -> list[int]:
        sql = """
            SELECT s.id
            FROM pi_v2_stories s
            LEFT JOIN pi_v2_story_publications p ON p.story_id=s.id
            WHERE s.generation_status = ANY(%s)
              AND COALESCE(p.status,'pending') <> 'published'
              AND s.body IS NOT NULL
            ORDER BY s.last_seen_at DESC,s.id
        """
        params: list[object] = [list(PUBLISHABLE_GENERATION_STATUSES)]
        if limit is not None:
            sql += " LIMIT %s"
            params.append(limit)
        with connect() as conn, conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            return [int(row["id"]) for row in cur.fetchall()]

    def homepage_stories(self, *, candidate_story_ids: list[int] | None = None) -> list[dict]:
        candidate_story_ids = candidate_story_ids or []
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT s.*,p.published_at
                   FROM pi_v2_stories s
                   LEFT JOIN pi_v2_story_publications p ON p.story_id=s.id
                   WHERE (
                     p.status='published' AND p.verification_status='verified'
                   ) OR (
                     s.id = ANY(%s) AND s.generation_status = ANY(%s) AND s.body IS NOT NULL
                   )
                   ORDER BY COALESCE(p.published_at,s.last_seen_at,s.created_at) DESC,s.id DESC
                   LIMIT 1000""",
                (candidate_story_ids, list(PUBLISHABLE_GENERATION_STATUSES)),
            )
            return [dict(row) for row in cur.fetchall()]

    def ensure_publication(self, story: dict, canonical_url: str) -> dict:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                """INSERT INTO pi_v2_story_publications(story_id,slug,canonical_url,status)
                   VALUES(%s,%s,%s,'pending')
                   ON CONFLICT(story_id) DO UPDATE SET
                     slug=EXCLUDED.slug,canonical_url=EXCLUDED.canonical_url,updated_at=now()
                   RETURNING *""",
                (story["id"], story["slug"], canonical_url),
            )
            row = dict(cur.fetchone())
            conn.commit()
            return row

    def mark_rendered(self, publication_id: int, rendered_content_hash: str) -> None:
        self._execute(
            """UPDATE pi_v2_story_publications
               SET status='rendered',rendered_content_hash=%s,deployment_status='pending',
                   verification_status='pending',error_message=NULL,updated_at=now()
               WHERE id=%s""",
            (rendered_content_hash, publication_id),
        )

    def mark_deploying(self, publication_id: int, git_commit_sha: str) -> None:
        self._execute(
            """UPDATE pi_v2_story_publications
               SET status='deploying',git_commit_sha=%s,deployment_status='deploying',
                   verification_status='pending',error_message=NULL,updated_at=now()
               WHERE id=%s""",
            (git_commit_sha, publication_id),
        )

    def mark_published(self, publication_id: int, story_id: int) -> None:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                """UPDATE pi_v2_story_publications
                   SET status='published',deployment_status='deployed',verification_status='verified',
                       published_at=COALESCE(published_at,now()),last_verified_at=now(),
                       error_message=NULL,updated_at=now()
                   WHERE id=%s""",
                (publication_id,),
            )
            cur.execute("UPDATE pi_v2_stories SET status='published',updated_at=now() WHERE id=%s", (story_id,))
            conn.commit()

    def mark_failed(self, publication_id: int, error: str, *, verification_failed: bool = False) -> None:
        deployment_status = "deploying" if verification_failed else "failed"
        verification_status = "failed" if verification_failed else "pending"
        self._execute(
            """UPDATE pi_v2_story_publications
               SET status='failed',deployment_status=%s,verification_status=%s,error_message=%s,
                   updated_at=now()
               WHERE id=%s""",
            (deployment_status, verification_status, error[:500], publication_id),
        )

    def _execute(self, sql: str, params: tuple) -> None:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            conn.commit()


class PublicationWorkflow:
    def __init__(
        self,
        *,
        store: PublicationStore | None = None,
        builder: VexulorSiteBuilder | None = None,
        publisher: Publisher | None = None,
        verifier: Verifier | None = None,
        site_repo: str | Path | None = None,
        base_url: str | None = None,
    ) -> None:
        self.store = store or DatabasePublicationStore()
        self.base_url = (base_url or env("VEXULOR_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        repo = site_repo or env("VEXULOR_SITE_REPO") or DEFAULT_SITE_REPO
        self.builder = builder or VexulorSiteBuilder(repo, base_url=self.base_url)
        self.publisher = publisher or GitHubPublisher(repo)
        self.verifier = verifier or PublicUrlVerifier()

    def publish_pending(self, *, limit: int | None = None) -> dict[str, object]:
        story_ids = self.store.publishable_story_ids(limit=limit)
        return self.publish_story_ids(story_ids, commit_message=f"publish(batch): {len(story_ids)} stories")

    def publish_story(self, story_id: int) -> PublishResult:
        result = self.publish_story_ids([story_id], single_story=True)
        stories = result["stories"]
        if stories:
            return PublishResult(**stories[0])
        story = self.store.get_story(story_id)
        if not story:
            raise RuntimeError(f"Story {story_id} not found")
        return PublishResult(story_id=story_id, slug=story.get("slug") or "", canonical_url="", status="failed", error="Story must be generated before publication")

    def publish_story_ids(
        self,
        story_ids: list[int],
        *,
        commit_message: str | None = None,
        single_story: bool = False,
    ) -> dict[str, object]:
        stories = [
            story
            for story in self.store.get_stories(story_ids)
            if story.get("generation_status") in PUBLISHABLE_GENERATION_STATUSES and story.get("body")
        ]
        requested = len(story_ids)
        if not stories:
            return {
                "requested": requested,
                "published": 0,
                "failed": 0,
                "deploying": 0,
                "unchanged": 0,
                "stories": [],
            }

        publications = {
            int(story["id"]): self.store.ensure_publication(story, canonical_story_url(self.base_url, story["slug"]))
            for story in stories
        }
        results: list[PublishResult] = []
        try:
            self.publisher.prepare()
            homepage_stories = self.store.homepage_stories(candidate_story_ids=[int(story["id"]) for story in stories])
            rendered_site = self.builder.render_batch(stories, homepage_stories)
            for story in stories:
                publication_id = int(publications[int(story["id"])]["id"])
                rendered = rendered_site.stories[int(story["id"])]
                self.store.mark_rendered(publication_id, rendered.rendered_content_hash)
            if commit_message is None:
                if single_story and len(stories) == 1:
                    story = stories[0]
                    commit_message = f"publish(story): {story['story_key']} {story['slug']}"
                else:
                    commit_message = f"publish(batch): {len(stories)} stories"
            git_result = self.publisher.commit_dist_and_push(commit_message)
            for story in stories:
                publication_id = int(publications[int(story["id"])]["id"])
                self.store.mark_deploying(publication_id, git_result.commit_sha)
        except (GitPublisherError, OSError, RuntimeError) as exc:
            for story in stories:
                publication = publications[int(story["id"])]
                self.store.mark_failed(int(publication["id"]), str(exc))
                results.append(
                    PublishResult(
                        story_id=int(story["id"]),
                        slug=story["slug"],
                        canonical_url=publication["canonical_url"],
                        status="failed",
                        error=str(exc),
                    )
                )
            return _publish_summary(requested, results)

        for story in stories:
            publication = publications[int(story["id"])]
            publication_id = int(publication["id"])
            canonical_url = publication["canonical_url"]
            verification = self.verifier.verify(canonical_url, headline=story["canonical_headline"], slug=story["slug"])
            if verification.success:
                self.store.mark_published(publication_id, int(story["id"]))
                results.append(
                    PublishResult(
                        story_id=int(story["id"]),
                        slug=story["slug"],
                        canonical_url=canonical_url,
                        status="published",
                        git_commit_sha=git_result.commit_sha,
                        changed=git_result.changed,
                    )
                )
                continue

            error = verification.error or "Public URL did not verify before timeout"
            self.store.mark_failed(publication_id, error, verification_failed=True)
            results.append(
                PublishResult(
                    story_id=int(story["id"]),
                    slug=story["slug"],
                    canonical_url=canonical_url,
                    status="failed",
                    git_commit_sha=git_result.commit_sha,
                    changed=git_result.changed,
                    error=error,
                )
            )
        return _publish_summary(requested, results)


def _publish_summary(requested: int, results: list[PublishResult]) -> dict[str, object]:
    return {
        "total": requested,
        "completed": sum(1 for result in results if result.status == "published"),
        "failed": sum(1 for result in results if result.status == "failed"),
        "warnings": sum(1 for result in results if result.status == "failed"),
        "requested": requested,
        "published": sum(1 for result in results if result.status == "published"),
        "deploying": sum(1 for result in results if result.status == "deploying"),
        "unchanged": sum(1 for result in results if not result.changed and not result.error),
        "stories": [result.__dict__ for result in results],
    }


def publish_pending(*, limit: int | None = None) -> dict[str, object]:
    return PublicationWorkflow().publish_pending(limit=limit)


def publish_story(story_id: int) -> dict[str, object]:
    return PublicationWorkflow().publish_story(story_id).__dict__


def publish_story_ids(story_ids: list[int], *, commit_message: str | None = None) -> dict[str, object]:
    return PublicationWorkflow().publish_story_ids(story_ids, commit_message=commit_message)


def visible_live_url(row: dict) -> str | None:
    if row.get("publication_status") == "published" and row.get("verification_status") == "verified":
        return row.get("canonical_url")
    return None
