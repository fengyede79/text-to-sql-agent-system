"""
Phase 09 评估 Runner

负责：加载场景 → 执行图 → 捕获 final state → 评分 → 聚合 → 输出 JSON 报告。

设计原则：
- 评分读取 final state 字段，不解析 SSE 文本
- 可选捕获 stream events 作为调试附件
- runner 本身是独立脚本，schema/scoring 由 pytest 保护
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

from app.eval.scenario_schema import EvalScenario, load_scenarios_from_list
from app.eval.scoring import ScenarioEvaluation, ScenarioScores, SummaryFlags, score_scenario


# ---------- 类型定义 ----------


class GraphInvoker(Protocol):
    """图调用协议，方便测试注入 mock。"""

    async def ainvoke(self, query: str) -> dict[str, Any]: ...


class ContextFactory(Protocol):
    """上下文工厂协议：创建图执行所需的依赖。"""

    async def create(self) -> Any: ...


# ---------- 报告结构 ----------


def _build_report(
    evaluations: list[ScenarioEvaluation],
    timestamp: str | None = None,
) -> dict[str, Any]:
    """从评估结果列表构建聚合报告。"""
    ts = timestamp or datetime.now(timezone.utc).isoformat()
    n = len(evaluations)

    if n == 0:
        return {
            "run_timestamp": ts,
            "scenario_count": 0,
            "metrics": _empty_metrics(),
            "evaluations": [],
        }

    metrics = _aggregate_metrics(evaluations)

    return {
        "run_timestamp": ts,
        "scenario_count": n,
        "metrics": metrics,
        "evaluations": [_evaluation_to_dict(ev) for ev in evaluations],
    }


def _evaluation_to_dict(ev: ScenarioEvaluation) -> dict[str, Any]:
    return {
        "scenario_id": ev.scenario_id,
        "scores": asdict(ev.scores),
        "summary_flags": asdict(ev.summary_flags),
        "observed": ev.observed,
    }


def _empty_metrics() -> dict[str, float]:
    return {
        "expected_table_hit_rate": 0.0,
        "expected_metric_hit_rate": 0.0,
        "expected_filter_binding_rate": 0.0,
        "context_acceptability_rate": 0.0,
        "first_pass_success_rate": 0.0,
        "correction_needed_rate": 0.0,
        "correction_success_rate": 0.0,
        "final_success_rate": 0.0,
        "safety_pass_rate": 0.0,
    }


def _aggregate_metrics(evaluations: list[ScenarioEvaluation]) -> dict[str, float]:
    n = len(evaluations)

    def _rate(predicate: Callable[[ScenarioEvaluation], bool]) -> float:
        return round(sum(1 for ev in evaluations if predicate(ev)) / n, 2) if n else 0.0

    def _avg_score(accessor: Callable[[ScenarioScores], int]) -> float:
        return round(sum(accessor(ev.scores) for ev in evaluations) / n, 2) if n else 0.0

    return {
        "expected_table_hit_rate": _rate(lambda ev: ev.summary_flags.expected_table_hit),
        "expected_metric_hit_rate": _avg_score(lambda s: s.metric_hit_quality) / 2,
        "expected_filter_binding_rate": _avg_score(lambda s: s.dimension_filter_hit_quality) / 2,
        "context_acceptability_rate": _rate(lambda ev: ev.summary_flags.context_acceptable),
        "first_pass_success_rate": _rate(lambda ev: ev.summary_flags.first_pass_success),
        "correction_needed_rate": _rate(lambda ev: ev.summary_flags.correction_used),
        "correction_success_rate": (
            _correction_success_rate(evaluations)
        ),
        "final_success_rate": _rate(lambda ev: ev.summary_flags.final_success),
        "safety_pass_rate": _rate(lambda ev: ev.summary_flags.safety_pass),
    }


def _correction_success_rate(evaluations: list[ScenarioEvaluation]) -> float:
    """仅对需要校正的场景计算校正成功率。"""
    correction_cases = [ev for ev in evaluations if ev.summary_flags.correction_used]
    if not correction_cases:
        return 0.0
    successes = sum(1 for ev in correction_cases if ev.summary_flags.correction_success)
    return round(successes / len(correction_cases), 2)


# ---------- 场景加载 ----------


def load_scenarios_from_file(path: Path) -> list[EvalScenario]:
    """从 JSON 文件加载评估场景。"""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    raw_list = data.get("scenarios", data) if isinstance(data, dict) else data
    return load_scenarios_from_list(raw_list)


# ---------- Runner 核心 ----------


async def run_scenarios(
    scenarios: list[EvalScenario],
    graph_invoker: GraphInvoker,
) -> list[ScenarioEvaluation]:
    """逐条执行场景并评分。

    graph_invoker: 接受 query 字符串，返回 final state dict。
    """
    evaluations: list[ScenarioEvaluation] = []
    for scenario in scenarios:
        try:
            state = await graph_invoker.ainvoke(scenario.question)
            evaluation = score_scenario(scenario, state)
        except Exception as exc:
            # 图执行异常 → 记录为全零评分 + 错误信息
            evaluation = ScenarioEvaluation(
                scenario_id=scenario.scenario_id,
                scores=ScenarioScores(),
                summary_flags=SummaryFlags(),
                observed={"error": str(exc)},
            )
        evaluations.append(evaluation)
    return evaluations


async def run_eval(
    scenarios_path: Path,
    graph_invoker: GraphInvoker,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """完整评估流程：加载 → 执行 → 评分 → 生成报告。"""
    scenarios = load_scenarios_from_file(scenarios_path)
    evaluations = await run_scenarios(scenarios, graph_invoker)
    report = _build_report(evaluations)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

    return report


# ---------- 默认 GraphInvoker（连接真实依赖） ----------


class RealGraphInvoker:
    """通过真实数据库连接调用编译后的 LangGraph 图。"""

    def __init__(self, context_factory: ContextFactory) -> None:
        self._context_factory = context_factory

    async def ainvoke(self, query: str) -> dict[str, Any]:
        from app.agent.graph import graph

        context = await self._context_factory.create()
        result = await graph.ainvoke(
            {"query": query},
            config={"context": context},
        )
        return result
