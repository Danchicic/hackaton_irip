"""System prompts of the agents. The prompt version is stored in AgentRun."""

import hashlib
from dataclasses import dataclass
from functools import cache
from importlib.resources import files


@dataclass(frozen=True, slots=True)
class Prompt:
    name: str
    text: str
    version: str


@cache
def load_prompt(name: str) -> Prompt:
    text = files(__name__).joinpath(f"{name}.md").read_text(encoding="utf-8")
    version = f"{name}-{hashlib.sha256(text.encode()).hexdigest()[:12]}"
    return Prompt(name=name, text=text, version=version)
