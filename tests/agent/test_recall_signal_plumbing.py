"""Tests for recall signal plumbing behavior."""

from app.agent.recall_result_types import ColumnRecallHit


def test_recall_hit_keeps_keyword_and_score_summary_fields():
    hit = ColumnRecallHit(
        entity_id="col-region",
        entity_name="region_name",
        score=0.88,
        payload={"table_id": "table-region"},
        matched_keywords=["区域", "华北地区"],
        match_count=2,
        score_history=[0.88, 0.73],
    )

    assert hit.matched_keywords == ["区域", "华北地区"]
    assert hit.match_count == 2
    assert hit.score_history == [0.88, 0.73]
