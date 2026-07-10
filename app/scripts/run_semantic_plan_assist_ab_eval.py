"""Semantic Plan Assist A/B eval runner.

Runs the targeted hardening suite twice (legacy vs assist),
produces comparison reports.

Supports two provider modes:
- model: local HFLoRASemanticPlanProvider (requires GPU)
- remote: RemoteSemanticPlanProvider (calls DSW-hosted server)

Usage (local model):
    python -m app.scripts.run_semantic_plan_assist_ab_eval \
        --provider-mode model \
        --base-model-path /path/to/base \
        --adapter-path /path/to/adapter

Usage (remote):
    python -m app.scripts.run_semantic_plan_assist_ab_eval \
        --provider-mode remote \
        --remote-url http://127.0.0.1:7860/semantic-plan
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from app.conf.app_config import app_config
from app.eval.runner import RealGraphInvoker, load_scenarios_from_suite, run_eval_suite
from app.eval.semantic_plan_ab import (
    assert_expected_scenario_count,
    compare_reports,
    render_comparison_markdown,
)
from app.scripts.run_final_eval import _SessionContextFactory, _close_clients, _init_clients


DEFAULT_SUITE = Path("app/eval/scenarios/targeted_hardening_suite.json")
DEFAULT_OUTPUT_DIR = Path("logs/semantic-plan-assist-ab")
DEFAULT_SUMMARY = Path("docs/semantic_plan_assist_targeted_ab_eval_summary.md")


def _set_legacy_runtime() -> None:
    cfg = app_config.semantic_plan_runtime
    cfg.mode = "legacy"
    cfg.provider_mode = "disabled"
    cfg.base_model_path = None
    cfg.adapter_path = None
    cfg.remote_url = None


def _set_assist_runtime(
    *,
    provider_mode: str,
    base_model_path: str | None,
    adapter_path: str | None,
    remote_url: str | None,
    remote_timeout_seconds: float,
    device: str,
    max_new_tokens: int,
) -> None:
    cfg = app_config.semantic_plan_runtime
    cfg.mode = "assist"
    cfg.provider_mode = provider_mode
    cfg.base_model_path = base_model_path
    cfg.adapter_path = adapter_path
    cfg.remote_url = remote_url
    cfg.remote_timeout_seconds = remote_timeout_seconds
    cfg.device = device
    cfg.max_new_tokens = max_new_tokens
    cfg.fallback_to_legacy = True


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run SemanticPlan assist A/B eval on targeted hardening suite."
    )
    parser.add_argument("--suite", type=Path, default=DEFAULT_SUITE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY)
    parser.add_argument("--expected-count", type=int, default=30)
    parser.add_argument("--provider-mode", choices=["model", "remote"], default="model")
    parser.add_argument("--base-model-path")
    parser.add_argument("--adapter-path")
    parser.add_argument("--remote-url")
    parser.add_argument("--remote-timeout-seconds", type=float, default=20)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--max-new-tokens", type=int, default=256)
    parser.add_argument("--delay-seconds", type=float, default=0.0)
    parser.add_argument("--retry-429-attempts", type=int, default=0)
    parser.add_argument("--retry-429-backoff-seconds", type=float, default=0.0)
    return parser


async def _run_arm(
    *,
    suite: Path,
    invoker: RealGraphInvoker,
    output: Path,
    summary: Path,
    delay_seconds: float,
    retry_429_attempts: int,
    retry_429_backoff_seconds: float,
) -> dict:
    return await run_eval_suite(
        suite_path=suite,
        graph_invoker=invoker,
        output_path=output,
        summary_path=summary,
        known_issues_path=None,
        applicability_path=None,
        clean_output_path=None,
        clean_summary_path=None,
        delay_seconds=delay_seconds,
        retry_429_attempts=retry_429_attempts,
        retry_429_backoff_seconds=retry_429_backoff_seconds,
    )


async def _main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    # Validate arguments
    if args.provider_mode == "model" and (not args.base_model_path or not args.adapter_path):
        parser.error("--base-model-path and --adapter-path are required for provider-mode=model")
    if args.provider_mode == "remote" and not args.remote_url:
        parser.error("--remote-url is required for provider-mode=remote")

    scenarios = load_scenarios_from_suite(args.suite)
    assert_expected_scenario_count(scenarios, expected=args.expected_count)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    legacy_output = args.output_dir / "legacy-targeted-hardening-report.json"
    assist_output = args.output_dir / "assist-targeted-hardening-report.json"
    legacy_summary = args.output_dir / "legacy-summary.md"
    assist_summary = args.output_dir / "assist-summary.md"
    comparison_output = args.output_dir / "comparison.json"

    _init_clients()
    ctx_factory = _SessionContextFactory()
    try:
        invoker = RealGraphInvoker(context_factory=ctx_factory)

        # --- Legacy arm ---
        _set_legacy_runtime()
        print("[ab_eval] Running legacy arm...")
        legacy_report = await _run_arm(
            suite=args.suite,
            invoker=invoker,
            output=legacy_output,
            summary=legacy_summary,
            delay_seconds=args.delay_seconds,
            retry_429_attempts=args.retry_429_attempts,
            retry_429_backoff_seconds=args.retry_429_backoff_seconds,
        )

        # --- Assist arm ---
        _set_assist_runtime(
            provider_mode=args.provider_mode,
            base_model_path=args.base_model_path,
            adapter_path=args.adapter_path,
            remote_url=args.remote_url,
            remote_timeout_seconds=args.remote_timeout_seconds,
            device=args.device,
            max_new_tokens=args.max_new_tokens,
        )
        ctx_factory.reset_provider_cache()
        print(f"[ab_eval] Running assist arm (provider_mode={args.provider_mode})...")
        assist_report = await _run_arm(
            suite=args.suite,
            invoker=invoker,
            output=assist_output,
            summary=assist_summary,
            delay_seconds=args.delay_seconds,
            retry_429_attempts=args.retry_429_attempts,
            retry_429_backoff_seconds=args.retry_429_backoff_seconds,
        )

        # --- Comparison ---
        comparison = compare_reports(legacy_report, assist_report)
        comparison_output.write_text(
            json.dumps(comparison, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        args.summary.write_text(render_comparison_markdown(comparison), encoding="utf-8")

        print(f"Legacy report:     {legacy_output}")
        print(f"Assist report:     {assist_output}")
        print(f"Comparison report: {comparison_output}")
        print(f"Summary:           {args.summary}")
        print(f"Decision:          {comparison['go_no_go']}")
    finally:
        _set_legacy_runtime()
        await ctx_factory.close()
        await _close_clients()


if __name__ == "__main__":
    asyncio.run(_main())
