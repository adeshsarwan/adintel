from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import traceback
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse, urlunparse

from app.config import env
from app.db.connection import connect
from app.intelligence.asset_selection import select_primary_assets
from app.intelligence.campaign_engine import run_campaign_engine
from app.crawler.service import (
    cached_fetcher,
    crawl_scan_landings,
    default_country,
    landing_crawl_enabled,
)
from app.intelligence.landing_content import capture_landing_content, default_fetcher
from app.intelligence.story_engine import run_story_engine
from app.intelligence.story_generation_service import generate_story_ids
from app.intelligence.topic_engine import run_topic_engine
from app.publishing.publication_service import publish_story_ids

STAGES = [
    ("discovery", "Discovery"),
    ("metadata", "Metadata"),
    ("landing", "Landing URLs"),
    ("media_source", "Media sources"),
    ("asset_selection", "Asset selection"),
    ("landing_crawl", "Landing crawl & ad stack"),
    ("landing_content", "Landing content"),
    ("story_engine", "Stories"),
    ("story_generation", "Story generation"),
    ("vexulor_publish", "Vexulor publishing"),
    ("media_download", "Media download"),
    ("video_intelligence", "Video intelligence"),
    ("topic_engine", "Topics"),
    ("campaign_engine", "Campaigns"),
    ("lifecycle", "Lifecycle"),
]

def story_pipeline_enabled() -> bool:
    """AI story writing and Vexulor publishing. Off unless PI_STORY_PIPELINE=1."""
    return (env("PI_STORY_PIPELINE", "0") or "0").strip().lower() in {"1", "true", "yes", "on"}


ADVERTISER_RE = re.compile(r"\bAR[0-9A-Za-z_-]{8,}\b")
CREATIVE_PATH_RE = re.compile(r"/creative/(CR[0-9A-Za-z_-]{8,})(?:[/?#]|$)", re.IGNORECASE)


REDIRECT_QUERY_KEYS = {"url", "q", "target", "destination", "dest", "adurl", "redirect", "redirect_url", "u"}
CTA_TERMS = (
    "visit", "website", "learn more", "shop", "apply", "get started", "read more",
    "play", "download", "sign up", "book", "view", "open", "continue",
)
GOOGLE_INTERFACE_HOSTS = {
    "adstransparency.google.com", "accounts.google.com", "support.google.com",
    "policies.google.com", "myaccount.google.com", "about.google", "safety.google",
    "blog.google", "www.blog.google",
}


def _is_google_interface_host(host: str) -> bool:
    host = (host or "").lower().split(":", 1)[0].strip(".")
    if not host:
        return True
    if host in GOOGLE_INTERFACE_HOSTS:
        return True
    if host.endswith(".adstransparency.google.com") or host.endswith(".accounts.google.com"):
        return True
    if host in {"google.com", "www.google.com"} or re.fullmatch(r"(?:www\.)?google\.[a-z.]{2,}", host):
        return True
    if host.endswith(".gstatic.com") or host.endswith(".googleusercontent.com"):
        return True
    return False


def _unwrap_destination(value: str) -> str:
    candidate = (value or "").strip()
    for _ in range(4):
        try:
            parsed = urlparse(candidate)
        except ValueError:
            return ""
        if parsed.scheme not in {"http", "https"}:
            return ""
        query = parse_qs(parsed.query, keep_blank_values=True)
        nested = None
        for key, values in query.items():
            if key.lower() in REDIRECT_QUERY_KEYS and values:
                decoded = unquote(values[0]).strip()
                if decoded.startswith(("http://", "https://")):
                    nested = decoded
                    break
        if not nested:
            return candidate
        candidate = nested
    return candidate


def _landing_pair(value: str) -> tuple[str, str]:
    """Return (normalized, raw) for an advertiser destination, or ("", "").

    ``raw`` is the destination after unwrapping Google's redirect wrappers but
    before any cleaning, so utm_*, gclid, fbclid and feed/campaign parameters
    survive for later analysis. ``normalized`` stays the stable identity key.
    """
    unwrapped = _unwrap_destination(value)
    normalized = normalize_url(unwrapped) if unwrapped else ""
    if not normalized:
        return "", ""
    host = urlparse(normalized).netloc
    if _is_google_interface_host(host):
        return "", ""
    return normalized, unwrapped.strip()


