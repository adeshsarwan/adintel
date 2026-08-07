from __future__ import annotations

import hashlib
import html
from datetime import date, datetime
from urllib.parse import quote

SITE_NAME = "Vexulor"
DEFAULT_BASE_URL = "https://vexulor.site"
STORIES_PER_PAGE = 25

SITE_CSS = """
:root{color-scheme:light;--ink:#141414;--muted:#60646f;--line:#e4e1da;--paper:#fffdf8;--bg:#f4f1ea;--accent:#2f6f73;--accent-dark:#1e4f53}
*{box-sizing:border-box}
body{margin:0;font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink);line-height:1.65}
a{color:var(--accent-dark);text-decoration:none}a:hover{text-decoration:underline}
.site-header{border-bottom:1px solid var(--line);background:rgba(255,253,248,.94);position:sticky;top:0;z-index:3;backdrop-filter:blur(14px)}
.site-header-inner{max-width:1080px;margin:0 auto;padding:18px 22px;display:flex;justify-content:space-between;align-items:center;gap:18px}
.brand{font-family:Georgia,"Times New Roman",serif;font-size:28px;font-weight:700;letter-spacing:.02em;color:#111}
.nav-link{font-size:13px;font-weight:750;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
.home-main{max-width:980px;margin:0 auto;padding:46px 22px 76px}
.home-kicker{font-size:12px;font-weight:850;text-transform:uppercase;letter-spacing:.16em;color:var(--accent);margin:0 0 12px}
.home-title{font-family:Georgia,"Times New Roman",serif;font-size:clamp(38px,7vw,62px);line-height:1;margin:0 0 14px;max-width:820px}
.home-deck{max-width:660px;color:var(--muted);font-size:17px;margin:0 0 38px}
.section-title{font-size:13px;text-transform:uppercase;letter-spacing:.14em;color:#7b7468;margin:0 0 14px}
.story-list{display:grid;border-top:2px solid #24211d}
.story-row{display:grid;grid-template-columns:1fr 170px;gap:22px;padding:22px 0;border-bottom:1px solid var(--line)}
.story-row h3{font-family:Georgia,"Times New Roman",serif;font-size:27px;line-height:1.12;margin:0 0 8px;color:#121212}
.story-row p{margin:0;color:var(--muted);font-size:15px}
.story-meta{font-size:12px;color:#8b8173;text-transform:uppercase;letter-spacing:.08em;display:grid;gap:7px;align-content:start}
.pagination{display:flex;gap:8px;flex-wrap:wrap;margin-top:28px;align-items:center}
.pagination a,.pagination span{min-width:34px;height:34px;border:1px solid var(--line);display:grid;place-items:center;padding:0 10px;background:var(--paper);color:#45413b;font-size:13px}
.pagination .current{background:#24211d;color:#fff;border-color:#24211d}
.pagination .disabled{color:#aaa;background:#eee9df}
.article-main{max-width:820px;margin:0 auto;padding:46px 22px 76px}
.article-kicker{font-size:12px;font-weight:850;text-transform:uppercase;letter-spacing:.16em;color:var(--accent);margin:0 0 16px}
.article-title{font-family:Georgia,"Times New Roman",serif;font-size:clamp(36px,6vw,66px);line-height:1;margin:0 0 18px;letter-spacing:0}
.article-summary{font-size:20px;line-height:1.55;color:#4c4d53;margin:0 0 18px}
.article-meta{font-size:13px;color:#81786c;margin:0 0 36px}
.article-body{font-family:Georgia,"Times New Roman",serif;font-size:20px;line-height:1.82}
.article-body p{margin:0 0 24px}
.article-footer{margin-top:46px;padding-top:22px;border-top:1px solid var(--line);font-size:13px;color:var(--muted)}
.more-stories{margin-top:34px;padding-top:18px;border-top:1px solid var(--line);font-size:14px}
.site-footer{border-top:1px solid var(--line);padding:26px 22px;color:#777065;font-size:13px}
.site-footer-inner{max-width:1080px;margin:0 auto;display:flex;justify-content:space-between;gap:18px}
.empty-state{background:var(--paper);border:1px solid var(--line);padding:28px;color:var(--muted)}
@media(max-width:700px){.site-header-inner,.site-footer-inner{align-items:flex-start;flex-direction:column}.home-main,.article-main{padding-top:34px}.article-body{font-size:18px}.story-row{grid-template-columns:1fr;gap:10px}.story-row h3{font-size:24px}}
""".strip()


def canonical_story_url(base_url: str, slug: str) -> str:
    return f"{base_url.rstrip('/')}/stories/{quote(slug.strip('/'))}/"


def content_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def story_publication_date(story: dict) -> object:
    return story.get("published_at") or story.get("last_seen_at") or story.get("updated_at") or story.get("created_at")


def readable_date(value: object) -> str:
    if isinstance(value, datetime):
        return value.strftime("%B %d, %Y").replace(" 0", " ")
    if isinstance(value, date):
        return value.strftime("%B %d, %Y").replace(" 0", " ")
    if value:
        return str(value).split("T", 1)[0]
    return "Recent"


def _paragraphs(body: str | None) -> str:
    text = body or ""
    parts = [part.strip() for part in text.replace("\r\n", "\n").split("\n\n") if part.strip()]
    if not parts and text.strip():
        parts = [text.strip()]
    return "\n".join(f"      <p>{html.escape(part)}</p>" for part in parts)


