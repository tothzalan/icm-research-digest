"""Evaluation harness for Stage 03 (article relevance filtering) against golden datasets."""

from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from icm_app.config import Settings
from icm_app.contract import discover_stages, resolve_stage
from icm_app.runner import LLMClientProtocol, execute_stage


@dataclass(frozen=True)
class EvalCaseResult:
    id: str
    lab: str
    title: str
    expected_selected: bool
    actual_selected: bool
    score: int | None
    passed: bool
    relevance_reason: str


@dataclass(frozen=True)
class Stage03EvalReport:
    dataset_path: str
    ran_at: str
    total_cases: int
    passed_cases: int
    tp: int
    fp: int
    tn: int
    fn: int
    accuracy: float
    precision: float
    recall: float
    f1: float
    grounding_errors: int
    usage: dict[str, int] | None
    latency_ms: float | None
    cases: list[EvalCaseResult]

    @property
    def all_passed(self) -> bool:
        return self.passed_cases == self.total_cases and self.grounding_errors == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "all_passed": self.all_passed,
        }


def _copy_stage03_eval_workspace(src_root: Path, dst_root: Path, articles: list[dict[str, Any]]) -> None:
    """Create an isolated temporary ICM workspace so evals never overwrite live outputs."""
    workspace_md = src_root / "WORKSPACE.md"
    if workspace_md.is_file():
        shutil.copy2(workspace_md, dst_root / "WORKSPACE.md")

    config_dir = src_root / "_config"
    if config_dir.is_dir():
        shutil.copytree(config_dir, dst_root / "_config")

    stage03_src = src_root / "stages" / "03_filter_articles"
    stage03_dst = dst_root / "stages" / "03_filter_articles"
    shutil.copytree(
        stage03_src,
        stage03_dst,
        ignore=shutil.ignore_patterns("output"),
    )
    (stage03_dst / "output").mkdir(parents=True, exist_ok=True)

    # Provide golden articles as Stage 02's output
    articles_out = dst_root / "stages" / "02_crawl_blogs" / "output" / "articles.json"
    articles_out.parent.mkdir(parents=True, exist_ok=True)
    articles_out.write_text(
        json.dumps({"articles": articles}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def run_stage03_eval(
    settings: Settings,
    dataset_path: Path | None = None,
    param_overrides: dict[str, Any] | None = None,
    llm_client: LLMClientProtocol | None = None,
) -> Stage03EvalReport:
    """Run Stage 03 on a labeled golden dataset and compute classification metrics."""
    root = settings.workspace_root
    resolved_dataset = (dataset_path or (root / "evals" / "golden_articles.json")).resolve()
    if not resolved_dataset.is_file():
        raise FileNotFoundError(f"Golden eval dataset not found: {resolved_dataset}")

    raw = json.loads(resolved_dataset.read_text(encoding="utf-8"))
    articles = raw.get("articles") or []
    if not isinstance(articles, list) or not articles:
        raise ValueError(f"Dataset {resolved_dataset} must contain a non-empty 'articles' list.")

    for art in articles:
        if "expected_selected" not in art:
            raise ValueError(
                f"Article '{art.get('id', '?')}' in {resolved_dataset} is missing 'expected_selected' boolean."
            )

    with tempfile.TemporaryDirectory(prefix="icm-eval-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        _copy_stage03_eval_workspace(root, tmp_root, articles)

        eval_settings = Settings(
            workspace_root=tmp_root,
            deepseek_api_key=settings.deepseek_api_key,
            deepseek_base_url=settings.deepseek_base_url,
            deepseek_model=settings.deepseek_model,
        )
        stages = discover_stages(tmp_root)
        stage_03 = resolve_stage(stages, "03")

        run_result = execute_stage(
            contract=stage_03,
            settings=eval_settings,
            param_overrides=param_overrides,
            llm_client=llm_client,
        )
        output_data = json.loads(run_result.primary_output.read_text(encoding="utf-8"))
        meta_data = json.loads(run_result.meta_output.read_text(encoding="utf-8"))

    selected_list = output_data.get("selected") or []
    selected_by_id = {str(item.get("id")): item for item in selected_list if item.get("id")}
    input_ids = {str(art.get("id")) for art in articles}
    grounding_errors = sum(1 for item in selected_list if str(item.get("id")) not in input_ids)

    cases: list[EvalCaseResult] = []
    tp = fp = tn = fn = 0

    for art in articles:
        art_id = str(art["id"])
        expected = bool(art["expected_selected"])
        match = selected_by_id.get(art_id)
        actual = match is not None

        if expected and actual:
            tp += 1
        elif not expected and actual:
            fp += 1
        elif not expected and not actual:
            tn += 1
        else:
            fn += 1

        cases.append(
            EvalCaseResult(
                id=art_id,
                lab=str(art.get("lab", "")),
                title=str(art.get("title", "")),
                expected_selected=expected,
                actual_selected=actual,
                score=match.get("score") if match else None,
                passed=(expected == actual),
                relevance_reason=str(match.get("relevance_reason", "")) if match else "",
            )
        )

    total = len(cases)
    passed = tp + tn
    accuracy = round(passed / total, 4) if total else 0.0
    precision = round(tp / (tp + fp), 4) if (tp + fp) else (1.0 if fn == 0 else 0.0)
    recall = round(tp / (tp + fn), 4) if (tp + fn) else 1.0
    f1 = (
        round((2 * precision * recall) / (precision + recall), 4)
        if (precision + recall) > 0
        else 0.0
    )

    return Stage03EvalReport(
        dataset_path=str(resolved_dataset),
        ran_at=datetime.now(timezone.utc).isoformat(),
        total_cases=total,
        passed_cases=passed,
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        accuracy=accuracy,
        precision=precision,
        recall=recall,
        f1=f1,
        grounding_errors=grounding_errors,
        usage=run_result.usage,
        latency_ms=(meta_data.get("telemetry") or {}).get("latency_ms"),
        cases=cases,
    )
