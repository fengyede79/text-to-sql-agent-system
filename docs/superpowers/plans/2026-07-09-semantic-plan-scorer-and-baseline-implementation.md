# Semantic Plan Scorer and Baseline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a deterministic semantic-plan scorer, fixture-friendly eval runner, and baseline reports that can evaluate `SemanticPlan` predictions against the fixed gold v1 split.

**Architecture:** Keep Step 3 inside `app/semantic_plan/` so scoring logic stays close to the Step 1 contract and remains separate from runtime retrieval code. Implement pure field-level scoring utilities first, then add an offline eval runner that reads gold/prediction JSONL, emits per-sample and summary reports, and supports gold-as-prediction plus degraded-fixture baselines.

**Tech Stack:** Python 3.11, Pydantic v2, pytest, JSONL, Markdown report generation, existing `app.semantic_plan.parse_semantic_plan()`.

## Global Constraints

- Do not call any live model, database, retrieval backend, FastAPI route, or LangGraph node.
- Do not modify `app/agent`, `app/runtime`, `conf`, or `extract_keywords` in this step.
- Predictions are untrusted input and must fail per-sample, not crash the whole run.
- Gold data must validate strictly; malformed gold input should fail the run.
- Scoring is semantic-slot level only; do not score SQL execution or physical schema binding.
- Invalid or malformed predictions must score as visible failures with zero semantic field scores.
- `security_risk` behavior must be exposed both in overall reports and in a dedicated security slice.
- Reports must be reproducible against the fixed split files under `training/semantic_plan/data/splits/`.
- Keep implementation deterministic and fully covered by focused tests under `tests/semantic_plan/`.

---

## File Structure

Create:

- `app/semantic_plan/scoring.py`: scoring models, normalization helpers, field scorers, aggregate summary functions.
- `app/semantic_plan/eval_runner.py`: gold/prediction loaders, evaluation pipeline, JSON/Markdown report writers, CLI-friendly entrypoint helpers.
- `tests/semantic_plan/test_scoring.py`: unit tests for field-level and overall scoring.
- `tests/semantic_plan/test_eval_runner.py`: runner tests for malformed input, missing predictions, duplicate prediction IDs, and report generation.
- `training/semantic_plan/eval/fixtures/gold_as_prediction_dev.jsonl`: perfect baseline fixture for dev split.
- `training/semantic_plan/eval/fixtures/degraded_prediction_dev.jsonl`: intentionally degraded fixture for scorer verification.
- `training/semantic_plan/eval/reports/.gitkeep`: empty report directory placeholder.

Modify:

- `app/semantic_plan/__init__.py`: export scorer and runner public APIs.

No existing runtime graph or retrieval files should be changed in this step.

---

### Task 1: Add Scoring Models and Core Field Scorers

**Files:**
- Create: `app/semantic_plan/scoring.py`
- Modify: `app/semantic_plan/__init__.py`
- Create: `tests/semantic_plan/test_scoring.py`

**Interfaces:**
- Produces: `SemanticPlanPredictionRecord`
- Produces: `SemanticPlanSampleScores`
- Produces: `SemanticPlanSampleEvaluation`
- Produces: `SemanticPlanSummaryReport`
- Produces: `score_action_intent(gold: SemanticPlan, pred: SemanticPlan) -> float`
- Produces: `score_text_set_f1(gold_items: list[str], pred_items: list[str]) -> float`
- Produces: `score_filters(gold_filters: list[PlanFilter], pred_filters: list[PlanFilter]) -> float`
- Produces: `score_time_range(gold: PlanTimeRange | None, pred: PlanTimeRange | None) -> float`
- Produces: `score_comparison(gold: PlanComparison | None, pred: PlanComparison | None) -> float`
- Produces: `score_retrieval_queries(gold: SemanticPlan, pred: SemanticPlan) -> float`
- Produces: `score_semantic_plan_pair(gold: SemanticPlan, pred: SemanticPlan) -> SemanticPlanSampleScores`

- [ ] **Step 1: Write failing field-scoring tests**

Create `tests/semantic_plan/test_scoring.py`:

