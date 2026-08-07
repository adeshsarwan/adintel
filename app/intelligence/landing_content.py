from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Callable

import httpx

from app.db.connection import connect

FetchResult = tuple[str | None, int | None, str | None, str | None]
Fetcher = Callable[[str, float], FetchResult]

MAX_TEXT_CHARS = 12000
BOILERPLATE_PATTERNS = (
    re.compile(r"^(accept|reject|manage|allow) (all )?(cookies|preferences)$", re.I),
    re.compile(r"^(privacy policy|terms( of use)?|cookie policy|subscribe|sign in|log in)$", re.I),
    re.compile(r"^copyright\b", re.I),
)


@dataclass(frozen=True)
class LandingCapture:
    fetched_url: str
    final_url: str | None
    http_status: int | None
    source_language: str | None
    page_title: str | None
    meta_description: str | None
    h1: str | None
    canonical_url: str | None
    normalized_text: str | None
    content_fingerprint: str | None
    capture_status: str
    error_message: str | None = None


class _LandingHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang: str | None = None
        self.title_parts: list[str] = []
        self.h1_parts: list[str] = []
        self.meta_description: str | None = None
        self.canonical_url: str | None = None
        self.visible_chunks: list[str] = []
        self._skip_depth = 0
        self._in_title = False
        self._h1_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {k.lower(): (v or "") for k, v in attrs}
        tag = tag.lower()
        if tag == "html" and attrs_dict.get("lang") and not self.lang:
            self.lang = attrs_dict["lang"].strip()[:32] or None
        if tag in {"script", "style", "noscript", "svg", "canvas"}:
            self._skip_depth += 1
        if tag == "title":
            self._in_title = True
        if tag == "h1" and not self.h1_parts:
            self._h1_depth += 1
        if tag == "meta":
            name = (attrs_dict.get("name") or attrs_dict.get("property") or "").lower()
            if name in {"description", "og:description", "twitter:description"} and attrs_dict.get("content"):
                self.meta_description = self.meta_description or attrs_dict["content"].strip()
        if tag == "link" and "canonical" in (attrs_dict.get("rel") or "").lower():
            self.canonical_url = self.canonical_url or attrs_dict.get("href") or None

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript", "svg", "canvas"} and self._skip_depth:
            self._skip_depth -= 1
        if tag == "title":
            self._in_title = False
        if tag == "h1" and self._h1_depth:
            self._h1_depth -= 1

    def handle_data(self, data: str) -> None:
        text = _collapse_ws(data)
        if not text:
            return
        if self._in_title:
            self.title_parts.append(text)
        if self._h1_depth:
            self.h1_parts.append(text)
        if not self._skip_depth and not _is_boilerplate_chunk(text):
            self.visible_chunks.append(text)


