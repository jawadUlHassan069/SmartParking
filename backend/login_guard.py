"""
SmartPark - Login Guard

Rate-limits login attempts using numerical methods from na_engine.py.
This file contains NO new maths — every calculation calls na_engine.

HOW IT WORKS (plain language):
  Each failed attempt leaves a "score" that decays over time, like
  a radioactive particle. If you fail once, your score is 1. Wait
  5 minutes (the half-life) and it falls to 0.5. The total score
  is the sum across all recent failures. When the score reaches
  LIMIT (3), you are temporarily locked out.

  - failure_score   uses the decay formula directly.
  - rapid_attempts  uses na_engine.rate_of_change (Lab 8) to detect
                    bursts of failures.
  - delay_seconds   uses na_engine.interpolate (Lab 7) to look up a
                    delay from a small table.
  - retry_after_seconds uses na_engine.bisection (Lab 4) to find
                    exactly when the score will drop below LIMIT.

WHY NA METHODS?
  Using them here is deliberate pedagogy — it shows the same lab
  functions working in a real security context. A production system
  would typically use a simple Redis counter. That is stated clearly
  at the bottom of this file.

CONSTANTS (keep them all here, in one place):
"""

from datetime import datetime, timedelta

import na_engine as na

# ── Constants ──────────────────────────────────────────────────────────────────

HALF_LIFE_MIN = 5       # minutes; score halves every 5 minutes
LIMIT         = 3       # score threshold; at or above this -> locked
WINDOW_MIN    = 60      # minutes; only look at attempts in the last hour
RAPID_RATE    = 2       # failures/minute; above this -> flagged as rapid

# Delay table: (score, delay_seconds)
# If score < 1 -> 0 s delay; score >= 3 -> 5 s delay; in between -> interpolated
DELAY_TABLE = [(0, 0), (1, 1), (3, 5)]


# ── Core score function ────────────────────────────────────────────────────────

def failure_score(username: str, now: datetime, session) -> float:
    """
    Compute the decayed failure score for a username.

    For each failed attempt after the user's last successful login,
    within the last WINDOW_MIN minutes, we add:
      0.5 ** ((now - attempt_time) / HALF_LIFE_MIN)

    A failure 0 minutes ago contributes 1.0.
    A failure 5 minutes ago contributes 0.5.
    A failure 10 minutes ago contributes 0.25.

    Works for any username string — including ones that do not exist.
    """
    from models import LoginAttempt

    window_start = now - timedelta(minutes=WINDOW_MIN)

    # Find the last successful login for this username (if any).
    last_success = (
        session.query(LoginAttempt)
        .filter(
            LoginAttempt.username == username,
            LoginAttempt.success == True,
        )
        .order_by(LoginAttempt.timestamp.desc())
        .first()
    )

    # Only count failures that happened AFTER the last success.
    q = session.query(LoginAttempt).filter(
        LoginAttempt.username == username,
        LoginAttempt.success  == False,
        LoginAttempt.timestamp >= window_start,
    )
    if last_success:
        q = q.filter(LoginAttempt.timestamp > last_success.timestamp)

    failures = q.order_by(LoginAttempt.timestamp).all()

    # Sum the decayed contribution of each failure.
    total = 0.0
    for f in failures:
        age_minutes = (now - f.timestamp).total_seconds() / 60.0
        total += 0.5 ** (age_minutes / HALF_LIFE_MIN)

    return total


# ── Rapid-attempt detection ────────────────────────────────────────────────────

def rapid_attempts(username: str, now: datetime, session) -> bool:
    """
    Return True if failed attempts are arriving faster than RAPID_RATE
    per minute (first finite difference).

    We count the failures in the window ending one minute ago and the
    failures in the window ending now, then take the difference quotient
    between those two counts — i.e. how many failures arrived during the
    last minute — using na_engine.rate_of_change.
    """
    one_min_ago = now - timedelta(minutes=1)
    window_start = now - timedelta(minutes=WINDOW_MIN)

    def count_failures(upto: datetime) -> float:
        from models import LoginAttempt
        return float(
            session.query(LoginAttempt)
            .filter(
                LoginAttempt.username == username,
                LoginAttempt.success   == False,
                LoginAttempt.timestamp >= window_start,
                LoginAttempt.timestamp <= upto,
            )
            .count()
        )

    failures_then = count_failures(one_min_ago)
    failures_now  = count_failures(now)

    # rate_of_change(t0, y0, t1, y1) with t0=0, t1=1 minute apart.
    rate = na.rate_of_change(0, failures_then, 1, failures_now)
    return rate > RAPID_RATE


