from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.db.connection import connect
from app.intelligence.landing_content import content_fingerprint

ENGINE_VERSION = "topic-engine-v1"


@dataclass
class TopicPlan:
    advertiser_id: str
    topic_key: str
    stable_identity: str
    canonical_title: str
    topic_type: str
    title_status: str
    title_confidence: float
    landing_keys: set[str] = field(default_factory=set)
    creative_ids: set[str] = field(default_factory=set)
    source_languages: set[str] = field(default_factory=set)


def normalize_topic_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", value or "").casefold()
    text = re.sub(r"[^\w\s]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_source_title(row: dict[str, Any]) -> str:
    for key in ("page_title", "h1", "meta_description"):
        value = re.sub(r"\s+", " ", str(row.get(key) or "")).strip()
        if value:
            # Keep the source evidence intact in pi_v2_landing_content; use a cleaner operator label here.
            return re.split(r"\s+[|-]\s+", value, maxsplit=1)[0].strip()[:220] or value[:220]
    return "Untitled landing topic"


def row_fingerprint(row: dict[str, Any]) -> str | None:
    if row.get("content_fingerprint"):
        return str(row["content_fingerprint"])
    return content_fingerprint(row.get("page_title"), row.get("h1"), row.get("meta_description"), row.get("normalized_text"))


def topic_key_for(advertiser_id: str, stable_identity: str) -> str:
    digest = hashlib.sha256(f"{advertiser_id}|{stable_identity}".encode("utf-8")).hexdigest()[:32]
    return f"topic:{digest}"


def _language(value: str | None) -> str:
    return (value or "und").strip().split("-", 1)[0].casefold() or "und"


def _best_title(rows: list[dict[str, Any]]) -> str:
    english = [row for row in rows if _language(row.get("source_language")) == "en"]
    pool = english or rows
    ranked = sorted(pool, key=lambda row: (-len(clean_source_title(row)), clean_source_title(row).casefold()))
    return clean_source_title(ranked[0])


def _title_status(rows: list[dict[str, Any]], reused_legacy: bool) -> tuple[str, float]:
    if reused_legacy:
        return "legacy_matched", 0.95
    titles = {normalize_topic_text(clean_source_title(row)) for row in rows if normalize_topic_text(clean_source_title(row))}
    languages = {_language(row.get("source_language")) for row in rows}
    if len(titles) <= 1:
        if languages <= {"en", "und"}:
            return "exact", 1.0
        return "unresolved", 0.75
    return "normalized", 0.9


def plan_topic_deductions(
    content_rows: list[dict[str, Any]],
    *,
    creative_links: dict[str, set[str]] | None = None,
    existing_by_landing: dict[str, dict[str, Any]] | None = None,
) -> list[TopicPlan]:
    creative_links = creative_links or {}
    existing_by_landing = existing_by_landing or {}
    by_landing: dict[str, dict[str, Any]] = {}
    for row in content_rows:
        if row.get("capture_status") != "captured":
            continue
        landing_key = str(row.get("landing_key") or "")
        fingerprint = row_fingerprint(row)
        if not landing_key or not fingerprint:
            continue
        by_landing.setdefault(landing_key, {**row, "content_fingerprint": fingerprint})

    grouped: dict[str, list[dict[str, Any]]] = {}
    reused_identity: dict[str, dict[str, Any]] = {}
    for row in by_landing.values():
        existing = existing_by_landing.get(row["landing_key"])
        if existing:
            identity = str(existing.get("stable_identity") or existing.get("topic_key"))
            reused_identity[identity] = existing
        else:
            identity = f"landing_content:{row['content_fingerprint']}"
        grouped.setdefault(identity, []).append(row)

    plans: list[TopicPlan] = []
    for identity, rows in sorted(grouped.items()):
        existing = reused_identity.get(identity)
        topic_key = str(existing.get("topic_key")) if existing else topic_key_for(str(rows[0]["advertiser_id"]), identity)
        status, confidence = _title_status(rows, bool(existing))
        plan = TopicPlan(
            advertiser_id=str(rows[0]["advertiser_id"]),
            topic_key=topic_key,
            stable_identity=identity,
            canonical_title=str(existing.get("canonical_title") if existing else _best_title(rows)),
            topic_type="landing_topic",
            title_status=status,
            title_confidence=confidence,
        )
        for row in rows:
            landing_key = str(row["landing_key"])
            plan.landing_keys.add(landing_key)
            plan.creative_ids.update(creative_links.get(landing_key, set()))
            plan.source_languages.add(_language(row.get("source_language")))
        plans.append(plan)
    return plans


def run_topic_engine(scan_run_id: int, advertiser_id: str) -> dict[str, int]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT lc.*,COALESCE(sr.source_scan_id,sr.id) AS source_scan_id,sr.scanned_at
               FROM pi_v2_landing_content lc
               JOIN pi_v2_scan_runs sr ON sr.id=lc.scan_run_id
               WHERE lc.scan_run_id=%s AND lc.advertiser_id=%s
               ORDER BY lc.landing_key,lc.id""",
            (scan_run_id, advertiser_id),
        )
        content_rows = [dict(row) for row in cur.fetchall()]
        landing_keys = sorted({str(row["landing_key"]) for row in content_rows})
        existing_by_landing = _load_existing_topics(cur, advertiser_id, landing_keys)
        creative_links = _load_creative_links(cur, advertiser_id, landing_keys)
        plans = plan_topic_deductions(
            content_rows,
            creative_links=creative_links,
            existing_by_landing=existing_by_landing,
        )
        if not content_rows:
            return {"total": 0, "completed": 0, "failed": 0, "warnings": 0}
        observed_at = content_rows[0].get("scanned_at")
        source_scan_id = content_rows[0].get("source_scan_id")
        inserted_observations = 0
        landing_links = 0
        creative_link_count = 0
        for plan in plans:
            cur.execute(
                """INSERT INTO pi_v2_topics(
                     advertiser_id,topic_key,topic_type,engine_version,canonical_title,stable_identity,
                     title_status,title_confidence,first_seen_at,last_seen_at,total_observations,distinct_scan_dates
                   ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0,0)
                   ON CONFLICT(advertiser_id,topic_key) DO UPDATE SET
                     canonical_title=EXCLUDED.canonical_title,stable_identity=EXCLUDED.stable_identity,
                     topic_type=EXCLUDED.topic_type,engine_version=EXCLUDED.engine_version,
                     title_status=EXCLUDED.title_status,title_confidence=EXCLUDED.title_confidence,
                     last_seen_at=GREATEST(pi_v2_topics.last_seen_at,EXCLUDED.last_seen_at),
                     latest_scan_status='observed',is_active=true,updated_at=now()""",
                (
                    advertiser_id,
                    plan.topic_key,
                    plan.topic_type,
                    ENGINE_VERSION,
                    plan.canonical_title,
                    plan.stable_identity,
                    plan.title_status,
                    plan.title_confidence,
                    observed_at,
                    observed_at,
                ),
            )
            cur.execute(
                """INSERT INTO pi_v2_topic_observations(
                     scan_run_id,advertiser_id,source_scan_id,topic_key,observed_at,landing_count,creative_count,new_creative_count
                   ) VALUES(%s,%s,%s,%s,%s,%s,%s,0)
                   ON CONFLICT DO NOTHING RETURNING topic_key""",
                (
                    scan_run_id,
                    advertiser_id,
                    source_scan_id,
                    plan.topic_key,
                    observed_at,
                    len(plan.landing_keys),
                    len(plan.creative_ids),
                ),
            )
            if cur.fetchone():
                inserted_observations += 1
            for landing_key in sorted(plan.landing_keys):
                cur.execute(
                    """INSERT INTO pi_v2_topic_landing_links(
                         advertiser_id,topic_key,landing_key,derivation_method,confidence,first_seen_at,last_seen_at
                       ) VALUES(%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT(advertiser_id,topic_key,landing_key) DO UPDATE SET
                         last_seen_at=EXCLUDED.last_seen_at,is_active=true,updated_at=now()""",
                    (
                        advertiser_id,
                        plan.topic_key,
                        landing_key,
                        plan.title_status,
                        plan.title_confidence,
                        observed_at,
                        observed_at,
                    ),
                )
                landing_links += 1
            for creative_id in sorted(plan.creative_ids):
                cur.execute(
                    """INSERT INTO pi_v2_topic_creative_links(
                         advertiser_id,topic_key,creative_id,derivation_method,confidence,first_seen_at,last_seen_at
                       ) VALUES(%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT(advertiser_id,topic_key,creative_id) DO UPDATE SET
                         last_seen_at=EXCLUDED.last_seen_at,is_active=true,updated_at=now()""",
                    (
                        advertiser_id,
                        plan.topic_key,
                        creative_id,
                        "landing_content_link",
                        plan.title_confidence,
                        observed_at,
                        observed_at,
                    ),
                )
                creative_link_count += 1
            _refresh_topic_counts(cur, advertiser_id, plan.topic_key)
        conn.commit()
    return {
        "total": len(content_rows),
        "completed": len(plans),
        "failed": 0,
        "warnings": max(0, len(content_rows) - len(plans)),
        "topic_observations": inserted_observations,
        "landing_links": landing_links,
        "creative_links": creative_link_count,
    }


def _load_existing_topics(cur: Any, advertiser_id: str, landing_keys: list[str]) -> dict[str, dict[str, Any]]:
    if not landing_keys:
        return {}
    cur.execute(
        """SELECT tl.landing_key,t.topic_key,t.canonical_title,t.stable_identity
           FROM pi_v2_topic_landing_links tl
           JOIN pi_v2_topics t ON t.advertiser_id=tl.advertiser_id AND t.topic_key=tl.topic_key
           WHERE tl.advertiser_id=%s AND tl.landing_key = ANY(%s)""",
        (advertiser_id, landing_keys),
    )
    return {row["landing_key"]: dict(row) for row in cur.fetchall()}


def _load_creative_links(cur: Any, advertiser_id: str, landing_keys: list[str]) -> dict[str, set[str]]:
    if not landing_keys:
        return {}
    cur.execute(
        """SELECT landing_key,creative_id FROM pi_v2_landing_creative_links
           WHERE advertiser_id=%s AND landing_key = ANY(%s)""",
        (advertiser_id, landing_keys),
    )
    result: dict[str, set[str]] = {}
    for row in cur.fetchall():
        result.setdefault(row["landing_key"], set()).add(row["creative_id"])
    return result


def _refresh_topic_counts(cur: Any, advertiser_id: str, topic_key: str) -> None:
    cur.execute(
        """UPDATE pi_v2_topics t SET
             total_observations=COALESCE(o.total_observations,0),
             distinct_scan_dates=COALESCE(o.distinct_scan_dates,0),
             updated_at=now()
           FROM (
             SELECT COUNT(*) AS total_observations,COUNT(DISTINCT r.scanned_at::date) AS distinct_scan_dates
             FROM pi_v2_topic_observations obs
             JOIN pi_v2_scan_runs r ON r.id=obs.scan_run_id
             WHERE obs.advertiser_id=%s AND obs.topic_key=%s
           ) o
           WHERE t.advertiser_id=%s AND t.topic_key=%s""",
        (advertiser_id, topic_key, advertiser_id, topic_key),
    )
