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
from dataclasses import dataclass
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

FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.S)
COLUMN_URL_RE = re.compile(
    r"\s*<url><loc>https://goodvibesagency\.tokyo/column/.*?</url>",
    re.S,
)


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
                body_md=body,
                source_dir=folder,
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


def markdown_to_html(md: str) -> str:
    lines = md.replace("\r\n", "\n").split("\n")
    blocks: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("### "):
            blocks.append(f"<h3>{inline_md(line[4:].strip())}</h3>")
            i += 1
            continue
        if line.startswith("## "):
            blocks.append(f"<h2>{inline_md(line[3:].strip())}</h2>")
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
    return "\n".join(blocks)


PAGE_CSS = """
@font-face{font-family:'Inter';src:url(/fonts/inter-sub.woff2) format('woff2');font-weight:300 800;font-display:swap}
@font-face{font-family:'Noto Sans JP';src:url(/fonts/noto-sans-jp-sub.woff2) format('woff2');font-weight:400 700;font-display:swap}
*,*::before,*::after{margin:0;padding:0;box-sizing:border-box}
:root{
  --blue:#246BFF;--navy:#0B1E5B;--coral:#FF5A3C;--sun:#FFC93C;--cream:#FFF4E0;
  --sans:'Inter','Noto Sans JP',sans-serif;--serif:'Inter','Noto Sans JP',sans-serif;
  --pad:clamp(20px,6vw,96px);
}
body{font-family:var(--sans);color:var(--navy);background:var(--cream);-webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration:none}
.grain{position:relative;isolation:isolate}
.grain::after{content:"";position:absolute;inset:0;z-index:-1;pointer-events:none;opacity:.16;mix-blend-mode:multiply;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")}
.top{position:fixed;inset:0 0 auto;z-index:50;padding:20px var(--pad);pointer-events:none}
.top a{pointer-events:auto;display:inline-block;background:var(--navy);padding:10px 16px;border-radius:999px;box-shadow:0 0 0 1.5px rgba(255,255,255,.35)}
.top img{height:16px;width:auto;display:block;filter:brightness(0) invert(1)}
.no{font-size:13px;font-weight:700;letter-spacing:.32em}
.desc{font-size:clamp(15px,1.15vw,17px);line-height:2.1;letter-spacing:.04em}
.sub{padding:clamp(120px,18vh,160px) var(--pad) clamp(80px,12vh,120px)}
.sbody{max-width:760px;margin:0 auto;display:flex;flex-direction:column;gap:20px}
.sbody h1{font-weight:800;font-size:clamp(30px,3vw,44px);line-height:1.3;letter-spacing:.01em}
.sbody h2{font-weight:700;font-size:clamp(18px,1.6vw,24px);line-height:1.5;letter-spacing:.04em;margin-top:24px;padding-top:28px;border-top:1.5px solid currentColor}
.sbody h3{font-weight:700;font-size:clamp(16px,1.3vw,20px);line-height:1.5}
.sbody ul,.sbody ol{list-style:none;display:flex;flex-direction:column;gap:10px}
.sbody li{position:relative;padding-left:1.2em}
.sbody li::before{content:"";position:absolute;left:0;top:.95em;width:6px;height:6px;border-radius:50%;background:var(--coral)}
.sbody a{color:var(--blue);text-decoration:underline;text-underline-offset:3px;overflow-wrap:anywhere}
.crumb{font-size:13px;letter-spacing:.08em;opacity:.8}
.crumb a{color:var(--blue);text-decoration:underline;text-underline-offset:3px}
.meta{display:flex;flex-wrap:wrap;gap:8px 20px;font-size:13px;letter-spacing:.06em}
.badge{display:inline-flex;align-items:center;background:var(--coral);color:#fff;border-radius:99px;padding:4px 12px;font-size:12px;font-weight:700;letter-spacing:.14em}
.cards{display:flex;flex-direction:column;gap:18px}
.card{display:grid;grid-template-columns:180px minmax(0,1fr);gap:20px;align-items:center;background:#fff;border-radius:28px;padding:16px;box-shadow:0 10px 30px rgba(11,30,91,.08)}
.card img{width:100%;aspect-ratio:1200/630;object-fit:cover;border-radius:18px;display:block;background:var(--cream)}
.card h2{border:0;margin:8px 0;padding:0;font-size:clamp(18px,1.6vw,24px)}
.card h2 a,.card .thumb{color:inherit;text-decoration:none}
.card time,.card .ex{display:block}
.card .ex{font-size:14px;line-height:1.9}
.card a.more{color:var(--blue);text-decoration:underline;text-underline-offset:3px}
.hero{width:100%;border-radius:24px;display:block}
.sbody figure{margin:8px 0}
.sbody figure img,.hero{width:100%;height:auto}
.cta{margin-top:28px;padding:28px;border-radius:28px;background:var(--navy);color:#fff;display:flex;flex-direction:column;gap:16px}
.cta p{font-size:clamp(16px,1.4vw,20px);font-weight:700;line-height:1.7}
.cta a{align-self:flex-start;color:#fff;border-bottom:1px solid rgba(255,255,255,.5);padding-bottom:4px;letter-spacing:.2em;font-size:13px;text-decoration:none}
.empty{padding:28px;border-radius:28px;background:#fff}
.foot{background:var(--navy);color:#fff;display:flex;flex-direction:column;align-items:center;gap:32px;padding:72px var(--pad) 96px;text-align:center}
.flogo{width:clamp(88px,7vw,110px);height:auto;filter:brightness(0) invert(1)}
.flinks{display:flex;flex-wrap:wrap;justify-content:center;gap:12px 36px;font-weight:300;font-size:14px;letter-spacing:.08em}
.ig{display:block;width:22px;height:22px;color:#fff;opacity:.9}.ig svg{width:100%;height:100%;fill:none;stroke:currentColor;stroke-width:1.6}
@media (max-width:820px){
  .card{grid-template-columns:1fr}
  .flinks{font-size:13px;gap:12px 20px;letter-spacing:.04em}
}
""".strip()