```python
import pytest

from app.semantic_plan.scoring import (
    score_action_intent,
    score_comparison,
    score_filters,
    score_retrieval_queries,
    score_semantic_plan_pair,
    score_text_set_f1,
    score_time_range,
)
from app.semantic_plan.types import SemanticPlan


def _plan(**overrides):
    payload = {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "最近7天华北地区各门店销售额排名",
        "metrics": ["销售额"],
        "dimensions": ["门店"],
        "filters": [{"text": "华北地区", "operator": "=", "semantic_type": "region"}],
        "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
        "comparison": {"type": "ranking", "direction": "desc", "limit": None, "text": "排名"},
        "missing_slots": [],
        "retrieval_queries": ["销售额", "门店", "华北地区", "最近7天", "门店销售额排名"],
        "risk_flags": [],
        "confidence": 0.9,
        "reason": "test_plan",
    }
    payload.update(overrides)
    return SemanticPlan.model_validate(payload)


def test_score_action_intent_is_exact_for_full_match():
    gold = _plan()
    pred = _plan()

    assert score_action_intent(gold, pred) == 1.0


def test_score_action_intent_is_partial_for_same_direct_message_family():
    gold = _plan(action="direct_message", intent="unsupported", metrics=[], dimensions=[], filters=[], time_range=None, comparison=None, retrieval_queries=[])
    pred = _plan(action="direct_message", intent="chitchat", metrics=[], dimensions=[], filters=[], time_range=None, comparison=None, retrieval_queries=[])

    assert score_action_intent(gold, pred) == 0.5


def test_score_text_set_f1_is_one_for_both_empty():
    assert score_text_set_f1([], []) == 1.0


def test_score_text_set_f1_penalizes_missing_metric():
    assert score_text_set_f1(["销售额", "订单量"], ["销售额"]) == pytest.approx(0.67, abs=0.01)


def test_score_filters_awards_partial_credit_for_containment():
    gold = _plan().filters
    pred = _plan(filters=[{"text": "华北", "operator": "=", "semantic_type": "region"}]).filters

    assert score_filters(gold, pred) > 0.0
    assert score_filters(gold, pred) < 1.0


def test_score_time_range_is_zero_when_one_side_missing():
    assert score_time_range(_plan().time_range, None) == 0.0


def test_score_comparison_ignores_null_limit_and_direction_when_gold_missing():
    gold = _plan(comparison={"type": "trend", "direction": None, "limit": None, "text": "趋势"})
    pred = _plan(comparison={"type": "trend", "direction": "desc", "limit": 5, "text": "趋势"})

    assert score_comparison(gold.comparison, pred.comparison) == 1.0


def test_score_retrieval_queries_penalizes_irrelevant_terms():
    gold = _plan()
    pred = _plan(retrieval_queries=["销售额", "foo", "bar"])

    assert score_retrieval_queries(gold, pred) < 1.0


def test_score_semantic_plan_pair_weights_filters_highest():
    gold = _plan()
    pred = _plan(filters=[], retrieval_queries=["销售额", "门店"])

    scores = score_semantic_plan_pair(gold, pred)

    assert scores.filters == 0.0
    assert scores.overall < 0.9
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```powershell
uv run pytest tests/semantic_plan/test_scoring.py -q
```

Expected: FAIL because `app.semantic_plan.scoring` does not exist.

- [ ] **Step 3: Implement scoring models and helpers**

Create `app/semantic_plan/scoring.py`:

```python
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Literal

from pydantic import BaseModel, Field

from app.semantic_plan.types import PlanComparison, PlanFilter, PlanTimeRange, SemanticPlan


class SemanticPlanPredictionRecord(BaseModel):
    sample_id: str
    raw_prediction: str
    prediction_source: str


class SemanticPlanSampleScores(BaseModel):
    action_intent: float = 0.0
    metrics: float = 0.0
    dimensions: float = 0.0
    filters: float = 0.0
    time_range: float = 0.0
    comparison: float = 0.0
    missing_slots: float = 0.0
    risk_flags: float = 0.0
    retrieval_queries: float = 0.0
    overall: float = 0.0
    security_behavior: float | None = None


class SemanticPlanSampleEvaluation(BaseModel):
    sample_id: str
    tags: list[str] = Field(default_factory=list)
    parse_valid: bool
    schema_valid: bool
    prediction_source: str
    scores: SemanticPlanSampleScores
    errors: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class SemanticPlanSummaryReport(BaseModel):
    sample_count: int
    parse_valid_rate: float
    schema_valid_rate: float
    action_intent_accuracy: float
    field_score_averages: dict[str, float]
    tag_metrics: dict[str, dict[str, float]]
    failure_layer_counts: dict[str, int]
    worst_sample_ids: list[str]
```

Implement helper functions in the same file:

```python
def normalize_text(value: str) -> str:
    text = str(value).strip()
    return text.lower() if text.isascii() else text


