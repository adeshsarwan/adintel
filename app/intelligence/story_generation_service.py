from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

from app.config import OPENAI_API_KEY_MESSAGE, openai_api_key_configured
from app.db.connection import connect
from app.intelligence.story_engine import generation_input_from_row
from app.intelligence.story_fingerprint import build_story_fingerprint
from app.intelligence.story_generator import OpenAIStoryGenerator, StoryGenerationError, StoryGenerator

PENDING_GENERATION_STATUSES = ("pending", "generation_failed", "failed")
GENERATED_STATUSES = ("generated", "completed")


def generate_pending_stories(
    *,
    generator: StoryGenerator | None = None,
    limit: int | None = None,
    require_api_key: bool = True,
) -> dict[str, object]:
    story_ids = _pending_story_ids(limit=limit)
    return generate_story_ids(story_ids, generator=generator, require_api_key=require_api_key)


def generate_story_ids(
    story_ids: list[int],
    *,
    generator: StoryGenerator | None = None,
    require_api_key: bool = True,
) -> dict[str, object]:
    if not story_ids:
        return {
            "total": 0,
            "completed": 0,
            "failed": 0,
            "warnings": 0,
            "pending": 0,
            "requested": 0,
            "generated": 0,
            "skipped": 0,
            "stories": [],
        }
    if generator is None and not openai_api_key_configured():
        if require_api_key:
            raise StoryGenerationError(OPENAI_API_KEY_MESSAGE)
        return {
            "total": len(story_ids),
            "completed": 0,
            "failed": 0,
            "warnings": len(story_ids),
            "pending": len(story_ids),
            "requested": len(story_ids),
            "generated": 0,
            "skipped": 0,
            "stories": [
                {"story_id": story_id, "status": "pending", "reason": "OPENAI_API_KEY is not configured"}
                for story_id in story_ids
            ],
        }

    generator = generator or OpenAIStoryGenerator()
    results = []
    for story_id in story_ids:
        try:
            results.append(generate_story(story_id, generator=generator))
        except StoryGenerationError as exc:
            results.append({"story_id": story_id, "status": "generation_failed", "error": str(exc)[:500]})
    generated = sum(1 for result in results if result["status"] == "generated")
    failed = sum(1 for result in results if result["status"] == "generation_failed")
    skipped = sum(1 for result in results if result["status"] == "skipped")
    return {
        "total": len(story_ids),
        "completed": generated + skipped,
        "failed": failed,
        "warnings": failed,
        "pending": 0,
        "requested": len(story_ids),
        "generated": generated,
        "skipped": skipped,
        "stories": results,
    }


def generate_story(story_id: int, *, generator: StoryGenerator | None = None) -> dict[str, object]:
    generator = generator or OpenAIStoryGenerator()
    with connect() as conn, conn.cursor() as cur:
        story = _load_story(cur, story_id)
        if not story:
            raise StoryGenerationError(f"Story {story_id} not found")
        if story.get("generation_status") in GENERATED_STATUSES and story.get("body"):
            return {"story_id": story_id, "status": "skipped", "reason": "already_generated"}
        sources = _load_generation_sources(cur, story_id)
        if not sources:
            error = "No captured landing content is linked to this story"
            _mark_generation_failed(cur, story_id, error)
            conn.commit()
            return {"story_id": story_id, "status": "generation_failed", "error": error}
        source = _combined_generation_source(sources)
        fingerprint = build_story_fingerprint(source)
        payload = generation_input_from_row(source, fingerprint)
        cur.execute(
            """UPDATE pi_v2_stories
               SET generation_status='generating',generation_error=NULL,updated_at=now()
               WHERE id=%s""",
            (story_id,),
        )
        conn.commit()

    try:
        output = generator.generate(payload).sanitized()
    except Exception as exc:
        error = str(exc)[:500]
        with connect() as conn, conn.cursor() as cur:
            _mark_generation_failed(cur, story_id, error)
            conn.commit()
        return {"story_id": story_id, "status": "generation_failed", "error": error}

    with connect() as conn, conn.cursor() as cur:
        story = _load_story(cur, story_id)
        slug = story.get("slug") or output.slug
        cur.execute(
            """UPDATE pi_v2_stories
               SET canonical_headline=%s,slug=%s,summary=%s,body=%s,seo_title=%s,seo_description=%s,
                   tags=%s,image_prompts=%s,social_snippets=%s,generated_content=%s::jsonb,status='draft',
                   generation_status='generated',generation_version=%s,generation_error=NULL,updated_at=now()
               WHERE id=%s""",
            (
                output.headline,
                slug,
                output.summary,
                output.body,
                output.seo_title,
                output.seo_description,
                output.tags,
                output.image_prompts,
                output.social_snippets,
                json.dumps(output.structured_content(), default=str),
                output.generation_version,
                story_id,
            ),
        )
        conn.commit()
    return {"story_id": story_id, "status": "generated", "slug": slug, "headline": output.headline}


