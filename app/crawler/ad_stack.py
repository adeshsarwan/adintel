"""Ad-stack detection: what a landing page runs to earn money, and what bids it sees.

Two JavaScript snippets run in the page:
  PROBE_JS   is injected before any page script. It queues listeners on
             googletag (Ad Manager) and pbjs (Prebid) the standard way, through
             their command queues, so every render and bid is recorded,
             including ad refreshes.
  COLLECT_JS runs at the end of the visit and reads the current state:
             Ad Manager slots, Prebid bid responses (also for Prebid builds
             with a custom global name), AdSense units, ad iframes and sticky
             ad containers.

summarize_ad_stack() turns that raw output into one plain dict that is stored
per crawl and used to compare niches.
"""
from __future__ import annotations

import re
import statistics
from typing import Any, Iterable
from urllib.parse import urlparse

PROBE_JS = r"""
(() => {
  if (window.__piProbe) return;
  const P = window.__piProbe = { renders: [], viewable: [], bids: [], auctions: 0, started: Date.now() };
  const now = () => Date.now() - P.started;
  try {
    window.googletag = window.googletag || { cmd: [] };
    window.googletag.cmd = window.googletag.cmd || [];
    window.googletag.cmd.push(function () {
      try {
        const pa = window.googletag.pubads();
        pa.addEventListener('slotRenderEnded', function (e) {
          try {
            P.renders.push({
              id: e.slot.getSlotElementId(), path: e.slot.getAdUnitPath(), empty: !!e.isEmpty,
              size: Array.isArray(e.size) ? e.size : null, advertiserId: e.advertiserId || null,
              lineItemId: e.lineItemId || null, creativeId: e.creativeId || null, t: now()
            });
          } catch (_) {}
        });
        pa.addEventListener('impressionViewable', function (e) {
          try { P.viewable.push({ id: e.slot.getSlotElementId(), t: now() }); } catch (_) {}
        });
      } catch (_) {}
    });
  } catch (_) {}
  const hookPrebid = (name) => {
    try {
      const g = window[name] = window[name] || { que: [] };
      g.que = g.que || [];
      g.que.push(function () {
        try {
          // Read the global again: some builds replace the placeholder object.
          const live = window[name] || g;
          live.onEvent('bidResponse', function (b) {
            try {
              P.bids.push({
                global: name, bidder: b.bidderCode || b.bidder, cpm: b.cpm, currency: b.currency,
                unit: b.adUnitCode, size: b.size || (b.width + 'x' + b.height), mediaType: b.mediaType, t: now()
              });
            } catch (_) {}
          });
          live.onEvent('auctionEnd', function () { P.auctions += 1; });
        } catch (_) {}
      });
    } catch (_) {}
  };
  hookPrebid('pbjs');
})();
"""

