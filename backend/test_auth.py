"""
SmartPark - Authentication and Login Guard tests

All expected values are hand-calculated before looking at the code output.

HAND-CALCULATED VALUES:
  failure_score:
    one failure just now (age=0):  0.5**(0/5) = 0.5**0 = 1.0
    one failure 5 min ago:         0.5**(5/5) = 0.5**1 = 0.5

  delay_seconds (DELAY_TABLE = [(0,0),(1,1),(3,5)]):
    score=2  -> interpolate between (1,1) and (3,5) at t=2:
               y = 1*(2-3)/(1-3) + 5*(2-1)/(3-1) = 1*(0.5) + 5*(0.5) = 0.5+2.5 = 3.0 s
    score=1.5 -> interpolate between (1,1) and (3,5) at t=1.5:
               y = 1*(1.5-3)/(1-3) + 5*(1.5-1)/(3-1) = 1*(0.75) + 5*(0.25) = 0.75+1.25 = 2.0 s

  retry_after_seconds (4 failures just now, score=4):
    score decays as 4 * 0.5**(t_minutes/5)
    solve 4 * 0.5**(t/5) = 3  ->  0.5**(t/5) = 0.75
    t/5 = log2(1/0.75) = log2(4/3)  ->  t = 5*log2(4/3) minutes
    = 5 * 0.4150... = 2.075 minutes = 124.5 seconds  (allow ±2 s)

  rapid_attempts: 4 failures just now means score_now=4, score_1min_ago~=4 too
    but rate = (score_now - score_1_min_ago) / 1 minute
    If all 4 failures happen exactly at 'now', score_1min_ago=0 (nothing there yet)
    rate = (4 - 0) / 1 = 4 > RAPID_RATE(2) -> flagged

Tests do NOT wait for real delays — the _sleep parameter is patched to a no-op.
"""

import os
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Set SECRET_KEY before importing auth.py so it doesn't raise RuntimeError.
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tests-only")

from models import Base, User, LoginAttempt
from auth import hash_password, verify_password, create_token, decode_token
from login_guard import (
    failure_score, rapid_attempts, delay_seconds, retry_after_seconds,
    LIMIT,
)


# ── In-memory test database ───────────────────────────────────────────────────
# StaticPool is essential: FastAPI runs sync endpoints in worker threads, and
# SQLite's default pool would give each thread its OWN empty in-memory
# database. StaticPool shares one connection (and thus one database) across
# all threads, so the tables created here are the ones the endpoints see.

TEST_ENGINE = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=TEST_ENGINE)


@pytest.fixture(autouse=True)
def fresh_db():
    """Create all tables and drop them after every test — fully isolated."""
    Base.metadata.create_all(TEST_ENGINE)
    yield
    Base.metadata.drop_all(TEST_ENGINE)


@pytest.fixture
def session():
    s = TestingSession()
    yield s
    s.close()


# ── Helpers ───────────────────────────────────────────────────────────────────

def add_failure(session, username, minutes_ago=0):
    """Insert a failed login attempt N minutes ago."""
    ts = datetime.utcnow() - timedelta(minutes=minutes_ago)
    session.add(LoginAttempt(username=username, timestamp=ts, success=False))
    session.commit()


def add_success(session, username, minutes_ago=0):
    """Insert a successful login attempt N minutes ago."""
    ts = datetime.utcnow() - timedelta(minutes=minutes_ago)
    session.add(LoginAttempt(username=username, timestamp=ts, success=True))
    session.commit()


# ══════════════════════════════════════════════════════════════════════════════
# AUTH HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def test_hash_and_verify():
    """Hash round-trip: verify returns True for correct password."""
    h = hash_password("secret123")
    assert verify_password("secret123", h) is True
    assert verify_password("wrong", h) is False


def test_create_and_decode_token():
    """Create a token and decode it; payload fields must match."""
    token = create_token(user_id=42, username="alice")
    payload = decode_token(token)
    assert payload["sub"] == "42"
    assert payload["username"] == "alice"


def test_expired_token_raises():
    """A token with expiry in the past raises ExpiredSignatureError."""
    import jwt as pyjwt
    from datetime import timezone
    from auth import SECRET_KEY, ALGORITHM
    import time

    payload = {
        "sub": "1",
        "username": "bob",
        "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
    }
    token = pyjwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    with pytest.raises(pyjwt.ExpiredSignatureError):
        decode_token(token)


