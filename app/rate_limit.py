"""Database-backed sliding-window rate limiter for auth endpoints."""
import time

from flask import request

from . import db
from .models import RateLimitHit


def _now():
    return time.time()


def get_client_ip():
    """Return the client IP address (ProxyFix populates remote_addr when configured)."""
    return (request.remote_addr or "unknown").strip()


def check_rate_limit(key, limit, window_seconds, record=True):
    """Check (and optionally record) a hit for `key` within `window_seconds`.

    Returns (blocked: bool, retry_after: int).
    """
    now = _now()
    cutoff = now - window_seconds

    RateLimitHit.query.filter(
        RateLimitHit.key == key,
        RateLimitHit.created_at < cutoff,
    ).delete(synchronize_session=False)

    hits = (
        RateLimitHit.query.filter(
            RateLimitHit.key == key,
            RateLimitHit.created_at >= cutoff,
        )
        .order_by(RateLimitHit.created_at.asc())
        .all()
    )

    if len(hits) >= limit:
        db.session.commit()
        oldest = hits[0].created_at
        retry_after = max(1, int(oldest + window_seconds - now) + 1)
        return True, retry_after

    if record:
        db.session.add(RateLimitHit(key=key, created_at=now))
    db.session.commit()
    return False, 0


def clear_rate_limit(key):
    """Remove recorded hits for `key` (e.g. failed login counter after success)."""
    RateLimitHit.query.filter_by(key=key).delete(synchronize_session=False)
    db.session.commit()