COLLECT_JS = r"""
() => {
  const P = window.__piProbe || { renders: [], viewable: [], bids: [], auctions: 0 };
  const out = {
    probe: { renders: P.renders.slice(0, 500), viewable: P.viewable.slice(0, 500), bids: P.bids.slice(0, 2000), auctions: P.auctions }
  };
  const gt = window.googletag;
  out.gpt = { loaded: !!(gt && gt.apiReady), slots: [] };
  try {
    if (gt && gt.apiReady && gt.pubads) {
      out.gpt.slots = gt.pubads().getSlots().slice(0, 200).map(s => {
        let info = null, sizes = [];
        try { const r = s.getResponseInformation(); if (r) info = { advertiserId: r.advertiserId, lineItemId: r.lineItemId, creativeId: r.creativeId }; } catch (_) {}
        try { sizes = s.getSizes().map(z => typeof z === 'string' ? z : (z.getWidth() + 'x' + z.getHeight())); } catch (_) {}
        return { id: s.getSlotElementId(), path: s.getAdUnitPath(), sizes, info };
      });
    }
  } catch (_) {}
  const names = Array.from(new Set([...(Array.isArray(window._pbjsGlobals) ? window._pbjsGlobals : []), 'pbjs']))
    .filter(n => window[n] && typeof window[n].getBidResponses === 'function');
  out.prebid = names.map(n => {
    const g = window[n];
    let resp = {}, wins = [], units = [], version = null, timeout = null;
    try { resp = g.getBidResponses() || {}; } catch (_) {}
    try { wins = g.getAllWinningBids() || []; } catch (_) {}
    try { units = (g.adUnits || []).map(u => ({ code: u.code, bidders: (u.bids || []).map(b => b.bidder) })); } catch (_) {}
    try { version = g.version || null; } catch (_) {}
    try { timeout = g.getConfig('bidderTimeout'); } catch (_) {}
    const bids = [];
    Object.keys(resp).forEach(code => ((resp[code] || {}).bids || []).forEach(b => bids.push({
      unit: code, bidder: b.bidderCode || b.bidder, cpm: b.cpm, currency: b.currency,
      size: b.size || (b.width + 'x' + b.height), mediaType: b.mediaType
    })));
    return {
      global: n, version, timeout, adUnits: units.slice(0, 100), bids: bids.slice(0, 2000),
      winning: wins.slice(0, 200).map(b => ({ unit: b.adUnitCode, bidder: b.bidderCode, cpm: b.cpm, currency: b.currency }))
    };
  });
  const ins = Array.from(document.querySelectorAll('ins.adsbygoogle'));
  out.adsense = { units: ins.length, clients: Array.from(new Set(ins.map(i => i.getAttribute('data-ad-client')).filter(Boolean))) };
  out.apstag = !!window.apstag;
  out.scripts = Array.from(document.scripts).map(s => s.src).filter(Boolean).slice(0, 400);
  out.inline = Array.from(document.scripts).filter(s => !s.src).map(s => s.textContent || '').join('\n').slice(0, 300000);
  const adFrames = Array.from(document.querySelectorAll('iframe')).filter(f =>
    /google_ads_iframe|aswift_|safeframe|doubleclick|googlesyndication|amazon-adsystem|syndicatedsearch|master-\d/i.test((f.id || '') + ' ' + (f.src || '') + ' ' + (f.name || '')));
  out.adFrames = adFrames.length;
  let sticky = 0;
  adFrames.forEach(f => {
    let el = f;
    while (el && el !== document.body && el !== document.documentElement) {
      const pos = getComputedStyle(el).position;
      if (pos === 'fixed' || pos === 'sticky') { sticky += 1; break; }
      el = el.parentElement;
    }
  });
  out.stickyAdFrames = sticky;
  out.relatedSearchBlocks = document.querySelectorAll('[id*="relatedsearch" i],[class*="related-search" i],[id^="afscontainer" i],[id^="relatedsearches" i]').length;
  out.title = document.title || null;
  out.lang = document.documentElement.lang || null;
  return out;
}
"""

# Hostname suffix -> vendor. Used to list the ad-tech a page calls.
AD_VENDORS: dict[str, str] = {
    "doubleclick.net": "Google Ad Manager",
    "googletagservices.com": "Google Ad Manager",
    "securepubads.g.doubleclick.net": "Google Ad Manager",
    "googlesyndication.com": "Google AdSense/AdX",
    "syndicatedsearch.goog": "Google AdSense for Search",
    "adtrafficquality.google": "Google ad quality",
    "amazon-adsystem.com": "Amazon (APS/TAM)",
    "adnxs.com": "Xandr",
    "rubiconproject.com": "Magnite (Rubicon)",
    "pubmatic.com": "PubMatic",
    "openx.net": "OpenX",
    "casalemedia.com": "Index Exchange",
    "criteo.com": "Criteo",
    "criteo.net": "Criteo",
    "lijit.com": "Sovrn",
    "3lift.com": "TripleLift",
    "sharethrough.com": "Sharethrough",
    "teads.tv": "Teads",
    "smartadserver.com": "Equativ (Smart)",
    "adform.net": "Adform",
    "improvedigital.com": "Improve Digital",
    "richaudience.com": "Rich Audience",
    "seedtag.com": "Seedtag",
    "onetag-sys.com": "OneTag",
    "yieldmo.com": "Yieldmo",
    "gumgum.com": "GumGum",
    "33across.com": "33Across",
    "sonobi.com": "Sonobi",
    "media.net": "Media.net",
    "ogury.io": "Ogury",
    "outbrain.com": "Outbrain",
    "taboola.com": "Taboola",
    "mgid.com": "MGID",
    "revcontent.com": "Revcontent",
    "adsrvr.org": "The Trade Desk",
    "bidswitch.net": "BidSwitch",
    "smaato.net": "Smaato",
    "e-planning.net": "e-planning",
    "missena.io": "Missena",
    "nextmillmedia.com": "Nextmillennium",
    "minutemedia-prebid.com": "Minute Media",
    "connatix.com": "Connatix",
    "primis.tech": "Primis",
    "aniview.com": "Aniview",
}

