from datetime import timedelta
from typing import TYPE_CHECKING
from urllib.parse import quote

import aioboto3
from aiobotocore.config import AioConfig

from skillproof.application.interfaces.storage import FileStorage
from skillproof.config import Settings

if TYPE_CHECKING:
    from types_aiobotocore_s3.client import S3Client


class MinioFileStorage(FileStorage):
    """S3 API (MinIO). Internal endpoint for I/O and agents, public endpoint for browser links."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._session = aioboto3.Session(
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
        )
        self._config = AioConfig(signature_version="s3v4", s3={"addressing_style": "path"})

    def _client(self, endpoint: str) -> S3Client:
        return self._session.client("s3", endpoint_url=endpoint, config=self._config)  # type: ignore[return-value]

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        async with self._client(self._settings.s3_endpoint) as s3:
            await s3.put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)

    async def get(self, bucket: str, key: str) -> bytes:
        async with self._client(self._settings.s3_endpoint) as s3:
            response = await s3.get_object(Bucket=bucket, Key=key)
            async with response["Body"] as body:
                return await body.read()

    async def delete(self, bucket: str, key: str) -> None:
        async with self._client(self._settings.s3_endpoint) as s3:
            await s3.delete_object(Bucket=bucket, Key=key)

    async def presigned_url(
        self, bucket: str, key: str, ttl: timedelta, *, filename: str | None = None, public: bool
    ) -> str:
        endpoint = self._settings.s3_public_endpoint if public else self._settings.s3_endpoint
        params: dict[str, str] = {"Bucket": bucket, "Key": key}
        if filename:
            params["ResponseContentDisposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
        async with self._client(endpoint) as s3:
            return await s3.generate_presigned_url("get_object", Params=params, ExpiresIn=int(ttl.total_seconds()))

    async def ping(self) -> None:
        async with self._client(self._settings.s3_endpoint) as s3:
            await s3.head_bucket(Bucket=self._settings.s3_bucket_methodology)
