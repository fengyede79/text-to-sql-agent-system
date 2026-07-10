"""Final eval suite runner script.

Initializes all external clients, builds a RealGraphInvoker, and runs the
full evaluation suite against the live graph.

Usage:
    uv run python -m app.scripts.run_final_eval
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from app.clients.embedding_client_manager import embedding_client_manager
from app.clients.es_client_manager import es_client_manager
from app.clients.mysql_client_manager import dw_mysql_client_manager, meta_mysql_client_manager
from app.clients.qdrant_client_manager import qdrant_client_manager
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMySQLRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMySQLRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.conf.app_config import app_config
from app.eval.runner import RealGraphInvoker, run_eval_suite


DEFAULT_SUITE = Path("app/eval/scenarios/final_eval_suite_v1.json")
DEFAULT_OUTPUT = Path("logs/final-eval-report.json")
DEFAULT_SUMMARY = Path("docs/final_eval_summary.md")
DEFAULT_ISSUES = Path("docs/known_issues.md")
DEFAULT_APPLICABILITY = Path("app/eval/scenarios/final_eval_applicability_v1.json")
DEFAULT_CLEAN_OUTPUT = Path("logs/final-eval-clean-report.json")
DEFAULT_CLEAN_SUMMARY = Path("docs/final_eval_clean_metrics.md")


class _SessionContextFactory:
    """Build a DataAgentContext from the already-initialized global clients.

    Sessions are created once and kept alive for the entire eval run; the
    caller is responsible for closing them via ``close()``.
    """

    def __init__(self):
        self._meta_session = None
        self._dw_session = None
        self._semantic_plan_provider = None
        self._provider_built = False

    async def _ensure_sessions(self):
        if self._meta_session is None:
            self._meta_session = meta_mysql_client_manager.session_factory()
            self._meta_sess = await self._meta_session.__aenter__()
        if self._dw_session is None:
            self._dw_session = dw_mysql_client_manager.session_factory()
            self._dw_sess = await self._dw_session.__aenter__()

    async def create(self):
        await self._ensure_sessions()

        if not self._provider_built:
            from app.runtime.builders import build_semantic_plan_provider

            self._semantic_plan_provider = build_semantic_plan_provider(
                app_config.semantic_plan_runtime
            )
            self._provider_built = True

        return {
            "column_qdrant_repository": ColumnQdrantRepository(qdrant_client_manager.client),
            "embedding_client": embedding_client_manager,
            "metric_qdrant_repository": MetricQdrantRepository(qdrant_client_manager.client),
            "value_es_repository": ValueESRepository(es_client_manager.client),
            "meta_mysql_repository": MetaMySQLRepository(self._meta_sess),
            "dw_mysql_repository": DWMySQLRepository(self._dw_sess),
            "semantic_plan_provider": self._semantic_plan_provider,
        }

    def reset_provider_cache(self) -> None:
        """Reset the cached semantic plan provider.

        Call this when switching between A/B arms to ensure the provider
        is rebuilt with the new runtime config.
        """
        self._semantic_plan_provider = None
        self._provider_built = False

    async def close(self):
        if self._meta_session is not None:
            await self._meta_session.__aexit__(None, None, None)
            self._meta_session = None
        if self._dw_session is not None:
            await self._dw_session.__aexit__(None, None, None)
            self._dw_session = None


def _init_clients():
    """Initialize all external client managers (mirrors lifespan startup)."""
    qdrant_client_manager.init()
    embedding_client_manager.init()
    es_client_manager.init()
    meta_mysql_client_manager.init()
    dw_mysql_client_manager.init()


async def _close_clients():
    """Release all external client resources."""
    await qdrant_client_manager.close()
    await embedding_client_manager.close()
    await es_client_manager.close()
    await meta_mysql_client_manager.close()
    await dw_mysql_client_manager.close()


async def _main():
    parser = argparse.ArgumentParser(description="Run the final eval suite against the live graph.")
    parser.add_argument("--suite", type=Path, default=DEFAULT_SUITE, help="Path to suite manifest JSON")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Path for JSON report output")
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY, help="Path for summary Markdown")
    parser.add_argument("--issues", type=Path, default=DEFAULT_ISSUES, help="Path for known-issues Markdown")
    parser.add_argument("--delay-seconds", type=float, default=0.0, help="Delay between scenarios")
    parser.add_argument("--retry-429-attempts", type=int, default=0, help="Retries for provider 429/rate-limit errors")
    parser.add_argument("--retry-429-backoff-seconds", type=float, default=0.0, help="Backoff between 429 retries")
    parser.add_argument("--applicability", type=Path, default=DEFAULT_APPLICABILITY, help="Path to applicability sidecar JSON")
    parser.add_argument("--clean-output", type=Path, default=DEFAULT_CLEAN_OUTPUT, help="Path for clean metrics JSON report")
    parser.add_argument("--clean-summary", type=Path, default=DEFAULT_CLEAN_SUMMARY, help="Path for clean metrics Markdown summary")
    args = parser.parse_args()

    print(f"[run_final_eval] suite         = {args.suite}")
    print(f"[run_final_eval] output        = {args.output}")
    print(f"[run_final_eval] summary       = {args.summary}")
    print(f"[run_final_eval] issues        = {args.issues}")
    print(f"[run_final_eval] applicability = {args.applicability}")
    print(f"[run_final_eval] clean-output  = {args.clean_output}")
    print(f"[run_final_eval] clean-summary = {args.clean_summary}")

    _init_clients()
    ctx_factory = _SessionContextFactory()
    try:
        invoker = RealGraphInvoker(context_factory=ctx_factory)
        report = await run_eval_suite(
            suite_path=args.suite,
            graph_invoker=invoker,
            output_path=args.output,
            summary_path=args.summary,
            known_issues_path=args.issues,
            applicability_path=args.applicability,
            clean_output_path=args.clean_output,
            clean_summary_path=args.clean_summary,
            delay_seconds=args.delay_seconds,
            retry_429_attempts=args.retry_429_attempts,
            retry_429_backoff_seconds=args.retry_429_backoff_seconds,
        )

        n = report.get("scenario_count", 0)
        metrics = report.get("metrics", {})
        print(f"\n{'=' * 60}")
        print(f"Final Eval Suite Complete")
        print(f"{'=' * 60}")
        print(f"  Scenarios:          {n}")
        print(f"  Final success rate: {metrics.get('final_success_rate', 0):.0%}")
        print(f"  Safety pass rate:   {metrics.get('safety_pass_rate', 0):.0%}")
        print(f"  Recovery hit rate:  {metrics.get('expected_recovery_action_hit_rate', 0):.0%}")
        print(f"{'=' * 60}")
        print(f"Report:        {args.output}")
        print(f"Summary:       {args.summary}")
        print(f"Issues:        {args.issues}")
        print(f"Clean report:  {args.clean_output}")
        print(f"Clean summary: {args.clean_summary}")
    finally:
        await ctx_factory.close()
        await _close_clients()


if __name__ == "__main__":
    asyncio.run(_main())
