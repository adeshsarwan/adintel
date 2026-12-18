from __future__ import annotations

import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlparse

from app.config import env
from app.crawler.ad_stack import COLLECT_JS, PROBE_JS, host_of, parse_ads_txt, summarize_ad_stack, vendor_for_host

AD_URL_HINTS = ("/gampad/", "/pagead/", "/adsense/", "/afs/", "syndicatedsearch.goog", "prebid", "/openrtb", "/bid")
from app.crawler.profiles import ProxySettings, profile_for, proxy_for

BLOCKED_RESOURCE_TYPES = {"image", "media", "font"}
HIDE_AUTOMATION_JS = "Object.defineProperty(Navigator.prototype, 'webdriver', { get: () => undefined });"


def _flag(name: str, default: str) -> bool:
    return (env(name, default) or default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class CrawlResult:
    requested_url: str
    country: str | None
    device: str
    locale: str
    proxy_used: bool
    final_url: str | None = None
    http_status: int | None = None
    redirect_chain: list[dict[str, Any]] = field(default_factory=list)
    page_title: str | None = None
    page_language: str | None = None
    html: str | None = None
    ad_stack: dict[str, Any] = field(default_factory=dict)
    ads_txt: dict[str, Any] = field(default_factory=dict)
    request_count: int = 0
    elapsed_ms: int = 0
    status: str = "pending"
    error: str | None = None

    def to_dict(self, *, include_html: bool = False) -> dict[str, Any]:
        data = asdict(self)
        if not include_html:
            data.pop("html", None)
        return data


class LandingBrowser:
    """One Chromium instance; each landing page gets a fresh context (cookies, proxy session).

    Use as a context manager:
        with LandingBrowser() as browser:
            result = browser.crawl("https://example.com/article", country="BR")
    """

    def __init__(self, *, headless: bool | None = None, observe_seconds: float | None = None,
                 block_media: bool | None = None, use_proxy: bool = True, nav_timeout_ms: int = 45000) -> None:
        self.headless = _flag("PI_CRAWL_HEADLESS", "1") if headless is None else headless
        self.observe_seconds = float(env("PI_CRAWL_OBSERVE_SECONDS", "20") or 20) if observe_seconds is None else observe_seconds
        self.block_media = _flag("PI_CRAWL_BLOCK_MEDIA", "1") if block_media is None else block_media
        self.use_proxy = use_proxy
        self.nav_timeout_ms = nav_timeout_ms
        self._pw = None
        self._browser = None

    def __enter__(self) -> "LandingBrowser":
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError("Playwright is not installed. Run: pip install -r requirements.txt && playwright install chromium") from exc
        self._pw = sync_playwright().start()
        launch_args: dict[str, Any] = {
            "headless": self.headless,
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        if self.use_proxy and proxy_for(None) is not None:
            # Chromium needs a launch-level proxy before contexts can set their own.
            launch_args["proxy"] = {"server": "http://per-context"}
        self._browser = self._pw.chromium.launch(**launch_args)
        return self

    def __exit__(self, *exc: Any) -> None:
        try:
            if self._browser:
                self._browser.close()
        finally:
            if self._pw:
                self._pw.stop()

    def crawl(self, url: str, *, country: str | None = None) -> CrawlResult:
        if self._browser is None or self._pw is None:
            raise RuntimeError("LandingBrowser must be used inside a 'with' block")
        profile = profile_for(country)
        proxy: ProxySettings | None = proxy_for(profile.country, session=secrets.token_hex(6)) if self.use_proxy else None
        result = CrawlResult(requested_url=url, country=profile.country, device=profile.device,
                             locale=profile.locale, proxy_used=proxy is not None)
        started = time.monotonic()
        device = dict(self._pw.devices.get(profile.device) or {})
        device.pop("default_browser_type", None)
        context_args: dict[str, Any] = {
            **device,
            "locale": profile.locale,
            "timezone_id": profile.timezone_id,
            "extra_http_headers": {"Accept-Language": f"{profile.locale},{profile.locale.split('-')[0]};q=0.9"},
            "ignore_https_errors": True,
        }
        if proxy is not None:
            context_args["proxy"] = proxy.for_playwright()
        context = self._browser.new_context(**context_args)
        try:
            context.add_init_script(HIDE_AUTOMATION_JS)
            context.add_init_script(PROBE_JS)
            if self.block_media:
                context.route("**/*", lambda route: route.abort() if route.request.resource_type in BLOCKED_RESOURCE_TYPES else route.continue_())
            page = context.new_page()
            hops: list[dict[str, Any]] = []
            hosts: set[str] = set()
            ad_urls: list[str] = []
            request_count = 0

            def on_request(request: Any) -> None:
                nonlocal request_count
                request_count += 1
                host = host_of(request.url)
                if host:
                    hosts.add(host)
                    if len(ad_urls) < 400 and (vendor_for_host(host) or any(h in request.url for h in AD_URL_HINTS)):
                        ad_urls.append(request.url)
                try:
                    if request.is_navigation_request() and request.frame == page.main_frame:
                        hops.append({"url": request.url, "status": None, "_req": request})
                except Exception:
                    pass

            def on_response(response: Any) -> None:
                for hop in reversed(hops):
                    if hop.get("_req") is response.request and hop["status"] is None:
                        hop["status"] = response.status
                        location = response.headers.get("location")
                        if location:
                            hop["location"] = location
                        break

            page.on("request", on_request)
            page.on("response", on_response)
            page.goto(url, wait_until="domcontentloaded", timeout=self.nav_timeout_ms)
            try:
                page.wait_for_load_state("load", timeout=15000)
            except Exception:
                pass
            # Let JS redirects and ad auctions start, then scroll so lazy ad slots load.
            page.wait_for_timeout(2500)
            for _ in range(4):
                try:
                    page.evaluate("window.scrollBy(0, Math.round(window.innerHeight * 0.9))")
                except Exception:
                    break
                page.wait_for_timeout(700)
            remaining = max(0.0, self.observe_seconds - 5.3)
            if remaining:
                page.wait_for_timeout(int(remaining * 1000))

            raw = page.evaluate(COLLECT_JS)
            result.final_url = page.url
            result.html = page.content()
            result.page_title = raw.get("title")
            result.page_language = raw.get("lang")
            result.redirect_chain = _chain(hops)
            result.http_status = next((h["status"] for h in reversed(result.redirect_chain) if h.get("status")), None)
            result.request_count = request_count
            first_party = host_of(result.final_url or url)
            result.ad_stack = summarize_ad_stack(raw, (h for h in hosts if h != first_party), ad_urls)
            result.ads_txt = self._fetch_ads_txt(context, result.final_url or url)
            result.status = "captured" if (result.http_status or 200) < 400 else "failed"
            if result.status == "failed":
                result.error = f"HTTP {result.http_status}"
        except Exception as exc:
            result.status = "failed"
            result.error = f"{type(exc).__name__}: {exc}"[:500]
        finally:
            result.elapsed_ms = int((time.monotonic() - started) * 1000)
            try:
                context.close()
            except Exception:
                pass
        return result

    def _fetch_ads_txt(self, context: Any, page_url: str) -> dict[str, Any]:
        parsed = urlparse(page_url)
        host = (parsed.hostname or "").lower()
        if not host:
            return parse_ads_txt(None)
        candidates = [host]
        labels = host.split(".")
        if len(labels) > 2 and labels[0] != "www":
            candidates.append(".".join(labels[1:]))
        port = f":{parsed.port}" if parsed.port else ""
        for candidate in candidates:
            try:
                response = context.request.get(f"{parsed.scheme}://{candidate}{port}/ads.txt", timeout=10000)
                if response.ok:
                    summary = parse_ads_txt(response.text())
                    if summary["found"]:
                        summary["url"] = f"{parsed.scheme}://{candidate}{port}/ads.txt"
                        return summary
            except Exception:
                continue
        return parse_ads_txt(None)


def _chain(hops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    chain = []
    for index, hop in enumerate(hops):
        status = hop.get("status")
        if status is not None and 300 <= status < 400:
            kind = "http_redirect"
        elif index < len(hops) - 1:
            kind = "client_redirect"  # page answered, then moved on by JS or meta refresh
        else:
            kind = "final"
        item = {"url": hop["url"], "status": status, "type": kind}
        if hop.get("location"):
            item["location"] = hop["location"]
        chain.append(item)
    return chain