def analytics() -> str:
    return """<script async src="https://www.googletagmanager.com/gtag/js?id=G-ZD1SD3H9H7"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','G-ZD1SD3H9H7');</script>"""


def chrome_header() -> str:
    return '<header class="top"><a href="/"><img src="/gva-logo.png" alt="GOOD VIBES AGENCY" width="885" height="72"></a></header>'


def chrome_footer() -> str:
    return """<footer class="foot">
  <a href="/"><img class="flogo" src="/gva-logo-stack.png" alt="GOOD VIBES AGENCY" width="460" height="251" loading="lazy"></a>
  <nav class="flinks"><a href="/">TOP</a><a href="/column/">コラム</a><a href="/faq">よくある質問</a><a href="/cases">支援事例</a><a href="/privacy.html">Privacy Policy</a></nav>
  <a class="ig" href="https://www.instagram.com/gva_casting/" target="_blank" rel="noopener" aria-label="Instagram @gva_casting"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4.2"/><circle cx="17.4" cy="6.6" r="1.1" fill="currentColor" stroke="none"/></svg></a>
</footer>"""


def page_shell(*, title: str, description: str, canonical: str, og_type: str, image: str, robots: str, json_ld: dict, body: str) -> str:
    robots_tag = f'<meta name="robots" content="{html.escape(robots, quote=True)}">\n' if robots else ""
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
<script type="application/ld+json">{json.dumps(json_ld, ensure_ascii=False, separators=(",", ":"))}</script>
{analytics()}
<style>
{PAGE_CSS}
</style>
</head>
<body>
{chrome_header()}
<main class="sub grain">
  <div class="sbody">
{body}
  </div>
</main>
{chrome_footer()}
</body>
</html>
"""


def format_date(value: str) -> str:
    y, m, d = value.split("-")
    return f"{int(y)}年{int(m)}月{int(d)}日"


def list_page(posts: list[Post]) -> str:
    cards = []
    for post in posts:
        badge = '<span class="badge">サンプル</span>' if post.sample else ""
        cards.append(
            f"""<article class="card">
      <a class="thumb" href="{html.escape(post.url_path, quote=True)}"><img src="/column/{html.escape(post.slug, quote=True)}/{html.escape(post.thumbnail, quote=True)}" alt="{html.escape(post.title, quote=True)}"></a>
      <div>
        {badge}
        <time datetime="{html.escape(post.date, quote=True)}">{format_date(post.date)}</time>
        <h2><a href="{html.escape(post.url_path, quote=True)}">{html.escape(post.title)}</a></h2>
        <p class="ex">{html.escape(post.description)}</p>
        <a class="more" href="{html.escape(post.url_path, quote=True)}">記事を読む</a>
      </div>
    </article>"""
        )
    listing = (
        '<div class="cards">\n    ' + "\n    ".join(cards) + "\n    </div>"
        if cards
        else '<p class="empty desc">公開中の記事はまだありません。</p>'
    )
    body = f"""    <p class="no">COLUMN</p>
    <h1>コラム</h1>
    <p class="desc">PR、キャスティング、インフルエンサー施策についての記事です。</p>
    {listing}"""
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
    )


def article_page(post: Post) -> str:
    badge = '<p><span class="badge">サンプル</span></p>' if post.sample else ""
    robots = "noindex, nofollow" if post.sample else ""
    body_html = markdown_to_html(post.body_md)
    indented = "\n".join("    " + line if line else "" for line in body_html.splitlines())
    body = f"""    <p class="crumb"><a href="/">TOP</a> ／ <a href="/column/">コラム</a> ／ {html.escape(post.title)}</p>
    {badge}
    <h1>{html.escape(post.title)}</h1>
    <p class="meta"><span>公開日 <time datetime="{html.escape(post.date, quote=True)}">{format_date(post.date)}</time></span><span>更新日 <time datetime="{html.escape(post.updated, quote=True)}">{format_date(post.updated)}</time></span></p>
    <img class="hero" src="/column/{html.escape(post.slug, quote=True)}/{html.escape(post.thumbnail, quote=True)}" alt="{html.escape(post.title, quote=True)}">
{indented}
    <aside class="cta">
      <p>人生を変える体験を、一緒に仕掛けませんか。</p>
      <a href="{CONTACT}">CONTACT</a>
    </aside>"""
    json_ld = {
        "@context": "https://schema.org",
        "@graph": [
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
        ],
    }
    return page_shell(
        title=f"{post.title}｜GOOD VIBES AGENCY",
        description=post.description,
        canonical=post.canonical,
        og_type="article",
        image=post.thumb_url,
        robots=robots,
        json_ld=json_ld,
        body=body,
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