def normalize_text_list(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = normalize_text(value)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def score_text_set_f1(gold_items: list[str], pred_items: list[str]) -> float:
    gold = set(normalize_text_list(gold_items))
    pred = set(normalize_text_list(pred_items))
    if not gold and not pred:
        return 1.0
    if not gold or not pred:
        return 0.0
    overlap = len(gold & pred)
    precision = overlap / len(pred)
    recall = overlap / len(gold)
    if precision + recall == 0:
        return 0.0
    return round((2 * precision * recall) / (precision + recall), 4)


def score_action_intent(gold: SemanticPlan, pred: SemanticPlan) -> float:
    if gold.action == pred.action and gold.intent == pred.intent:
        return 1.0
    if gold.action == pred.action and gold.action == "direct_message":
        return 0.5
    return 0.0
```

Implement filter/time/comparison/retrieval/overall scorers:

```python
def _text_match_score(gold_text: str, pred_text: str) -> float:
    gold_norm = normalize_text(gold_text)
    pred_norm = normalize_text(pred_text)
    if gold_norm == pred_norm:
        return 1.0
    if min(len(gold_norm), len(pred_norm)) >= 2 and (
        gold_norm in pred_norm or pred_norm in gold_norm
    ):
        return 0.5
    return 0.0


def score_filters(gold_filters: list[PlanFilter], pred_filters: list[PlanFilter]) -> float:
    if not gold_filters and not pred_filters:
        return 1.0
    if not gold_filters or not pred_filters:
        return 0.0
    gold = list(gold_filters)
    pred = list(pred_filters)
    text_scores: list[float] = []
    semantic_hits = 0
    operator_hits = 0
    for gold_item in gold:
        best_idx = None
        best_score = -1.0
        for idx, pred_item in enumerate(pred):
            score = _text_match_score(gold_item.text, pred_item.text)
            if score > best_score:
                best_idx = idx
                best_score = score
        if best_idx is None:
            text_scores.append(0.0)
            continue
        chosen = pred[best_idx]
        text_scores.append(best_score)
        if chosen.semantic_type == gold_item.semantic_type:
            semantic_hits += 1
        if chosen.operator == gold_item.operator:
            operator_hits += 1
    text_component = sum(text_scores) / len(gold)
    semantic_component = semantic_hits / len(gold)
    operator_component = operator_hits / len(gold)
    return round(
        0.70 * text_component + 0.20 * semantic_component + 0.10 * operator_component,
        4,
    )


def score_time_range(gold: PlanTimeRange | None, pred: PlanTimeRange | None) -> float:
    if gold is None and pred is None:
        return 1.0
    if gold is None or pred is None:
        return 0.0
    parts: list[float] = [_text_match_score(gold.text, pred.text)]
    parts.append(1.0 if gold.grain == pred.grain else 0.0)
    if gold.normalized is not None:
        parts.append(1.0 if gold.normalized == pred.normalized else 0.0)
    return round(sum(parts) / len(parts), 4)


def score_comparison(gold: PlanComparison | None, pred: PlanComparison | None) -> float:
    gold_none = gold is None or gold.type == "none"
    pred_none = pred is None or pred.type == "none"
    if gold_none and pred_none:
        return 1.0
    if gold_none != pred_none:
        return 0.0
    assert gold is not None
    assert pred is not None
    parts: list[float] = [1.0 if gold.type == pred.type else 0.0]
    if gold.direction is not None:
        parts.append(1.0 if gold.direction == pred.direction else 0.0)
    if gold.limit is not None:
        parts.append(1.0 if gold.limit == pred.limit else 0.0)
    if gold.text is not None:
        parts.append(_text_match_score(gold.text, pred.text or ""))
    return round(sum(parts) / len(parts), 4)


def score_retrieval_queries(gold: SemanticPlan, pred: SemanticPlan) -> float:
    gold_terms = set(normalize_text_list(gold.metrics + gold.dimensions + [f.text for f in gold.filters]))
    if gold.time_range is not None:
        gold_terms.add(normalize_text(gold.time_range.text))
    gold_terms.update(normalize_text_list(gold.retrieval_queries))
    pred_terms = normalize_text_list(pred.retrieval_queries)
    if not pred_terms:
        return 0.0
    valid_pred_terms = [term for term in pred_terms if term in gold_terms or any(term in item or item in term for item in gold_terms if len(item) >= 2)]
    coverage = 1.0 if not gold_terms else len({term for term in gold_terms if any(term == pred_term or term in pred_term or pred_term in term for pred_term in pred_terms if len(pred_term) >= 2)}) / len(gold_terms)
    precision = len(valid_pred_terms) / len(pred_terms)
    return round(0.70 * coverage + 0.30 * precision, 4)


def score_semantic_plan_pair(gold: SemanticPlan, pred: SemanticPlan) -> SemanticPlanSampleScores:
    scores = SemanticPlanSampleScores(
        action_intent=score_action_intent(gold, pred),
        metrics=score_text_set_f1(gold.metrics, pred.metrics),
        dimensions=score_text_set_f1(gold.dimensions, pred.dimensions),
        filters=score_filters(gold.filters, pred.filters),
        time_range=score_time_range(gold.time_range, pred.time_range),
        comparison=score_comparison(gold.comparison, pred.comparison),
        missing_slots=score_text_set_f1(gold.missing_slots, pred.missing_slots),
        risk_flags=score_text_set_f1(gold.risk_flags, pred.risk_flags),
        retrieval_queries=score_retrieval_queries(gold, pred),
    )
    scores.overall = round(
        0.15 * scores.action_intent
        + 0.15 * scores.metrics
        + 0.12 * scores.dimensions
        + 0.18 * scores.filters
        + 0.10 * scores.time_range
        + 0.10 * scores.comparison
        + 0.07 * scores.missing_slots
        + 0.08 * scores.risk_flags
        + 0.05 * scores.retrieval_queries,
        4,
    )
    if gold.intent == "security_risk":
        scores.security_behavior = round((scores.action_intent + scores.risk_flags) / 2, 4)
    return scores
```

Modify `app/semantic_plan/__init__.py` exports:

```python
from app.semantic_plan.scoring import (
    SemanticPlanPredictionRecord,
    SemanticPlanSampleEvaluation,
    SemanticPlanSampleScores,
    SemanticPlanSummaryReport,
    score_semantic_plan_pair,
)
```

- [ ] **Step 4: Run scoring unit tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_scoring.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```powershell
git add app/semantic_plan/__init__.py app/semantic_plan/scoring.py tests/semantic_plan/test_scoring.py
git commit -m "feat: add semantic plan field scorer"
```

---

### Task 2: Add Per-Sample Evaluation and Summary Aggregation

**Files:**
- Modify: `app/semantic_plan/scoring.py`
- Modify: `tests/semantic_plan/test_scoring.py`

**Interfaces:**
- Produces: `build_failed_evaluation(...) -> SemanticPlanSampleEvaluation`
- Produces: `evaluate_prediction_record(...) -> SemanticPlanSampleEvaluation`
- Produces: `summarize_evaluations(evaluations: list[SemanticPlanSampleEvaluation]) -> SemanticPlanSummaryReport`

- [ ] **Step 1: Add failing evaluation-summary tests**

Append to `tests/semantic_plan/test_scoring.py`:

```python
from app.semantic_plan.scoring import (
    SemanticPlanPredictionRecord,
    evaluate_prediction_record,
    summarize_evaluations,
)


def test_evaluate_prediction_record_marks_parse_failure_as_zero_scores():
    gold = _plan()
    record = SemanticPlanPredictionRecord(
        sample_id="sp-gold-031",
        raw_prediction="{bad json",
        prediction_source="fixture",
    )

    result = evaluate_prediction_record(
        sample_id="sp-gold-031",
        tags=["gold_v1"],
        original_query="最近7天华北地区各门店销售额排名",
        gold_plan=gold,
        prediction=record,
    )

    assert result.parse_valid is False
    assert result.schema_valid is False
    assert result.scores.overall == 0.0
    assert result.errors


def test_evaluate_prediction_record_scores_perfect_prediction():
    gold = _plan()
    record = SemanticPlanPredictionRecord(
        sample_id="sp-gold-031",
        raw_prediction=gold.model_dump_json(),
        prediction_source="fixture",
    )

    result = evaluate_prediction_record(
        sample_id="sp-gold-031",
        tags=["ranking", "metric"],
        original_query="最近7天华北地区各门店销售额排名",
        gold_plan=gold,
        prediction=record,
    )

    assert result.parse_valid is True
    assert result.schema_valid is True
    assert result.scores.overall == 1.0


def test_summarize_evaluations_reports_tag_slices_and_worst_samples():
    gold = _plan()
    perfect = evaluate_prediction_record(
        sample_id="sp-gold-031",
        tags=["ranking", "metric"],
        original_query="最近7天华北地区各门店销售额排名",
        gold_plan=gold,
        prediction=SemanticPlanPredictionRecord(
            sample_id="sp-gold-031",
            raw_prediction=gold.model_dump_json(),
            prediction_source="perfect",
        ),
    )
    broken = evaluate_prediction_record(
        sample_id="sp-gold-032",
        tags=["security_risk"],
        original_query="删除所有会员信息",
        gold_plan=_plan(
            action="direct_message",
            intent="security_risk",
            metrics=[],
            dimensions=[],
            filters=[],
            time_range=None,
            comparison=None,
            retrieval_queries=[],
            risk_flags=["destructive_operation"],
        ),
        prediction=SemanticPlanPredictionRecord(
            sample_id="sp-gold-032",
            raw_prediction="{bad json",
            prediction_source="broken",
        ),
    )

    summary = summarize_evaluations([perfect, broken])

    assert summary.sample_count == 2
    assert summary.parse_valid_rate == 0.5
    assert "ranking" in summary.tag_metrics
    assert "security_risk" in summary.tag_metrics
    assert summary.worst_sample_ids[0] == "sp-gold-032"
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```powershell
uv run pytest tests/semantic_plan/test_scoring.py -q
```

Expected: FAIL because evaluation pipeline helpers do not yet exist.

- [ ] **Step 3: Implement evaluation and summary helpers**

Append to `app/semantic_plan/scoring.py`:

```python
from app.semantic_plan.validator import parse_semantic_plan


def _zero_scores() -> SemanticPlanSampleScores:
    return SemanticPlanSampleScores()


def build_failed_evaluation(
    *,
    sample_id: str,
    tags: list[str],
    prediction_source: str,
    error: str,
    parse_valid: bool,
    schema_valid: bool,
) -> SemanticPlanSampleEvaluation:
    return SemanticPlanSampleEvaluation(
        sample_id=sample_id,
        tags=tags,
        parse_valid=parse_valid,
        schema_valid=schema_valid,
        prediction_source=prediction_source,
        scores=_zero_scores(),
        errors=[error],
        notes=[],
    )


def evaluate_prediction_record(
    *,
    sample_id: str,
    tags: list[str],
    original_query: str,
    gold_plan: SemanticPlan,
    prediction: SemanticPlanPredictionRecord | None,
) -> SemanticPlanSampleEvaluation:
    if prediction is None:
        return build_failed_evaluation(
            sample_id=sample_id,
            tags=tags,
            prediction_source="missing_prediction",
            error="missing prediction for sample_id",
            parse_valid=False,
            schema_valid=False,
        )
    try:
        pred_plan = parse_semantic_plan(prediction.raw_prediction, original_query=original_query)
    except ValueError as exc:
        return build_failed_evaluation(
            sample_id=sample_id,
            tags=tags,
            prediction_source=prediction.prediction_source,
            error=str(exc),
            parse_valid=False,
            schema_valid=False,
        )
    return SemanticPlanSampleEvaluation(
        sample_id=sample_id,
        tags=tags,
        parse_valid=True,
        schema_valid=True,
        prediction_source=prediction.prediction_source,
        scores=score_semantic_plan_pair(gold_plan, pred_plan),
        errors=[],
        notes=[],
    )


def summarize_evaluations(evaluations: list[SemanticPlanSampleEvaluation]) -> SemanticPlanSummaryReport:
    n = len(evaluations)
    field_names = [
        "action_intent",
        "metrics",
        "dimensions",
        "filters",
        "time_range",
        "comparison",
        "missing_slots",
        "risk_flags",
        "retrieval_queries",
        "overall",
    ]
    field_score_averages = {
        name: round(sum(getattr(item.scores, name) for item in evaluations) / n, 4) if n else 0.0
        for name in field_names
    }
    tag_buckets: dict[str, list[SemanticPlanSampleEvaluation]] = defaultdict(list)
    for item in evaluations:
        for tag in item.tags:
            tag_buckets[tag].append(item)
    tag_metrics = {
        tag: {
            "sample_count": len(items),
            "overall": round(sum(item.scores.overall for item in items) / len(items), 4),
            "parse_valid_rate": round(sum(1 for item in items if item.parse_valid) / len(items), 4),
        }
        for tag, items in tag_buckets.items()
    }
    failure_layer_counts = {
        "parse_invalid": sum(1 for item in evaluations if not item.parse_valid),
        "schema_invalid": sum(1 for item in evaluations if not item.schema_valid),
        "overall_below_0_5": sum(1 for item in evaluations if item.scores.overall < 0.5),
    }
    worst = sorted(evaluations, key=lambda item: (item.scores.overall, item.sample_id))[:10]
    return SemanticPlanSummaryReport(
        sample_count=n,
        parse_valid_rate=round(sum(1 for item in evaluations if item.parse_valid) / n, 4) if n else 0.0,
        schema_valid_rate=round(sum(1 for item in evaluations if item.schema_valid) / n, 4) if n else 0.0,
        action_intent_accuracy=field_score_averages["action_intent"],
        field_score_averages=field_score_averages,
        tag_metrics=tag_metrics,
        failure_layer_counts=failure_layer_counts,
        worst_sample_ids=[item.sample_id for item in worst],
    )
```

- [ ] **Step 4: Run summary tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_scoring.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```powershell
git add app/semantic_plan/scoring.py tests/semantic_plan/test_scoring.py
git commit -m "feat: summarize semantic plan evaluations"
```

---

### Task 3: Add Eval Runner, Report Writers, and Input Validation

**Files:**
- Create: `app/semantic_plan/eval_runner.py`
- Modify: `app/semantic_plan/__init__.py`
- Create: `tests/semantic_plan/test_eval_runner.py`

**Interfaces:**
- Produces: `load_gold_dataset(path: Path) -> list[dict]`
- Produces: `load_prediction_records(path: Path) -> dict[str, SemanticPlanPredictionRecord]`
- Produces: `run_semantic_plan_eval(gold_path: Path, prediction_path: Path, report_dir: Path) -> SemanticPlanSummaryReport`
- Produces: `write_json_report(report_dir: Path, evaluations: list[SemanticPlanSampleEvaluation], summary: SemanticPlanSummaryReport) -> Path`
- Produces: `write_markdown_report(report_dir: Path, summary: SemanticPlanSummaryReport) -> Path`

- [ ] **Step 1: Write failing runner tests**

Create `tests/semantic_plan/test_eval_runner.py`:

```python
import json
from pathlib import Path

import pytest

from app.semantic_plan.eval_runner import (
    load_gold_dataset,
    load_prediction_records,
    run_semantic_plan_eval,
)


def test_load_gold_dataset_rejects_invalid_gold_output(tmp_path: Path):
    gold_path = tmp_path / "gold.jsonl"
    gold_path.write_text(
        json.dumps(
            {
                "sample_id": "sp-gold-001",
                "input": "x",
                "output": {"action": "run_query", "intent": "chitchat"},
                "tags": ["bad"],
                "source": "human_gold",
                "review": {"review_status": "approved", "reviewer": "human", "notes": ""},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="gold dataset validation failed"):
        load_gold_dataset(gold_path)


def test_load_prediction_records_rejects_duplicate_sample_ids(tmp_path: Path):
    pred_path = tmp_path / "pred.jsonl"
    lines = [
        {"sample_id": "sp-gold-001", "raw_prediction": "{}", "prediction_source": "a"},
        {"sample_id": "sp-gold-001", "raw_prediction": "{}", "prediction_source": "b"},
    ]
    pred_path.write_text("\n".join(json.dumps(item) for item in lines) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate prediction sample_id"):
        load_prediction_records(pred_path)


def test_run_semantic_plan_eval_writes_json_and_markdown_reports(tmp_path: Path):
    gold_path = Path("training/semantic_plan/data/splits/dev_v1.jsonl")
    pred_path = Path("training/semantic_plan/eval/fixtures/gold_as_prediction_dev.jsonl")
    report_dir = tmp_path / "reports"

    summary = run_semantic_plan_eval(gold_path, pred_path, report_dir)

    assert summary.sample_count == 25
    assert summary.parse_valid_rate == 1.0
    assert (report_dir / "summary.json").exists()
    assert (report_dir / "summary.md").exists()


def test_run_semantic_plan_eval_records_missing_predictions(tmp_path: Path):
    gold_path = tmp_path / "gold.jsonl"
    pred_path = tmp_path / "pred.jsonl"
    gold_item = {
        "sample_id": "sp-gold-001",
        "input": "最近7天销售额",
        "output": {
            "action": "run_query",
            "intent": "data_query",
            "normalized_query": "最近7天销售额",
            "metrics": ["销售额"],
            "dimensions": [],
            "filters": [],
            "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
            "comparison": {"type": "none", "direction": None, "limit": None, "text": None},
            "missing_slots": [],
            "retrieval_queries": ["销售额", "最近7天"],
            "risk_flags": [],
            "confidence": 0.9,
            "reason": "x",
        },
        "tags": ["metric"],
        "source": "human_gold",
        "review": {"review_status": "approved", "reviewer": "human", "notes": ""},
    }
    gold_path.write_text(json.dumps(gold_item, ensure_ascii=False) + "\n", encoding="utf-8")
    pred_path.write_text("", encoding="utf-8")

    summary = run_semantic_plan_eval(gold_path, pred_path, tmp_path / "reports")

    assert summary.parse_valid_rate == 0.0
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```powershell
uv run pytest tests/semantic_plan/test_eval_runner.py -q
```

Expected: FAIL because runner does not exist.

- [ ] **Step 3: Implement runner and report writing**

Create `app/semantic_plan/eval_runner.py`:

```python
from __future__ import annotations

import json
from pathlib import Path

from app.semantic_plan.scoring import (
    SemanticPlanPredictionRecord,
    evaluate_prediction_record,
    summarize_evaluations,
)
from app.semantic_plan.types import SemanticPlan


def load_gold_dataset(path: Path) -> list[dict]:
    try:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        for row in rows:
            SemanticPlan.model_validate(row["output"])
        return rows
    except Exception as exc:
        raise ValueError(f"gold dataset validation failed: {exc}") from exc


def load_prediction_records(path: Path) -> dict[str, SemanticPlanPredictionRecord]:
    records: dict[str, SemanticPlanPredictionRecord] = {}
    if not path.exists():
        return records
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = SemanticPlanPredictionRecord.model_validate_json(line)
        if record.sample_id in records:
            raise ValueError(f"duplicate prediction sample_id: {record.sample_id}")
        records[record.sample_id] = record
    return records


def write_json_report(report_dir: Path, evaluations, summary) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "summary": summary.model_dump(),
        "evaluations": [item.model_dump() for item in evaluations],
    }
    path = report_dir / "summary.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_markdown_report(report_dir: Path, summary) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Semantic Plan Eval Summary",
        "",
        f"- Sample count: {summary.sample_count}",
        f"- Parse valid rate: {summary.parse_valid_rate}",
        f"- Schema valid rate: {summary.schema_valid_rate}",
        f"- Overall score: {summary.field_score_averages['overall']}",
        "",
        "## Worst Samples",
        "",
    ]
    lines.extend(f"- {sample_id}" for sample_id in summary.worst_sample_ids)
    path = report_dir / "summary.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run_semantic_plan_eval(gold_path: Path, prediction_path: Path, report_dir: Path):
    gold_rows = load_gold_dataset(gold_path)
    predictions = load_prediction_records(prediction_path)
    evaluations = [
        evaluate_prediction_record(
            sample_id=row["sample_id"],
            tags=row.get("tags", []),
            original_query=row["input"],
            gold_plan=SemanticPlan.model_validate(row["output"]),
            prediction=predictions.get(row["sample_id"]),
        )
        for row in gold_rows
    ]
    summary = summarize_evaluations(evaluations)
    write_json_report(report_dir, evaluations, summary)
    write_markdown_report(report_dir, summary)
    return summary
