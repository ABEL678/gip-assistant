"""S3-адаптер хранилища (prod: Cloud.ru Object Storage, MinIO).

boto3 — синхронный клиент, поэтому все вызовы обёрнуты в `asyncio.to_thread`:
эндпоинты асинхронные, блокировать event loop нельзя.
"""

import asyncio
import logging
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from backend.src.domain.ports.storage_port import (
    StorageError,
    StorageObjectNotFoundError,
    StoragePort,
)

logger = logging.getLogger(__name__)

_NOT_FOUND_CODES = frozenset({"404", "NoSuchKey", "NotFound"})


class S3StorageAdapter(StoragePort):
    """Хранилище в S3-совместимом бакете."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        region: str,
        bucket: str,
        access_key: str,
        secret_key: str,
    ) -> None:
        self._endpoint_url = endpoint_url or None
        self._region = region or None
        self._bucket = bucket
        self._access_key = access_key
        self._secret_key = secret_key
        self._client: Any = None

    async def save(
        self,
        key: str,
        data: bytes,
        content_type: str | None = None,
    ) -> str:
        await asyncio.to_thread(self._put, key, data, content_type)
        return key

    async def open(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get, key)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._remove, key)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._head, key)

    def get_presigned_url(self, key: str, ttl_seconds: int) -> str:
        """presigned GET (boto3); TTL ограничивает вызывающая сторона (≤ 900)."""
        try:
            return self._get_client().generate_presigned_url(
                "get_object",
                Params={"Bucket": self._require_bucket(), "Key": key},
                ExpiresIn=int(ttl_seconds),
            )
        except (ClientError, BotoCoreError) as err:
            raise StorageError(
                f"Не удалось выдать presigned URL для {key!r}"
            ) from err

    # ---------- Sync helpers (в asyncio.to_thread) ----------

    def _require_bucket(self) -> str:
        if not self._bucket:
            raise StorageError("S3_BUCKET не задан")
        return self._bucket

    def _get_client(self) -> Any:
        """Ленивое создание boto3-клиента (без сети)."""
        if self._client is None:
            self._client = boto3.client(
                "s3",
                endpoint_url=self._endpoint_url,
                region_name=self._region,
                aws_access_key_id=self._access_key or None,
                aws_secret_access_key=self._secret_key or None,
            )
        return self._client

    def _put(self, key: str, data: bytes, content_type: str | None) -> None:
        extra: dict[str, str] = {}
        if content_type:
            extra["ContentType"] = content_type
        try:
            self._get_client().put_object(
                Bucket=self._require_bucket(),
                Key=key,
                Body=data,
                **extra,
            )
        except (ClientError, BotoCoreError) as err:
            raise StorageError(f"Не удалось сохранить объект {key!r}") from err
        logger.info("storage_saved key=%s size=%s", key, len(data))

    def _get(self, key: str) -> bytes:
        try:
            response = self._get_client().get_object(
                Bucket=self._require_bucket(),
                Key=key,
            )
        except ClientError as err:
            if _is_not_found(err):
                raise StorageObjectNotFoundError(
                    f"Объект {key!r} не найден"
                ) from err
            raise StorageError(f"Не удалось прочитать объект {key!r}") from err
        except BotoCoreError as err:
            raise StorageError(f"Не удалось прочитать объект {key!r}") from err

        body = response["Body"]
        try:
            return body.read()
        finally:
            body.close()

    def _remove(self, key: str) -> None:
        try:
            self._get_client().delete_object(
                Bucket=self._require_bucket(),
                Key=key,
            )
        except (ClientError, BotoCoreError) as err:
            raise StorageError(f"Не удалось удалить объект {key!r}") from err
        logger.info("storage_deleted key=%s", key)

    def _head(self, key: str) -> bool:
        try:
            self._get_client().head_object(
                Bucket=self._require_bucket(),
                Key=key,
            )
        except ClientError as err:
            if _is_not_found(err):
                return False
            raise StorageError(f"Не удалось проверить объект {key!r}") from err
        except BotoCoreError as err:
            raise StorageError(f"Не удалось проверить объект {key!r}") from err
        return True


def _is_not_found(err: ClientError) -> bool:
    code = str(err.response.get("Error", {}).get("Code", ""))
    return code in _NOT_FOUND_CODES
