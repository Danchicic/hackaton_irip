"""Story 3 on the synthetic fixtures: template excluded, renaming does not hide a copy, places on both sides."""

import json
import uuid
from pathlib import Path

from skillproof.infrastructure.similarity.shingles import ShingleSimilarityChecker

FIXTURES = Path(__file__).resolve().parents[3] / "e2e" / "fixtures" / "similarity"
EXPECTED = json.loads((FIXTURES / "expected.json").read_text())


def sources(name: str) -> list[tuple[str, str]]:
    root = FIXTURES / name
    return sorted(
        (p.relative_to(root).as_posix(), p.read_text()) for p in root.rglob("*.py") if "__pycache__" not in p.parts
    )


def test_renamed_copy_is_found_with_lines_in_both_versions_and_template_is_excluded() -> None:
    checker = ShingleSimilarityChecker()
    template = sources("template")
    a, b, c = sources("sub-a"), sources("sub-b"), sources("sub-c")
    ib, ic = uuid.uuid4(), uuid.uuid4()
    outcome = checker.compare(a, [(ib, b), (ic, c)], template)
    by_id = {m["attempt_id"]: m for m in outcome.matches}
    assert by_id[str(ib)]["score"] >= 0.6
    assert str(ic) not in by_id or by_id[str(ic)]["score"] < 0.3
    own = EXPECTED["own_code"]
    for fragment in by_id[str(ib)]["fragments"]:
        for side, name in (("a", "sub-a"), ("b", "sub-b")):
            place = fragment[side]
            assert place["path"] == own[name]["file"]
            lo, hi = own[name]["lines"]
            assert lo <= place["start"] <= place["end"] <= hi

    # Without excluding the template, the shared starter code alone makes even the independent work similar.
    raw = checker.compare(a, [(ic, c)], None)
    assert raw.score > checker.compare(a, [(ic, c)], template).score


def test_identical_template_only_submissions_are_not_similar() -> None:
    checker = ShingleSimilarityChecker()
    template = sources("template")
    assert checker.compare(template, [(uuid.uuid4(), template)], template).score == 0
