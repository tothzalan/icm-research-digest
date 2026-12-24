"""End-to-end 4-stage ICM pipeline test with mocked DeepSeek and local fixture script."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from icm_app.config import Settings
from icm_app.contract import discover_stages
from icm_app.llm import LLMResponse
from icm_app.runner import execute_stage

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]


class FakeDeepSeekClient:
    """Deterministic stub implementing LLMClientProtocol for pipeline tests."""

    def __init__(self) -> None:
        self.model = "deepseek-chat"
        self.calls: list[dict[str, str]] = []

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        expect_json: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse:
        self.calls.append({"system": system_prompt, "user": user_prompt})

        if "Stage 01: Generate AI Research Labs" in system_prompt:
            payload = {
                "lab": [
                    {"name": "Anthropic", "url": "https://www.anthropic.com/research"},
                    {"name": "Hugging Face", "url": "https://huggingface.co/blog"},
                ]
            }
            return LLMResponse(
                json.dumps(payload),
                self.model,
                300,
                80,
                380,
                cache_hit_tokens=200,
                cache_miss_tokens=100,
                latency_ms=420.5,
                attempts=1,
                finish_reason="stop",
            )

        if "Stage 03: Filter Articles for Reader Profile" in system_prompt:
            # Include one grounded article and one hallucinated URL to verify grounding drops the fake one
            payload = {
                "profile_focus": "Software developer learning AI agents",
                "total_evaluated": 2,
                "selected": [
                    {
                        "id": "art-001",
                        "lab": "Anthropic",
                        "title": "Building Effective Agents",
                        "url": "https://www.anthropic.com/research/building-effective-agents",
                        "published_at": "2026-03-01",
                        "score": 10,
                        "recommended_depth": "deep-read",
                        "agent_concepts": ["agent-loops", "tool-use"],
                        "relevance_reason": "Core architectural guide to agent workflows.",
                        "key_takeaways": ["Start with simple composable workflows before complex loops."],
                        "excerpt": "Practical agent patterns.",
                    },
                    {
                        "id": "art-999",
                        "lab": "FakeLab",
                        "title": "Hallucinated Post",
                        "url": "https://hallucinated.example/fake",
                        "published_at": None,
                        "score": 9,
                        "recommended_depth": "deep-read",
                        "agent_concepts": ["fake"],
                        "relevance_reason": "Should be filtered out by grounding check.",
                        "key_takeaways": [],
                        "excerpt": "",
                    },
                ],
                "skipped_summary": "Skipped generic corporate press release.",
            }
            return LLMResponse(json.dumps(payload), self.model, 500, 150, 650)

        if "Stage 04: Generate Curated Research Digest" in system_prompt:
            digest = (
                "# AI Agents Research Digest\n\n"
                "## Executive Summary\n"
                "- Practical patterns for composable tool-using agents.\n\n"
                "## Deep-Dive Picks\n"
                "### 1. [Building Effective Agents](https://www.anthropic.com/research/building-effective-agents)\n"
                "- **Lab**: Anthropic | **Score**: 10/10\n"
            )
            return LLMResponse(digest, self.model, 400, 120, 520)

        raise AssertionError("Unexpected stage prompt in FakeDeepSeekClient")


def _prepare_temp_workspace(tmp_path: Path) -> Path:
    for item in ("WORKSPACE.md", "CONTEXT.md", "labs.json"):
        shutil.copy2(WORKSPACE_ROOT / item, tmp_path / item)
    shutil.copytree(WORKSPACE_ROOT / "_config", tmp_path / "_config")
    shutil.copytree(WORKSPACE_ROOT / "stages", tmp_path / "stages")

    # Install a deterministic offline script for Stage 02 so no external network calls occur
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir(exist_ok=True)
    fixture_script = scripts_dir / "crawl_blogs.py"
    fixture_script.write_text(
        """import argparse, json
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument("--input", required=True)
p.add_argument("--output", required=True)
p.add_argument("--report", required=False)
args, _ = p.parse_known_args()
labs = json.loads(Path(args.input).read_text())["lab"]
data = {
    "generated_at": "2026-12-22T00:00:00Z",
    "stats": {"labs_total": len(labs), "labs_ok": len(labs), "labs_empty": 0, "labs_blocked": 0, "labs_error": 0, "articles_total": 2},
    "lab_statuses": [{"lab": l["name"], "url": l["url"], "status": "ok", "method": "rss", "article_count": 1} for l in labs],
    "articles": [
        {
            "id": "art-001",
            "lab": "Anthropic",
            "title": "Building Effective Agents",
            "url": "https://www.anthropic.com/research/building-effective-agents",
            "published_at": "2026-03-01",
            "excerpt": "Practical architectural patterns for tool-using agents and workflows.",
            "source": "rss"
        },
        {
            "id": "art-002",
            "lab": "Hugging Face",
            "title": "Quarterly Office Expansion Announcement",
            "url": "https://huggingface.co/blog/office-expansion",
            "published_at": "2026-03-02",
            "excerpt": "We opened a new office space.",
            "source": "rss"
        }
    ]
}
Path(args.output).write_text(json.dumps(data, indent=2))
if args.report:
    Path(args.report).write_text("# Crawl Report\\n")
