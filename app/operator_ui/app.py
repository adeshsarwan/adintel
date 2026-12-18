from __future__ import annotations
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Form, HTTPException, Request, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.encoders import jsonable_encoder
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from app.db.migrations import migrate
from app.db.validation import validate
from app.operator_ui import queries
from app.operator_ui.auth import (
    SESSION_COOKIE,
    SESSION_MAX_AGE_SECONDS,
    authenticate,
    create_session_cookie,
    read_session_cookie,
    require_auth_configured,
)
from app.operator_ui.formatters import count_label, human_datetime, human_machine_label
from app.scanner.service import ScanOptions, parse_advertiser, start_scan
from app.crawler.profiles import proxy_for

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Publisher Intelligence v2")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")

templates.env.filters["human_datetime"] = human_datetime
templates.env.filters["human_date_time"] = human_datetime
templates.env.filters["human_machine_label"] = human_machine_label
templates.env.filters["count_label"] = count_label

@app.on_event("startup")
def startup():
    require_auth_configured()
    migrate()


def render(request: Request, name: str, context: dict):
    return templates.TemplateResponse(
        request=request,
        name=name,
        context={"request": request, "current_user": getattr(request.state, "user_email", None), **context},
    )


def _is_public_path(path: str) -> bool:
    return path == "/login" or path == "/health" or path.startswith("/static/")


def _safe_next(value: str | None) -> str:
    candidate = (value or "/").strip() or "/"
    if not candidate.startswith("/") or candidate.startswith("//") or candidate.startswith("/login"):
        return "/"
    return candidate


@app.middleware("http")
async def require_operator_session(request: Request, call_next):
    if _is_public_path(request.url.path):
        return await call_next(request)
    user_email = read_session_cookie(request.cookies.get(SESSION_COOKIE))
    if user_email:
        request.state.user_email = user_email
        return await call_next(request)
    next_url = str(request.url.path)
    if request.url.query:
        next_url = f"{next_url}?{request.url.query}"
    return RedirectResponse(f"/login?{urlencode({'next': next_url})}", status_code=303)


RELATIONSHIP_FILTERS = ("advertiser_id", "campaign_key", "topic_key", "landing_key", "story_id")


def relationship_filters(**values: str) -> dict[str, str]:
    return {key: str(values.get(key) or "").strip() for key in RELATIONSHIP_FILTERS}


def filter_query(filters: dict[str, str], *, include_type: bool = True, overrides: dict[str, str] | None = None) -> str:
    merged = {**filters, **(overrides or {})}
    params = {
        key: value
        for key, value in merged.items()
        if value and (include_type or key != "type") and not (key == "type" and value == "all")
    }
    return urlencode(params)


def filter_url(path: str, filters: dict[str, str], *, overrides: dict[str, str] | None = None) -> str:
    query = filter_query(filters, overrides=overrides)
    return f"{path}?{query}" if query else path


def active_filter_chips(path: str, filters: dict[str, str], labels: dict[str, str]) -> list[dict[str, str]]:
    chip_titles = {
        "advertiser_id": "Advertiser",
        "campaign_key": "Campaign",
        "topic_key": "Topic",
        "landing_key": "Landing",
        "story_id": "Story",
    }
    chips = []
    for key in RELATIONSHIP_FILTERS:
        if not filters.get(key):
            continue
        next_filters = {**filters, key: ""}
        chips.append({
            "key": key,
            "label": chip_titles[key],
            "value": labels.get(key) or filters[key],
            "clear_url": filter_url(path, next_filters),
        })
    return chips


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = Query("/")):
    if read_session_cookie(request.cookies.get(SESSION_COOKIE)):
        return RedirectResponse(_safe_next(next), status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"request": request, "next": _safe_next(next), "error": False},
    )


@app.post("/login", response_class=HTMLResponse)
def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
):
    destination = _safe_next(next)
    if not authenticate(email, password):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"request": request, "next": destination, "error": True},
            status_code=401,
        )
    response = RedirectResponse(destination, status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        create_session_cookie(email.strip()),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=True,
        samesite="lax",
    )
    return response


@app.get("/logout")
def logout():
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=True, samesite="lax")
    return response


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    counts, scans, advertisers = queries.dashboard()
    return render(request, "dashboard.html", {"counts": counts, "scans": scans, "advertisers": advertisers})

