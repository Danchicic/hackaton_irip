"""Serialises profile updates of one teacher across workers (parallel publications, redelivered tasks)."""

from abc import ABC, abstractmethod
from contextlib import AbstractAsyncContextManager


class ProfileLock(ABC):
    @abstractmethod
    def hold(self, teacher_id: str) -> AbstractAsyncContextManager[None]: ...
