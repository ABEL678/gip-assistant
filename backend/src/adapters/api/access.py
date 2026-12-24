"""Изоляция доступа к проекту по членству на границе API (6.1 → R2.3).

Один router-level guard `enforce_ownership` читает path/query-параметры
маршрута, находит проект ресурса и проверяет, что у актора есть **членство**
в этом проекте (`project_members`). Это единая точка изоляции: сервисы
остаются без знания о текущем пользователе.

Переезд с `projects.owner_user_id` на членство (R2.3, решение D2): колонка
владельца осталась в схеме как deprecated и в решении об доступе **не
участвует**. Владелец видит проект потому, что двойная запись (правило П-1)
создала ему членство `role_in_project='gip'`. Политика — в домене
(`domain/services/project_access.py`), здесь только чтение членства и
отображение отказа в HTTP.

Отказ — **404**, а не 403 (fail-closed, правило П-3): и отсутствующий
проект, и чужой дают один и тот же ответ с тем же телом, поэтому по статусу
нельзя узнать о существовании чужого проекта.

Дефект данных (`UnknownStageError`, аудит Г12 S-3) в этот инвариант встроен
явно: гейт **сначала** решает доступ (роль/членство), и только потом дефект
строки выходит наружу доменным `409`. Без этого чужая испорченная строка
отвечала `409` с фактическим значением стадии и UUID, то есть гейт сам
становился каналом утечки. Декодирование стадии — после проверки доступа:
`raise_unreadable_stage` вызывается только из веток, где доступ уже решён
(или решается в нём самом по членству, без чтения стадии).
"""

import logging
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status

from backend.src.adapters.api.dependencies import (
    ActionRepoDep,
    BacklogItemRepoDep,
    ChangeRepoDep,
    CrossTaskRepoDep,
    CurrentUserDep,
    DecisionLinkRepoDep,
    DecisionRepoDep,
    DocumentLinkRepoDep,
    DocumentRepoDep,
    DocumentVersionRepoDep,
    EntityRepoDep,
    EntityTypeRepoDep,
    GoalRepoDep,
    ImplementationPlanRepoDep,
    ManagementDecisionRepoDep,
    NormRepoDep,
    PremiseRepoDep,
    ProjectMemberRepoDep,
    ProjectRepoDep,
    ProjectStandardRepoDep,
    ReleaseStageRepoDep,
    ResultRepoDep,
    RevisionRepoDep,
    TaskRepoDep,
    get_current_user,
)
from backend.src.domain.entities.project import (
    DuplicateProjectCodeError,
    Project,
)
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.services.permission_service import (
    PermissionDeniedError,
    PermissionService,
)
from backend.src.domain.services.project_access import (
    AccessDeniedError,
    ensure_access,
)
from backend.src.domain.value_objects.enums import UnknownStageError, UserRole
from backend.src.domain.value_objects.permissions import (
    Operation,
    operation_for_method,
)

logger = logging.getLogger(__name__)

#: Единственное тело ответа на «объекта для вас нет»: и отсутствие объекта,
#: и отказ изоляции (R2.3). Вынесено в константу, чтобы роуты спайна,
#: проверяющие доступ по телу запроса, отвечали тем же телом.
NOT_FOUND_DETAIL = "Объект не найден"