def _meta_tags(story: dict, canonical_url: str) -> str:
    headline = html.escape(story["canonical_headline"])
    description = html.escape(story.get("seo_description") or story.get("summary") or headline)
    title = html.escape(story.get("seo_title") or story["canonical_headline"])
    return f"""  <title>{title} | {SITE_NAME}</title>
  <meta name="description" content="{description}">
  <link rel="canonical" href="{html.escape(canonical_url)}">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="{SITE_NAME}">
  <meta property="og:title" content="{headline}">
  <meta property="og:description" content="{description}">
  <meta property="og:url" content="{html.escape(canonical_url)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{headline}">
  <meta name="twitter:description" content="{description}">
  <meta name="adintel-story-slug" content="{html.escape(story['slug'])}">"""


def render_story_page(story: dict, *, base_url: str = DEFAULT_BASE_URL) -> str:
    canonical_url = canonical_story_url(base_url, story["slug"])
    summary = html.escape(story.get("summary") or "")
    body = _paragraphs(story.get("body") or story.get("summary") or "")
    published = readable_date(story_publication_date(story))
    headline = html.escape(story["canonical_headline"])
    return f"""<!doctype html>
<html lang="{html.escape(story.get('source_language') or 'en')}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
{_meta_tags(story, canonical_url)}
  <link rel="stylesheet" href="/assets/site.css">
</head>
<body>
  <header class="site-header"><div class="site-header-inner"><a class="brand" href="/">Vexulor</a><a class="nav-link" href="/">Latest Stories</a></div></header>
  <main class="article-main">
    <article data-story-slug="{html.escape(story['slug'])}">
      <p class="article-kicker">Story</p>
      <h1 class="article-title">{headline}</h1>
      <p class="article-summary">{summary}</p>
      <p class="article-meta">Published {html.escape(published)}</p>
      <div class="article-body">
{body}
      </div>
      <footer class="article-footer">Published by Vexulor.</footer>
    </article>
  </main>
  <footer class="site-footer"><div class="site-footer-inner"><span>Vexulor</span><span>Latest useful stories, updated regularly.</span></div></footer>
</body>
</html>
"""


def page_url(base_url: str, page_number: int) -> str:
    if page_number <= 1:
        return base_url.rstrip("/") + "/"
    return f"{base_url.rstrip('/')}/page/{page_number}/"


def page_href(page_number: int) -> str:
    if page_number <= 1:
        return "/"
    return f"/page/{page_number}/"


def pagination_html(*, page_number: int, total_pages: int) -> str:
    if total_pages <= 1:
        return ""
    pieces = ['    <nav class="pagination" aria-label="Story pages">']
    if page_number > 1:
        pieces.append(f'      <a href="{page_href(page_number - 1)}">Previous</a>')
    else:
        pieces.append('      <span class="disabled">Previous</span>')
    for number in range(1, total_pages + 1):
        if number == page_number:
            pieces.append(f'      <span class="current">{number}</span>')
        else:
            pieces.append(f'      <a href="{page_href(number)}">{number}</a>')
    if page_number < total_pages:
        pieces.append(f'      <a href="{page_href(page_number + 1)}">Next</a>')
    else:
        pieces.append('      <span class="disabled">Next</span>')
    pieces.append("    </nav>")
    return "\n".join(pieces)


def render_index_page(
    stories: list[dict],
    *,
    base_url: str = DEFAULT_BASE_URL,
    page_number: int = 1,
    total_pages: int = 1,
) -> str:
    rows = []
    for story in stories:
        headline = html.escape(story["canonical_headline"])
        summary = html.escape(story.get("summary") or "")
        published = html.escape(readable_date(story_publication_date(story)))
        language = html.escape(story.get("source_language") or "en")
        href = f"/stories/{quote(story['slug'])}/"
        rows.append(
            f"""        <article class="story-row">
          <div>
            <h3><a href="{href}">{headline}</a></h3>
            <p>{summary}</p>
          </div>
          <div class="story-meta"><span>{published}</span><span>{language}</span></div>
        </article>"""
        )
    body = "\n".join(rows) if rows else '        <div class="empty-state">No stories are published yet.</div>'
    canonical = page_url(base_url, page_number)
    title = "Vexulor" if page_number == 1 else f"Vexulor - Page {page_number}"
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{html.escape(title)}</title>
  <meta name="description" content="Latest useful stories from Vexulor.">
  <link rel="canonical" href="{html.escape(canonical)}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="Vexulor">
  <meta property="og:title" content="Vexulor">
  <meta property="og:description" content="Latest useful stories from Vexulor.">
  <meta property="og:url" content="{html.escape(canonical)}">
  <meta name="twitter:card" content="summary">
  <link rel="stylesheet" href="/assets/site.css">
</head>
<body>
  <header class="site-header"><div class="site-header-inner"><a class="brand" href="/">Vexulor</a><a class="nav-link" href="#latest">Latest Stories</a></div></header>
  <main class="home-main">
    <p class="home-kicker">Vexulor</p>
    <h1 class="home-title">Latest Stories</h1>
    <p class="home-deck">Practical, readable updates from across the web, shaped into concise editorial guides.</p>
    <section id="latest" aria-labelledby="latest-heading">
      <h2 class="section-title" id="latest-heading">Latest Stories</h2>
      <div class="story-list">
{body}
      </div>
{pagination_html(page_number=page_number, total_pages=total_pages)}
    </section>
  </main>
  <footer class="site-footer"><div class="site-footer-inner"><span>Vexulor</span><span>https://vexulor.site</span></div></footer>
</body>
</html>
"""


def render_homepage(stories: list[dict], *, base_url: str = DEFAULT_BASE_URL) -> str:
    return render_index_page(stories, base_url=base_url, page_number=1, total_pages=1)
