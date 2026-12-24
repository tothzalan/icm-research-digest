"""Typer + Rich CLI for the ICM AI Research Digest workspace."""

from __future__ import annotations

import json
from enum import Enum
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from icm_app.config import load_settings
from icm_app.context_loader import build_stage_context, estimate_tokens
from icm_app.contract import StageContract, discover_stages, resolve_stage
from icm_app.evals import run_stage03_eval
from icm_app.runner import StageRunResult, execute_stage

app = typer.Typer(
    name="icm",
    help="Interpretable Context Methodology (ICM) AI Research Digest CLI powered by DeepSeek.",
    no_args_is_help=True,
)
console = Console()
err_console = Console(stderr=True)


class PromptPart(str, Enum):
    all = "all"
    system = "system"
    user = "user"


def _param_overrides_for_stage(
    contract: StageContract,
    n: int | None,
    max_posts: int | None,
    max_selected: int | None,
    min_score: int | None,
    fetch_body: bool | None,
) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    if n is not None and "n" in contract.params:
        overrides["n"] = n
    if max_posts is not None and "max_posts_per_lab" in contract.params:
        overrides["max_posts_per_lab"] = max_posts
    if max_selected is not None and "max_selected" in contract.params:
        overrides["max_selected"] = max_selected
    if min_score is not None and "min_score" in contract.params:
        overrides["min_score"] = min_score
    if fetch_body is not None and "fetch_article_body" in contract.params:
        overrides["fetch_article_body"] = fetch_body
    return overrides


def _print_stage_result(result: StageRunResult, root: Path) -> None:
    lines = [
        f"[bold]{result.summary_line}[/bold]",
        f"Primary output: [cyan]{result.primary_output.relative_to(root)}[/cyan]",
    ]
    if result.summary_output and result.summary_output.is_file():
        lines.append(f"Review report:  [cyan]{result.summary_output.relative_to(root)}[/cyan]")
    if result.usage:
        lines.append(
            f"DeepSeek usage: prompt={result.usage['prompt_tokens']} "
            f"completion={result.usage['completion_tokens']} "
            f"total={result.usage['total_tokens']} tokens"
        )
    else:
        lines.append("DeepSeek usage: 0 tokens (local script)")

    console.print(
        Panel(
            "\n".join(lines),
            title=f"[green]Completed {result.stage_id}[/green] — {result.title}",
            border_style="green",
        )
    )


@app.command("list")
def list_stages(
    workspace: Path | None = typer.Option(None, "--workspace", "-w", help="ICM workspace root."),
) -> None:
    """List all numbered ICM stages discovered from stages/."""
    settings = load_settings(workspace)
    stages = discover_stages(settings.workspace_root)

    table = Table(title=f"ICM Pipeline Stages ({settings.workspace_root.name})")
    table.add_column("#", style="bold cyan", width=4)
    table.add_column("Stage ID", style="bold")
    table.add_column("Executor")
    table.add_column("Primary Output")
    table.add_column("HITL")
    table.add_column("Artifact")

    for s in stages:
        out_exists = (settings.workspace_root / s.primary_output).is_file()
        table.add_row(
            s.stage_num,
            s.stage_id,
            s.executor,
            s.primary_output,
            "yes" if s.hitl_gate else "no",
            "[green]ready[/green]" if out_exists else "[dim]pending[/dim]",
        )

    console.print(table)


@app.command("inspect")
def inspect_stage(
    stage: str = typer.Argument(..., help="Stage number or ID (e.g. 01, 03, 03_filter_articles)."),
    n: int | None = typer.Option(None, "--n", help="Preview with overridden N labs."),
    workspace: Path | None = typer.Option(None, "--workspace", "-w", help="ICM workspace root."),
) -> None:
    """Inspect the exact L0-L4 context files and estimated token budget for a stage."""
    settings = load_settings(workspace)
    stages = discover_stages(settings.workspace_root)
    try:
        contract = resolve_stage(stages, stage)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)

    overrides = {"n": n} if (n is not None and "n" in contract.params) else None
    bundle = build_stage_context(
        contract=contract,
        workspace_root=settings.workspace_root,
        param_overrides=overrides,
        allow_missing_inputs=True,
    )

    table = Table(title=f"Context Scope — {contract.stage_id} ({contract.executor})")
    table.add_column("Layer", style="bold cyan", width=6)
    table.add_column("Path")
    table.add_column("Status")
    table.add_column("Est. Tokens", justify="right")

    for item in bundle.items:
        status = "[green]loaded[/green]" if item.exists else "[yellow]missing (upstream pending)[/yellow]"
        table.add_row(item.layer, item.rel_path, status, str(item.estimated_tokens))

    console.print(table)
    console.print(
        f"Total estimated prompt budget: [bold]{bundle.total_estimated_tokens}[/bold] tokens "
        f"| Params: [dim]{json.dumps(bundle.params)}[/dim]"
    )
    if contract.executor == "script":
        console.print(f"Script executor: [cyan]{contract.script}[/cyan] (0 LLM tokens used at runtime)")