# Path-параметры, для которых enforce_ownership проверяет доступ к проекту.
# Единственный источник истины: ветки ниже реагируют только на эти имена, а
# сторожевой тест backend/tests/test_route_access_guards.py сверяет с ним
# path-параметры всех маршрутов под AUTH_GUARDED.
OWNERSHIP_PATH_PARAMS = frozenset(
    {
        "project_id",
        "document_id",
        "guid",
        "version_id",
        "revision_id",
        "change_id",
        "goal_id",
        "decision_id",
        "task_id",
        "rfi_id",
        "premise_id",
        "action_id",
        "result_id",
        "norm_id",
        "entity_type_id",
        "entity_id",
        "cross_task_id",
        "standard_id",
        "link_id",
        "stage_id",
        "item_id",
        # G-B08: план реализации (ManagementDecision → проект). Маршруты
        # плана project-scoped (project_id проверяется раньше), ветка ниже —
        # защита от будущего маршрута только с plan_id.
        "plan_id",
        # Код проекта — адрес «кода» (не UUID): маршруты вида
        # `/api/spine/projects/{project_code}/…` называют периметр кодом,
        # потому что именно код уходит в СОД (`PULL_PATHS`). Ветка ниже
        # срабатывает **только** на это точное имя: похожие имена
        # (`code`, `project`) остаются вне гварда (см.
        # `tests/test_route_access_guards.py::UNGUARDED_PATH_PARAMS`).
        "project_code",
    }
)


def _not_found(detail: str = NOT_FOUND_DETAIL) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def _ambiguous_code(code: str) -> HTTPException:
    """Код проекта не уникален — адрес двусмысленен, отказ без выбора строки.

    `409`, а не `404`: дефект данных общий (код принадлежит нескольким
    строкам), и «нет доступа» здесь было бы неправдой — доступа нет ни у
    кого, пока дубли не разведены. Ровно поэтому гвард не берёт `.first()`
    (аудит 15.12.2026, MAJOR-4).
    """
    logger.error(
        "projects.code не уникален: code=%s — адрес /api/spine/projects/"
        "{project_code}/… не может назвать один периметр",
        code,
    )
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="код проекта не уникален: адрес не называет один проект",
    )


async def project_membership(
    project: Project,
    user: User,
    member_repo,
) -> ProjectMember | None:
    """Членство актора в проекте — вход доменной политики (R2.3).

    Для `ADMIN` строка не читается: привилегия администратора живёт в
    политике (`project_access.can_access_project`), а не в выборке из БД, и
    лишний `SELECT` на каждый админский запрос ни к чему. `None` здесь
    означает «членства нет» — политика отвечает отказом (fail-closed).
    """
    if user.is_administrator():
        return None
    return await member_repo.get_by_project_and_user(project.id, user.id)


async def _project(
    project_id: UUID,
    user: User,
    repo,
    member_repo,
) -> Project:
    """Проект доступен актору: членство или администратор.

    Один ответ на «нет проекта» и «нет членства»: 404 с телом
    `_NOT_FOUND`. Разные ответы (403 на чужой, 404 на отсутствующий) сами
    раскрывали бы существование проекта, поэтому ветки неразличимы снаружи.

    Дефект строки (`projects.stage` не из перечня) не ломает инвариант:
    решение о доступе принимается по `project_id` и членству, без чтения
    стадии, и только после него дефект уходит доменным `409` (S-3).
    """
    try:
        project = await repo.get_by_id(project_id)
    except UnknownStageError as err:
        # Доступа ещё не проверили — но он проверяется здесь же, по членству,
        # без декодирования стадии (`raise_unreadable_stage`).
        await raise_unreadable_stage(project_id, user, member_repo, err, repo)
        raise err  # pragma: no cover - хелпер всегда бросает исключение
    if project is None:
        raise _not_found()
    membership = await project_membership(project, user, member_repo)
    try:
        ensure_access(project, user, membership)
    except AccessDeniedError as err:
        raise _not_found() from err
    return project


