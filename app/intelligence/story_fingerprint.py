from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qs, urlparse, urlunparse

FINGERPRINT_VERSION = "story-fingerprint-v1"

STOPWORDS = {
    "about", "after", "also", "and", "are", "best", "but", "can", "com", "for", "from", "get",
    "has", "have", "how", "into", "its", "new", "not", "online", "our", "the", "this", "to",
    "with", "your", "you", "ein", "eine", "mit", "und", "der", "die", "das", "para", "con",
    "los", "las", "por", "una", "um", "como", "gratis", "free",
}

CATEGORY_TERMS = {
    "education": {"course", "courses", "certificate", "certificates", "career", "learn", "training", "kurs", "kurse", "zertifikat", "cursos", "certificado"},
    "finance": {"loan", "loans", "credit", "finance", "financing", "mortgage", "bank", "financiamento", "credito", "seguro"},
    "automotive": {"car", "cars", "auto", "automobile", "vehicle", "carro", "automoveis"},
    "health": {"health", "medical", "medicine", "dental", "insurance", "care"},
    "jobs": {"job", "jobs", "hiring", "salary", "career", "work", "remote"},
    "games": {"game", "games", "play", "app", "download"},
}

ACTION_TERMS = {
    "learn": {"course", "courses", "learn", "training", "certificate", "zertifikat", "cursos", "certificado"},
    "buy": {"buy", "shop", "purchase", "comprar"},
    "apply": {"apply", "application", "loan", "credit"},
    "guide": {"guide", "guia", "how", "como"},
    "compare": {"compare", "best", "top"},
}

LOCATION_TERMS = {
    "australia", "brazil", "canada", "germany", "india", "mexico", "spain", "uk", "united kingdom",
    "united states", "usa", "us",
}

TRACKING_QUERY_KEYS = {"gclid", "fbclid", "msclkid", "dclid"}
DATE_PATTERNS = (
    re.compile(r"\b(20[0-9]{2})[-/](0?[1-9]|1[0-2])[-/](0?[1-9]|[12][0-9]|3[01])\b"),
    re.compile(r"\b(0?[1-9]|[12][0-9]|3[01])[-/](0?[1-9]|1[0-2])[-/](20[0-9]{2})\b"),
)


@dataclass(frozen=True)
class StoryFingerprint:
    normalized_title: str
    source_language: str | None
    category: str
    event_action: str | None
    location: str | None
    event_date: date | None
    entity_signature: tuple[str, ...]
    keyword_signature: tuple[str, ...]
    content_fingerprint: str | None
    fingerprint_hash: str
    fingerprint_version: str = FINGERPRINT_VERSION


def normalize_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", value or "").casefold()
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^\w\s]+", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def canonicalize_url(value: str | None) -> str:
    try:
        parsed = urlparse(value or "")
    except ValueError:
        return ""
    if parsed.scheme not in {"http", "https"}:
        return ""
    query = parse_qs(parsed.query, keep_blank_values=True)
    clean_query = {
        key: values
        for key, values in query.items()
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_QUERY_KEYS
    }
    encoded = "&".join(f"{key}={value}" for key in sorted(clean_query) for value in clean_query[key])
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/") or "/", "", encoded, ""))


def source_title(row: dict) -> str:
    for key in ("page_title", "h1", "meta_description"):
        value = re.sub(r"\s+", " ", str(row.get(key) or "")).strip()
        if value:
            return re.split(r"\s+[|-]\s+", value, maxsplit=1)[0].strip() or value
    return "Untitled story"


def keyword_signature(*values: str | None) -> tuple[str, ...]:
    counts: dict[str, int] = {}
    for value in values:
        for token in normalize_text(value).split():
            if len(token) < 4 or token in STOPWORDS or token.isdigit():
                continue
            counts[token] = counts.get(token, 0) + 1
    ranked = sorted(counts, key=lambda token: (-counts[token], token))
    return tuple(ranked[:14])


def entity_signature(*values: str | None) -> tuple[str, ...]:
    entities: set[str] = set()
    for value in values:
        raw = unicodedata.normalize("NFKC", value or "")
        for match in re.finditer(r"\b(?:[A-Z][\wÀ-ÖØ-öø-ÿ]+(?:\s+[A-Z][\wÀ-ÖØ-öø-ÿ]+){0,3}|[A-Z0-9]{2,})\b", raw):
            token = normalize_text(match.group(0))
            if token and token not in STOPWORDS and len(token) > 2:
                entities.add(token)
        for number in re.findall(r"\b\d{2,4}\b", raw):
            entities.add(number)
    return tuple(sorted(entities)[:16])


def detect_category(keywords: tuple[str, ...]) -> str:
    keyword_set = set(keywords)
    best = ("other", 0)
    for category, terms in CATEGORY_TERMS.items():
        score = len(keyword_set & terms)
        if score > best[1]:
            best = (category, score)
    return best[0]


def detect_action(keywords: tuple[str, ...]) -> str | None:
    keyword_set = set(keywords)
    best = (None, 0)
    for action, terms in ACTION_TERMS.items():
        score = len(keyword_set & terms)
        if score > best[1]:
            best = (action, score)
    return best[0]


def detect_location(text: str) -> str | None:
    normalized = normalize_text(text)
    for location in sorted(LOCATION_TERMS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(location)}\b", normalized):
            return location
    return None


def detect_event_date(text: str) -> date | None:
    for pattern in DATE_PATTERNS:
        match = pattern.search(text or "")
        if not match:
            continue
        parts = [int(part) for part in match.groups()]
        try:
            if len(str(parts[0])) == 4:
                return date(parts[0], parts[1], parts[2])
            return date(parts[2], parts[1], parts[0])
        except ValueError:
            continue
    return None


def story_slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", normalize_text(value)).strip("-")
    return slug[:80] or "untitled-story"


def fingerprint_hash(parts: list[str]) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def build_story_fingerprint(row: dict) -> StoryFingerprint:
    title = source_title(row)
    body = " ".join(
        str(row.get(key) or "")
        for key in ("page_title", "h1", "meta_description", "normalized_text")
    )
    normalized_title = normalize_text(title)
    keywords = keyword_signature(title, row.get("h1"), row.get("meta_description"), row.get("normalized_text"))
    entities = entity_signature(title, row.get("h1"), row.get("meta_description"))
    category = detect_category(keywords)
    event_action = detect_action(keywords)
    location = detect_location(body)
    event_date = detect_event_date(body)
    content_fingerprint = row.get("content_fingerprint")
    identity_parts = [
        normalized_title,
        category,
        event_action or "",
        location or "",
        event_date.isoformat() if event_date else "",
        ",".join(entities),
        ",".join(keywords),
        str(content_fingerprint or ""),
    ]
    return StoryFingerprint(
        normalized_title=normalized_title,
        source_language=(row.get("source_language") or None),
        category=category,
        event_action=event_action,
        location=location,
        event_date=event_date,
        entity_signature=entities,
        keyword_signature=keywords,
        content_fingerprint=content_fingerprint,
        fingerprint_hash=fingerprint_hash(identity_parts),
    )
