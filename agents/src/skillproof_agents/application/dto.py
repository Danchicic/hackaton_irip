"""Exchange schemas between the backend and the service (docs/agents/prd.md, section 8)."""

from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, SecretStr


def _to_str(value: Any) -> Any:
    return str(value) if isinstance(value, int) else value


ExternalId = Annotated[str, BeforeValidator(_to_str), Field(min_length=1, max_length=200)]
# "github" and "archive" (ZIP uploaded from disk) are runnable projects deployed into a sandbox; "file" is a document.
SubmissionFormat = Literal["github", "archive", "file"]


def is_code_format(submission_format: str) -> bool:
    return submission_format != "file"


class Schema(BaseModel):
    model_config = ConfigDict(extra="ignore")


class DocumentRef(Schema):
    url: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    content_type: str
    original_name: str | None = None


class SandboxRef(Schema):
    gateway_url: str = Field(min_length=1)
    token: SecretStr
    workdir: str = "/workspace"
    # Chat only: whether the selected attempt's project is running. `stopped` — launch it with `app_deploy`.
    status: Literal["running", "stopped"] | None = None


class RequirementSource(Schema):
    kind: Literal["methodology", "memory", "chat", "manual", "profile"]
    ref: str | None = None
    label: str | None = None


class DraftRequirement(Schema):
    id: str
    text: str
    check_hint: str | None = None
    sources: list[RequirementSource] = Field(default_factory=list)
    updated_by: Literal["teacher", "agent"] | None = None

    @property
    def is_manual(self) -> bool:
        return self.updated_by == "teacher" or any(s.kind == "manual" for s in self.sources)


class DraftQuestion(Schema):
    id: str | None = None
    kind: Literal["open", "closed"]
    text: str
    options: list[str] = Field(default_factory=list)
    correct_option: str | None = None
    reference_answer: str | None = None


class AssignmentDraft(Schema):
    requirements: list[DraftRequirement] = Field(default_factory=list)
    questions: list[DraftQuestion] = Field(default_factory=list)


class CreateAssignmentChat(Schema):
    teacher_id: ExternalId
    discipline_id: ExternalId
    assignment_version_ref: ExternalId


class CreateSubmissionChat(Schema):
    attempt_id: ExternalId
    review_run_id: UUID | None = None


class AssignmentMessageRequest(Schema):
    text: str = Field(min_length=1, max_length=8000)
    draft: AssignmentDraft = Field(default_factory=AssignmentDraft)
    submission_format: SubmissionFormat = "github"
    use_methodology: bool = True
    use_memory: bool = True
    methodology: DocumentRef | None = None


class AssignmentQuestionsRequest(Schema):
    kind: Literal["open", "closed"]
    count: int = Field(default=3, ge=1, le=20)
    text: str | None = Field(default=None, max_length=4000)
    draft: AssignmentDraft = Field(default_factory=AssignmentDraft)
    submission_format: SubmissionFormat = "github"
    use_methodology: bool = True
    use_memory: bool = True
    methodology: DocumentRef | None = None


class ReviewRequirement(Schema):
    id: ExternalId
    text: str
    check_hint: str | None = None


class CheckScenario(Schema):
    id: ExternalId | None = None
    title: str
    conditions: str | None = None
    steps: list[str] | str = Field(default_factory=list)
    expected: str | None = None


class ReviewRequest(Schema):
    attempt_id: ExternalId
    assignment_version_id: ExternalId
    requirements: list[ReviewRequirement] = Field(min_length=1)
    scenarios: list[CheckScenario] = Field(default_factory=list)
    feedback_mode: Literal["manual", "auto"] = "manual"
    feedback_rules: str | None = None
    submission_format: SubmissionFormat
    repo_url: str | None = None
    commit_sha: str | None = None
    sandbox: SandboxRef | None = None
    document: DocumentRef | None = None
    similarity: dict[str, Any] | None = None


class IndividualQuestionsRequest(Schema):
    count: int = Field(default=3, ge=1, le=10)
    text: str | None = Field(default=None, max_length=4000)


class SubmissionMessageRequest(Schema):
    text: str = Field(min_length=1, max_length=8000)
    submission_format: SubmissionFormat
    sandbox: SandboxRef | None = None
    document: DocumentRef | None = None
    requirements: list[ReviewRequirement] | None = None


class PublishedRequirement(Schema):
    id: ExternalId
    text: str
    check_hint: str | None = None
    sources: list[RequirementSource] = Field(default_factory=list)


class ProfileUpdateRequest(Schema):
    """Context of one publication: the update graph reads the chat itself and verifies it belongs to the teacher."""

    teacher_id: ExternalId
    discipline_id: ExternalId
    assignment_id: ExternalId
    version_id: ExternalId
    version_number: int = Field(ge=1)
    session_id: UUID | None = None
    requirements: list[PublishedRequirement] = Field(default_factory=list)


class PreferenceUpdate(Schema):
    statement: str | None = Field(default=None, min_length=1, max_length=500)
    applies_when: str | None = Field(default=None, max_length=500)
    action: str | None = Field(default=None, min_length=1, max_length=1000)


class MemoryRuleCreate(Schema):
    teacher_id: ExternalId
    discipline_id: ExternalId
    text: str = Field(min_length=1, max_length=4000)
    source_ref: str | None = Field(default=None, max_length=500)
    source: dict[str, Any] = Field(default_factory=dict)


class MemoryRuleUpdate(Schema):
    text: str | None = Field(default=None, min_length=1, max_length=4000)
    is_active: bool | None = None


class DocumentInspectRequest(DocumentRef):
    pass


def dump_request(model: BaseModel, *, reveal_secrets: bool) -> dict[str, Any]:
    """JSON-friendly dump. Sandbox tokens are kept only when explicitly requested."""
    data = model.model_dump(mode="json")
    sandbox = getattr(model, "sandbox", None)
    if isinstance(sandbox, SandboxRef) and isinstance(data.get("sandbox"), dict):
        data["sandbox"]["token"] = sandbox.token.get_secret_value() if reveal_secrets else "***"
    return data
