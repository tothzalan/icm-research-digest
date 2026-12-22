#!/usr/bin/env python3
"""Deterministic Stage 02 research blog crawler (ICM mechanical labor).

Reads a labs.json file ({"lab": [{"name": ..., "url": ...}]}), discovers RSS/Atom
feeds or falls back to semantic HTML extraction, optionally enriches excerpts from
article pages, and writes articles.json + crawl_report.md.
"""

from __future__ import annotations

import argparse
import asyncio
import email.utils
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (compatible; ICMResearchDigestBot/0.1; +https://github.com/icm-local)"
)

COMMON_FEED_SUFFIXES = (
    "rss.xml",
    "feed.xml",
    "feed",
    "atom.xml",
    "index.xml",
    "rss",
)

SKIP_PATH_FRAGMENTS = (
    "/about",
    "/careers",
    "/jobs",
    "/contact",
    "/privacy",
    "/terms",
    "/legal",
    "/cookie",
    "/login",
    "/signin",
    "/signup",
    "/register",
    "/pricing",
    "/search",
    "/tag/",
    "/tags/",
    "/category/",
    "/categories/",
    "/author/",
    "/authors/",
    "/page/",
    "/feed",
    "/rss",
)

SKIP_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".ico",
    ".pdf",
    ".zip",
    ".mp4",
    ".mp3",
    ".css",
    ".js",
    ".xml",
)


@dataclass
class CrawledArticle:
    id: str
    lab: str
    title: str
    url: str
    published_at: str | None
    excerpt: str
    source: str  # "rss" | "atom" | "html"


