from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from app.core.log import logger


class ShadowRuntimeObserver(Protocol):
    async def observe(
        self, *, query_id: str, query: str, metadata: dict[str, Any]
    ) -> None: ...


class DisabledShadowRuntimeObserver:
    async def observe(
        self, *, query_id: str, query: str, metadata: dict[str, Any]
    ) -> None:
        return None


class FileShadowRuntimeObserver:
    def __init__(
        self,
        *,
        runner: Any,
        output_dir: Path | str,
        run_name: str,
    ) -> None:
        self.runner = runner
        self.output_dir = Path(output_dir)
        self.run_name = run_name

    async def observe(
        self, *, query_id: str, query: str, metadata: dict[str, Any]
    ) -> None:
        try:
            shadow_record = self.runner.run(query_id=query_id, input_text=query)
            shadow_payload = shadow_record.model_dump(mode="json")
            observer_error = None
        except Exception as exc:
            shadow_payload = None
            observer_error = str(exc)
            logger.bind(
                layer="runtime",
                action="semantic_plan_shadow_observer_failed",
                query_text=query,
                error_message=str(exc),
            ).warning("semantic plan shadow observer runner failed")

        record = {
            "query_id": query_id,
            "query": query,
            "run_name": self.run_name,
            "preflight_action": metadata.get("preflight_action"),
            "preflight_intent": metadata.get("preflight_intent"),
            "preflight_confidence": metadata.get("preflight_confidence"),
            "preflight_reason": metadata.get("preflight_reason"),
            "shadow": shadow_payload,
            "observer_error": observer_error,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        run_dir = self.output_dir / self.run_name
        run_dir.mkdir(parents=True, exist_ok=True)
        date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
        file_path = run_dir / f"runtime_shadow_{date_str}.jsonl"
        with file_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
