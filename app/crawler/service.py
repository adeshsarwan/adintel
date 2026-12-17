from __future__ import annotations

import json
from typing import Any, Callable
from urllib.parse import urlparse

from app.config import env
from app.crawler.landing_browser import CrawlResult, LandingBrowser
from app.db.connection import connect

FetchResult = tuple[str | None, int | None, str | None, str | None]
CrawlCache = dict[str, FetchResult]


def landing_crawl_enabled() -> bool:
    return (env("PI_LANDING_CRAWL", "1") or "1").strip().lower() in {"1", "true", "yes", "on"}


def default_country(region: str | None) -> str | None:
    """Scan region when it names a country, else PI_CRAWL_DEFAULT_COUNTRY (may be empty)."""
    value = (region or "").strip().upper()
    if value and value not in {"ANYWHERE", "ANY", "ALL", "GLOBAL", "WORLDWIDE"}:
        return value
    return (env("PI_CRAWL_DEFAULT_COUNTRY") or "").strip().upper() or None


def persist_crawl(result: CrawlResult, *, scan_run_id: int | None = None,
                  advertiser_id: str | None = None, landing_key: str | None = None) -> int:
    stack = result.ad_stack or {}
    prebid = stack.get("prebid") or {}
    usd = prebid.get("usd_cpm") or {}
    ad_load = stack.get("ad_load") or {}
    final_domain = (urlparse(result.final_url).hostname or "").lower() if result.final_url else None
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO pi_v2_landing_crawls(
                 scan_run_id,advertiser_id,landing_key,requested_url,final_url,final_domain,http_status,country,device,locale,
                 proxy_used,status,error_message,redirect_chain,redirect_hops,page_title,page_language,monetization,
                 gpt_network_codes,adsense_client_ids,ads_txt_google_direct,ad_units_estimate,refresh_detected,sticky_detected,
                 prebid_bidder_count,prebid_bid_count,max_bid_cpm_usd,median_bid_cpm_usd,search_feed_detected,ad_stack,ads_txt,
                 request_count,elapsed_ms)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s)
               RETURNING id""",
            (
                scan_run_id, advertiser_id, landing_key, result.requested_url, result.final_url, final_domain,
                result.http_status, result.country, result.device, result.locale, result.proxy_used, result.status,
                result.error, json.dumps(result.redirect_chain), max(0, len(result.redirect_chain) - 1),
                result.page_title, result.page_language, stack.get("monetization") or [],
                (stack.get("gpt") or {}).get("network_codes") or [],
                (stack.get("adsense") or {}).get("client_ids") or [],
                (result.ads_txt or {}).get("google_direct_pub_ids") or [],
                ad_load.get("ad_units_estimate"), ad_load.get("refresh_detected"), ad_load.get("sticky_detected"),
                prebid.get("bidder_count"), usd.get("count"), usd.get("max"), usd.get("median"),
                (stack.get("search_feed") or {}).get("present"),
                json.dumps(stack, default=str), json.dumps(result.ads_txt or {}, default=str),
                result.request_count, result.elapsed_ms,
            ),
        )
        crawl_id = cur.fetchone()["id"]
        conn.commit()
    return int(crawl_id)


def _crawl_rows(rows: list[dict[str, Any]], *, country: str | None, scan_run_id: int | None,
                cache: CrawlCache | None, use_proxy: bool,
                progress: Callable[[int, int, int], None] | None = None) -> dict[str, Any]:
    totals: dict[str, Any] = {"total": len(rows), "completed": 0, "failed": 0, "warnings": 0,
                              "with_gpt": 0, "with_prebid": 0, "with_bids": 0, "country": country}
    if not rows:
        return totals
    with LandingBrowser(use_proxy=use_proxy) as browser:
        for index, row in enumerate(rows, start=1):
            url = row["url"]
            result = browser.crawl(url, country=country)
            persist_crawl(result, scan_run_id=scan_run_id, advertiser_id=row.get("advertiser_id"),
                          landing_key=row.get("landing_key"))
            if cache is not None:
                cache[url] = (result.final_url, result.http_status, result.html,
                              None if result.status == "captured" else (result.error or "crawl failed"))
            if result.status == "captured":
                totals["completed"] += 1
                monetization = set((result.ad_stack or {}).get("monetization") or [])
                totals["with_gpt"] += "google_ad_manager" in monetization
                totals["with_prebid"] += "prebid" in monetization
                totals["with_bids"] += bool(((result.ad_stack or {}).get("prebid") or {}).get("usd_cpm", {}).get("count"))
            else:
                totals["failed"] += 1
                totals["warnings"] += 1
            if progress:
                progress(index, len(rows), totals["failed"])
    return totals


def crawl_scan_landings(scan_run_id: int, advertiser_id: str, *, country: str | None,
                        cache: CrawlCache | None = None, max_pages: int | None = None,
                        use_proxy: bool = True,
                        progress: Callable[[int, int, int], None] | None = None) -> dict[str, Any]:
    """Crawl every landing page observed in one scan, with the scan's country profile."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT l.advertiser_id,l.landing_key,COALESCE(NULLIF(o.observed_url,''),l.original_url,l.normalized_url) AS url
               FROM pi_v2_landing_observations o
               JOIN pi_v2_landing_pages l ON l.advertiser_id=o.advertiser_id AND l.landing_key=o.landing_key
               WHERE o.scan_run_id=%s AND o.advertiser_id=%s
               ORDER BY l.last_seen_at DESC,l.landing_key""",
            (scan_run_id, advertiser_id),
        )
        rows = cur.fetchall()
    if max_pages is not None:
        rows = rows[:max_pages]
    return _crawl_rows(rows, country=country, scan_run_id=scan_run_id, cache=cache,
                       use_proxy=use_proxy, progress=progress)


def crawl_advertiser_landings(advertiser_id: str, *, country: str | None, limit: int | None = None,
                              active_only: bool = True, use_proxy: bool = True) -> dict[str, Any]:
    """Crawl an advertiser's known landing pages outside a scan (CLI use)."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            f"""SELECT advertiser_id,landing_key,COALESCE(NULLIF(original_url,''),normalized_url) AS url
                FROM pi_v2_landing_pages WHERE advertiser_id=%s {'AND is_active' if active_only else ''}
                ORDER BY last_seen_at DESC,landing_key {'LIMIT %s' if limit else ''}""",
            (advertiser_id, limit) if limit else (advertiser_id,),
        )
        rows = cur.fetchall()
    return _crawl_rows(rows, country=country, scan_run_id=None, cache=None, use_proxy=use_proxy)


def cached_fetcher(cache: CrawlCache, fallback: Callable[[str, float], FetchResult]) -> Callable[[str, float], FetchResult]:
    """Landing-content fetcher that reuses HTML from the browser crawl, so content
    analysis sees the same page a local visitor saw. Falls back for pages not crawled."""

    def fetch(url: str, timeout: float) -> FetchResult:
        hit = cache.get(url)
        if hit is not None and hit[2]:
            return hit
        return fallback(url, timeout)

    return fetch
