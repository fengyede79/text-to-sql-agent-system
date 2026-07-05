# SQL AST Safety Check Design

## Goal

Add a hard SQL safety gate before any generated SQL reaches database validation
or execution.

This layer should move the project from "the database can parse this SQL" to
"the system allows this SQL to be considered for execution."

The first version should enforce:

- only one SQL statement
- only `SELECT` or `WITH ... SELECT`
- no DDL or DML
- no multi-statement execution
- no file or variable side effects
- table whitelist validation
- column whitelist validation
- default `LIMIT` injection
- maximum `LIMIT` clamping

## Context

The current SQL tail already has:

```text
generate_sql
-> validate_sql
-> run_sql
-> classify_sql_failure
-> correct_sql
-> finalize_sql_result
```

`validate_sql` currently delegates to the database through `EXPLAIN`. That is
useful for syntax and execution feasibility, but it is not a safety policy.

The missing layer is a deterministic policy gate:

```text
generate_sql
-> check_sql_safety
-> validate_sql
-> run_sql
```

`check_sql_safety` should reject unsafe SQL before it touches the database.

## Non-Goals

This phase will not:

- build a semantic SQL judge
- decide whether the SQL answers the user correctly
- replace database `EXPLAIN` validation
- generate or repair SQL with an LLM
- implement row-level permissions
- support write operations
- allow stored procedures
- allow multiple result sets

This phase is a hard syntactic and schema-policy gate.

## Parser Choice

Use `sqlglot`.

Reasons:

- supports MySQL dialect parsing
- exposes a real AST
- can identify statement types, table references, column references, and limits
- can serialize rewritten SQL
- avoids brittle string and regex-only validation

`sqlglot.parse(...)` is the source of truth for statement count and root
statement type. Lightweight string scanning is allowed only for comment marker
detection, and it must ignore markers inside quoted string literals.

## Safety Rules

### Single Statement Only

The safety checker must reject:

```sql
SELECT * FROM fact_order; SELECT * FROM dim_product;
```

It must also reject statements where trailing content remains after parsing.

Implementation rule: parse the SQL first and reject when the parsed statement
list contains anything other than exactly one statement. Do not maintain a
separate semicolon-counting policy as a second source of truth.

### SELECT Only

Allowed roots:

- `SELECT`
- `WITH` whose final expression is `SELECT`

Rejected roots include:

- `INSERT`
- `UPDATE`
- `DELETE`
- `CREATE`
- `DROP`
- `ALTER`
- `TRUNCATE`
- `MERGE`
- `REPLACE`
- `CALL`
- `LOAD`
- `SET`
- `USE`

### No Side Effects

Reject known side-effect patterns:

- `SELECT ... INTO`
- `INTO OUTFILE`
- `INTO DUMPFILE`
- `LOAD DATA`
- user variable assignment
- database-changing functions if sqlglot exposes them as unsafe nodes

### No Multi-Statement Or Comment Obfuscation

Reject:

- semicolon-separated multiple statements
- non-trailing semicolons
- block comments
- line comments

Comment rejection should be string-literal aware. For example,
`WHERE name = 'A--B'` must not be rejected as a comment. The first version can
use a small deterministic scanner that tracks single quotes, double quotes, and
backtick identifiers, then rejects `--`, `#`, `/*`, or `*/` only outside those
quoted regions.

### Table Whitelist

Allowed table names come from `state["table_infos"]`.

Every table referenced by the AST must be in this whitelist.

If a query references a table alias, resolve the alias back to the whitelisted
table name before column validation.

### Column Whitelist

Allowed columns come from `state["table_infos"][*]["columns"]`.

Validation rules:

- qualified columns such as `dim_product.product_name` must exist on that table
- alias-qualified columns such as `p.product_name` must resolve through table
  alias `p`
- unqualified columns are allowed only when the column name exists on exactly one
  whitelisted table
- `*` is rejected in version 1
- unknown columns are rejected

### LIMIT Policy

If the SQL has no limit, inject a default limit.

If the SQL has a limit above the maximum allowed limit, clamp it.

Recommended defaults:

```text
default_limit = 200
max_limit = 1000
```

Aggregation queries returning a single row may still receive a `LIMIT`; this is
acceptable and simpler for version 1.

## State Design

Add:

- `sql_safety_result`
- `sql_safety_status`
- `sql_safety_violations`
- `sql_safety_warnings`

Recommended structure:

```python
class SQLSafetyResultState(TypedDict):
    is_safe: bool
    normalized_sql: str
    violations: list[str]
    warnings: list[str]
    rewritten: bool
    safety_summary: str
```

`current_sql` should be updated to `normalized_sql` when the safety check
passes. That allows `validate_sql` and `run_sql` to consume the rewritten SQL
with injected or clamped `LIMIT`.

## Node Responsibility

### `check_sql_safety`

Inputs:

- `current_sql` or `sql`
- `table_infos`
- configured `default_limit`
- configured `max_limit`

Outputs on success:

- `current_sql = normalized_sql`
- `sql_safety_result.is_safe = True`
- warnings if SQL was rewritten

Outputs on failure:

- `sql_safety_result.is_safe = False`
- `sql_failure_class = "sql_safety_error"`
- `sql_failure_detail`
- `error`

The node should not raise for policy failures. It should write structured state
so the graph can route to the existing failure classification or recovery path.

## Graph Integration

Change:

```text
generate_sql -> validate_sql
correct_sql -> validate_sql
```

to:

```text
generate_sql -> check_sql_safety
correct_sql -> check_sql_safety
check_sql_safety -> validate_sql if safe
check_sql_safety -> classify_sql_failure if unsafe
```

Safety is a fixed precondition for every SQL candidate, including both first
generation and repaired SQL from the correction loop. No SQL-producing node may
route directly to `validate_sql`.

If Recovery Agent is already implemented, unsafe SQL can eventually trigger
recovery. Before Recovery Agent is implemented, unsafe SQL should still flow into
the bounded SQL correction/finalization path as a retryable SQL failure only
when the classifier marks it retryable.

## Configuration

Add:

```yaml
sql_safety:
  enabled: true
  default_limit: 200
  max_limit: 1000
  reject_comments: true
  reject_select_star: true
```

## Testing Strategy

Unit tests should cover:

- single SELECT passes
- missing LIMIT is injected
- oversized LIMIT is clamped
- multiple statements fail
- DDL/DML fails
- comments fail when `reject_comments` is true
- `SELECT *` fails
- unknown table fails
- unknown column fails
- alias-qualified valid columns pass
- unqualified ambiguous column fails

Graph tests should cover:

- safe SQL proceeds to `validate_sql`
- unsafe SQL does not call database validation
- repaired SQL from `correct_sql` returns to `check_sql_safety`
- safety failure writes structured state

## Acceptance Criteria

This phase is complete when:

- generated SQL passes through AST safety before database validation
- only one read-only SELECT statement can continue
- unsafe operations are blocked without touching the database
- table and column references are checked against retrieved schema context
- missing or oversized limits are normalized
- safety failures are structured and observable
- existing SQL correction and recovery paths can consume safety failures
