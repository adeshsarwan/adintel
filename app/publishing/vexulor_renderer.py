from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import date, datetime
from urllib.parse import quote, urlparse

SITE_NAME = "Vexulor"
DEFAULT_BASE_URL = "https://vexulor.site"
STORIES_PER_PAGE = 25

SITE_CSS = """
:root{color-scheme:light;--ink:#141414;--muted:#60646f;--line:#e4e1da;--paper:#fffdf8;--bg:#f4f1ea;--accent:#2f6f73;--accent-dark:#1e4f53;--amber:#a05d20;--blue:#284b7a}
*{box-sizing:border-box}
body{margin:0;font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink);line-height:1.65}
a{color:var(--accent-dark);text-decoration:none}a:hover{text-decoration:underline}
.site-header{border-bottom:1px solid var(--line);background:rgba(255,253,248,.94);position:sticky;top:0;z-index:10;backdrop-filter:blur(14px)}
.site-header-inner{max-width:1180px;margin:0 auto;padding:18px 22px;display:flex;justify-content:space-between;align-items:center;gap:18px}
.brand{font-family:Georgia,"Times New Roman",serif;font-size:28px;font-weight:700;letter-spacing:.02em;color:#111}
.nav-link{font-size:13px;font-weight:750;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
.home-main{max-width:980px;margin:0 auto;padding:46px 22px 76px}
.home-kicker{font-size:12px;font-weight:850;text-transform:uppercase;letter-spacing:.16em;color:var(--accent);margin:0 0 12px}
.home-title{font-family:Georgia,"Times New Roman",serif;font-size:56px;line-height:1;margin:0 0 14px;max-width:820px;letter-spacing:0}
.home-deck{max-width:660px;color:var(--muted);font-size:17px;margin:0 0 38px}
.section-title{font-size:13px;text-transform:uppercase;letter-spacing:.14em;color:#7b7468;margin:0 0 14px}
.story-list{display:grid;border-top:2px solid #24211d}
.story-row{display:grid;grid-template-columns:1fr 170px;gap:22px;padding:22px 0;border-bottom:1px solid var(--line)}
.story-row h3{font-family:Georgia,"Times New Roman",serif;font-size:27px;line-height:1.12;margin:0 0 8px;color:#121212;letter-spacing:0}
.story-row p{margin:0;color:var(--muted);font-size:15px}
.story-meta{font-size:12px;color:#8b8173;text-transform:uppercase;letter-spacing:.08em;display:grid;gap:7px;align-content:start}
.pagination{display:flex;gap:8px;flex-wrap:wrap;margin-top:28px;align-items:center}
.pagination a,.pagination span{min-width:34px;height:34px;border:1px solid var(--line);display:grid;place-items:center;padding:0 10px;background:var(--paper);color:#45413b;font-size:13px}
.pagination .current{background:#24211d;color:#fff;border-color:#24211d}
.pagination .disabled{color:#aaa;background:#eee9df}
.story-main{max-width:1240px;margin:0 auto;padding:42px 22px 76px}
.story-state{display:block}
.js .story-state{display:none}
.js .story-state.is-active{display:block}
.story-hero{max-width:850px;margin:0 auto 28px}
.story-kicker{font-size:12px;font-weight:850;text-transform:uppercase;letter-spacing:.16em;color:var(--accent);margin:0 0 16px}
.story-title{font-family:Georgia,"Times New Roman",serif;font-size:58px;line-height:1.02;margin:0 0 18px;letter-spacing:0}
.story-deck{font-size:20px;line-height:1.55;color:#4c4d53;margin:0 0 18px}
.story-meta{font-size:13px;color:#81786c;margin:0 0 24px}
.unlock-screen,.brief-screen{max-width:850px;margin:0 auto}
.unlock-panel,.brief-panel{border-top:3px solid #24211d;border-bottom:1px solid var(--line);padding:28px 0 18px}
.unlock-panel h2,.brief-panel h2{font-family:Georgia,"Times New Roman",serif;font-size:34px;line-height:1.15;margin:0 0 12px;letter-spacing:0}
.unlock-panel p,.brief-panel p{font-size:18px;color:#46484d;margin:0 0 18px}
.button-row{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:22px 0}
.primary-button{appearance:none;border:0;border-radius:6px;background:#24211d;color:#fff;font-size:15px;font-weight:800;padding:12px 18px;cursor:pointer}
.primary-button:hover{background:#111}
.brief-grid{display:grid;grid-template-columns:1.1fr .9fr;gap:28px;margin-top:22px}
.brief-copy p{margin:0 0 16px}
.takeaway-box,.facts-box{border-top:1px solid var(--line);padding-top:14px}
.takeaway-box h3,.facts-box h3{font-size:12px;text-transform:uppercase;letter-spacing:.12em;color:var(--amber);margin:0 0 8px}
.facts-box ul,.takeaway-box ul{margin:0;padding-left:20px;color:#45413b}
.story-layout{display:grid;grid-template-columns:minmax(160px,210px) minmax(0,720px) minmax(180px,240px);gap:34px;align-items:start}
.story-toc{position:sticky;top:86px;border-top:2px solid #24211d;padding-top:14px;font-size:14px}
.story-toc strong,.related-stories strong{display:block;font-size:12px;text-transform:uppercase;letter-spacing:.14em;color:#7b7468;margin:0 0 10px}
.story-toc a{display:block;padding:7px 0;color:#45413b}
.mobile-toc{display:none;border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:10px 0;margin:18px 0}
.mobile-toc summary{cursor:pointer;font-weight:800}
.article-card{min-width:0}
.article-body{font-family:Georgia,"Times New Roman",serif;font-size:20px;line-height:1.82}
.article-body p{margin:0 0 24px}
.article-body h2{font-family:Georgia,"Times New Roman",serif;font-size:33px;line-height:1.16;margin:34px 0 14px;letter-spacing:0}
.article-section{scroll-margin-top:96px}
.article-list-section{margin:32px 0;border-top:1px solid var(--line);padding-top:18px}
.article-list-section h2{font-family:Georgia,"Times New Roman",serif;font-size:27px;margin:0 0 12px;letter-spacing:0}
.article-list-section ul{margin:0;padding-left:22px}
.article-list-section li{margin:0 0 9px}
.faq-list details{border-top:1px solid var(--line);padding:12px 0}
.faq-list summary{cursor:pointer;font-weight:800}
.resource-list{display:grid;gap:12px;margin:0;padding:0;list-style:none}
.resource-list a{font-weight:800}
.resource-list p{margin:2px 0 0;color:var(--muted);font-family:Inter,ui-sans-serif,system-ui,sans-serif;font-size:14px;line-height:1.45}
.related-stories{border-top:2px solid #24211d;padding-top:14px}
.related-stories a{display:block;font-family:Georgia,"Times New Roman",serif;font-size:18px;line-height:1.22;color:#171717;margin:0 0 6px;letter-spacing:0}
.related-stories p{font-size:13px;color:var(--muted);line-height:1.45;margin:0 0 18px}
.article-footer{margin-top:38px;padding-top:22px;border-top:1px solid var(--line);font-size:13px;color:var(--muted)}
.ad-placeholder{border:1px dashed #a9a193;background:rgba(255,253,248,.72);color:#6d665d;min-height:86px;display:grid;place-items:center;text-align:center;font-size:11px;font-weight:850;text-transform:uppercase;letter-spacing:.14em;margin:24px 0;padding:14px}
.ad-placeholder[data-ad-format="rewarded"]{min-height:130px;border-style:solid;background:#fbf7ec;color:#7a4e1c}
.ad-placeholder[data-ad-format="anchor"]{position:sticky;bottom:0;z-index:8;min-height:54px;margin:20px 0 0;background:#fffdf8;border-left:0;border-right:0}
.site-footer{border-top:1px solid var(--line);padding:26px 22px;color:#777065;font-size:13px}
.site-footer-inner{max-width:1180px;margin:0 auto;display:flex;justify-content:space-between;gap:18px}
.empty-state{background:var(--paper);border:1px solid var(--line);padding:28px;color:var(--muted)}
@media(max-width:900px){.story-layout{grid-template-columns:1fr}.desktop-toc{display:none}.mobile-toc{display:block}.related-stories{margin-top:34px}.story-title{font-size:42px}.brief-grid{grid-template-columns:1fr}}
@media(max-width:700px){.site-header-inner,.site-footer-inner{align-items:flex-start;flex-direction:column}.home-main,.story-main{padding-top:34px}.home-title{font-size:38px}.story-title{font-size:36px}.article-body{font-size:18px}.story-row{grid-template-columns:1fr;gap:10px}.story-row h3{font-size:24px}.button-row{display:grid}.primary-button{width:100%}}
""".strip()


