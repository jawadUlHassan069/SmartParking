"""
SmartPark - Authentication routes

Registered as a router in main.py under the /auth prefix.

Endpoints:
  POST /auth/register     - create an account (open)
  POST /auth/login        - check password, return JWT (open but guarded)
  GET  /auth/me           - return username from token (requires valid token)
  GET  /auth/guard-status - score/rate/lock state (requires valid token)
"""

import time
from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from db import get_session
from auth import hash_password, verify_password, create_token, decode_token
from login_guard import (
    failure_score, rapid_attempts, delay_seconds,
    retry_after_seconds, failed_login_load,
    LIMIT, WINDOW_MIN,
)

router = APIRouter(prefix="/auth", tags=["auth"])


# ── Request body models ───────────────────────────────────────────────────────

class UserBody(BaseModel):
    username: str
    password: str


def _failures_last_minute(username: str, now: datetime, session) -> float:
    """Count of failed attempts in the last 60 seconds (for display)."""
    from models import LoginAttempt
    from datetime import timedelta
    return float(
        session.query(LoginAttempt)
        .filter(
            LoginAttempt.username == username,
            LoginAttempt.success   == False,
            LoginAttempt.timestamp >= now - timedelta(minutes=1),
        )
        .count()
    )


# ── Token dependency ──────────────────────────────────────────────────────────

def get_current_user(request_obj=None):
    """
    FastAPI dependency that extracts and verifies the JWT from the
    Authorization header.

    Usage in an endpoint:
      def my_endpoint(user = Depends(get_current_user)):
          ...

    Returns the decoded payload dict on success.
    Raises HTTP 401 on missing, invalid, or expired token.
    """
    from fastapi import Request

    async def _inner(request: Request):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            raise HTTPException(
                status_code=401,
                detail="Missing or malformed Authorization header"
            )
        token = auth_header[len("Bearer "):]
        try:
            payload = decode_token(token)
            return payload
        except jwt.ExpiredSignatureError:
            raise HTTPException(status_code=401, detail="Token has expired")
        except jwt.InvalidTokenError:
            raise HTTPException(status_code=401, detail="Invalid token")

    return _inner


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/register")
def register(body: UserBody, session: Session = Depends(get_session)):
    """
    Create a new user account.
    - Username must be unique.
    - Password is hashed with Argon2 before storing.
    - Plaintext password is never logged or stored.
    """
    from models import User

    # Check username is not already taken.
    existing = session.query(User).filter_by(username=body.username).first()
    if existing:
        raise HTTPException(status_code=409, detail="Username already taken")

    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    user = User(
        username=body.username,
        password_hash=hash_password(body.password),  # Argon2 hash
    )
    session.add(user)
    session.commit()
    return {"message": f"User '{body.username}' created"}


@router.post("/login")
def login(
    body: UserBody,
    session: Session = Depends(get_session),
    _sleep=time.sleep,       # injectable for tests: pass _sleep=lambda s: None
):
    """
    Login flow (order matters):

    1. Compute failure_score. If >= LIMIT: reject immediately with 429,
       include retry_after_seconds. Do NOT touch the password.
    2. Sleep delay_seconds(score) to slow brute-force. We use time.sleep
       because this is a plain sync def — FastAPI runs sync routes in a
       thread pool, so sleeping here does not block the entire server.
    3. Look up the user. Check the password.
    4. Record the attempt (success or failure) in LoginAttempt.
    5. Return the JWT on success, 401 on failure.

    Unknown username and wrong password return the same error message
    (deliberately vague to prevent username enumeration).
    """
    from models import User, LoginAttempt

    now = datetime.now(timezone.utc).replace(tzinfo=None)  # store as naive UTC

    # ── Step 1: Check the score ────────────────────────────────────────────────
    score = failure_score(body.username, now, session)

    if score >= LIMIT:
        retry = retry_after_seconds(body.username, now, session)
        return JSONResponse(
            status_code=429,
            content={
                "error": "Too many failed attempts. Try again later.",
                "retry_after_seconds": round(retry),
            }
        )

    # ── Step 2: Delay ──────────────────────────────────────────────────────────
    delay = delay_seconds(score)
    if delay > 0:
        _sleep(delay)   # injectable so tests can skip the real sleep

    # ── Step 3: Look up user and verify password ───────────────────────────────
    user = session.query(User).filter_by(username=body.username).first()
    is_rapid = rapid_attempts(body.username, now, session)

    # We check the password only if the user exists.
    # If the user does not exist, password_ok stays False.
    password_ok = False
    if user and verify_password(body.password, user.password_hash):
        password_ok = True

    # ── Step 4: Record the attempt ─────────────────────────────────────────────
    attempt = LoginAttempt(
        username=body.username,
        timestamp=now,
        success=password_ok,
    )
    session.add(attempt)
    session.commit()

    # ── Step 5: Return result ──────────────────────────────────────────────────
    if not password_ok:
        response_body = {"error": "Invalid username or password"}
        if is_rapid:
            response_body["rapid_attempts"] = True
        return JSONResponse(status_code=401, content=response_body)

    token = create_token(user.id, user.username)
    return {"access_token": token, "token_type": "bearer"}


@router.get("/me")
async def me(user=Depends(get_current_user())):
    """Return the username from the JWT (confirms the token is valid)."""
    return {"user_id": user["sub"], "username": user["username"]}


@router.get("/guard-status")
async def guard_status(
    user=Depends(get_current_user()),
    session: Session = Depends(get_session),
):
    """
    Return the login guard state for the current user.
    Useful for the frontend to display score, lock state, etc.

    Each value is labelled with the NA method that produced it.
    """
    username = user["username"]
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    score    = failure_score(username, now, session)
    is_rapid = rapid_attempts(username, now, session)
    delay    = delay_seconds(score)
    locked   = score >= LIMIT
    retry    = retry_after_seconds(username, now, session) if locked else 0
    load     = failed_login_load(now, session)

    return {
        "username":           username,
        "score":              round(score, 3),
        "score_method":       "exponential decay sum",
        "rate_per_min":       round(_failures_last_minute(username, now, session), 3),
        "rate_method":        "first finite difference",
        "delay_seconds":      round(delay, 2),
        "delay_method":       "straight-line interpolation between table points",
        "locked":             locked,
        "retry_after_seconds": round(retry),
        "retry_method":       "repeated halving of the search window",
        "rapid_attempts":     is_rapid,
        "load_attempt_min":   round(load, 2),
        "load_method":        "area under the failures-per-minute curve",
    }