def _valid_landing(value: str) -> str:
    return _landing_pair(value)[0]


def _valid_creative_id(value: str) -> bool:
    return bool(re.fullmatch(r"CR[0-9A-Za-z_-]{8,}", value or "", re.IGNORECASE))


def _remember_raw(raw_by_landing: dict[str, str], normalized: str, raw: str) -> None:
    # Keep the longest raw form seen: it carries the most tracking parameters.
    current = raw_by_landing.get(normalized)
    if raw and (current is None or len(raw) > len(current)):
        raw_by_landing[normalized] = raw


def _extract_detail_evidence(detail: Any, raw_by_landing: dict[str, str] | None = None) -> tuple[list[str], list[str], str]:
    if raw_by_landing is None:
        raw_by_landing = {}
    landing_candidates: set[str] = set()
    media_candidates: set[str] = set()
    format_hint = "image"

    frames = [detail, *detail.frames]
    seen_frames: set[int] = set()
    for frame in frames:
        marker = id(frame)
        if marker in seen_frames:
            continue
        seen_frames.add(marker)
        try:
            links = frame.locator("a[href]").evaluate_all(
                """els => els.map(e => ({
                    href: e.href || '',
                    text: (e.innerText || '').trim(),
                    aria: e.getAttribute('aria-label') || '',
                    title: e.getAttribute('title') || '',
                    rel: e.getAttribute('rel') || '',
                    target: e.getAttribute('target') || ''
                }))"""
            )
            for item in links:
                label = " ".join(str(item.get(k) or "") for k in ("text", "aria", "title")).lower()
                href = item.get("href") or ""
                candidate, raw = _landing_pair(href)
                if not candidate:
                    continue
                # Prefer explicit CTA links. External advertiser links are accepted only when
                # they are visibly interactive or open outside the transparency shell.
                if any(term in label for term in CTA_TERMS) or item.get("target") == "_blank" or "nofollow" in (item.get("rel") or ""):
                    landing_candidates.add(candidate)
                    _remember_raw(raw_by_landing, candidate, raw)

            attrs = frame.locator("[data-url],[data-href],[data-destination],[data-click-url]").evaluate_all(
                """els => els.flatMap(e => ['data-url','data-href','data-destination','data-click-url']
                    .map(k => e.getAttribute(k)).filter(Boolean))"""
            )
            for value in attrs:
                candidate, raw = _landing_pair(value)
                if candidate:
                    landing_candidates.add(candidate)
                    _remember_raw(raw_by_landing, candidate, raw)

            media = frame.locator("img[src],video[src],source[src]").evaluate_all(
                """els => els.map(e => ({
                    src: e.currentSrc || e.src || '',
                    width: e.videoWidth || e.naturalWidth || e.clientWidth || 0,
                    height: e.videoHeight || e.naturalHeight || e.clientHeight || 0,
                    tag: e.tagName.toLowerCase()
                }))"""
            )
            for item in media:
                src = item.get("src") or ""
                if not src.startswith(("http://", "https://")):
                    continue
                width = int(item.get("width") or 0)
                height = int(item.get("height") or 0)
                tag = item.get("tag") or ""
                if tag in {"video", "source"}:
                    format_hint = "video"
                    media_candidates.add(src)
                elif width >= 180 and height >= 120:
                    media_candidates.add(src)
        except Exception:
            continue

    return sorted(landing_candidates), sorted(media_candidates), format_hint


@dataclass(frozen=True)
class ScanOptions:
    advertiser_input: str
    region: str = "anywhere"
    ad_limit: int = 50
    fetch_detail_pages: bool = True
    decode_creative_previews: bool = True
    continue_pipeline: bool = False
    headless: bool = True