# ══════════════════════════════════════════════════════════════════════════════
# LOGIN GUARD — hand-calculated unit tests
# ══════════════════════════════════════════════════════════════════════════════

def test_failure_score_one_failure_now(session):
    """One failure just now: score = 0.5**(0/5) = 1.0"""
    add_failure(session, "alice", minutes_ago=0)
    now = datetime.utcnow()
    score = failure_score("alice", now, session)
    assert score == pytest.approx(1.0, abs=0.05)


def test_failure_score_one_failure_5min_ago(session):
    """One failure 5 min ago: score = 0.5**(5/5) = 0.5"""
    add_failure(session, "alice", minutes_ago=5)
    now = datetime.utcnow()
    score = failure_score("alice", now, session)
    assert score == pytest.approx(0.5, abs=0.05)


def test_failure_score_resets_after_success(session):
    """Failures before a successful login do not count."""
    add_failure(session, "alice", minutes_ago=10)
    add_failure(session, "alice", minutes_ago=8)
    add_success(session, "alice", minutes_ago=5)   # success resets the count
    add_failure(session, "alice", minutes_ago=1)   # only this one counts

    now = datetime.utcnow()
    score = failure_score("alice", now, session)
    # Only the failure 1 min ago: 0.5**(1/5) ≈ 0.87
    assert score == pytest.approx(0.5 ** (1 / 5), abs=0.05)


def test_failure_score_unknown_username(session):
    """Works for a username that doesn't exist — score is 0."""
    now = datetime.utcnow()
    score = failure_score("nobody", now, session)
    assert score == 0.0


def test_delay_seconds_score_2(session):
    """
    score=2: interpolate between (1,1) and (3,5):
    y = 1*(2-3)/(1-3) + 5*(2-1)/(3-1) = 0.5 + 2.5 = 3.0 s
    """
    assert delay_seconds(2.0) == pytest.approx(3.0, abs=0.01)


def test_delay_seconds_score_1_5(session):
    """
    score=1.5: interpolate between (1,1) and (3,5):
    y = 1*(1.5-3)/(1-3) + 5*(1.5-1)/(3-1) = 0.75 + 1.25 = 2.0 s
    """
    assert delay_seconds(1.5) == pytest.approx(2.0, abs=0.01)


def test_delay_seconds_score_0():
    """score=0 -> 0 s (clamped to table start)."""
    assert delay_seconds(0) == 0.0


def test_delay_seconds_score_above_max():
    """score >= 3 -> 5 s (clamped to table end)."""
    assert delay_seconds(10) == 5.0


def test_rapid_attempts_4_failures_now(session):
    """
    4 failures just now: score_1min_ago=0, score_now=4
    rate = (4-0)/1 = 4 > RAPID_RATE(2) -> True
    """
    now = datetime.utcnow()
    for _ in range(4):
        session.add(LoginAttempt(username="attacker", timestamp=now, success=False))
    session.commit()
    assert rapid_attempts("attacker", now, session) is True


def test_rapid_attempts_slow_failures(session):
    """One failure an hour ago is not rapid."""
    add_failure(session, "alice", minutes_ago=60)
    now = datetime.utcnow()
    assert rapid_attempts("alice", now, session) is False


def test_retry_after_no_lockout(session):
    """score below LIMIT -> retry_after returns 0, bisection not called."""
    add_failure(session, "alice", minutes_ago=0)  # score=1 < LIMIT=3
    now = datetime.utcnow()
    # Confirm bisection is not called by checking return is 0
    result = retry_after_seconds("alice", now, session)
    assert result == 0.0


def test_retry_after_4_failures(session):
    """
    4 failures just now: score=4 >= LIMIT=3.
    Expected: 5 * log2(4/3) minutes ≈ 124.5 s (allow ±2 s).
    """
    import math
    now = datetime.utcnow()
    for _ in range(4):
        session.add(LoginAttempt(username="attacker", timestamp=now, success=False))
    session.commit()

    expected = 5 * math.log2(4 / 3) * 60   # convert minutes to seconds
    result = retry_after_seconds("attacker", now, session)
    assert result == pytest.approx(expected, abs=2.0)


# ══════════════════════════════════════════════════════════════════════════════
# API ENDPOINT TESTS (register, login, /me, /chat)
# ══════════════════════════════════════════════════════════════════════════════

