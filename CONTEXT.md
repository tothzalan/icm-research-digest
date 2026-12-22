# Task Routing & Context Load Table (L1)

This workspace implements a 4-stage sequential pipeline. Execution order is encoded by the numbered directories inside `stages/`. Each stage loads **only** the context files declared in its own `CONTEXT.md`.

| Stage | Folder | Executor | Inputs (L4) | References (L3) | Primary Output (L4) | HITL Gate |
| --- | --- | --- | --- | --- | --- | --- |
| 01 | `stages/01_generate_labs` | `llm` (`deepseek-chat`) | *(none)* | `_config/profile.md`, `stages/01_generate_labs/references/labs_schema.md`, `labs.json` | `stages/01_generate_labs/output/labs.json` | Yes |
| 02 | `stages/02_crawl_blogs` | `script` (`scripts/crawl_blogs.py`) | `stages/01_generate_labs/output/labs.json` | `stages/02_crawl_blogs/references/crawl_rules.md` | `stages/02_crawl_blogs/output/articles.json` | Yes |
| 03 | `stages/03_filter_articles` | `llm` (`deepseek-chat`) | `stages/02_crawl_blogs/output/articles.json` | `_config/profile.md`, `stages/03_filter_articles/references/scoring_rubric.md` | `stages/03_filter_articles/output/selected_articles.json` | Yes |
| 04 | `stages/04_generate_digest` | `llm` (`deepseek-chat`) | `stages/03_filter_articles/output/selected_articles.json` | `_config/profile.md`, `stages/04_generate_digest/references/digest_template.md` | `stages/04_generate_digest/output/digest.md` | No (final) |

## How to Modify Behavior
- **Change target reader interests**: Edit `_config/profile.md`.
- **Change selection criteria**: Edit `stages/03_filter_articles/references/scoring_rubric.md`.
- **Change digest format**: Edit `stages/04_generate_digest/references/digest_template.md`.
- **Manually curate labs or selected posts**: Edit the relevant file in `stages/NN_*/output/` during a HITL pause, then continue or resume with `icm run --from-stage <NN>`.
