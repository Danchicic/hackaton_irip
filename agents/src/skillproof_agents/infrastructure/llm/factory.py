"""Model factories: OpenAI-compatible API or the deterministic fake."""

import hashlib
import math
import re

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from skillproof_agents.application.interfaces.llm import ChatModelFactory, EmbeddingModel, StructuredMethod
from skillproof_agents.config import Settings
from skillproof_agents.infrastructure.llm.fake.model import FakeChatModel


class OpenAIChatModelFactory(ChatModelFactory):
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def model_name(self) -> str:
        return self._settings.llm_model

    @property
    def structured_method(self) -> StructuredMethod:
        return self._settings.llm_structured_method

    def create(self) -> BaseChatModel:
        s = self._settings
        return ChatOpenAI(
            model=s.llm_model,
            base_url=s.openai_base_url,
            api_key=s.openai_api_key,
            temperature=s.llm_temperature,
            timeout=s.llm_timeout_s,
            # The OpenAI SDK retries 429, 5xx and timeouts with exponential backoff.
            max_retries=s.llm_max_retries,
            stream_usage=True,
        )

    async def health(self) -> bool:
        s = self._settings
        base = (s.openai_base_url or "https://api.openai.com/v1").rstrip("/")
        headers = {"Authorization": f"Bearer {s.openai_api_key.get_secret_value()}"} if s.openai_api_key else {}
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                response = await client.get(f"{base}/models", headers=headers)
            return response.status_code < 500
        except httpx.HTTPError:
            return False


class FakeChatModelFactory(ChatModelFactory):
    @property
    def model_name(self) -> str:
        return "skillproof-fake"

    @property
    def structured_method(self) -> StructuredMethod:
        return "function_calling"

    def create(self) -> BaseChatModel:
        return FakeChatModel()

    async def health(self) -> bool:
        return True


class OpenAIEmbeddingModel(EmbeddingModel):
    def __init__(self, settings: Settings) -> None:
        self._name = settings.embedding_model
        self._dimension = settings.embedding_dimensions
        self._client = OpenAIEmbeddings(
            model=settings.embedding_model,
            openai_api_base=settings.openai_base_url,
            openai_api_key=settings.openai_api_key,
            dimensions=settings.embedding_dimensions,
            max_retries=settings.llm_max_retries,
            # Non-OpenAI providers do not accept pre-tokenised input.
            check_embedding_ctx_length=False,
        )

    @property
    def model_name(self) -> str:
        return self._name

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed_query(self, text: str) -> list[float]:
        return await self._client.aembed_query(text)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._client.aembed_documents(texts)


_TOKEN = re.compile(r"[\wА-Яа-яЁё]{3,}")


class HashEmbeddingModel(EmbeddingModel):
    """Deterministic bag-of-stems hashing embedding: similar wording gives similar vectors."""

    def __init__(self, dimension: int = 256) -> None:
        self._dimension = dimension

    @property
    def model_name(self) -> str:
        return "hash-embedding"

    @property
    def dimension(self) -> int:
        return self._dimension

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self._dimension
        for token in _TOKEN.findall(text.lower().replace("ё", "е")):
            stem = token[:6]
            digest = hashlib.sha256(stem.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % self._dimension
            vector[index] += 1.0 if digest[4] % 2 == 0 else -1.0
        if not any(vector):
            vector[0] = 1.0  # cosine distance is undefined for a zero vector
        norm = math.sqrt(sum(v * v for v in vector))
        return [v / norm for v in vector]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]
