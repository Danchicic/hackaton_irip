"""Pure parts of the application and infrastructure layers: no I/O."""

import uuid
from typing import Any

from skillproof.application.academic.demo_files import make_pdf
from skillproof.application.assignments.draft_ops import _correct_index
from skillproof.application.interfaces.security import AccessClaims
from skillproof.application.submissions.common import AUDIENCE_KEY
from skillproof.domain.identity.entities import Role
from skillproof.infrastructure.agents.common import draft
from skillproof.infrastructure.agents.fake_client import inspect_bytes
from skillproof.infrastructure.similarity.shingles import ShingleSimilarityChecker
from skillproof.presentation.ws.hub import Connection, ConnectionHub


def test_correct_option_is_mapped_by_text_first() -> None:
    assert _correct_index(["200", "201", "204"], "201") == 1
    assert _correct_index(["POST", "PUT"], 1) == 1
    assert _correct_index(["POST", "PUT"], "PATCH") is None
    assert _correct_index(["a"], 5) is None


def test_draft_for_agents_sends_option_text() -> None:
    from skillproof.application.dto.agents import DraftSnapshot

    snapshot = DraftSnapshot(
        requirements=[],
        questions=[{"id": "q", "kind": "closed", "text": "?", "options": ["200", "201"], "correct_option": 1}],
    )
    assert draft(snapshot)["questions"][0]["correct_option"] == "201"


def test_similarity_detects_copies_and_ignores_template() -> None:
    checker = ShingleSimilarityChecker()
    code = "def create(notes, note):\n    note_id = len(notes) + 1\n    notes[note_id] = note\n    return note_id\n" * 3
    other = "class Router:\n    def handle(self, request):\n        return self.dispatch(request.path)\n" * 3
    same = checker.compare([("a.py", code)], [(uuid.uuid4(), [("b.py", code)])], None)
    different = checker.compare([("a.py", code)], [(uuid.uuid4(), [("b.py", other)])], None)
    assert same.score > 0.9
    assert different.score < 0.2
    assert checker.compare([("a.py", code)], [(uuid.uuid4(), [("b.py", code)])], template=[("t.py", code)]).score == 0


def test_generated_pdf_page_count_is_detected() -> None:
    assert inspect_bytes(make_pdf("Report", 7), "application/pdf").page_count == 7


class _Socket:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


async def test_hub_hides_teacher_only_events_from_students() -> None:
    hub = ConnectionHub()
    teacher_socket, student_socket = _Socket(), _Socket()
    teacher = Connection(teacher_socket)  # type: ignore[arg-type]
    student = Connection(student_socket)  # type: ignore[arg-type]
    teacher.claims = AccessClaims(user_id=uuid.uuid4(), role=Role.TEACHER)
    student.claims = AccessClaims(user_id=uuid.uuid4(), role=Role.STUDENT)
    for connection in (teacher, student):
        connection.channels.add("submission:1")
        hub.add(connection)
    await hub.dispatch({"channel": "submission:1", "event": "sandbox.status", "data": {AUDIENCE_KEY: "teacher"}})
    await hub.dispatch({"channel": "submission:1", "event": "grade.updated", "data": {"value": 5}})
    await hub.dispatch({"channel": "submission:2", "event": "grade.updated", "data": {}})
    assert [m["event"] for m in teacher_socket.sent] == ["sandbox.status", "grade.updated"]
    assert [m["event"] for m in student_socket.sent] == ["grade.updated"]
    assert all(AUDIENCE_KEY not in m["data"] for m in teacher_socket.sent)
