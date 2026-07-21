"""IP-based login rate limiting.

Tracks failed login attempts per IP in-memory. After LOCKOUT_THRESHOLD
consecutive failures the IP is permanently blocked until an admin unblocks it.
The counter resets on a successful login.
"""

import threading
from dataclasses import dataclass

LOCKOUT_THRESHOLD = 5

_lock = threading.Lock()


@dataclass
class _Record:
    failures: int = 0
    blocked: bool = False


_store: dict[str, _Record] = {}


def _record(ip: str) -> _Record:
    if ip not in _store:
        _store[ip] = _Record()
    return _store[ip]


def is_blocked(ip: str) -> bool:
    with _lock:
        rec = _store.get(ip)
        return rec is not None and rec.blocked


def record_failure(ip: str) -> int:
    """Increment the failure counter; block the IP once the threshold is reached.

    Returns the current failure count.
    """
    with _lock:
        rec = _record(ip)
        rec.failures += 1
        if rec.failures >= LOCKOUT_THRESHOLD:
            rec.blocked = True
        return rec.failures


def record_success(ip: str) -> None:
    """Clear the failure record after a successful login."""
    with _lock:
        _store.pop(ip, None)


def unblock(ip: str) -> bool:
    """Remove an IP from the blacklist. Returns False if it wasn't blocked."""
    with _lock:
        rec = _store.get(ip)
        if rec is None or not rec.blocked:
            return False
        _store.pop(ip)
        return True


def list_blocked() -> list[dict]:
    """Return all currently blocked IPs with their failure counts."""
    with _lock:
        return [
            {"ip": ip, "failures": rec.failures}
            for ip, rec in _store.items()
            if rec.blocked
        ]
