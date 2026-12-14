from abc import ABC, abstractmethod


class CodeHostingChecker(ABC):
    @abstractmethod
    async def is_public_repository(self, owner: str, repo: str) -> bool | None:
        """``True``/``False`` if known, ``None`` if the hosting could not be reached."""
