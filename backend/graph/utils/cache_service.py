"""
Cache Service
In-memory TTL cache for LLM and embedding calls.

The pipeline caches by exact input: a hash of the function name and its
arguments. Re-analysing the same CV, or embedding the same profile text, then
skips the API call.

Fuzzy lookup (RapidFuzz similarity between input texts) is available but off
by default. It is not safe for CV parsing: two CVs built from the same
template can be >95% similar while belonging to different people, and a fuzzy
hit would return the first person's name and contact details to the second.
"""

import hashlib
import json
import time
from typing import Any, Optional, Dict
from functools import wraps


# ═══════════════════════════════════════════════════════════
# 1. IN-MEMORY CACHE
# ═══════════════════════════════════════════════════════════

class InMemoryCache:
    """
    In-memory cache with TTL and a size limit (oldest entry evicted first).

    Entries are lost when the process restarts; use Redis or similar if the
    API runs on more than one worker.

    Usage:
        cache = InMemoryCache(ttl=3600)
        cache.set("key", {"data": "value"})
        cache.get("key")  # -> {"data": "value"}
    """

    def __init__(self, ttl: int = 3600, max_size: int = 500):
        """
        Args:
            ttl: Time to live in seconds
            max_size: Maximum number of entries
        """
        self._store: Dict[str, Dict] = {}
        self._ttl = ttl
        self._max_size = max_size
        self._stats = {"hits": 0, "fuzzy_hits": 0, "misses": 0, "evictions": 0}

    def _make_key(self, *args, **kwargs) -> str:
        """Build a deterministic key from the inputs."""
        raw = json.dumps({"args": args, "kwargs": kwargs}, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def _is_expired(self, entry: Dict) -> bool:
        return time.time() - entry["timestamp"] > self._ttl

    def get(
        self,
        key: str,
        original_args: tuple = None,
        fuzzy_threshold: float = 0.95,
    ) -> Optional[Any]:
        """
        Return the cached value, or None on a miss or an expired entry.

        If original_args is given and the key is not found, look for a stored
        entry whose first long string argument is at least fuzzy_threshold
        similar (RapidFuzz ratio).
        """
        entry = self._store.get(key)

        if entry is not None and self._is_expired(entry):
            del self._store[key]
            self._stats["evictions"] += 1
            entry = None

        if entry is None and original_args is not None:
            entry = self._fuzzy_lookup(original_args, fuzzy_threshold)
            if entry is not None:
                self._store[key] = entry
                self._stats["hits"] += 1
                self._stats["fuzzy_hits"] += 1
                return entry["value"]

        if entry is None:
            self._stats["misses"] += 1
            return None

        self._stats["hits"] += 1
        return entry["value"]

    def _fuzzy_lookup(self, original_args: tuple, threshold: float) -> Optional[Dict]:
        """Linear scan for a stored entry with a similar text argument."""
        search_text = next(
            (arg for arg in original_args if isinstance(arg, str) and len(arg) > 20), None
        )
        if not search_text:
            return None
        try:
            from rapidfuzz import fuzz
        except ImportError:
            return None

        for stored in list(self._store.values()):
            if self._is_expired(stored):
                continue
            stored_text = next(
                (arg for arg in stored.get("original_args", []) if isinstance(arg, str) and len(arg) > 20),
                None,
            )
            if stored_text and fuzz.ratio(search_text, stored_text) / 100.0 >= threshold:
                return stored
        return None

    def set(self, key: str, value: Any, original_args: tuple = None) -> None:
        """Store a value, evicting the oldest entry when full."""
        if key not in self._store and len(self._store) >= self._max_size:
            oldest_key = min(self._store, key=lambda k: self._store[k]["timestamp"])
            del self._store[oldest_key]
            self._stats["evictions"] += 1

        self._store[key] = {
            "value": value,
            "timestamp": time.time(),
            "original_args": original_args or [],
        }

    def clear(self) -> None:
        """Remove all entries."""
        self._store.clear()

    def get_stats(self) -> Dict:
        """Hit/miss counters and current size."""
        total = self._stats["hits"] + self._stats["misses"]
        hit_rate = self._stats["hits"] / total if total > 0 else 0.0

        return {
            "hits": self._stats["hits"],
            "fuzzy_hits": self._stats["fuzzy_hits"],
            "misses": self._stats["misses"],
            "evictions": self._stats["evictions"],
            "hit_rate": round(hit_rate, 2),
            "size": len(self._store),
            "max_size": self._max_size,
        }


# ═══════════════════════════════════════════════════════════
# 2. CACHE INSTANCES (one per call type)
# ═══════════════════════════════════════════════════════════

cv_parse_cache = InMemoryCache(ttl=7200, max_size=100)       # 2 hours
skill_extract_cache = InMemoryCache(ttl=7200, max_size=200)  # 2 hours
embedding_cache = InMemoryCache(ttl=86400, max_size=1000)    # 24 hours
gap_analysis_cache = InMemoryCache(ttl=7200, max_size=200)   # 2 hours


# ═══════════════════════════════════════════════════════════
# 3. DECORATOR
# ═══════════════════════════════════════════════════════════

def cached(cache_instance: InMemoryCache, fuzzy: bool = False):
    """
    Cache a function's return value by its arguments.

    Args:
        cache_instance: Cache to store results in
        fuzzy: Also accept a near-duplicate text argument (see module
            docstring for why this is off by default)

    Usage:
        @cached(embedding_cache)
        def generate_embedding(text: str): ...
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            key = cache_instance._make_key(func.__name__, *args, **kwargs)

            cached_result = cache_instance.get(key, original_args=args if fuzzy else None)
            if cached_result is not None:
                return cached_result

            result = func(*args, **kwargs)
            cache_instance.set(key, result, original_args=args)
            return result

        return wrapper
    return decorator


# ═══════════════════════════════════════════════════════════
# 4. STATS
# ═══════════════════════════════════════════════════════════

def get_all_cache_stats() -> Dict:
    """Stats for every cache instance."""
    return {
        "cv_parse": cv_parse_cache.get_stats(),
        "skill_extract": skill_extract_cache.get_stats(),
        "embedding": embedding_cache.get_stats(),
        "gap_analysis": gap_analysis_cache.get_stats(),
    }
