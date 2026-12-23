"""Strict ICM Layer 0-4 context loader and token estimator."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from icm_app.contract import StageContract

PLACEHOLDER_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
TOKENIZER_MODEL_ID = "deepseek-ai/DeepSeek-V4.1-Flash"

@dataclass(frozen=True)
class LoadedContextItem:
    layer: str  # "L0" | "L2" | "L3" | "L4"
    rel_path: str
    exists: bool
    estimated_tokens: int


@dataclass(frozen=True)
class StageContextBundle:
    system_prompt: str
    user_prompt: str
    items: list[LoadedContextItem]
    total_estimated_tokens: int
    params: dict[str, Any]


@lru_cache(maxsize=1)
def _get_tokenizer() -> Any | None:
    """Lazy-load the DeepSeek tokenizer, preferring local cache and falling back to None."""
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    os.environ.setdefault("TRANSFORMERS_NO_ADVISORY_WARNINGS", "1")
    try:
        from transformers import AutoTokenizer
        from transformers.utils import logging as hf_logging
    except ImportError:
        return None

    hf_logging.set_verbosity_error()
    for local_only in (True, False):
        try:
            return AutoTokenizer.from_pretrained(
                TOKENIZER_MODEL_ID,
                local_files_only=local_only,
                trust_remote_code=True,
            )
        except Exception:
            continue
    return None


def estimate_tokens(text: str) -> int:
    """Count tokens using the DeepSeek tokenizer, with a ~4 chars/token fallback."""
    if not text:
        return 0
    tok = _get_tokenizer()
    if tok is not None:
        return len(tok.encode(text, add_special_tokens=False))
    return max(1, (len(text) + 3) // 4)


def render_template(text: str, params: dict[str, Any]) -> str:
    """Substitute {{param}} placeholders using merged stage params."""
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in params:
            return str(params[key])
        return match.group(0)

    return PLACEHOLDER_PATTERN.sub(_replace, text)


def compact_articles_payload(raw_text: str, articles_override: list[dict[str, Any]] | None = None) -> str:
    """Strip crawl telemetry from articles.json so Stage 03 gets a lean ICM context."""
    data = json.loads(raw_text) if articles_override is None else {"articles": articles_override}
    articles = data.get("articles") if isinstance(data, dict) else None
    if not isinstance(articles, list):
        return raw_text

    compact_items = [
        {
            "id": item.get("id"),
            "lab": item.get("lab"),
            "title": item.get("title"),
            "url": item.get("url"),
            "published_at": item.get("published_at"),
            "excerpt": item.get("excerpt", ""),
        }
        for item in articles
    ]
    return json.dumps(
        {"articles_count": len(compact_items), "articles": compact_items},
        indent=2,
        ensure_ascii=False,
    )


def build_stage_context(
    contract: StageContract,
    workspace_root: Path,
    param_overrides: dict[str, Any] | None = None,
    allow_missing_inputs: bool = False,
    articles_subset: list[dict[str, Any]] | None = None,
) -> StageContextBundle:
    """Assemble strictly scoped L0/L2/L3/L4 context for a single ICM stage."""
    merged_params: dict[str, Any] = {
        "today": date.today().isoformat(),
        **contract.params,
        **(param_overrides or {}),
    }

    items: list[LoadedContextItem] = []

    # Layer 0: Workspace Identity
    l0_path = workspace_root / "WORKSPACE.md"
    l0_text = l0_path.read_text(encoding="utf-8").strip() if l0_path.is_file() else ""
    items.append(
        LoadedContextItem(
            layer="L0",
            rel_path="WORKSPACE.md",
            exists=l0_path.is_file(),
            estimated_tokens=estimate_tokens(l0_text),
        )
    )

    # Layer 2: Stage Contract Instructions
    l2_rel = str(contract.context_path.relative_to(workspace_root))
    l2_text = render_template(contract.instructions, merged_params)
    items.append(
        LoadedContextItem(
            layer="L2",
            rel_path=l2_rel,
            exists=True,
            estimated_tokens=estimate_tokens(l2_text),
        )
    )

    system_sections = [s for s in (l0_text, l2_text) if s]
    system_prompt = "\n\n---\n\n".join(system_sections)

    user_blocks: list[str] = []

    # Layer 3: Declared Reference Material
    for rel_path in contract.references:
        full_path = workspace_root / rel_path
        if not full_path.is_file():
            raise FileNotFoundError(
                f"Stage '{contract.stage_id}' references missing file: {rel_path}"
            )
        ref_text = render_template(full_path.read_text(encoding="utf-8").strip(), merged_params)
        items.append(
            LoadedContextItem(
                layer="L3",
                rel_path=rel_path,
                exists=True,
                estimated_tokens=estimate_tokens(ref_text),
            )
        )
        user_blocks.append(f'<file layer="L3" path="{rel_path}">\n{ref_text}\n</file>')

    # Layer 4: Declared Working Artifacts (Inputs)
    for rel_path in contract.inputs:
        full_path = workspace_root / rel_path
        if not full_path.is_file():
            if allow_missing_inputs:
                items.append(
                    LoadedContextItem(
                        layer="L4",
                        rel_path=rel_path,
                        exists=False,
                        estimated_tokens=0,
                    )
                )
                continue
            raise FileNotFoundError(
                f"Stage '{contract.stage_id}' requires missing input: {rel_path}"
            )

        raw_input = full_path.read_text(encoding="utf-8").strip()
        if full_path.name == "articles.json":
            input_text = compact_articles_payload(raw_input, articles_override=articles_subset)
        else:
            input_text = raw_input

        items.append(
            LoadedContextItem(
                layer="L4",
                rel_path=rel_path,
                exists=True,
                estimated_tokens=estimate_tokens(input_text),
            )
        )
        user_blocks.append(f'<file layer="L4" path="{rel_path}">\n{input_text}\n</file>')

    user_blocks.append(
        f"Execute stage `{contract.stage_id}` now following the Stage Contract strictly."
    )
    user_prompt = "\n\n".join(user_blocks)

    total_tokens = estimate_tokens(system_prompt) + estimate_tokens(user_prompt)
    return StageContextBundle(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        items=items,
        total_estimated_tokens=total_tokens,
        params=merged_params,
    )
