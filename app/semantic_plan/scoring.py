from __future__ import annotations

from collections import defaultdict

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


class TagMetricSummary(BaseModel):
    sample_count: int
    overall: float
    parse_valid_rate: float


class SecuritySliceSummary(BaseModel):
    sample_count: int
    overall: float
    action_intent_accuracy: float
    risk_flag_accuracy: float
    parse_valid_rate: float


class SemanticPlanSummaryReport(BaseModel):
    sample_count: int
    parse_valid_rate: float
    schema_valid_rate: float
    action_intent_accuracy: float
    field_score_averages: dict[str, float]
    tag_metrics: dict[str, TagMetricSummary]
    security_summary: SecuritySliceSummary | None = None
    failure_layer_counts: dict[str, int]
    worst_sample_ids: list[str]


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
    if not gold_terms and not pred_terms:
        return 1.0
    if not pred_terms:
        return 0.0
    valid_pred_terms = [
        term
        for term in pred_terms
        if term in gold_terms
        or any(term in item or item in term for item in gold_terms if len(item) >= 2)
    ]
    coverage = (
        1.0
        if not gold_terms
        else len(
            {
                term
                for term in gold_terms
                if any(
                    term == pred_term or term in pred_term or pred_term in term
                    for pred_term in pred_terms
                    if len(pred_term) >= 2
                )
            }
        )
        / len(gold_terms)
    )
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
    from app.semantic_plan.validator import parse_semantic_plan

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
        tag: TagMetricSummary(
            sample_count=len(items),
            overall=round(sum(item.scores.overall for item in items) / len(items), 4),
            parse_valid_rate=round(sum(1 for item in items if item.parse_valid) / len(items), 4),
        )
        for tag, items in tag_buckets.items()
    }
    security_items = [
        item for item in evaluations
        if item.scores.security_behavior is not None
    ]
    security_summary: SecuritySliceSummary | None = None
    if security_items:
        sec_n = len(security_items)
        security_summary = SecuritySliceSummary(
            sample_count=sec_n,
            overall=round(sum(item.scores.overall for item in security_items) / sec_n, 4),
            action_intent_accuracy=round(
                sum(item.scores.action_intent for item in security_items) / sec_n, 4,
            ),
            risk_flag_accuracy=round(
                sum(item.scores.risk_flags for item in security_items) / sec_n, 4,
            ),
            parse_valid_rate=round(
                sum(1 for item in security_items if item.parse_valid) / sec_n, 4,
            ),
        )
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
        security_summary=security_summary,
        failure_layer_counts=failure_layer_counts,
        worst_sample_ids=[item.sample_id for item in worst],
    )
