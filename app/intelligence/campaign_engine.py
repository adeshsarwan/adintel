from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from app.db.connection import connect
from app.intelligence.story_engine import sync_campaign_story_links

ENGINE_METHOD = "deterministic_landing_creative_family_v1"


@dataclass
class CampaignPlan:
    advertiser_id: str
    campaign_key: str
    family_identity: str
    campaign_type: str
    canonical_title: str
    landing_keys: set[str] = field(default_factory=set)
    creative_ids: set[str] = field(default_factory=set)
    asset_keys: set[str] = field(default_factory=set)
    topic_keys: set[str] = field(default_factory=set)


def campaign_key_for(advertiser_id: str, family_identity: str) -> str:
    digest = hashlib.md5(f"{advertiser_id}|{family_identity}".encode("utf-8")).hexdigest()
    return f"campaign:{digest}"


def landing_family_identity(row: dict[str, Any]) -> str:
    canonical_url = str(row.get("canonical_url") or "")
    url = canonical_url if canonical_url.startswith(("http://", "https://")) else str(row.get("normalized_url") or "")
    parsed = urlparse(url)
    host = parsed.netloc.lower().strip(".")
    path = re.sub(r"/+", "/", parsed.path or "/").rstrip("/") or "/"
    if host:
        return f"landing_family:{host}{path}"
    return f"landing_family:{row.get('landing_key')}"


def landing_family_title(rows: list[dict[str, Any]]) -> str:
    for key in ("page_title", "h1", "meta_description"):
        values = sorted(
            {
                re.split(r"\s+[|-]\s+", re.sub(r"\s+", " ", str(row.get(key) or "")).strip(), maxsplit=1)[0]
                for row in rows
                if str(row.get(key) or "").strip()
            },
            key=lambda value: (-len(value), value.casefold()),
        )
        if values:
            return f"{values[0][:180]} landing family"
    domain = str(rows[0].get("domain") or urlparse(str(rows[0].get("normalized_url") or "")).netloc or "Unknown")
    path = str(rows[0].get("path") or urlparse(str(rows[0].get("normalized_url") or "")).path or "/")
    return f"{domain}{path} landing family"


def infer_campaign_type(landing_count: int, creative_count: int, asset_types: set[str]) -> str:
    media_types = {kind for kind in asset_types if kind in {"image", "video"}}
    if landing_count > 1:
        return "multi_landing_family"
    if creative_count > 1:
        return "multi_creative_landing_family"
    if media_types == {"image", "video"}:
        return "mixed_media_family"
    if media_types == {"video"}:
        return "video_led_family"
    if media_types == {"image"}:
        return "image_led_family"
    if landing_count == 1 and creative_count == 1:
        return "single_landing_creative_family"
    return "unknown"


