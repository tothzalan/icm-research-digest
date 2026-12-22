---
stage: 04_generate_digest
title: Generate Curated Research Digest
executor: llm
output_format: markdown
inputs:
  - stages/03_filter_articles/output/selected_articles.json
references:
  - _config/profile.md
  - stages/04_generate_digest/references/digest_template.md
outputs:
  primary: stages/04_generate_digest/output/digest.md
params: {}
hitl_gate: false
---

# Stage 04: Generate Curated Research Digest

## Objective
Synthesize the selected articles from `stages/03_filter_articles/output/selected_articles.json` into a clear, actionable Markdown research digest tailored to `_config/profile.md`, following the structure in `stages/04_generate_digest/references/digest_template.md`.

## Instructions
1. Use **only** the articles present in `stages/03_filter_articles/output/selected_articles.json`. Preserve exact article titles and clickable Markdown links (`[Title](url)`). Never invent additional articles or unverified claims.
2. Write directly to a software developer actively leveling up on AI agents: emphasize architecture patterns, design trade-offs, failure modes, and what to try in code.
3. Follow the exact section structure defined in `stages/04_generate_digest/references/digest_template.md`.
4. Use today's date (`{{today}}`) in the digest header.
5. Return clean GitHub-flavored Markdown only (do not wrap the entire response in a markdown code fence).
