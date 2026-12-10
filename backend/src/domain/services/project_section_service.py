"""ProjectSectionService — правила разделов проекта (подзадача R1.3).

Раздел — сущность проекта (план `_analysis/plan_roles_v3.md`, §1.5), поэтому
жизненный цикл кода описан правилами:

- **П-4 (переименование)**: `name` и `order` правятся всегда, `code` — только
  пока на раздел не ссылается ни один факт. Код — ключ стыковки со спайном и
  СОД, его молчаливая смена расходится с выгрузками.
- **П-5 (удаление)**: используемый раздел удалить нельзя (`409`); свободный
  раздел удаляется физически (признака `is_active` нет — как в СОД).
- **Атомарность (замечание M-3 аудита R1.1–R1.3)**: условие «нет ссылок»
  проверяется **внутри** того же `DELETE`/`UPDATE`, а не отдельным `SELECT`
  перед записью. Раньше между `count_references` и записью оставалось окно, в
  которое параллельная транзакция успевала вставить факт со строковым
  `section_code` — ровно то, от чего защищают П-4/П-5.
- **Дубль кода в проекте** — конфликт (`UNIQUE(project_id, code)`), проверка
  до INSERT, чтобы вызывающий слой получил 409, а не `IntegrityError`.

Домен остаётся без I/O: все запросы — через порт
`ProjectSectionRepository`. Сервис отвечает `ProjectSectionConflictError`
(409 в роуте R2.6) и `ProjectSectionNotFoundError` (404).
"""

from __future__ import annotations

from uuid import UUID

from backend.src.domain.entities.project_section import (
    SECTION_CODE_MAX_LENGTH,
    SECTION_NAME_MAX_LENGTH,
    ProjectSection,
    ProjectSectionConflictError,
    ProjectSectionNotFoundError,
)
from backend.src.domain.ports.repositories import ProjectSectionRepository

#: Сколько раз сервис пробует атомарный DELETE. Единственная причина повтора —
#: вырожденный случай «ссылки исчезли между попытками»; гонку «факт появился
#: после проверки» закрывает сам `DELETE … WHERE NOT EXISTS`, а не повтор.
#: Ограничение сверху нужно, чтобы сбой не превратился в бесконечный цикл:
#: после попыток сервис отказывает (409), а не удаляет используемый раздел.
_DELETE_ATTEMPTS: int = 3


