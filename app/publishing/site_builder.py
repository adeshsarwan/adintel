from __future__ import annotations

import math
import shutil
from dataclasses import dataclass
from pathlib import Path

from app.publishing.vexulor_renderer import (
    SITE_CSS,
    STORIES_PER_PAGE,
    content_hash,
    related_stories_for,
    render_index_page,
    render_story_page,
)


@dataclass(frozen=True)
class RenderedStory:
    slug: str
    canonical_url: str
    story_path: Path
    homepage_path: Path
    css_path: Path
    rendered_content_hash: str


@dataclass(frozen=True)
class RenderedSite:
    stories: dict[int, RenderedStory]
    index_paths: list[Path]
    css_path: Path


class VexulorSiteBuilder:
    def __init__(self, site_repo: str | Path, *, base_url: str) -> None:
        self.site_repo = Path(site_repo)
        self.dist_dir = self.site_repo / "dist"
        self.base_url = base_url.rstrip("/")

    def render_story(self, story: dict, homepage_stories: list[dict]) -> RenderedStory:
        return self.render_batch([story], homepage_stories).stories[story["id"]]

    def render_batch(self, stories: list[dict], homepage_stories: list[dict]) -> RenderedSite:
        assets_dir = self.dist_dir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        css_path = assets_dir / "site.css"
        css_path.write_text(SITE_CSS + "\n", encoding="utf-8")

        rendered_stories: dict[int, RenderedStory] = {}
        for story in stories:
            related_stories = related_stories_for(story, homepage_stories)
            rendered_stories[story["id"]] = self._render_story_page(story, css_path, related_stories)

        index_paths = self._render_indexes(homepage_stories)
        return RenderedSite(stories=rendered_stories, index_paths=index_paths, css_path=css_path)

    def _render_story_page(self, story: dict, css_path: Path, related_stories: list[dict]) -> RenderedStory:
        slug = story["slug"]
        canonical_url = f"{self.base_url}/stories/{slug}/"
        story_html = render_story_page(story, related_stories=related_stories, base_url=self.base_url)

        story_dir = self.dist_dir / "stories" / slug
        story_dir.mkdir(parents=True, exist_ok=True)

        story_path = story_dir / "index.html"
        homepage_path = self.dist_dir / "index.html"

        story_path.write_text(story_html, encoding="utf-8")

        return RenderedStory(
            slug=slug,
            canonical_url=canonical_url,
            story_path=story_path,
            homepage_path=homepage_path,
            css_path=css_path,
            rendered_content_hash=content_hash(story_html),
        )

    def _render_indexes(self, stories: list[dict]) -> list[Path]:
        self.dist_dir.mkdir(parents=True, exist_ok=True)
        total_pages = max(1, math.ceil(len(stories) / STORIES_PER_PAGE))
        paths = []
        for page_number in range(1, total_pages + 1):
            start = (page_number - 1) * STORIES_PER_PAGE
            page_stories = stories[start : start + STORIES_PER_PAGE]
            html = render_index_page(
                page_stories,
                base_url=self.base_url,
                page_number=page_number,
                total_pages=total_pages,
            )
            if page_number == 1:
                path = self.dist_dir / "index.html"
            else:
                page_dir = self.dist_dir / "page" / str(page_number)
                page_dir.mkdir(parents=True, exist_ok=True)
                path = page_dir / "index.html"
            path.write_text(html, encoding="utf-8")
            paths.append(path)
        self._remove_stale_pagination(total_pages)
        return paths

    def _remove_stale_pagination(self, total_pages: int) -> None:
        page_root = self.dist_dir / "page"
        if not page_root.exists():
            return
        for child in page_root.iterdir():
            if not child.is_dir() or not child.name.isdigit():
                continue
            if int(child.name) > total_pages:
                shutil.rmtree(child)
        try:
            next(page_root.iterdir())
        except StopIteration:
            page_root.rmdir()