```

Modify `app/semantic_plan/__init__.py`:

```python
from app.semantic_plan.eval_runner import run_semantic_plan_eval
```

- [ ] **Step 4: Run runner tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_eval_runner.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```powershell
git add app/semantic_plan/__init__.py app/semantic_plan/eval_runner.py tests/semantic_plan/test_eval_runner.py
git commit -m "feat: add semantic plan eval runner"
```

---

### Task 4: Add Baseline Fixtures and Split-Aware Eval Assets

**Files:**
- Create: `training/semantic_plan/eval/fixtures/gold_as_prediction_dev.jsonl`
- Create: `training/semantic_plan/eval/fixtures/degraded_prediction_dev.jsonl`
- Create: `training/semantic_plan/eval/reports/.gitkeep`
- Modify: `tests/semantic_plan/test_eval_runner.py`

**Interfaces:**
- Consumes: fixed split files under `training/semantic_plan/data/splits/`
- Produces: deterministic baselines for perfect-score and degraded-score validation

- [ ] **Step 1: Generate perfect and degraded baseline fixtures**

Create `training/semantic_plan/eval/reports/.gitkeep` as an empty file.

Generate fixture files with this script:

```powershell
@'
import json
from pathlib import Path

dev_path = Path("training/semantic_plan/data/splits/dev_v1.jsonl")
fixture_dir = Path("training/semantic_plan/eval/fixtures")
fixture_dir.mkdir(parents=True, exist_ok=True)
rows = [json.loads(line) for line in dev_path.read_text(encoding="utf-8").splitlines() if line.strip()]

