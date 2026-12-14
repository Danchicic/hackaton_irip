import os

import pytest

from skillproof_agents.config import Settings
from skillproof_agents.infrastructure.llm.factory import OpenAIChatModelFactory


@pytest.fixture(scope="session")
def real_model_factory() -> OpenAIChatModelFactory:
    if not os.environ.get("OPENAI_API_KEY"):
        pytest.skip("OPENAI_API_KEY is not set: evals need a real model")
    # EVAL_LLM_MODEL lets evals run on a cheaper model than the service; empty means LLM_MODEL.
    settings = Settings(llm_provider="openai")
    eval_model = os.environ.get("EVAL_LLM_MODEL")
    if eval_model:
        settings = settings.model_copy(update={"llm_model": eval_model})
    return OpenAIChatModelFactory(settings)
