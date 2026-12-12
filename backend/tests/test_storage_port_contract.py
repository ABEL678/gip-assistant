"""Контракт порта хранилища: тип исключения «объект не найден» (долг №1).

Кейс жил в `test_document_versions_routes.py` и числился в реестре долга
`enforce_ownership` — ошибочно: он не строит приложение и не делает ни одного
HTTP-запроса, поэтому заглушка гварда к нему не относилась, а метрика
приписывала модулю «тест под заглушённым гвардом» (инвентаризация долга №1,
05.07.2026). Проверка вынесена туда, где она имеет смысл: предмет — порт
(`domain/ports/storage_port.py`), а не роуты версий документа.
"""

from backend.src.domain.ports.storage_port import StorageObjectNotFoundError


def test_storage_error_type_importable() -> None:
    """StorageObjectNotFoundError — публичный контракт порта (не адаптера)."""
    assert issubclass(StorageObjectNotFoundError, RuntimeError)
