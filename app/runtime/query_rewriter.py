"""Multi-turn query rewriter for clarification closure and BI drill-down follow-ups."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.runtime.session_store import SessionTurn


@dataclass(frozen=True)
class QueryRewriteResult:
    raw_query: str
    effective_query: str
    rewritten: bool
    rewrite_mode: str  # none | clarification_merge | followup_drilldown
    anchor_query: str | None = None


_FOLLOWUP_PREFIXES = (
    "再",
    "换成",
    "改成",
    "只看",
    "只要",
    "仅看",
    "加上",
    "去掉",
    "排除",
    "那",
    "其中",
    "按",
    "对比",
    "同比",
    "环比",
    "前",
    "倒数",
    "升序",
    "降序",
)

_PRONOUN_MARKERS = ("这些", "它们", "上面", "刚才", "刚才那个", "这个", "那个", "该")

_SELF_CONTAINED_STARTERS = (
    "统计",
    "查询",
    "查看",
    "计算",
    "列出",
    "展示",
    "帮我查",
    "请统计",
    "请查询",
)

_SHORT_FILTER_PATTERN = re.compile(r"^[\u4e00-\u9fa5A-Za-z0-9_\-\s]{1,18}$")


def _looks_like_followup(query: str) -> bool:
    stripped = query.strip()
    if not stripped:
        return False
    if any(stripped.startswith(prefix) for prefix in _FOLLOWUP_PREFIXES):
        return True
    if any(marker in stripped for marker in _PRONOUN_MARKERS):
        return True
    # Very short answer without an analytical verb (e.g. "华东地区", "2025年第一季度")
    if (
        len(stripped) <= 14
        and _SHORT_FILTER_PATTERN.match(stripped)
        and not any(stripped.startswith(s) for s in _SELF_CONTAINED_STARTERS)
    ):
        return True
    return False


def rewrite_query_with_history(
    query: str,
    history: list[SessionTurn],
) -> QueryRewriteResult:
    """Resolve conversational references and close clarification loops deterministically."""

    cleaned = " ".join(query.strip().split())
    if not cleaned or not history:
        return QueryRewriteResult(
            raw_query=cleaned,
            effective_query=cleaned,
            rewritten=False,
            rewrite_mode="none",
        )

    last_turn = history[-1]

    # Case 1: Previous turn asked for clarification -> merge user reply with original question
    if last_turn.action == "ask_clarification":
        anchor = last_turn.effective_query or last_turn.raw_query
        if cleaned != anchor:
            merged = f"{anchor}（补充条件：{cleaned}）"
            return QueryRewriteResult(
                raw_query=cleaned,
                effective_query=merged,
                rewritten=True,
                rewrite_mode="clarification_merge",
                anchor_query=anchor,
            )

    # Case 2: Previous turn was a data query and current query looks like a follow-up drill-down
    last_data_turn = next(
        (turn for turn in reversed(history) if turn.action == "run_query"),
        None,
    )
    if last_data_turn is not None and _looks_like_followup(cleaned):
        anchor = last_data_turn.effective_query or last_data_turn.raw_query
        merged = f"基于上一轮查询「{anchor}」，进一步要求：{cleaned}"
        return QueryRewriteResult(
            raw_query=cleaned,
            effective_query=merged,
            rewritten=True,
            rewrite_mode="followup_drilldown",
            anchor_query=anchor,
        )

    return QueryRewriteResult(
        raw_query=cleaned,
        effective_query=cleaned,
        rewritten=False,
        rewrite_mode="none",
    )