@app.command("run")
def run_pipeline(
    stage: str | None = typer.Option(None, "--stage", "-s", help="Run only a single stage (e.g. 01, 02, 03, 04)."),
    from_stage: str | None = typer.Option(None, "--from-stage", help="Resume pipeline starting at this stage."),
    auto: bool = typer.Option(False, "--auto", "--no-hitl", help="Run non-interactively without HITL pauses."),
    n: int | None = typer.Option(None, "--n", help="Stage 01: number of labs to generate."),
    max_posts: int | None = typer.Option(None, "--max-posts", help="Stage 02: max posts per lab."),
    max_selected: int | None = typer.Option(None, "--max-selected", help="Stage 03: max articles to select."),
    min_score: int | None = typer.Option(None, "--min-score", help="Stage 03: minimum relevance score (1-10)."),
    fetch_body: bool | None = typer.Option(
        None,
        "--fetch-body/--no-fetch-body",
        help="Stage 02: fetch individual article pages to enrich short excerpts.",
    ),
    workspace: Path | None = typer.Option(None, "--workspace", "-w", help="ICM workspace root."),
) -> None:
    """Execute one stage or the full ICM pipeline (with optional HITL review gates)."""
    if stage and from_stage:
        console.print("[red]Use either --stage or --from-stage, not both.[/red]")
        raise typer.Exit(code=1)

    settings = load_settings(workspace)
    all_stages = discover_stages(settings.workspace_root)

    try:
        if stage:
            selected_stages = [resolve_stage(all_stages, stage)]
        elif from_stage:
            start = resolve_stage(all_stages, from_stage)
            start_idx = all_stages.index(start)
            selected_stages = all_stages[start_idx:]
        else:
            selected_stages = all_stages
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)

    idx = 0
    while idx < len(selected_stages):
        contract = selected_stages[idx]
        overrides = _param_overrides_for_stage(
            contract,
            n=n,
            max_posts=max_posts,
            max_selected=max_selected,
            min_score=min_score,
            fetch_body=fetch_body,
        )

        console.print(
            f"\n[bold blue]>>> Running {contract.stage_id}[/bold blue] "
            f"({contract.title} | executor={contract.executor})"
        )

        try:
            with console.status(f"Executing {contract.stage_id}..."):
                result = execute_stage(contract, settings, param_overrides=overrides)
        except Exception as exc:
            console.print(f"[bold red]Stage {contract.stage_id} failed:[/bold red] {exc}")
            raise typer.Exit(code=1)

        _print_stage_result(result, settings.workspace_root)

        is_last = idx == len(selected_stages) - 1
        if not is_last and contract.hitl_gate and not auto:
            console.print(
                "[yellow]HITL Review Gate[/yellow]: Inspect or edit "
                f"[cyan]{result.primary_output.relative_to(settings.workspace_root)}[/cyan] "
                "before continuing."
            )
            choice = typer.prompt("Action ([c]ontinue / [r]erun stage / [q]uit)", default="c").strip().lower()
            if choice in ("r", "rerun"):
                continue
            if choice in ("q", "quit"):
                console.print("[dim]Stopped at HITL gate. Resume later with `icm run --from-stage <NN>`.[/dim]")
                break

        idx += 1