def normalize_region(value: str | None) -> str:
    region = (value or "anywhere").strip()
    if not region or region.lower() in {"anywhere", "all", "global", "worldwide"}:
        return "anywhere"
    return region.upper()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_advertiser(value: str) -> tuple[str, str]:
    value = value.strip()
    match = ADVERTISER_RE.search(value)
    if not match:
        raise ValueError("Enter a valid advertiser ID or Google Ads Transparency URL.")
    advertiser_id = match.group(0)
    return advertiser_id, f"https://adstransparency.google.com/advertiser/{advertiser_id}"


def normalize_url(value: str) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"}:
        return ""
    query = parse_qs(parsed.query, keep_blank_values=True)
    for key in list(query):
        if key.lower().startswith("utm_") or key.lower() in {"gclid", "fbclid"}:
            query.pop(key, None)
    clean_query = "&".join(f"{k}={v}" for k in sorted(query) for v in query[k])
    path = parsed.path or "/"
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path.rstrip("/") or "/", "", clean_query, ""))


def landing_key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def source_hash(advertiser_id: str, started_at: datetime) -> str:
    return hashlib.sha256(f"live:{advertiser_id}:{started_at.isoformat()}".encode()).hexdigest()


def start_scan(options: ScanOptions) -> int:
    advertiser_id, _ = parse_advertiser(options.advertiser_input)
    started = utcnow()
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO pi_v2_advertisers(advertiser_id,status,first_seen_at,last_seen_at)
               VALUES(%s,'active',%s,%s)
               ON CONFLICT(advertiser_id) DO UPDATE SET status='active',last_seen_at=EXCLUDED.last_seen_at,updated_at=now()""",
            (advertiser_id, started, started),
        )
        cur.execute(
            """INSERT INTO pi_v2_scan_runs(advertiser_id,status,scanned_at,source_sha256,requested_limit,started_at,
                    region,fetch_detail_pages,decode_creative_previews,continue_pipeline,options)
               VALUES(%s,'queued',%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) RETURNING id""",
            (advertiser_id, started, source_hash(advertiser_id, started), options.ad_limit, started,
             normalize_region(options.region), options.fetch_detail_pages, options.decode_creative_previews,
             options.continue_pipeline, json.dumps({"headless": options.headless})),
        )
        scan_id = cur.fetchone()["id"]
        for key, label in STAGES:
            cur.execute(
                """INSERT INTO pi_v2_pipeline_stage_runs(scan_run_id,stage_key,stage_label,status)
                   VALUES(%s,%s,%s,'pending')""", (scan_id, key, label)
            )
        conn.commit()
    thread = threading.Thread(target=_run_scan, args=(scan_id, options), daemon=True, name=f"pi-scan-{scan_id}")
    thread.start()
    return scan_id


def _stage(scan_id: int, key: str, *, status: str | None = None, total: int | None = None,
           completed: int | None = None, failed: int | None = None, warnings: int | None = None,
           message: str | None = None, active_workers: int | None = None) -> None:
    updates: list[str] = ["updated_at=now()"]
    params: list[Any] = []
    if status is not None:
        updates.append("status=%s"); params.append(status)
        if status == "running": updates.append("started_at=COALESCE(started_at,now())")
        if status in {"completed", "completed_with_warnings", "failed", "warning", "skipped", "not_configured"}:
            updates.extend(["finished_at=now()", "elapsed_seconds=EXTRACT(EPOCH FROM (now()-COALESCE(started_at,now())))"])
    for column, value in [("items_total", total), ("items_completed", completed), ("items_failed", failed),
                          ("items_warning", warnings), ("last_message", message), ("workers_active", active_workers)]:
        if value is not None: updates.append(f"{column}=%s"); params.append(value)
    params.extend([scan_id, key])
    with connect() as conn, conn.cursor() as cur:
        cur.execute(f"UPDATE pi_v2_pipeline_stage_runs SET {', '.join(updates)} WHERE scan_run_id=%s AND stage_key=%s", params)
        conn.commit()


def _run_scan(scan_id: int, options: ScanOptions) -> None:
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE pi_v2_scan_runs SET status='running',updated_at=now() WHERE id=%s", (scan_id,)); conn.commit()
        advertiser_id, advertiser_url = parse_advertiser(options.advertiser_input)
        _stage(scan_id, "discovery", status="running", total=options.ad_limit, message="Opening Google Ads Transparency advertiser page", active_workers=1)
        records = _collect_live(advertiser_url, options, scan_id)
        _stage(scan_id, "discovery", status="completed", total=len(records), completed=len(records), message=f"Discovered {len(records)} creative records", active_workers=0)
        _persist_records(scan_id, advertiser_id, records, options)
        warning_count = 0
        missing_processors = []
        if options.continue_pipeline:
            story_engine_result: dict[str, Any] = {}
            story_generation_result: dict[str, Any] = {}
            warning_count += _run_downstream_stage(
                scan_id,
                "asset_selection",
                lambda: select_primary_assets(scan_id, advertiser_id),
                lambda result: f"Selected primary assets for {result['completed']}/{result['total']} creatives",
            )
            crawl_cache: dict = {}
            crawl_country = default_country(options.region)
            if landing_crawl_enabled():
                warning_count += _run_downstream_stage(
                    scan_id,
                    "landing_crawl",
                    lambda: crawl_scan_landings(
                        scan_id,
                        advertiser_id,
                        country=crawl_country,
                        cache=crawl_cache,
                        progress=lambda done, total, failed: _stage(
                            scan_id, "landing_crawl", total=total, completed=done, failed=failed,
                            message=f"Crawled {done}/{total} landing pages as a {crawl_country or 'default'} visitor",
                        ),
                    ),
                    lambda result: (
                        f"Crawled {result['completed']}/{result['total']} landing pages "
                        f"({result.get('country') or 'no country'}); {result['with_gpt']} with Ad Manager, "
                        f"{result['with_prebid']} with Prebid, {result['with_bids']} with visible bids"
                    ),
                    non_blocking=True,
                )
            else:
                _stage(scan_id, "landing_crawl", status="skipped", message="PI_LANDING_CRAWL is off")
            warning_count += _run_downstream_stage(
                scan_id,
                "landing_content",
                lambda: capture_landing_content(scan_id, advertiser_id, fetcher=cached_fetcher(crawl_cache, default_fetcher)),
                lambda result: f"Captured content for {result['completed']}/{result['total']} landing pages",
            )
            warning_count += _run_downstream_stage(
                scan_id,
                "story_engine",
                lambda: _capture_result(story_engine_result, run_story_engine(scan_id, advertiser_id)),
                lambda result: (
                    f"Mapped {result['mapped']} landing pages to canonical stories; "
                    f"{result['reused']} reused, {result['new']} new"
                ),
            )
            if story_pipeline_enabled():
                warning_count += _run_downstream_stage(
                    scan_id,
                    "story_generation",
                    lambda: _capture_result(
                        story_generation_result,
                        generate_story_ids(
                            [int(story_id) for story_id in story_engine_result.get("new_story_ids", [])],
                            require_api_key=False,
                        ),
                    ),
                    lambda result: _story_generation_message(result),
                    non_blocking=True,
                )
                warning_count += _run_downstream_stage(
                    scan_id,
                    "vexulor_publish",
                    lambda: publish_story_ids(
                        [
                            int(item["story_id"])
                            for item in story_generation_result.get("stories", [])
                            if item.get("status") in {"generated", "skipped"}
                        ],
                        commit_message=(
                            "publish(scan): "
                            f"run {scan_id} with "
                            f"{sum(1 for item in story_generation_result.get('stories', []) if item.get('status') in {'generated', 'skipped'})} stories"
                        ),
                    ),
                    lambda result: _vexulor_publish_message(result),
                    non_blocking=True,
                )
            else:
                for key in ("story_generation", "vexulor_publish"):
                    _stage(scan_id, key, status="skipped",
                           message="Story writing and publishing are off (PI_STORY_PIPELINE=0)")
            for key in ("media_download", "video_intelligence"):
                missing_processors.append(key)
                _stage(scan_id, key, status="not_configured", total=0, completed=0,
                       message="Enrichment processor not configured; downstream intelligence can still run")
            warning_count += _run_downstream_stage(
                scan_id,
                "topic_engine",
                lambda: run_topic_engine(scan_id, advertiser_id),
                lambda result: f"Derived {result['completed']} canonical topics from {result['total']} captured landing pages",
            )
            warning_count += _run_downstream_stage(
                scan_id,
                "campaign_engine",
                lambda: run_campaign_engine(scan_id, advertiser_id),
                lambda result: f"Derived {result['completed']} advertiser campaign families from {result.get('creatives', result['creative_links'])} creatives",
            )
        else:
            for key in ("asset_selection", "landing_crawl", "landing_content", "story_engine", "story_generation", "vexulor_publish", "media_download", "video_intelligence", "topic_engine", "campaign_engine"):
                _stage(scan_id, key, status="skipped", message="Downstream pipeline disabled for this scan")
        _update_lifecycle(scan_id, advertiser_id)
        final_status = "completed_with_warnings" if missing_processors or warning_count else "completed"
        warning_message = (
            "Evidence collection completed; enrichment processors were not configured: "
            + ", ".join(missing_processors)
            if missing_processors else None
        )
        with connect() as conn, conn.cursor() as cur:
            cur.execute("""UPDATE pi_v2_scan_runs SET status=%s,error_message=%s,warning_count=%s,finished_at=now(),
                elapsed_seconds=EXTRACT(EPOCH FROM (now()-started_at)),updated_at=now() WHERE id=%s""",
                (final_status, warning_message, warning_count + len(missing_processors), scan_id)); conn.commit()
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        with connect() as conn, conn.cursor() as cur:
            cur.execute("""UPDATE pi_v2_scan_runs SET status='failed',error_message=%s,finished_at=now(),
                elapsed_seconds=EXTRACT(EPOCH FROM (now()-started_at)),updated_at=now() WHERE id=%s""", (message, scan_id));
            cur.execute("""UPDATE pi_v2_pipeline_stage_runs SET status=CASE WHEN status='running' THEN 'failed' ELSE status END,
                last_message=CASE WHEN status='running' THEN %s ELSE last_message END,finished_at=CASE WHEN status='running' THEN now() ELSE finished_at END,
                updated_at=now() WHERE scan_run_id=%s""", (message, scan_id)); conn.commit()
        print(traceback.format_exc())


def _capture_result(target: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    target.clear()
    target.update(result)
    return result


def _story_generation_message(result: dict[str, Any]) -> str:
    total = int(result.get("total") or result.get("requested") or 0)
    generated = int(result.get("generated") or 0)
    failed = int(result.get("failed") or 0)
    pending = int(result.get("pending") or 0)
    if pending and not generated and not failed:
        return f"No OPENAI_API_KEY configured; {pending} stories left pending"
    if failed:
        return f"Generated {generated}/{total} new stories; {failed} generation failures"
    return f"Generated {generated}/{total} new stories"


def _vexulor_publish_message(result: dict[str, Any]) -> str:
    total = int(result.get("total") or result.get("requested") or 0)
    published = int(result.get("published") or 0)
    failed = int(result.get("failed") or 0)
    if total == 0:
        return "No generated stories eligible for Vexulor publishing"
    if failed:
        return f"Published {published}/{total} generated stories to Vexulor; {failed} verification or publishing failures"
    return f"Published {published}/{total} generated stories to Vexulor"


def _run_downstream_stage(
    scan_id: int,
    key: str,
    processor: Any,
    message_builder: Any,
    *,
    non_blocking: bool = False,
) -> int:
    _stage(scan_id, key, status="running", message="Running deterministic intelligence processor", active_workers=1)
    try:
        result = processor()
    except Exception as exc:
        if not non_blocking:
            raise
        message = f"{type(exc).__name__}: {exc}"
        _stage(
            scan_id,
            key,
            status="failed",
            total=0,
            completed=0,
            failed=1,
            warnings=1,
            message=message[:500],
            active_workers=0,
        )
        return 1
    warnings = int(result.get("warnings") or 0)
    failed = int(result.get("failed") or 0)
    status = "completed_with_warnings" if warnings or failed else "completed"
    _stage(
        scan_id,
        key,
        status=status,
        total=int(result.get("total") or 0),
        completed=int(result.get("completed") or 0),
        failed=failed,
        warnings=warnings,
        message=message_builder(result),
        active_workers=0,
    )
    return warnings + failed


def _collect_live(advertiser_url: str, options: ScanOptions, scan_id: int) -> list[dict[str, Any]]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is not installed. Run: pip install -r requirements.txt && playwright install chromium") from exc

    region_url = f"{advertiser_url}?region={normalize_region(options.region)}"
    found: dict[str, dict[str, Any]] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=options.headless)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="en-US")
        page = context.new_page()
        page.goto(region_url, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(3500)
        stagnant = 0
        while len(found) < options.ad_limit and stagnant < 7:
            hrefs = page.locator("a[href*='/creative/']").evaluate_all("els => els.map(e => e.href)")
            before = len(found)
            for href in hrefs:
                match = CREATIVE_PATH_RE.search(href or "")
                if not match:
                    continue
                candidate = match.group(1).upper()
                if not _valid_creative_id(candidate):
                    continue
                clean_detail = (href or "").split("#", 1)[0]
                found.setdefault(candidate, {
                    "creative_id": candidate,
                    "detail_url": clean_detail,
                    "format": None,
                    "landing_urls": [],
                    "media_urls": [],
                })
                if len(found) >= options.ad_limit:
                    break
            stagnant = stagnant + 1 if len(found) == before else 0
            _stage(scan_id, "discovery", completed=len(found), message=f"Discovered {len(found)} of requested {options.ad_limit}")
            page.mouse.wheel(0, 7000)
            page.wait_for_timeout(1800)

        records = list(found.values())[: options.ad_limit]
        if options.fetch_detail_pages:
            _stage(scan_id, "metadata", status="running", total=len(records), completed=0, active_workers=1, message="Reading creative detail pages")
            _stage(scan_id, "landing", status="running", total=len(records), completed=0, active_workers=1, message="Resolving advertiser CTA destinations")
            _stage(scan_id, "media_source", status="running", total=len(records), completed=0, active_workers=1, message="Resolving creative media sources")
            for index, record in enumerate(records, start=1):
                detail = context.new_page()
                try:
                    detail.goto(record["detail_url"], wait_until="domcontentloaded", timeout=60000)
                    detail.wait_for_timeout(2200)
                    raw_by_landing: dict[str, str] = {}
                    landings, media, format_hint = _extract_detail_evidence(detail, raw_by_landing)
                    record["landing_urls"] = landings
                    record["landing_raw_urls"] = raw_by_landing
                    record["media_urls"] = media
                    record["format"] = format_hint
                    if not landings:
                        record["landing_warning"] = "No advertiser CTA destination found"
                except Exception as exc:
                    record["warning"] = str(exc)
                finally:
                    detail.close()

                warning_count = sum(1 for r in records if r.get("warning"))
                unique_landings = {url for r in records for url in r.get("landing_urls", [])}
                media_refs = {url for r in records for url in r.get("media_urls", [])}
                creatives_with_landing = sum(1 for r in records if r.get("landing_urls"))
                _stage(scan_id, "metadata", completed=index, warnings=warning_count, message=f"Processed {index}/{len(records)} details")
                _stage(scan_id, "landing", completed=index, warnings=index - creatives_with_landing, message=f"{creatives_with_landing} creatives with destinations; {len(unique_landings)} unique landing pages")
                _stage(scan_id, "media_source", completed=index, message=f"Resolved {len(media_refs)} unique media sources")

            unique_landings = {url for r in records for url in r.get("landing_urls", [])}
            creatives_with_landing = sum(1 for r in records if r.get("landing_urls"))
            for key in ("metadata", "landing", "media_source"):
                message = None
                warnings = sum(1 for r in records if r.get("warning"))
                if key == "landing":
                    warnings = len(records) - creatives_with_landing
                    message = f"{creatives_with_landing}/{len(records)} creatives resolved; {len(unique_landings)} unique landing pages"
                _stage(scan_id, key, status="completed", total=len(records), completed=len(records), warnings=warnings, message=message, active_workers=0)
        else:
            for key in ("metadata", "landing", "media_source"):
                _stage(scan_id, key, status="skipped", message="Detail-page fetching disabled")
        browser.close()
    return records

def _persist_records(scan_id: int, advertiser_id: str, records: list[dict[str, Any]], options: ScanOptions) -> None:
    observed = utcnow()
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT COALESCE(source_scan_id,id) AS source_scan_id FROM pi_v2_scan_runs WHERE id=%s", (scan_id,))
        source_scan_id = cur.fetchone()["source_scan_id"]
        unique_landing_urls: set[str] = set()
        for record in records:
            cid = record["creative_id"]
            cur.execute("""INSERT INTO pi_v2_creatives(advertiser_id,creative_id,detail_url,evidence_url,format,first_seen_at,last_seen_at,total_observations,first_source_scan_id,last_source_scan_id)
                VALUES(%s,%s,%s,%s,%s,%s,%s,1,%s,%s)
                ON CONFLICT(advertiser_id,creative_id) DO UPDATE SET detail_url=COALESCE(EXCLUDED.detail_url,pi_v2_creatives.detail_url),
                evidence_url=COALESCE(EXCLUDED.evidence_url,pi_v2_creatives.evidence_url),format=COALESCE(EXCLUDED.format,pi_v2_creatives.format),
                last_seen_at=EXCLUDED.last_seen_at,total_observations=pi_v2_creatives.total_observations+1,missing_consecutive_scans=0,
                latest_scan_status='observed',is_active=true,last_source_scan_id=EXCLUDED.last_source_scan_id,updated_at=now()""",
                (advertiser_id,cid,record.get("detail_url"),record.get("detail_url"),record.get("format"),observed,observed,source_scan_id,source_scan_id))
            cur.execute("""INSERT INTO pi_v2_creative_observations(scan_run_id,advertiser_id,source_scan_id,creative_id,observed_at,detail_url,format,status)
                VALUES(%s,%s,%s,%s,%s,%s,%s,'observed') ON CONFLICT DO NOTHING""",
                (scan_id,advertiser_id,source_scan_id,cid,observed,record.get("detail_url"),record.get("format")))
            raw_urls = record.get("landing_raw_urls") or {}
            for url in record.get("landing_urls", []):
                key = landing_key(url); parsed = urlparse(url); unique_landing_urls.add(url)
                raw_url = raw_urls.get(url) or url
                cur.execute("""INSERT INTO pi_v2_landing_pages(advertiser_id,landing_key,normalized_url,original_url,domain,path,capture_status,first_seen_at,last_seen_at,total_observations,first_source_scan_id,last_source_scan_id)
                    VALUES(%s,%s,%s,%s,%s,%s,'captured',%s,%s,1,%s,%s)
                    ON CONFLICT(advertiser_id,landing_key) DO UPDATE SET original_url=EXCLUDED.original_url,last_seen_at=EXCLUDED.last_seen_at,
                    total_observations=pi_v2_landing_pages.total_observations+1,missing_consecutive_scans=0,latest_scan_status='observed',is_active=true,
                    last_source_scan_id=EXCLUDED.last_source_scan_id,updated_at=now()""",
                    (advertiser_id,key,url,raw_url,parsed.netloc,parsed.path,observed,observed,source_scan_id,source_scan_id))
                cur.execute("""INSERT INTO pi_v2_landing_observations(scan_run_id,advertiser_id,source_scan_id,landing_key,observed_at,observed_url,normalized_url,status)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,'observed') ON CONFLICT DO NOTHING""",
                    (scan_id,advertiser_id,source_scan_id,key,observed,raw_url,url))
                cur.execute("""INSERT INTO pi_v2_landing_creative_links(advertiser_id,landing_key,creative_id,first_seen_at,last_seen_at,observation_count)
                    VALUES(%s,%s,%s,%s,%s,1) ON CONFLICT(advertiser_id,landing_key,creative_id) DO UPDATE SET
                    last_seen_at=EXCLUDED.last_seen_at,observation_count=pi_v2_landing_creative_links.observation_count+1,is_active=true,updated_at=now()""",
                    (advertiser_id,key,cid,observed,observed))
                cur.execute("""INSERT INTO pi_v2_landing_creative_observations(scan_run_id,advertiser_id,source_scan_id,landing_key,creative_id,observed_at)
                    VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""", (scan_id,advertiser_id,source_scan_id,key,cid,observed))
            for media_url in record.get("media_urls", []):
                asset_key = hashlib.sha256(media_url.encode()).hexdigest()
                asset_type = "video" if any(x in media_url.lower() for x in (".mp4", ".webm", "video")) else "image"
                cur.execute("""INSERT INTO pi_v2_assets(asset_key,advertiser_id,asset_type,source_url,storage_status,download_status,first_seen_at,last_seen_at)
                    VALUES(%s,%s,%s,%s,'remote','not_requested',%s,%s)
                    ON CONFLICT(asset_key) DO UPDATE SET last_seen_at=EXCLUDED.last_seen_at,updated_at=now()""",
                    (asset_key,advertiser_id,asset_type,media_url,observed,observed))
                cur.execute("""INSERT INTO pi_v2_creative_asset_links(advertiser_id,creative_id,asset_key,first_seen_at,last_seen_at)
                    VALUES(%s,%s,%s,%s,%s) ON CONFLICT(advertiser_id,creative_id,asset_key) DO UPDATE SET last_seen_at=EXCLUDED.last_seen_at,updated_at=now()""",
                    (advertiser_id,cid,asset_key,observed,observed))
        creatives_with_landing = sum(1 for record in records if record.get("landing_urls"))
        diagnostics = {
            "unique_landing_pages": len(unique_landing_urls),
            "creatives_with_landing": creatives_with_landing,
            "landing_extraction_failures": len(records) - creatives_with_landing,
            "unique_media_sources": len({url for record in records for url in record.get("media_urls", [])}),
        }
        cur.execute("""UPDATE pi_v2_scan_runs SET discovered_creatives=%s,discovered_landings=%s,
            options=COALESCE(options,'{}'::jsonb) || %s::jsonb,updated_at=now() WHERE id=%s""",
            (len(records), len(unique_landing_urls), json.dumps({"extraction_metrics": diagnostics}), scan_id))
        conn.commit()


def _update_lifecycle(scan_id: int, advertiser_id: str) -> None:
    _stage(scan_id, "lifecycle", status="running", message="Updating current and missing evidence state")
    grace = int(os.getenv("PI_MISSING_SCAN_GRACE", "3"))
    with connect() as conn, conn.cursor() as cur:
        for table, obs_table, key in [("pi_v2_creatives","pi_v2_creative_observations","creative_id"),("pi_v2_landing_pages","pi_v2_landing_observations","landing_key")]:
            cur.execute(f"""UPDATE {table} e SET missing_consecutive_scans=e.missing_consecutive_scans+1,
                latest_scan_status='missing',is_active=(e.missing_consecutive_scans+1 < %s),updated_at=now()
                WHERE e.advertiser_id=%s AND NOT EXISTS(SELECT 1 FROM {obs_table} o WHERE o.scan_run_id=%s AND o.advertiser_id=e.advertiser_id AND o.{key}=e.{key})""", (grace,advertiser_id,scan_id))
        conn.commit()
    _stage(scan_id, "lifecycle", status="completed", message="Lifecycle state updated")
