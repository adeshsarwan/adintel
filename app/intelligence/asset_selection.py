from __future__ import annotations

from collections import defaultdict
from typing import Any
from urllib.parse import urlparse

from app.db.connection import connect

CREATIVE_RELATIONSHIPS = {"creative_media", "ad_media", "platform_media", "media"}
WEAK_HOST_PARTS = ("gstatic.com", "googleusercontent.com", "adstransparency.google.com")


def _weak_source(url: str | None) -> bool:
    host = urlparse(url or "").netloc.lower()
    return any(part in host for part in WEAK_HOST_PARTS)


def asset_rank(asset: dict[str, Any]) -> tuple[int, str]:
    score = 0
    if asset.get("relationship_type") in CREATIVE_RELATIONSHIPS:
        score += 40
    asset_type = asset.get("asset_type")
    if asset_type == "video":
        score += 35
    elif asset_type == "image":
        score += 30
    elif asset_type == "thumbnail":
        score += 10
    width = int(asset.get("width") or 0)
    height = int(asset.get("height") or 0)
    if width >= 180 and height >= 120:
        score += min((width * height) // 50000, 10)
    if asset.get("sha256"):
        score += 5
    if _weak_source(asset.get("source_url")) and asset_type in {"thumbnail", "other"}:
        score -= 25
    return score, str(asset.get("asset_key") or "")


def choose_primary_asset(candidates: list[dict[str, Any]]) -> str | None:
    if not candidates:
        return None
    ranked = sorted(candidates, key=lambda item: (-asset_rank(item)[0], asset_rank(item)[1]))
    return ranked[0].get("asset_key")


def select_primary_assets(scan_run_id: int, advertiser_id: str) -> dict[str, int]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT c.creative_id
               FROM pi_v2_creative_observations c
               WHERE c.scan_run_id=%s AND c.advertiser_id=%s
               ORDER BY c.creative_id""",
            (scan_run_id, advertiser_id),
        )
        creatives = [row["creative_id"] for row in cur.fetchall()]
        if not creatives:
            return {"total": 0, "completed": 0, "failed": 0, "warnings": 0}
        cur.execute(
            """SELECT l.creative_id,l.asset_key,l.relationship_type,a.asset_type,a.source_url,a.sha256,a.width,a.height
               FROM pi_v2_creative_asset_links l
               JOIN pi_v2_assets a ON a.asset_key=l.asset_key
               WHERE l.advertiser_id=%s AND l.creative_id = ANY(%s)
               ORDER BY l.creative_id,l.asset_key""",
            (advertiser_id, creatives),
        )
        by_creative: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in cur.fetchall():
            by_creative[row["creative_id"]].append(dict(row))

        selected = 0
        warnings = 0
        for creative_id in creatives:
            primary = choose_primary_asset(by_creative.get(creative_id, []))
            if not primary:
                warnings += 1
                continue
            cur.execute(
                """UPDATE pi_v2_creative_asset_links SET is_primary=false,updated_at=now()
                   WHERE advertiser_id=%s AND creative_id=%s""",
                (advertiser_id, creative_id),
            )
            cur.execute(
                """UPDATE pi_v2_creative_asset_links SET is_primary=true,updated_at=now()
                   WHERE advertiser_id=%s AND creative_id=%s AND asset_key=%s""",
                (advertiser_id, creative_id, primary),
            )
            selected += 1
        conn.commit()
    return {"total": len(creatives), "completed": selected, "failed": 0, "warnings": warnings}
