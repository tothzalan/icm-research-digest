"""CLI tests for `icm prompt` and other non-network commands."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from icm_app.cli import app

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def _copy_workspace(dst: Path) -> Path:
    for item in ("WORKSPACE.md", "CONTEXT.md", "labs.json"):
        shutil.copy2(WORKSPACE_ROOT / item, dst / item)
    shutil.copytree(WORKSPACE_ROOT / "_config", dst / "_config")
    shutil.copytree(WORKSPACE_ROOT / "stages", dst / "stages")
    for out_dir in (dst / "stages").glob("*/output"):
        for f in out_dir.iterdir():
            if f.name != ".gitkeep" and f.is_file():
                f.unlink()
    return dst


def test_prompt_stage_01_json_and_param_override(tmp_path: Path) -> None:
    ws = _copy_workspace(tmp_path)
    result = runner.invoke(app, ["prompt", "01", "--n", "4", "--json", "-w", str(ws)])
    assert result.exit_code == 0

    messages = json.loads(result.stdout)
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert "exactly 4" in messages[0]["content"]
    assert '<file layer="L3" path="labs.json">' in messages[1]["content"]


def test_prompt_stage_01_raw_system_only(tmp_path: Path) -> None:
    ws = _copy_workspace(tmp_path)
    result = runner.invoke(app, ["prompt", "01", "--part", "system", "--raw", "-w", str(ws)])
    assert result.exit_code == 0
    assert "Stage 01: Generate AI Research Labs" in result.stdout
    assert "=== USER ===" not in result.stdout


def test_prompt_stage_02_script_notice(tmp_path: Path) -> None:
    ws = _copy_workspace(tmp_path)
    result = runner.invoke(app, ["prompt", "02", "-w", str(ws)])
    assert result.exit_code == 0
    assert "scripts/crawl_blogs.py" in result.stdout
    assert "no LLM prompt" in result.stdout

    json_res = runner.invoke(app, ["prompt", "02", "--json", "-w", str(ws)])
    assert json_res.exit_code == 0
    payload = json.loads(json_res.stdout)
    assert payload["executor"] == "script"
    assert payload["messages"] == []


def test_prompt_stage_03_warns_missing_inputs(tmp_path: Path) -> None:
    ws = _copy_workspace(tmp_path)
    result = runner.invoke(app, ["prompt", "03", "-w", str(ws)])
    assert result.exit_code == 0
    assert "Missing Layer 4 input(s)" in result.stdout


def test_prompt_rejects_raw_and_json_together(tmp_path: Path) -> None:
    ws = _copy_workspace(tmp_path)
    res = runner.invoke(app, ["prompt", "01", "--raw", "--json", "-w", str(ws)])
    assert res.exit_code == 1