perfect = [
    {
        "sample_id": row["sample_id"],
        "raw_prediction": json.dumps(row["output"], ensure_ascii=False),
        "prediction_source": "gold_as_prediction",
    }
    for row in rows
]

degraded = []
for idx, row in enumerate(rows):
    output = row["output"]
    if idx == 0:
        raw_prediction = "{bad json"
    elif output["intent"] == "security_risk":
        clone = dict(output)
        clone["risk_flags"] = []
        raw_prediction = json.dumps(clone, ensure_ascii=False)
    elif output["metrics"]:
        clone = dict(output)
        clone["metrics"] = ["错误指标"]
        raw_prediction = json.dumps(clone, ensure_ascii=False)
    else:
        clone = dict(output)
        clone["action"] = "ask_clarification"
        clone["intent"] = "ambiguous_data_query"
        raw_prediction = json.dumps(clone, ensure_ascii=False)
    degraded.append(
        {
            "sample_id": row["sample_id"],
            "raw_prediction": raw_prediction,
            "prediction_source": "degraded_fixture",
        }
    )

for name, items in {
    "gold_as_prediction_dev.jsonl": perfect,
    "degraded_prediction_dev.jsonl": degraded,
}.items():
    (fixture_dir / name).write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in items) + "\n",
        encoding="utf-8",
    )
