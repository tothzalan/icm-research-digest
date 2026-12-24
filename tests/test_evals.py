"""Unit tests for the Stage 03 evaluation harness and `icm eval` CLI."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from icm_app.cli import app
from icm_app.config import Settings
from icm_app.evals import run_stage03_eval
from icm_app.llm import LLMResponse

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
cli_runner = CliRunner()


class StubEvalLLM:
    def __init__(self, selected_ids: list[str]) -> None:
        self.model = "deepseek-chat"
        self._selected_ids = selected_ids

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        expect_json: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse:
        selected = [
            {
                "id": art_id,
                "lab": "Test",
                "title": "Title",
                "url": f"https://example.com/{art_id}",
                "published_at": "2026-12-23",
                "score": 9,
                "recommended_depth": "deep-read",
                "agent_concepts": ["evals"],
                "relevance_reason": "Matches profile.",
                "key_takeaways": ["Key point."],
                "excerpt": "Excerpt.",
            }
            for art_id in self._selected_ids
        ]
        payload = {
            "profile_focus": "Software developer learning AI agents",
            "total_evaluated": 4,
            "selected": selected,
            "skipped_summary": "Filtered non-agent posts.",
        }
        return LLMResponse(json.dumps(payload), self.model, 400, 100, 500, cache_hit_tokens=150)


def _copy_ws(dst: Path) -> Path:
    shutil.copy2(WORKSPACE_ROOT / "WORKSPACE.md", dst / "WORKSPACE.md")
    shutil.copytree(WORKSPACE_ROOT / "_config", dst / "_config")
    shutil.copytree(
        WORKSPACE_ROOT / "stages",
        dst / "stages",
        ignore=shutil.ignore_patterns("output"),
    )
    evals_dir = dst / "evals"
    evals_dir.mkdir(parents=True, exist_ok=True)
    (evals_dir / "golden_articles.json").write_text(
        json.dumps(
            {
                "articles": [
                    {
                        "id": "art-001",
                        "lab": "OpenAI",
                        "title": "Opening an OpenAI Office in Canada",
                        "url": "https://example.com/1",
                        "published_at": "2026-12-22",
                        "excerpt": "New office announcement.",
                        "expected_selected": False,
                    },
                    {
                        "id": "art-002",
                        "lab": "Test",
                        "title": "Building Reliable Agent Evals",
                        "url": "https://example.com/2",
                        "published_at": "2026-12-23",
                        "excerpt": "Agent eval harnesses.",
                        "expected_selected": True,
                    },
                    {
                        "id": "art-003",
                        "lab": "Anthropic",
                        "title": "Context Scoping for Coding Agents",
                        "url": "https://example.com/3",
                        "published_at": "2026-12-21",
                        "excerpt": "Context isolation and tool use.",
                        "expected_selected": True,
                    },
                    {
                        "id": "art-004",
                        "lab": "ExampleLab",
                        "title": "Q4 Leadership Changes",
                        "url": "https://example.com/4",
                        "published_at": "2026-12-20",
                        "excerpt": "Executive hires.",
                        "expected_selected": False,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    return dst


def test_stage03_eval_perfect_score_does_not_clobber_live_outputs(tmp_path: Path) -> None:
    ws = _copy_ws(tmp_path)
    live_out = ws / "stages/03_filter_articles/output/selected_articles.json"
    assert not live_out.exists()

    settings = Settings(workspace_root=ws, deepseek_api_key="test-key")
    report = run_stage03_eval(settings, llm_client=StubEvalLLM(["art-002", "art-003"]))

    assert report.all_passed is True
    assert report.accuracy == 1.0
    assert report.precision == 1.0
    assert report.recall == 1.0
    assert report.f1 == 1.0
    assert report.tp == 2 and report.tn == 2 and report.fp == 0 and report.fn == 0
    assert not live_out.exists()


def test_stage03_eval_detects_false_positive_and_false_negative(tmp_path: Path) -> None:
    ws = _copy_ws(tmp_path)
    settings = Settings(workspace_root=ws, deepseek_api_key="test-key")
    # Selects art-001 (FP) and misses art-003 (FN)
    report = run_stage03_eval(settings, llm_client=StubEvalLLM(["art-001", "art-002"]))

    assert report.all_passed is False
    assert report.tp == 1
    assert report.fp == 1
    assert report.tn == 1
    assert report.fn == 1
    assert report.accuracy == 0.5
    assert report.precision == 0.5
    assert report.recall == 0.5


def test_cli_eval_command_with_save_and_exit_code(tmp_path: Path, monkeypatch) -> None:
    ws = _copy_ws(tmp_path)
    report_out = tmp_path / "eval_report.json"

    monkeypatch.setattr(
        "icm_app.runner.DeepSeekClient",
        lambda settings: StubEvalLLM(["art-002", "art-003"]),
    )

    res = cli_runner.invoke(
        app,
        ["eval", "-w", str(ws), "--save", str(report_out)],
    )
    assert res.exit_code == 0
    assert "Accuracy: 100%" in res.stdout
    assert report_out.is_file()
    saved = json.loads(report_out.read_text(encoding="utf-8"))
    assert saved["all_passed"] is True
    assert saved["f1"] == 1.0


def test_stage03_min_score_enforced_deterministically(tmp_path: Path) -> None:
    ws = _copy_ws(tmp_path)
    settings = Settings(workspace_root=ws, deepseek_api_key="test-key")
    # Stub returns score=9 for all selected IDs; with min_score=10 none should pass
    report = run_stage03_eval(
        settings,
        param_overrides={"min_score": 10},
        llm_client=StubEvalLLM(["art-002", "art-003"]),
    )
    assert report.tp == 0
    assert report.fn == 2
    assert report.tn == 2