@app.command("status")
def pipeline_status(
    workspace: Path | None = typer.Option(None, "--workspace", "-w", help="ICM workspace root."),
) -> None:
    """Show Layer 4 artifact status, timestamps, and DeepSeek token usage."""
    settings = load_settings(workspace)
    stages = discover_stages(settings.workspace_root)

    table = Table(title="ICM Pipeline Status & Audit Log")
    table.add_column("Stage", style="bold")
    table.add_column("Status")
    table.add_column("Last Run (UTC)")
    table.add_column("Model / Executor")
    table.add_column("Tokens (P/C/T)", justify="right")

    for s in stages:
        out_path = settings.workspace_root / s.primary_output
        meta_path = settings.workspace_root / s.meta_output
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            ran_at = str(meta.get("ran_at", "—"))[:19].replace("T", " ")
            model = meta.get("model") or f"script ({s.script})"
            usage = meta.get("usage")
            tok_str = (
                f"{usage['prompt_tokens']}/{usage['completion_tokens']}/{usage['total_tokens']}"
                if usage
                else "0"
            )
            status = "[green]done[/green]" if out_path.is_file() else "[yellow]meta only[/yellow]"
        elif out_path.is_file():
            ran_at, model, tok_str, status = "manual", s.executor, "—", "[cyan]manual[/cyan]"
        else:
            ran_at, model, tok_str, status = "—", s.executor, "—", "[dim]pending[/dim]"

        table.add_row(s.stage_id, status, ran_at, str(model), tok_str)

    console.print(table)


@app.command("clean")
def clean_outputs(
    workspace: Path | None = typer.Option(None, "--workspace", "-w", help="ICM workspace root."),
) -> None:
    """Remove generated Layer 4 files from stages/*/output/ (preserves .gitkeep)."""
    settings = load_settings(workspace)
    stages = discover_stages(settings.workspace_root)
    removed = 0
    for s in stages:
        out_dir = (settings.workspace_root / s.primary_output).parent
        if not out_dir.is_dir():
            continue
        for item in out_dir.iterdir():
            if item.name == ".gitkeep":
                continue
            if item.is_file():
                item.unlink()
                removed += 1
    console.print(f"Removed [bold]{removed}[/bold] generated artifact file(s).")


