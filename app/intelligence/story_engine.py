from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from app.db.connection import connect
from app.intelligence.story_fingerprint import (
    StoryFingerprint,
    build_story_fingerprint,
    source_title,
    story_slug,
)
from app.intelligence.story_generator import StoryGenerationInput, StoryGenerator
from app.intelligence.story_matcher import SAME_STORY, StoryCandidate, StoryMatchResult, StoryMatcher

ENGINE_VERSION = "story-engine-v1"


@dataclass
class LocalStoryRecord:
    story_id: int
    story_key: str
    canonical_headline: str
    fingerprint: StoryFingerprint
    landing_keys: set[str] = field(default_factory=set)


@dataclass
class LocalStoryEngineResult:
    total: int = 0
    mapped: int = 0
    reused: int = 0
    created: int = 0
    generator_calls: int = 0
    generation_failed: int = 0
    stories: list[LocalStoryRecord] = field(default_factory=list)
    links: dict[str, int] = field(default_factory=dict)


def story_key_for(fingerprint: StoryFingerprint) -> str:
    return f"story:{fingerprint.fingerprint_hash[:32]}"


def _story_candidate(record: LocalStoryRecord) -> StoryCandidate:
    return StoryCandidate(
        story_id=record.story_id,
        story_key=record.story_key,
        canonical_headline=record.canonical_headline,
        fingerprint=record.fingerprint,
    )


def process_landing_rows_locally(
    rows: list[dict[str, Any]],
    *,
    existing_stories: list[LocalStoryRecord] | None = None,
    generator: StoryGenerator | None = None,
    matcher: StoryMatcher | None = None,
) -> LocalStoryEngineResult:
    matcher = matcher or StoryMatcher()
    stories = list(existing_stories or [])
    result = LocalStoryEngineResult(total=len(rows), stories=stories)
    next_id = max((story.story_id for story in stories), default=0) + 1
    for row in rows:
        if row.get("capture_status") != "captured":
            continue
        landing_key = str(row.get("landing_key") or "")
        fingerprint = build_story_fingerprint(row)
        candidates = [_story_candidate(story) for story in stories]
        match = matcher.match(fingerprint, candidates)
        if match.decision == SAME_STORY and match.story_id is not None:
            story = next(story for story in stories if story.story_id == match.story_id)
            result.reused += 1
        else:
            story = LocalStoryRecord(
                story_id=next_id,
                story_key=story_key_for(fingerprint),
                canonical_headline=source_title(row),
                fingerprint=fingerprint,
            )
            next_id += 1
            stories.append(story)
            result.created += 1
            if generator:
                result.generator_calls += 1
                try:
                    generator.generate(_generation_input(row, fingerprint))
                except Exception:
                    result.generation_failed += 1
        story.landing_keys.add(landing_key)
        result.links[landing_key] = story.story_id
        result.mapped += 1
    return result


