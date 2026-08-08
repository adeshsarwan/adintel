from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Protocol

import httpx

from app.config import env
from app.db.connection import connect
from app.db.reset import reset_data
from app.publishing.github_publisher import GitHubPublisher
from app.publishing.publication_service import DEFAULT_SITE_REPO
from app.publishing.vexulor_renderer import DEFAULT_BASE_URL, SITE_CSS, render_homepage


class VexulorPurgeError(RuntimeError):
    pass


class VexulorPurgeVerifier(Protocol):
    def verify_empty_site(self, base_url: str, story_urls: list[str]) -> dict[str, object]:
        ...


class PublicVexulorPurgeVerifier:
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

    def verify_empty_site(self, base_url: str, story_urls: list[str]) -> dict[str, object]:
        homepage = self._wait_for_empty_homepage(base_url.rstrip("/") + "/")
        if not homepage["ok"]:
            return {
                "ok": False,
                "homepage": homepage,
                "story_urls_checked": len(story_urls),
                "story_urls_gone": 0,
                "story_urls_failed": story_urls,
            }

        failed_urls = [url for url in story_urls if not self._wait_for_story_gone(url)]
        return {
            "ok": not failed_urls,
            "homepage": homepage,
            "story_urls_checked": len(story_urls),
            "story_urls_gone": len(story_urls) - len(failed_urls),
            "story_urls_failed": failed_urls,
        }

    def _wait_for_empty_homepage(self, url: str) -> dict[str, object]:
        last_error = None
        status_code = None
        for attempt in range(self.attempts):
            try:
                response = self.client.get(url)
                status_code = response.status_code
                body = response.text
                if (
                    200 <= status_code < 300
                    and "No stories have been published yet." in body
                    and 'class="story-row"' not in body
                ):
                    return {"ok": True, "url": url, "status_code": status_code}
                last_error = "homepage was not the empty-story Vexulor index"
            except httpx.HTTPError as exc:
                last_error = str(exc)
            if attempt + 1 < self.attempts:
                self.sleeper(self.interval_seconds)
        return {"ok": False, "url": url, "status_code": status_code, "error": last_error}

    def _wait_for_story_gone(self, url: str) -> bool:
        for attempt in range(self.attempts):
            try:
                response = self.client.get(url)
                if response.status_code in {404, 410}:
                    return True
            except httpx.HTTPError:
                pass
            if attempt + 1 < self.attempts:
                self.sleeper(self.interval_seconds)
        return False


def reset_data_with_vexulor_purge(
    *,
    site_repo: str | Path | None = None,
    base_url: str | None = None,
    publisher: GitHubPublisher | None = None,
    verifier: VexulorPurgeVerifier | None = None,
) -> dict[str, object]:
    repo = Path(site_repo or env("VEXULOR_SITE_REPO") or DEFAULT_SITE_REPO)
    public_base_url = (base_url or env("VEXULOR_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    publisher = publisher or GitHubPublisher(repo)

    known_story_urls = known_published_story_urls()

    # Safety gate: do not truncate Postgres if the site repo cannot be cleanly updated.
    publisher.prepare()
    db_result = reset_data()
    vexulor_result = purge_vexulor_public_output(
        site_repo=repo,
        base_url=public_base_url,
        known_story_urls=known_story_urls,
        publisher=publisher,
        verifier=verifier,
        prepared=True,
    )

    return {
        **db_result,
        "vexulor_purged": True,
        "known_story_urls": known_story_urls,
        "vexulor": vexulor_result,
    }


def known_published_story_urls() -> list[str]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT DISTINCT canonical_url
               FROM pi_v2_story_publications
               WHERE canonical_url IS NOT NULL AND canonical_url <> ''
               ORDER BY canonical_url"""
        )
        return [row["canonical_url"] for row in cur.fetchall()]


def purge_vexulor_public_output(
    *,
    site_repo: str | Path,
    base_url: str,
    known_story_urls: list[str] | None = None,
    publisher: GitHubPublisher | None = None,
    verifier: VexulorPurgeVerifier | None = None,
    prepared: bool = False,
) -> dict[str, object]:
    repo = Path(site_repo)
    publisher = publisher or GitHubPublisher(repo)
    verifier = verifier or PublicVexulorPurgeVerifier()
    story_urls = list(dict.fromkeys(known_story_urls or []))

    if not prepared:
        publisher.prepare()

    dist_result = clean_vexulor_dist(repo, base_url=base_url)
    git_result = publisher.commit_dist_and_push("purge(vexulor): clear generated stories")
    push_attempted = git_result.pushed
    if not git_result.pushed:
        _push_main(publisher)
        push_attempted = True

    verification = verifier.verify_empty_site(base_url.rstrip("/"), story_urls)
    if not verification.get("ok"):
        raise VexulorPurgeError(f"Vexulor purge verification failed: {verification}")

    return {
        **dist_result,
        "git_changed": git_result.changed,
        "git_pushed": git_result.pushed,
        "git_push_attempted": push_attempted,
        "git_commit_sha": git_result.commit_sha,
        "verification": verification,
    }


def clean_vexulor_dist(site_repo: str | Path, *, base_url: str) -> dict[str, object]:
    repo = Path(site_repo)
    dist_dir = repo / "dist"
    stories_dir = dist_dir / "stories"
    page_dir = dist_dir / "page"
    css_path = dist_dir / "assets" / "site.css"
    index_path = dist_dir / "index.html"

    removed = []
    for path in (stories_dir, page_dir):
        if path.exists():
            shutil.rmtree(path)
            removed.append(str(path))

    css_path.parent.mkdir(parents=True, exist_ok=True)
    if not css_path.exists():
        css_path.write_text(SITE_CSS + "\n", encoding="utf-8")

    dist_dir.mkdir(parents=True, exist_ok=True)
    index_path.write_text(render_homepage([], base_url=base_url), encoding="utf-8")

    return {
        "site_repo": str(repo),
        "base_url": base_url.rstrip("/"),
        "removed_paths": removed,
        "index_path": str(index_path),
        "css_path": str(css_path),
    }


def _push_main(publisher: GitHubPublisher) -> None:
    push = getattr(publisher, "push_main", None)
    if not push:
        raise VexulorPurgeError("Publisher cannot push main without a generated dist commit")
    push()