@dataclass
class LabCrawlStatus:
    lab: str
    url: str
    status: str  # "ok" | "empty" | "blocked" | "error"
    method: str  # "rss" | "atom" | "html" | "none"
    article_count: int
    feed_url: str | None = None
    error: str | None = None


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _collapse_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _truncate(text: str, max_chars: int) -> str:
    cleaned = _collapse_whitespace(text)
    if len(cleaned) <= max_chars:
        return cleaned
    cut = cleaned[: max_chars - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-") + "…"


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    if "<" not in raw:
        return _collapse_whitespace(raw)
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return _collapse_whitespace(soup.get_text(" ", strip=True))


def _normalize_date(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    # ISO 8601 / YYYY-MM-DD
    iso_match = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso_match:
        return iso_match.group(1)
    # RFC 2822 (RSS pubDate)
    try:
        dt = email.utils.parsedate_to_datetime(text)
        return dt.date().isoformat()
    except (TypeError, ValueError):
        pass
    # Common human formats like "Jan 15, 2026" or "15 January 2026"
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return text[:32]


def parse_feed_xml(
    xml_text: str,
    base_url: str,
    max_posts: int,
    max_excerpt_chars: int,
) -> tuple[str, list[dict[str, Any]]]:
    """Parse RSS 2.0 or Atom XML into raw post dicts.

    Returns (feed_type, posts) where feed_type is 'rss', 'atom', or 'none'.
    """
    if not xml_text or not xml_text.strip():
        return "none", []

    try:
        root = ET.fromstring(xml_text.strip().lstrip("\ufeff"))
    except ET.ParseError:
        return "none", []

    root_name = _local_name(root.tag)
    posts: list[dict[str, Any]] = []

    if root_name in ("rss", "rdf"):
        items = [el for el in root.iter() if _local_name(el.tag) == "item"]
        for item in items:
            title = ""
            link = ""
            published = None
            description = ""
            content_encoded = ""
            for child in item:
                cname = _local_name(child.tag)
                ctext = (child.text or "").strip()
                if cname == "title" and not title:
                    title = _strip_html(ctext)
                elif cname == "link" and not link:
                    link = ctext
                elif cname in ("pubdate", "date", "published") and not published:
                    published = _normalize_date(ctext)
                elif cname == "description" and not description:
                    description = _strip_html(ctext)
                elif cname == "encoded" and not content_encoded:
                    content_encoded = _strip_html(ctext)

            if not title or not link:
                continue
            full_url = urljoin(base_url, link)
            excerpt_source = content_encoded if len(content_encoded) > len(description) else description
            posts.append(
                {
                    "title": title,
                    "url": full_url,
                    "published_at": published,
                    "excerpt": _truncate(excerpt_source, max_excerpt_chars),
                    "source": "rss",
                }
            )
            if len(posts) >= max_posts:
                break
        return ("rss", posts) if posts else ("none", [])

    if root_name == "feed":
        entries = [el for el in root if _local_name(el.tag) == "entry"]
        for entry in entries:
            title = ""
            link = ""
            published = None
            summary = ""
            content = ""
            for child in entry:
                cname = _local_name(child.tag)
                ctext = (child.text or "").strip()
                if cname == "title" and not title:
                    title = _strip_html(ctext)
                elif cname == "link":
                    href = child.attrib.get("href", "").strip()
                    rel = child.attrib.get("rel", "alternate").strip().lower()
                    if href and rel in ("alternate", "") and not link:
                        link = href
                    elif href and not link and rel != "self":
                        link = href
                elif cname in ("published", "updated") and not published:
                    published = _normalize_date(ctext)
                elif cname == "summary" and not summary:
                    summary = _strip_html(ctext)
                elif cname == "content" and not content:
                    content = _strip_html(ctext)

            if not title or not link:
                continue
            full_url = urljoin(base_url, link)
            excerpt_source = content if len(content) > len(summary) else summary
            posts.append(
                {
                    "title": title,
                    "url": full_url,
                    "published_at": published,
                    "excerpt": _truncate(excerpt_source, max_excerpt_chars),
                    "source": "atom",
                }
            )
            if len(posts) >= max_posts:
                break
        return ("atom", posts) if posts else ("none", [])

    return "none", []


def discover_feed_urls(html: str, page_url: str) -> list[str]:
    """Find RSS/Atom feed URLs declared via <link rel='alternate'> in HTML."""
    soup = BeautifulSoup(html, "html.parser")
    feeds: list[str] = []
    seen: set[str] = set()

    for link in soup.find_all("link"):
        rels = [r.lower() for r in (link.get("rel") or [])]
        ltype = (link.get("type") or "").lower()
        href = (link.get("href") or "").strip()
        if not href:
            continue
        if "alternate" in rels and any(
            token in ltype for token in ("rss", "atom", "xml")
        ):
            resolved = urljoin(page_url, href)
            if resolved not in seen:
                seen.add(resolved)
                feeds.append(resolved)

    return feeds


def build_probe_feed_urls(page_url: str) -> list[str]:
    """Generate common RSS/Atom feed candidate URLs relative to page_url and origin."""
    parsed = urlparse(page_url)
    origin = f"{parsed.scheme}://{parsed.netloc}/"
    base_dir = page_url if page_url.endswith("/") else f"{page_url}/"

    candidates: list[str] = []
    seen: set[str] = set()
    for base in (base_dir, origin):
        for suffix in COMMON_FEED_SUFFIXES:
            url = urljoin(base, suffix)
            if url not in seen:
                seen.add(url)
                candidates.append(url)
    return candidates


def _is_candidate_post_url(candidate_url: str, landing_url: str) -> bool:
    cand = urlparse(candidate_url)
    land = urlparse(landing_url)

    if cand.scheme not in ("http", "https"):
        return False
    # Stay on same host or direct subdomain
    if cand.netloc.lower() != land.netloc.lower():
        return False
    # Skip exact landing page
    if cand.path.rstrip("/") == land.path.rstrip("/"):
        return False
    path_lower = cand.path.lower()
    if not path_lower or path_lower == "/":
        return False
    if any(path_lower.endswith(ext) for ext in SKIP_EXTENSIONS):
        return False
    if any(frag in path_lower for frag in SKIP_PATH_FRAGMENTS):
        return False
    return True


def _clean_anchor_title(anchor: Any) -> str:
    # Prefer heading text inside anchor if present
    heading = anchor.find(["h1", "h2", "h3", "h4"])
    if heading:
        return _collapse_whitespace(heading.get_text(" ", strip=True))
    return _collapse_whitespace(anchor.get_text(" ", strip=True))


def extract_html_posts(
    html: str,
    landing_url: str,
    max_posts: int,
    max_excerpt_chars: int,
) -> list[dict[str, Any]]:
    """Fallback HTML extractor for blogs without RSS/Atom feeds."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "svg"]):
        tag.decompose()

    posts: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    def _try_add(anchor: Any, container: Any | None = None) -> None:
        if len(posts) >= max_posts:
            return
        href = (anchor.get("href") or "").strip()
        if not href or href.startswith("#"):
            return
        full_url = urljoin(landing_url, href).split("#", 1)[0]
        if full_url in seen_urls or not _is_candidate_post_url(full_url, landing_url):
            return
        title = _clean_anchor_title(anchor)
        if len(title) < 12 or len(title) > 240:
            return

        excerpt = ""
        published = None
        scope = container or anchor.parent
        if scope is not None:
            time_el = scope.find("time")
            if time_el:
                published = _normalize_date(
                    time_el.get("datetime") or time_el.get_text(" ", strip=True)
                )
            paragraphs = [
                _collapse_whitespace(p.get_text(" ", strip=True))
                for p in scope.find_all("p", limit=3)
            ]
            paragraphs = [p for p in paragraphs if p and p != title and len(p) >= 25]
            if paragraphs:
                excerpt = _truncate(" ".join(paragraphs), max_excerpt_chars)

        seen_urls.add(full_url)
        posts.append(
            {
                "title": title,
                "url": full_url,
                "published_at": published,
                "excerpt": excerpt,
                "source": "html",
            }
        )

    # Pass 1: Semantic <article> containers
    for article in soup.find_all("article"):
        anchor = article.find("a", href=True)
        if anchor:
            # Prefer a link inside a heading if available
            for heading in article.find_all(["h1", "h2", "h3", "h4"]):
                h_anchor = heading.find("a", href=True)
                if h_anchor:
                    anchor = h_anchor
                    break
            _try_add(anchor, container=article)
        if len(posts) >= max_posts:
            return posts

    # Pass 2: Headings containing links or anchors containing headings
    for heading in soup.find_all(["h1", "h2", "h3", "h4"]):
        anchor = heading.find("a", href=True)
        if anchor is None and heading.parent and heading.parent.name == "a":
            anchor = heading.parent
        if anchor is not None:
            _try_add(anchor, container=heading.parent)
        if len(posts) >= max_posts:
            return posts

    # Pass 3: Blog-scoped anchors anywhere in main content
    main_area = soup.find("main") or soup.body or soup
    land_prefix = urlparse(landing_url).path.rstrip("/")
    for anchor in main_area.find_all("a", href=True):
        href = (anchor.get("href") or "").strip()
        full_url = urljoin(landing_url, href)
        if land_prefix and land_prefix != "/" and not urlparse(full_url).path.startswith(land_prefix):
            continue
        _try_add(anchor, container=anchor.parent)
        if len(posts) >= max_posts:
            break

    return posts


def extract_article_text(html: str, max_excerpt_chars: int) -> tuple[str, str | None]:
    """Extract clean main text excerpt and optional published date from an article page."""
    soup = BeautifulSoup(html, "html.parser")

    published = None
    for meta_attr, meta_val in (
        ("property", "article:published_time"),
        ("name", "pubdate"),
        ("name", "date"),
        ("name", "DC.date.issued"),
    ):
        tag = soup.find("meta", attrs={meta_attr: meta_val})
        if tag and tag.get("content"):
            published = _normalize_date(tag["content"])
            break
    if not published:
        time_el = soup.find("time")
        if time_el:
            published = _normalize_date(
                time_el.get("datetime") or time_el.get_text(" ", strip=True)
            )

    meta_desc = ""
    for attrs in ({"name": "description"}, {"property": "og:description"}):
        m = soup.find("meta", attrs=attrs)
        if m and m.get("content"):
            meta_desc = _collapse_whitespace(m["content"])
            break

    for noisy in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "svg", "form"]):
        noisy.decompose()

    root = soup.find("article") or soup.find("main") or soup.body or soup
    paragraphs = [
        _collapse_whitespace(p.get_text(" ", strip=True))
        for p in root.find_all("p")
    ]
    paragraphs = [p for p in paragraphs if len(p) >= 40]
    body_text = " ".join(paragraphs)

    chosen = body_text if len(body_text) >= len(meta_desc) else meta_desc
    return _truncate(chosen, max_excerpt_chars), published


async def _enrich_post_excerpt(
    client: httpx.AsyncClient,
    post: dict[str, Any],
    max_excerpt_chars: int,
) -> dict[str, Any]:
    if len(post.get("excerpt", "")) >= 280:
        return post
    try:
        resp = await client.get(post["url"])
        if resp.status_code == 200 and "html" in resp.headers.get("content-type", "").lower():
            excerpt, pub = extract_article_text(resp.text, max_excerpt_chars)
            if len(excerpt) > len(post.get("excerpt", "")):
                post["excerpt"] = excerpt
            if not post.get("published_at") and pub:
                post["published_at"] = pub
    except Exception:
        # Enrichment is best-effort; never drop a discovered article
        pass
    return post


async def crawl_lab(
    client: httpx.AsyncClient,
    lab_name: str,
    lab_url: str,
    max_posts: int,
    max_excerpt_chars: int,
    fetch_article_body: bool,
) -> tuple[LabCrawlStatus, list[dict[str, Any]]]:
    """Crawl a single lab's research blog using RSS/Atom discovery + HTML fallback."""
    clean_name = lab_name.strip()
    clean_url = lab_url.strip()

    try:
        landing_resp = await client.get(clean_url)
    except Exception as exc:
        return (
            LabCrawlStatus(
                lab=clean_name,
                url=clean_url,
                status="error",
                method="none",
                article_count=0,
                error=f"{type(exc).__name__}: {exc}",
            ),
            [],
        )

    if landing_resp.status_code in (401, 403, 429):
        return (
            LabCrawlStatus(
                lab=clean_name,
                url=clean_url,
                status="blocked",
                method="none",
                article_count=0,
                error=f"HTTP {landing_resp.status_code}",
            ),
            [],
        )
    if landing_resp.status_code >= 400:
        return (
            LabCrawlStatus(
                lab=clean_name,
                url=clean_url,
                status="error",
                method="none",
                article_count=0,
                error=f"HTTP {landing_resp.status_code}",
            ),
            [],
        )

    final_url = str(landing_resp.url)
    content_type = landing_resp.headers.get("content-type", "").lower()
    body = landing_resp.text

    # Case 1: The lab URL itself is already an RSS/Atom feed
    if any(tok in content_type for tok in ("xml", "rss", "atom")) or body.lstrip().startswith("<?xml"):
        feed_type, posts = parse_feed_xml(body, final_url, max_posts, max_excerpt_chars)
        if posts:
            if fetch_article_body:
                posts = [
                    await _enrich_post_excerpt(client, p, max_excerpt_chars)
                    for p in posts
                ]
            return (
                LabCrawlStatus(
                    lab=clean_name,
                    url=clean_url,
                    status="ok",
                    method=feed_type,
                    article_count=len(posts),
                    feed_url=final_url,
                ),
                posts,
            )

    # Case 2: Discover declared feeds in HTML, then probe common feed URLs
    declared_feeds = discover_feed_urls(body, final_url)
    probe_feeds = build_probe_feed_urls(final_url)
    feed_candidates: list[str] = []
    seen_feeds: set[str] = set()
    for url in declared_feeds + probe_feeds:
        if url not in seen_feeds:
            seen_feeds.add(url)
            feed_candidates.append(url)

    for feed_url in feed_candidates:
        try:
            feed_resp = await client.get(feed_url)
        except Exception:
            continue
        if feed_resp.status_code != 200:
            continue
        feed_type, posts = parse_feed_xml(
            feed_resp.text, str(feed_resp.url), max_posts, max_excerpt_chars
        )
        if posts:
            if fetch_article_body:
                posts = [
                    await _enrich_post_excerpt(client, p, max_excerpt_chars)
                    for p in posts
                ]
            return (
                LabCrawlStatus(
                    lab=clean_name,
                    url=clean_url,
                    status="ok",
                    method=feed_type,
                    article_count=len(posts),
                    feed_url=str(feed_resp.url),
                ),
                posts,
            )

    # Case 3: Semantic HTML fallback
    posts = extract_html_posts(body, final_url, max_posts, max_excerpt_chars)
    if posts and fetch_article_body:
        posts = [
            await _enrich_post_excerpt(client, p, max_excerpt_chars)
            for p in posts
        ]

    status = "ok" if posts else "empty"
    method = "html" if posts else "none"
    return (
        LabCrawlStatus(
            lab=clean_name,
            url=clean_url,
            status=status,
            method=method,
            article_count=len(posts),
            error=None if posts else "No feed or blog post links detected",
        ),
        posts,
    )


async def crawl_all_labs(
    labs: list[dict[str, str]],
    max_posts_per_lab: int = 5,
    max_excerpt_chars: int = 1200,
    timeout_seconds: float = 15.0,
    fetch_article_body: bool = True,
    concurrency: int = 5,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Crawl all labs concurrently with bounded concurrency and return structured output."""
    semaphore = asyncio.Semaphore(max(1, concurrency))
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=httpx.Timeout(timeout_seconds),
        headers=headers,
        transport=transport,
    ) as client:
        async def _bounded(entry: dict[str, str]) -> tuple[LabCrawlStatus, list[dict[str, Any]]]:
            async with semaphore:
                return await crawl_lab(
                    client=client,
                    lab_name=entry["name"],
                    lab_url=entry["url"],
                    max_posts=max_posts_per_lab,
                    max_excerpt_chars=max_excerpt_chars,
                    fetch_article_body=fetch_article_body,
                )

        results = await asyncio.gather(*(_bounded(item) for item in labs))

    lab_statuses: list[LabCrawlStatus] = []
    articles: list[CrawledArticle] = []
    seen_article_urls: set[str] = set()

    for status, raw_posts in results:
        lab_statuses.append(status)
        for post in raw_posts:
            if post["url"] in seen_article_urls:
                continue
            seen_article_urls.add(post["url"])
            articles.append(
                CrawledArticle(
                    id=f"art-{len(articles) + 1:03d}",
                    lab=status.lab,
                    title=post["title"],
                    url=post["url"],
                    published_at=post.get("published_at"),
                    excerpt=post.get("excerpt", ""),
                    source=post.get("source", status.method),
                )
            )

    stats = {
        "labs_total": len(labs),
        "labs_ok": sum(1 for s in lab_statuses if s.status == "ok"),
        "labs_empty": sum(1 for s in lab_statuses if s.status == "empty"),
        "labs_blocked": sum(1 for s in lab_statuses if s.status == "blocked"),
        "labs_error": sum(1 for s in lab_statuses if s.status == "error"),
        "articles_total": len(articles),
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stats": stats,
        "lab_statuses": [asdict(s) for s in lab_statuses],
        "articles": [asdict(a) for a in articles],
    }


def render_crawl_report(data: dict[str, Any]) -> str:
    """Render a human-readable Markdown audit report for HITL Stage 02 review."""
    stats = data["stats"]
    lines = [
        "# Stage 02 — Research Blog Crawl Report",
        "",
        f"- **Generated at**: `{data['generated_at']}`",
        f"- **Labs processed**: {stats['labs_total']} "
        f"(ok: {stats['labs_ok']}, empty: {stats['labs_empty']}, "
        f"blocked: {stats['labs_blocked']}, error: {stats['labs_error']})",
        f"- **Total articles collected**: {stats['articles_total']}",
        "",
        "## Per-Lab Crawl Status",
        "",
        "| Lab | Status | Method | Posts | Notes |",
        "| --- | --- | --- | ---: | --- |",
    ]

    for row in data["lab_statuses"]:
        note = row.get("error") or (f"feed: `{row['feed_url']}`" if row.get("feed_url") else "—")
        lines.append(
            f"| {row['lab']} | `{row['status']}` | `{row['method']}` | {row['article_count']} | {note} |"
        )

    lines.extend(["", "## Collected Articles", ""])
    if not data["articles"]:
        lines.append("_No articles were collected._")
    else:
        for art in data["articles"]:
            pub = f" ({art['published_at']})" if art.get("published_at") else ""
            lines.append(
                f"- `{art['id']}` **{art['lab']}**: [{art['title']}]({art['url']}){pub}"
            )

    lines.append("")
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Crawl AI research lab blogs from labs.json (ICM Stage 02)."
    )
    parser.add_argument("--input", required=True, help="Path to Stage 01 labs.json")
    parser.add_argument("--output", required=True, help="Path to write articles.json")
    parser.add_argument("--report", required=False, help="Path to write crawl_report.md")
    parser.add_argument("--max-posts-per-lab", type=int, default=5)
    parser.add_argument("--max-excerpt-chars", type=int, default=1200)
    parser.add_argument("--timeout-seconds", type=float, default=15.0)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument(
        "--fetch-article-body",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Fetch individual article pages to enrich short excerpts",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    input_path = Path(args.input)
    output_path = Path(args.output)
    report_path = Path(args.report) if args.report else output_path.parent / "crawl_report.md"

    raw = json.loads(input_path.read_text(encoding="utf-8"))
    labs = raw.get("lab")
    if not isinstance(labs, list) or not labs:
        print(f"Error: {input_path} must contain a non-empty 'lab' list.", file=sys.stderr)
        return 1

    data = asyncio.run(
        crawl_all_labs(
            labs=labs,
            max_posts_per_lab=args.max_posts_per_lab,
            max_excerpt_chars=args.max_excerpt_chars,
            timeout_seconds=args.timeout_seconds,
            fetch_article_body=args.fetch_article_body,
            concurrency=args.concurrency,
        )
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_crawl_report(data), encoding="utf-8")

    stats = data["stats"]
    print(
        f"Crawled {stats['labs_total']} labs -> {stats['articles_total']} articles "
        f"(ok={stats['labs_ok']}, empty={stats['labs_empty']}, "
        f"blocked={stats['labs_blocked']}, error={stats['labs_error']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
