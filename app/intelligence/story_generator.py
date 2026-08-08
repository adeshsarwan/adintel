from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from typing import Protocol
from urllib.parse import urlparse

import httpx

from app.config import OPENAI_API_KEY_MESSAGE, env, openai_api_key_configured

ILLEGAL_JSON_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


@dataclass(frozen=True)
class StoryGenerationInput:
    source_title: str
    page_title: str | None
    h1: str | None
    meta_description: str | None
    cleaned_text: str | None
    source_url: str | None
    source_language: str | None
    extracted_metadata: dict
    external_resource_candidates: list[dict[str, str]] = field(default_factory=list)
    source_pages: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class StoryGenerationOutput:
    headline: str
    slug: str
    summary: str | None = None
    body: str | None = None
    deck: str | None = None
    brief: dict[str, object] = field(default_factory=dict)
    article: dict[str, object] = field(default_factory=dict)
    faq: list[dict[str, str]] = field(default_factory=list)
    pros: list[str] = field(default_factory=list)
    cons: list[str] = field(default_factory=list)
    external_resources: list[dict[str, str]] = field(default_factory=list)
    seo_title: str | None = None
    seo_description: str | None = None
    tags: list[str] = field(default_factory=list)
    image_prompts: list[str] = field(default_factory=list)
    social_snippets: list[str] = field(default_factory=list)
    generation_version: str = "deterministic-test-double"

    def sanitized(self) -> StoryGenerationOutput:
        return replace(
            self,
            headline=sanitize_json_string(self.headline),
            slug=sanitize_json_string(self.slug),
            summary=sanitize_optional_json_string(self.summary),
            body=sanitize_optional_json_string(self.body),
            deck=sanitize_optional_json_string(self.deck),
            brief=sanitize_json_strings(self.brief),
            article=sanitize_json_strings(self.article),
            faq=sanitize_json_strings(self.faq),
            pros=sanitize_json_strings(self.pros),
            cons=sanitize_json_strings(self.cons),
            external_resources=sanitize_json_strings(self.external_resources),
            seo_title=sanitize_optional_json_string(self.seo_title),
            seo_description=sanitize_optional_json_string(self.seo_description),
            tags=sanitize_json_strings(self.tags),
            image_prompts=sanitize_json_strings(self.image_prompts),
            social_snippets=sanitize_json_strings(self.social_snippets),
            generation_version=sanitize_json_string(self.generation_version),
        )

    def structured_content(self) -> dict[str, object]:
        return sanitize_json_strings({
            "headline": self.headline,
            "slug": self.slug,
            "deck": self.deck or self.summary or "",
            "brief": self.brief,
            "article": self.article,
            "faq": self.faq,
            "pros": self.pros,
            "cons": self.cons,
            "external_resources": self.external_resources,
            "seo_title": self.seo_title,
            "seo_description": self.seo_description,
            "tags": self.tags,
            "image_prompts": self.image_prompts,
            "social_snippets": self.social_snippets,
        })


class StoryGenerator(Protocol):
    def generate(self, payload: StoryGenerationInput) -> StoryGenerationOutput:
        ...


class StoryGenerationError(RuntimeError):
    pass


def sanitize_json_string(value: str) -> str:
    return ILLEGAL_JSON_CONTROL_CHAR_RE.sub("", value)


def sanitize_optional_json_string(value: str | None) -> str | None:
    return sanitize_json_string(value) if value is not None else None


