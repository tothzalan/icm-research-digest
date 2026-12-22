---
stage: 03_filter_articles
title: Filter Articles for Reader Profile
executor: llm
output_format: json
inputs:
  - stages/02_crawl_blogs/output/articles.json
references:
  - _config/profile.md
  - stages/03_filter_articles/references/scoring_rubric.md
outputs:
  primary: stages/03_filter_articles/output/selected_articles.json
  summary: stages/03_filter_articles/output/selection_report.md
params:
  max_selected: 8
  min_score: 6
hitl_gate: true
---

# Stage 03: Filter Articles for Reader Profile

## Objective
Evaluate the crawled research blog articles in `stages/02_crawl_blogs/output/articles.json` against `_config/profile.md` and `stages/03_filter_articles/references/scoring_rubric.md`, selecting the most valuable posts for a software developer learning about AI agents.

## Instructions
1. Review `_config/profile.md` and `stages/03_filter_articles/references/scoring_rubric.md`.
2. Inspect every candidate article provided in the input JSON.
3. Score each genuinely relevant article from `1` to `10` based on its engineering depth and learning value for AI agents.
4. Select up to **{{max_selected}}** articles scoring at least **{{min_score}}**, ordered from highest score to lowest. If fewer than {{max_selected}} articles meet `min_score`, select only those that genuinely qualify (or the top 3 closest technical articles if the crawl set is very small, clearly noting why in `relevance_reason`).
5. **Strict Grounding Rule**: Every selected article MUST copy the exact `id`, `lab`, `title`, `url`, and `published_at` verbatim from the input `articles.json`. NEVER invent, alter, or guess URLs or titles.
6. Return **only** a single valid JSON object matching this exact schema:

```json
{
  "profile_focus": "Software developer learning AI agents",
  "total_evaluated": 25,
  "selected": [
    {
      "id": "art-001",
      "lab": "Anthropic",
      "title": "Exact article title from input",
      "url": "https://exact-url-from-input",
      "published_at": "2026-01-15 or null",
      "score": 9,
      "recommended_depth": "deep-read",
      "agent_concepts": ["tool-use", "context-engineering", "evals"],
      "relevance_reason": "Concise 1-2 sentence explanation tied to the reader profile.",
      "key_takeaways": [
        "Concrete technical point 1 grounded in the excerpt",
        "Concrete technical point 2 grounded in the excerpt"
      ],
      "excerpt": "Brief clean summary or excerpt grounded in the input"
    }
  ],
  "skipped_summary": "1-2 sentences summarizing what kinds of posts were filtered out."
}
```