def run_story_engine(scan_run_id: int, advertiser_id: str, *, generator: StoryGenerator | None = None) -> dict[str, int]:
    matcher = StoryMatcher()
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT lc.*,l.original_url,l.normalized_url,l.domain,l.path,
                      COALESCE(sr.source_scan_id,sr.id) AS source_scan_id,sr.scanned_at
               FROM pi_v2_landing_content lc
               JOIN pi_v2_landing_pages l ON l.advertiser_id=lc.advertiser_id AND l.landing_key=lc.landing_key
               JOIN pi_v2_scan_runs sr ON sr.id=lc.scan_run_id
               WHERE lc.scan_run_id=%s AND lc.advertiser_id=%s
               ORDER BY lc.landing_key,lc.id""",
            (scan_run_id, advertiser_id),
        )
        rows = [dict(row) for row in cur.fetchall()]
        stats = {
            "total": len(rows),
            "completed": 0,
            "failed": 0,
            "warnings": 0,
            "reused": 0,
            "new": 0,
            "generation_failed": 0,
            "new_story_ids": [],
        }
        for row in rows:
            if row.get("capture_status") != "captured":
                stats["warnings"] += 1
                continue
            fingerprint = build_story_fingerprint(row)
            candidates = _load_candidate_stories(cur, fingerprint)
            match = matcher.match(fingerprint, candidates)
            observed_at = row.get("scanned_at")
            if match.decision == SAME_STORY and match.story_id is not None:
                story_id = match.story_id
                stats["reused"] += 1
                cur.execute(
                    "UPDATE pi_v2_stories SET last_seen_at=GREATEST(last_seen_at,%s),updated_at=now() WHERE id=%s",
                    (observed_at, story_id),
                )
            else:
                story_id, generated, generation_failed = _create_story(cur, row, fingerprint, observed_at, generator)
                stats["new"] += 1
                stats["new_story_ids"].append(story_id)
                if generation_failed:
                    stats["generation_failed"] += 1
                    stats["warnings"] += 1
                match = StoryMatchResult(
                    decision="NEW_STORY",
                    story_id=story_id,
                    score=1.0,
                    match_method="new_story",
                    signals={"decision": "NEW_STORY", "generated": generated},
                )
            _persist_fingerprint(cur, story_id, fingerprint)
            _persist_landing_story_link(cur, advertiser_id, row, story_id, match)
            stats["completed"] += 1
        _sync_campaign_story_links(cur, advertiser_id)
        conn.commit()
    stats["mapped"] = stats["completed"]
    return stats


def sync_campaign_story_links(advertiser_id: str, campaign_key: str | None = None) -> dict[str, int]:
    with connect() as conn, conn.cursor() as cur:
        inserted = _sync_campaign_story_links(cur, advertiser_id, campaign_key)
        conn.commit()
    return {"campaign_story_links": inserted}


def _load_candidate_stories(cur: Any, fingerprint: StoryFingerprint) -> list[StoryCandidate]:
    cur.execute(
        """SELECT s.id AS story_id,s.story_key,s.canonical_headline,
                 sf.normalized_title,sf.source_language,sf.category,sf.event_action,sf.location,sf.event_date,
                 sf.entity_signature,sf.keyword_signature,sf.content_fingerprint,sf.fingerprint_hash,sf.fingerprint_version
          FROM pi_v2_story_fingerprints sf
          JOIN pi_v2_stories s ON s.id=sf.story_id
          WHERE sf.fingerprint_hash=%s
             OR sf.category=%s
             OR sf.entity_signature && %s::text[]
             OR sf.keyword_signature && %s::text[]
          ORDER BY CASE WHEN sf.fingerprint_hash=%s THEN 0 ELSE 1 END,s.last_seen_at DESC
          LIMIT 50""",
        (
            fingerprint.fingerprint_hash,
            fingerprint.category,
            list(fingerprint.entity_signature),
            list(fingerprint.keyword_signature),
            fingerprint.fingerprint_hash,
        ),
    )
    return [_candidate_from_row(dict(row)) for row in cur.fetchall()]


def _candidate_by_id(cur: Any, story_id: int) -> StoryCandidate:
    cur.execute(
        """SELECT s.id AS story_id,s.story_key,s.canonical_headline,
                 sf.normalized_title,sf.source_language,sf.category,sf.event_action,sf.location,sf.event_date,
                 sf.entity_signature,sf.keyword_signature,sf.content_fingerprint,sf.fingerprint_hash,sf.fingerprint_version
          FROM pi_v2_stories s
          JOIN pi_v2_story_fingerprints sf ON sf.story_id=s.id
          WHERE s.id=%s ORDER BY sf.created_at LIMIT 1""",
        (story_id,),
    )
    return _candidate_from_row(dict(cur.fetchone()))


def _candidate_from_row(row: dict[str, Any]) -> StoryCandidate:
    fingerprint = StoryFingerprint(
        normalized_title=row["normalized_title"],
        source_language=row.get("source_language"),
        category=row.get("category") or "other",
        event_action=row.get("event_action"),
        location=row.get("location"),
        event_date=row.get("event_date"),
        entity_signature=tuple(row.get("entity_signature") or ()),
        keyword_signature=tuple(row.get("keyword_signature") or ()),
        content_fingerprint=row.get("content_fingerprint"),
        fingerprint_hash=row["fingerprint_hash"],
        fingerprint_version=row.get("fingerprint_version") or "story-fingerprint-v1",
    )
    return StoryCandidate(
        story_id=row["story_id"],
        story_key=row["story_key"],
        canonical_headline=row["canonical_headline"],
        fingerprint=fingerprint,
    )


def _create_story(
    cur: Any,
    row: dict[str, Any],
    fingerprint: StoryFingerprint,
    observed_at: Any,
    generator: StoryGenerator | None,
) -> tuple[int, bool, bool]:
    title = source_title(row)
    story_key = story_key_for(fingerprint)
    slug = f"{story_slug(title)}-{fingerprint.fingerprint_hash[:8]}"
    generation_status = "pending"
    generation_version = None
    generation_error = None
    generated = False
    generation_failed = False
    values = {
        "canonical_headline": title,
        "slug": slug,
        "summary": row.get("meta_description"),
        "body": None,
        "seo_title": None,
        "seo_description": None,
        "tags": [],
        "image_prompts": [],
        "social_snippets": [],
        "generated_content": {},
    }
    if generator:
        try:
            output = generator.generate(_generation_input(row, fingerprint)).sanitized()
            generated = True
            generation_status = "generated"
            generation_version = output.generation_version
            values.update(
                {
                    "canonical_headline": output.headline or title,
                    "slug": output.slug or f"{story_slug(output.headline or title)}-{fingerprint.fingerprint_hash[:8]}",
                    "summary": output.summary,
                    "body": output.body,
                    "seo_title": output.seo_title,
                    "seo_description": output.seo_description,
                    "tags": output.tags,
                    "image_prompts": output.image_prompts,
                    "social_snippets": output.social_snippets,
                    "generated_content": output.structured_content(),
                }
            )
        except Exception as exc:
            generation_failed = True
            generation_status = "generation_failed"
            generation_error = str(exc)[:500]
    cur.execute(
        """INSERT INTO pi_v2_stories(
             story_key,canonical_headline,slug,source_language,summary,body,seo_title,seo_description,tags,
             image_prompts,social_snippets,generated_content,status,generation_status,generation_version,generation_error,
             first_seen_at,last_seen_at
           ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,'draft',%s,%s,%s,%s,%s)
           ON CONFLICT(story_key) DO UPDATE SET
             last_seen_at=GREATEST(pi_v2_stories.last_seen_at,EXCLUDED.last_seen_at),updated_at=now()
           RETURNING id""",
        (
            story_key,
            values["canonical_headline"],
            values["slug"],
            fingerprint.source_language,
            values["summary"],
            values["body"],
            values["seo_title"],
            values["seo_description"],
            values["tags"],
            values["image_prompts"],
            values["social_snippets"],
            json.dumps(values["generated_content"], default=str),
            generation_status,
            generation_version,
            generation_error,
            observed_at,
            observed_at,
        ),
    )
    story_id = cur.fetchone()["id"]
    return story_id, generated, generation_failed


def _persist_fingerprint(cur: Any, story_id: int, fingerprint: StoryFingerprint) -> None:
    cur.execute(
        """INSERT INTO pi_v2_story_fingerprints(
             story_id,normalized_title,source_language,category,event_action,location,event_date,
             entity_signature,keyword_signature,content_fingerprint,fingerprint_hash,fingerprint_version
           ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT(fingerprint_hash,fingerprint_version) DO UPDATE SET
             story_id=EXCLUDED.story_id,updated_at=now()""",
        (
            story_id,
            fingerprint.normalized_title,
            fingerprint.source_language,
            fingerprint.category,
            fingerprint.event_action,
            fingerprint.location,
            fingerprint.event_date,
            list(fingerprint.entity_signature),
            list(fingerprint.keyword_signature),
            fingerprint.content_fingerprint,
            fingerprint.fingerprint_hash,
            fingerprint.fingerprint_version,
        ),
    )


def _persist_landing_story_link(cur: Any, advertiser_id: str, row: dict[str, Any], story_id: int, match: Any) -> None:
    cur.execute(
        """INSERT INTO pi_v2_landing_story_links(
             advertiser_id,landing_key,story_id,scan_run_id,match_score,match_method,match_signals,first_seen_at,last_seen_at
           ) VALUES(%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s)
           ON CONFLICT(advertiser_id,landing_key) DO UPDATE SET
             story_id=EXCLUDED.story_id,scan_run_id=EXCLUDED.scan_run_id,match_score=EXCLUDED.match_score,
             match_method=EXCLUDED.match_method,match_signals=EXCLUDED.match_signals,
             last_seen_at=EXCLUDED.last_seen_at,updated_at=now()""",
        (
            advertiser_id,
            row["landing_key"],
            story_id,
            row["scan_run_id"],
            match.score,
            match.match_method,
            json.dumps(match.signals, default=str),
            row["scanned_at"],
            row["scanned_at"],
        ),
    )


def _sync_campaign_story_links(cur: Any, advertiser_id: str, campaign_key: str | None = None) -> int:
    params: list[Any] = [advertiser_id]
    campaign_clause = ""
    if campaign_key:
        campaign_clause = "AND cl.campaign_key=%s"
        params.append(campaign_key)
    cur.execute(
        f"""WITH linked AS (
             SELECT cl.advertiser_id,cl.campaign_key,lsl.story_id,
                    MIN(GREATEST(cl.first_seen_at,lsl.first_seen_at)) AS first_seen_at,
                    MAX(GREATEST(cl.last_seen_at,lsl.last_seen_at)) AS last_seen_at
             FROM pi_v2_campaign_landing_links cl
             JOIN pi_v2_landing_story_links lsl
               ON lsl.advertiser_id=cl.advertiser_id AND lsl.landing_key=cl.landing_key
             WHERE cl.advertiser_id=%s {campaign_clause}
             GROUP BY cl.advertiser_id,cl.campaign_key,lsl.story_id
           )
           INSERT INTO pi_v2_campaign_story_links(advertiser_id,campaign_key,story_id,derivation_method,first_seen_at,last_seen_at)
           SELECT advertiser_id,campaign_key,story_id,'landing_story_overlap',first_seen_at,last_seen_at FROM linked
           ON CONFLICT(advertiser_id,campaign_key,story_id) DO UPDATE SET
             last_seen_at=GREATEST(pi_v2_campaign_story_links.last_seen_at,EXCLUDED.last_seen_at),
             updated_at=now()
           RETURNING story_id""",
        tuple(params),
    )
    return len(cur.fetchall())


def _generation_input(row: dict[str, Any], fingerprint: StoryFingerprint) -> StoryGenerationInput:
    return generation_input_from_row(row, fingerprint)


def generation_input_from_row(row: dict[str, Any], fingerprint: StoryFingerprint) -> StoryGenerationInput:
    source_pages = row.get("source_pages") or _source_pages_from_rows([row])
    external_resource_candidates = row.get("external_resource_candidates") or _external_resource_candidates_from_rows([row])
    return StoryGenerationInput(
        source_title=source_title(row),
        page_title=row.get("page_title"),
        h1=row.get("h1"),
        meta_description=row.get("meta_description"),
        cleaned_text=row.get("normalized_text"),
        source_url=row.get("final_url") or row.get("fetched_url") or row.get("original_url"),
        source_language=row.get("source_language"),
        extracted_metadata={
            "category": fingerprint.category,
            "event_action": fingerprint.event_action,
            "location": fingerprint.location,
            "event_date": fingerprint.event_date.isoformat() if fingerprint.event_date else None,
            "entities": list(fingerprint.entity_signature),
            "keywords": list(fingerprint.keyword_signature),
            "source_page_count": len(source_pages),
        },
        external_resource_candidates=external_resource_candidates,
        source_pages=source_pages,
    )


def _source_pages_from_rows(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    pages = []
    for row in rows:
        url = _source_url(row)
        page = {
            "landing_key": str(row.get("landing_key") or ""),
            "title": str(row.get("page_title") or row.get("h1") or source_title(row)),
        }
        if url:
            page["url"] = url
        pages.append(page)
    return pages


def _external_resource_candidates_from_rows(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        for key in ("final_url", "fetched_url", "canonical_url"):
            url = str(row.get(key) or "").strip()
            if not url or url in seen or not _is_http_url(url):
                continue
            label = str(row.get("page_title") or row.get("h1") or row.get("domain") or "Source page").strip()
            candidates.append(
                {
                    "url": url,
                    "label": label[:120] or "Source page",
                    "source": "captured_landing_content",
                    "landing_key": str(row.get("landing_key") or ""),
                    "evidence_field": key,
                }
            )
            seen.add(url)
    return candidates[:12]


def _source_url(row: dict[str, Any]) -> str | None:
    for key in ("final_url", "fetched_url", "canonical_url", "original_url", "normalized_url"):
        url = str(row.get(key) or "").strip()
        if _is_http_url(url):
            return url
    return None


def _is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
