import hashlib
import hmac
import json
import os
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from functools import wraps

from flask import jsonify, request
from dotenv import load_dotenv
from pathlib import Path


def _reload_env():
  load_dotenv(Path(__file__).parent / ".env", override=True)


def _secret() -> str:
    return os.getenv("ADMIN_SECRET") or os.getenv("GEMINI_API_KEY") or "change-admin-secret-in-production"


def _expected_credentials():
    _reload_env()
    return (
        (os.getenv("ADMIN_USERNAME") or "admin").strip(),
        (os.getenv("ADMIN_PASSCODE") or "").strip(),
    )


def verify_login(username: str, passcode: str) -> bool:
    expected_user, expected_pass = _expected_credentials()
    if not expected_pass:
        return False
    user_ok = hmac.compare_digest(username.strip(), expected_user)
    pass_ok = hmac.compare_digest(passcode.strip(), expected_pass)
    return user_ok and pass_ok


def create_token(username: str, hours: int = 24) -> str:
    payload = {
        "u": username,
        "exp": int(time.time()) + hours * 3600,
    }
    raw = urlsafe_b64encode(json.dumps(payload).encode()).decode()
    sig = hmac.new(_secret().encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def verify_token(token: str) -> bool:
    _reload_env()
    if not token or "." not in token:
        return False
    raw, sig = token.rsplit(".", 1)
    expected = hmac.new(_secret().encode(), raw.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        payload = json.loads(urlsafe_b64decode(raw.encode()))
    except (json.JSONDecodeError, ValueError):
        return False
    if payload.get("exp", 0) < time.time():
        return False
    return True


def require_admin(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"detail": "Unauthorized"}), 401
        token = auth[7:].strip()
        if not verify_token(token):
            return jsonify({"detail": "Invalid or expired session"}), 401
        return f(*args, **kwargs)

    return decorated