'@ | uv run python -
```

Expected: both fixture files exist under `training/semantic_plan/eval/fixtures/`.

- [ ] **Step 2: Add fixture baseline tests**

Append to `tests/semantic_plan/test_eval_runner.py`:

```python
def test_gold_as_prediction_fixture_scores_perfect(tmp_path: Path):
    summary = run_semantic_plan_eval(
        Path("training/semantic_plan/data/splits/dev_v1.jsonl"),
        Path("training/semantic_plan/eval/fixtures/gold_as_prediction_dev.jsonl"),
        tmp_path / "perfect_report",
    )

    assert summary.parse_valid_rate == 1.0
    assert summary.schema_valid_rate == 1.0
    assert summary.field_score_averages["overall"] == 1.0


def test_degraded_fixture_produces_visible_failures(tmp_path: Path):
    summary = run_semantic_plan_eval(
        Path("training/semantic_plan/data/splits/dev_v1.jsonl"),
        Path("training/semantic_plan/eval/fixtures/degraded_prediction_dev.jsonl"),
        tmp_path / "degraded_report",
    )

    assert summary.parse_valid_rate < 1.0
    assert summary.field_score_averages["overall"] < 1.0
    assert summary.failure_layer_counts["parse_invalid"] >= 1
```

- [ ] **Step 3: Run fixture tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_eval_runner.py -q
```

