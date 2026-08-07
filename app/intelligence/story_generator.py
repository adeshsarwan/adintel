from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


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
