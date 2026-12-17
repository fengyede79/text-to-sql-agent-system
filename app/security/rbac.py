"""Enterprise RBAC & Row-Level Security (RLS) policy engine.

Enforces access control across retrieval, SQL safety, and execution:
1. Table-level allow/deny filtering before schema enters LLM context.
2. Column-level masking/exclusion (e.g. hiding PII columns from restricted roles).
3. Row-Level Security (RLS) predicate injection into SQL AST via sqlglot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class UserContext:
    """Authenticated caller identity and roles."""

    user_id: str = "anonymous"
    roles: tuple[str, ...] = ("analyst",)
    attributes: dict[str, Any] = field(default_factory=dict)

    @property
    def scope_key(self) -> str:
        role_part = ",".join(sorted(self.roles)) or "none"
        attr_part = ",".join(f"{k}={v}" for k, v in sorted(self.attributes.items()))
        return f"{role_part}|{attr_part}"


@dataclass(frozen=True)
class RolePolicy:
    """Declarative access policy for a role."""

    name: str
    allowed_tables: frozenset[str] | None = None  # None means all non-denied tables
    denied_tables: frozenset[str] = field(default_factory=frozenset)
    denied_columns: frozenset[str] = field(default_factory=frozenset)  # "table.col" or "col"
    # Mapping of table_name -> SQL WHERE predicate string (e.g. "region_name = '华东'")
    rls_predicates: dict[str, str] = field(default_factory=dict)


DEFAULT_POLICIES: dict[str, RolePolicy] = {
    "admin": RolePolicy(name="admin"),
    "analyst": RolePolicy(
        name="analyst",
        denied_columns=frozenset({"password", "id_card", "bank_card", "phone_plain"}),
    ),
    "regional_east": RolePolicy(
        name="regional_east",
        denied_columns=frozenset({"password", "id_card", "bank_card", "phone_plain"}),
        rls_predicates={"dim_region": "region_name = '华东'"},
    ),
    "guest": RolePolicy(
        name="guest",
        allowed_tables=frozenset({"dim_region", "dim_product", "dim_date", "fact_order"}),
        denied_tables=frozenset({"dim_customer"}),
        denied_columns=frozenset({"customer_id", "customer_name", "password"}),
    ),
}


class RBACPolicyEngine:
    """Evaluates table/column visibility and row-level predicates for a UserContext."""

    def __init__(
        self,
        policies: dict[str, RolePolicy] | None = None,
        *,
        enabled: bool = False,
    ) -> None:
        self.enabled = enabled
        self.policies = dict(DEFAULT_POLICIES if policies is None else policies)

    def _active_policies(self, user: UserContext | None) -> list[RolePolicy]:
        if not self.enabled or user is None:
            return []
        active = [self.policies[r] for r in user.roles if r in self.policies]
        return active or [self.policies.get("guest", RolePolicy(name="guest"))]

    def filter_table_infos(
        self,
        table_infos: list[dict[str, Any]],
        user: UserContext | None,
    ) -> list[dict[str, Any]]:
        """Filter schema context passed to SQL generation according to RBAC rules."""
        policies = self._active_policies(user)
        if not policies:
            return table_infos

        # Union of allowed tables across roles (None means unrestricted)
        has_unrestricted = any(p.allowed_tables is None for p in policies)
        allowed_union: set[str] = set()
        if not has_unrestricted:
            for p in policies:
                if p.allowed_tables:
                    allowed_union.update(p.allowed_tables)

        # Denied tables/columns apply unless all roles allow; conservative union for denies
        denied_tables = set().union(*(p.denied_tables for p in policies))
        denied_columns = set().union(*(p.denied_columns for p in policies))

        filtered: list[dict[str, Any]] = []
        for table in table_infos:
            tname = table.get("name", "")
            if tname in denied_tables:
                continue
            if not has_unrestricted and tname not in allowed_union:
                continue

            cols = [
                col
                for col in table.get("columns", [])
                if col.get("name", "") not in denied_columns
                and f"{tname}.{col.get('name', '')}" not in denied_columns
            ]
            filtered.append({**table, "columns": cols})
        return filtered

    def get_rls_predicates(self, user: UserContext | None) -> dict[str, str]:
        """Collect applicable table -> SQL predicate mappings for the caller."""
        policies = self._active_policies(user)
        if not policies:
            return {}
        predicates: dict[str, str] = {}
        for policy in policies:
            for table_name, expr in policy.rls_predicates.items():
                if table_name in predicates and predicates[table_name] != expr:
                    predicates[table_name] = f"({predicates[table_name]}) AND ({expr})"
                else:
                    predicates[table_name] = expr
        return predicates


def inject_rls_filters(
    sql: str,
    *,
    user: UserContext | None,
    policy_engine: RBACPolicyEngine | None,
    dialect: str = "mysql",
) -> tuple[str, list[str]]:
    """Inject Row-Level Security WHERE predicates into a SELECT AST using sqlglot.

    Returns ``(rewritten_sql, applied_predicates)``.
    """
    if not policy_engine or not policy_engine.enabled or user is None:
        return sql, []

    rls_map = policy_engine.get_rls_predicates(user)
    if not rls_map:
        return sql, []

    try:
        import sqlglot
        from sqlglot import exp
    except ImportError:
        return sql, []

    parsed = sqlglot.parse_one(sql, read=dialect)
    if not isinstance(parsed, exp.Select):
        return sql, []

    applied: list[str] = []
    for table in parsed.find_all(exp.Table):
        table_name = table.name
        if table_name not in rls_map:
            continue
        alias = table.alias_or_name
        raw_predicate = rls_map[table_name]
        pred_ast = sqlglot.parse_one(raw_predicate, read=dialect)
        # Qualify unqualified columns in predicate with table alias to avoid ambiguity in JOINs
        for col in pred_ast.find_all(exp.Column):
            if not col.table:
                col.set("table", exp.to_identifier(alias))
        parsed = parsed.where(pred_ast)
        applied.append(f"{alias}: {raw_predicate}")

    if not applied:
        return sql, []
    return parsed.sql(dialect=dialect), applied
