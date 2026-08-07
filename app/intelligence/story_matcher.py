from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.intelligence.story_fingerprint import StoryFingerprint

SAME_STORY = "SAME_STORY"
NEW_STORY = "NEW_STORY"


@dataclass(frozen=True)
class StoryCandidate:
    story_id: int
    story_key: str
    canonical_headline: str
    fingerprint: StoryFingerprint


@dataclass(frozen=True)
class StoryMatchResult:
    decision: str
    story_id: int | None
    score: float
    match_method: str
    signals: dict[str, float | str | bool | None]


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left and not right:
        return 0.0
    union = left | right
    if not union:
        return 0.0
    return len(left & right) / len(union)


def _date_score(left: date | None, right: date | None) -> float:
    if not left or not right:
        return 0.0
    days = abs((left - right).days)
    if days == 0:
        return 1.0
    if days <= 7:
        return 0.8
    if days <= 30:
        return 0.45
    return 0.0


class StoryMatcher:
    def __init__(self, same_story_threshold: float = 0.82) -> None:
        self.same_story_threshold = same_story_threshold

    def score(self, fingerprint: StoryFingerprint, candidate: StoryCandidate) -> StoryMatchResult:
        other = candidate.fingerprint
        if fingerprint.fingerprint_hash == other.fingerprint_hash:
            return StoryMatchResult(
                decision=SAME_STORY,
                story_id=candidate.story_id,
                score=1.0,
                match_method="exact_fingerprint",
                signals={"exact_fingerprint": True},
            )

        title_score = _jaccard(set(fingerprint.normalized_title.split()), set(other.normalized_title.split()))
        entity_score = _jaccard(set(fingerprint.entity_signature), set(other.entity_signature))
        keyword_score = _jaccard(set(fingerprint.keyword_signature), set(other.keyword_signature))
        category_score = 1.0 if fingerprint.category == other.category and fingerprint.category != "other" else 0.0
        action_score = 1.0 if fingerprint.event_action and fingerprint.event_action == other.event_action else 0.0
        location_score = 1.0 if fingerprint.location and fingerprint.location == other.location else 0.0
        date_score = _date_score(fingerprint.event_date, other.event_date)

        weighted = (
            title_score * 0.38
            + entity_score * 0.2
            + keyword_score * 0.22
            + category_score * 0.08
            + action_score * 0.05
            + location_score * 0.04
            + date_score * 0.03
        )
        enough_anchor = (
            title_score >= 0.72
            or entity_score >= 0.5
            or (keyword_score >= 0.55 and category_score > 0)
        )
        decision = SAME_STORY if weighted >= self.same_story_threshold and enough_anchor else NEW_STORY
        return StoryMatchResult(
            decision=decision,
            story_id=candidate.story_id if decision == SAME_STORY else None,
            score=round(weighted, 4),
            match_method="local_weighted_signals",
            signals={
                "exact_fingerprint": False,
                "title_similarity": round(title_score, 4),
                "entity_overlap": round(entity_score, 4),
                "keyword_overlap": round(keyword_score, 4),
                "category_match": bool(category_score),
                "action_match": bool(action_score),
                "location_match": bool(location_score),
                "date_proximity": round(date_score, 4),
                "threshold": self.same_story_threshold,
                "enough_anchor": enough_anchor,
            },
        )

    def match(self, fingerprint: StoryFingerprint, candidates: list[StoryCandidate]) -> StoryMatchResult:
        if not candidates:
            return StoryMatchResult(
                decision=NEW_STORY,
                story_id=None,
                score=0.0,
                match_method="no_local_candidates",
                signals={"candidate_count": 0},
            )
        scored = sorted(
            (self.score(fingerprint, candidate) for candidate in candidates),
            key=lambda result: (result.score, result.story_id or 0),
            reverse=True,
        )
        best = scored[0]
        if best.decision == SAME_STORY:
            return best
        return StoryMatchResult(
            decision=NEW_STORY,
            story_id=None,
            score=best.score,
            match_method="best_candidate_below_threshold",
            signals={**best.signals, "best_story_id": best.story_id},
        )