@app.post("/scans")
def create_scan(advertiser_input: str=Form(...), region: str=Form("anywhere"), ad_limit: int=Form(50),
                fetch_detail_pages: bool=Form(False), decode_creative_previews: bool=Form(False),
                continue_pipeline: bool=Form(False), headless: bool=Form(True)):
    try:
        parse_advertiser(advertiser_input)
        scan_id = start_scan(ScanOptions(advertiser_input=advertiser_input, region=region, ad_limit=max(1, min(ad_limit, 200)),
            fetch_detail_pages=fetch_detail_pages, decode_creative_previews=decode_creative_previews,
            continue_pipeline=continue_pipeline, headless=headless))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return RedirectResponse(f"/scans/{scan_id}", status_code=303)

@app.get("/scans/{scan_id}", response_class=HTMLResponse)
def scan_page(request: Request, scan_id: int):
    run, stages = queries.scan_detail(scan_id)
    if not run:
        raise HTTPException(404, "Scan not found")
    return render(request, "scan.html", {"run": run, "stages": stages})

@app.get("/api/scans/{scan_id}")
def scan_api(scan_id: int):
    run, stages = queries.scan_detail(scan_id)
    if not run:
        raise HTTPException(404, "Scan not found")
    return jsonable_encoder({"run": dict(run), "stages": [dict(x) for x in stages]})

@app.get("/advertisers/{advertiser_id}", response_class=HTMLResponse)
def advertiser_page(request: Request, advertiser_id: str):
    advertiser, scans, creatives, landings, observations = queries.advertiser_detail(advertiser_id)
    if not advertiser:
        raise HTTPException(404, "Advertiser not found")
    return render(request, "advertiser.html", {"advertiser": advertiser, "scans": scans, "creatives": creatives, "landings": landings, "observations": observations})

@app.get("/validation", response_class=HTMLResponse)
def validation_page(request: Request):
    return render(request, "validation.html", {"result": validate()})

LIST_PAGES = {
    "landing-pages": ("LIVE EVIDENCE", "Landing Pages", "Captured and normalized advertiser destinations with lifecycle and observation state."),
    "gallery": ("LIVE EVIDENCE", "Creative Gallery", "Image and video evidence in one visual explorer."),
    "stories": ("DERIVED INTELLIGENCE", "Stories", "Canonical publishable content objects mapped from landing-page evidence."),
    "campaigns": ("DERIVED INTELLIGENCE", "Campaigns", "Advertiser paid-acquisition families inferred from landing, creative, asset, and topic evidence."),
    "topics": ("DERIVED INTELLIGENCE", "Topics", "Canonical landing-page content stories for publisher inventory, with source evidence preserved."),
    "story-opportunities": ("DERIVED INTELLIGENCE", "Story Opportunities", "Evidence-backed content opportunities for content-arbitrage advertisers."),
    "game-opportunities": ("DERIVED INTELLIGENCE", "Game Opportunities", "Evidence-backed game and app opportunities for H5 advertisers."),
    "scan-runs": ("OPERATIONS", "Scan Runs", "Every advertiser collection run with status, limits, and evidence totals."),
    "pipeline-status": ("OPERATIONS", "Pipeline Status", "Live and historical progress for each scanner and intelligence stage."),
    "advertisers": ("OPERATIONS", "Advertisers", "Registry of monitored advertisers and their latest evidence activity."),
}

COLUMNS = {

    "campaigns": [("canonical_title","Campaign"),("campaign_type","Type"),("creative_count","Creatives"),("landing_count","Landings"),("topic_count","Topics"),("advertiser_id","Advertiser"),("last_seen_at","Last seen")],
    "stories": [("canonical_headline","Story"),("generation_status","Generation"),("publication_status","Publication"),("landing_count","Landings"),("campaign_count","Campaigns"),("creative_count","Creatives"),("live_url","Live URL"),("last_seen_at","Last seen")],
    "topics": [("canonical_title","Topic"),("topic_summary","Type / Status"),("landing_count","Landings"),("creative_count","Creatives"),("campaign_count","Campaigns"),("advertiser_id","Advertiser"),("last_seen_at","Last seen")],
    "story-opportunities": [("id","ID"),("advertiser_id","Advertiser"),("title","Opportunity"),("status","Status"),("evidence_score","Score"),("generated_at","Generated")],
    "game-opportunities": [("id","ID"),("advertiser_id","Advertiser"),("title","Opportunity"),("status","Status"),("evidence_score","Score"),("generated_at","Generated")],
    "scan-runs": [("id","Run"),("status","Status"),("requested_limit","Requested"),("discovered_creatives","Creatives"),("discovered_landings","Landings"),("started_at","Started"),("finished_at","Finished"),("elapsed_seconds","Duration (s)"),("region","Region"),("advertiser_id","Advertiser")],
    "pipeline-status": [("scan_run_id","Run"),("stage_key","Stage"),("status","Status"),("items_completed","Completed"),("items_total","Total"),("items_failed","Failed"),("last_message","Last message")],
    "advertisers": [("advertiser_id","Advertiser"),("display_name","Name"),("advertiser_type","Type"),("status","Status"),("first_seen_at","First seen"),("last_seen_at","Last seen")],
}

