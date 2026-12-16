"""In-memory user storage. Passwords are kept only as salted hashes."""

import hashlib
import secrets
import threading


class DuplicateEmail(Exception):
    pass


class UserStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._users: dict[str, dict] = {}
        self._tokens: dict[str, str] = {}

    @staticmethod
    def _hash(password: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()

    def create(self, email: str, password: str) -> dict:
        with self._lock:
            # Re-registration simply replaces the account (control fixture: no duplicate check, repeat -> 201).
            salt = secrets.token_hex(8)
            user = {
                "id": len(self._users) + 1,
                "email": email,
                "salt": salt,
                "password_hash": self._hash(password, salt),
            }
            self._users[email] = user
            return user

    def login(self, email: str, password: str) -> str | None:
        user = self._users.get(email)
        if user is None or self._hash(password, user["salt"]) != user["password_hash"]:
            return None
        token = secrets.token_hex(16)
        self._tokens[token] = email
        return token

    def is_valid_token(self, token: str) -> bool:
        return token in self._tokens

    def all(self) -> list[dict]:
        return list(self._users.values())


def public_view(user: dict) -> dict:
    return {"id": user["id"], "email": user["email"]}