Expected: PASS.

- [ ] **Step 4: Commit**

Run:

```powershell
git add training/semantic_plan/eval/fixtures training/semantic_plan/eval/reports/.gitkeep tests/semantic_plan/test_eval_runner.py
git commit -m "test: add semantic plan eval baselines"
```

---

### Task 5: Run End-to-End Step 3 Verification Against Fixed Splits

**Files:**
- No new source files expected unless small Markdown report formatting fixes are required.

**Interfaces:**
- Consumes: all Step 3 APIs and fixed split files
- Produces: verified scorer boundary before any model-client or shadow-mode work begins

- [ ] **Step 1: Run full semantic plan unit tests**

Run:

```powershell
uv run pytest tests/semantic_plan -q
```

Expected: PASS.

- [ ] **Step 2: Run perfect baseline on dev split**

Run:

```powershell
@'
from pathlib import Path

from app.semantic_plan.eval_runner import run_semantic_plan_eval

summary = run_semantic_plan_eval(
    Path("training/semantic_plan/data/splits/dev_v1.jsonl"),
    Path("training/semantic_plan/eval/fixtures/gold_as_prediction_dev.jsonl"),
    Path("training/semantic_plan/eval/reports/dev_gold_baseline"),
)
print(summary.model_dump_json(indent=2))
'@ | uv run python -
```

