#!/usr/bin/env python3
"""Build /column/ listing and article pages from Markdown sources.

GitHub Pages on this repository serves files as-is from the branch root,
so generated HTML is written into column/ and committed with the sources.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "content" / "column"
POSTS = SRC / "posts"
CONFIG_PATH = SRC / "config.json"
OUT = ROOT / "column"
SITEMAP = ROOT / "sitemap.xml"
SITE = "https://goodvibesagency.tokyo"
CONTACT = (
    "mailto:contact@goodvibesagency.tokyo"
    "?subject=%E3%80%90GVA%E3%82%B5%E3%82%A4%E3%83%88%E3%80%91%E3%81%8A%E5%95%8F%E3%81%84%E5%90%88%E3%82%8F%E3%81%9B"
)
FAQ_HEADING = "よくある質問"

FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.S)
COLUMN_URL_RE = re.compile(
    r"\s*<url><loc>https://goodvibesagency\.tokyo/column/.*?</url>",
    re.S,
)


@dataclass
class FaqItem:
    question: str
    answer: str


@dataclass
class Post:
    slug: str
    title: str
    date: str
    updated: str
    description: str
    thumbnail: str
    sample: bool
    draft: bool
    body_md: str
    source_dir: Path
    faqs: list[FaqItem] = field(default_factory=list)

    @property
    def url_path(self) -> str:
        return f"/column/{self.slug}/"

    @property
    def canonical(self) -> str:
        return f"{SITE}{self.url_path}"

    @property
    def thumb_url(self) -> str:
        return f"{SITE}/column/{self.slug}/{self.thumbnail}"


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = FRONTMATTER_RE.match(text.replace("\r\n", "\n"))
    if not match:
        raise ValueError("frontmatter (---) がありません")
    meta: dict[str, str] = {}
    for raw in match.group(1).splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, match.group(2).strip() + "\n"


def truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {"includeSamples": True}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def split_faq(body: str) -> tuple[str, list[FaqItem]]:
    lines = body.replace("\r\n", "\n").split("\n")
    start = None
    for i, line in enumerate(lines):
        if line.strip() == f"## {FAQ_HEADING}":
            start = i
            break
    if start is None:
        return body, []
    main = "\n".join(lines[:start]).strip() + "\n"
    faqs: list[FaqItem] = []
    question = ""
    answer_lines: list[str] = []

    def flush() -> None:
        nonlocal question, answer_lines
        if question:
            faqs.append(FaqItem(question=question, answer=" ".join(answer_lines).strip()))
        question = ""
        answer_lines = []

    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if line.startswith("### "):
            flush()
            question = line[4:].strip()
            continue
        if question and line.strip():
            answer_lines.append(line.strip())
    flush()
    return main, faqs


def load_posts() -> list[Post]:
    posts: list[Post] = []
    if not POSTS.exists():
        return posts
    for folder in sorted(POSTS.iterdir()):
        md = folder / "index.md"
        if not folder.is_dir() or not md.exists():
            continue
        meta, body = parse_frontmatter(md.read_text(encoding="utf-8"))
        required = ["title", "date", "description", "thumbnail"]
        missing = [key for key in required if not meta.get(key)]
        if missing:
            raise ValueError(f"{md}: 必須項目がありません: {', '.join(missing)}")
        main, faqs = split_faq(body)
        posts.append(
            Post(
                slug=folder.name,
                title=meta["title"],
                date=meta["date"],
                updated=meta.get("updated") or meta["date"],
                description=meta["description"],
                thumbnail=meta["thumbnail"],
                sample=truthy(meta.get("sample")),
                draft=truthy(meta.get("draft")),
                body_md=main,
                source_dir=folder,
                faqs=faqs,
            )
        )
    posts.sort(key=lambda p: (p.date, p.slug), reverse=True)
    return posts


def inline_md(text: str) -> str:
    escaped = html.escape(text, quote=False)

    def image(match: re.Match[str]) -> str:
        alt = html.escape(match.group(1), quote=True)
        src = html.escape(match.group(2), quote=True)
        return f'<img src="{src}" alt="{alt}" loading="lazy">'

    def link(match: re.Match[str]) -> str:
        label = match.group(1)
        href = html.escape(match.group(2), quote=True)
        return f'<a href="{href}">{label}</a>'

    escaped = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", image, escaped)
    escaped = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", escaped)
    return escaped


def slugify_heading(text: str, used: set[str]) -> str:
    base = re.sub(r"\s+", "-", text.strip())
    base = re.sub(r"[^\w\-一-龥ぁ-んァ-ン]", "", base, flags=re.U) or "section"
    slug = base
    n = 2
    while slug in used:
        slug = f"{base}-{n}"
        n += 1
    used.add(slug)
    return slug


def markdown_to_html(md: str) -> tuple[str, list[tuple[str, str]]]:
    lines = md.replace("\r\n", "\n").split("\n")
    blocks: list[str] = []
    toc: list[tuple[str, str]] = []
    used: set[str] = set()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("### "):
            text = line[4:].strip()
            hid = slugify_heading(text, used)
            blocks.append(f'<h3 id="{html.escape(hid, quote=True)}">{inline_md(text)}</h3>')
            i += 1
            continue
        if line.startswith("## "):
            text = line[3:].strip()
            hid = slugify_heading(text, used)
            toc.append((hid, text))
            blocks.append(f'<h2 id="{html.escape(hid, quote=True)}">{inline_md(text)}</h2>')
            i += 1
            continue
        if line.startswith("# "):
            blocks.append(f"<h1>{inline_md(line[2:].strip())}</h1>")
            i += 1
            continue
        if re.match(r"^[-*] ", line):
            items = []
            while i < len(lines) and re.match(r"^[-*] ", lines[i]):
                items.append(f"<li>{inline_md(lines[i][2:].strip())}</li>")
                i += 1
            blocks.append("<ul>" + "".join(items) + "</ul>")
            continue
        if re.match(r"^\d+\. ", line):
            items = []
            while i < len(lines) and re.match(r"^\d+\. ", lines[i]):
                item = re.sub(r"^\d+\. ", "", lines[i]).strip()
                items.append(f"<li>{inline_md(item)}</li>")
                i += 1
            blocks.append("<ol>" + "".join(items) + "</ol>")
            continue
        para = [line]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,3} |[-*] |\d+\. )", lines[i]):
            para.append(lines[i])
            i += 1
        content = inline_md(" ".join(part.strip() for part in para))
        if content.startswith("<img ") and content.endswith(">"):
            blocks.append(f"<figure>{content}</figure>")
        else:
            blocks.append(f"<p>{content}</p>")
    return "\n".join(blocks), toc


PAGE_CSS = r"""
@font-face{font-family:'Noto Sans JP';src:url(/fonts/noto-sans-jp-sub.woff2) format('woff2');font-weight:400 700;font-display:swap}
@font-face{font-family:'Inter';src:url(/fonts/inter-sub.woff2) format('woff2');font-weight:300 800;font-display:swap}
:root{
  --teal:#3e8b9d;--coral:#e07d68;--pill:#7c85d7;--pill-line:#e5e7f7;
  --ink:#1c2430;--paper:#f7f1e6;--white:#fff;
  --sans:'Plus Jakarta Sans','Noto Sans JP','Inter',sans-serif;
  --pad:clamp(18px,5vw,72px);
}
*,*::before,*::after{margin:0;padding:0;box-sizing:border-box}
html{scroll-behavior:smooth}
body{font-family:var(--sans);color:var(--white);background:var(--teal);-webkit-font-smoothing:antialiased;padding-bottom:148px}
a{color:inherit;text-decoration:none}
.grain{position:relative;isolation:isolate}
.grain::before{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;opacity:.22;mix-blend-mode:multiply;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")}
.top{position:fixed;top:16px;left:var(--pad);z-index:40}
.top a{display:inline-flex;align-items:center;background:rgba(28,36,48,.28);padding:10px 14px;border-radius:999px;border:1px solid rgba(255,255,255,.45)}
.top img{height:15px;width:auto;display:block;filter:brightness(0) invert(1)}
.wrap{width:min(920px,calc(100% - 2*var(--pad)));margin:0 auto;padding:78px 0 36px}
.bubble{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;background:var(--white);color:var(--teal);
  min-width:148px;padding:16px 22px 18px;border-radius:999px;position:relative;font-style:italic;font-weight:600;letter-spacing:.04em;line-height:1.15}
.bubble::after{content:"";position:absolute;left:28px;bottom:-10px;border:10px solid transparent;border-top-color:var(--white);border-bottom:0}
.bubble small{font-style:italic;font-size:12px;opacity:.8}
.lead{margin:20px 0 8px;font-size:clamp(26px,4vw,42px);line-height:1.45;font-weight:600}
.sublead{max-width:34em;font-size:15px;line-height:1.9;opacity:.95}
.stack{display:flex;flex-direction:column;align-items:center;margin-top:26px;padding-bottom:12px}
.card{width:min(100%,460px);background:rgba(255,255,255,.1);border-radius:22px;overflow:hidden;transform:rotate(var(--tilt,0deg));
  box-shadow:0 18px 40px rgba(20,40,48,.22);margin-top:var(--overlap,0);transition:transform .45s cubic-bezier(.19,1,.22,1)}
.card:nth-child(odd){--tilt:-4.4deg;--overlap:-22px}
.card:nth-child(even){--tilt:5.2deg;--overlap:-34px}
.card:first-child{--tilt:-2.6deg;--overlap:0}
.card:hover,.card:focus-within{transform:rotate(0deg) translateY(-6px);z-index:2}
.card a.photo{display:block}
.card img{width:100%;aspect-ratio:16/10;object-fit:cover;display:block;background:#f7f1e6}
.card .body{padding:14px 18px 18px;background:rgba(20,48,56,.28)}
.badge{display:inline-flex;background:var(--coral);color:#fff;border-radius:999px;padding:4px 10px;font-size:11px;letter-spacing:.12em;font-weight:600}
.card time,.meta time{display:inline-block;margin-top:8px;font-size:13px;letter-spacing:.04em}
.card h2{margin-top:8px;font-size:22px;line-height:1.45;font-weight:600}
.card .ex{margin-top:10px;font-size:14px;line-height:1.8}
.empty{margin-top:36px;padding:28px;border:1px solid rgba(255,255,255,.7);border-radius:32px}
.article-hero{display:grid;gap:28px;margin-top:28px}
.hero-card{width:min(100%,340px);margin:14px auto 0;border-radius:22px;overflow:hidden;transform:rotate(-3.4deg);box-shadow:0 18px 40px rgba(20,40,48,.22)}
.hero-card img{width:100%;aspect-ratio:16/10;object-fit:cover;display:block;background:#f7f1e6}
.badge-row{margin-top:18px}
.meta{display:flex;flex-wrap:wrap;gap:8px 18px;margin-top:14px;font-size:13px}
.paper{margin-top:36px;background:var(--paper);color:var(--ink);border-radius:28px;padding:clamp(22px,4vw,40px);box-shadow:0 16px 36px rgba(20,40,48,.16)}
.paper h2{font-size:clamp(20px,2.4vw,28px);line-height:1.5;margin:28px 0 12px;scroll-margin-top:96px}
.paper h3{font-size:18px;margin:20px 0 8px;scroll-margin-top:96px}
.paper p,.paper li{font-size:16px;line-height:2;color:#243040}
.paper p+p{margin-top:14px}
.paper ul,.paper ol{padding-left:1.2em;margin:10px 0 6px}
.paper a{color:#2b6f82;text-decoration:underline;text-underline-offset:3px}
.paper figure{margin:18px 0}
.paper figure img{width:100%;height:auto;border-radius:18px;display:block}
.band{margin:36px calc(50% - 50vw) 0;padding:64px var(--pad) 56px;background:var(--coral);position:relative;scroll-margin-top:72px}
#faq.band{margin-top:0;padding-top:28px}
#contact{scroll-margin-top:24px;padding-bottom:28px}
.band .inner{width:min(760px,100%);margin:0 auto}
.band .bubble{color:var(--coral);margin-bottom:22px}
.acc{display:flex;flex-direction:column;gap:10px}
.acc details{border:1px solid rgba(255,255,255,.92);border-radius:999px;padding:0 22px;transition:border-radius .35s ease}
.acc details[open]{border-radius:36px;padding-bottom:18px}
.acc summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:16px;min-height:74px;font-size:17px;line-height:1.5;font-weight:600}
.acc summary::-webkit-details-marker{display:none}
.acc summary .plus{margin-left:auto;position:relative;width:22px;height:22px;flex:none}
.acc summary .plus::before,.acc summary .plus::after{content:"";position:absolute;background:#fff;transition:transform .64s cubic-bezier(.19,1,.22,1)}
.acc summary .plus::before{left:0;right:0;top:10px;height:1.5px}
.acc summary .plus::after{top:0;bottom:0;left:10px;width:1.5px}
.acc details[open] summary .plus::after{transform:scaleY(0)}
.acc .in{padding:0 4px 6px;font-size:15px;line-height:1.95}
.acc a{text-decoration:underline;text-underline-offset:3px}
.cta{margin-top:28px;padding:26px;border-radius:28px;background:rgba(28,36,48,.22);display:flex;flex-direction:column;gap:14px}
.cta p{font-size:20px;line-height:1.7;font-weight:600}
.cta a{align-self:flex-start;border-bottom:1px solid rgba(255,255,255,.7);padding-bottom:3px;letter-spacing:.16em;font-size:13px}
.pills{position:fixed;left:var(--pad);right:var(--pad);bottom:16px;z-index:50;display:flex;gap:8px;justify-content:center;pointer-events:none}
.pills a{pointer-events:auto;display:inline-flex;align-items:center;justify-content:center;min-height:42px;padding:8px 14px;border-radius:999px;
  background:var(--pill);color:#fff;border:1px solid var(--pill-line);font-size:12px;font-weight:600;letter-spacing:.04em;text-align:center;line-height:1.2}
.pills a:hover{filter:brightness(1.06)}
.foot{margin-top:36px;padding:28px 0 20px;text-align:center;font-size:13px;letter-spacing:.06em}
.foot nav{display:flex;flex-wrap:wrap;justify-content:center;gap:10px 18px}
@media (max-width:820px){
  .pills{gap:6px}
  .pills a{flex:1;padding:8px 6px;font-size:11px}
  .card:nth-child(odd){--tilt:-3deg}
  .card:nth-child(even){--tilt:3.4deg}
  .card:first-child{--tilt:-2.2deg}
  .hero-card{width:min(78%,300px)}
  .foot{margin-top:140px}
}
@media (prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  .card,.acc details,.acc summary .plus::before,.acc summary .plus::after{transition:none}
}
""".strip()


def analytics() -> str:
    return """<script async src="https://www.googletagmanager.com/gtag/js?id=G-ZD1SD3H9H7"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','G-ZD1SD3H9H7');</script>"""


def fonts() -> str:
    return """<link rel="preload" href="/fonts/noto-sans-jp-sub.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/fonts/inter-sub.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@500;600&family=Plus+Jakarta+Sans:ital,wght@0,600;1,600&display=swap" rel="stylesheet">"""


def chrome_header() -> str:
    return '<header class="top"><a href="/"><img src="/gva-logo.png" alt="GOOD VIBES AGENCY" width="885" height="72"></a></header>'


def pill_nav(kind: str) -> str:
    if kind == "list":
        items = [
            ("/column/", "一覧"),
            ("/", "トップ"),
            (CONTACT, "お問い合わせ"),
        ]
    else:
        items = [
            ("/column/", "一覧"),
            ("#toc", "目次"),
            ("#faq", "よくある質問"),
            ("#contact", "お問い合わせ"),
        ]
    links = "".join(f'<a href="{html.escape(href, quote=True)}">{html.escape(label)}</a>' for href, label in items)
    return f'<nav class="pills" aria-label="コラム内メニュー">{links}</nav>'


def chrome_footer() -> str:
    return """<footer class="foot">
  <nav><a href="/">TOP</a><a href="/column/">コラム</a><a href="/faq">よくある質問</a><a href="/cases">支援事例</a><a href="/privacy.html">Privacy Policy</a></nav>
</footer>"""


def page_shell(*, title: str, description: str, canonical: str, og_type: str, image: str, robots: str, json_ld: dict | list, body: str, nav: str) -> str:
    robots_tag = f'<meta name="robots" content="{html.escape(robots, quote=True)}">\n' if robots else ""
    payload = json_ld if isinstance(json_ld, list) else [json_ld]
    scripts = "\n".join(
        f'<script type="application/ld+json">{json.dumps(item, ensure_ascii=False, separators=(",", ":"))}</script>'
        for item in payload
    )
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="icon" type="image/x-icon" href="/favicon.ico">
<link rel="icon" type="image/png" href="/favicon.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(description, quote=True)}">
<link rel="canonical" href="{html.escape(canonical, quote=True)}">
{robots_tag}<meta property="og:type" content="{html.escape(og_type, quote=True)}">
<meta property="og:url" content="{html.escape(canonical, quote=True)}">
<meta property="og:title" content="{html.escape(title, quote=True)}">
<meta property="og:description" content="{html.escape(description, quote=True)}">
<meta property="og:image" content="{html.escape(image, quote=True)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{html.escape(title, quote=True)}">
<meta name="twitter:description" content="{html.escape(description, quote=True)}">
<meta name="twitter:image" content="{html.escape(image, quote=True)}">
{scripts}
{analytics()}
{fonts()}
<style>
{PAGE_CSS}
</style>
</head>
<body class="grain">
{chrome_header()}
{body}
{pill_nav(nav)}
</body>
</html>
"""


def format_date(value: str) -> str:
    y, m, d = value.split("-")
    return f"{int(y)}年{int(m)}月{int(d)}日"


def accordion(items: list[tuple[str, str]], *, open_first: bool = False) -> str:
    rows = []
    for i, (summary, content) in enumerate(items):
        opened = " open" if open_first and i == 0 else ""
        rows.append(
            f'<details{opened}><summary><span>{summary}</span><span class="plus" aria-hidden="true"></span></summary><div class="in">{content}</div></details>'
        )
    return '<div class="acc">' + "".join(rows) + "</div>"


def list_page(posts: list[Post]) -> str:
    cards = []
    for post in posts:
        badge = '<span class="badge">サンプル</span>' if post.sample else ""
        cards.append(
            f"""<article class="card">
      <a class="photo" href="{html.escape(post.url_path, quote=True)}"><img src="/column/{html.escape(post.slug, quote=True)}/{html.escape(post.thumbnail, quote=True)}" alt="{html.escape(post.title, quote=True)}"></a>
      <div class="body">
        {badge}
        <time datetime="{html.escape(post.date, quote=True)}">{format_date(post.date)}</time>
        <h2><a href="{html.escape(post.url_path, quote=True)}">{html.escape(post.title)}</a></h2>
        <p class="ex">{html.escape(post.description)}</p>
      </div>
    </article>"""
        )
    listing = (
        '<div class="stack">\n    ' + "\n    ".join(cards) + "\n    </div>"
        if cards
        else '<p class="empty">公開中の記事はまだありません。</p>'
    )
    body = f"""<main class="wrap" id="list">
  <p class="bubble">COLUMN<small>一覧</small></p>
  <h1 class="lead">コラム</h1>
  <p class="sublead">PR、キャスティング、インフルエンサー施策についての記事です。</p>
  {listing}
  {chrome_footer()}
</main>"""
    json_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "TOP", "item": f"{SITE}/"},
            {"@type": "ListItem", "position": 2, "name": "コラム", "item": f"{SITE}/column/"},
        ],
    }
    return page_shell(
        title="コラム｜GOOD VIBES AGENCY",
        description="GOOD VIBES AGENCY のコラム。PR、キャスティング、インフルエンサー施策についての記事です。",
        canonical=f"{SITE}/column/",
        og_type="website",
        image=f"{SITE}/ogp.png",
        robots="",
        json_ld=json_ld,
        body=body,
        nav="list",
    )


def article_page(post: Post) -> str:
    badge = '<p><span class="badge">サンプル</span></p>' if post.sample else ""
    robots = "noindex, nofollow" if post.sample else ""
    body_html, toc = markdown_to_html(post.body_md)
    toc_items = [
        (html.escape(title), f'<a href="#{html.escape(hid, quote=True)}">この見出しを読む</a>')
        for hid, title in toc
    ]
    faq_items = [
        (html.escape(item.question), f"<p>{html.escape(item.answer)}</p>")
        for item in post.faqs
    ]
    toc_block = accordion(toc_items) if toc_items else "<p>目次にできる見出しはまだありません。</p>"
    faq_block = accordion(faq_items) if faq_items else "<p>この記事のよくある質問はまだありません。</p>"
    body = f"""<main class="wrap">
  <p class="bubble">COLUMN<small>記事</small></p>
  <div class="badge-row">{badge}</div>
  <h1 class="lead">{html.escape(post.title)}</h1>
  <p class="meta"><span>公開日 <time datetime="{html.escape(post.date, quote=True)}">{format_date(post.date)}</time></span><span>更新日 <time datetime="{html.escape(post.updated, quote=True)}">{format_date(post.updated)}</time></span></p>
  <div class="hero-card"><img src="/column/{html.escape(post.slug, quote=True)}/{html.escape(post.thumbnail, quote=True)}" alt="{html.escape(post.title, quote=True)}"></div>
  <article class="paper">
{body_html}
  </article>
</main>
<section class="band" id="toc">
  <div class="inner">
    <p class="bubble">CONTENTS<small>目次</small></p>
    {toc_block}
  </div>
</section>
<section class="band" id="faq">
  <div class="inner">
    <p class="bubble">Q/A<small>よくある質問</small></p>
    {faq_block}
  </div>
</section>
<section class="wrap" id="contact">
  <aside class="cta">
    <p>人生を変える体験を、一緒に仕掛けませんか。</p>
    <a href="{CONTACT}">CONTACT</a>
  </aside>
  {chrome_footer()}
</section>"""
    graph: list[dict] = [
        {
            "@type": "Article",
            "headline": post.title,
            "description": post.description,
            "datePublished": post.date,
            "dateModified": post.updated,
            "image": post.thumb_url,
            "inLanguage": "ja",
            "mainEntityOfPage": post.canonical,
            "author": {"@type": "Organization", "name": "株式会社GOOD VIBES AGENCY", "url": f"{SITE}/"},
            "publisher": {
                "@type": "Organization",
                "name": "株式会社GOOD VIBES AGENCY",
                "logo": {"@type": "ImageObject", "url": f"{SITE}/gva-logo-stack.png"},
            },
        },
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "TOP", "item": f"{SITE}/"},
                {"@type": "ListItem", "position": 2, "name": "コラム", "item": f"{SITE}/column/"},
                {"@type": "ListItem", "position": 3, "name": post.title, "item": post.canonical},
            ],
        },
    ]
    json_ld: dict | list = {"@context": "https://schema.org", "@graph": graph}
    payloads: list[dict] = [json_ld]
    if post.faqs:
        payloads.append(
            {
                "@context": "https://schema.org",
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": item.question,
                        "acceptedAnswer": {"@type": "Answer", "text": item.answer},
                    }
                    for item in post.faqs
                ],
            }
        )
    return page_shell(
        title=f"{post.title}｜GOOD VIBES AGENCY",
        description=post.description,
        canonical=post.canonical,
        og_type="article",
        image=post.thumb_url,
        robots=robots,
        json_ld=payloads,
        body=body,
        nav="article",
    )


def copy_assets(post: Post, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for src in post.source_dir.iterdir():
        if src.name == "index.md" or src.name.startswith("."):
            continue
        target = dest / src.name
        if src.is_dir():
            shutil.copytree(src, target, dirs_exist_ok=True)
        else:
            shutil.copy2(src, target)


def update_sitemap(posts: list[Post]) -> None:
    xml = SITEMAP.read_text(encoding="utf-8")
    xml = COLUMN_URL_RE.sub("", xml)
    lastmod = max((post.updated for post in posts), default=date.today().isoformat())
    entries = [
        f"  <url><loc>{SITE}/column/</loc><lastmod>{xml_escape(lastmod)}</lastmod><priority>0.6</priority></url>"
    ]
    for post in posts:
        if post.sample:
            continue
        entries.append(
            f"  <url><loc>{xml_escape(post.canonical)}</loc><lastmod>{xml_escape(post.updated)}</lastmod><priority>0.5</priority></url>"
        )
    block = "\n".join(entries) + "\n"
    if "</urlset>" not in xml:
        raise ValueError("sitemap.xml に </urlset> がありません")
    xml = xml.replace("</urlset>", block + "</urlset>")
    xml = re.sub(r"\n{3,}", "\n\n", xml)
    SITEMAP.write_text(xml, encoding="utf-8")


def visible_posts(posts: list[Post], include_samples: bool) -> list[Post]:
    visible = []
    for post in posts:
        if post.draft:
            continue
        if post.sample and not include_samples:
            continue
        visible.append(post)
    return visible


def build(include_samples: bool) -> None:
    posts = visible_posts(load_posts(), include_samples)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    (OUT / "index.html").write_text(list_page(posts), encoding="utf-8")
    for post in posts:
        dest = OUT / post.slug
        copy_assets(post, dest)
        (dest / "index.html").write_text(article_page(post), encoding="utf-8")
    update_sitemap(posts)
    print(f"built {len(posts)} article(s); includeSamples={include_samples}")
    for post in posts:
        print(f" - {post.url_path} sample={post.sample}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build GOOD VIBES AGENCY column pages")
    parser.add_argument(
        "--production",
        action="store_true",
        help="サンプル記事を一覧・ページ・サイトマップから外してビルドする",
    )
    args = parser.parse_args()
    config = load_config()
    include_samples = bool(config.get("includeSamples", True)) and not args.production
    build(include_samples)


if __name__ == "__main__":
    main()