@app.command("prompt")
def show_prompt(
    stage: str = typer.Argument(..., help="Stage number or ID (e.g. 01, 03, 03_filter_articles)."),
    part: PromptPart = typer.Option(
        PromptPart.all,
        "--part",
        "-p",
        case_sensitive=False,
        help="Prompt section to display: all, system, or user.",
    ),
    raw: bool = typer.Option(False, "--raw", help="Print plain text without Rich panels (pipe-friendly)."),
    as_json: bool = typer.Option(
        False,
        "--json",
        help="Print the exact messages JSON payload sent to DeepSeek.",
    ),
    n: int | None = typer.Option(None, "--n", help="Stage 01: override number of labs."),
    workspace: Path | None = typer.Option(None, "--workspace", "-w", help="ICM workspace root."),
) -> None:
    """Display the rendered system/user prompt for a selected ICM stage."""
    if raw and as_json:
        err_console.print("[red]Use either --raw or --json, not both.[/red]")
        raise typer.Exit(code=1)

    settings = load_settings(workspace)
    stages = discover_stages(settings.workspace_root)
    try:
        contract = resolve_stage(stages, stage)
    except ValueError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)

    if contract.executor == "script":
        if as_json:
            typer.echo(
                json.dumps(
                    {
                        "stage_id": contract.stage_id,
                        "executor": "script",
                        "script": contract.script,
                        "params": contract.params,
                        "messages": [],
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return
        msg = (
            f"Stage {contract.stage_id} uses local script executor ({contract.script}) "
            f"and sends no LLM prompt (0 tokens).\n"
            f"Params: {json.dumps(contract.params)}"
        )
        if raw:
            typer.echo(msg)
        else:
            console.print(
                Panel(
                    Text(msg),
                    title=f"[yellow]{contract.stage_id} — Script Stage (No LLM Prompt)[/yellow]",
                    border_style="yellow",
                )
            )
        return

    overrides = {"n": n} if (n is not None and "n" in contract.params) else None
    bundle = build_stage_context(
        contract=contract,
        workspace_root=settings.workspace_root,
        param_overrides=overrides,
        allow_missing_inputs=True,
    )

    missing_inputs = [item.rel_path for item in bundle.items if not item.exists]
    if missing_inputs:
        warn_target = err_console if (raw or as_json) else console
        warn_target.print(
            "[yellow]Warning:[/yellow] Missing Layer 4 input(s): "
            f"{', '.join(missing_inputs)}. Preview omits upstream data."
        )

    if as_json:
        messages: list[dict[str, str]] = []
        if part in (PromptPart.all, PromptPart.system):
            messages.append({"role": "system", "content": bundle.system_prompt})
        if part in (PromptPart.all, PromptPart.user):
            messages.append({"role": "user", "content": bundle.user_prompt})
        typer.echo(json.dumps(messages, indent=2, ensure_ascii=False))
        return

    if raw:
        if part == PromptPart.system:
            typer.echo(bundle.system_prompt)
        elif part == PromptPart.user:
            typer.echo(bundle.user_prompt)
        else:
            typer.echo(f"=== SYSTEM ===\n{bundle.system_prompt}\n\n=== USER ===\n{bundle.user_prompt}")
        return

    sys_tokens = estimate_tokens(bundle.system_prompt)
    user_tokens = estimate_tokens(bundle.user_prompt)

    if part in (PromptPart.all, PromptPart.system):
        console.print(
            Panel(
                Text(bundle.system_prompt),
                title=f"[bold cyan]SYSTEM PROMPT[/bold cyan] — {contract.stage_id} (~{sys_tokens} tokens)",
                border_style="cyan",
            )
        )
    if part in (PromptPart.all, PromptPart.user):
        console.print(
            Panel(
                Text(bundle.user_prompt),
                title=f"[bold green]USER PROMPT[/bold green] — {contract.stage_id} (~{user_tokens} tokens)",
                border_style="green",
            )
        )

    loaded_count = sum(1 for item in bundle.items if item.exists)
    console.print(
        f"Total estimated prompt: [bold]{bundle.total_estimated_tokens}[/bold] tokens "
        f"| Loaded files: {loaded_count}/{len(bundle.items)} "
        f"| Params: [dim]{json.dumps(bundle.params)}[/dim]"
    )


@app.command("eval")
def eval_stage(
    dataset: Path | None = typer.Option(
        None,
        "--dataset",
        "-d",
        help="Path to labeled golden articles JSON (defaults to evals/golden_articles.json).",
    ),
    min_score: int | None = typer.Option(
        None, "--min-score", help="Override Stage 03 min_score parameter for this eval."
    ),
    max_selected: int | None = typer.Option(
        None, "--max-selected", help="Override Stage 03 max_selected parameter for this eval."
    ),
    save: Path | None = typer.Option(
        None, "--save", help="Optional path to write the JSON eval report."
    ),
    workspace: Path | None = typer.Option(None, "--workspace", "-w", help="ICM workspace root."),
) -> None:
    """Evaluate Stage 03 article filtering against a labeled golden dataset."""
    settings = load_settings(workspace)
    overrides: dict[str, Any] = {}
    if min_score is not None:
        overrides["min_score"] = min_score
    if max_selected is not None:
        overrides["max_selected"] = max_selected

    try:
        with console.status("Running Stage 03 evaluation against DeepSeek..."):
            report = run_stage03_eval(
                settings=settings,
                dataset_path=dataset,
                param_overrides=overrides or None,
            )
    except Exception as exc:
        err_console.print(f"[bold red]Eval failed:[/bold red] {exc}")
        raise typer.Exit(code=1)

    table = Table(title="Stage 03 Eval — Article Filtering")
    table.add_column("ID", style="bold cyan", width=8)
    table.add_column("Title")
    table.add_column("Expected")
    table.add_column("Actual")
    table.add_column("Score", justify="right")
    table.add_column("Result")

    for case in report.cases:
        exp_str = "[green]select[/green]" if case.expected_selected else "[dim]skip[/dim]"
        act_str = "[green]selected[/green]" if case.actual_selected else "[dim]skipped[/dim]"
        score_str = f"{case.score}/10" if case.score is not None else "—"
        res_str = "[green]PASS[/green]" if case.passed else "[bold red]FAIL[/bold red]"
        table.add_row(case.id, case.title, exp_str, act_str, score_str, res_str)

    console.print(table)
    console.print(
        f"Accuracy: [bold]{report.accuracy:.0%}[/bold] ({report.passed_cases}/{report.total_cases}) "
        f"| Precision: [bold]{report.precision:.2f}[/bold] "
        f"| Recall: [bold]{report.recall:.2f}[/bold] "
        f"| F1: [bold]{report.f1:.2f}[/bold] "
        f"| Grounding errors: {report.grounding_errors}"
    )
    if report.usage:
        console.print(
            f"[dim]Tokens: prompt={report.usage['prompt_tokens']} "
            f"(cache_hit={report.usage.get('cache_hit_tokens', 0)}), "
            f"completion={report.usage['completion_tokens']} | "
            f"Latency: {report.latency_ms} ms[/dim]"
        )

    if save:
        save.parent.mkdir(parents=True, exist_ok=True)
        save.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        console.print(f"Saved eval report to [cyan]{save}[/cyan]")

    if not report.all_passed:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
