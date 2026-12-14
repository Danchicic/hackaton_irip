"""Parsing helpers for the deterministic fake model."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from skillproof_agents.application.documents.search import stems

CONTEXT_RE = re.compile(r"<context>\s*(\{.*\})\s*</context>", re.DOTALL)
HTTP_CODE_RE = re.compile(r"\b([1-5]\d\d)\b")
STATUS_CLAUSE_RE = re.compile(
    r"\b([1-5]\d\d)\s+(при|для|в случае|если|на)\s+(.+?)(?=,\s*|\s+и\s+[1-5]\d\d\b|;|\.\s|\.$|$)",
    re.IGNORECASE,
)
ROUTE_RE = re.compile(r"""\.(get|post|put|patch|delete)\(\s*["'](/[^"']*)["']""", re.IGNORECASE)


@dataclass(slots=True)
class Observation:
    name: str
    args: dict[str, Any]
    ok: bool
    unavailable: bool
    error: str | None
    result: dict[str, Any]
    evidence: list[dict[str, Any]] = field(default_factory=list)

    @property
    def evidence_ids(self) -> list[str]:
        return [e["id"] for e in self.evidence]


def context_index(messages: list[BaseMessage]) -> int:
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if isinstance(message, HumanMessage) and "<context>" in str(message.content):
            return index
    return -1


def extract_context(messages: list[BaseMessage]) -> dict[str, Any]:
    index = context_index(messages)
    if index < 0:
        return {}
    match = CONTEXT_RE.search(str(messages[index].content))
    return json.loads(match.group(1)) if match else {}


def observations(messages: list[BaseMessage]) -> list[Observation]:
    calls: dict[str, tuple[str, dict[str, Any]]] = {}
    result: list[Observation] = []
    for message in messages:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                calls[call["id"] or ""] = (call["name"], call["args"])
        elif isinstance(message, ToolMessage):
            name, args = calls.get(message.tool_call_id, (message.name or "", {}))
            try:
                payload = json.loads(str(message.content))
            except ValueError:
                continue
            result.append(
                Observation(
                    name=name,
                    args=args,
                    ok=bool(payload.get("ok")),
                    unavailable=bool(payload.get("unavailable")),
                    error=payload.get("error"),
                    result=payload.get("result") or {},
                    evidence=payload.get("evidence") or [],
                )
            )
    return result


def http_codes(text: str) -> list[int]:
    return [int(c) for c in HTTP_CODE_RE.findall(text) if 100 <= int(c) <= 599]


def similarity(a: str, b: str) -> float:
    sa = {s for s in stems(a) if not s.isdigit()}
    sb = {s for s in stems(b) if not s.isdigit()}
    if not sa or not sb:
        return 0.0
    codes_a, codes_b = set(http_codes(a)), set(http_codes(b))
    if codes_a and codes_b and codes_a != codes_b:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def short_hash(value: str) -> str:
    return hashlib.sha1(value.encode()).hexdigest()[:8]


def capitalize(text: str) -> str:
    text = text.strip()
    return text[:1].upper() + text[1:] if text else text


ROUTE_HINTS: list[tuple[re.Pattern[str], str, str, str, str]] = [
    # (requirement pattern, grep pattern, keyword in path, default method, default path)
    (re.compile(r"регистр|sign.?up|register", re.I), "register|signup|sign_up", "regist", "POST", "/register"),
    (re.compile(r"авториз|логин|вход|аутентиф|login", re.I), "login|signin|token", "login", "POST", "/login"),
    (re.compile(r"пользовател|users?\b", re.I), "users", "users", "GET", "/users"),
]


def route_hint(text: str) -> tuple[str, str, str, str] | None:
    lowered = text.lower()
    # "список пользователей без авторизации" is about /users even though it mentions authorisation.
    if re.search(r"спис\w*\s+(всех\s+)?пользовател", lowered):
        return "users", "users", "GET", "/users"
    for pattern, grep, keyword, method, path in ROUTE_HINTS:
        if pattern.search(lowered):
            return grep, keyword, method, path
    return None


def find_route(observations_: list[Observation], keyword: str, method: str | None) -> tuple[str, str, str | None]:
    """(method, path, file_ref) parsed from repo_search results."""
    for obs in observations_:
        if obs.name != "repo_search" or not obs.ok:
            continue
        for match in obs.result.get("matches", []):
            for found_method, path in ROUTE_RE.findall(match.get("text", "")):
                if keyword in path.lower() and (method is None or found_method.upper() == method):
                    return found_method.upper(), path, f"{match['path']}:{match['line']}"
        for match in obs.result.get("matches", []):
            for found_method, path in ROUTE_RE.findall(match.get("text", "")):
                if keyword in path.lower():
                    return found_method.upper(), path, f"{match['path']}:{match['line']}"
    return "", "", None


def evidence_for(observations_: list[Observation], *names: str) -> list[str]:
    return [eid for o in observations_ if o.name in names for eid in o.evidence_ids]