async def _project_by_code(
    project_code: str,
    user: User,
    repo,
    member_repo,
) -> Project:
    """Проект по **коду** из path доступен актору: членство или администратор.

    Код проекта — адрес спайновских pull-маршрутов
    (`/api/spine/projects/{project_code}/…`): адрес обязан называть периметр,
    который уходит в СОД, поэтому контракт кода такой же, как у `_project`
    для `project_id`:

    * код не резолвится в проект (нет строки, пустой код) — `404` с телом
      `NOT_FOUND_DETAIL`, тот же ответ, что у чужого проекта;
    * проект есть, членства нет — тот же `404` (fail-closed, правило П-3);
    * код **нечитаем** как домен (`UnknownStageError`) — явный отказ, а не
      тихий fail-open: сначала доступ решается по `get_id_by_code` +
      членству (`raise_unreadable_stage`), и только участнику дефект
      выходит доменным `409` (аудит Г12, S-3). Иначе разрешение кода стало
      бы оракулом существования чужой строки.
    """
    code = (project_code or "").strip()
    if not code:
        # Пустой код — не «нет владельца», а неразрешимый адрес: пропуск
        # запроса здесь был бы ровно тем тихим fail-open, который чинится.
        raise _not_found()
    try:
        project = await repo.get_by_code(code)
    except DuplicateProjectCodeError as err:
        # Дубль кода — не «первая подходящая строка»: адрес обязан называть
        # один периметр, поэтому отказ явный (аудит 15.12.2026, MAJOR-4).
        raise _ambiguous_code(code) from err
    except UnknownStageError as err:
        try:
            project_id = await repo.get_id_by_code(code)
        except DuplicateProjectCodeError as dup:
            raise _ambiguous_code(code) from dup
        if project_id is None:
            raise _not_found() from err
        await raise_unreadable_stage(project_id, user, member_repo, err, repo)
        raise err  # pragma: no cover - хелпер всегда бросает исключение
    if project is None:
        raise _not_found()
    membership = await project_membership(project, user, member_repo)
    try:
        ensure_access(project, user, membership)
    except AccessDeniedError as err:
        raise _not_found() from err
    return project


async def raise_unreadable_stage(
    project_id: UUID,
    user: User,
    member_repo,
    err: UnknownStageError,
    project_repo,
) -> None:
    """Дефект стадии строки проекта наружу — только тому, кому проект доступен.

    Инвариант изоляции (П-3): по ответу нельзя определить существование
    чужого проекта. Поэтому дефект строки не может подменять отказ доступа и
    становиться источником данных о чужом объекте. Порядок такой:

    1. администратор — да, видит дефект (`409`) по любому проекту;
    2. G-B07: у не-администратора обязана быть задана организация, совпадающая
       с организацией проекта (читается `project_repo.get_organization_id`
       без декодирования стадии); `NULL` или другая организация — тот же `404`;
    3. `ORG_HEAD` своей организации — да, видит дефект (`409`) по любому
       проекту своей организации;
    4. иначе нужно членство в проекте — да, видит дефект (`409`); нет —
       тот же `404` с телом `NOT_FOUND_DETAIL`, что и у здорового
       чужого/отсутствующего проекта.

    Членство читается по `project_id`, то есть **до** декодирования стадии —
    поэтому проверка выполнима и тогда, когда строку проекта прочитать как
    домен нельзя. Полный текст дефекта пишется в лог; в тело ответа его
    собирает обработчик (`errors.py::_unknown_stage`) из полей, без
    `str(exc)`.

    Raises:
        UnknownStageError: доступ есть — дефект выходит наружу доменом (409).
        HTTPException: доступа нет — унифицированный `404`.
    """
    if not user.is_administrator():
        project_org = await project_repo.get_organization_id(project_id)
        org_ok = (
            user.organization_id is not None
            and project_org is not None
            and project_org == user.organization_id
        )
        allowed = org_ok and user.role == UserRole.ORG_HEAD
        if org_ok and not allowed:
            membership = await member_repo.get_by_project_and_user(
                project_id, user.id
            )
            allowed = membership is not None
        if not allowed:
            logger.warning(
                "дефект стадии в недоступном проекте %s: %r — ответ 404",
                project_id,
                err.value,
            )
            raise _not_found() from err
    raise err