print("Crawled 2 labs -> 2 articles.")
""",
        encoding="utf-8",
    )
    return tmp_path


def test_full_four_stage_pipeline_with_grounding(tmp_path: Path) -> None:
    ws = _prepare_temp_workspace(tmp_path)
    settings = Settings(workspace_root=ws, deepseek_api_key="test-key")
    fake_llm = FakeDeepSeekClient()
    stages = discover_stages(ws)

    # Stage 01
    res1 = execute_stage(stages[0], settings, param_overrides={"n": 2}, llm_client=fake_llm)
    labs_out = json.loads(res1.primary_output.read_text(encoding="utf-8"))
    assert len(labs_out["lab"]) == 2
    assert res1.summary_output and res1.summary_output.is_file()
    assert res1.meta_output.is_file()
    assert res1.prompt_output and res1.prompt_output.is_file()
    prompt_text = res1.prompt_output.read_text(encoding="utf-8")
    assert "<!-- SYSTEM PROMPT -->" in prompt_text
    assert "Stage 01: Generate AI Research Labs" in prompt_text
    assert "<!-- USER PROMPT -->" in prompt_text
    assert '<file layer="L3" path="labs.json">' in prompt_text
    meta1 = json.loads(res1.meta_output.read_text(encoding="utf-8"))
    assert meta1["usage"]["cache_hit_tokens"] == 200
    assert meta1["usage"]["cache_miss_tokens"] == 100
    assert meta1["telemetry"]["latency_ms"] >= 0
    assert meta1["telemetry"]["llm_latency_ms"] == 420.5
    assert meta1["telemetry"]["cache_hit_rate"] == round(200 / 300, 4)
    assert meta1["telemetry"]["output_bytes"] > 0
    assert meta1["context_layer_tokens"]["L0"] > 0
    assert meta1["stage_metrics"]["labs_count"] == 2

    # Stage 02 (script executor — 0 LLM calls)
    res2 = execute_stage(stages[1], settings, llm_client=fake_llm)
    assert res2.executor == "script"
    assert res2.usage is None
    assert res2.prompt_output is None
    assert len(fake_llm.calls) == 1
    meta2 = json.loads(res2.meta_output.read_text(encoding="utf-8"))
    assert meta2["telemetry"]["api_calls"] == 0
    assert meta2["telemetry"]["latency_ms"] >= 0
    assert meta2["stage_metrics"]["articles_total"] == 2

    # Stage 03 (verifies hallucinated URL is dropped)
    res3 = execute_stage(stages[2], settings, llm_client=fake_llm)
    selected_out = json.loads(res3.primary_output.read_text(encoding="utf-8"))
    assert len(selected_out["selected"]) == 1
    assert selected_out["selected"][0]["id"] == "art-001"
    assert selected_out["selected"][0]["url"] == "https://www.anthropic.com/research/building-effective-agents"
    assert res3.summary_output and res3.summary_output.is_file()
    assert res3.prompt_output and res3.prompt_output.is_file()

    # Stage 04
    res4 = execute_stage(stages[3], settings, llm_client=fake_llm)
    digest_text = res4.primary_output.read_text(encoding="utf-8")
    assert "# AI Agents Research Digest" in digest_text
    assert "Building Effective Agents" in digest_text
    assert res4.meta_output.is_file()
    assert res4.prompt_output and res4.prompt_output.is_file()
    assert len(fake_llm.calls) == 3