def canonical_story_url(base_url: str, slug: str) -> str:
    return f"{base_url.rstrip('/')}/stories/{quote(slug.strip('/'), safe='')}/"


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


def _text(value: object, *, limit: int = 12000) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        value = "\n\n".join(str(item).strip() for item in value if str(item).strip())
    return str(value).strip()[:limit]


def _json_dict(value: object) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            data = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}
    return {}


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _text_list(value: object, *, limit: int = 6, item_limit: int = 900) -> list[str]:
    if isinstance(value, list):
        raw = value
    elif isinstance(value, str):
        raw = [part for part in value.replace("\r\n", "\n").split("\n\n")]
    else:
        raw = []
    result = []
    for item in raw:
        text = _text(item, limit=item_limit)
        if text:
            result.append(text)
    return result[:limit]


def _body_parts(body: str | None) -> list[str]:
    text = body or ""
    parts = [part.strip() for part in text.replace("\r\n", "\n").split("\n\n") if part.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def _sections(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    result = []
    for index, item in enumerate(value, start=1):
        item_dict = _dict(item)
        heading = _text(item_dict.get("heading") or item_dict.get("title"), limit=120) or f"Section {index}"
        body = _text_list(item_dict.get("body") or item_dict.get("paragraphs"), limit=8)
        if body:
            result.append({"heading": heading, "body": body})
    return result


def _safe_id(value: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return slug or fallback


def _valid_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _external_resources(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    resources = []
    seen = set()
    for item in value:
        item_dict = _dict(item)
        url = _text(item_dict.get("url"), limit=600)
        if not url or url in seen or not _valid_url(url):
            continue
        label = _text(item_dict.get("label") or item_dict.get("title"), limit=120) or url
        context = _text(item_dict.get("context") or item_dict.get("description"), limit=220)
        resource = {"url": url, "label": label}
        if context:
            resource["context"] = context
        resources.append(resource)
        seen.add(url)
    return resources[:6]


def structured_story_content(story: dict) -> dict[str, object]:
    content = _json_dict(story.get("generated_content"))
    headline = _text(content.get("headline"), limit=160) or _text(story.get("canonical_headline"), limit=160)
    deck = _text(content.get("deck"), limit=320) or _text(story.get("summary"), limit=700)
    summary = _text(story.get("summary"), limit=700) or deck

    brief = _dict(content.get("brief"))
    brief_intro = _text_list(brief.get("intro"), limit=4)
    if not brief_intro and summary:
        brief_intro = [summary]
    key_takeaways = _text_list(brief.get("key_takeaways"), limit=6, item_limit=240)

    article = _dict(content.get("article"))
    introduction = _text_list(article.get("introduction"), limit=4)
    sections = _sections(article.get("sections"))
    conclusion = _text_list(article.get("conclusion"), limit=3)
    if not introduction and not sections and not conclusion:
        parts = _body_parts(story.get("body") or story.get("summary"))
        introduction = parts[:1]
        if len(parts) > 1:
            sections = [{"heading": "Guide", "body": parts[1:]}]
    if not deck and introduction:
        deck = introduction[0]

    return {
        "headline": headline,
        "deck": deck,
        "summary": summary,
        "brief": {"intro": brief_intro, "key_takeaways": key_takeaways},
        "article": {"introduction": introduction, "sections": sections, "conclusion": conclusion},
        "faq": _faq(content.get("faq")),
        "pros": _text_list(content.get("pros"), limit=6, item_limit=180),
        "cons": _text_list(content.get("cons"), limit=6, item_limit=180),
        "external_resources": _external_resources(content.get("external_resources")),
        "tags": _text_list(content.get("tags") or story.get("tags"), limit=8, item_limit=80),
    }


def _faq(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        item_dict = _dict(item)
        question = _text(item_dict.get("question"), limit=160)
        answer = _text(item_dict.get("answer"), limit=700)
        if question and answer:
            result.append({"question": question, "answer": answer})
    return result[:6]


def _paragraphs_html(paragraphs: list[str], *, indent: str = "      ") -> str:
    return "\n".join(f"{indent}<p>{html.escape(part)}</p>" for part in paragraphs if part)


def _list_html(items: list[str]) -> str:
    if not items:
        return ""
    return "\n".join(f"            <li>{html.escape(item)}</li>" for item in items)


def _ad_placeholder(slot: str, ad_format: str, label: str = "AD PLACEHOLDER") -> str:
    return (
        f'      <div class="ad-placeholder" data-ad-slot="{html.escape(slot)}" '
        f'data-ad-format="{html.escape(ad_format)}"><span>{html.escape(label)}</span></div>'
    )


def _toc_items(sections: list[dict[str, object]]) -> list[tuple[str, str]]:
    return [
        (f"section-{index}-{_safe_id(str(section.get('heading') or ''), str(index))}", str(section.get("heading") or "Section"))
        for index, section in enumerate(sections, start=1)
    ]


def _toc_html(items: list[tuple[str, str]]) -> str:
    if not items:
        return '<span class="story-toc-empty">Overview</span>'
    return "\n".join(f'        <a href="#{html.escape(anchor)}">{html.escape(label)}</a>' for anchor, label in items)


def _article_sections_html(sections: list[dict[str, object]], toc_items: list[tuple[str, str]]) -> str:
    blocks = []
    for index, (section, (anchor, heading)) in enumerate(zip(sections, toc_items), start=1):
        paragraphs = _paragraphs_html([str(part) for part in section.get("body") or []], indent="          ")
        blocks.append(
            f"""        <section class="article-section" id="{html.escape(anchor)}">
          <h2>{html.escape(heading)}</h2>
{paragraphs}
        </section>"""
        )
        if index == 2 or (len(sections) == 1 and index == 1):
            blocks.append(_ad_placeholder("mid-article", "display"))
    if not sections:
        blocks.append(_ad_placeholder("mid-article", "display"))
    return "\n".join(blocks)


def _fact_items(content: dict[str, object]) -> list[str]:
    takeaways = list(content["brief"].get("key_takeaways") or [])
    if takeaways:
        return [str(item) for item in takeaways]
    tags = [str(item) for item in content.get("tags") or []]
    return [f"Topic: {tag}" for tag in tags[:4]]


def _resource_section(resources: list[dict[str, str]]) -> str:
    if not resources:
        return ""
    rows = []
    for resource in resources:
        context = f"<p>{html.escape(resource['context'])}</p>" if resource.get("context") else ""
        rows.append(
            f"""          <li>
            <a href="{html.escape(resource['url'])}" rel="nofollow noopener noreferrer" target="_blank">{html.escape(resource['label'])}</a>
            {context}
          </li>"""
        )
    return f"""      <section class="article-list-section">
        <h2>External Resources</h2>
        <ul class="resource-list">
{chr(10).join(rows)}
        </ul>
      </section>"""


def _faq_section(faq: list[dict[str, str]]) -> str:
    if not faq:
        return ""
    rows = []
    for item in faq:
        rows.append(
            f"""        <details>
          <summary>{html.escape(item['question'])}</summary>
          <p>{html.escape(item['answer'])}</p>
        </details>"""
        )
    return f"""      <section class="article-list-section faq-list">
        <h2>FAQ</h2>
{chr(10).join(rows)}
      </section>"""


def _pros_cons_section(title: str, items: list[str]) -> str:
    if not items:
        return ""
    return f"""      <section class="article-list-section">
        <h2>{html.escape(title)}</h2>
        <ul>
{_list_html(items)}
        </ul>
      </section>"""


def _is_published_story(story: dict) -> bool:
    if story.get("publication_status") == "published" and story.get("verification_status") == "verified":
        return True
    return story.get("status") == "published"


def _date_sort_value(value: object) -> float:
    if isinstance(value, datetime):
        return value.timestamp()
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day).timestamp()
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0
    return 0.0


def related_stories_for(current_story: dict, stories: list[dict], *, limit: int = 6) -> list[dict]:
    current_id = current_story.get("id")
    current_slug = current_story.get("slug")
    current_tags = {str(tag).casefold() for tag in current_story.get("tags") or []}
    candidates = []
    for story in stories:
        if story.get("id") == current_id or story.get("slug") == current_slug or not _is_published_story(story):
            continue
        tags = {str(tag).casefold() for tag in story.get("tags") or []}
        score = len(current_tags & tags) * 10
        if story.get("source_language") == current_story.get("source_language"):
            score += 1
        candidates.append((score, _date_sort_value(story_publication_date(story)), str(story.get("slug") or ""), story))
    candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return [item[3] for item in candidates[:limit]]


def _related_html(related_stories: list[dict]) -> str:
    if not related_stories:
        return """      <aside class="related-stories" aria-label="Related stories">
        <strong>Related Stories</strong>
        <p>More published guides will appear here soon.</p>
      </aside>"""
    rows = []
    for story in related_stories[:6]:
        content = structured_story_content(story)
        href = f"/stories/{quote(str(story['slug']), safe='')}/"
        rows.append(
            f"""        <article>
          <a href="{href}">{html.escape(content['headline'])}</a>
          <p>{html.escape(str(content.get('deck') or story.get('summary') or ''))}</p>
        </article>"""
        )
    return f"""      <aside class="related-stories" aria-label="Related stories">
        <strong>Related Stories</strong>
{chr(10).join(rows)}
      </aside>"""


def _meta_tags(story: dict, canonical_url: str, content: dict[str, object]) -> str:
    headline = html.escape(str(content["headline"]))
    description = html.escape(story.get("seo_description") or str(content.get("deck") or headline))
    title = html.escape(story.get("seo_title") or str(content["headline"]))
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


def render_story_page(
    story: dict,
    *,
    related_stories: list[dict] | None = None,
    base_url: str = DEFAULT_BASE_URL,
) -> str:
    content = structured_story_content(story)
    canonical_url = canonical_story_url(base_url, story["slug"])
    published = readable_date(story_publication_date(story))
    headline = html.escape(str(content["headline"]))
    deck = html.escape(str(content.get("deck") or ""))
    brief_intro = _paragraphs_html([str(part) for part in content["brief"].get("intro") or []], indent="          ")
    facts = _fact_items(content)
    fact_list = _list_html(facts)
    major_takeaway = html.escape(facts[0] if facts else str(content.get("deck") or "Read the full guide for the key context."))
    article = content["article"]
    introduction = _paragraphs_html([str(part) for part in article.get("introduction") or []], indent="          ")
    toc_items = _toc_items(list(article.get("sections") or []))
    sections = _article_sections_html(list(article.get("sections") or []), toc_items)
    conclusion = _paragraphs_html([str(part) for part in article.get("conclusion") or []], indent="          ")
    related = _related_html(related_stories or [])
    resources = _resource_section(list(content.get("external_resources") or []))
    faq = _faq_section(list(content.get("faq") or []))
    pros = _pros_cons_section("Pros", list(content.get("pros") or []))
    cons = _pros_cons_section("Cons", list(content.get("cons") or []))
    toc = _toc_html(toc_items)
    return f"""<!doctype html>
<html lang="{html.escape(story.get('source_language') or 'en')}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
{_meta_tags(story, canonical_url, content)}
  <link rel="stylesheet" href="/assets/site.css">
</head>
<body>
  <header class="site-header"><div class="site-header-inner"><a class="brand" href="/">Vexulor</a><a class="nav-link" href="/">Latest Stories</a></div></header>
  <main class="story-main" data-story-page data-story-slug="{html.escape(story['slug'])}">
    <section class="story-state unlock-screen is-active" data-story-state="pre-content" aria-labelledby="unlock-title">
      <div class="story-hero">
        <p class="story-kicker">Vexulor</p>
        <h1 class="story-title" id="unlock-title">{headline}</h1>
        <p class="story-deck">{deck}</p>
        <p class="story-meta">Published {html.escape(published)}</p>
      </div>
      <div class="unlock-panel">
        <h2>Continue to unlock this guide.</h2>
        <p>View the short brief first, then continue to the complete Vexulor guide.</p>
        {_ad_placeholder("rewarded-unlock", "rewarded", "REWARDED AD PLACEHOLDER")}
        <div class="button-row"><button class="primary-button" type="button" data-story-next="brief">View Story</button></div>
      </div>
    </section>

    <section class="story-state brief-screen" data-story-state="brief" aria-labelledby="brief-title">
      <div class="story-hero">
        <p class="story-kicker">Story Brief</p>
        <h1 class="story-title" id="brief-title">{headline}</h1>
        <p class="story-deck">{deck}</p>
      </div>
      {_ad_placeholder("top-brief", "display")}
      <div class="brief-panel">
        <div class="brief-grid">
          <div class="brief-copy">
            <h2>Story Brief</h2>
{brief_intro}
          </div>
          <div>
            <div class="takeaway-box">
              <h3>Major Takeaway</h3>
              <p>{major_takeaway}</p>
            </div>
            <div class="facts-box">
              <h3>Key Facts</h3>
              <ul>
{fact_list}
              </ul>
            </div>
          </div>
        </div>
        {_ad_placeholder("rewarded-brief", "rewarded", "REWARDED AD PLACEHOLDER")}
        <div class="button-row"><button class="primary-button" type="button" data-story-next="full">Continue to Full Guide</button></div>
      </div>
    </section>

    <section class="story-state full-screen" data-story-state="full" aria-labelledby="article-title">
      <div class="story-layout">
        <nav class="story-toc desktop-toc" aria-label="Table of contents">
          <strong>Contents</strong>
{toc}
        </nav>
        <article class="article-card">
          <div class="story-hero">
            <p class="story-kicker">Full Guide</p>
            <h1 class="story-title" id="article-title">{headline}</h1>
            <p class="story-deck">{deck}</p>
            <p class="story-meta">Published {html.escape(published)}</p>
          </div>
          <details class="mobile-toc">
            <summary>Contents</summary>
{toc}
          </details>
          {_ad_placeholder("top-article", "display")}
          <div class="article-body">
{introduction}
{_ad_placeholder("in-article", "display")}
{sections}
{conclusion}
          </div>
{pros}
{cons}
{faq}
{resources}
          {_ad_placeholder("bottom-article", "display")}
          <footer class="article-footer">Published by Vexulor.</footer>
        </article>
{related}
      </div>
      {_ad_placeholder("anchor-article", "anchor")}
    </section>
  </main>
  <footer class="site-footer"><div class="site-footer-inner"><span>Vexulor</span><span>Latest useful stories, updated regularly.</span></div></footer>
  <script>
    document.documentElement.classList.add("js");
    (function() {{
      var root = document.querySelector("[data-story-page]");
      if (!root) return;
      var states = root.querySelectorAll("[data-story-state]");
      function showState(name) {{
        states.forEach(function(section) {{
          section.classList.toggle("is-active", section.getAttribute("data-story-state") === name);
        }});
        window.scrollTo({{top:0,behavior:"smooth"}});
      }}
      root.querySelectorAll("[data-story-next]").forEach(function(button) {{
        button.addEventListener("click", function() {{
          showState(button.getAttribute("data-story-next"));
        }});
      }});
      showState("pre-content");
    }})();
  </script>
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
        content = structured_story_content(story)
        headline = html.escape(str(content["headline"]))
        summary = html.escape(str(content.get("deck") or story.get("summary") or ""))
        published = html.escape(readable_date(story_publication_date(story)))
        language = html.escape(story.get("source_language") or "en")
        href = f"/stories/{quote(story['slug'], safe='')}/"
        rows.append(
            f"""        <article class="story-row">
          <div>
            <h3><a href="{href}">{headline}</a></h3>
            <p>{summary}</p>
          </div>
          <div class="story-meta"><span>{published}</span><span>{language}</span></div>
        </article>"""
        )
    body = "\n".join(rows) if rows else '        <div class="empty-state">No stories have been published yet.</div>'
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
