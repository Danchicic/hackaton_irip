"""HttpAgentClient: REST + SSE client of the agent service (docs/agents/prd.md, section 8)."""

import json
import uuid
from collections.abc import AsyncIterator, Mapping
from typing import Any

import httpx
import structlog

from skillproof.application.dto.agents import (
    AgentChatMessage,
    AgentEvent,
    AgentRunState,
    AssignmentChatInput,
    DocumentInspection,
    FileLink,
    MemoryRuleData,
    PreferenceData,
    ProfileUpdateInput,
    QuestionsGenerateInput,
    ReviewInput,
    SubmissionChatInput,
)
from skillproof.application.interfaces.agents import AgentClient, AgentSessionNotFoundError
from skillproof.config import Settings
from skillproof.domain.common.errors import ExternalServiceError, NotFoundError
from skillproof.infrastructure.agents import common

logger = structlog.get_logger()

SESSION_NOT_FOUND = "chat.not_found"


class HttpAgentClient(AgentClient):
    def __init__(self, client: httpx.AsyncClient, settings: Settings) -> None:
        self._client = client
        self._base = settings.agents_url.rstrip("/")
        self._token = settings.agents_service_token
        self._timeout = settings.agents_timeout_s
        self._inspect_timeout = settings.agent_inspect_timeout_s

    def _headers(self, idempotency_key: str | None = None) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self._token}"}
        request_id = structlog.contextvars.get_contextvars().get("request_id")
        if request_id:
            headers["X-Request-ID"] = str(request_id)
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: Mapping[str, str | list[str]] | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> Any:
        try:
            response = await self._client.request(
                method,
                f"{self._base}{path}",
                json=json_body,
                params=params,
                headers=self._headers(idempotency_key),
                timeout=timeout or self._timeout,
            )
        except httpx.HTTPError as exc:
            logger.warning("agent_request_failed", path=path, error_type=type(exc).__name__)
            raise ExternalServiceError("agents.unavailable", "Сервис агентов недоступен") from exc
        if response.status_code == 404:
            if _problem_code(response) == SESSION_NOT_FOUND:
                raise AgentSessionNotFoundError
            raise NotFoundError("agents.not_found", "Объект в сервисе агентов не найден")
        if response.status_code >= 400:
            logger.warning("agent_request_rejected", path=path, status=response.status_code)
            raise ExternalServiceError("agents.error", f"Сервис агентов вернул {response.status_code}")
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def _stream(self, path: str, body: dict[str, Any], idempotency_key: str) -> AsyncIterator[AgentEvent]:
        headers = self._headers(idempotency_key) | {"Accept": "text/event-stream"}
        timeout = httpx.Timeout(self._timeout, read=600.0)
        try:
            async with self._client.stream(
                "POST", f"{self._base}{path}", json=body, headers=headers, timeout=timeout
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    if response.status_code == 404 and _problem_code(response) == SESSION_NOT_FOUND:
                        raise AgentSessionNotFoundError
                    logger.warning("agent_stream_rejected", path=path, status=response.status_code)
                    raise ExternalServiceError("agents.error", f"Сервис агентов вернул {response.status_code}")
                event_type = "message"
                data_lines: list[str] = []
                async for line in response.aiter_lines():
                    if line == "":
                        if data_lines:
                            yield _event(event_type, "\n".join(data_lines))
                        event_type, data_lines = "message", []
                    elif line.startswith(":"):
                        continue
                    elif line.startswith("event:"):
                        event_type = line[6:].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line[5:].lstrip())
                if data_lines:
                    yield _event(event_type, "\n".join(data_lines))
        except httpx.HTTPError as exc:
            logger.warning("agent_stream_failed", path=path, error_type=type(exc).__name__)
            raise ExternalServiceError("agents.unavailable", "Сервис агентов недоступен") from exc

    # --- assignment chat ---------------------------------------------------------------------

    async def create_assignment_chat(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, assignment_version_id: uuid.UUID
    ) -> str:
        data = await self._request(
            "POST",
            "/assignment-chats",
            json_body={
                "teacher_id": str(teacher_id),
                "discipline_id": str(discipline_id),
                "assignment_version_ref": str(assignment_version_id),
            },
        )
        return str(data["session_id"])

    def stream_assignment_message(
        self, session_id: str, payload: AssignmentChatInput, idempotency_key: str
    ) -> AsyncIterator[AgentEvent]:
        body = {
            "text": payload.text,
            "draft": common.draft(payload.draft),
            "submission_format": payload.submission_format,
            "use_methodology": payload.use_methodology,
            "use_memory": payload.use_memory,
            "methodology": common.file_link(payload.methodology),
        }
        return self._stream(f"/assignment-chats/{_session(session_id)}/messages", body, idempotency_key)

    def stream_assignment_questions(
        self, session_id: str, payload: QuestionsGenerateInput, idempotency_key: str
    ) -> AsyncIterator[AgentEvent]:
        body = {
            "kind": payload.kind,
            "count": payload.count,
            "draft": common.draft(payload.draft),
            "submission_format": payload.submission_format,
            "methodology": common.file_link(payload.methodology),
        }
        return self._stream(f"/assignment-chats/{_session(session_id)}/questions/generate", body, idempotency_key)

    async def assignment_chat_messages(self, session_id: str) -> list[AgentChatMessage]:
        data = await self._request("GET", f"/assignment-chats/{_session(session_id)}/messages")
        return [common.chat_message(m) for m in (data or {}).get("items", [])]

    # --- reviews -----------------------------------------------------------------------------

    async def start_review(self, payload: ReviewInput, idempotency_key: str) -> str:
        body = {
            "attempt_id": str(payload.attempt_id),
            "assignment_version_id": str(payload.assignment_version_id),
            "submission_format": payload.submission_format,
            "feedback_mode": payload.feedback_mode,
            "requirements": payload.requirements,
            "scenarios": payload.scenarios,
            "repo_url": payload.repo_url,
            "commit_sha": payload.commit_sha,
            "sandbox": common.sandbox(payload.sandbox),
            "document": common.file_link(payload.document),
            "similarity": payload.similarity,
        }
        data = await self._request("POST", "/reviews", json_body=body, idempotency_key=idempotency_key)
        return str(data["run_id"])

    async def generate_individual_questions(self, review_run_id: str, idempotency_key: str) -> str:
        data = await self._request(
            "POST",
            f"/reviews/{review_run_id}/questions/generate",
            json_body={"count": 3},
            idempotency_key=idempotency_key,
        )
        return str(data["run_id"])

    async def get_run(self, run_id: str) -> AgentRunState:
        return common.run_state(await self._request("GET", f"/runs/{run_id}"))

    # --- submission chat ---------------------------------------------------------------------

    async def create_submission_chat(self, attempt_id: uuid.UUID, review_run_id: str | None) -> str:
        data = await self._request(
            "POST",
            "/submission-chats",
            json_body={"attempt_id": str(attempt_id), "review_run_id": _uuid_or_none(review_run_id)},
        )
        return str(data["session_id"])

    def stream_submission_message(
        self, session_id: str, payload: SubmissionChatInput, idempotency_key: str
    ) -> AsyncIterator[AgentEvent]:
        body = {
            "text": payload.text,
            "submission_format": payload.submission_format,
            "sandbox": common.sandbox(payload.sandbox),
            "document": common.file_link(payload.document),
        }
        return self._stream(f"/submission-chats/{_session(session_id)}/messages", body, idempotency_key)

    async def submission_chat_messages(self, session_id: str) -> list[AgentChatMessage]:
        data = await self._request("GET", f"/submission-chats/{_session(session_id)}/messages")
        return [common.chat_message(m) for m in (data or {}).get("items", [])]

    # --- memory ------------------------------------------------------------------------------

    @staticmethod
    def _scope(teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> dict[str, str]:
        return {"teacher_id": str(teacher_id), "discipline_id": str(discipline_id)}

    async def list_memory_rules(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> list[MemoryRuleData]:
        data = await self._request("GET", "/memory/rules", params=self._scope(teacher_id, discipline_id))
        return [common.memory_rule(r) for r in (data or {}).get("items", [])]

    async def create_memory_rule(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, text: str, source_ref: str | None
    ) -> MemoryRuleData:
        body = self._scope(teacher_id, discipline_id) | {"text": text, "source_ref": source_ref}
        return common.memory_rule(await self._request("POST", "/memory/rules", json_body=body))

    async def update_memory_rule(
        self, rule_id: str, teacher_id: uuid.UUID, discipline_id: uuid.UUID, text: str
    ) -> MemoryRuleData:
        data = await self._request(
            "PATCH", f"/memory/rules/{rule_id}", json_body={"text": text}, params=self._scope(teacher_id, discipline_id)
        )
        return common.memory_rule(data)

    async def delete_memory_rule(self, rule_id: str, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> None:
        await self._request("DELETE", f"/memory/rules/{rule_id}", params=self._scope(teacher_id, discipline_id))

    async def start_profile_update(self, payload: ProfileUpdateInput, idempotency_key: str) -> str:
        data = await self._request(
            "POST", "/profile/updates", json_body=common.profile_update_body(payload), idempotency_key=idempotency_key
        )
        return str(data["run_id"])

    async def list_preferences(self, teacher_id: uuid.UUID, discipline_ids: list[uuid.UUID]) -> list[PreferenceData]:
        params: dict[str, str | list[str]] = {
            "teacher_id": str(teacher_id),
            "discipline_id": [str(d) for d in discipline_ids],
        }
        data = await self._request("GET", "/profile/preferences", params=params)
        return [common.preference(p) for p in (data or {}).get("items", [])]

    async def update_preference(
        self, teacher_id: uuid.UUID, preference_id: str, changes: dict[str, str]
    ) -> PreferenceData:
        data = await self._request(
            "PATCH",
            f"/profile/preferences/{preference_id}",
            json_body=changes,
            params={"teacher_id": str(teacher_id)},
        )
        return common.preference(data)

    async def delete_preference(self, teacher_id: uuid.UUID, preference_id: str) -> None:
        await self._request("DELETE", f"/profile/preferences/{preference_id}", params={"teacher_id": str(teacher_id)})

    async def inspect_document(self, document: FileLink) -> DocumentInspection:
        data = await self._request(
            "POST",
            "/documents/inspect",
            json_body={"url": document.url, "sha256": document.sha256, "content_type": document.content_type},
            timeout=self._inspect_timeout,
        )
        return DocumentInspection(
            page_count=data.get("page_count"),
            text=str(data.get("text") or ""),
            outline=list(data.get("outline") or []),
            text_truncated=bool(data.get("text_truncated")),
        )


def _event(event_type: str, raw: str) -> AgentEvent:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = {"text": raw}
    return AgentEvent(type=event_type, data=data if isinstance(data, dict) else {"value": data})


def _problem_code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return str(body.get("code")) if isinstance(body, dict) and body.get("code") else None


def _session(session_id: str) -> str:
    """Chat sessions are UUIDs in the agent service; anything else is a leftover of demo data."""
    try:
        return str(uuid.UUID(session_id))
    except ValueError:
        raise AgentSessionNotFoundError from None


def _uuid_or_none(value: str | None) -> str | None:
    """Agent run ids are UUIDs; demo data uses synthetic ids that the agent service does not know."""
    try:
        return str(uuid.UUID(value)) if value else None
    except ValueError:
        return None
