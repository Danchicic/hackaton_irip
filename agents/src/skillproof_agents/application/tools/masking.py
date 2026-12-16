"""Masking of secrets and personal data before the model, logs and stored evidence."""

import hashlib
import json
import re
from typing import Any

MASK = "***"
EMAIL_MASK = "<email>"

SENSITIVE_KEY_RE = re.compile(
    r"(pass(word|wd)?|pwd|hash|secret|token|api[_-]?key|authorization|cookie|private[_-]?key|"
    r"credential|session[_-]?id)",
    re.IGNORECASE,
)

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Password hashes: bcrypt, argon2, pbkdf2, sha-crypt.
    (re.compile(r"\$2[abxy]?\$\d{2}\$[./A-Za-z0-9]{53}"), MASK),
    (re.compile(r"\$argon2(id|i|d)\$[^\s\"',]+"), MASK),
    (re.compile(r"pbkdf2[_:$][^\s\"',]+", re.IGNORECASE), MASK),
    (re.compile(r"\$[56]\$[^\s\"',$]{1,16}\$[./A-Za-z0-9]{43,86}"), MASK),
    # JWT.
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), MASK),
    # Provider keys.
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), MASK),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), MASK),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), MASK),
    # Credentials inside connection strings.
    (re.compile(r"(\b[a-z][a-z0-9+.-]*://[^:/\s@]+:)([^@\s/]+)(@)", re.IGNORECASE), r"\1" + MASK + r"\3"),
    # Bearer tokens in headers or logs.
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE), r"\1" + MASK),
    # Long hex digests (sha256 and longer) are usually hashes or secrets.
    (re.compile(r"\b[0-9a-fA-F]{64,}\b"), MASK),
    # E-mail addresses.
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), EMAIL_MASK),
]


_SENSITIVE_NAME = (
    r"""["']?[A-Za-z0-9_.-]*(?:pass(?:word|wd)?|pwd|secret|token|api[_-]?key|private[_-]?key|hash)"""
    r"""[A-Za-z0-9_.-]*["']?\s*[:=]\s*"""
)
# KEY=value and "key": "value" in logs, env files and documents.
_KV_ANY = re.compile(rf"""(?P<key>{_SENSITIVE_NAME})(?P<q>["']?)(?P<val>[^"'\s,}}]+)(?P=q)""", re.IGNORECASE)
# In source code only quoted literals are masked: `password = hash(pw)` is code, not a secret.
_KV_QUOTED = re.compile(rf"""(?P<key>{_SENSITIVE_NAME})(?P<q>["'])(?P<val>[^"'\n]+)(?P=q)""", re.IGNORECASE)


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def email_fingerprint(email: str) -> str:
    """Stable stand-in for an e-mail: the same address gives the same token, the address itself is not shown."""
    return f"<email:{hashlib.sha256(email.strip().lower().encode()).hexdigest()[:8]}>"


def fingerprint_emails(text: str) -> str:
    """Replace e-mails with fingerprints: requests and answers can be matched by address without revealing it."""
    return _EMAIL.sub(lambda m: email_fingerprint(m.group(0)), text)


def mask_text(text: str, *, code: bool = False) -> str:
    kv = _KV_QUOTED if code else _KV_ANY
    text = kv.sub(lambda m: f"{m.group('key')}{m.group('q')}{MASK}{m.group('q')}", text)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def mask_json(value: Any, masked_keys: list[str] | None = None, _path: str = "") -> Any:
    """Recursively mask values of sensitive keys and secret-looking strings."""
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            path = f"{_path}.{key}" if _path else str(key)
            if SENSITIVE_KEY_RE.search(str(key)) and not isinstance(item, (dict, list)):
                if masked_keys is not None:
                    masked_keys.append(path)
                result[key] = MASK
            else:
                result[key] = mask_json(item, masked_keys, path)
        return result
    if isinstance(value, list):
        return [mask_json(item, masked_keys, f"{_path}[]") for item in value]
    if isinstance(value, str):
        return mask_text(value)
    return value


def mask_body(body: str) -> tuple[str, list[str]]:
    """Mask an HTTP body. JSON bodies are masked structurally and report masked keys."""
    masked_keys: list[str] = []
    try:
        parsed = json.loads(body)
    except ValueError, TypeError:
        return mask_text(body), masked_keys
    masked = mask_json(parsed, masked_keys)
    return json.dumps(masked, ensure_ascii=False), masked_keys


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… [обрезано, всего {len(text)} символов]"


def truncate_tail(text: str, limit: int) -> str:
    """Keep the end of the text: command summaries and tracebacks are printed last."""
    if len(text) <= limit:
        return text
    return f"… [обрезано начало, всего {len(text)} символов]\n" + text[-limit:]