class ProjectSectionService:
    """Сервис разделов проекта: состав, правка, удаление."""

    def __init__(self, section_repo: ProjectSectionRepository) -> None:
        self._section_repo = section_repo

    # ---------- Чтение ----------

    async def list_sections(self, project_id: UUID) -> list[ProjectSection]:
        """Разделы проекта в порядке `order`."""
        return await self._section_repo.list_by_project(project_id)

    async def list_codes(self, project_id: UUID) -> list[str]:
        """Коды разделов проекта — вход валидатора гранулярности."""
        return await self._section_repo.list_codes(project_id)

    async def get_section(self, section_id: UUID) -> ProjectSection:
        """Раздел по id или `ProjectSectionNotFoundError`."""
        return await self._require(section_id)

    # ---------- Создание ----------

    async def create_section(
        self,
        project_id: UUID,
        code: str,
        name: str | None = None,
        order: int | None = None,
    ) -> ProjectSection:
        """Добавить раздел в проект.

        Args:
            project_id: Проект-владелец.
            code: Код раздела (неизменяем после появления ссылок).
            name: Название; по умолчанию равно коду (правило внешнего ввода).
            order: Порядок; по умолчанию — в конец состава.

        Raises:
            ValueError: пустой/слишком длинный код или название.
            ProjectSectionConflictError: код уже занят в проекте.
        """
        cleaned_code = self._check_code(code)
        cleaned_name = name.strip() if name and name.strip() else cleaned_code
        if len(cleaned_name) > SECTION_NAME_MAX_LENGTH:
            raise ValueError(
                f"название раздела длиннее {SECTION_NAME_MAX_LENGTH} символов"
            )
        if order is not None and order < 0:
            raise ValueError("порядок раздела не может быть отрицательным")

        existing = await self._section_repo.get_by_project_and_code(
            project_id, cleaned_code
        )
        if existing is not None:
            raise ProjectSectionConflictError(
                f"код раздела {cleaned_code!r} уже занят в проекте"
            )

        section = ProjectSection(
            project_id=project_id,
            code=cleaned_code,
            name=cleaned_name,
            order=(
                order
                if order is not None
                else await self._section_repo.next_order(project_id)
            ),
        )
        return await self._section_repo.save(section)

    # ---------- Правка ----------

    async def update_section(
        self,
        section_id: UUID,
        name: str | None = None,
        order: int | None = None,
        code: str | None = None,
    ) -> ProjectSection:
        """Изменить раздел: `name`/`order` — свободно, `code` — по правилу П-4.

        Raises:
            ProjectSectionNotFoundError: раздела нет.
            ProjectSectionConflictError: смена `code` при наличии ссылок или
                код уже занят в проекте.
            ValueError: пустые/слишком длинные значения.
        """
        section = await self._require(section_id)

        if name is not None:
            section.rename(name)
        if order is not None:
            section.reorder(order)
        if code is not None:
            cleaned_code = self._check_code(code)
            if cleaned_code != section.code:
                occupied = await self._section_repo.get_by_project_and_code(
                    section.project_id, cleaned_code
                )
                if occupied is not None:
                    raise ProjectSectionConflictError(
                        f"код раздела {cleaned_code!r} уже занят в проекте"
                    )
                if not await self._section_repo.rename_code_if_unreferenced(
                    section_id, cleaned_code
                ):
                    # Условие «нет ссылок» проверено в самой инструкции UPDATE,
                    # поэтому этот отказ — окончательный: факт появился раньше
                    # записи (переименование запрещено, П-4).
                    references = await self._section_repo.count_references(
                        section.project_id, section.code
                    )
                    if references:
                        raise ProjectSectionConflictError(
                            f"код раздела {section.code!r} используется "
                            f"({references} ссылок) — переименование запрещено "
                            "(П-4)"
                        )
                    raise ProjectSectionConflictError(
                        f"код раздела {section.code!r} не изменён: ссылки "
                        "появились параллельно — повторите (П-4)"
                    )
                section.code = cleaned_code

        return await self._section_repo.save(section)

    # ---------- Удаление ----------

    async def delete_section(self, section_id: UUID) -> None:
        """Удалить свободный раздел; используемый — конфликт (правило П-5).

        Проверка «на раздел ссылаются факты» и удаление выполняет один
        `DELETE … WHERE NOT EXISTS (…) RETURNING id`
        (`ProjectSectionRepository.delete_if_unreferenced`): между проверкой и
        записью нет окна, в которое можно вставить факт. Поэтому повторный
        проход нужен только в вырожденном случае «ссылки исчезли между
        попытками» — не более `_DELETE_ATTEMPTS` раз; после них отказ, то есть
        **используемый раздел не удаляется никогда** (лучше 409, чем висячий
        `section_code`).

        Связи с участниками (`project_member_sections`) уходят каскадом БД:
        у них составной FK `ON DELETE CASCADE`. Строки `section_code` в фактах
        удаление не трогают — до ревизии M4 там нет FK, удаление
        используемого раздела блокирует проведённая здесь проверка.

        Raises:
            ProjectSectionNotFoundError: раздела нет.
            ProjectSectionConflictError: на раздел ссылаются факты.
        """
        for _attempt in range(_DELETE_ATTEMPTS):
            if await self._section_repo.delete_if_unreferenced(section_id):
                return
            section = await self._section_repo.get_by_id(section_id)
            if section is None:
                raise ProjectSectionNotFoundError(f"раздел не найден: {section_id}")
            references = await self._section_repo.count_references(
                section.project_id, section.code
            )
            if references:
                raise ProjectSectionConflictError(
                    f"раздел {section.code!r} используется ({references} ссылок) "
                    "— удаление запрещено (П-5)"
                )
        raise ProjectSectionConflictError(
            f"раздел {section_id} не удалён: ссылки появились параллельно — "
            "повторите (П-5)"
        )

    # ---------- Внутренние проверки ----------

    async def _require(self, section_id: UUID) -> ProjectSection:
        section = await self._section_repo.get_by_id(section_id)
        if section is None:
            raise ProjectSectionNotFoundError(f"раздел не найден: {section_id}")
        return section

    @staticmethod
    def _check_code(code: str) -> str:
        cleaned = (code or "").strip()
        if not cleaned:
            raise ValueError("код раздела не может быть пустым")
        if len(cleaned) > SECTION_CODE_MAX_LENGTH:
            raise ValueError(
                f"код раздела длиннее {SECTION_CODE_MAX_LENGTH} символов: {cleaned!r}"
            )
        return cleaned
