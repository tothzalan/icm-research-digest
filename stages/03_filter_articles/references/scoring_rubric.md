# Article Scoring Rubric (1–10)

Score each candidate article strictly on its value to a **software developer learning how to build, orchestrate, and evaluate AI agents**:

- **9–10 (Must Read / Deep-Read)**: Directly about AI agents, agent loops, tool use, coding/computer-use agents, context engineering, memory, multi-agent coordination, or agent benchmarks/evals, with clear technical or architectural depth.
- **7–8 (High Value)**: Strongly adjacent engineering topics that directly improve agent systems (e.g., RL for reasoning/tool calling, structured output reliability, long-context retrieval, prompt-injection security for tool-using LLMs).
- **5–6 (Moderate / Skim)**: General LLM engineering, model releases, or inference improvements that have secondary relevance to building agents, or agent announcements with limited architectural detail.
- **1–4 (Skip)**: Marketing/PR announcements, executive news, policy commentary without technical design details, or unrelated research domains (e.g., pure vision aesthetics, biology, hardware PR) with no clear connection to agent development.

## Tie-Breaking & Diversity
- Prefer articles with substantive excerpts/technical detail over vague titles.
- Avoid picking more than 3 articles from the same lab when strong articles from other labs exist.
- Set `recommended_depth` to `"deep-read"` for scores `8–10` and `"skim"` for scores `6–7`.
