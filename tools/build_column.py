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
@font-face{font-family:'Inter';src:url(/fonts/inter-sub.woff2) format('woff2');font-weight:300 800;font-display:swap}
@font-face{font-family:'Noto Sans JP';src:url(/fonts/noto-sans-jp-sub.woff2) format('woff2');font-weight:400 700;font-display:swap}
:root{
  --blue:#246BFF;--navy:#0B1E5B;--coral:#FF5A3C;--sun:#FFC93C;--cream:#FFF4E0;
  --sans:'Inter','Noto Sans JP',sans-serif;
  --pad:clamp(20px,6vw,96px);
}
*,*::before,*::after{margin:0;padding:0;box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:0;scroll-padding-bottom:128px}
body{font-family:var(--sans);font-weight:500;letter-spacing:.04em;color:#fff;background:var(--blue);-webkit-font-smoothing:antialiased;padding-bottom:0;font-feature-settings:'palt';overflow-x:clip}
a{color:inherit;text-decoration:none}
.grain{position:relative;isolation:isolate}
.grain::before{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;opacity:.34;mix-blend-mode:multiply;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")}
.top{position:fixed;inset:0 0 auto;z-index:50;padding:20px var(--pad);pointer-events:none}
.top a{pointer-events:auto;display:inline-block;background:var(--navy);padding:10px 16px;border-radius:999px;box-shadow:0 0 0 1.5px rgba(255,255,255,.35)}
.top img{height:16px;width:auto;display:block;filter:brightness(0) invert(1)}
.wrap{width:min(980px,calc(100% - 2*var(--pad)));margin:0 auto;padding:84px 0 0}
.bubble{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;align-self:flex-start;width:max-content;max-width:100%;background:#fff;color:var(--navy);
  min-width:168px;min-height:72px;padding:14px 28px 16px;border-radius:50%;position:relative;
  font-family:var(--sans);font-style:italic;font-weight:600;letter-spacing:.08em;line-height:1;font-size:18px}
.bubble::after{content:"";position:absolute;right:34px;bottom:-13px;width:22px;height:18px;background:#fff;clip-path:polygon(0 0,100% 0,62% 100%)}
.bubble small{display:block;margin-top:6px;font-style:normal;font-weight:500;font-size:11px;letter-spacing:.08em}
.lead{margin:16px 0 6px;font-size:clamp(32px,4.4vw,52px);line-height:1.15;font-weight:700;letter-spacing:.08em;font-style:italic}
.title{margin:14px 0 0;font-size:clamp(24px,3vw,36px);line-height:1.45;font-weight:700;letter-spacing:.04em;font-style:normal}
.sublead{max-width:32em;font-size:15px;line-height:1.9;letter-spacing:.04em;font-weight:500}
.sidecopy{display:none}
.stack{display:flex;flex-direction:column;align-items:center;gap:72px;margin-top:18px;padding:4px 0 8px}
.card{position:relative;width:min(78vw,300px)}
.deck{position:absolute;left:0;right:0;top:0;aspect-ratio:3/4;pointer-events:none}
.sheet{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:22px;box-shadow:0 16px 28px rgba(11,30,91,.22)}
.s1{transform:rotate(-11deg) translate(-8px,8px)}
.s2{transform:rotate(10deg) translate(10px,12px)}
.photo{position:relative;display:block;border-radius:22px;overflow:hidden;transform:rotate(-2.4deg);box-shadow:0 22px 40px rgba(11,30,91,.28);transition:transform .45s cubic-bezier(.19,1,.22,1)}
.card:nth-child(even) .photo{transform:rotate(3.2deg)}
.card:hover .photo,.card:focus-within .photo{transform:rotate(0deg) translateY(-4px)}
.photo img{width:100%;aspect-ratio:3/4;object-fit:cover;display:block;background:var(--navy)}
.photo::after{content:"";position:absolute;inset:0;background:linear-gradient(180deg,rgba(11,30,91,.18),rgba(11,30,91,.08) 42%,rgba(11,30,91,.34))}
.tape,.watch,.bandlab{position:absolute;z-index:1}
.tape{left:16px;right:16px;background:rgba(255,244,224,.78);color:var(--navy);padding:7px 10px;font-size:12px;line-height:1.45;font-weight:700;letter-spacing:.04em;text-align:center}
.tape-top{top:22px;font-size:11px;letter-spacing:.16em;font-style:italic}
.tape-bot{bottom:18px}
.watch{left:0;right:0;top:50%;transform:translateY(-50%);text-align:center;color:#fff;font-size:22px;font-weight:700;letter-spacing:.22em;text-shadow:0 2px 16px rgba(11,30,91,.55)}
.bandlab{top:18px;left:16px;background:rgba(255,244,224,.82);color:var(--navy);padding:6px 12px;font-size:11px;font-weight:700;letter-spacing:.16em;font-style:italic}
.card .body{width:min(86vw,360px);margin:64px 0 0;margin-left:50%;transform:translateX(-50%);padding:0 4px}
.card time{display:block;font-size:12px;letter-spacing:.14em;font-weight:500}
.card h2{margin-top:6px;font-size:18px;line-height:1.5;font-weight:700;letter-spacing:.04em;text-wrap:pretty}
.title{text-wrap:pretty}
.card .ex{margin-top:6px;font-size:13px;line-height:1.85;font-weight:500}
.empty{margin-top:48px;padding:28px 24px;border:1.5px solid rgba(255,255,255,.85);border-radius:34px;line-height:1.9}
.badge-row{margin-top:14px}
.badge{display:inline-flex;background:var(--sun);color:var(--navy);border-radius:999px;padding:5px 12px;font-size:11px;letter-spacing:.16em;font-weight:700;font-style:italic}
.meta{display:flex;flex-wrap:wrap;gap:8px 18px;margin-top:12px;font-size:13px;letter-spacing:.08em}
.hero{position:relative;width:min(58vw,240px);margin:10px auto 22px}
.hero .photo{transform:rotate(-3deg)}
.paper{margin-top:8px;margin-bottom:28px;background:var(--cream);color:var(--navy);border-radius:28px;padding:clamp(22px,4vw,42px);padding-bottom:clamp(140px,18vw,188px)}
.paper h2{font-size:clamp(20px,2.4vw,28px);line-height:1.5;margin:28px 0 12px;font-weight:700;letter-spacing:.04em;scroll-margin-top:96px}
.paper h3{font-size:18px;margin:20px 0 8px;font-weight:700;scroll-margin-top:96px}
.paper p,.paper li{font-size:16px;line-height:2.05;letter-spacing:.04em;font-weight:500;color:var(--navy)}
.paper p+p{margin-top:14px}
.paper ul,.paper ol{padding-left:1.2em;margin:10px 0 6px}
.paper a{color:var(--blue);text-decoration:underline;text-underline-offset:3px}
.paper figure{margin:22px 0}
.paper figure img{width:100%;height:auto;border-radius:22px;display:block}
.article .introhead{display:flex;flex-direction:column;align-items:flex-start;padding-bottom:20px}
.article .hero{align-self:center}
.band{margin:36px calc(50% - 50vw) 0;padding:88px var(--pad) 132px;background:var(--coral);position:relative;scroll-margin-top:0;box-sizing:border-box}
#toc.band{padding-bottom:132px}
.band::before{content:"";position:absolute;inset:0;pointer-events:none;opacity:.34;mix-blend-mode:multiply;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")}
#faq.band{margin-top:0;padding-top:88px;padding-bottom:280px}
#contact{scroll-margin-top:88px;margin-top:28px;padding-bottom:120px}
.band .inner{position:relative;width:min(760px,100%);margin:0 auto}
.band .bubble{color:var(--coral);margin-bottom:28px}
.acc{display:flex;flex-direction:column;gap:12px}
.acc details{border:1.5px solid rgba(255,255,255,.92);border-radius:40px;padding:0 24px;transition:border-radius .35s ease}
.acc details[open]{border-radius:32px;padding-bottom:8px}
.acc summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:16px;min-height:78px;font-size:17px;line-height:1.55;font-weight:500;letter-spacing:.04em}
.acc summary::-webkit-details-marker{display:none}
.acc summary .plus{margin-left:auto;position:relative;width:22px;height:22px;flex:none}
.acc summary .plus::before,.acc summary .plus::after{content:"";position:absolute;background:#fff;opacity:.9;transition:transform .64s cubic-bezier(.19,1,.22,1)}
.acc summary .plus::before{left:0;right:0;top:10px;height:1.5px}
.acc summary .plus::after{top:0;bottom:0;left:10px;width:1.5px}
.acc details[open] summary .plus::after{transform:scaleY(0)}
.acc .in{padding:0 2px 16px;font-size:15px;line-height:2;letter-spacing:.04em}
.acc a{text-decoration:underline;text-underline-offset:3px}
.cta{margin-top:36px;padding:28px 26px;border-radius:28px;background:var(--navy);display:flex;flex-direction:column;gap:16px}
.cta p{font-size:clamp(20px,2.4vw,28px);line-height:1.7;font-weight:700;letter-spacing:.04em}
.cta a{align-self:flex-start;border-bottom:1px solid rgba(255,255,255,.7);padding-bottom:3px;letter-spacing:.22em;font-size:12px;font-weight:300}
.pills{position:fixed;left:var(--pad);right:var(--pad);bottom:clamp(12px,2.4vh,24px);z-index:60;display:flex;gap:clamp(6px,1.4vw,16px);justify-content:center;pointer-events:none}
.pills a{pointer-events:auto;display:inline-flex;align-items:center;justify-content:center;height:37px;box-sizing:border-box;background:var(--navy);color:#fff;border:1px solid #fff;border-radius:99px;padding:0 clamp(14px,2vw,26px);
  font-size:12px;font-weight:300;letter-spacing:.14em;transition:background .3s}
.pills a:hover{background:var(--blue)}
.foot{margin:56px 0 0;width:100%;background:var(--navy);color:#fff;display:flex;flex-direction:column;align-items:center;gap:32px;padding:72px var(--pad) 148px;text-align:center}
.flogo{width:clamp(88px,7vw,110px);height:auto;filter:brightness(0) invert(1)}
.foot nav{display:flex;flex-wrap:wrap;justify-content:center;gap:12px 36px;font-weight:300;font-size:14px;letter-spacing:.08em}
.ig{display:block;width:22px;height:22px;color:#fff;opacity:.9}
.ig svg{width:100%;height:100%;fill:none;stroke:currentColor;stroke-width:1.6}
@media (max-width:820px){
  .pills{left:12px;right:12px;gap:6px;justify-content:space-between}
  .pills a{flex:1;padding:0 6px;font-size:11px;letter-spacing:.1em}
  .wrap{padding:78px 0 0}
  .article .introhead{padding-bottom:16px}
  .card{width:min(62vw,228px)}
  .hero{width:min(46vw,168px);margin:8px auto 14px}
  .stack{gap:44px}
  .card .body{width:min(86vw,340px);margin-top:48px}
  .sublead{line-height:1.7}
  .title{font-size:21px;line-height:1.4}
  .paper{padding:20px 18px 148px}
  .paper h2{margin:20px 0 10px}
  .paper p,.paper li{line-height:1.9}
  .tape{left:12px;right:12px;font-size:11px;padding:6px 8px}
  .tape-top{top:16px}
  .tape-bot{bottom:14px}
  .watch{font-size:18px}
  .bubble{min-width:156px;min-height:68px;font-size:16px}
  .lead{font-size:34px;margin-top:8px}
  .stack{margin-top:8px}
  .foot{margin-top:88px}
}
@media (min-width:821px){
  .wrap{width:min(1080px,calc(100% - 2*var(--pad)))}
  .bubble{min-width:228px;min-height:96px;padding:20px 40px 22px;font-size:24px}
  .bubble::after{right:46px;bottom:-16px;width:28px;height:22px}
  .lead{font-size:clamp(52px,5.4vw,76px);letter-spacing:.1em}
  .band .bubble{min-width:260px;min-height:118px;font-size:32px}
  .card{width:min(28vw,320px)}
  .hero{width:min(18vw,220px);margin-bottom:22px}
  .tape{font-size:13px}
  .watch{font-size:24px}
  .card h2{font-size:20px}
  .card .ex{font-size:14px}
  .card .body{width:min(32vw,380px);margin-top:56px}
  .listpage{
    width:min(1180px,calc(100% - 2*var(--pad)));
    min-height:100svh;
    display:grid;
    grid-template-columns:minmax(220px,1fr) auto minmax(160px,.8fr);
    align-items:center;
    column-gap:28px;
    padding-top:96px;
    padding-bottom:120px;
  }
  .listpage .intro{justify-self:start}
  .listpage .stack,.listpage .empty{margin-top:0}
  .listpage .sublead{display:none}
  .listpage .sidecopy{
    display:block;justify-self:end;writing-mode:vertical-rl;
    font-size:clamp(18px,1.6vw,24px);font-weight:700;letter-spacing:.16em;line-height:1.7;
  }
}
@media (prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  .photo,.acc details,.acc summary .plus::before,.acc summary .plus::after,.pills a{transition:none}
}
""".strip()


def analytics() -> str:
    return """<script async src="https://www.googletagmanager.com/gtag/js?id=G-ZD1SD3H9H7"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','G-ZD1SD3H9H7');</script>"""


def fonts() -> str:
    return """<link rel="preload" href="/fonts/noto-sans-jp-sub.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/fonts/inter-sub.woff2" as="font" type="font/woff2" crossorigin>"""


def chrome_header() -> str:
    return '<header class="top"><a href="/"><img src="/gva-logo.png" alt="GOOD VIBES AGENCY" width="885" height="72"></a></header>'


def pill_nav(kind: str) -> str:
    if kind == "list":
        items = [
            ("/column/", "COLUMN"),
            ("/", "TOP"),
            (CONTACT, "CONTACT"),
        ]
    else:
        items = [
            ("/column/", "COLUMN"),
            ("#toc", "目次"),
            ("#faq", "よくある質問"),
            ("#contact", "CONTACT"),
        ]
    links = "".join(f'<a href="{html.escape(href, quote=True)}">{html.escape(label)}</a>' for href, label in items)
    return f'<nav class="pills" aria-label="COLUMNメニュー">{links}</nav>'


def chrome_footer() -> str:
    return """<footer class="foot">
  <a href="/"><img class="flogo" src="/gva-logo-stack.png" alt="GOOD VIBES AGENCY" width="460" height="251" loading="lazy"></a>
  <nav><a href="/">TOP</a><a href="/column/">COLUMN</a><a href="/faq">よくある質問</a><a href="/cases">支援事例</a><a href="/privacy.html">Privacy Policy</a></nav>
  <a class="ig" href="https://www.instagram.com/gva_casting/" target="_blank" rel="noopener" aria-label="Instagram @gva_casting"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4.2"/><circle cx="17.4" cy="6.6" r="1.1" fill="currentColor" stroke="none"/></svg></a>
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
        src = f"/column/{html.escape(post.slug, quote=True)}/{html.escape(post.thumbnail, quote=True)}"
        label = "SAMPLE" if post.sample else "COLUMN"
        cards.append(
            f"""<article class="card">
      <div class="deck" aria-hidden="true"><img class="sheet s1" src="{src}" alt=""><img class="sheet s2" src="{src}" alt=""></div>
      <a class="photo" href="{html.escape(post.url_path, quote=True)}">
        <img src="{src}" alt="{html.escape(post.title, quote=True)}">
        <span class="tape tape-top">{label}</span>
        <span class="watch">READ</span>
        <span class="tape tape-bot">{html.escape(post.title)}</span>
      </a>
      <div class="body">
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
    body = f"""<main class="wrap listpage" id="list">
  <div class="intro">
    <p class="bubble">COLUMN</p>
    <h1 class="lead">COLUMN</h1>
    <p class="sublead">PR、キャスティング、インフルエンサー施策についての記事です。</p>
  </div>
  {listing}
  <p class="sidecopy">PR、キャスティング、<br>インフルエンサー施策の記事。</p>
</main>
{chrome_footer()}"""
    json_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "TOP", "item": f"{SITE}/"},
            {"@type": "ListItem", "position": 2, "name": "COLUMN", "item": f"{SITE}/column/"},
        ],
    }
    return page_shell(
        title="COLUMN｜コラム｜GOOD VIBES AGENCY",
        description="GOOD VIBES AGENCY のCOLUMN（コラム）。PR、キャスティング、インフルエンサー施策についての記事です。",
        canonical=f"{SITE}/column/",
        og_type="website",
        image=f"{SITE}/ogp.png",
        robots="",
        json_ld=json_ld,
        body=body,
        nav="list",
    )


def article_page(post: Post) -> str:
    badge = '<p><span class="badge">SAMPLE</span></p>' if post.sample else ""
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
    body = f"""<main class="wrap article">
  <div class="introhead">
  <p class="bubble">COLUMN</p>
  <div class="badge-row">{badge}</div>
  <h1 class="title">{html.escape(post.title)}</h1>
  <p class="meta"><span>公開日 <time datetime="{html.escape(post.date, quote=True)}">{format_date(post.date)}</time></span><span>更新日 <time datetime="{html.escape(post.updated, quote=True)}">{format_date(post.updated)}</time></span></p>
  <div class="hero">
    <div class="deck" aria-hidden="true"><img class="sheet s1" src="/column/{html.escape(post.slug, quote=True)}/{html.escape(post.thumbnail, quote=True)}" alt=""><img class="sheet s2" src="/column/{html.escape(post.slug, quote=True)}/{html.escape(post.thumbnail, quote=True)}" alt=""></div>
    <div class="photo"><img src="/column/{html.escape(post.slug, quote=True)}/{html.escape(post.thumbnail, quote=True)}" alt="{html.escape(post.title, quote=True)}"><span class="bandlab">{"SAMPLE" if post.sample else "COLUMN"}</span></div>
  </div>
  </div>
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
</section>
{chrome_footer()}"""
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
                {"@type": "ListItem", "position": 2, "name": "COLUMN", "item": f"{SITE}/column/"},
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
        title=f"{post.title}｜COLUMN｜GOOD VIBES AGENCY",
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