# ── Delay lookup ──────────────────────────────────────────────────────────────

def delay_seconds(score: float) -> float:
    """
    Look up the delay in seconds for a given score, using Lagrange
    interpolation between the two DELAY_TABLE points that bracket the score
    (Lab 7). Clamped to the table's end values.

    score 0   -> 0 s
    score 1   -> 1 s
    score 1.5 -> 2 s  (interpolated between (1,1) and (3,5))
    score 3+  -> 5 s
    """
    if score <= DELAY_TABLE[0][0]:
        return float(DELAY_TABLE[0][1])
    if score >= DELAY_TABLE[-1][0]:
        return float(DELAY_TABLE[-1][1])

    # Find the two bracketing points.
    for i in range(len(DELAY_TABLE) - 1):
        t0, y0 = DELAY_TABLE[i]
        t1, y1 = DELAY_TABLE[i + 1]
        if t0 <= score <= t1:
            return na.interpolate(t0, y0, t1, y1, score)

    return float(DELAY_TABLE[-1][1])  # fallback (should not reach here)


# ── Retry-after calculation ────────────────────────────────────────────────────

def retry_after_seconds(username: str, now: datetime, session) -> float:
    """
    If the score is below LIMIT, return 0 (no lockout).
    Otherwise use bisection (Lab 4) to find exactly when the score
    will naturally decay below LIMIT.

    g(t) = score(now + t seconds) - LIMIT
    We search for the root of g in [0, 3600] seconds.

    If the score never drops below LIMIT in an hour, bisection will not
    find a sign change and we return 3600 (try again in an hour).
    """
    score_now = failure_score(username, now, session)

    if score_now < LIMIT:
        return 0.0  # not locked; bisection not needed

    def g(t_seconds: float) -> float:
        # Compute the score at a future time (now + t seconds).
        future = now + timedelta(seconds=t_seconds)
        return failure_score(username, future, session) - LIMIT

    # g(0) > 0 because score_now >= LIMIT.
    # We need g(t_end) < 0 (i.e., score drops below LIMIT by t_end).
    # If it doesn't, return 3600.
    if g(3600) >= 0:
        return 3600.0

    return na.bisection(g, 0, 3600, tol=1.0)


# ── Optional: failed-login load ───────────────────────────────────────────────

def failed_login_load(now: datetime, session) -> float:
    """
    Area under the failed-attempts-per-minute curve for the last hour,
    using na_engine.trapezoidal (Lab 10).

    Buckets: one count per minute for the last 60 minutes.
    Returns space-minutes (here: attempt-minutes) as a measure of
    overall load on the login system.
    """
    from models import LoginAttempt

    window_start = now - timedelta(minutes=60)
    failures = session.query(LoginAttempt).filter(
        LoginAttempt.success  == False,
        LoginAttempt.timestamp >= window_start,
    ).all()

    # Build 60 one-minute buckets: index 0 = oldest, index 59 = newest.
    counts = [0] * 61
    for f in failures:
        age_min = int((now - f.timestamp).total_seconds() / 60)
        idx = 60 - age_min  # 0 = 60 min ago, 60 = now
        if 0 <= idx <= 60:
            counts[idx] += 1

    times  = list(range(61))                 # [0, 1, 2, ..., 60] minutes
    values = [float(c) for c in counts]

    return na.trapezoidal(times, values, max_gap=None)


# ── NOTE FOR VIVA / PRODUCTION ─────────────────────────────────────────────────
# In production you would use a Redis counter with a TTL (expiry).
# Redis is faster, simpler, and survives server restarts.
# This implementation uses NA methods for educational purposes only.
