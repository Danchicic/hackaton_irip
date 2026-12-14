"""Model factories. Concrete clients live in infrastructure."""

from abc import ABC, abstractmethod
from typing import Literal

from langchain_core.language_models import BaseChatModel

StructuredMethod = Literal["function_calling", "json_schema", "json_mode"]


class ChatModelFactory(ABC):
    @property
    @abstractmethod
    def model_name(self) -> str: ...

    @property
    @abstractmethod
    def structured_method(self) -> StructuredMethod: ...

    @abstractmethod
    def create(self) -> BaseChatModel: ...

    @abstractmethod
    async def health(self) -> bool: ...


class EmbeddingModel(ABC):
    @property
    @abstractmethod
    def model_name(self) -> str: ...

    @property
    @abstractmethod
    def dimension(self) -> int: ...

    @abstractmethod
    async def embed_query(self, text: str) -> list[float]: ...

    @abstractmethod
    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
