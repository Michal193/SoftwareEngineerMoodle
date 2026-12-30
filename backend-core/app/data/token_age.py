"""Token lifetime policy, enforced on the SERVER (#248, US 104).

* An access token may be used for at most 15 minutes (900 s) after it was issued, whatever
  the expiry configured in the auth provider is. Older tokens are rejected (HTTP 401).
* The e-mailed 2FA code must expire after 5 minutes (300 s) and must NOT depend on the token
  lifetime. The 2FA flow (task 5.1, Adi) must use TWO_FA_CODE_TTL_SECONDS.

The token is read here ONLY to learn its age. Who the token belongs to, and whether it is
valid at all, is still decided by the auth provider (identity_repository), never by this file,
so a forged `iat` can at most make a request fail earlier, never succeed.
"""
import base64
import json
import os
import time

DEFAULT_ACCESS_TOKEN_MAX_AGE_SECONDS = 900   # 15 minutes
TWO_FA_CODE_TTL_SECONDS = 300                # 5 minutes


def max_age_seconds() -> int:
    """15 minutes unless ACCESS_TOKEN_MAX_AGE_SECONDS is set to a positive number."""
    try:
        value = int(os.getenv("ACCESS_TOKEN_MAX_AGE_SECONDS", ""))
    except ValueError:
        return DEFAULT_ACCESS_TOKEN_MAX_AGE_SECONDS
    return value if value > 0 else DEFAULT_ACCESS_TOKEN_MAX_AGE_SECONDS


def claims(token: str) -> dict:
    """The (unverified) payload of a JWT, or {} if the token is not a readable JWT."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError, AttributeError):
        return {}
    return data if isinstance(data, dict) else {}


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def is_too_old(token: str, now: float | None = None) -> bool:
    """True if the token was issued more than the maximum age ago.
    A token with no readable issue time is left to the provider (which rejects non-tokens)."""
    issued_at = _number(claims(token).get("iat"))
    if issued_at is None:
        return False
    return (time.time() if now is None else now) - issued_at > max_age_seconds()


def seconds_left(token: str, now: float | None = None) -> float | None:
    """How long the token can still be used according to its own `exp` and the maximum age
    (None if neither can be read). Never negative."""
    now = time.time() if now is None else now
    limits = []
    expires = _number(claims(token).get("exp"))
    issued_at = _number(claims(token).get("iat"))
    if expires is not None:
        limits.append(expires - now)
    if issued_at is not None:
        limits.append(issued_at + max_age_seconds() - now)
    return max(min(limits), 0.0) if limits else None