def _collapse_ws(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _is_boilerplate_chunk(value: str) -> bool:
    text = _collapse_ws(value)
    if len(text) <= 1:
        return True
    return any(pattern.search(text) for pattern in BOILERPLATE_PATTERNS)


def normalize_visible_text(chunks: list[str]) -> str:
    seen: set[str] = set()
    kept: list[str] = []
    for chunk in chunks:
        clean = _collapse_ws(chunk)
        if not clean:
            continue
        key = clean.casefold()
        if key in seen:
            continue
        seen.add(key)
        kept.append(clean)
        if sum(len(part) + 1 for part in kept) >= MAX_TEXT_CHARS:
            break
    return _collapse_ws(" ".join(kept))[:MAX_TEXT_CHARS]


def content_fingerprint(*parts: str | None) -> str | None:
    evidence = _collapse_ws(" ".join(part or "" for part in parts))
    if not evidence:
        return None
    return hashlib.sha256(evidence.casefold().encode("utf-8")).hexdigest()


def parse_html_evidence(fetched_url: str, final_url: str | None, http_status: int | None, html: str) -> LandingCapture:
    parser = _LandingHTMLParser()
    parser.feed(html or "")
    page_title = _collapse_ws(" ".join(parser.title_parts)) or None
    h1 = _collapse_ws(" ".join(parser.h1_parts)) or None
    meta_description = _collapse_ws(parser.meta_description) or None
    normalized_text = normalize_visible_text(parser.visible_chunks) or None
    fingerprint = content_fingerprint(page_title, h1, meta_description, normalized_text)
    status = "captured" if fingerprint else "empty"
    return LandingCapture(
        fetched_url=fetched_url,
        final_url=final_url,
        http_status=http_status,
        source_language=parser.lang,
        page_title=page_title,
        meta_description=meta_description,
        h1=h1,
        canonical_url=_collapse_ws(parser.canonical_url) or None,
        normalized_text=normalized_text,
        content_fingerprint=fingerprint,
        capture_status=status,
    )


def default_fetcher(url: str, timeout: float) -> FetchResult:
    with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": "AdIntelBot/2.0"}) as client:
        response = client.get(url)
        return str(response.url), response.status_code, response.text, None


def capture_url(url: str, *, fetcher: Fetcher = default_fetcher, timeout: float = 8.0) -> LandingCapture:
    try:
        final_url, status_code, body, error = fetcher(url, timeout)
        if error:
            raise RuntimeError(error)
        if status_code is not None and status_code >= 400:
            return LandingCapture(
                fetched_url=url,
                final_url=final_url,
                http_status=status_code,
                source_language=None,
                page_title=None,
                meta_description=None,
                h1=None,
                canonical_url=None,
                normalized_text=None,
                content_fingerprint=None,
                capture_status="failed",
                error_message=f"HTTP {status_code}",
            )
        return parse_html_evidence(url, final_url, status_code, body or "")
    except Exception as exc:
        return LandingCapture(
            fetched_url=url,
            final_url=None,
            http_status=None,
            source_language=None,
            page_title=None,
            meta_description=None,
            h1=None,
            canonical_url=None,
            normalized_text=None,
            content_fingerprint=None,
            capture_status="failed",
            error_message=str(exc)[:500],
        )


def capture_landing_content(
    scan_run_id: int,
    advertiser_id: str,
    *,
    fetcher: Fetcher = default_fetcher,
    timeout: float = 8.0,
    max_pages: int | None = None,
) -> dict[str, int]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT l.advertiser_id,l.landing_key,l.original_url,l.normalized_url
               FROM pi_v2_landing_observations o
               JOIN pi_v2_landing_pages l ON l.advertiser_id=o.advertiser_id AND l.landing_key=o.landing_key
               WHERE o.scan_run_id=%s AND o.advertiser_id=%s
               ORDER BY l.last_seen_at DESC,l.landing_key""",
            (scan_run_id, advertiser_id),
        )
        landings = cur.fetchall()
        if max_pages is not None:
            landings = landings[:max_pages]

    completed = 0
    failed = 0
    empty = 0
    for landing in landings:
        url = landing["original_url"] or landing["normalized_url"]
        capture = capture_url(url, fetcher=fetcher, timeout=timeout)
        if capture.capture_status == "captured":
            completed += 1
        elif capture.capture_status == "empty":
            empty += 1
        else:
            failed += 1
        _persist_capture(scan_run_id, advertiser_id, landing["landing_key"], capture)

    return {
        "total": len(landings),
        "completed": completed,
        "failed": failed,
        "warnings": failed + empty,
        "empty": empty,
    }


def _persist_capture(scan_run_id: int, advertiser_id: str, landing_key: str, capture: LandingCapture) -> None:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO pi_v2_landing_content(
                 advertiser_id,landing_key,scan_run_id,fetched_url,final_url,http_status,source_language,page_title,
                 meta_description,h1,canonical_url,normalized_text,content_fingerprint,capture_status,error_message
               ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(scan_run_id,advertiser_id,landing_key) DO UPDATE SET
                 fetched_url=EXCLUDED.fetched_url,final_url=EXCLUDED.final_url,http_status=EXCLUDED.http_status,
                 source_language=EXCLUDED.source_language,page_title=EXCLUDED.page_title,
                 meta_description=EXCLUDED.meta_description,h1=EXCLUDED.h1,canonical_url=EXCLUDED.canonical_url,
                 normalized_text=EXCLUDED.normalized_text,content_fingerprint=EXCLUDED.content_fingerprint,
                 capture_status=EXCLUDED.capture_status,error_message=EXCLUDED.error_message,
                 captured_at=now(),updated_at=now()""",
            (
                advertiser_id,
                landing_key,
                scan_run_id,
                capture.fetched_url,
                capture.final_url,
                capture.http_status,
                capture.source_language,
                capture.page_title,
                capture.meta_description,
                capture.h1,
                capture.canonical_url,
                capture.normalized_text,
                capture.content_fingerprint,
                capture.capture_status,
                capture.error_message,
            ),
        )
        cur.execute(
            """UPDATE pi_v2_landing_pages SET capture_status=%s,updated_at=now()
               WHERE advertiser_id=%s AND landing_key=%s""",
            (capture.capture_status, advertiser_id, landing_key),
        )
        conn.commit()
