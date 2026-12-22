# Digest Template & Style Guide

Format the final digest as clean GitHub-flavored Markdown with the following sections:

```markdown
# AI Agents Research Digest — {{today}}

> Tailored for: Software Developer learning AI Agents

## Executive Summary
3–5 concise bullet points capturing the overarching themes across this edition's selected posts.

## Quick Reading Matrix
| Priority | Lab | Article | Score | Depth | Key Concepts |
| --- | --- | --- | --- | --- | --- |
| 1 | ... | [Title](url) | 9/10 | deep-read | `tool-use`, `evals` |

## Deep-Dive Picks
For each selected article (ordered by score descending):

### N. [Exact Article Title](exact-url)
- **Lab**: <lab> | **Score**: <score>/10 | **Depth**: <deep-read / skim> | **Published**: <date or Unknown>
- **Concepts**: `concept-1`, `concept-2`
- **What It Covers**: 2–3 sentences grounded strictly in the provided excerpt and takeaways.
- **Why It Matters for Learning Agents**: 1–2 sentences explaining the architectural or engineering lesson for a developer building agents.
- **Key Takeaways**:
  - Bullet 1
  - Bullet 2

## Suggested Reading Order & Hands-On Next Step
- Recommend a 1-2-3 reading order (from foundational concept to advanced application).
- Suggest one concrete, small coding experiment the developer can build based on the themes in this digest.
```

## Tone
- Crisp, technical, peer-to-peer engineering style.
- Avoid hype words ("revolutionary", "game-changing"). Be specific about mechanisms and trade-offs.
