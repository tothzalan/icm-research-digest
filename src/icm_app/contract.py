"""ICM Layer 2 stage contract discovery and YAML frontmatter parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

STAGE_DIR_PATTERN = re.compile(r"^(\d{2})_(.+)$")


@dataclass(frozen=True)
class StageContract:
    stage_id: str
    stage_num: str
    title: str
    executor: str  # "llm" | "script"
    output_format: str  # "json" | "markdown"
    inputs: list[str]
    references: list[str]
    primary_output: str
    summary_output: str | None
    script: str | None
    params: dict[str, Any]
    hitl_gate: bool
    instructions: str
    context_path: Path
    stage_dir: Path = field(repr=False)

    @property
    def meta_output(self) -> str:
        output_dir = Path(self.primary_output).parent
        return str(output_dir / "_run_meta.json")

    @property
    def prompt_output(self) -> str:
        output_dir = Path(self.primary_output).parent
        return str(output_dir / "_prompt.md")


def parse_stage_contract(context_path: Path) -> StageContract:
    """Parse a stages/NN_*/CONTEXT.md file with YAML frontmatter."""
    raw = context_path.read_text(encoding="utf-8")
    if not raw.startswith("---\n"):
        raise ValueError(f"Stage contract {context_path} must start with YAML frontmatter '---'.")

    parts = raw.split("\n---\n", 1)
    if len(parts) != 2:
        raise ValueError(f"Stage contract {context_path} is missing closing YAML frontmatter '---'.")

    frontmatter_raw = parts[0][4:]
    instructions = parts[1].strip()
    meta = yaml.safe_load(frontmatter_raw) or {}
    if not isinstance(meta, dict):
        raise ValueError(f"Invalid YAML frontmatter in {context_path}.")

    stage_dir = context_path.parent
    match = STAGE_DIR_PATTERN.match(stage_dir.name)
    stage_num = match.group(1) if match else "00"
    stage_id = str(meta.get("stage") or stage_dir.name)

    executor = str(meta.get("executor") or "llm").strip().lower()
    if executor not in ("llm", "script"):
        raise ValueError(f"Unsupported executor '{executor}' in {context_path}.")

    outputs = meta.get("outputs") or {}
    if not isinstance(outputs, dict) or not outputs.get("primary"):
        raise ValueError(f"Stage contract {context_path} must define 'outputs.primary'.")

    script = meta.get("script")
    if executor == "script" and not script:
        raise ValueError(f"Script stage {context_path} must declare 'script' path.")

    return StageContract(
        stage_id=stage_id,
        stage_num=stage_num,
        title=str(meta.get("title") or stage_id),
        executor=executor,
        output_format=str(meta.get("output_format") or "markdown").strip().lower(),
        inputs=[str(p) for p in (meta.get("inputs") or [])],
        references=[str(p) for p in (meta.get("references") or [])],
        primary_output=str(outputs["primary"]),
        summary_output=str(outputs["summary"]) if outputs.get("summary") else None,
        script=str(script) if script else None,
        params=dict(meta.get("params") or {}),
        hitl_gate=bool(meta.get("hitl_gate", False)),
        instructions=instructions,
        context_path=context_path,
        stage_dir=stage_dir,
    )


def discover_stages(workspace_root: Path) -> list[StageContract]:
    """Discover all numbered stages under stages/ in execution order."""
    stages_root = workspace_root / "stages"
    if not stages_root.is_dir():
        raise FileNotFoundError(f"No stages/ directory found in {workspace_root}.")

    contracts: list[StageContract] = []
    for entry in sorted(stages_root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or not STAGE_DIR_PATTERN.match(entry.name):
            continue
        context_file = entry / "CONTEXT.md"
        if context_file.is_file():
            contracts.append(parse_stage_contract(context_file))

    if not contracts:
        raise FileNotFoundError(f"No numbered stage CONTEXT.md files found under {stages_root}.")
    return contracts


def resolve_stage(stages: list[StageContract], selector: str) -> StageContract:
    """Resolve a stage by number ('1', '01'), full ID ('01_generate_labs'), or prefix."""
    cleaned = selector.strip().lower()
    padded = cleaned.zfill(2) if cleaned.isdigit() else cleaned

    for stage in stages:
        if stage.stage_id.lower() == cleaned or stage.stage_num == padded:
            return stage

    prefix_matches = [s for s in stages if s.stage_id.lower().startswith(cleaned)]
    if len(prefix_matches) == 1:
        return prefix_matches[0]

    available = ", ".join(f"{s.stage_num} ({s.stage_id})" for s in stages)
    raise ValueError(f"Unknown stage '{selector}'. Available stages: {available}")


def validate_stage_inputs(contract: StageContract, workspace_root: Path) -> list[Path]:
    """Ensure all declared Layer 4 input files exist before executing a stage."""
    resolved: list[Path] = []
    missing: list[str] = []
    for rel_path in contract.inputs:
        full_path = workspace_root / rel_path
        if not full_path.is_file():
            missing.append(rel_path)
        else:
            resolved.append(full_path)

    if missing:
        missing_str = ", ".join(missing)
        raise FileNotFoundError(
            f"Stage '{contract.stage_id}' is missing required input file(s): {missing_str}. "
            "Run the upstream stage first or create the input file manually."
        )
    return resolved
