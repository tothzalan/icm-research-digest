"""Tests for ICM stage discovery, YAML frontmatter parsing, and input validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from icm_app.contract import discover_stages, resolve_stage, validate_stage_inputs

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]


def test_discover_four_ordered_stages() -> None:
    stages = discover_stages(WORKSPACE_ROOT)
    assert [s.stage_id for s in stages] == [
        "01_generate_labs",
        "02_crawl_blogs",
        "03_filter_articles",
        "04_generate_digest",
    ]
    assert [s.executor for s in stages] == ["llm", "script", "llm", "llm"]
    assert stages[0].params["n"] == 10
    assert stages[1].script == "scripts/crawl_blogs.py"
    assert stages[2].hitl_gate is True
    assert stages[3].hitl_gate is False


def test_resolve_stage_variants() -> None:
    stages = discover_stages(WORKSPACE_ROOT)
    assert resolve_stage(stages, "1").stage_id == "01_generate_labs"
    assert resolve_stage(stages, "01").stage_id == "01_generate_labs"
    assert resolve_stage(stages, "03_filter_articles").stage_num == "03"
    assert resolve_stage(stages, "04_").stage_id == "04_generate_digest"

    with pytest.raises(ValueError, match="Unknown stage"):
        resolve_stage(stages, "99")


def test_validate_stage_inputs_detects_missing(tmp_path: Path) -> None:
    stages = discover_stages(WORKSPACE_ROOT)
    stage_02 = resolve_stage(stages, "02")

    with pytest.raises(FileNotFoundError, match="stages/01_generate_labs/output/labs.json"):
        validate_stage_inputs(stage_02, tmp_path)

    labs_out = tmp_path / "stages/01_generate_labs/output/labs.json"
    labs_out.parent.mkdir(parents=True, exist_ok=True)
    labs_out.write_text('{"lab": []}', encoding="utf-8")

    resolved = validate_stage_inputs(stage_02, tmp_path)
    assert resolved == [labs_out]
