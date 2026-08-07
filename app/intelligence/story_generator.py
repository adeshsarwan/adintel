from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from app.config import OPENAI_API_KEY_MESSAGE, env, openai_api_key_configured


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


@dataclass(frozen=True)
class StoryGenerationOutput:
    headline: str
    slug: str
    summary: str | None = None
    body: str | None = None
    seo_title: str | None = None
    seo_description: str | None = None
    tags: list[str] = field(default_factory=list)
    image_prompts: list[str] = field(default_factory=list)
    social_snippets: list[str] = field(default_factory=list)
    generation_version: str = "deterministic-test-double"


class StoryGenerator(Protocol):
    def generate(self, payload: StoryGenerationInput) -> StoryGenerationOutput:
        ...


class StoryGenerationError(RuntimeError):
    pass


def _coerce_list(value: object, *, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        text = str(item).strip()
        if text:
            result.append(text[:240])
    return result[:limit]


def _coerce_text(value: object, *, limit: int = 12000) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        value = "\n\n".join(str(item).strip() for item in value if str(item).strip())
    text = str(value).strip()
    return text[:limit] if text else None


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


def _normalize_output(data: dict, *, generation_version: str) -> StoryGenerationOutput:
    headline = _coerce_text(data.get("headline"), limit=160)
    if not headline:
        raise StoryGenerationError("OpenAI response missing headline")
    summary = _coerce_text(data.get("summary"), limit=700)
    body = _coerce_text(data.get("body"), limit=20000)
    if not body:
        raise StoryGenerationError("OpenAI response missing body")
    seo_title = _coerce_text(data.get("seo_title"), limit=80) or headline[:70]
    seo_description = _coerce_text(data.get("seo_description"), limit=180) or (summary[:160] if summary else None)
    return StoryGenerationOutput(
        headline=headline,
        slug=_slug(_coerce_text(data.get("slug"), limit=120) or headline),
        summary=summary,
        body=body,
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
        self.generation_version = f"openai:{self.model}:vexulor-story-v1"

    def generate(self, payload: StoryGenerationInput) -> StoryGenerationOutput:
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
                        "Return only JSON with keys headline, slug, summary, body, seo_title, "
                        "seo_description, tags, image_prompts, social_snippets."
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
                            "style": {
                                "publication": "Vexulor",
                                "tone": "clear, useful, editorial, non-promotional",
                                "body": "5 to 9 concise paragraphs; no markdown headings required",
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
        return _normalize_output(_json_from_content(content), generation_version=self.generation_version)


class DeterministicStoryGenerator:
    """Small test/dry-run generator; production OpenAI providers can implement StoryGenerator."""

    def __init__(self) -> None:
        self.calls: list[StoryGenerationInput] = []

    def generate(self, payload: StoryGenerationInput) -> StoryGenerationOutput:
        self.calls.append(payload)
        title = payload.source_title or "Untitled story"
        summary = payload.meta_description or (payload.cleaned_text or "")[:240] or None
        return StoryGenerationOutput(
            headline=title,
            slug="",
            summary=summary,
            body=payload.cleaned_text,
            seo_title=title[:70],
            seo_description=summary[:160] if summary else None,
            tags=[],
        )
