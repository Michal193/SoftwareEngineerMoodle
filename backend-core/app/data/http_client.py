"""One shared, pooled HTTP client for the hot authentication path (#258, US 104).

Why: `httpx.get(...)` builds a NEW client - including a new SSL context - on every call. Measured on
a development machine that is ~325 ms per call, against ~11 ms when one client is reused (see
docs/load-test-session.md). Every protected request makes two such calls (who is this token,
what is her role), so the client setup was the main bottleneck, bigger than the network.

The shared client reuses connections (keep-alive). It is created lazily, so environment
settings such as SSL_CERT_FILE are read when the first request is made.
Only the token check and the role lookup use it; the rest of the code is unchanged.
"""
import threading

import httpx

_client: httpx.Client | None = None
_lock = threading.Lock()


def get_client() -> httpx.Client:
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = httpx.Client(
                    timeout=httpx.Timeout(10.0),
                    limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
                )
    return _client


def get(url: str, headers: dict | None = None, timeout: float = 10) -> httpx.Response:
    """Same call shape as httpx.get(), on the shared client."""
    return get_client().get(url, headers=headers, timeout=timeout)
