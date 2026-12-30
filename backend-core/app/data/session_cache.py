"""Small in-memory cache for "who owns this token" answers (#258, US 104).

Why: every protected request asks Supabase Auth (/auth/v1/user) who the caller is. Under load
that remote call is the bottleneck. A very short cache removes most of those calls.

Safety rules (fail closed):
* The key is SHA-256 of the token: the raw token is never kept in memory.
* Only SUCCESSFUL answers are stored. A 401/403/error is never cached, so a rejected token is
  asked again every time and a cached "yes" can never turn a "no" into a "yes".
* An entry lives at most SESSION_CACHE_TTL_SECONDS (default 30; 0 turns the cache off) and
  never longer than the token itself (the caller passes the token's remaining life), so the
  cache can never extend a token or a 2FA code that has expired.
* Size is bounded (SESSION_CACHE_MAX_ENTRIES, default 1000); the oldest entry goes first.
* invalidate(token) / clear() drop entries at once (sign-out, account blocked).
  Role and status are NOT cached at all: they are read from `profiles` on every request,
  so blocking an account takes effect immediately; only "who is this token" is cached.
"""
import hashlib
import os
import threading
import time
from collections import OrderedDict

DEFAULT_TTL_SECONDS = 30
DEFAULT_MAX_ENTRIES = 1000


def _env_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, ""))
    except ValueError:
        return default
    return value if value >= 0 else default


def _key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class SessionCache:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._entries: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, token: str) -> dict | None:
        key = _key(token)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if self._clock() >= expires_at:
                del self._entries[key]
                return None
            return dict(value)

    def set(self, token: str, value: dict, token_seconds_left: float | None = None) -> None:
        ttl = _env_int("SESSION_CACHE_TTL_SECONDS", DEFAULT_TTL_SECONDS)
        if token_seconds_left is not None:
            ttl = min(ttl, token_seconds_left)
        if ttl <= 0:
            return
        max_entries = max(_env_int("SESSION_CACHE_MAX_ENTRIES", DEFAULT_MAX_ENTRIES), 1)
        now = self._clock()
        with self._lock:
            self._entries[_key(token)] = (now + ttl, dict(value))
            self._entries.move_to_end(_key(token))
            if len(self._entries) > max_entries:
                for stale in [k for k, (expires_at, _) in self._entries.items() if now >= expires_at]:
                    del self._entries[stale]
            while len(self._entries) > max_entries:
                self._entries.popitem(last=False)

    def invalidate(self, token: str) -> None:
        with self._lock:
            self._entries.pop(_key(token), None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


session_cache = SessionCache()