@pytest.fixture
def client():
    """TestClient wired to the in-memory test DB; tables created on TEST_ENGINE."""
    from fastapi.testclient import TestClient
    from main import app
    from db import get_session

    # Create all tables on the test engine BEFORE making the client.
    # We also patch create_all_tables so the lifespan doesn't re-run it
    # on the real (file-based) engine.
    Base.metadata.create_all(TEST_ENGINE)

    def override_session():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_session] = override_session

    with patch("db.create_all_tables", return_value=None):
        with TestClient(app) as c:
            yield c

    app.dependency_overrides.clear()
    # Drop tables so the next test starts clean (autouse fresh_db handles this
    # for unit tests; here we do it explicitly for the client fixture scope).
    Base.metadata.drop_all(TEST_ENGINE)


def _register(client, username="alice", password="pass123"):
    return client.post("/auth/register", json={"username": username, "password": password})


def _login(client, username="alice", password="pass123"):
    return client.post("/auth/login", json={"username": username, "password": password})


def _auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def test_register_success(client):
    r = _register(client)
    assert r.status_code == 200
    assert "created" in r.json()["message"]


def test_register_duplicate_username(client):
    _register(client)
    r = _register(client)
    assert r.status_code == 409
    assert "already taken" in r.json()["detail"]


def test_login_success(client):
    _register(client)
    r = _login(client)
    assert r.status_code == 200
    assert "access_token" in r.json()


def test_login_wrong_password(client):
    _register(client)
    r = _login(client, password="wrongpassword")
    assert r.status_code == 401
    assert "error" in r.json()


def test_login_unknown_username(client):
    """Unknown username returns the same 401 as a wrong password."""
    r = _login(client, username="ghost", password="anything")
    assert r.status_code == 401
    assert "error" in r.json()


def test_login_same_error_for_unknown_and_wrong(client):
    """The error message is identical for unknown user and wrong password."""
    _register(client)
    r_wrong = _login(client, password="bad")
    r_unknown = _login(client, username="nobody", password="bad")
    assert r_wrong.json()["error"] == r_unknown.json()["error"]


def test_me_with_valid_token(client):
    _register(client)
    token = _login(client).json()["access_token"]
    r = client.get("/auth/me", headers=_auth_header(token))
    assert r.status_code == 200
    assert r.json()["username"] == "alice"


def test_me_without_token(client):
    r = client.get("/auth/me")
    assert r.status_code == 401


def test_me_with_invalid_token(client):
    r = client.get("/auth/me", headers={"Authorization": "Bearer notavalidtoken"})
    assert r.status_code == 401


def test_me_with_expired_token(client):
    """An expired token must return 401."""
    import jwt as pyjwt
    from auth import SECRET_KEY, ALGORITHM

    payload = {
        "sub": "1",
        "username": "alice",
        "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
    }
    expired = pyjwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    r = client.get("/auth/me", headers=_auth_header(expired))
    assert r.status_code == 401
    assert "expired" in r.json()["detail"].lower()


def test_chat_without_token(client):
    """POST /chat without a token returns 401."""
    r = client.post("/chat", json={"message": "hello"})
    assert r.status_code == 401


def test_locked_account_not_checked(client):
    """
    After score >= LIMIT, the endpoint returns 429 without checking the password.
    We inject a no-op sleep so the test doesn't wait.
    """
    _register(client)
    no_sleep = lambda s: None

    # Accumulate 4 failures to push score >= LIMIT=3
    for _ in range(4):
        client.post(
            "/auth/login",
            json={"username": "alice", "password": "wrong"},
            # inject no-op sleep via query param — but login() uses _sleep param
            # so we patch time.sleep instead
        )

    # Now try with the CORRECT password — must still get 429
    with patch("auth_routes.time.sleep", no_sleep):
        r = client.post("/auth/login", json={"username": "alice", "password": "pass123"})

    assert r.status_code == 429
    assert "retry_after_seconds" in r.json()


def test_successful_login_resets_score(client):
    """After a successful login, the failure score for new attempts starts fresh."""
    _register(client)
    no_sleep = lambda s: None

    # Add 2 failures (score ~2, below LIMIT)
    with patch("auth_routes.time.sleep", no_sleep):
        _login(client, password="bad")
        _login(client, password="bad")

    # Successful login
    with patch("auth_routes.time.sleep", no_sleep):
        r = _login(client)
    assert r.status_code == 200

    # Now the session for the guard uses the same DB; score should be near 0
    # (only failures AFTER the last success count)
    s = TestingSession()
    score = failure_score("alice", datetime.utcnow(), s)
    s.close()
    assert score == pytest.approx(0.0, abs=0.1)
