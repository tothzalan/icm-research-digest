"""Unit tests for Stage 02 deterministic blog crawler (mocked HTTP via respx)."""

from __future__ import annotations

import asyncio

import httpx
import respx

from scripts.crawl_blogs import crawl_all_labs, render_crawl_report

RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Alpha Lab Blog</title>
    <item>
      <title>Designing Reliable Tool-Using Agents</title>
      <link>https://alpha.example/blog/reliable-agents</link>
      <pubDate>Tue, 10 Nov 2026 12:00:00 GMT</pubDate>
      <description>&lt;p&gt;We analyze agent planning loops, structured tool schemas, and deterministic sandboxing for production coding agents across long-horizon benchmarks and real-world software engineering workflows.&lt;/p&gt; Detailed engineering lessons on retry policies, context window scoping, evaluation harnesses, and automated failure recovery in multi-step agent architectures.</description>
    </item>
  </channel>
</rss>
"""

ATOM_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Beta Lab Research</title>
  <entry>
    <title>Memory Compression for Multi-Agent Workflows</title>
    <link rel="alternate" href="https://beta.example/blog/memory-compression" />
    <published>2026-11-15T09:00:00Z</published>
    <summary>How hierarchical working memory and file-backed context layers reduce token cost while improving tool accuracy in multi-agent systems across complex software engineering tasks and multi-turn planning scenarios with human-in-the-loop verification gates.</summary>
  </entry>
</feed>
"""

HTML_BLOG_INDEX = """<!doctype html>
<html>
  <head><title>Gamma Research Blog</title></head>
  <body>
    <nav><a href="/about">About Us</a><a href="/careers">Careers</a></nav>
    <main>
      <article>
        <h2><a href="/blog/agent-eval-harness">Evaluating Autonomous Coding Agents at Scale</a></h2>
        <time datetime="2026-12-01">Dec 1, 2026</time>
        <p>Short teaser.</p>
      </article>
    </main>
  </body>
</html>
"""

HTML_ARTICLE_PAGE = """<!doctype html>
<html>
  <head>
    <title>Evaluating Autonomous Coding Agents at Scale</title>
    <meta property="article:published_time" content="2026-12-01T10:00:00Z" />
  </head>
  <body>
    <article>
      <p>Autonomous coding agents require reproducible evaluation harnesses that isolate side effects, verify patch correctness against unit tests, and measure token efficiency across multi-turn debugging loops.</p>
      <p>In this post we share our open evaluation methodology, failure taxonomy, and practical recommendations for engineering teams building agentic developer tools.</p>
    </article>
  </body>
</html>
"""


def test_crawler_rss_atom_html_and_error_resilience() -> None:
    labs = [
        {"name": "Alpha Lab", "url": "https://alpha.example/blog/"},
        {"name": "Beta Lab", "url": "https://beta.example/blog/"},
        {"name": "Gamma Lab", "url": "https://gamma.example/blog/"},
        {"name": "Blocked Lab", "url": "https://blocked.example/blog/"},
        {"name": "Timeout Lab", "url": "https://timeout.example/blog/"},
    ]

    with respx.mock(assert_all_called=False) as mock:
        # Alpha: RSS declared via <link rel="alternate">
        mock.get("https://alpha.example/blog/").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text='<html><head><link rel="alternate" type="application/rss+xml" href="/blog/rss.xml"></head></html>',
            )
        )
        mock.get("https://alpha.example/blog/rss.xml").mock(
            return_value=httpx.Response(200, headers={"content-type": "application/rss+xml"}, text=RSS_XML)
        )

        # Beta: No <link> tag, discovered via probe /blog/atom.xml
        mock.get("https://beta.example/blog/").mock(
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text="<html><body>Beta</body></html>")
        )
        mock.get("https://beta.example/blog/atom.xml").mock(
            return_value=httpx.Response(200, headers={"content-type": "application/atom+xml"}, text=ATOM_XML)
        )
        # All other probed paths on beta return 404
        mock.route(host="beta.example").mock(return_value=httpx.Response(404))

        # Gamma: No feed, falls back to HTML + enriches article body
        mock.get("https://gamma.example/blog/").mock(
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=HTML_BLOG_INDEX)
        )
        mock.get("https://gamma.example/blog/agent-eval-harness").mock(
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=HTML_ARTICLE_PAGE)
        )
        mock.route(host="gamma.example").mock(return_value=httpx.Response(404))

        # Blocked: HTTP 403
        mock.get("https://blocked.example/blog/").mock(return_value=httpx.Response(403))

        # Timeout: network exception
        mock.get("https://timeout.example/blog/").mock(side_effect=httpx.ConnectTimeout("timed out"))

        data = asyncio.run(
            crawl_all_labs(
                labs=labs,
                max_posts_per_lab=5,
                max_excerpt_chars=600,
                timeout_seconds=5.0,
                fetch_article_body=True,
                concurrency=3,
            )
        )

    assert data["stats"]["labs_total"] == 5
    assert data["stats"]["labs_ok"] == 3
    assert data["stats"]["labs_blocked"] == 1
    assert data["stats"]["labs_error"] == 1
    assert data["stats"]["articles_total"] == 3

    by_lab = {a["lab"]: a for a in data["articles"]}
    assert by_lab["Alpha Lab"]["source"] == "rss"
    assert by_lab["Alpha Lab"]["published_at"] == "2026-11-10"
    assert by_lab["Beta Lab"]["source"] == "atom"
    assert by_lab["Beta Lab"]["published_at"] == "2026-11-15"
    assert by_lab["Gamma Lab"]["source"] == "html"
    assert "reproducible evaluation harnesses" in by_lab["Gamma Lab"]["excerpt"]

    report = render_crawl_report(data)
    assert "Alpha Lab" in report
    assert "`blocked`" in report
    assert "Evaluating Autonomous Coding Agents at Scale" in report
