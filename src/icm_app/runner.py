"""Stage executor and pipeline orchestrator for ICM contracts."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from icm_app.config import Settings
from icm_app.context_loader import build_stage_context
from icm_app.contract import StageContract, validate_stage_inputs
from icm_app.llm import DeepSeekClient, LLMResponse

FILTER_BATCH_SIZE = 30


class LLMClientProtocol(Protocol):
    model: str

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        expect_json: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse: ...


@dataclass(frozen=True)
class StageRunResult:
    stage_id: str
    title: str
    executor: str
    primary_output: Path
    summary_output: Path | None
    meta_output: Path
    loaded_files: list[str]
    estimated_tokens: int
    usage: dict[str, int] | None
    summary_line: str
    prompt_output: Path | None = None


def _validate_and_normalize_labs(payload: dict[str, Any]) -> dict[str, Any]:
    labs = payload.get("lab")
    if not isinstance(labs, list) or not labs:
        raise ValueError("Stage 01 output must contain a non-empty 'lab' array.")

    normalized: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for idx, item in enumerate(labs, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Lab entry #{idx} must be an object with 'name' and 'url'.")
        name = str(item.get("name") or "").strip()
        url = str(item.get("url") or "").strip()
        if not name or not url.startswith(("http://", "https://")):
            raise ValueError(f"Lab entry #{idx} has invalid name or URL: {item}")
        url_key = url.rstrip("/").lower()
        if url_key in seen_urls:
            continue
        seen_urls.add(url_key)
        normalized.append({"name": name, "url": url})

    if not normalized:
        raise ValueError("Stage 01 produced no valid labs after validation.")
    return {"lab": normalized}


def _render_labs_summary(labs_data: dict[str, Any]) -> str:
    labs = labs_data["lab"]
    lines = [
        "# Stage 01 — Generated AI Research Labs",
        "",
        f"Total labs: **{len(labs)}**",
        "",
        "| # | Lab | Research Blog URL |",
        "| ---: | --- | --- |",
    ]
    for idx, lab in enumerate(labs, start=1):
        lines.append(f"| {idx} | {lab['name']} | [{lab['url']}]({lab['url']}) |")
    lines.append("")
    return "\n".join(lines)


def _ground_selected_articles(
    selected_raw: list[dict[str, Any]],
    crawled_articles: list[dict[str, Any]],
    max_selected: int,
) -> list[dict[str, Any]]:
    """Ground Stage 03 selections against Stage 02 crawled articles to eliminate hallucinated URLs."""
    by_id = {str(a.get("id")): a for a in crawled_articles if a.get("id")}
    by_url = {str(a.get("url", "")).rstrip("/"): a for a in crawled_articles if a.get("url")}

    grounded: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for item in selected_raw:
        if not isinstance(item, dict):
            continue
        source = by_id.get(str(item.get("id"))) or by_url.get(str(item.get("url", "")).rstrip("/"))
        if not source:
            continue
        url_key = source["url"].rstrip("/")
        if url_key in seen_urls:
            continue
        seen_urls.add(url_key)

        try:
            score = int(round(float(item.get("score", 6))))
        except (TypeError, ValueError):
            score = 6
        score = max(1, min(10, score))

        depth = str(item.get("recommended_depth") or ("deep-read" if score >= 8 else "skim")).lower()
        if depth not in ("deep-read", "skim"):
            depth = "deep-read" if score >= 8 else "skim"

        concepts = item.get("agent_concepts")
        if not isinstance(concepts, list):
            concepts = []
        concepts = [str(c).strip() for c in concepts if str(c).strip()]

        takeaways = item.get("key_takeaways")
        if not isinstance(takeaways, list):
            takeaways = []
        takeaways = [str(t).strip() for t in takeaways if str(t).strip()]

        grounded.append(
            {
                "id": source["id"],
                "lab": source["lab"],
                "title": source["title"],
                "url": source["url"],
                "published_at": source.get("published_at"),
                "score": score,
                "recommended_depth": depth,
                "agent_concepts": concepts,
                "relevance_reason": str(item.get("relevance_reason") or "").strip(),
                "key_takeaways": takeaways,
                "excerpt": str(item.get("excerpt") or source.get("excerpt") or "").strip(),
            }
        )

    grounded.sort(key=lambda x: x["score"], reverse=True)
    return grounded[:max_selected]


def _render_selection_report(data: dict[str, Any]) -> str:
    selected = data.get("selected") or []
    lines = [
        "# Stage 03 — Selected Articles Report",
        "",
        f"- **Profile Focus**: {data.get('profile_focus', 'Software developer learning AI agents')}",
        f"- **Evaluated**: {data.get('total_evaluated', 0)} articles",
        f"- **Selected**: {len(selected)} articles",
        "",
        "| Rank | Score | Depth | Lab | Article | Concepts |",
        "| ---: | ---: | --- | --- | --- | --- |",
    ]
    for idx, art in enumerate(selected, start=1):
        concepts = ", ".join(f"`{c}`" for c in art.get("agent_concepts", [])[:4]) or "—"
        lines.append(
            f"| {idx} | {art['score']}/10 | `{art['recommended_depth']}` | {art['lab']} | "
            f"[{art['title']}]({art['url']}) | {concepts} |"
        )
    if data.get("skipped_summary"):
        lines.extend(["", f"**Filtered out**: {data['skipped_summary']}"])
    lines.append("")
    return "\n".join(lines)


def _write_run_meta(
    meta_path: Path,
    contract: StageContract,
    params: dict[str, Any],
    loaded_files: list[str],
    estimated_tokens: int,
    model: str | None,
    usage: dict[str, int] | None,
) -> None:
    meta = {
        "stage_id": contract.stage_id,
        "title": contract.title,
        "executor": contract.executor,
        "model": model,
        "ran_at": datetime.now(timezone.utc).isoformat(),
        "params": params,
        "loaded_context_files": loaded_files,
        "estimated_prompt_tokens": estimated_tokens,
        "usage": usage,
        "primary_output": contract.primary_output,
        "summary_output": contract.summary_output,
    }
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_prompt(
    prompt_path: Path,
    system_prompt: str,
    user_prompts: str | list[str],
) -> None:
    """Save the rendered system and user prompt(s) to Layer 4 output for auditability."""
    if isinstance(user_prompts, str):
        user_section = user_prompts.strip()
    elif len(user_prompts) == 1:
        user_section = user_prompts[0].strip()
    else:
        sections = [
            f"<!-- Batch {idx}/{len(user_prompts)} -->\n{prompt.strip()}"
            for idx, prompt in enumerate(user_prompts, start=1)
        ]
        user_section = "\n\n---\n\n".join(sections)

    content = (
        "<!-- SYSTEM PROMPT -->\n"
        f"{system_prompt.strip()}\n\n"
        "<!-- USER PROMPT -->\n"
        f"{user_section}\n"
    )
    prompt_path.parent.mkdir(parents=True, exist_ok=True)
    prompt_path.write_text(content, encoding="utf-8")


def _execute_script_stage(
    contract: StageContract,
    settings: Settings,
    param_overrides: dict[str, Any] | None = None,
) -> StageRunResult:
    root = settings.workspace_root
    validate_stage_inputs(contract, root)

    merged_params = {**contract.params, **(param_overrides or {})}
    script_path = root / str(contract.script)
    if not script_path.is_file():
        raise FileNotFoundError(f"Declared stage script not found: {script_path}")

    primary_path = root / contract.primary_output
    summary_path = (root / contract.summary_output) if contract.summary_output else None
    meta_path = root / contract.meta_output
    prompt_path = root / contract.prompt_output
    primary_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        str(script_path),
        "--input",
        str(root / contract.inputs[0]),
        "--output",
        str(primary_path),
    ]
    if summary_path:
        cmd.extend(["--report", str(summary_path)])

    if "max_posts_per_lab" in merged_params:
        cmd.extend(["--max-posts-per-lab", str(merged_params["max_posts_per_lab"])])
    if "max_excerpt_chars" in merged_params:
        cmd.extend(["--max-excerpt-chars", str(merged_params["max_excerpt_chars"])])
    if "timeout_seconds" in merged_params:
        cmd.extend(["--timeout-seconds", str(merged_params["timeout_seconds"])])
    if "concurrency" in merged_params:
        cmd.extend(["--concurrency", str(merged_params["concurrency"])])
    if "fetch_article_body" in merged_params:
        cmd.append(
            "--fetch-article-body"
            if bool(merged_params["fetch_article_body"])
            else "--no-fetch-article-body"
        )

    completed = subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        err_msg = (completed.stderr or completed.stdout).strip()
        raise RuntimeError(f"Stage '{contract.stage_id}' script failed: {err_msg}")

    summary_line = (completed.stdout or "").strip().splitlines()[-1] if completed.stdout.strip() else "Script completed."
    loaded_files = [
        str(contract.context_path.relative_to(root)),
        *contract.references,
        *contract.inputs,
    ]
    _write_run_meta(
        meta_path=meta_path,
        contract=contract,
        params=merged_params,
        loaded_files=loaded_files,
        estimated_tokens=0,
        model=None,
        usage=None,
    )

    return StageRunResult(
        stage_id=contract.stage_id,
        title=contract.title,
        executor="script",
        primary_output=primary_path,
        summary_output=summary_path,
        meta_output=meta_path,
        loaded_files=loaded_files,
        estimated_tokens=0,
        usage=None,
        summary_line=summary_line,
    )


def _execute_filter_stage_batched(
    contract: StageContract,
    settings: Settings,
    llm_client: LLMClientProtocol,
    param_overrides: dict[str, Any] | None = None,
) -> StageRunResult:
    root = settings.workspace_root
    articles_path = root / contract.inputs[0]
    crawled_data = json.loads(articles_path.read_text(encoding="utf-8"))
    all_articles = crawled_data.get("articles") or []
    if not all_articles:
        raise RuntimeError(
            f"No crawled articles found in {articles_path}. "
            "Check crawl_report.md or adjust Stage 01 labs before running Stage 03."
        )

    merged_params = {**contract.params, **(param_overrides or {})}
    max_selected = int(merged_params.get("max_selected", 8))

    batches = [
        all_articles[i : i + FILTER_BATCH_SIZE]
        for i in range(0, len(all_articles), FILTER_BATCH_SIZE)
    ]

    combined_selected: list[dict[str, Any]] = []
    skipped_notes: list[str] = []
    profile_focus = "Software developer learning AI agents"
    total_prompt = 0
    total_completion = 0
    total_tokens = 0
    estimated_tokens = 0
    loaded_files: list[str] = []
    system_prompt = ""
    user_prompts: list[str] = []
    model_used = llm_client.model

    for batch in batches:
        bundle = build_stage_context(
            contract=contract,
            workspace_root=root,
            param_overrides=param_overrides,
            articles_subset=batch,
        )
        loaded_files = [item.rel_path for item in bundle.items if item.exists]
        estimated_tokens += bundle.total_estimated_tokens
        system_prompt = bundle.system_prompt
        user_prompts.append(bundle.user_prompt)

        resp = llm_client.complete(
            system_prompt=bundle.system_prompt,
            user_prompt=bundle.user_prompt,
            expect_json=True,
        )
        model_used = resp.model
        total_prompt += resp.prompt_tokens
        total_completion += resp.completion_tokens
        total_tokens += resp.total_tokens

        parsed = json.loads(resp.content)
        if parsed.get("profile_focus"):
            profile_focus = str(parsed["profile_focus"])
        if parsed.get("skipped_summary"):
            skipped_notes.append(str(parsed["skipped_summary"]))
        combined_selected.extend(parsed.get("selected") or [])

    grounded = _ground_selected_articles(combined_selected, all_articles, max_selected=max_selected)
    output_payload = {
        "profile_focus": profile_focus,
        "total_evaluated": len(all_articles),
        "selected": grounded,
        "skipped_summary": " ".join(skipped_notes).strip(),
    }

    primary_path = root / contract.primary_output
    summary_path = (root / contract.summary_output) if contract.summary_output else None
    meta_path = root / contract.meta_output
    prompt_path = root / contract.prompt_output
    primary_path.parent.mkdir(parents=True, exist_ok=True)

    primary_path.write_text(
        json.dumps(output_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    if summary_path:
        summary_path.write_text(_render_selection_report(output_payload), encoding="utf-8")

    usage = {
        "prompt_tokens": total_prompt,
        "completion_tokens": total_completion,
        "total_tokens": total_tokens,
    }
    _write_prompt(prompt_path, system_prompt, user_prompts)
    _write_run_meta(
        meta_path=meta_path,
        contract=contract,
        params=merged_params,
        loaded_files=loaded_files,
        estimated_tokens=estimated_tokens,
        model=model_used,
        usage=usage,
    )

    return StageRunResult(
        stage_id=contract.stage_id,
        title=contract.title,
        executor="llm",
        primary_output=primary_path,
        summary_output=summary_path,
        meta_output=meta_path,
        prompt_output=prompt_path,
        loaded_files=loaded_files,
        estimated_tokens=estimated_tokens,
        usage=usage,
        summary_line=(
            f"Evaluated {len(all_articles)} articles -> selected {len(grounded)} "
            f"(batches={len(batches)})."
        ),
    )


def execute_stage(
    contract: StageContract,
    settings: Settings,
    param_overrides: dict[str, Any] | None = None,
    llm_client: LLMClientProtocol | None = None,
) -> StageRunResult:
    """Execute a single ICM stage contract (either local script or DeepSeek LLM)."""
    root = settings.workspace_root
    validate_stage_inputs(contract, root)

    if contract.executor == "script":
        return _execute_script_stage(contract, settings, param_overrides=param_overrides)

    client = llm_client or DeepSeekClient(settings)

    # Specialized grounding + batching for Stage 03 filter stage (detected by input filename)
    if any(Path(p).name == "articles.json" for p in contract.inputs) and contract.output_format == "json":
        return _execute_filter_stage_batched(contract, settings, client, param_overrides=param_overrides)

    bundle = build_stage_context(
        contract=contract,
        workspace_root=root,
        param_overrides=param_overrides,
    )
    expect_json = contract.output_format == "json"
    resp = client.complete(
        system_prompt=bundle.system_prompt,
        user_prompt=bundle.user_prompt,
        expect_json=expect_json,
    )

    primary_path = root / contract.primary_output
    summary_path = (root / contract.summary_output) if contract.summary_output else None
    meta_path = root / contract.meta_output
    prompt_path = root / contract.prompt_output
    primary_path.parent.mkdir(parents=True, exist_ok=True)

    summary_line = f"Wrote {contract.primary_output}."
    if expect_json:
        parsed = json.loads(resp.content)
        if primary_path.name == "labs.json":
            parsed = _validate_and_normalize_labs(parsed)
            summary_line = f"Generated {len(parsed['lab'])} AI research labs."
            if summary_path:
                summary_path.write_text(_render_labs_summary(parsed), encoding="utf-8")
        primary_path.write_text(
            json.dumps(parsed, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    else:
        primary_path.write_text(resp.content.strip() + "\n", encoding="utf-8")
        line_count = len(resp.content.strip().splitlines())
        summary_line = f"Generated Markdown artifact ({line_count} lines)."

    loaded_files = [item.rel_path for item in bundle.items if item.exists]
    _write_prompt(prompt_path, bundle.system_prompt, bundle.user_prompt)
    _write_run_meta(
        meta_path=meta_path,
        contract=contract,
        params=bundle.params,
        loaded_files=loaded_files,
        estimated_tokens=bundle.total_estimated_tokens,
        model=resp.model,
        usage=resp.usage_dict(),
    )

    return StageRunResult(
        stage_id=contract.stage_id,
        title=contract.title,
        executor="llm",
        primary_output=primary_path,
        summary_output=summary_path,
        meta_output=meta_path,
        prompt_output=prompt_path,
        loaded_files=loaded_files,
        estimated_tokens=bundle.total_estimated_tokens,
        usage=resp.usage_dict(),
        summary_line=summary_line,
    )
