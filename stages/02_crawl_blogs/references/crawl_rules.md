# Blog Crawl Rules

- **Politeness**: Limit concurrent HTTP requests (`concurrency`, default 5), send an explicit User-Agent header, and respect per-request timeouts (`timeout_seconds`, default 15s).
- **Discovery Order**:
  1. Inspect `<link rel="alternate">` elements for RSS/Atom feeds.
  2. Probe common feed endpoints (`/rss.xml`, `/feed.xml`, `/feed`, `/atom.xml`, `/index.xml`) relative to the blog URL and site origin.
  3. Fall back to HTML post extraction (`<article>`, heading links, blog-scoped links) while skipping navigation, social, tag, and legal links.
- **Per-Lab Cap**: Collect at most `max_posts_per_lab` (default 5) unique posts per lab.
- **Error Resilience**: Never crash the entire pipeline if a single lab returns 403/404/429/5xx or times out. Record the failure reason in `lab_statuses` and `crawl_report.md`.
- **Excerpt Hygiene**: Strip scripts, styles, navigation, and boilerplate; collapse whitespace; cap excerpt length to `max_excerpt_chars`.