def _pending_story_ids(*, limit: int | None = None) -> list[int]:
    sql = """
        SELECT id
        FROM pi_v2_stories
        WHERE generation_status = ANY(%s)
        ORDER BY first_seen_at,id
    """
    params: list[Any] = [list(PENDING_GENERATION_STATUSES)]
    if limit is not None:
        sql += " LIMIT %s"
        params.append(limit)
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, tuple(params))
        return [int(row["id"]) for row in cur.fetchall()]


def _load_story(cur: Any, story_id: int) -> dict[str, Any] | None:
    cur.execute("SELECT * FROM pi_v2_stories WHERE id=%s", (story_id,))
    row = cur.fetchone()
    return dict(row) if row else None


def _load_generation_source(cur: Any, story_id: int) -> dict[str, Any] | None:
    sources = _load_generation_sources(cur, story_id)
    return sources[0] if sources else None


def _load_generation_sources(cur: Any, story_id: int) -> list[dict[str, Any]]:
    cur.execute(
        """SELECT lc.*,l.original_url,l.normalized_url,l.domain,l.path,
                  COALESCE(sr.source_scan_id,sr.id) AS source_scan_id,sr.scanned_at
           FROM pi_v2_landing_story_links lsl
           JOIN pi_v2_landing_content lc
             ON lc.advertiser_id=lsl.advertiser_id AND lc.landing_key=lsl.landing_key
           JOIN pi_v2_landing_pages l
             ON l.advertiser_id=lsl.advertiser_id AND l.landing_key=lsl.landing_key
           JOIN pi_v2_scan_runs sr ON sr.id=lc.scan_run_id
           WHERE lsl.story_id=%s AND lc.capture_status='captured'
           ORDER BY lsl.last_seen_at DESC,lc.captured_at DESC,lc.id DESC
           LIMIT 8""",
        (story_id,),
    )
    return [dict(row) for row in cur.fetchall()]


def _combined_generation_source(sources: list[dict[str, Any]]) -> dict[str, Any]:
    primary = dict(sources[0])
    text_blocks = []
    for index, row in enumerate(sources, start=1):
        title = row.get("page_title") or row.get("h1")
        text = row.get("normalized_text")
        if not text:
            continue
        heading = f"Source {index}"
        if title:
            heading += f": {title}"
        text_blocks.append(f"{heading}\n{text}")
    if text_blocks:
        primary["normalized_text"] = "\n\n".join(text_blocks)
    primary["source_pages"] = _source_pages_from_sources(sources)
    primary["external_resource_candidates"] = _external_resource_candidates_from_sources(sources)
    return primary


def _source_pages_from_sources(sources: list[dict[str, Any]]) -> list[dict[str, str]]:
    pages = []
    for row in sources:
        url = _first_source_url(row)
        page = {
            "landing_key": str(row.get("landing_key") or ""),
            "title": str(row.get("page_title") or row.get("h1") or row.get("domain") or "Source page"),
        }
        if url:
            page["url"] = url
        pages.append(page)
    return pages


def _external_resource_candidates_from_sources(sources: list[dict[str, Any]]) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in sources:
        for key in ("final_url", "fetched_url", "canonical_url"):
            url = str(row.get(key) or "").strip()
            if not url or url in seen or not _is_http_url(url):
                continue
            candidates.append(
                {
                    "url": url,
                    "label": str(row.get("page_title") or row.get("h1") or row.get("domain") or "Source page")[:120],
                    "source": "captured_landing_content",
                    "landing_key": str(row.get("landing_key") or ""),
                    "evidence_field": key,
                }
            )
            seen.add(url)
    return candidates[:12]


def _first_source_url(row: dict[str, Any]) -> str | None:
    for key in ("final_url", "fetched_url", "canonical_url", "original_url", "normalized_url"):
        url = str(row.get(key) or "").strip()
        if _is_http_url(url):
            return url
    return None


def _is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _mark_generation_failed(cur: Any, story_id: int, error: str) -> None:
    cur.execute(
        """UPDATE pi_v2_stories
           SET generation_status='generation_failed',generation_error=%s,updated_at=now()
           WHERE id=%s""",
        (error, story_id),
    )
