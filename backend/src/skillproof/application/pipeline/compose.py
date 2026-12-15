"""Helpers for the output of ``docker compose ps --format json`` inside a sandbox."""

import json
from typing import Any


def parse_compose_ps(output: str) -> list[dict[str, Any]]:
    """Compose prints either a JSON array or one JSON object per line, depending on the version."""
    text = output.strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
        return [p for p in parsed if isinstance(p, dict)] if isinstance(parsed, list) else [parsed]
    except json.JSONDecodeError:
        result = []
        for line in text.splitlines():
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                result.append(item)
        return result


def published_ports(services: list[dict[str, Any]]) -> list[int]:
    """TCP ports published on the sandbox host by running services, in order of appearance, without repeats."""
    ports: list[int] = []
    for service in services:
        if service.get("State") not in (None, "running"):
            continue
        for publisher in service.get("Publishers") or []:
            port = publisher.get("PublishedPort") if isinstance(publisher, dict) else None
            if isinstance(port, int) and port > 0 and publisher.get("Protocol", "tcp") == "tcp" and port not in ports:
                ports.append(port)
    return ports
