from skillproof_agents.application.tools.masking import mask_body, mask_text

BCRYPT = "$2b$12$" + "a" * 53


def test_masks_password_hash_in_json_body_and_reports_key() -> None:
    body, keys = mask_body(f'{{"id": 1, "email": "s@example.com", "password_hash": "{BCRYPT}"}}')
    assert BCRYPT not in body
    assert "s@example.com" not in body
    assert keys == ["password_hash"]


def test_masks_secrets_in_logs() -> None:
    text = mask_text(f"DATABASE_URL=postgres://u:pw@db/x token=abc123 hash {BCRYPT} Bearer abcdefghijkl")
    assert "pw@" not in text and "abc123" not in text and BCRYPT not in text and "abcdefghijkl" not in text


def test_code_mode_keeps_code_but_masks_literals() -> None:
    code = 'password_hash = hash_password(data.password)\nSECRET_KEY = "super-secret"'
    masked = mask_text(code, code=True)
    assert "hash_password(data.password)" in masked
    assert "super-secret" not in masked
