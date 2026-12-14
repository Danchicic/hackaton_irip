import re

from skillproof_agents.application.runs.emitter import RunEmitter


def emit_text(emitter: RunEmitter, text: str, chunk_words: int = 4) -> None:
    """Send an already validated text as a sequence of `message_delta` events."""
    tokens = re.findall(r"\S+\s*", text)
    for i in range(0, len(tokens), chunk_words):
        emitter.delta("".join(tokens[i : i + chunk_words]))