AFS_SCRIPT_HINTS = ("google.com/adsense/search/ads.js", "google.com/afs/ads", "adsense/search/async-ads.js",
                    "syndicatedsearch.goog")
AFD_SCRIPT_HINTS = ("google.com/adsense/domains/caf.js",)
_PUBID_RE = re.compile(r"""pubId['"]?\s*[:=]\s*['"]([A-Za-z0-9_-]{4,})['"]""")
_CA_PUB_RE = re.compile(r"\bca-pub-\d{6,}\b")
_GPT_NETWORK_RE = re.compile(r"^/(\d+)(?:,\d+)?/")


_IU_PARTS_RE = re.compile(r"[?&]iu_parts=([^&]+)")
_IU_RE = re.compile(r"[?&]iu=%2F(\d+)|[?&]iu=/(\d+)")
_CLIENT_RE = re.compile(r"[?&]client=([A-Za-z0-9_-]+)")


def summarize_ad_requests(urls: Iterable[str]) -> dict[str, Any]:
    """What the page's ad calls reveal, even when the page hides its ad objects."""
    from urllib.parse import unquote

    gam_calls = 0
    gam_networks: set[str] = set()
    afs_calls = 0
    afs_clients: set[str] = set()
    adsense_calls = 0
    for url in urls:
        lower = url.lower()
        if "/gampad/ads" in lower:
            gam_calls += 1
            m = _IU_PARTS_RE.search(url)
            if m:
                first = unquote(m.group(1)).split(",")[0]
                if first.isdigit():
                    gam_networks.add(first)
            m = _IU_RE.search(url)
            if m:
                gam_networks.add(m.group(1) or m.group(2))
        if "syndicatedsearch.goog" in lower or "/afs/ads" in lower or "/adsense/search/" in lower:
            afs_calls += 1
            m = _CLIENT_RE.search(url)
            if m:
                afs_clients.add(m.group(1))
        if "pagead2.googlesyndication.com/pagead/ads" in lower or "googleads.g.doubleclick.net/pagead/ads" in lower:
            adsense_calls += 1
    return {"gam_ad_calls": gam_calls, "gam_networks": sorted(gam_networks),
            "afs_calls": afs_calls, "afs_clients": sorted(afs_clients), "adsense_ad_calls": adsense_calls}


def vendor_for_host(host: str) -> str | None:
    host = (host or "").lower().strip(".")
    for suffix, vendor in AD_VENDORS.items():
        if host == suffix or host.endswith("." + suffix):
            return vendor
    return None


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and number >= 0 else None  # drop NaN and negatives


def _cpm_stats(cpms: list[float]) -> dict[str, Any]:
    if not cpms:
        return {"count": 0, "max": None, "median": None, "mean": None}
    return {
        "count": len(cpms),
        "max": round(max(cpms), 4),
        "median": round(statistics.median(cpms), 4),
        "mean": round(statistics.fmean(cpms), 4),
    }


