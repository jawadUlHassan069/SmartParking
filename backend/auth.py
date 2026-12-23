"""
SmartPark - Authentication helpers

Two jobs:
  1. Password hashing/checking with Argon2 (via pwdlib).
  2. JWT access token creation/verification with PyJWT.

Both are kept in this one file so there is a single place to swap
them out if the library changes.

Environment variables (read from backend/.env):
  SECRET_KEY     - required; the app refuses to start if this is missing.
  TOKEN_LIFETIME - optional; minutes until a token expires (default 60).
"""

import os
import jwt                      # PyJWT
from datetime import datetime, timezone, timedelta
from pwdlib import PasswordHash # pwdlib[argon2]

# ── Load secrets from environment ─────────────────────────────────────────────
# db.py already called load_dotenv(), so the variables are in os.environ by now.

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    raise RuntimeError(
        "SECRET_KEY is not set in backend/.env. "
        "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
    )

# Token lifetime in minutes; default 60 minutes.
_lifetime_str = os.getenv("TOKEN_LIFETIME_MINUTES", "60")
TOKEN_LIFETIME = timedelta(minutes=int(_lifetime_str))

# The algorithm used to sign the JWT.
ALGORITHM = "HS256"

# ── Password helpers ──────────────────────────────────────────────────────────
# pwdlib creates a PasswordHash object that wraps Argon2 under the hood.
_pwd = PasswordHash.recommended()


def hash_password(plaintext: str) -> str:
    """Return the Argon2 hash of a plaintext password. Never store the plaintext."""
    return _pwd.hash(plaintext)


def verify_password(plaintext: str, hashed: str) -> bool:
    """Return True if plaintext matches the stored hash, False otherwise."""
    return _pwd.verify(plaintext, hashed)


# ── JWT helpers ───────────────────────────────────────────────────────────────

def create_token(user_id: int, username: str) -> str:
    """
    Create a signed JWT containing only user_id, username, and an expiry.
    The token is a string the client will send in the Authorization header.
    """
    payload = {
        "sub": str(user_id),   # 'sub' (subject) is a standard JWT field
        "username": username,
        "exp": datetime.now(timezone.utc) + TOKEN_LIFETIME,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    """
    Decode and verify a JWT.
    Returns the payload dict on success.
    Raises jwt.ExpiredSignatureError if the token has expired.
    Raises jwt.InvalidTokenError for any other problem.
    """
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