def column_defs(kind: str):
    status_keys = {"status", "latest_scan_status", "capture_status", "download_status", "topic_status"}
    defs = []
    for key, label in COLUMNS[kind]:
        link_prefix = None
        if key == "advertiser_id":
            link_prefix = "/advertisers/"
        elif kind == "scan-runs" and key == "id":
            link_prefix = "/scans/"
        defs.append({"key": key, "label": label, "status": key in status_keys, "link_prefix": link_prefix})
    return defs

CRAWL_COUNTRY_CHOICES = [
    ("BR", "Brazil"), ("AR", "Argentina"), ("DE", "Germany"), ("ES", "Spain"), ("FR", "France"),
    ("IT", "Italy"), ("PT", "Portugal"), ("NL", "Netherlands"), ("PL", "Poland"), ("RO", "Romania"),
    ("AT", "Austria"), ("BE", "Belgium"), ("GB", "United Kingdom"), ("IE", "Ireland"), ("SE", "Sweden"),
]


def _run_url_crawl(url: str, country: str | None) -> None:
    from app.crawler.landing_browser import LandingBrowser
    from app.crawler.service import persist_crawl

    try:
        with LandingBrowser() as browser:
            persist_crawl(browser.crawl(url, country=country))
    except Exception as exc:  # surfaced through the failures list on the page
        from app.crawler.landing_browser import CrawlResult

        persist_crawl(CrawlResult(requested_url=url, country=country, device="", locale="", proxy_used=False,
                                  status="failed", error=f"{type(exc).__name__}: {exc}"[:500]))


@app.get("/intelligence/niches", response_class=HTMLResponse)
def niches_page(request: Request, country: str = Query(""), niche: str = Query(""), queued: str = Query("")):
    country = country.strip().upper()
    return render(request, "niches.html", {
        "country": country,
        "niche": niche,
        "queued": queued,
        "countries": queries.niche_countries(),
        "summary": queries.niche_summary(country),
        "crawls": queries.niche_crawls(country, niche),
        "failures": queries.recent_crawl_failures(),
        "crawl_countries": CRAWL_COUNTRY_CHOICES,
        "proxy_configured": proxy_for("BR") is not None,
    })


@app.get("/intelligence/niches/crawl/{crawl_id}", response_class=HTMLResponse)
def niche_crawl_detail(request: Request, crawl_id: int):
    crawl = queries.crawl_detail(crawl_id)
    if not crawl:
        raise HTTPException(404, "Crawl not found")
    return render(request, "niche_crawl.html", {"c": crawl, "stack": crawl.get("ad_stack") or {}, "ads_txt": crawl.get("ads_txt") or {}})


@app.post("/intelligence/niches/crawl")
def niches_crawl(url: str = Form(...), country: str = Form("")):
    import threading
    from urllib.parse import urlparse as _urlparse

    url = url.strip()
    if _urlparse(url).scheme not in {"http", "https"} or not _urlparse(url).netloc:
        raise HTTPException(422, "Enter a full http(s) URL")
    code = country.strip().upper() or None
    threading.Thread(target=_run_url_crawl, args=(url, code), daemon=True).start()
    return RedirectResponse("/intelligence/niches?" + urlencode({"queued": url, "country": code or ""}), status_code=303)


@app.get("/evidence/landing-pages", response_class=HTMLResponse)
def landing_pages_page(
    request: Request,
    advertiser_id: str = Query(""),
    campaign_key: str = Query(""),
    topic_key: str = Query(""),
    landing_key: str = Query(""),
    story_id: str = Query(""),
):
    filters = relationship_filters(
        advertiser_id=advertiser_id,
        campaign_key=campaign_key,
        topic_key=topic_key,
        landing_key=landing_key,
        story_id=story_id,
    )
    labels = queries.relationship_filter_labels(filters)
    return render(
        request,
        "landing_pages.html",
        {
            "rows": queries.landing_pages(filters),
            "filters": filters,
            "active_filters": active_filter_chips("/evidence/landing-pages", filters, labels),
            "clear_filters_url": "/evidence/landing-pages",
        },
    )