async def stage_for_access(
    stage_repo, stage_id: UUID, user: User, member_repo, project_repo
):
    """Прочитать этап для решения о доступе; дефект стадии — после гейта.

    Как и у проекта, дефект строки этапа не должен отвечать раньше проверки
    доступа: иначе гейт сам сообщает о существовании чужого объекта (S-3).
    Проект этапа берётся запросом только по id (`project_id_of`) — стадия при
    этом не декодируется.
    """
    try:
        return await stage_repo.get(stage_id)
    except UnknownStageError as err:
        project_id = await stage_repo.project_id_of(stage_id)
        if project_id is None:
            raise _not_found() from err
        await raise_unreadable_stage(
            project_id, user, member_repo, err, project_repo
        )



def _query_uuid(value: str, name: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as err:
        raise HTTPException(
            status_code=422,
            detail=f"{name}: некорректный UUID",
        ) from err


async def enforce_ownership(
    request: Request,
    user: CurrentUserDep,
    project_repo: ProjectRepoDep,
    member_repo: ProjectMemberRepoDep,
    document_repo: DocumentRepoDep,
    version_repo: DocumentVersionRepoDep,
    revision_repo: RevisionRepoDep,
    change_repo: ChangeRepoDep,
    goal_repo: GoalRepoDep,
    decision_repo: DecisionRepoDep,
    management_repo: ManagementDecisionRepoDep,
    task_repo: TaskRepoDep,
    premise_repo: PremiseRepoDep,
    action_repo: ActionRepoDep,
    result_repo: ResultRepoDep,
    norm_repo: NormRepoDep,
    entity_type_repo: EntityTypeRepoDep,
    entity_repo: EntityRepoDep,
    cross_task_repo: CrossTaskRepoDep,
    standard_repo: ProjectStandardRepoDep,
    document_link_repo: DocumentLinkRepoDep,
    decision_link_repo: DecisionLinkRepoDep,
    stage_repo: ReleaseStageRepoDep,
    backlog_repo: BacklogItemRepoDep,
    plan_repo: ImplementationPlanRepoDep,
) -> None:
    """404 по ресурсу из path/query; нет ресурса в маршруте — пропустить.

    Отказ изоляции и отсутствие объекта дают один и тот же 404 (R2.3):
    существование чужого проекта по ответу не определяется.
    """
    path = request.url.path
    # Берём только имена, для которых ниже есть ветка (OWNERSHIP_PATH_PARAMS):
    # остальные path-параметры маршрута владельца проекта не определяют.
    params = {
        name: value
        for name, value in request.path_params.items()
        if name in OWNERSHIP_PATH_PARAMS
    }

    if "project_id" in params:
        await _project(UUID(str(params["project_id"])), user, project_repo, member_repo)
        return

    # Код проекта в path — адрес периметра спайновских pull-маршрутов.
    # Ветка срабатывает только на точное имя `project_code` (см.
    # OWNERSHIP_PATH_PARAMS): похожие имена остаются вне гварда.
    if "project_code" in params:
        await _project_by_code(
            str(params["project_code"]), user, project_repo, member_repo
        )
        return

    if "document_id" in params:
        document = await document_repo.get_by_id(
            UUID(str(params["document_id"]))
        )
        if document is None:
            raise _not_found()
        await _project(document.project_id, user, project_repo, member_repo)
        return

    if "guid" in params:
        document = await document_repo.get_by_guid(UUID(str(params["guid"])))
        if document is None:
            raise _not_found()
        await _project(document.project_id, user, project_repo, member_repo)
        return

    if "version_id" in params:
        version = await version_repo.get_by_id(
            UUID(str(params["version_id"]))
        )
        if version is None:
            raise _not_found()
        document = await document_repo.get_by_id(version.document_id)
        if document is None:
            raise _not_found()
        await _project(document.project_id, user, project_repo, member_repo)
        return

    if "revision_id" in params:
        revision = await revision_repo.get_by_id(
            UUID(str(params["revision_id"]))
        )
        if revision is None:
            raise _not_found()
        document = await document_repo.get_by_id(revision.document_id)
        if document is None:
            raise _not_found()
        await _project(document.project_id, user, project_repo, member_repo)
        return

    if "change_id" in params:
        change = await change_repo.get_by_id(UUID(str(params["change_id"])))
        if change is None:
            raise _not_found()
        revision = await revision_repo.get_by_id(change.revision_id)
        if revision is None:
            raise _not_found()
        document = await document_repo.get_by_id(revision.document_id)
        if document is None:
            raise _not_found()
        await _project(document.project_id, user, project_repo, member_repo)
        return

    if "goal_id" in params:
        goal = await goal_repo.get_by_id(UUID(str(params["goal_id"])))
        if goal is None:
            raise _not_found()
        await _project(goal.project_id, user, project_repo, member_repo)
        return

    if "decision_id" in params:
        decision_id = UUID(str(params["decision_id"]))
        if path.startswith("/api/management-decisions"):
            decision = await management_repo.get(decision_id)
            if decision is None:
                raise _not_found()
            await _project(decision.project_id, user, project_repo, member_repo)
        else:
            decision = await decision_repo.get_by_id(decision_id)
            if decision is None:
                raise _not_found()
            await _project(decision.project_id, user, project_repo, member_repo)
        return

    if "task_id" in params:
        task = await task_repo.get_by_id(UUID(str(params["task_id"])))
        if task is None:
            raise _not_found()
        await _project(task.project_id, user, project_repo, member_repo)
        return

    # RFI — Task с is_rfi=true (DOMAIN.md §4.6), владелец — из task.project_id.
    if "rfi_id" in params:
        rfi = await task_repo.get_by_id(UUID(str(params["rfi_id"])))
        if rfi is None or not rfi.is_rfi:
            raise _not_found()
        await _project(rfi.project_id, user, project_repo, member_repo)
        return

    if "premise_id" in params:
        premise = await premise_repo.get_by_id(
            UUID(str(params["premise_id"]))
        )
        if premise is None:
            raise _not_found()
        await _project(premise.project_id, user, project_repo, member_repo)
        return

    if "action_id" in params:
        action = await action_repo.get_by_id(UUID(str(params["action_id"])))
        if action is None:
            raise _not_found()
        await _project(action.project_id, user, project_repo, member_repo)
        return

    if "result_id" in params:
        result = await result_repo.get_by_id(UUID(str(params["result_id"])))
        if result is None:
            raise _not_found()
        await _project(result.project_id, user, project_repo, member_repo)
        return

    if "norm_id" in params:
        norm = await norm_repo.get_by_id(UUID(str(params["norm_id"])))
        if norm is None:
            raise _not_found()
        await _project(norm.project_id, user, project_repo, member_repo)
        return

    if "entity_type_id" in params:
        entity_type = await entity_type_repo.get_by_id(
            UUID(str(params["entity_type_id"]))
        )
        if entity_type is None:
            raise _not_found()
        await _project(entity_type.project_id, user, project_repo, member_repo)
        return

    if "entity_id" in params:
        entity = await entity_repo.get_by_id(UUID(str(params["entity_id"])))
        if entity is None:
            raise _not_found()
        await _project(entity.project_id, user, project_repo, member_repo)
        return

    if "cross_task_id" in params:
        cross_task = await cross_task_repo.get_by_id(
            UUID(str(params["cross_task_id"]))
        )
        if cross_task is None:
            raise _not_found()
        await _project(cross_task.project_id, user, project_repo, member_repo)
        return

    if "standard_id" in params:
        standard = await standard_repo.get_by_id(
            UUID(str(params["standard_id"]))
        )
        if standard is None:
            raise _not_found()
        premise = await premise_repo.get_by_id(standard.premise_id)
        if premise is None:
            raise _not_found()
        await _project(premise.project_id, user, project_repo, member_repo)
        return

    if "link_id" in params:
        link_id = UUID(str(params["link_id"]))
        if path.startswith("/api/document-links"):
            link = await document_link_repo.get_by_id(link_id)
            if link is None:
                raise _not_found()
            document = await document_repo.get_by_id(link.source_document_id)
            if document is None:
                raise _not_found()
            await _project(document.project_id, user, project_repo, member_repo)
        else:
            link = await decision_link_repo.get_by_id(link_id)
            if link is None:
                raise _not_found()
            await _project(link.project_id, user, project_repo, member_repo)
        return

    if "stage_id" in params:
        stage = await stage_for_access(
            stage_repo,
            UUID(str(params["stage_id"])),
            user,
            member_repo,
            project_repo,
        )
        if stage is None:
            raise _not_found()
        await _project(stage.project_id, user, project_repo, member_repo)
        return

    if "item_id" in params:
        item = await backlog_repo.get(UUID(str(params["item_id"])))
        if item is None:
            raise _not_found()
        await _project(item.project_id, user, project_repo, member_repo)
        return

    if "plan_id" in params:
        # G-B08: план реализации → его решение → проект плана. Маршруты плана
        # project-scoped (project_id проверяется раньше); ветка — страховка
        # для маршрута, где plan_id окажется единственным параметром владения.
        plan = await plan_repo.get(UUID(str(params["plan_id"])))
        if plan is None:
            raise _not_found()
        decision = await management_repo.get(plan.management_decision_id)
        if decision is None:
            raise _not_found()
        await _project(decision.project_id, user, project_repo, member_repo)
        return

    # query-параметры (списки агентов и релиз-этапов)
    project_id = request.query_params.get("project_id")
    if project_id:
        await _project(
            _query_uuid(project_id, "project_id"),
            user,
            project_repo,
            member_repo,
        )
        return

    release_stage_id = request.query_params.get("release_stage_id")
    if release_stage_id:
        stage = await stage_for_access(
            stage_repo,
            _query_uuid(release_stage_id, "release_stage_id"),
            user,
            member_repo,
            project_repo,
        )
        if stage is None:
            raise _not_found()
        await _project(stage.project_id, user, project_repo, member_repo)
        return

    # Журнал агента без project_id — чтение глобального журнала: решает
    # матрица (`READ_GLOBAL_JOURNALS` у `GIP`/`ADMIN`), а не легаси-флаг
    # (R2.x, аудит R3.1 F5). Анонимного доступа это не открывает: гейт
    # `get_current_user` в `AUTH_GUARDED` отвергает запрос без токена (401)
    # раньше, чем сюда доходит управление.
    if path.startswith("/api/agents/rfi/log"):
        require_operation(user, Operation.READ_GLOBAL_JOURNALS)

    # fail-open: если в маршруте нет ни одного имени из OWNERSHIP_PATH_PARAMS,
    # guard пропускает запрос (сервисные/административные роуты без владельца).
    # Новый path-параметр-идентификатор без ветки ловит не рантайм, а
    # backend/tests/test_route_access_guards.py — он сверяет маршруты с набором.


async def require_admin_on_write(
    request: Request, user: CurrentUserDep
) -> None:
    """Для глобального справочника: чтение — JWT, запись — роль `ADMIN`."""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not (
        user.is_administrator()
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Требуется администратор",
        )


#: Матрица прав — данные в домене; гейт только читает её.
_PERMISSIONS = PermissionService()


def effective_role(user: User) -> UserRole:
    """Роль пользователя для матрицы.

    Легаси-флаг `users.is_admin` в правах больше не участвует (R2.x): его
    чтение снято из всех проверок, привилегия — только роль `ADMIN`
    (`User.is_administrator`). Функция оставлена точкой нормализации роли для
    гейта: сюда же придёт вычисляемая роль, если она станет производной.
    """
    return user.role


def require_operation(user: User, operation: Operation) -> None:
    """Проверить операцию матрицы; отказ — 403 (для гейтов в обработчиках).

    Тот же `PermissionService`, что и у `require_permission`, но вызывается
    явно и с явной операцией: так гейт читает матрицу в местах, где операция
    не выводится из HTTP-метода (`READ_GLOBAL_JOURNALS` у журналов без
    проекта).
    """
    try:
        _PERMISSIONS.require(effective_role(user), operation)
    except PermissionDeniedError as err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Недостаточно прав: {err}",
        ) from err


