"""SQL Tail Contract — 模型无关的 SQL 输出规范化与尾部合约。"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class SQLTailNormalizationResult:
    """normalize_sql_output 的返回结构。"""

    status: str
    normalized_sql: str
    reason: str
    raw_text: str


def _strip_sql_string_literals(text: str) -> str:
    """移除 SQL 字符串字面量内容，保留外部结构。"""
    result = []
    in_single = False
    i = 0
    while i < len(text):
        ch = text[i]
        if in_single:
            if ch == "'" and i + 1 < len(text) and text[i + 1] == "'":
                i += 2
                continue
            if ch == "'":
                in_single = False
            i += 1
            continue
        if ch == "'":
            in_single = True
            result.append("''")  # placeholder
            i += 1
            continue
        result.append(ch)
        i += 1
    return "".join(result)


def _looks_like_prose(text: str) -> bool:
    """检测文本中是否包含明显的自然语言解释内容。

    策略：
    1. 剥离字符串字面量后，按分号分割。
    2. 如果分号后有中文内容或英文解释短语 → 混合输出。
    3. 如果无分号且文本具有完整 SQL 结构（SELECT...FROM 或 WITH...SELECT）→ 接受。
    4. 否则检查中文或英文解释短语。
    """
    stripped = _strip_sql_string_literals(text)
    upper_stripped = stripped.upper()

    # 按分号分割，检查是否有 SQL 语句之后的额外内容
    # fail-closed: 分号后如果不是合法 SQL 语句则一律视为混合输出
    parts = stripped.split(";")
    if len(parts) > 1:
        after_semicolons = ";".join(parts[1:]).strip()
        if after_semicolons:
            # 分号后有内容 — 必须是合法 SQL 语句开头
            after_upper = after_semicolons.lstrip().upper()
            sql_statement_starts = (
                "SELECT ", "SELECT\n", "WITH ", "WITH\n",
                "INSERT ", "UPDATE ", "DELETE ",
                "CREATE ", "DROP ", "ALTER ",
            )
            if not any(after_upper.startswith(s) for s in sql_statement_starts):
                return True
        return False

    # 无分号 — 检查 SQL 结构特征
    has_select_from = bool(
        re.search(r'\bSELECT\b', upper_stripped) and re.search(r'\bFROM\b', upper_stripped)
    )
    has_with_select = bool(
        re.search(r'\bWITH\b', upper_stripped) and re.search(r'\bSELECT\b', upper_stripped)
    )
    if has_select_from or has_with_select:
        return False

    # 无完整 SQL 结构 — 检查自然语言信号
    if re.search(r'[\u4e00-\u9fff]', stripped):
        return True
    prose_patterns = [
        r'\bthis\s+query\b', r'\bthis\s+sql\b', r'\bthe\s+result\b',
        r'\bhere\s+is\b', r'\bexplained\b', r'\bexplanation\b',
        r'\bnote\s+that\b', r'\bplease\s+note\b', r'\byou\s+can\b',
        r'\bthe\s+above\b', r'\bas\s+follows\b',
    ]
    text_lower = stripped.lower()
    return any(re.search(p, text_lower) for p in prose_patterns)


def normalize_sql_output(raw_text: str) -> SQLTailNormalizationResult:
    """将模型原始输出规范化为单一 SQL 候选。

    status 取值:
    - accepted: 成功提取到唯一 SQL
    - empty_output: 空输入
    - non_sql_output: 不包含 SQL 内容
    - mixed_sql_and_explanation: SQL 与解释混合
    - multiple_sql_candidates: 多个 SQL 候选
    """
    text = (raw_text or "").strip()
    if not text:
        return SQLTailNormalizationResult("empty_output", "", "empty_output", raw_text)

    fence_count = text.count("```")

    # Case 1: 整个文本就是一个 ```sql ... ``` 代码块（仅一对 fence）
    if fence_count == 2 and text.startswith("```sql") and text.endswith("```"):
        inner = text.removeprefix("```sql").removesuffix("```").strip()
        return SQLTailNormalizationResult(
            "accepted", inner.rstrip(";"), "single_sql_block", raw_text
        )

    # Case 2: 包含多个 ``` 代码块（多个 SQL 候选）
    if fence_count >= 4:
        return SQLTailNormalizationResult(
            "multiple_sql_candidates", "", "multiple_blocks", raw_text
        )

    # Case 3: 存在 fence 但不满足 Case 1 的干净条件
    #   - 有 fence 说明模型试图用代码块包装 SQL
    #   - 如果不是 Case 1 的干净单块，说明有额外内容
    if fence_count > 0:
        return SQLTailNormalizationResult(
            "mixed_sql_and_explanation", "", "mixed_output", raw_text
        )

    # Case 4: 无 fence，以 SELECT/WITH 开头的纯文本
    upper = text.upper()
    if upper.startswith("SELECT ") or upper.startswith("SELECT\n") or upper.startswith("WITH ") or upper.startswith("WITH\n"):
        # 无 fence 且以 SQL 开头 — 检查是否混有自然语言解释
        # 多行排版（包括空行）的纯 SQL 是合法的
        if _looks_like_prose(text):
            return SQLTailNormalizationResult(
                "mixed_sql_and_explanation", "", "mixed_output", raw_text
            )
        return SQLTailNormalizationResult(
            "accepted", text.rstrip(";"), "plain_sql", raw_text
        )

    return SQLTailNormalizationResult(
        "non_sql_output", "", "non_sql_output", raw_text
    )


def is_contract_failure(status: str) -> bool:
    """判断规范化状态是否为合约失败。"""
    return status in (
        "empty_output",
        "non_sql_output",
        "mixed_sql_and_explanation",
        "multiple_sql_candidates",
    )


def build_tail_failure(stage: str, code: str, reason: str) -> dict[str, str]:
    """构建尾部失败的结构化字典。"""
    return {
        "sql_tail_failure_stage": stage,
        "sql_tail_failure_code": code,
        "sql_tail_failure_reason": reason,
    }
