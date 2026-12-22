---
stage: 01_generate_labs
title: Generate AI Research Labs
executor: llm
output_format: json
inputs: []
references:
  - _config/profile.md
  - stages/01_generate_labs/references/labs_schema.md
  - labs.json
outputs:
  primary: stages/01_generate_labs/output/labs.json
  summary: stages/01_generate_labs/output/labs_summary.md
params:
  n: 10
hitl_gate: true
---

# Stage 01: Generate AI Research Labs

## Objective
Generate a curated list of **exactly {{n}}** AI research labs and their official research or engineering blog URLs, following the exact JSON structure of the reference `labs.json` file.

## Instructions
1. Read `_config/profile.md` to understand the reader's focus (software developer learning about AI agents).
2. Read `stages/01_generate_labs/references/labs_schema.md` and the example `labs.json` to match the exact required JSON schema (`{"lab": [{"name": "...", "url": "..."}]}`).
3. Select **exactly {{n}}** real, active AI research labs (industry labs, open-weight labs, or academic AI labs) known for publishing strong technical research/engineering blog posts relevant to LLM systems, reasoning, tool use, and AI agents.
4. Every `url` MUST be a real, well-known official research or engineering blog landing page (`https://...`) with no trailing whitespace and no invented domains. You may draw from the labs shown in the reference `labs.json` as well as other reputable AI labs/teams (e.g., Anthropic, OpenAI, Google DeepMind, Hugging Face, BAIR, Meta AI, Mistral AI, Qwen, DeepSeek, Microsoft Research, LangChain/engineering labs only if genuine research labs — prefer primary AI research labs).
5. Ensure there are no duplicate lab names or duplicate URLs, and clean any stray leading/trailing whitespace in names.
6. Return **only** valid JSON matching the schema in `labs_schema.md`.
