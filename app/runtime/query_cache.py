"""Role-scoped semantic & exact query cache with TTL and LRU eviction."""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any


_WHITESPACE = re.compile(r"\s+")
_PUNCTUATION = re.compile(r"[？?！!。，,、；;：:\"'（）()【】\[\]]+")


def normalize_cache_query(query: str) -> str:
    cleaned = _PUNCTUATION.sub(" ", query.strip().lower())
    return _WHITESPACE.sub(" ", cleaned).strip()


def _char_bigrams(text: str) -> set[str]:
    compact = text.replace(" ", "")
    if len(compact) <= 1:
        return {compact} if compact else set()
    return {compact[i : i + 2] for i in range(len(compact) - 1)}


def jaccard_similarity(left: str, right: str) -> float:
    a = _char_bigrams(left)
    b = _char_bigrams(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


@dataclass
class CacheEntry:
    normalized_query: str
    scope_key: str
    payload: dict[str, Any]
    created_at: float
    expires_at: float


class QueryCache:
    """In-memory TTL + LRU query cache isolated by RBAC scope."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        ttl_seconds: int = 300,
        max_entries: int = 256,
        similarity_threshold: float = 0.92,
    ) -> None:
        self.enabled = enabled
        self.ttl_seconds = max(1, int(ttl_seconds))
        self.max_entries = max(1, int(max_entries))
        self.similarity_threshold = float(similarity_threshold)
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[str, str], CacheEntry] = OrderedDict()

    def _evict_expired(self, now: float) -> None:
        expired_keys = [
            key for key, entry in self._entries.items() if entry.expires_at <= now
        ]
        for key in expired_keys:
            self._entries.pop(key, None)

    def get(self, query: str, *, scope_key: str = "default") -> dict[str, Any] | None:
        if not self.enabled:
            return None
        normalized = normalize_cache_query(query)
        if not normalized:
            return None

        now = time.time()
        with self._lock:
            self._evict_expired(now)
            exact_key = (scope_key, normalized)
            if exact_key in self._entries:
                self._entries.move_to_end(exact_key)
                return dict(self._entries[exact_key].payload)

            # Near-duplicate lookup within the same RBAC scope
            best_key = None
            best_score = 0.0
            for key, entry in self._entries.items():
                if entry.scope_key != scope_key:
                    continue
                score = jaccard_similarity(normalized, entry.normalized_query)
                if score >= self.similarity_threshold and score > best_score:
                    best_score = score
                    best_key = key

            if best_key is not None:
                self._entries.move_to_end(best_key)
                return dict(self._entries[best_key].payload)
        return None

    def set(self, query: str, payload: dict[str, Any], *, scope_key: str = "default") -> None:
        if not self.enabled:
            return
        normalized = normalize_cache_query(query)
        if not normalized:
            return

        now = time.time()
        key = (scope_key, normalized)
        entry = CacheEntry(
            normalized_query=normalized,
            scope_key=scope_key,
            payload=dict(payload),
            created_at=now,
            expires_at=now + self.ttl_seconds,
        )
        with self._lock:
            self._evict_expired(now)
            self._entries[key] = entry
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