def _merge_bids(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Bids from the live event hook and from getBidResponses(), without duplicates."""
    merged: dict[tuple, dict[str, Any]] = {}
    sources: list[dict[str, Any]] = list((raw.get("probe") or {}).get("bids") or [])
    for build in raw.get("prebid") or []:
        sources.extend(build.get("bids") or [])
    for bid in sources:
        cpm = _num(bid.get("cpm"))
        bidder = str(bid.get("bidder") or "").strip()
        if cpm is None or not bidder:
            continue
        item = {
            "bidder": bidder,
            "cpm": round(cpm, 4),
            "currency": (bid.get("currency") or "USD").upper(),
            "unit": bid.get("unit"),
            "size": bid.get("size"),
            "media_type": bid.get("mediaType"),
        }
        merged.setdefault((item["unit"], item["bidder"], item["cpm"], item["size"]), item)
    return list(merged.values())


def summarize_ad_stack(raw: dict[str, Any] | None, request_hosts: Iterable[str] = (),
                       ad_request_urls: Iterable[str] = ()) -> dict[str, Any]:
    raw = raw or {}
    ad_urls = list(ad_request_urls)
    requests_summary = summarize_ad_requests(ad_urls)
    hosts = sorted({h.lower() for h in request_hosts if h})
    scripts = [str(s) for s in raw.get("scripts") or []]
    inline = str(raw.get("inline") or "")

    # Google Ad Manager (GPT)
    gpt = raw.get("gpt") or {}
    slots = gpt.get("slots") or []
    renders = (raw.get("probe") or {}).get("renders") or []
    network_codes = sorted({m.group(1) for s in slots if (m := _GPT_NETWORK_RE.match(str(s.get("path") or "")))}
                           | {m.group(1) for r in renders if (m := _GPT_NETWORK_RE.match(str(r.get("path") or "")))})
    filled_by_slot: dict[str, int] = {}
    for render in renders:
        if not render.get("empty"):
            key = str(render.get("id") or render.get("path"))
            filled_by_slot[key] = filled_by_slot.get(key, 0) + 1
    refreshed_slots = sorted(slot for slot, count in filled_by_slot.items() if count > 1)
    network_codes = sorted(set(network_codes) | set(requests_summary["gam_networks"]))
    gpt_summary = {
        "present": bool(gpt.get("loaded") or slots or renders or requests_summary["gam_ad_calls"]),
        "network_codes": network_codes,
        "ad_calls": requests_summary["gam_ad_calls"],
        "slot_count": len(slots),
        "ad_unit_paths": sorted({str(s.get("path")) for s in slots if s.get("path")})[:100],
        "renders": len(renders),
        "filled_renders": sum(filled_by_slot.values()),
        "refreshed_slots": refreshed_slots,
        "refresh_detected": bool(refreshed_slots),
        "max_renders_per_slot": max(filled_by_slot.values(), default=0),
        "viewable_impressions": len((raw.get("probe") or {}).get("viewable") or []),
    }

    # Prebid header bidding
    builds = raw.get("prebid") or []
    bids = _merge_bids(raw)
    configured_bidders = {b for build in builds for unit in build.get("adUnits") or [] for b in unit.get("bidders") or [] if b}
    bidding_bidders = {b["bidder"] for b in bids}
    usd_cpms = [b["cpm"] for b in bids if b["currency"] == "USD" and b["cpm"] > 0]
    by_currency: dict[str, list[float]] = {}
    for bid in bids:
        if bid["cpm"] > 0:
            by_currency.setdefault(bid["currency"], []).append(bid["cpm"])
    per_bidder: dict[str, float] = {}
    for bid in bids:
        per_bidder[bid["bidder"]] = max(per_bidder.get(bid["bidder"], 0.0), bid["cpm"])
    winning = [w for build in builds for w in build.get("winning") or []]
    prebid_summary = {
        "present": bool(builds) or bool((raw.get("probe") or {}).get("bids")),
        "globals": [b.get("global") for b in builds],
        "versions": sorted({str(b.get("version")) for b in builds if b.get("version")}),
        "bidders_configured": sorted(configured_bidders),
        "bidders_responded": sorted(bidding_bidders),
        "bidder_count": len(configured_bidders | bidding_bidders),
        "auctions": int((raw.get("probe") or {}).get("auctions") or 0),
        "bids": bids[:500],
        "usd_cpm": _cpm_stats(usd_cpms),
        "cpm_by_currency": {cur: _cpm_stats(vals) for cur, vals in sorted(by_currency.items())},
        "max_cpm_by_bidder": dict(sorted(per_bidder.items(), key=lambda kv: -kv[1])),
        "winning_bids": winning[:100],
    }

    # AdSense display
    adsense_raw = raw.get("adsense") or {}
    adsense_clients = set(adsense_raw.get("clients") or [])
    adsense_script = any("adsbygoogle.js" in s for s in scripts)
    for source in scripts + [inline]:
        adsense_clients.update(_CA_PUB_RE.findall(source))
    adsense_summary = {
        "present": adsense_script or bool(adsense_raw.get("units")) or bool(requests_summary["adsense_ad_calls"]),
        "units": int(adsense_raw.get("units") or 0),
        "client_ids": sorted(adsense_clients),
    }

    # AdSense for Search / related-search units (search feeds) and parking (AFD)
    afs_script = any(h in s for s in scripts for h in AFS_SCRIPT_HINTS)
    afs_summary = {
        "present": afs_script or "_googCsa" in inline or bool(requests_summary["afs_calls"]),
        "pub_ids": sorted(set(_PUBID_RE.findall(inline)) | set(requests_summary["afs_clients"])),
        "ad_calls": requests_summary["afs_calls"],
        "related_search_blocks": int(raw.get("relatedSearchBlocks") or 0),
        "parking_caf": any(h in s for s in scripts for h in AFD_SCRIPT_HINTS),
    }

    vendors: dict[str, int] = {}
    for host in hosts:
        vendor = vendor_for_host(host)
        if vendor:
            vendors[vendor] = vendors.get(vendor, 0) + 1
    if raw.get("apstag"):
        vendors.setdefault("Amazon (APS/TAM)", 0)

    ad_frames = int(raw.get("adFrames") or 0)
    sticky = int(raw.get("stickyAdFrames") or 0)
    ad_units_estimate = max(gpt_summary["slot_count"], ad_frames) + adsense_summary["units"]

    monetization = []
    if gpt_summary["present"]:
        monetization.append("google_ad_manager")
    if prebid_summary["present"]:
        monetization.append("prebid")
    if adsense_summary["present"]:
        monetization.append("adsense")
    if afs_summary["present"]:
        monetization.append("search_feed_afs")
    if afs_summary["parking_caf"]:
        monetization.append("parking_afd")
    if "Amazon (APS/TAM)" in vendors:
        monetization.append("amazon_aps")
    if any(v in vendors for v in ("Taboola", "Outbrain", "MGID", "Revcontent")):
        monetization.append("native_widgets")

    return {
        "monetization": monetization,
        "gpt": gpt_summary,
        "prebid": prebid_summary,
        "adsense": adsense_summary,
        "search_feed": afs_summary,
        "vendors": dict(sorted(vendors.items())),
        "ad_load": {
            "ad_units_estimate": ad_units_estimate,
            "ad_iframes": ad_frames,
            "sticky_ad_iframes": sticky,
            "sticky_detected": sticky > 0,
            "refresh_detected": gpt_summary["refresh_detected"],
        },
        "third_party_hosts": len(hosts),
        "third_party_host_list": hosts[:150],
        "ad_requests_sample": [u[:400] for u in ad_urls[:40]],
    }


def parse_ads_txt(text: str | None) -> dict[str, Any]:
    """Summarize an ads.txt file. Google DIRECT seller IDs often identify the operator."""
    result: dict[str, Any] = {
        "found": False, "lines": 0, "direct": 0, "reseller": 0,
        "google_direct_pub_ids": [], "google_reseller_pub_ids": [],
        "ad_systems": [], "ownerdomain": None, "managerdomain": None,
    }
    if not text or "<html" in text[:500].lower():
        return result
    systems: set[str] = set()
    google_direct: set[str] = set()
    google_reseller: set[str] = set()
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        lower = line.lower()
        if lower.startswith("ownerdomain="):
            result["ownerdomain"] = line.split("=", 1)[1].strip()
            continue
        if lower.startswith("managerdomain="):
            result["managerdomain"] = line.split("=", 1)[1].strip()
            continue
        if "=" in line and "," not in line:
            continue  # other variables such as contact=
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3:
            continue
        domain, account, relation = parts[0].lower(), parts[1], parts[2].upper()
        result["lines"] += 1
        systems.add(domain)
        if relation == "DIRECT":
            result["direct"] += 1
            if domain == "google.com":
                google_direct.add(account)
        elif relation == "RESELLER":
            result["reseller"] += 1
            if domain == "google.com":
                google_reseller.add(account)
    result["found"] = result["lines"] > 0
    result["ad_systems"] = sorted(systems)
    result["google_direct_pub_ids"] = sorted(google_direct)
    result["google_reseller_pub_ids"] = sorted(google_reseller)
    return result


def host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
