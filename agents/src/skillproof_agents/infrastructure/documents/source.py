"""Downloads documents by presigned URL and verifies their checksum."""

import hashlib

import httpx

from skillproof_agents.application.dto import DocumentRef
from skillproof_agents.application.interfaces.documents import DocumentError, DocumentSource


class HttpDocumentSource(DocumentSource):
    def __init__(self, *, max_bytes: int, timeout_s: float) -> None:
        self._max_bytes = max_bytes
        self._timeout = timeout_s

    async def fetch(self, ref: DocumentRef) -> bytes:
        if not ref.url.startswith(("http://", "https://")):
            raise DocumentError("Поддерживаются только http(s)-ссылки", code="document.bad_url")
        digest = hashlib.sha256()
        chunks: list[bytes] = []
        size = 0
        try:
            async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
                async with client.stream("GET", ref.url) as response:
                    if response.status_code >= 400:
                        raise DocumentError(
                            f"Файл недоступен: HTTP {response.status_code}", code="document.unavailable"
                        )
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > self._max_bytes:
                            raise DocumentError("Файл больше допустимого размера", code="document.too_large")
                        digest.update(chunk)
                        chunks.append(chunk)
        except httpx.HTTPError as exc:
            raise DocumentError(f"Не удалось скачать файл: {type(exc).__name__}", code="document.unavailable") from exc
        if digest.hexdigest() != ref.sha256.lower():
            raise DocumentError("sha256 файла не совпадает с переданным", code="document.checksum_mismatch")
        return b"".join(chunks)
