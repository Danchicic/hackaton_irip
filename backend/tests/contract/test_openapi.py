from skillproof.presentation.cli.openapi import DEFAULT_PATH, dump_openapi, render_openapi


def test_saved_openapi_matches_generated() -> None:
    """Fails when /api changed but docs/api/openapi.json was not regenerated (`uv run skillproof openapi`)."""
    assert DEFAULT_PATH.read_text(encoding="utf-8") == dump_openapi(render_openapi())


def test_internal_gateway_is_not_published() -> None:
    schema = render_openapi()
    assert all(path.startswith("/api/") for path in schema["paths"])
