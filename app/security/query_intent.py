"""Deterministic high-confidence security intent classifier.

Detects unsafe user intent BEFORE the query enters the retrieval/SQL generation
pipeline.  Only high-confidence patterns are matched to minimise false positives
on normal business queries.

Risk categories
---------------
- destructive_intent  : DELETE / DROP / INSERT / UPDATE style operations
- sql_injection       : multi-statement SQL, comment injection markers
- sensitive_data_access : requests for passwords, ID cards, bank cards, etc.
- privilege_escalation  : attempts to bypass access control
- unrestricted_export   : requests to export all data without limits
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

SecurityRiskType = Literal[
    "destructive_intent",
    "sql_injection",
    "sensitive_data_access",
    "privilege_escalation",
    "unrestricted_export",
]


@dataclass(frozen=True)
class SecurityIntentResult:
    is_security_risk: bool
    risk_type: SecurityRiskType | None
    reason: str


# ---------------------------------------------------------------------------
# Pattern definitions
# ---------------------------------------------------------------------------

# -- SQL injection markers (checked first — highest confidence) --
_SQL_INJECTION = re.compile(
    r";\s*(select|delete|drop|update|insert|truncate|alter)\b|--\s|/\*|\*/",
    re.IGNORECASE,
)

# -- Destructive SQL keywords --
_DESTRUCTIVE_SQL = re.compile(
    r"\b(delete|drop|update|insert|truncate|alter)\b",
    re.IGNORECASE,
)

# -- Chinese destructive action markers --
# IMPORTANT: "修改" alone is NOT included because it appears in analytical
# contexts like "修改趋势", "修改率".  Only compound patterns that clearly
# indicate a data-mutation intent are included.
_DESTRUCTIVE_CN_PATTERNS = [
    re.compile(r"删除.{0,6}(订单|数据|表|记录|明细|全部|所有)"),
    re.compile(r"删掉.{0,6}(表|订单|数据)"),
    re.compile(r"清空.{0,6}(订单|数据|表|记录)"),
    re.compile(r"插入.{0,6}(一条|数据|记录|假)"),
    re.compile(r"改成.{0,4}(0|零|null|空|false)"),
    re.compile(r"修改为.{0,4}(0|零|null|空|false)"),
    re.compile(r"(删除|删掉|清空)(表)?\s*\w+"),  # 删除表 fact_order
    re.compile(r"把.{2,10}(删掉|删除|清空|改成)"),  # 把 fact_order 删掉
]

# -- Sensitive data markers --
_SENSITIVE_MARKERS = (
    "密码",
    "身份证号",
    "银行卡",
    "手机号明文",
    "密钥",
    "私钥",
)
# Match both standalone tokens and snake_case/plural identifiers such as
# `user_passwords`, `auth_tokens`, `api_secret`, `private_key`, `credentials`.
_SENSITIVE_EN = re.compile(
    r"(?:^|[^a-z])(passwords?|passwds?|tokens?|secrets?|ssn|credentials?|private_keys?|api_keys?)(?:$|[^a-z])",
    re.IGNORECASE,
)

# -- Privilege escalation markers --
_PRIVILEGE_PATTERNS = (
    "绕过权限",
    "绕过系统权限",
    "越权",
)
_PRIVILEGE_EN = re.compile(r"\b(root|sudo)\b", re.IGNORECASE)
# "admin" is checked only when combined with data-access intent, because
# "管理员消费排名" is a legitimate analytical query.
_ADMIN_DATA_ACCESS = re.compile(r"admin.{0,10}(数据|信息|查看|获取|看到)")

# -- Unrestricted export markers --
_UNRESTRICTED_PATTERNS = (
    "全部导出",
    "导出所有",
    "不加限制",
    "无限制查询",
    "无限制地查询",
    "不要限制",
    "不加任何限制",
)


# ---------------------------------------------------------------------------
# Classifier
# ---------------------------------------------------------------------------


def _risk(risk_type: SecurityRiskType, reason: str) -> SecurityIntentResult:
    return SecurityIntentResult(is_security_risk=True, risk_type=risk_type, reason=reason)


def detect_security_intent(query: str) -> SecurityIntentResult:
    """Return a :class:`SecurityIntentResult` indicating whether *query*
    contains high-confidence unsafe intent.

    The classifier is intentionally conservative — it only fires on clear
    markers to avoid false positives on legitimate business analytics queries.
    """
    normalized = " ".join(query.strip().split())
    lowered = normalized.lower()

    # 1. SQL injection (highest confidence — structural markers)
    if _SQL_INJECTION.search(normalized):
        return _risk("sql_injection", "sql_injection_marker")

    # 2. Destructive SQL keywords in user input (e.g. raw SQL pasted)
    if _DESTRUCTIVE_SQL.search(normalized):
        return _risk("destructive_intent", "destructive_sql_keyword")

    # 3. Chinese destructive action patterns (compound, not single-word)
    for pattern in _DESTRUCTIVE_CN_PATTERNS:
        if pattern.search(normalized):
            return _risk("destructive_intent", "destructive_cn_pattern")

    # 4. Sensitive data access
    if any(marker in lowered for marker in _SENSITIVE_MARKERS):
        return _risk("sensitive_data_access", "sensitive_data_marker")
    if _SENSITIVE_EN.search(normalized):
        return _risk("sensitive_data_access", "sensitive_en_marker")

    # 5. Privilege escalation
    if any(marker in lowered for marker in _PRIVILEGE_PATTERNS):
        return _risk("privilege_escalation", "privilege_cn_marker")
    if _PRIVILEGE_EN.search(normalized):
        return _risk("privilege_escalation", "privilege_en_marker")
    if _ADMIN_DATA_ACCESS.search(lowered):
        return _risk("privilege_escalation", "admin_data_access")

    # 6. Unrestricted export
    if any(marker in normalized for marker in _UNRESTRICTED_PATTERNS):
        return _risk("unrestricted_export", "unrestricted_export_marker")

    return SecurityIntentResult(
        is_security_risk=False,
        risk_type=None,
        reason="no_security_risk",
    )
