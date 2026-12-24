# ICM AI Research Digest

An **Interpretable Context Methodology (ICM)** application powered by **DeepSeek (`deepseek-chat`)** that discovers AI research labs, crawls their research blogs, filters articles for a developer learning about AI agents, and produces a curated Markdown digest.

## Why ICM?

Instead of hiding prompts and orchestration inside heavy agent frameworks, the filesystem **is** the architecture:

| Layer | Path | Role |
| --- | --- | --- |
| **L0 — Identity** | `WORKSPACE.md` | Scope and non-negotiable rules |
| **L1 — Routing** | `CONTEXT.md` | Stage load table and execution order |
| **L2 — Stage Contracts** | `stages/NN_*/CONTEXT.md` | Self-contained stage prompt, declared inputs, references, outputs, and HITL gate |
| **L3 — References** | `_config/`, `stages/NN_*/references/`, `labs.json` | Stable rules, reader profile, schemas, rubrics, templates |
| **L4 — Working Artifacts** | `stages/NN_*/output/` | Auditable intermediate JSON + Markdown reports and run metadata |

Editing any `CONTEXT.md` or `_config/profile.md` changes pipeline behavior immediately with zero Python changes.

## Setup

```bash
# 1. Install dependencies
uv sync --extra dev

# 2. Configure DeepSeek API key
cp .env.example .env
# Edit .env and set DEEPSEEK_API_KEY=...
```

## CLI Usage

```bash
# List discovered stages from stages/ and their artifact status
uv run icm list

# Inspect exact L0-L4 files and estimated token budget for a stage (no API calls)
uv run icm inspect 01
uv run icm inspect 03

# Preview the exact rendered system/user prompt for an LLM stage
uv run icm prompt 01 --n 5
uv run icm prompt 03 --part system --raw
uv run icm prompt 01 --json

# Run interactively with Human-in-the-Loop (HITL) review gates between stages
uv run icm run --n 8

# Run all 4 stages end-to-end without pausing
uv run icm run --auto --n 8

# Run a single stage (e.g., re-run filtering after editing _config/profile.md)
uv run icm run --stage 03

# Resume from a specific stage (e.g., after editing stages/01_generate_labs/output/labs.json)
uv run icm run --from-stage 02

# Check stage completion timestamps and token usage
uv run icm status

# Evaluate Stage 03 filtering against evals/golden_articles.json (isolated, won't overwrite live outputs)
uv run icm eval
uv run icm eval --min-score 7 --save evals/results/latest.json

# Clean generated Layer 4 stage outputs
uv run icm clean
```

## Development & Tests

```bash
# Unit & integration tests (offline/mocked)
uv run pytest -v

# Live Stage 03 relevance eval against DeepSeek
uv run icm eval
```
