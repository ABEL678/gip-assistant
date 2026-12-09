"""Порт объектного хранилища файлов (M4).

Спека 8.0 §0.3 п.10: байты файлов не ходят в JSON-payload и не лежат в БД.
В домене и БД — только ключ объекта (`s3_key`); сами байты — в хранилище
(локальный FS в dev, S3/MinIO в prod).

Порт не зависит ни от чего внешнего: чистый stdlib.
"""

from abc import ABC, abstractmethod


class StorageError(RuntimeError):
    """Ошибка хранилища (недоступность, отказ бэкенда, неверный конфиг)."""


class StorageObjectNotFoundError(StorageError):
    """Объект по ключу не найден."""


class StoragePort(ABC):
    """Контракт хранилища файлов проекта."""

    @abstractmethod
    async def save(
        self,
        key: str,
        data: bytes,
        content_type: str | None = None,
    ) -> str:
        """Сохранить объект по ключу. Возвращает ключ объекта.

        Повторный `save` с тем же ключом перезаписывает объект.
        """

    @abstractmethod
    async def open(self, key: str) -> bytes:
        """Прочитать объект по ключу.

        Raises:
            StorageObjectNotFoundError: объекта нет.
        """

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Удалить объект. Отсутствие объекта ошибкой не считается."""

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """Есть ли объект по ключу."""

    @abstractmethod
    def get_presigned_url(self, key: str, ttl_seconds: int) -> str:
        """Сгенерировать presigned GET-URL (S3-контур).

        Args:
            key: Ключ объекта (зона `exchange` для спайна).
            ttl_seconds: Срок жизни; вызывающая сторона ограничивает ≤ 900 с.

        Raises:
            NotImplementedError: бэкенд не поддерживает presigned (local).
        """
