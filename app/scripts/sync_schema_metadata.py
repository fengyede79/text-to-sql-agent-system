"""Automatic schema metadata discovery & sync script.

Connects to any SQLAlchemy-supported database (MySQL / PostgreSQL / SQLite),
introspects tables, columns, data types, comments, and sample enum values,
and exports a structured metadata snapshot ready for meta DB / Qdrant / ES indexing.

Usage:
    uv run python -m app.scripts.sync_schema_metadata --dry-run
    uv run python -m app.scripts.sync_schema_metadata --output logs/discovered_schema.json
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class DiscoveredColumn:
    name: str
    data_type: str
    nullable: bool
    comment: str = ""
    sample_values: list[Any] = field(default_factory=list)


@dataclass
class DiscoveredTable:
    name: str
    comment: str = ""
    columns: list[DiscoveredColumn] = field(default_factory=list)


def discover_schema(
    database_url: str,
    *,
    sample_limit: int = 8,
    include_tables: set[str] | None = None,
) -> list[DiscoveredTable]:
    """Introspect a relational database via SQLAlchemy Inspector."""
    from sqlalchemy import create_engine, inspect, text

    engine = create_engine(database_url)
    inspector = inspect(engine)
    tables: list[DiscoveredTable] = []

    with engine.connect() as conn:
        for table_name in sorted(inspector.get_table_names()):
            if include_tables and table_name not in include_tables:
                continue
            table_comment = (inspector.get_table_comment(table_name) or {}).get("text") or ""
            cols: list[DiscoveredColumn] = []
            for col in inspector.get_columns(table_name):
                col_name = col["name"]
                col_type = str(col["type"])
                samples: list[Any] = []
                # Sample distinct values for low-cardinality string/enum columns
                if any(t in col_type.lower() for t in ("char", "text", "enum", "str")):
                    try:
                        res = conn.execute(
                            text(
                                f"SELECT DISTINCT `{col_name}` FROM `{table_name}` "
                                f"WHERE `{col_name}` IS NOT NULL LIMIT {int(sample_limit)}"
                            )
                        )
                        samples = [row[0] for row in res.fetchall()]
                    except Exception:
                        samples = []

                cols.append(
                    DiscoveredColumn(
                        name=col_name,
                        data_type=col_type,
                        nullable=bool(col.get("nullable", True)),
                        comment=str(col.get("comment") or ""),
                        sample_values=samples,
                    )
                )
            tables.append(DiscoveredTable(name=table_name, comment=table_comment, columns=cols))

    engine.dispose()
    return tables


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-discover DW schema metadata")
    parser.add_argument(
        "--database-url",
        default=None,
        help="Sync SQLAlchemy URL (defaults to app_config.db_dw via pymysql)",
    )
    parser.add_argument("--sample-limit", type=int, default=8)
    parser.add_argument("--output", default="logs/discovered_schema.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    db_url = args.database_url
    if not db_url:
        from app.conf.app_config import app_config

        cfg = app_config.db_dw
        db_url = (
            f"mysql+pymysql://{cfg.user}:{cfg.password}"
            f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
        )

    tables = discover_schema(db_url, sample_limit=args.sample_limit)
    payload = [asdict(t) for t in tables]

    if args.dry_run:
        print(json.dumps({"table_count": len(payload), "tables": [t["name"] for t in payload]}, ensure_ascii=False, indent=2))
        return

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Exported {len(payload)} tables to {out_path}")


if __name__ == "__main__":
    main()
