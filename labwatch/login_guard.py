"""Shared across restarts. Only failed human authentications consume attempts."""
from ipaddress import ip_address
from math import ceil
from .store import digest, Fault

WINDOW = 15 * 60
LIMIT = 6

def source(request, surface):
    peer = request.client.host if request.client else "unknown"
    if surface == "cloud":
        # The Railway HTTPS edge sets X-Real-IP. Never trust client X-Forwarded-For.
        try:
            peer = str(ip_address(request.headers.get("x-real-ip", "")))
        except ValueError:
            pass
    return digest("login-source:" + peer)

def blocked(seconds):
    delay = max(1, ceil(seconds))
    error = Fault(429, f"Слишком много попыток. Повторите вход через {ceil(delay/60)} мин.")
    error.retry_after = delay
    return error

def check(c, now, scopes):
    for key, limit in scopes:
        row = c.execute("SELECT count(*),max(at) FROM auth_failures WHERE scope=? AND at>?",
                        (key, now-WINDOW)).fetchone()
        if row[0] >= limit and row[1]+WINDOW > now:
            raise blocked(row[1]+WINDOW-now)

def fail(c, now, scopes):
    c.execute("DELETE FROM auth_failures WHERE at<=?", (now-WINDOW,))
    for key, limit in scopes:
        c.execute("INSERT INTO auth_failures VALUES (?,?)", (key, now))
        if c.execute("SELECT COUNT(*) FROM auth_failures WHERE scope=?", (key,)).fetchone()[0] >= limit:
            # Freeze the whole batch until 15 minutes after the threshold attempt.
            c.execute("UPDATE auth_failures SET at=? WHERE scope=?", (now,key))