def require_gip_or_admin(user: User) -> None:
    """Действие «вниз» по спайну: ГИП проекта или администратор (R2.x).

    Матрица (`ROLE_OPERATIONS`) даёт `ADMIN` полный доступ, поэтому прежнее
    `role != GIP` отдавало администратору 403 на девяти мутациях спайна
    (аудит R3.1, F3). `GROUP_LEAD`/`ORG_HEAD`/`OBSERVER` остаются вне гейта:
    это глаголы публикации наружу, сужение их до матрицы `CREATE/UPDATE` —
    отдельное решение, а не побочный эффект перевода флага на роль.
    """
    if not (user.is_administrator() or user.role == UserRole.GIP):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="действие доступно только ГИПу или администратору",
        )


def explicit_operation(operation: Operation):
    """Объявить операцию маршрута явно (когда HTTP-метод её завышает).

    По умолчанию операция выводится из метода (`operation_for_method`), но
    метод грубее семантики: `POST /api/projects/{id}/import-excel` только
    парсит xlsx и ничего не пишет (аудит R3.1, F6). Декоратор ставит операцию
    на эндпоинт, гейт читает её из `request.scope["endpoint"]`; без атрибута
    поведение прежнее. Гейт живёт на уровне роутера и потому не может быть
    «перекрыт» зависимостью маршрута — переопределение читается внутри него.
    """

    def declare(endpoint):
        endpoint.required_operation = operation
        return endpoint

    return declare


