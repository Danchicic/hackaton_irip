"""Users API: registration, login and the protected list of users (standard library only)."""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.storage import DuplicateEmail, UserStore, public_view

STORE = UserStore()
LOG_PATH = Path("logs/requests.log")


def log_request(method: str, path: str, status: int) -> None:
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {method} {path} -> {status}"
    print(line, flush=True)
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a") as fh:
        fh.write(line + "\n")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # silence the default access log
        return

    def _send(self, status: int, body: object) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        log_request(self.command, self.path, status)

    def _json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, {"status": "ok"})
        elif self.path == "/users":
            self.list_users()
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path == "/register":
            self.register()
        elif self.path == "/login":
            self.login()
        else:
            self._send(404, {"error": "not found"})

    def register(self) -> None:
        data = self._json_body()
        email, password = data.get("email"), data.get("password")
        if not email or not password:
            self._send(400, {"error": "email and password are required"})
            return
        try:
            user = STORE.create(email, password)
        except DuplicateEmail:
            self._send(409, {"error": "user with this email already exists"})
            return
        body = public_view(user)
        body["password_hash"] = user["password_hash"]
        self._send(201, body)

    def login(self) -> None:
        data = self._json_body()
        token = STORE.login(data.get("email", ""), data.get("password", ""))
        if token is None:
            self._send(401, {"error": "invalid credentials"})
            return
        self._send(200, {"token": token})

    def list_users(self) -> None:
        auth = self.headers.get("Authorization", "")
        token = auth.removeprefix("Bearer ").strip()
        if not token or not STORE.is_valid_token(token):
            self._send(401, {"error": "authorization required"})
            return
        self._send(200, [public_view(u) for u in STORE.all()])


def main() -> None:
    port = int(os.environ.get("APP_PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"listening on :{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
