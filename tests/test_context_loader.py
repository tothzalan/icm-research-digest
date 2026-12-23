"""Tests for strict ICM Layer 0-4 context scoping and prompt compaction."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from icm_app import context_loader
from icm_app.context_loader import build_stage_context, estimate_tokens
from icm_app.contract import discover_stages, resolve_stage

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]


def _copy_workspace_skeleton(dst: Path) -> Path:
    for item in ("WORKSPACE.md", "CONTEXT.md", "labs.json"):
        shutil.copy2(WORKSPACE_ROOT / item, dst / item)
    shutil.copytree(WORKSPACE_ROOT / "_config", dst / "_config")
    shutil.copytree(
        WORKSPACE_ROOT / "stages",
        dst / "stages",
        ignore=shutil.ignore_patterns("*.json", "*.md") if False else None,
    )
    # Remove any generated output artifacts in copied stages
    for out_dir in (dst / "stages").glob("*/output"):
        for f in out_dir.iterdir():
            if f.name != ".gitkeep" and f.is_file():
                f.unlink()
    return dst


def test_stage_01_context_scoping_and_param_override(tmp_path: Path) -> None:
    ws = _copy_workspace_skeleton(tmp_path)
    stages = discover_stages(ws)
    stage_01 = resolve_stage(stages, "01")

    bundle = build_stage_context(stage_01, ws, param_overrides={"n": 6})
    loaded_paths = [item.rel_path for item in bundle.items]

    assert "WORKSPACE.md" in loaded_paths
    assert "stages/01_generate_labs/CONTEXT.md" in loaded_paths
    assert "_config/profile.md" in loaded_paths
    assert "labs.json" in loaded_paths
    # Strict ICM isolation: Stage 03 rubric and Stage 04 template must NOT be loaded
    assert "stages/03_filter_articles/references/scoring_rubric.md" not in loaded_paths
    assert "stages/04_generate_digest/references/digest_template.md" not in loaded_paths
    assert "exactly 6" in bundle.system_prompt
    assert bundle.total_estimated_tokens > 0


def test_stage_03_compacts_articles_json(tmp_path: Path) -> None:
    ws = _copy_workspace_skeleton(tmp_path)
    articles_file = ws / "stages/02_crawl_blogs/output/articles.json"
    articles_file.parent.mkdir(parents=True, exist_ok=True)
    articles_file.write_text(
        json.dumps(
            {
                "generated_at": "2026-12-22T00:00:00Z",
                "stats": {"labs_total": 1, "articles_total": 1},
                "lab_statuses": [{"lab": "Anthropic", "error": "SECRET_TELEMETRY_MARKER"}],
                "articles": [
                    {
                        "id": "art-001",
                        "lab": "Anthropic",
                        "title": "Building Effective Agents",
                        "url": "https://www.anthropic.com/research/building-effective-agents",
                        "published_at": "2026-03-01",
                        "excerpt": "Patterns for tool-using agents.",
                        "source": "rss",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    stages = discover_stages(ws)
    stage_03 = resolve_stage(stages, "03")
    bundle = build_stage_context(stage_03, ws)

    assert "Building Effective Agents" in bundle.user_prompt
    # Crawl telemetry should be stripped to keep context lean
    assert "SECRET_TELEMETRY_MARKER" not in bundle.user_prompt
    # Root labs.json should NOT be loaded into Stage 03
    assert all(item.rel_path != "labs.json" for item in bundle.items)


def test_estimate_tokens_empty_and_offline_fallback(monkeypatch) -> None:
    assert estimate_tokens("") == 0

    monkeypatch.setattr(context_loader, "_get_tokenizer", lambda: None)
    assert estimate_tokens("abcd" * 5) == 5
