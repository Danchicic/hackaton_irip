"""Tool sets are chosen in code, by agent and submission format, before calling the model."""

from typing import Literal

from skillproof_agents.application.dto import SubmissionFormat, is_code_format
from skillproof_agents.application.tools.app import APP_TOOLS, DEPLOY_TOOL
from skillproof_agents.application.tools.base import ToolSpec
from skillproof_agents.application.tools.context import MEMORY_TOOL, REPORT_TOOL, SCENARIO_TOOL
from skillproof_agents.application.tools.document import DOCUMENT_TOOLS
from skillproof_agents.application.tools.repo import REPO_TOOLS
from skillproof_agents.application.tools.workspace import WORKSPACE_TOOLS


def assignment_toolset(*, methodology: bool, memory: bool) -> list[ToolSpec]:
    tools: list[ToolSpec] = []
    if methodology:
        tools += DOCUMENT_TOOLS
    if memory:
        tools.append(MEMORY_TOOL)
    return tools


def submission_toolset(submission_format: SubmissionFormat, *, agent: Literal["review", "assistant"]) -> list[ToolSpec]:
    if is_code_format(submission_format):
        tools = [*REPO_TOOLS, *APP_TOOLS, *WORKSPACE_TOOLS]
    else:
        # VM tools are disabled for documents (architecture.md).
        tools = list(DOCUMENT_TOOLS)
    if agent == "assistant":
        tools += [REPORT_TOOL, SCENARIO_TOOL]
        if is_code_format(submission_format):
            # Only the chat launches the selected version; a review works on the environment the backend deployed.
            tools.append(DEPLOY_TOOL)
    return tools
