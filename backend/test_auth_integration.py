"""
SmartPark - Authentication integration tests

These tests exercise complete HTTP request flows through FastAPI rather than
calling individual helper functions directly.

Covered journeys:
1. Register -> login -> use the JWT on protected endpoints.
2. Reject duplicate usernames and incorrect credentials.
3. Reject missing, malformed, and expired JWTs.
4. Trigger the login guard and verify that even correct credentials are
   temporarily rejected while the failure score is over the limit.

The tests use an isolated in-memory SQLite database. They do not need a real
PostgreSQL server or an OpenAI API key.
"""

import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# auth.py requires SECRET_KEY during import. This is a test-only value.
os.environ.setdefault("SECRET_KEY", "smartpark-integration-test-secret")

from auth import ALGORITHM, SECRET_KEY  # noqa: E402
from db import get_session  # noqa: E402
from main import app  # noqa: E402
from models import Base  # noqa: E402


@pytest.fixture
def client():
    """Create a fresh FastAPI client backed by an in-memory test database."""
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine,
    )

    Base.metadata.create_all(bind=test_engine)

    def override_get_session():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_session] = override_get_session

    try:
        # The app normally creates tables in its real database at startup.
        # Tests already created tables in the isolated in-memory database.
        with patch("main.create_all_tables", return_value=None):
            with TestClient(app) as test_client:
                yield test_client
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


def register_user(client, username="salman", password="pass123"):
    return client.post(
        "/auth/register",
        json={"username": username, "password": password},
    )


def login_user(client, username="salman", password="pass123"):
    return client.post(
        "/auth/login",
        json={"username": username, "password": password},
    )


def bearer_headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_complete_registration_login_and_protected_access(client):
    """A newly registered user can log in and access protected account APIs."""
    registration = register_user(client)
    assert registration.status_code == 200
    assert "created" in registration.json()["message"]

    with patch("auth_routes.time.sleep", return_value=None):
        login = login_user(client)

    assert login.status_code == 200
    login_data = login.json()
    assert login_data["token_type"] == "bearer"
    assert login_data["access_token"]

    headers = bearer_headers(login_data["access_token"])

    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "salman"

    guard_status = client.get("/auth/guard-status", headers=headers)
    assert guard_status.status_code == 200
    assert guard_status.json()["username"] == "salman"
    assert guard_status.json()["locked"] is False


def test_duplicate_registration_is_rejected(client):
    """The same username cannot be registered twice."""
    first = register_user(client)
    second = register_user(client)

    assert first.status_code == 200
    assert second.status_code == 409
    assert "already taken" in second.json()["detail"].lower()


def test_wrong_password_and_unknown_user_receive_same_error(client):
    """Failed login responses do not reveal whether a username exists."""
    register_user(client)

    with patch("auth_routes.time.sleep", return_value=None):
        wrong_password = login_user(client, password="incorrect")
        unknown_user = login_user(
            client,
            username="not-a-real-user",
            password="incorrect",
        )

    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert wrong_password.json()["error"] == unknown_user.json()["error"]
    assert "access_token" not in wrong_password.json()
    assert "access_token" not in unknown_user.json()


def test_missing_and_malformed_bearer_tokens_are_rejected(client):
    """Protected endpoints reject requests without a usable Bearer token."""
    no_token = client.get("/auth/me")
    malformed = client.get(
        "/auth/me",
        headers={"Authorization": "Basic abc123"},
    )

    assert no_token.status_code == 401
    assert malformed.status_code == 401


def test_expired_jwt_cannot_access_protected_endpoints(client):
    """A correctly signed but expired JWT is still rejected."""
    expired_payload = {
        "sub": "1",
        "username": "salman",
        "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
    }
    expired_token = jwt.encode(
        expired_payload,
        SECRET_KEY,
        algorithm=ALGORITHM,
    )
    headers = bearer_headers(expired_token)

    me = client.get("/auth/me", headers=headers)
    guard_status = client.get("/auth/guard-status", headers=headers)

    assert me.status_code == 401
    assert "expired" in me.json()["detail"].lower()
    assert guard_status.status_code == 401


def test_login_guard_blocks_correct_password_after_repeated_failures(client):
    """Repeated failures trigger 429, even if the next password is correct."""
    register_user(client)

    # Avoid waiting for the intentional anti-brute-force delays during tests.
    with patch("auth_routes.time.sleep", return_value=None):
        for _ in range(4):
            failed_login = login_user(client, password="wrong-password")
            assert failed_login.status_code == 401

        blocked_login = login_user(client, password="pass123")

    assert blocked_login.status_code == 429
    assert blocked_login.json()["retry_after_seconds"] > 0
    assert "access_token" not in blocked_login.json()