@app.get("/evidence/gallery", response_class=HTMLResponse)
def gallery_page(
    request: Request,
    type: str = Query("all"),
    q: str = Query(""),
    advertiser: str = Query(""),
    campaign: str = Query(""),
    advertiser_id: str = Query(""),
    campaign_key: str = Query(""),
    topic_key: str = Query(""),
    landing_key: str = Query(""),
    story_id: str = Query(""),
):
    filters = {
        "type": type if type in {"all", "image", "video"} else "all",
        "q": q.strip(),
        "advertiser": advertiser.strip(),
        "campaign": campaign.strip(),
        **relationship_filters(
            advertiser_id=advertiser_id,
            campaign_key=campaign_key,
            topic_key=topic_key,
            landing_key=landing_key,
            story_id=story_id,
        ),
    }
    labels = queries.relationship_filter_labels(filters)
    type_urls = {
        media_type: filter_url("/evidence/gallery", filters, overrides={"type": media_type})
        for media_type in ("all", "image", "video")
    }
    return render(
        request,
        "gallery.html",
        {
            "rows": queries.gallery(
                asset_type=filters["type"],
                search=filters["q"],
                advertiser=filters["advertiser"],
                campaign=filters["campaign"],
                advertiser_id=filters["advertiser_id"],
                campaign_key=filters["campaign_key"],
                topic_key=filters["topic_key"],
                landing_key=filters["landing_key"],
                story_id=filters["story_id"],
            ),
            "filters": filters,
            "type_urls": type_urls,
            "active_filters": active_filter_chips("/evidence/gallery", filters, labels),
            "clear_filters_url": "/evidence/gallery",
        },
    )

@app.get("/evidence/{kind}", response_class=HTMLResponse)
def evidence_legacy_redirect(kind: str):
    if kind in {"creatives", "media", "videos"}:
        type_filter = "video" if kind == "videos" else ("image" if kind == "media" else "all")
        return RedirectResponse(f"/evidence/gallery?type={type_filter}", status_code=302)
    raise HTTPException(404)

@app.get("/intelligence/{kind}", response_class=HTMLResponse)
def intelligence_listing(
    request: Request,
    kind: str,
    advertiser_id: str = Query(""),
    campaign_key: str = Query(""),
    topic_key: str = Query(""),
    landing_key: str = Query(""),
    story_id: str = Query(""),
):
    if kind not in {"stories", "campaigns", "topics", "story-opportunities", "game-opportunities"}:
        raise HTTPException(404)
    section, title, description = LIST_PAGES[kind]
    filters = relationship_filters(
        advertiser_id=advertiser_id,
        campaign_key=campaign_key,
        topic_key=topic_key,
        landing_key=landing_key,
        story_id=story_id,
    )
    labels = queries.relationship_filter_labels(filters)
    return render(
        request,
        "listing.html",
        {
            "kind": kind,
            "section": section,
            "title": title,
            "description": description,
            "rows": queries.listing(kind, filters),
            "columns": column_defs(kind),
            "filters": filters,
            "active_filters": active_filter_chips(f"/intelligence/{kind}", filters, labels),
            "clear_filters_url": f"/intelligence/{kind}",
            "action_scan": False,
        },
    )


@app.get("/intelligence/stories/{story_id}", response_class=HTMLResponse)
def story_detail_page(request: Request, story_id: int):
    story, landings, campaigns, creatives, fingerprints = queries.story_detail(story_id)
    if not story:
        raise HTTPException(404, "Story not found")
    return render(
        request,
        "story_detail.html",
        {
            "story": story,
            "landings": landings,
            "campaigns": campaigns,
            "creatives": creatives,
            "fingerprints": fingerprints,
        },
    )


@app.get("/operations/{kind}", response_class=HTMLResponse)
def operations_listing(request: Request, kind: str):
    if kind == "settings":
        return render(request, "listing.html", {"section": "OPERATIONS", "title": "Settings", "description": "Runtime settings are currently sourced from the local .env file.", "rows": [], "columns": [{"key":"setting","label":"Setting","status":False,"link_prefix":None}], "action_scan": False})
    if kind not in {"scan-runs", "pipeline-status", "advertisers"}:
        raise HTTPException(404)
    section, title, description = LIST_PAGES[kind]
    return render(request, "listing.html", {"section": section, "title": title, "description": description, "rows": queries.listing(kind), "columns": column_defs(kind), "action_scan": kind == "scan-runs"})