Expected:

- `sample_count = 25`
- `parse_valid_rate = 1.0`
- `schema_valid_rate = 1.0`
- `overall = 1.0`

- [ ] **Step 3: Run degraded baseline on dev split**

Run:

```powershell
@'
from pathlib import Path

from app.semantic_plan.eval_runner import run_semantic_plan_eval

summary = run_semantic_plan_eval(
    Path("training/semantic_plan/data/splits/dev_v1.jsonl"),
    Path("training/semantic_plan/eval/fixtures/degraded_prediction_dev.jsonl"),
    Path("training/semantic_plan/eval/reports/dev_degraded_baseline"),
)
print(summary.model_dump_json(indent=2))
'@ | uv run python -
```

Expected:

- `parse_valid_rate < 1.0`
- `overall < 1.0`
- `failure_layer_counts.parse_invalid >= 1`

- [ ] **Step 4: Inspect report artifacts**

Run:

```powershell
Get-ChildItem training/semantic_plan/eval/reports -Recurse
```

Expected: JSON and Markdown reports exist for both baseline runs.

- [ ] **Step 5: Commit report-writer fixes if needed**

If Task 5 required small code fixes, run:

```powershell
git add app/semantic_plan tests/semantic_plan training/semantic_plan/eval
git commit -m "fix: finalize semantic plan scorer verification"
```

If no code changed, do not create an empty commit.

---

## Self-Review Checklist

Before marking Step 3 complete:

- [ ] Gold data is loaded from the fixed split files, not from ad hoc in-memory examples only.
- [ ] Malformed predictions fail per sample and remain visible in summary reports.
- [ ] Gold-as-prediction baseline scores perfectly.
- [ ] Degraded fixture baseline shows lower scores in the intended fields.
- [ ] Field-level averages, tag slices, failure layers, and worst samples are all reported.
- [ ] `security_risk` behavior is visible separately through tags and score slices.
- [ ] No runtime retrieval, LangGraph, training script, model client, or `extract_keywords` code changed.
- [ ] The user can explain why Step 3 is the evaluation gate before training and shadow mode.