def _declared_operation(request: Request) -> Operation | None:
    """Операция, объявленная маршрутом через `explicit_operation`, если есть."""
    scope = getattr(request, "scope", None)
    if not isinstance(scope, dict):
        return None
    return getattr(scope.get("endpoint"), "required_operation", None)


async def require_permission(
    request: Request, user: CurrentUserDep
) -> None:
    """Ролевой гейт «роль × операция» (шаг R3.1).

    Операция берётся из явного объявления маршрута (`explicit_operation`),
    иначе из HTTP-метода (`operation_for_method`); роль — из `CurrentUserDep`
    (`effective_role`, привилегия — только роль `ADMIN`, R2.x). Неизвестный
    методу операции метод отвергается: гейт fail-closed, иначе новый метод
    (`PUT`/`TRACE`) прошёл бы без проверки.

    Роутер объявляет гейт в `dependencies` — `[*AUTH_GUARDED, *ROLE_GUARD]`,
    поэтому порядок таков: JWT → изоляция проекта (`enforce_ownership`) →
    роль. Сторожевой тест `backend/tests/test_permission_gate.py` требует,
    чтобы каждый роутер под `AUTH_GUARDED` либо объявлял гейт, либо был явно
    зарегистрирован в реестре долга с причиной.
    """
    operation = _declared_operation(request)
    if operation is None:
        operation = operation_for_method(request.method)
    if operation is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Операция для метода {request.method} не определена",
        )
    require_operation(user, operation)


AUTH_GUARDED = [
    Depends(get_current_user),
    Depends(enforce_ownership),
]

#: Ролевой гейт на запись/чтение по матрице прав (R3.1). Роутер объявляет
#: его вместе с `AUTH_GUARDED`: `dependencies=[*AUTH_GUARDED, *ROLE_GUARD]`.
#: Отдельный список (а не правка `AUTH_GUARDED`) — чтобы охват был явным и
#: его можно было видеть и считать сторожевым тестом.
ROLE_GUARD = [Depends(require_permission)]
