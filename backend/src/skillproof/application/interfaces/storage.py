from abc import ABC, abstractmethod
from datetime import timedelta


class FileStorage(ABC):
    @abstractmethod
    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    async def get(self, bucket: str, key: str) -> bytes: ...

    @abstractmethod
    async def delete(self, bucket: str, key: str) -> None: ...

    @abstractmethod
    async def presigned_url(
        self, bucket: str, key: str, ttl: timedelta, *, filename: str | None = None, public: bool
    ) -> str:
        """Presigned GET URL. ``public=True`` — for browsers, otherwise for internal services."""