def plan_campaign_deductions(
    landing_rows: list[dict[str, Any]],
    *,
    creative_links: dict[str, set[str]] | None = None,
    asset_links: dict[str, set[str]] | None = None,
    topic_links: dict[str, set[str]] | None = None,
    asset_types: dict[str, str] | None = None,
) -> list[CampaignPlan]:
    creative_links = creative_links or {}
    asset_links = asset_links or {}
    topic_links = topic_links or {}
    asset_types = asset_types or {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in landing_rows:
        if not row.get("landing_key"):
            continue
        grouped.setdefault(landing_family_identity(row), []).append(row)

    plans: list[CampaignPlan] = []
    for identity, rows in sorted(grouped.items()):
        advertiser_id = str(rows[0]["advertiser_id"])
        plan = CampaignPlan(
            advertiser_id=advertiser_id,
            campaign_key=campaign_key_for(advertiser_id, identity),
            family_identity=identity,
            campaign_type="unknown",
            canonical_title=landing_family_title(rows),
        )
        for row in rows:
            landing_key = str(row["landing_key"])
            plan.landing_keys.add(landing_key)
            plan.creative_ids.update(creative_links.get(landing_key, set()))
            plan.topic_keys.update(topic_links.get(landing_key, set()))
        for creative_id in plan.creative_ids:
            plan.asset_keys.update(asset_links.get(creative_id, set()))
        plan.campaign_type = infer_campaign_type(
            len(plan.landing_keys),
            len(plan.creative_ids),
            {asset_types.get(asset_key, "other") for asset_key in plan.asset_keys},
        )
        if plan.creative_ids:
            plans.append(plan)
    return plans


def run_campaign_engine(scan_run_id: int, advertiser_id: str) -> dict[str, int]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT l.advertiser_id,l.landing_key,l.normalized_url,l.original_url,l.domain,l.path,
                      lc.page_title,lc.h1,lc.meta_description,lc.canonical_url,
                      COALESCE(sr.source_scan_id,sr.id) AS source_scan_id,sr.scanned_at
               FROM pi_v2_landing_observations lo
               JOIN pi_v2_landing_pages l ON l.advertiser_id=lo.advertiser_id AND l.landing_key=lo.landing_key
               JOIN pi_v2_scan_runs sr ON sr.id=lo.scan_run_id
               LEFT JOIN pi_v2_landing_content lc
                 ON lc.scan_run_id=lo.scan_run_id AND lc.advertiser_id=lo.advertiser_id AND lc.landing_key=lo.landing_key
               WHERE lo.scan_run_id=%s AND lo.advertiser_id=%s
               ORDER BY l.landing_key""",
            (scan_run_id, advertiser_id),
        )
        landing_rows = [dict(row) for row in cur.fetchall()]
        landing_keys = sorted({str(row["landing_key"]) for row in landing_rows})
        creative_links = _load_scan_creative_links(cur, advertiser_id, scan_run_id, landing_keys)
        creative_ids = sorted({creative_id for values in creative_links.values() for creative_id in values})
        asset_links, asset_types = _load_asset_links(cur, advertiser_id, creative_ids)
        topic_links = _load_topic_links(cur, advertiser_id, landing_keys)
        plans = plan_campaign_deductions(
            landing_rows,
            creative_links=creative_links,
            asset_links=asset_links,
            topic_links=topic_links,
            asset_types=asset_types,
        )
        if not landing_rows:
            return {"total": 0, "completed": 0, "failed": 0, "warnings": 0}
        observed_at = landing_rows[0].get("scanned_at")
        source_scan_id = landing_rows[0].get("source_scan_id")
        observations = 0
        landing_link_count = 0
        creative_link_count = 0
        asset_link_count = 0
        topic_link_count = 0
        for plan in plans:
            cur.execute(
                """INSERT INTO pi_v2_campaigns(
                     advertiser_id,campaign_key,campaign_type,canonical_title,first_seen_at,last_seen_at,
                     total_observations,distinct_scan_dates,latest_change_summary
                   ) VALUES(%s,%s,%s,%s,%s,%s,0,0,%s)
                   ON CONFLICT(advertiser_id,campaign_key) DO UPDATE SET
                     campaign_type=EXCLUDED.campaign_type,canonical_title=EXCLUDED.canonical_title,
                     last_seen_at=GREATEST(pi_v2_campaigns.last_seen_at,EXCLUDED.last_seen_at),
                     latest_scan_status='observed',is_active=true,latest_change_summary=EXCLUDED.latest_change_summary,
                     updated_at=now()""",
                (
                    advertiser_id,
                    plan.campaign_key,
                    plan.campaign_type,
                    plan.canonical_title,
                    observed_at,
                    observed_at,
                    f"{len(plan.creative_ids)} creatives across {len(plan.landing_keys)} landings",
                ),
            )
            cur.execute(
                """INSERT INTO pi_v2_campaign_observations(
                     scan_run_id,advertiser_id,source_scan_id,campaign_key,observed_at,
                     topic_count,landing_count,creative_count,change_summary
                   ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT DO NOTHING RETURNING campaign_key""",
                (
                    scan_run_id,
                    advertiser_id,
                    source_scan_id,
                    plan.campaign_key,
                    observed_at,
                    len(plan.topic_keys),
                    len(plan.landing_keys),
                    len(plan.creative_ids),
                    f"{plan.campaign_type}: {len(plan.creative_ids)} creatives, {len(plan.landing_keys)} landings",
                ),
            )
            if cur.fetchone():
                observations += 1
            for landing_key in sorted(plan.landing_keys):
                cur.execute(
                    """INSERT INTO pi_v2_campaign_landing_links(
                         advertiser_id,campaign_key,landing_key,first_seen_at,last_seen_at
                       ) VALUES(%s,%s,%s,%s,%s)
                       ON CONFLICT(advertiser_id,campaign_key,landing_key) DO UPDATE SET
                         last_seen_at=EXCLUDED.last_seen_at,is_active=true,updated_at=now()""",
                    (advertiser_id, plan.campaign_key, landing_key, observed_at, observed_at),
                )
                landing_link_count += 1
            for creative_id in sorted(plan.creative_ids):
                cur.execute(
                    """INSERT INTO pi_v2_campaign_creative_links(
                         advertiser_id,campaign_key,creative_id,first_seen_at,last_seen_at
                       ) VALUES(%s,%s,%s,%s,%s)
                       ON CONFLICT(advertiser_id,campaign_key,creative_id) DO UPDATE SET
                         last_seen_at=EXCLUDED.last_seen_at,is_active=true,updated_at=now()""",
                    (advertiser_id, plan.campaign_key, creative_id, observed_at, observed_at),
                )
                creative_link_count += 1
            for asset_key in sorted(plan.asset_keys):
                cur.execute(
                    """INSERT INTO pi_v2_campaign_asset_links(advertiser_id,campaign_key,asset_key,derivation_method)
                       VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    (advertiser_id, plan.campaign_key, asset_key, "creative_asset_overlap"),
                )
                asset_link_count += 1
            for topic_key in sorted(plan.topic_keys):
                cur.execute(
                    """INSERT INTO pi_v2_campaign_topic_links(
                         advertiser_id,campaign_key,topic_key,confidence,derivation_method,evidence_scope
                       ) VALUES(%s,%s,%s,1.0,%s,%s)
                       ON CONFLICT(advertiser_id,campaign_key,topic_key) DO UPDATE SET
                         confidence=GREATEST(pi_v2_campaign_topic_links.confidence,EXCLUDED.confidence),
                         derivation_method=EXCLUDED.derivation_method,evidence_scope=EXCLUDED.evidence_scope""",
                    (advertiser_id, plan.campaign_key, topic_key, "landing_topic_overlap", "observed_relationship"),
                )
                topic_link_count += 1
            _refresh_campaign_counts(cur, advertiser_id, plan.campaign_key)
        conn.commit()
    sync_campaign_story_links(advertiser_id)
    return {
        "total": len(landing_rows),
        "completed": len(plans),
        "failed": 0,
        "warnings": max(0, len(landing_rows) - len(plans)),
        "creatives": len(creative_ids),
        "campaign_observations": observations,
        "landing_links": landing_link_count,
        "creative_links": creative_link_count,
        "asset_links": asset_link_count,
        "topic_links": topic_link_count,
    }


def _load_scan_creative_links(
    cur: Any, advertiser_id: str, scan_run_id: int, landing_keys: list[str]
) -> dict[str, set[str]]:
    if not landing_keys:
        return {}
    cur.execute(
        """SELECT lcl.landing_key,lcl.creative_id
           FROM pi_v2_landing_creative_links lcl
           JOIN pi_v2_creative_observations co
             ON co.advertiser_id=lcl.advertiser_id AND co.creative_id=lcl.creative_id AND co.scan_run_id=%s
           WHERE lcl.advertiser_id=%s AND lcl.landing_key = ANY(%s)""",
        (scan_run_id, advertiser_id, landing_keys),
    )
    result: dict[str, set[str]] = {}
    for row in cur.fetchall():
        result.setdefault(row["landing_key"], set()).add(row["creative_id"])
    return result


def _load_asset_links(cur: Any, advertiser_id: str, creative_ids: list[str]) -> tuple[dict[str, set[str]], dict[str, str]]:
    if not creative_ids:
        return {}, {}
    cur.execute(
        """SELECT cal.creative_id,cal.asset_key,a.asset_type
           FROM pi_v2_creative_asset_links cal
           JOIN pi_v2_assets a ON a.asset_key=cal.asset_key
           WHERE cal.advertiser_id=%s AND cal.creative_id = ANY(%s)""",
        (advertiser_id, creative_ids),
    )
    by_creative: dict[str, set[str]] = {}
    by_asset: dict[str, str] = {}
    for row in cur.fetchall():
        by_creative.setdefault(row["creative_id"], set()).add(row["asset_key"])
        by_asset[row["asset_key"]] = row["asset_type"]
    return by_creative, by_asset


def _load_topic_links(cur: Any, advertiser_id: str, landing_keys: list[str]) -> dict[str, set[str]]:
    if not landing_keys:
        return {}
    cur.execute(
        """SELECT landing_key,topic_key FROM pi_v2_topic_landing_links
           WHERE advertiser_id=%s AND landing_key = ANY(%s)""",
        (advertiser_id, landing_keys),
    )
    result: dict[str, set[str]] = {}
    for row in cur.fetchall():
        result.setdefault(row["landing_key"], set()).add(row["topic_key"])
    return result


def _refresh_campaign_counts(cur: Any, advertiser_id: str, campaign_key: str) -> None:
    cur.execute(
        """UPDATE pi_v2_campaigns c SET
             total_observations=COALESCE(o.total_observations,0),
             distinct_scan_dates=COALESCE(o.distinct_scan_dates,0),
             updated_at=now()
           FROM (
             SELECT COUNT(*) AS total_observations,COUNT(DISTINCT r.scanned_at::date) AS distinct_scan_dates
             FROM pi_v2_campaign_observations obs
             JOIN pi_v2_scan_runs r ON r.id=obs.scan_run_id
             WHERE obs.advertiser_id=%s AND obs.campaign_key=%s
           ) o
           WHERE c.advertiser_id=%s AND c.campaign_key=%s""",
        (advertiser_id, campaign_key, advertiser_id, campaign_key),
    )
