"""Доменная сущность Project (не зависит от SQLAlchemy)."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    ObjectType,
    ObjectTypeSource,
    StageType,
)


class ProjectNotFoundError(Exception):
    """Проект не найден (роуты отображают в 404)."""


class ProjectOwnerRequiredError(Exception):
    """Проект нельзя оставить без владельца (правило П-1/П-3).

    `change_owner(..., new_owner_id=None)` запрещён (аудит безопасности F-1):
    проект без `owner_user_id` не имеет и `gip`-членства, поэтому после
    перевода изоляции на членство (R3.1, правило П-3 «нет членства — нет
    доступа») он становится невидимым всем, кроме администратора, а прежний
    владелец, понижённый до `observer`, сохраняет чтение. Проект удаляется или
    закрывается отдельной операцией, а не обнулением владельца.
    """


class ProjectOwnerNotFoundError(Exception):
    """Целевого владельца нет среди пользователей (роуты отображают в 404).

    Отдельно от `ProjectNotFoundError`: несуществующий `new_owner_id` не должен
    доходить до `INSERT` и падать `IntegrityError` (500) — аудит F-1, сценарий 2.
    """


class ProjectOwnerInactiveError(Exception):
    """Целевой владелец деактивирован (`users.is_active = false`) — 409.

    Передача проекта деактивированной учётке делает проект неуправляемым:
    вход такому пользователю закрыт (`auth_service`, `dependencies`).
    """


class ProjectOwnerChangeDeniedError(Exception):
    """Актору не разрешено менять владельца проекта (роуты отображают в 403).

    Доменная проверка, а не проверка в роуте: в R3.1 гвард изоляции станет
    membership-based и перестанет быть owner-only, поэтому право на смену
    владельца обязано проверяться внутри сервиса (аудит безопасности F-1).
    """


@dataclass
class Project:
    """Проект."""

    name: str
    code: str
    #: Стадия проекта. `None` — строка `projects.stage` в БД **не читается**
    #: как стадия домена (дефект данных: бэкап, ручная правка, откат кода).
    #: Такое значение допустимо только у строки, полученной агрегирующим
    #: чтением (`get_all`/`get_by_member`): список отдаётся целиком, строка
    #: помечается фактическим кодом в `stage_raw`. Молчаливой подмены `PD`
    #: нет — `None` и есть признак «стадия неизвестна». Карточка проекта и
    #: чтение этапов по-прежнему дают доменный `409` (`UnknownStageError`).
    stage: StageType | None = StageType.PD
    #: Фактический код стадии из БД, если он не из перечня (дефект данных).
    #: Заполняется только терпимым чтением (`stage=None`); для здоровой строки
    #: — `None`. Наружу отдаётся очищенным (`safe_stage_code`), чтобы значение
    #: не могло переформатировать ответ.
    stage_raw: str | None = None
    # Тип объекта — вторая половина ключа пресета СОД (К0-b, ред. 2.1 §3.3).
    # Приходит из СОД вместе с составом разделов (К0-a) и хранится в зеркале
    # проекта (Г4): без него нельзя выбрать пресет из 8 комбинаций. None —
    # СОД тип ещё не сообщал (pull К0-a не выполнялся).
    object_type: ObjectType | None = None
    # Кем задано значение `object_type` (К0-a, ред. 2.5 §3.1, Г5): `sod` —
    # человеком в СОД (норма), `gip` — разовым заданием ГИП (§3.7). None —
    # СОД признак не сообщал (снимков с полем ещё не приходило либо тип
    # объекта не задан). Поле только **описывает** происхождение: права менять
    # тип объекта повторно оно не даёт, а ручная правка в СОД снимает признак
    # на следующем pull (СОД побеждает, §3.4).
    object_type_source: ObjectTypeSource | None = None
    client: str | None = None
    contract_number: str | None = None
    data_security_level: DataSecurityLevel = DataSecurityLevel.GREEN
    # Deprecated (решение D2, шаг R2.3): колонка остаётся в схеме и пишется
    # правилом П-1 «двойная запись», но в решении об доступе не участвует —
    # доступ решает членство (`project_members`). Доступ по колонке вернуть
    # нельзя: это третий путь изоляции и он роняет test_membership_isolation.
    owner_user_id: UUID | None = None
    # Организация-заказчик работ (пакет R1.2). None — организация не задана.
    organization_id: UUID | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
