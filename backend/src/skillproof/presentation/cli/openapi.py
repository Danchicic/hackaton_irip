import json
from pathlib import Path
from typing import Any

from skillproof.presentation.api.app_factory import build_api

DEFAULT_PATH = Path(__file__).resolve().parents[5] / "docs" / "api" / "openapi.json"


def render_openapi() -> dict[str, Any]:
    return build_api().openapi()


def dump_openapi(schema: dict[str, Any]) -> str:
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