def sanitize_json_strings(value: object) -> object:
    if isinstance(value, str):
        return sanitize_json_string(value)
    if isinstance(value, list):
        return [sanitize_json_strings(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_json_strings(item) for item in value]
    if isinstance(value, dict):
        return {
            sanitize_json_string(str(key)): sanitize_json_strings(item)
            for key, item in value.items()
        }
    return value


def _coerce_list(value: object, *, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        text = sanitize_json_string(str(item)).strip()
        if text:
            result.append(text[:240])
    return result[:limit]


def _coerce_text(value: object, *, limit: int = 12000) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        value = "\n\n".join(str(item).strip() for item in value if str(item).strip())
    text = sanitize_json_string(str(value)).strip()
    return text[:limit] if text else None


def _coerce_paragraphs(value: object, *, limit: int = 4) -> list[str]:
    if isinstance(value, list):
        raw = value
    elif isinstance(value, str):
        raw = [part for part in value.replace("\r\n", "\n").split("\n\n")]
    else:
        raw = []
    result = []
    for item in raw:
        text = _coerce_text(item, limit=900)
        if text:
            result.append(text)
    return result[:limit]


def _coerce_brief(value: object, *, summary: str | None) -> dict[str, object]:
    data = value if isinstance(value, dict) else {}
    intro = _coerce_paragraphs(data.get("intro"), limit=3)
    if not intro and summary:
        intro = [summary]
    return {
        "intro": intro,
        "key_takeaways": _coerce_list(data.get("key_takeaways"), limit=4),
    }


def _coerce_sections(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    sections = []
    for index, item in enumerate(value, start=1):
        if isinstance(item, dict):
            heading = _coerce_text(item.get("heading") or item.get("title"), limit=120)
            body = _coerce_paragraphs(item.get("body") or item.get("paragraphs"), limit=6)
        else:
            heading = None
            body = _coerce_paragraphs(item, limit=3)
        if not heading:
            heading = f"Section {index}"
        if body:
            sections.append({"heading": heading, "body": body})
    return sections[:8]


def _coerce_article(value: object, *, fallback_body: str | None) -> dict[str, object]:
    data = value if isinstance(value, dict) else {}
    introduction = _coerce_paragraphs(data.get("introduction"), limit=3)
    sections = _coerce_sections(data.get("sections"))
    conclusion = _coerce_paragraphs(data.get("conclusion"), limit=2)
    if not introduction and not sections and fallback_body:
        paragraphs = _coerce_paragraphs(fallback_body, limit=12)
        introduction = paragraphs[:1]
        remainder = paragraphs[1:]
        if remainder:
            sections = [{"heading": "What to Know", "body": remainder}]
    return {
        "introduction": introduction,
        "sections": sections,
        "conclusion": conclusion,
    }


def _coerce_faq(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if not isinstance(item, dict):
            continue
        question = _coerce_text(item.get("question"), limit=160)
        answer = _coerce_text(item.get("answer"), limit=700)
        if question and answer:
            result.append({"question": question, "answer": answer})
    return result[:6]


def _body_from_article(article: dict[str, object]) -> str | None:
    pieces: list[str] = []
    pieces.extend(str(item) for item in article.get("introduction") or [] if str(item).strip())
    for section in article.get("sections") or []:
        if not isinstance(section, dict):
            continue
        heading = str(section.get("heading") or "").strip()
        body = [str(item).strip() for item in section.get("body") or [] if str(item).strip()]
        if heading:
            pieces.append(heading)
        pieces.extend(body)
    pieces.extend(str(item) for item in article.get("conclusion") or [] if str(item).strip())
    text = "\n\n".join(pieces).strip()
    return text or None


def _is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _coerce_external_resources(value: object, *, allowed_urls: set[str]) -> list[dict[str, str]]:
    if not isinstance(value, list) or not allowed_urls:
        return []
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if url not in allowed_urls or not _is_http_url(url) or url in seen:
            continue
        label = _coerce_text(item.get("label") or item.get("title"), limit=120) or url
        context = _coerce_text(item.get("context") or item.get("description"), limit=220)
        resource = {"label": label, "url": url}
        if context:
            resource["context"] = context
        result.append(resource)
        seen.add(url)
    return result[:6]


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return (slug[:80].strip("-") or "untitled-story")


def _json_from_content(content: str) -> dict:
    raw = content.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise StoryGenerationError("OpenAI response was not valid JSON") from exc
    if not isinstance(data, dict):
        raise StoryGenerationError("OpenAI response JSON must be an object")
    return data


def _normalize_output(
    data: dict,
    *,
    generation_version: str,
    allowed_external_urls: set[str] | None = None,
) -> StoryGenerationOutput:
    headline = _coerce_text(data.get("headline"), limit=160)
    if not headline:
        raise StoryGenerationError("OpenAI response missing headline")
    deck = _coerce_text(data.get("deck"), limit=320)
    summary = _coerce_text(data.get("summary"), limit=700) or deck
    deck = deck or summary
    flat_body = _coerce_text(data.get("body"), limit=30000)
    brief = _coerce_brief(data.get("brief"), summary=summary or deck)
    article = _coerce_article(data.get("article"), fallback_body=flat_body)
    body = flat_body or _body_from_article(article)
    if not body:
        raise StoryGenerationError("OpenAI response missing body")
    seo_title = _coerce_text(data.get("seo_title"), limit=80) or headline[:70]
    seo_description = _coerce_text(data.get("seo_description"), limit=180) or (
        (summary or deck or headline)[:160]
    )
    return StoryGenerationOutput(
        headline=headline,
        slug=_slug(_coerce_text(data.get("slug"), limit=120) or headline),
        summary=summary,
        body=body,
        deck=deck,
        brief=brief,
        article=article,
        faq=_coerce_faq(data.get("faq")),
        pros=_coerce_list(data.get("pros"), limit=6),
        cons=_coerce_list(data.get("cons"), limit=6),
        external_resources=_coerce_external_resources(
            data.get("external_resources"),
            allowed_urls=allowed_external_urls or set(),
        ),
        seo_title=seo_title,
        seo_description=seo_description,
        tags=_coerce_list(data.get("tags"), limit=8),
        image_prompts=_coerce_list(data.get("image_prompts"), limit=4),
        social_snippets=_coerce_list(data.get("social_snippets"), limit=4),
        generation_version=generation_version,
    )


class OpenAIStoryGenerator:
    """Production story generator. Matching and duplicate detection stay fully local."""

    endpoint = "https://api.openai.com/v1/chat/completions"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 90.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key or env("OPENAI_API_KEY")
        if not api_key and not openai_api_key_configured():
            raise StoryGenerationError(OPENAI_API_KEY_MESSAGE)
        self.model = model or env("OPENAI_STORY_MODEL", "gpt-4o-mini")
        self.client = client or httpx.Client(timeout=timeout)
        self.generation_version = f"openai:{self.model}:vexulor-story-v2"

    def generate(self, payload: StoryGenerationInput) -> StoryGenerationOutput:
        allowed_external_urls = {
            str(item.get("url") or "").strip()
            for item in payload.external_resource_candidates
            if _is_http_url(str(item.get("url") or "").strip())
        }
        request = {
            "model": self.model,
            "temperature": 0.35,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You write polished public editorial articles for Vexulor. "
                        "Use only the supplied landing-page evidence. Do not mention advertisers, "
                        "ad intelligence, internal IDs, story keys, fingerprints, scans, or source metadata. "
                        "External resources may only use exact URLs from allowed_external_resources. "
                        "Return only JSON with keys headline, slug, deck, summary, brief, article, faq, "
                        "pros, cons, external_resources, seo_title, seo_description, tags, image_prompts, "
                        "social_snippets. The article object must include introduction, sections, and conclusion."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "source_title": payload.source_title,
                            "page_title": payload.page_title,
                            "h1": payload.h1,
                            "meta_description": payload.meta_description,
                            "cleaned_text": (payload.cleaned_text or "")[:14000],
                            "source_url": payload.source_url,
                            "source_language": payload.source_language,
                            "source_metadata": payload.extracted_metadata,
                            "source_pages": payload.source_pages,
                            "allowed_external_resources": payload.external_resource_candidates,
                            "style": {
                                "publication": "Vexulor",
                                "tone": "clear, useful, editorial, non-promotional",
                                "brief": "2 to 4 concise paragraphs plus useful key takeaways",
                                "article": "rich editorial guide with section headings and practical details",
                            },
                        },
                        default=str,
                    ),
                },
            ],
        }
        try:
            response = self.client.post(
                self.endpoint,
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=request,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError) as exc:
            raise StoryGenerationError(f"OpenAI story generation failed: {exc}") from exc
        return _normalize_output(
            _json_from_content(content),
            generation_version=self.generation_version,
            allowed_external_urls=allowed_external_urls,
        )


class DeterministicStoryGenerator:
    """Small test/dry-run generator; production OpenAI providers can implement StoryGenerator."""

    def __init__(self) -> None:
        self.calls: list[StoryGenerationInput] = []

    def generate(self, payload: StoryGenerationInput) -> StoryGenerationOutput:
        self.calls.append(payload)
        title = payload.source_title or "Untitled story"
        summary = payload.meta_description or (payload.cleaned_text or "")[:240] or None
        deck = summary or "A concise guide from the captured source material."
        article = {
            "introduction": [deck],
            "sections": [
                {
                    "heading": "What to Know",
                    "body": _coerce_paragraphs(payload.cleaned_text or deck, limit=5),
                }
            ],
            "conclusion": ["Use the source details to compare options before taking the next step."],
        }
        return StoryGenerationOutput(
            headline=title,
            slug="",
            summary=summary,
            body=payload.cleaned_text or _body_from_article(article),
            deck=deck,
            brief={"intro": [deck], "key_takeaways": []},
            article=article,
            external_resources=payload.external_resource_candidates[:3],
            seo_title=title[:70],
            seo_description=summary[:160] if summary else None,
            tags=[],
        )
