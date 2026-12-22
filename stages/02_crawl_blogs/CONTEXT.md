---
stage: 02_crawl_blogs
title: Crawl Research Blogs
executor: script
script: scripts/crawl_blogs.py
output_format: json
inputs:
  - stages/01_generate_labs/output/labs.json
references:
  - stages/02_crawl_blogs/references/crawl_rules.md
outputs:
  primary: stages/02_crawl_blogs/output/articles.json
  summary: stages/02_crawl_blogs/output/crawl_report.md
params:
  max_posts_per_lab: 5
  max_excerpt_chars: 1200
  timeout_seconds: 15
  fetch_article_body: true
  concurrency: 5
hitl_gate: true
---

# Stage 02: Crawl Research Blogs

## Objective
Mechanically crawl each research blog listed in `stages/01_generate_labs/output/labs.json` without spending LLM tokens, collecting recent blog posts with titles, canonical URLs, publication dates (when available), and clean text excerpts.

## Execution Model (ICM Mechanical Labor)
This stage delegates to the deterministic local script `scripts/crawl_blogs.py`, which performs:
1. Async HTTP fetching with bounded concurrency (`{{concurrency}}`) and timeout (`{{timeout_seconds}}`s).
2. Automatic RSS 2.0 / Atom feed discovery via `<link rel="alternate">` tags and common feed path probes.
3. Semantic HTML fallback extraction when a blog does not expose a feed.
4. Optional article body excerpt extraction (`{{fetch_article_body}}`, capped at `{{max_excerpt_chars}}` chars).
5. Graceful per-lab error isolation so blocked or slow sites are recorded in `crawl_report.md` without aborting the run.
