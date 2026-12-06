"""Bounded in-memory cache for catalogue search results. OWNER: lot « recherche ».

A catalogue search costs about one second (three YouTube Music shelves, sometimes a Deezer
reference). Typing the same query twice in a row must not pay that twice. Contract:

- `SearchCache(ttl=600, max_entries=500, clock=time.monotonic)`; `clock` is injectable so
  tests can advance time without sleeping.
- `get(key)` returns a deep copy of the stored value, or None on a miss or after ten minutes.
- `put(key, value)` stores a deep copy; the cache never exceeds `max_entries` and evicts the
  oldest entry first (insertion order).
- `check_revision(revision)` clears everything when the library revision changed.
- `stats()` -> {"size", "hits", "misses"} for tests and diagnostics.
- `make_key(query, limit, country=None)` -> (country, normalized query, limit). Case and extra
  spaces do not create a new entry. The limit is part of the identity because a response is
  sized by it; the country joins it when one is given (a catalogue market).

The caller never stores an error or an empty outage answer: `search_catalog` only calls `put`
after a complete result with candidates came back.
"""
from __future__ import annotations

import copy
import threading
import time
from collections import OrderedDict
from typing import Any, Callable

TTL_SECONDS = 10 * 60.0
MAX_ENTRIES = 500


def normalize_query(query: str | None) -> str:
    """Case- and whitespace-insensitive identity: '  Daft   Punk ' -> 'daft punk'."""
    return " ".join((query or "").split()).lower()


def make_key(query: str | None, limit: int = 10, country: str | None = None) -> tuple[str, str, int]:
    """Cache identity: market (when given), normalized query, requested limit."""
    market = (country or "").strip().lower()
    return market, normalize_query(query), max(1, int(limit))


class SearchCache:
    def __init__(self, ttl: float = TTL_SECONDS, max_entries: int = MAX_ENTRIES,
                 clock: Callable[[], float] | None = None):
        self.ttl = float(ttl)
        self.max_entries = max(1, int(max_entries))
        self.clock = clock or time.monotonic
        self._entries: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0
        self._revision: Any = None

    # ---------------------------------------------------------------- library revision
    def check_revision(self, revision: Any) -> bool:
        """Clear the cache when the library changed since the last search. True when cleared."""
        with self._lock:
            if self._revision is None:
                self._revision = revision
                return False
            if revision == self._revision:
                return False
            self._revision = revision
            self._entries.clear()
            return True

    # ---------------------------------------------------------------- entries
    def get(self, key: tuple):
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self._misses += 1
                return None
            expires_at, value = entry
            if self.clock() >= expires_at:
                del self._entries[key]
                self._misses += 1
                return None
            self._hits += 1
            return copy.deepcopy(value)

    def put(self, key: tuple, value: Any) -> None:
        now = self.clock()
        with self._lock:
            self._purge(now)
            if key in self._entries:
                del self._entries[key]
            while len(self._entries) >= self.max_entries:
                self._entries.popitem(last=False)
            self._entries[key] = (now + self.ttl, copy.deepcopy(value))

    def _purge(self, now: float) -> None:
        expired = [key for key, (expires_at, _) in self._entries.items() if expires_at <= now]
        for key in expired:
            del self._entries[key]

    def clear(self) -> None:
        """Drop every entry and forget the library revision (next search adopts a new one)."""
        with self._lock:
            self._entries.clear()
            self._revision = None

    def stats(self) -> dict[str, int]:
        with self._lock:
            self._purge(self.clock())
            return {"size": len(self._entries), "hits": self._hits, "misses": self._misses}
