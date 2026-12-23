"""One local administrator, with opaque sessions valid for this process only."""
import hashlib
import os
import secrets
from threading import Lock
import time

COOKIE = "__Host-youtv"
LIFETIME = 12 * 3600


class Access:
    def __init__(self, directory):
        self.path = directory / "administrator"
        self.sessions = {}
        self.lock = Lock()
        self.failures = []

    def authenticated(self, token):
        with self.lock:
            return self.sessions.get(token, 0) > time.monotonic()

    def create(self, password):
        with self.lock:
            if self.path.exists():
                return 409, {"error": "Administrator already configured."}, None
            if not isinstance(password, str) or not 12 <= len(password) <= 256:
                return 400, {"error": "Use a password of 12 to 256 characters."}, None
            salt = secrets.token_bytes(16)
            digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)
            with os.fdopen(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
                f.write(salt + digest)
            return self.sign_in()

    def sign_in(self):
        now = time.monotonic()
        self.sessions = {k: v for k, v in self.sessions.items() if v > now}
        token = secrets.token_urlsafe(32)
        self.sessions[token] = now + LIFETIME
        return 200, {"authenticated": True}, (
            f"{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={LIFETIME}")

    def login(self, password):
        with self.lock:
            now = time.monotonic()
            self.failures = [t for t in self.failures if now - t < 60]
            if len(self.failures) >= 10:
                return 429, {"error": "Too many attempts. Try again in one minute."}, None
            if self.path.exists() and isinstance(password, str) and len(password) <= 256:
                record = self.path.read_bytes()
                digest = hashlib.pbkdf2_hmac("sha256", password.encode(), record[:16], 600000)
                if secrets.compare_digest(digest, record[16:]):
                    self.failures.clear()
                    return self.sign_in()
            self.failures.append(now)
            return 401, {"error": "Incorrect password."}, None

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)
        return 200, {"authenticated": False}, (
            f"{COOKIE}=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0")
