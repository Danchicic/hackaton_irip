"""Fake observation extraction: a deterministic stand-in for the profile prompt in tests and AGENT fake mode.

A teacher reply that asks to compare the state before and after a refused operation becomes one general
verification observation; a phrase "только в этой работе" is a one-off; "больше не предлагай" revokes.
"""

import re
from typing import Any

STATE_CHECK = re.compile(r"(до и после|остал[аио]сь|осталась за|появится втор|дубл|сравни)", re.IGNORECASE)
STATEMENT = (
    "Для отклонённых операций, которые могли изменить данные, проверять и отказ, и сохранность исходного состояния"
)


def observations(ctx: dict[str, Any]) -> dict[str, Any]:
    known = {p["statement"]: p["id"] for p in ctx.get("known_preferences", [])}
    requirements = ctx.get("published_requirements", [])
    result: list[dict[str, Any]] = []
    for turn in ctx.get("turns", []):
        if turn.get("role") != "teacher":
            continue
        text = str(turn.get("text", ""))
        lowered = text.lower()
        if "больше не предлагай" in lowered and STATEMENT in known:
            result.append(_obs(turn, [], "revoke_future", known.get(STATEMENT)))
            continue
        if not STATE_CHECK.search(text):
            continue
        signal = "one_off" if "только в этой" in lowered else "question" if "?" in text else "request"
        supporting = [
            r["id"]
            for r in requirements
            if re.search(r"(до и после|прежн|остал|не измен|сохран)", f"{r['text']} {r.get('check_hint') or ''}", re.I)
        ]
        result.append(_obs(turn, supporting, signal, known.get(STATEMENT)))
    return {"observations": result[:1]}


def _obs(turn: dict[str, Any], requirement_ids: list[str], signal: str, match: str | None) -> dict[str, Any]:
    return {
        "statement": STATEMENT,
        "applies_when": "Операция может отклонить запрос, который изменил бы данные",
        "action": "Добавить в способ проверки сравнение состояния до и после отклонённой операции",
        "kind": "verification",
        "scope": "general",
        "signal": signal,
        "message_ids": [turn["message_id"]],
        "requirement_ids": requirement_ids,
        "matches_preference_id": match,
        "requires_state_change": True,
    }
