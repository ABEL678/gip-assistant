# API.md — список эндпоинтов

> **Назначение:** все HTTP-эндпоинты ГИП-Ассистента.
> **Автогенерация:** в MVP-2 файл обновляется автоматически из OpenAPI
> (`/openapi.json`). Пока — вручную.

**Версия:** 1.8
**Обновлено:** 11.12.2026 (шаг R2.5: управление составом проекта и смена владельца по HTTP, §2.1; контракт отказа изоляции 403 → **404 `Объект не найден`** — breaking change, §1.1)
**Base URL:** `http://localhost:8000`
**Документация:** `http://localhost:8000/api/docs` (Swagger UI)

---

## 1. Обзор

**Всего эндпоинтов:** 160 — 157 route-операций в роутерах `backend/src/adapters/api/routes/` + 3 системных (сверено с кодом 17.12.2026; шаг «признак `notified` у `Premise`» добавил 1 — `POST /api/premises/{id}/acknowledge`). В этом документе описана основная часть; Actions, Results, ProjectStandards, Revisions и отдельные эндпоинты Goals/Premises — отдельный документационный проход (HANDOFF §5).

**Группы:**

| Группа | Кол-во | Префикс |
|--------|--------|---------|
| Auth (каркас) | 3 | `/api/auth` |
| Projects | 4 | `/api/projects` |
| ProjectMembers (R2.5) | 5 | `/api/projects/{id}/members`, `/api/projects/{id}/owner` |
| Tasks | 4 | `/api/tasks`, `/api/projects/{id}/tasks` |
| Matrix | 5 | `/api/projects/{id}/matrix`, `/api/cross-tasks` |
| Import | 3 | `/api/projects/{id}/import-*` |
| EntityTypes | 5 | `/api/projects/{id}/entity-types`, `/api/entity-types` |
| Entities | 5 | `/api/entity-types/{id}/entities`, `/api/entities` |
| DocumentTypes | 6 | `/api/document-types` |
| Documents | 6 | `/api/projects/{id}/documents`, `/api/documents` |
| DocumentVersions | 6 | `/api/documents/{id}/versions`, `/api/document-versions` |
| DocumentLinks | 4 | `/api/documents/{id}/links`, `/api/document-links` |
| Premises | 6 | `/api/projects/{id}/premises`, `/api/premises` |
| Goals | 7 | `/api/projects/{id}/goals`, `/api/goals`, `/api/projects/{id}/goals/proposals` |
| Decisions | 7 | `/api/projects/{id}/decisions`, `/api/decisions`, `/api/projects/{id}/decisions/proposals` |
| Norms | 5 | `/api/projects/{id}/norms`, `/api/norms` |
| DecisionLinks | 5 | `/api/projects/{id}/decision-links`, `/api/decision-links`, `/api/decisions/{id}/links` |
| DecisionNorms | 4 | `/api/decisions/{id}/norms`, `/api/norms/{id}/decisions` |
| RFI | 8 | `/api/projects/{id}/rfis`, `/api/rfis`, `/api/projects/{id}/rfis/proposals` |
| System | 3 | `/api/health`, `/api/version`, `/api/ai/ping` |

---

## 1.1 Ролевой гейт на запись (шаг R3.1)

**Контракт ошибок.** Помимо 401 (нет/просрочен токен) и **404** изоляции
(`{"detail": "Объект не найден"}`) появился третий вид отказа — 403 по роли:

```json
{"detail": "Недостаточно прав: роль OBSERVER не может выполнять операцию create"}
```

| Условие | Статус | `detail` |
|---|---|---|
| Роль не допущена к операции по матрице прав | 403 | `Недостаточно прав: роль <ROLE> не может выполнять операцию <operation>` |
| HTTP-метод маршрута не сопоставлен операции (fail-closed) | 403 | `Операция для метода <METHOD> не определена` |
| Чужой проект (изоляция, R2.3 — **breaking change**, см. ниже) | **404** | `Объект не найден` |
| Членства/проекта нет (тот же ответ, неотличимо) | 404 | `Объект не найден` |

**Breaking change (R2.3, зафиксировано шагом R2.5).** До переезда изоляции на
членство чужой проект отдавал `403 {"detail": "Нет доступа к проекту"}`.
Теперь это **`404 {"detail": "Объект не найден"}`** — тот же ответ, что и на
несуществующий проект (`adapters/api/access.py:70,103-104`,
`routes/spine.py:117-120`). Причина: разные ответы сами раскрывали
существование чужого проекта (fail-closed, правило П-3). Внешним
потребителям, которые различали «403 — нет прав» и «404 — не найдено»,
нужно перейти на единый 404.

**Матрица — данные в домене:** `backend/src/domain/value_objects/permissions.py`
(`ROLE_OPERATIONS`); проверка — `domain/services/permission_service.py`
(сервис), HTTP-перевод — `adapters/api/access.py` (`ROLE_GUARD`).

- `ADMIN` — полный доступ. Легаси-флаг `users.is_admin` **не читается** ни
  одной проверкой прав (шаг R2.x): привилегия — роль; поле `is_admin` в
  ответах auth-роутов осталось ради совместимости фронта и вычисляется из
  роли (`AuthUserRead.is_admin = role == ADMIN`), а не из колонки.
- `GIP`, `GROUP_LEAD`, `ORG_HEAD` — чтение и запись проектных данных (границу
  проекта держит существующая изоляция `enforce_ownership`).
- `OBSERVER` — только чтение.

**Охват шага R3.1:** гейт объявлен у 21 из 24 роутеров под `AUTH_GUARDED` —
documents, document-versions, document-links, revisions, decisions, norms,
decision-norms, decision-links, premises, project-standards (итерация 1) и
goals, entity-types/entities, results, rfis, actions/cross-tasks, projects,
import (Excel), agents, matrix, tasks (итерация 2), project-members (шаг
R2.5 — состав проекта, операция `MEMBERS`). Запись
(`POST/PATCH/PUT/DELETE`) под этими роутерами наблюдателю закрыта — долг
записи `OBSERVER` закрыт целиком: **61 кейс замера 10.12.2026 → 0**
(`backend/tests/test_role_access_matrix.py`, `BASELINE_MUTATION_DEBT = 0`).
Три роутера остались со своими действующими гейтами и перечислены с причинами
в `backend/tests/test_permission_gate.py::ROUTERS_WITHOUT_ROLE_GUARD`:
`document_types` (`require_admin_on_write`), `release_stages`
(`require_gip_or_admin` в обработчиках), `spine` (`require_operation` с
`READ_GLOBAL_JOURNALS` для журналов, `require_gip_or_admin` для действий
«вниз»). Шаг R2.x перевёл эти гейты с легаси-флага `users.is_admin` на роль;
объявление `ROLE_GUARD` на уровне роутера для них — отдельный шаг. Новый
роутер без гейта и без записи в этом реестре роняет тест.

**Практические следствия для клиента:** `OBSERVER` получает `403`
`Недостаточно прав: …` на создание проекта/цели/RFI/результата/действия
типа сущности, на подтверждение импорта Excel, на запуск агента RFI,
на генерацию матрицы,
на `PATCH` задачи и на `PATCH`/`DELETE` целей, сущностей, результатов,
RFI и действий, а также на изменение состава проекта
(`POST/PATCH/DELETE .../members`, `PATCH .../owner` — операция `MEMBERS`);
чтение (`GET`) у него сохранено, а предпросмотр импорта
(`POST /api/projects/{id}/import-excel` — разбор файла без записи) считается
чтением. Изоляция проекта отвечает **404 `Объект не найден`** (было 403 — см.
breaking change выше), в том числе на чужие проекты, этапы и решения.

---

## 1.2 Premises — ознакомление с изменением доказательства (`notified`)

### POST /api/premises/{premise_id}/acknowledge

Ознакомление исполнителя с изменением доказательства (DOMAIN.md §4.4.1,
«изменено молча ≠ принято»). Ставит `Premise.notified = true` и снимает сигнал
`changed_silently` с вердиктов целей, которые опираются на эту вводную:
**`changed_silently` → `requires_check`** (`verdict_after_acknowledgement`).
Это единственный вход в `requires_check` для ранее подтверждённой цели —
правка доказательства всегда даёт `changed_silently`, и до ознакомления цель
из него не выходит (аудит `feat/validator-agent`, M-2).

**Запрос:** без тела.

**Ответ 200** — вводная по форме `PremiseRead`; значимое поле:

| Поле | Тип | Смысл |
|------|-----|-------|
| `notified` | boolean | Изменение доведено до исполнителя. `false` — после правки `data` (PATCH), `true` — после ознакомления или если правок ещё не было |

**Ошибки:** `404 Объект не найден` — вводная отсутствует или в чужом проекте
(гвард владения отвечает раньше сервиса); `403` — роли без права записи.
Право на ознакомление — **общее право записи в проект** (операция выводится из
HTTP-метода `POST`, `access.py`); отдельного права «закрыть сигнал» нет.

**Условие снятия сигнала:** сигнал снимается только когда ознакомление
**покрывает все** вводные цели (`goal.premise_ids`). Если цель опирается на
несколько вводных, а ознакомились с одной, вердикт остаётся `changed_silently` —
молчаливое изменение по остальным вводным ещё не принято. Вводная, которой нет
в проекте (связь пережила удаление), покрытой не считается.

**След действия:** каждое ознакомление пишется в журнал `AgentLog`
(`action="premise_acknowledge"`, `entity_type="premise"`, `actor_user_id` — кто,
`created_at` — когда, `evidence.lifted_goal_ids` — у каких целей сигнал снят),
в том числе когда вердиктов целей не затронуто вовсе (DOMAIN.md §9.2,
RULES.md §12.5.5). Читается через `GET /api/agent-gateway/agent-log` /
`GET /api/agents/rfi/log`, в ответе эндпоинта ознакомления не появляется.

**Идемпотентность:** повторный вызов по уже ознакомленной вводной не меняет
флаг `notified`, но синхронизацию целей выполняет **всегда**: состояние
«`notified=true`, а цель всё ещё `changed_silently`» (исторические строки после
миграции с `DEFAULT true`; цель, созданная сразу в `changed_silently`) иначе
не закрывалось бы этим входом. Правило идемпотентно само: для целей не в
`changed_silently` оно возвращает `None`.

**Связка с изменением доказательства:** `PATCH /api/premises/{id}` с правкой
`data` ставит `notified=false` и переводит подтверждённую цель в
`changed_silently`; `POST .../acknowledge` возвращает `notified=true` и переводит
её в `requires_check`.

**Переход `not_confirmed → requires_check` — решение владельца** (дата — по журналу
проекта, `TASKS.md`; служебные даты коммитов ветки — 12–13.12.2026 по часам хоста):
цель в `not_confirmed`, у которой правка `data` затронула доказательство, переходит в
`requires_check` тем же правилом `verdict_after_evidence_change` (вопрос **m-1** аудита
`docs/audit/2026-12-15-gip-validator-agent.md` закрыт). **Полное правило пересмотра
вердикта — §13** (таблица `verification_status`): здесь не дублируется. Ознакомление
(`acknowledge`) этот переход не выполняет — оно снимает только `changed_silently`
(`verdict_after_acknowledgement`).

---

## 1.3 Изоляция Organization/Company поверх членства (G-B07)

Единая политика — `domain/services/project_access.py` (`can_access_project`,
`same_organization`); её применяют `enforce_ownership`/`_project`
(маршруты под `AUTH_GUARDED`), `_ensure_project_access`/`_ensure_stage_access`
спайна и `GatewayAccessGuard.authorize` (сервисный контур MCP).

- **Организация обязательна.** У не-администратора организация пользователя и
  организация проекта (`users.organization_id`, `projects.organization_id`)
  должны быть заданы и совпадать. `NULL` у любой стороны — отказ, а не «все
  компании». Отказ HTTP — тот же `404 {"detail": "Объект не найден"}`, что и у
  несуществующего проекта.
- **Членство — поверх организации.** Строка `project_members` даёт доступ
  только в проекте своей организации; членство в проекте чужой организации
  доступа не даёт. `owner_user_id` в решении об доступе не участвует.
- **`ORG_HEAD`** — все проекты своей организации (без отдельного членства),
  включая список (`GET /api/projects` → `get_by_organization`). Чужие
  организации — отказ; `organization_id = NULL` → пустой список.
- **`ADMIN`** — глобальная роль владельца: доступ к любому проекту и список
  `get_all` без границы организации (bootstrap-администратор может не иметь
  организации). Это осознанное исключение из организационной границы;
  сужение `ADMIN` до своей организации — отдельное решение владельца
  (риск: администратор без организации видит все проекты).
- **Сервисный субъект MCP.** Кроме проверок G-B03 (профиль `agent_rfi`,
  scope, активный владелец, фактическое членство, роль) организация субъекта,
  проекта и владельца обязана быть задана и совпадать; иначе `403
  {"detail": "organization mismatch"}` до вызова сервиса. Раньше `NULL`
  сравнивался с `NULL` и проходил; теперь это отказ (fail-closed).
- **Создание проекта** (`POST /api/projects`): `organization_id` берётся
  только из актора (`current_user.organization_id`), поле в теле запроса не
  принимается — IDOR через `organization_id` закрыт. `NULL` у актора → `NULL`
  у проекта (для остальных ролей закрыт). В ответе проекта (`ProjectRead`)
  добавлено аддитивное поле `organization_id`.
- **Глобальные админские маршруты** (`/api/admin/llm/*` — настройки LLM,
  ключи провайдеров) остаются только для `ADMIN` (`require_admin`) и не имеют
  привязки к организации/проекту: их организация не ограничивает.
- **Журнал агента без `project_id`** (`GET /api/agents/rfi/log`): для
  не-администратора (роль допущена `READ_GLOBAL_JOURNALS`) выборка сужается до
  проектов его организации (`AgentLogRepository.list_recent(organization_id=…)`,
  записи без проекта не показываются); `organization_id = NULL` → `403`.
  `ADMIN` видит журнал всех проектов. Глобальные диагностические маршруты
  спайна (`/api/spine/call-log`, `/api/spine/health`, `/api/spine/outbox/flush`)
  остаются ролевыми (`GIP`/`ADMIN`) и организации не фильтруют — их строки не
  привязаны к проекту.
- **Данные.** Миграция `e0b7c1d2a3f4` (после `d9e0f1a2b3c4`) заполняет
  `projects.organization_id` только по достоверной связи «владелец проекта
  (`owner_user_id`) — сотрудник организации (`users.organization_id`)» и
  только там, где значение ещё `NULL`; организации не выдумываются, проекты
  без владельца/с владельцем без организации остаются `NULL` (видны только
  `ADMIN`). Откат схемы не требуется (колонки уже были), downgrade данные не
  обнуляет.

---

## 2. Projects

### GET /api/projects

**Описание:** проекты, доступные актору (G-B07): `ADMIN` — все; `ORG_HEAD` —
все проекты своей организации; остальные — проекты своей организации, где
есть членство. `organization_id = NULL` у актора-неадминистратора → пустой
список. Поле `organization_id` есть в каждом элементе ответа.

**Query параметры:**
- `limit` (int, default=100) — максимум записей.
- `offset` (int, default=0) — смещение.

**Ответ 200:**
    [
      {
        "id": "uuid",
        "name": "Объект X",
        "code": "P-001",
        "stage": "PD",
        "stage_raw": null,
        "client": "Заказчик",
        "contract_number": "Д-001",
        "data_security_level": "green",
        "created_at": "2026-10-11T...",
        "updated_at": "2026-10-11T..."
      }
    ]

**Терпимое чтение стадии в списке** (правка по аудиту Г12, S-1, решение
владельца): одна испорченная строка `projects.stage` **не** роняет ответ.
Список отдаётся целиком, проблемная строка приходит с `stage: null` и
фактическим кодом в `stage_raw` (очищен от управляющих/bidi-символов).
Скрывать строку или отдавать пустой успех нельзя — иначе дефект данных нечем
найти. Карточка проекта (`GET /api/projects/{project_id}`) и синхронизация
этапа на такой строке по-прежнему отвечают `409` (`reason:
"unknown_stage"`).

### POST /api/projects

**Описание:** создать проект.

**Body:**
    {
      "name": "Объект X",
      "code": "P-001",
      "stage": "PD",
      "client": "Заказчик",
      "contract_number": "Д-001",
      "data_security_level": "green"
    }

`stage` — одно из `PP` (Предпроектная проработка: концепция, эскиз), `PD`
(проектная документация), `RD` (рабочая документация); перечень задан
контрактом спайна ред. 2.3, §1.3, стадия `EP` исключена полностью. Значение вне
перечня → `422` валидации схемы (алиасов стадий нет). Стартовый пресет разделов
— **построчное зеркало пресетов СОД** (контракт ред. 2.5, §3.3/§8 Г1): набор
выбирается парой «стадия + тип объекта», но `projects.object_type` у нового
проекта ещё `NULL` (значение приходит из СОД pull'ом К0-a), поэтому фактически
действует пресет стадии по умолчанию — `PP` — 5 разделов, `PD` — 13, `RD` — 11.
Линейный тип объекта даёт `PD` — 10 разделов, `RD` — 2 марки; тип не влияет на
ПП. Строк в зеркале пресета больше, чем разделов в проекте: у ПД-пресета
нелинейного типа — 19 строк (13 разделов + 6 подразделов `ИОС1`…`ИОС6`), у ПП —
11 (5 + 6); строки подразделов в `project_sections` не пишутся (колонки
`parent_code` нет до шага Г5) и приходят в проект снимком К0-a, поэтому
`POST /api/projects` создаёт 13/5 разделов.

**Ответ 201:** созданный проект (см. GET).

### GET /api/projects/{project_id}

**Описание:** проект по ID.

**Ответ 200:** проект.

`404` — проекта нет **или** он чужой (отказ изоляции неотличим от отсутствия,
тело одно: `{"detail": "Объект не найден"}`). `409` — стадия строки не из
перечня (`{"detail": ..., "reason": "unknown_stage"}`); он приходит только
тому, кому проект доступен, — гейт доступа не должен сообщать о чужом объекте
(правка по аудиту Г12, S-3).

**Ошибка 404:** проект не найден.

### PATCH /api/projects/{project_id}

**Описание:** обновить проект.

**Body:** любое подмножество полей.

**Ответ 200:** обновлённый проект.

---

## 2.1 Project members — состав проекта (шаг R2.5)

Роутер `backend/src/adapters/api/routes/project_members.py`; все маршруты под
`AUTH_GUARDED` + `ROLE_GUARD`. Запись — операция `MEMBERS`: `ADMIN` (везде),
`GIP` (в своём проекте), `ORG_HEAD` (в проектах своей организации).
`OBSERVER` читает список; `GROUP_LEAD` состав не меняет. Изоляция
(`project_id` из пути) отрабатывает раньше: чужой проект — **404 `Объект не
найден`**.

### GET /api/projects/{project_id}/members

**Описание:** участники проекта (членство `project_members`).

**Ответ 200:**

    [
      {
        "id": "uuid",
        "project_id": "uuid",
        "user_id": "uuid",
        "role_in_project": "gip | group_lead | observer",
        "created_at": "2026-12-11T...",
        "updated_at": "2026-12-11T..."
      }
    ]

**Ошибка 404:** проекта нет или актор не участник (тело `{"detail": "Объект не найден"}`).

### POST /api/projects/{project_id}/members

**Описание:** добавить в проект **существующего** пользователя по email.
Учётка не создаётся — её создаёт `POST /api/users` (R2.7). Повторная выдача
того же email идемпотентна: роль приводится к переданной, дубля нет.

**Body:**

    {
      "email": "gip@example.com",
      "role_in_project": "observer"
    }

**Ответ 201:** строка членства (см. GET).

**Ошибка 404:** проекта нет; пользователя с таким email нет.
**Ошибка 403:** нет права менять состав (`Недостаточно прав: …` или отказ
доменного правила — `ADMIN`, `gip` проекта или `ORG_HEAD` своей организации).
**Ошибка 409:** пользователь деактивирован; в проекте уже есть другой `gip`;
владелец не может быть понижен.

### PATCH /api/projects/{project_id}/members/{member_id}

**Описание:** сменить роль участника **этого** проекта. `member_id` чужого
проекта — 404 (существование чужой строки не раскрывается).

**Body:** `{"role_in_project": "group_lead"}`

**Ответ 200:** обновлённая строка членства.
**Ошибка 409:** второй `gip`; понижение владельца или `gip`.

### DELETE /api/projects/{project_id}/members/{member_id}

**Описание:** снять участника. Владельца и `gip` снять нельзя — передача
проекта `PATCH /api/projects/{project_id}/owner`.

**Ответ 204:** участник снят (после этого проект ему недоступен — 404).
**Ошибка 409:** попытка снять владельца/`gip`.

### PATCH /api/projects/{project_id}/owner

**Описание:** передать владение проектом (`ProjectService.change_owner`:
пишет `owner_user_id` и членство `gip` в одной транзакции — правило П-1,
прежний `gip` понижается до `observer`). Право проверяет домен: `ADMIN`,
текущий владелец, `gip` проекта; для безвладельного проекта — глобальная роль
`GIP`/`ORG_HEAD`.

**Body:** `{"new_owner_id": "uuid"}`

**Ответ 200:** проект (см. `GET /api/projects/{project_id}`).
**Ошибка 403:** у актора нет права менять владельца.
**Ошибка 404:** проекта нет или целевого пользователя нет.
**Ошибка 409:** целевой пользователь деактивирован.

---

## 3. Tasks

### GET /api/projects/{project_id}/tasks

**Описание:** список задач проекта.

**Query:**
- `limit` (int, default=500).
- `offset` (int, default=0).
- `status` (TaskStatus, необязательный): фильтр по конкретному статусу.

**Ответ 200:**
    [
      {
        "id": "uuid",
        "project_id": "uuid",
        "title": "Разработка ОВ",
        "description": "...",
        "status": "IN_PROGRESS",
        "status_raw": null,
        "assignee_id": "uuid | null",
        "deadline": "2026-10-20",
        "section_code": "АР",
        "to_section_code": "ОВ",
        "sort_order": 0,
        "source": "manual",
        "created_at": "...",
        "updated_at": "..."
      }
    ]

**Терпимое чтение статуса** (решение владельца M-3, пакет «долг №2»;
политика та же, что у `projects.stage` по S-1): строка с нераспознанным
`tasks.status` **не** роняет ни список, ни карточку — она приходит с
`status: null` и фактическим кодом в `status_raw` (очищен от
управляющих/bidi-символов). Скрывать строку нельзя: иначе дефект данных нечем
найти.

**Правило фильтрации:** `?status=<значение>` такие строки **не показывает**
(они не относятся ни к одному статусу перечня), общий список без фильтра
показывает их всегда.

### GET /api/tasks/{task_id}

**Описание:** задача по ID.

**Ответ 200:** задача (форма — как в списке, включая `status`/`status_raw`).

**Ошибка 404:** не найдена.

### PATCH /api/tasks/{task_id}

**Описание:** inline-редактирование задачи.

**Body:** любое подмножество полей (например, `{"status": "DONE"}`).
Неизвестный статус в теле — `422` от валидации DTO.

**Ответ 200:** обновлённая задача.

**Ошибка 409:** строка, у которой статус не распознан при чтении
(`status: null`), **не изменяется**: ответ `{"detail": <безопасный текст со
строкой и значением>, "reason": "unknown_enum_value"}`. Сначала лечится
данные (см. `DATABASE.md`, рецепт при падении миграции), потом строка
редактируется.

### GET /api/cross-tasks/{cross_task_id}/tasks

**Описание:** все задачи пары разделов (ячейки матрицы).

**Ответ 200:**
    [
      {
        "id": "uuid",
        "title": "...",
        "status": "IN_PROGRESS",
        "status_raw": null,
        "overdue_days": 5,
        "days_until_deadline": -5,
        ...
      }
    ]

Просрочка считается и для строки с `status: null`: нераспознанный статус
считается незавершённым (иначе дефект данных прятал бы просрочку).

---

## 4. Matrix

### GET /api/projects/{project_id}/matrix

**Описание:** матрица смежников проекта.

**Ответ 200:**
    {
      "sections": ["АР", "КР", "ОВ", "ВК"],
      "cells": [
        {
          "id": "uuid",
          "from_section_code": "АР",
          "to_section_code": "ОВ",
          "status": "IN_PROGRESS",
          "status_raw": null,
          "description": "Задач: 5, просрочено: 2, готово: 1"
        }
      ]
    }

**Правило агрегации статуса ячейки** (правка по вердикту аудита, B-1):
порядок проверок — все `DONE` → `DONE`; есть просрочка → `OVERDUE`; есть
`IN_PROGRESS` или `REWORK` → `IN_PROGRESS`; иначе `NOT_STARTED`. Задача «на
доработке» (`TaskStatus.REWORK`) отдельного члена ячейки **не** имеет и
агрегируется как обычная незавершённая: `IN_PROGRESS`, а при просроченном
сроке — `OVERDUE` (просрочка проверяется раньше). Строка с нераспознанным
статусом задачи считается незавершённой, в «в работе» не записывается.

`status: null` + `status_raw` у ячейки — статус не распознан (терпимое
чтение M-3); изменение такой ячейки — `409` `unknown_enum_value`.

### POST /api/projects/{project_id}/matrix/generate

**Описание:** автогенерация матрицы на основе задач.

**Ответ 200:**
    {
      "created": 14,
      "updated": 0
    }

### GET /api/cross-tasks/{cross_task_id}

**Описание:** ячейка матрицы по ID.

**Ответ 200:** cross_task.

**Ошибка 404:** не найдена.

### PATCH /api/cross-tasks/{cross_task_id}

**Описание:** обновить ячейку (статус, описание).

**Body:** `{"status": "DONE", "description": "..."}`.

**Ответ 200:** обновлённая ячейка.

---

## 5. Import (Excel)

### POST /api/projects/{project_id}/import-excel

**Описание:** загрузить Excel, получить preview + suggested_mapping.

**Права:** `READ` — маршрут только разбирает файл и ничего не пишет в БД,
поэтому операция объявлена явно (`access.explicit_operation`), а не выведена
из HTTP-метода `POST` (аудит R3.1, F6): `OBSERVER` предпросмотр не теряет.

**Content-Type:** `multipart/form-data`.

**Body:**
- `file` (file, обязательный).
- `header_row` (int, опциональный) — номер строки-шапки.

**Ответ 200:**
    {
      "import_log_id": "uuid",
      "filename": "реестр.xlsx",
      "header_row": 3,
      "columns": ["Наименование", "Раздел", "Срок", ...],
      "preview_rows_raw": [[...], [...]],
      "suggested_mapping": {
        "title": "Наименование",
        "section_code": "Раздел",
        "deadline": "Срок"
      }
    }

### GET /api/projects/{project_id}/import-logs

**Описание:** история импортов.

**Ответ 200:**
    [
      {
        "id": "uuid",
        "filename": "реестр.xlsx",
        "rows_imported": 585,
        "rows_failed": 0,
        "status": "SUCCESS",
        "status_raw": null,
        "column_mapping": {...},
        "imported_at": "2026-10-10T..."
      }
    ]

`status: null` + `status_raw` — статус строки не распознан (терпимое чтение
M-3): список отдаётся целиком, `500`/`409` на чтении нет. Изменение такой
строки — `409` с `reason: "unknown_enum_value"`.

### POST /api/projects/{project_id}/import-confirm

**Описание:** подтвердить маппинг, создать задачи.

**Права:** `CREATE` — маршрут создаёт задачи, наблюдателю `403`.

**Body:**
    {
      "import_log_id": "uuid",
      "column_mapping": {
        "title": "Наименование",
        "section_code": "Раздел",
        "to_section_code": "Кому",
        "deadline": "Срок",
        "description": "Описание"
      }
    }

**Ответ 200:** `{"imported": 585, "failed": 0}`.

---

## 6. EntityTypes

### POST /api/projects/{project_id}/entity-types

**Описание:** создать тип сущности.

**Body:**
    {
      "name": "Исходные данные",
      "icon": "📄",
      "color": "blue",
      "description": "...",
      "schema": {
        "fields": [
          {"key": "title", "label": "Наименование", "type": "text", "required": true},
          {"key": "status", "label": "Статус", "type": "select", "options": ["Да", "Нет"]}
        ]
      },
      "xml_schema_code": "PZ",
      "sort_order": 0
    }

**Ответ 201:** созданный тип.

### GET /api/projects/{project_id}/entity-types

**Описание:** список типов проекта.

**Ответ 200:** `[EntityType, ...]`.

### GET /api/entity-types/{entity_type_id}

**Описание:** тип по ID.

**Ответ 200:** тип.

**Ошибка 404:** не найден.

### PATCH /api/entity-types/{entity_type_id}

**Описание:** обновить тип.

**Body:** любое подмножество полей.

**Ответ 200:** обновлённый тип.

### DELETE /api/entity-types/{entity_type_id}

**Описание:** удалить тип (только пользовательский, `is_system=false`).

**Ответ 204:** пусто.

**Ошибка 400:** попытка удалить системный тип.

---

## 7. Entities

### POST /api/entity-types/{entity_type_id}/entities

**Описание:** создать запись в типе.

**Body:**
    {
      "project_id": "uuid",
      "data": {"title": "ТУ на водоснабжение", "status": "Да"},
      "sort_order": 0
    }

**Ответ 201:** созданная запись.

**Ошибка 400:** обязательные поля не заполнены.

### GET /api/entity-types/{entity_type_id}/entities

**Описание:** список записей типа.

**Ответ 200:** `[Entity, ...]`.

### GET /api/entities/{entity_id}

**Описание:** запись по ID.

**Ответ 200:** запись.

### PATCH /api/entities/{entity_id}

**Описание:** обновить запись.

**Body:** `{"data": {...}, "sort_order": 0}`.

**Ответ 200:** обновлённая запись.

### DELETE /api/entities/{entity_id}

**Описание:** удалить запись.

**Ответ 204:** пусто.

---

## 8. Document Types

### POST /api/document-types

**Описание:** создать тип ГОСТ-документа.

**Body:**
    {
      "code": "EXT",
      "name": "Внешний документ",
      "description": "Описание",
      "gost_code": "ГОСТ Р 1234-2024"
    }

**Ответ 201:** созданный тип.

### GET /api/document-types

**Описание:** список типов ГОСТ-документов.

**Ответ 200:** `[DocumentType, ...]`.

### GET /api/document-types/by-code/{code}

**Описание:** тип ГОСТ-документа по коду.

**Ответ 200:** тип.

**Ошибка 404:** тип с таким кодом не найден.

### GET /api/document-types/{document_type_id}

**Описание:** тип ГОСТ-документа по ID.

**Ответ 200:** тип.

**Ошибка 404:** не найден.

### PATCH /api/document-types/{document_type_id}

**Описание:** обновить тип ГОСТ-документа.

**Body:** любое подмножество полей (`name`, `description`, `gost_code`).

**Ответ 200:** обновлённый тип.

### DELETE /api/document-types/{document_type_id}

**Описание:** удалить тип ГОСТ-документа.

**Ответ 204:** пусто.

**Ошибка 404:** не найден.

---

## 9. Documents

### POST /api/projects/{project_id}/documents

**Описание:** создать ГОСТ-документ в проекте.

**Body:**
    {
      "document_type_id": "uuid",
      "document_name": "ПЗ",
      "cipher": "1234-2024",
      "document_kind": "PD",
      "doc_part_type": "TEXT",
      "section_code": "ПЗ",
      "mark": "Лист 1",
      "base_designation": "АБВГ.1234567.890-24",
      "entity_id": "uuid | null",
      "task_id": "uuid | null",
      "lifecycle_status": "DRAFT",
      "version_parent_id": "uuid | null",
      "replaces_id": "uuid | null",
      "replaced_by_id": "uuid | null"
    }

**Ответ 201:** созданный документ.

**Ошибка 400:** тип документа не найден.

### GET /api/projects/{project_id}/documents

**Описание:** список документов проекта.

**Query параметры:**
- `lifecycle_status` (LifecycleStatus | null) — фильтр по статусу.

**Ответ 200:** `[Document, ...]`.

### GET /api/documents/by-guid/{guid}

**Описание:** ГОСТ-документ по GUID.

**Ответ 200:** документ.

**Ошибка 404:** не найден.

### GET /api/documents/{document_id}

**Описание:** ГОСТ-документ по ID.

**Ответ 200:** документ.

**Ошибка 404:** не найден.

### PATCH /api/documents/{document_id}

**Описание:** обновить ГОСТ-документ.

**Body:** любое подмножество полей (`document_name`, `document_kind`, `doc_part_type`, `section_code`, `mark`, `base_designation`, `lifecycle_status`).

**Ответ 200:** обновлённый документ.

### DELETE /api/documents/{document_id}

**Описание:** удалить ГОСТ-документ.

**Ответ 204:** пусто.

**Ошибка 404:** не найден.

---

## 10. Document Versions

### POST /api/documents/{document_id}/versions

**Описание:** загрузить версию ГОСТ-документа. `multipart/form-data`: байты файла
идут в файле, а не в JSON-payload (Спека 8.0 §0.3 п.10).

**Form-data:**
- `file` — файл версии (обязателен);
- `version` — номер версии (v1.0, v1.1);
- `change_number` — номер изменения (опционально);
- `format_archive` — архивный формат (опционально).

Ключ объекта (`s3_key`), размер (`size_bytes`), checksum (`hash_sha256`) и формат
оригинала (`format_original`) считает сервер при загрузке. Файлы хранятся в
хранилище (`STORAGE_BACKEND`: `local` | `s3`), в БД — только `s3_key`.

**Ответ 201:** созданная версия (без байтов файла).

**Ошибка 400:** документ не найден, файл пуст или больше 50 МБ.
**Ошибка 502:** хранилище файлов недоступно.

### GET /api/document-versions/{version_id}/download

**Описание:** скачать файл версии. Ответ — поток байтов
(`application/octet-stream`, `Content-Disposition: attachment`).

**Ответ 200:** тело файла.
**Ошибка 404:** версия или объект в хранилище не найдены.
**Ошибка 502:** хранилище файлов недоступно.

### GET /api/documents/{document_id}/versions/current

**Описание:** текущая версия ГОСТ-документа.

**Ответ 200:** версия.

**Ошибка 404:** текущая версия не найдена.

### GET /api/documents/{document_id}/versions

**Описание:** список версий ГОСТ-документа.

**Ответ 200:** `[DocumentVersion, ...]`.

### GET /api/document-versions/{version_id}

**Описание:** версия ГОСТ-документа по ID.

**Ответ 200:** версия.

**Ошибка 404:** не найдена.

### PATCH /api/documents/{document_id}/versions/{version_id}/set-current

**Описание:** сделать версию текущей.

**Ответ 204:** пусто.

**Ошибка 400:** документ/версия не найдены, или версия не принадлежит документу.

### DELETE /api/document-versions/{version_id}

**Описание:** удалить версию ГОСТ-документа.

**Ответ 204:** пусто.

**Ошибка 404:** не найдена.

---

## 11. Document Links

### POST /api/documents/{document_id}/links

**Описание:** создать связь ГОСТ-документов.

**Body:**
    {
      "target_document_id": "uuid",
      "link_type": "REFERENCES"
    }

**Ответ 201:** созданная связь.

**Ошибка 400:** само-связь, документы не найдены, или из разных проектов.

### GET /api/documents/{document_id}/links

**Описание:** исходящие связи ГОСТ-документа.

**Ответ 200:** `[DocumentLink, ...]`.

### GET /api/documents/{document_id}/links/incoming

**Описание:** входящие связи ГОСТ-документа.

**Ответ 200:** `[DocumentLink, ...]`.

### DELETE /api/document-links/{link_id}

**Описание:** удалить связь ГОСТ-документов.

**Ответ 204:** пусто.

**Ошибка 404:** не найдена.

---

## 12. Premises (Вводные)

### POST /api/projects/{project_id}/premises

**Описание:** создать вводную в проекте.

**Body:**
    {
      "category": "contract",
      "name": "Договор на разработку",
      "source": "Письмо №12",
      "actual": true,
      "mandatory": true,
      "link": "http://example.com/contract",
      "data": {"deadline": "2026-12-01"},
      "schema": {"deadline": "date"}
    }

**Ответ 201:** созданная вводная.

**Ошибка 400:** название не может быть пустым.

### GET /api/projects/{project_id}/premises

**Описание:** список вводных проекта.

**Ответ 200:** `[Premise, ...]`.

### GET /api/premises/{premise_id}

**Описание:** вводная по ID.

**Ответ 200:** вводная.

**Ошибка 404:** не найдена.

### PATCH /api/premises/{premise_id}

**Описание:** обновить вводную.

**Body:** любое подмножество полей.

**Ответ 200:** обновлённая вводная.

**Побочный эффект (16.12.2026):** если правка затронула доказательство
(любое поле `data`, включая поля без `owner`: по правилу 2 валидатора такое поле
даёт `no_data`, поэтому его появление/исчезновение тоже меняет основание вердикта),
вердикты зависимых целей пересматриваются —
см. `POST /api/goals/{goal_id}/validate` и таблицу `verification_status`.

### DELETE /api/premises/{premise_id}

**Описание:** удалить вводную.

**Ответ 204:** пусто.

**Побочный эффект:** удаление вводной пересматривает вердикты целей, у которых
она была доказательством (то же правило).


---

## 13. Goals (Цели)

### POST /api/projects/{project_id}/goals

**Описание:** создать цель в проекте.

**Body:**
    {
      "formulation": "Сдать том 7 в экспертизу",
      "state": "plan",
      "priority": 3,
      "premise_ids": ["uuid", "uuid"]
    }

**Ответ 201:** созданная цель.

**Ошибка 400:** формулировка не может быть пустой.

### GET /api/projects/{project_id}/goals

**Описание:** список целей проекта.

**Ответ 200:** `[Goal, ...]`.

### GET /api/projects/{project_id}/goals/proposals

**Описание:** предложенные цели (выводятся из вводных по 4 правилам).

**Ответ 200:**
    [
      {
        "formulation": "Сдать Том 7 к 2026-12-01",
        "deadline": "2026-12-01",
        "premise_ids": ["uuid"],
        "rule": "договор_срок"
      }
    ]

Правила: `договор_срок`, `тз_требование`, `требование_заказчика`, `просроченный_ид`.

### POST /api/projects/{project_id}/goals/from-proposal

**Описание:** утвердить предложенную цель (ГИП может править).

**Body:**
    {
      "formulation": "Сдать том 7 в экспертизу",
      "premise_ids": ["uuid"],
      "deadline": "2026-12-01",
      "priority": 3
    }

**Ответ 201:** созданная цель.

### GET /api/goals/{goal_id}

**Описание:** цель по ID.

**Ответ 200:** цель.

**Ошибка 404:** не найдена.

### PATCH /api/goals/{goal_id}

**Описание:** обновить цель.

**Body:** любое подмножество полей.

**Ответ 200:** обновлённая цель.

### DELETE /api/goals/{goal_id}

**Описание:** удалить цель.

**Ответ 204:** пусто.

### POST /api/goals/{goal_id}/validate

**Описание:** агент-валидатор — проверка цели на доказанность (детерминированные
правила 1–9, `docs/specs/spec_week_1.md` §6.1.1; LLM здесь не вызывается).

**Body:** нет.

**Ответ 200:**

    {
      "goal_id": "uuid",
      "verification_status": "confirmed",
      "evidence": [
        {"premise_id": "uuid", "field": "deadline",
         "value": "2026-12-01", "owner": "contract"}
      ],
      "missing": [],
      "contradictions": []
    }

**Ошибка 404:** цель не найдена.

**Побочный эффект:** результат записывается в `goals.verification_status` и
виден в `GET /api/goals/{goal_id}`.

### Значение `verification_status` (пять, DOMAIN.md §4.4.1)

| Значение | Смысл |
|---|---|
| `confirmed` | доказательство есть (два места + источник у каждой цифры) |
| `not_confirmed` | есть доказательство обратного (противоречие договору / стандарту) |
| `requires_check` | данных достаточно, но вывод не автоматический |
| `no_data` | данных нет — сигнал к RFI, **не** ошибка |
| `changed_silently` | **изменено молча**: доказательство изменилось без уведомления — остановиться и выяснить |

**Правило (16.12.2026, агент-валидатор; уточнено по аудиту 16.12.2026):** правка или
удаление вводной (`PATCH`/`DELETE /api/premises/{premise_id}`) пересматривает вердикты
целей, у которых эта вводная в `premise_ids` и чьё доказательство затронуто
(доказательство — **любое** поле `data`, в том числе без `owner`):
`confirmed` → `changed_silently`, `changed_silently` → `changed_silently` (сигнал
устойчив, снимается перепроверкой вердикта), `not_confirmed` → `requires_check`
(решение владельца, дата — по журналу проекта: «при изменении данных статус проверки
переводится в "требует проверки"» — записанное противоречие не сохраняется молча,
основание его изменилось), `no_data`/`requires_check` → `requires_check`
(«изменено молча» ≠ «принято», «нет данных» ≠ «не соответствует»).
Вердикт не остаётся «подтверждено» молча.


---

## 14. RFI (запросы информации)

> Раздел добавлен правкой по аудиту 08.12.2026 — закрыта известная проблема 6.12d «API.md без расширенного раздела RFI». RFI — это `Task` с `is_rfi=true` (сессия 6.12a, миграция `c0a9ff2f6038`); спека — `docs/specs/spec_week_4.md` §4.

**Модель данных:**
- Причина RFI — `Decision` (`rfi_cause_decision_id`) или `Goal` (`rfi_cause_goal_id`), в одном RFI — одна причина; срок ответа — `rfi_due_date`; состояние — `rfi_state`.
- Состояния `RfiState` (6 значений): `open` → `sent` → `answered` → `registered` / `closed`; `escalated` — эскалация просрочки.
- Предложения RFI — эфемерные (`RfiProposal`, в БД не сохраняются), генерируются правилами («решение без ИД», «просроченный RFI» — 6.12b, «цель без данных» — Веха 1, 17.12.2026); утверждение предложения создаёт RFI: `formulation` → `title`, `rationale` → `description`.
- **Правило «цель без данных» (Веха 1, 17.12.2026; формулировки уточнены правкой по аудиту 15.12.2026):** `create`-предложение с причиной-целью (`reason_goal_id`) появляется, если **последний сохранённый** вердикт агента-валидатора по цели — `verification_status = no_data` (`DOMAIN.md §4.4.1`: «нет данных — сигнал к RFI»), и цель **активна** — белый список состояний `GoalState ∈ {plan, in_progress}` (`cancelled`/`achieved` RFI не порождают). Второй валидатор не вводился: правило читает уже сохранённый вердикт и **свежести данных не гарантирует** — статус обновляется только прогоном валидатора, правки данных в обход него вердикт не меняют; «данных нет» здесь означает «последний вердикт валидатора — нет данных», а не «данных нет прямо сейчас». Текст причины (`rationale`) называет вердикт, отсутствие гарантии свежести и место создания RFI; RFI не создаётся молча — только подтверждением (`POST .../rfis/from-proposal`) или вручную через `POST .../rfis`.
- **Перепроверка основания на подтверждении (правка по аудиту 15.12.2026, И-1):** `POST .../rfis/from-proposal` с причиной-целью перечитывает цель и возвращает **409**, если `verification_status != no_data` (вердикт изменился) или `state ∉ {plan, in_progress}` (цель закрыта/отменена), либо если цели уже нет; RFI при этом не создаётся, тело ответа `detail` — причина отказа. Список предложений эфемерный и живёт в клиентском кэше до `refetch`, поэтому окно устаревания реально.
- **Защита от дубля на уровне БД (правка по аудиту 15.12.2026, И-4):** частичные уникальные индексы `uq_tasks_rfi_open_cause_goal` (`rfi_cause_goal_id`) и `uq_tasks_rfi_open_cause_decision` (`rfi_cause_decision_id`) при `is_rfi = true AND <причина> IS NOT NULL AND rfi_state NOT IN ('closed','registered')` — по одной причине не более одного открытого RFI; параллельные подтверждения дают `409`, а не дубль. Объявлены в модели `adapters/db/models/task.py`; миграция `e4b7c1a9d2f6` добавлена **только файлом** (на dev не накатывалась — до накатки ограничение действует лишь на схемах, где индекс создан).
- **Серверная дедупликация (шаг 4.1, 08.12.2026; расширена на причину-цель 17.12.2026):** `GET .../rfis/proposals` не возвращает `create`-предложение, если по той же причине (`rfi_cause_decision_id` или `rfi_cause_goal_id`) уже есть открытый RFI (`rfi_state` не в `closed`/`registered`; `null` = открытый), и `escalate`-предложение для RFI, уже находящегося в `escalated`. Дедупликация — по фактическому состоянию RFI, без поля `processed_at` и без миграции.
- `RfiRead` содержит `description` (обоснование RFI; у старых RFI — `null`).
- Известное расхождение (закрыто 08.12.2026, шаг 4.1): спека §11 приведена к §7 по решению владельца — эскалация переводит только `rfi_state → escalated`, Action не создаётся (см. TASKS.md §4).

### GET /api/projects/{project_id}/rfis/proposals
Предложения RFI (из правил), без уже обработанных источников (дедупликация — см. выше). — 200: `RfiProposal[]`; поля: `id`, `action` (`create`/`escalate`), `rule` (`decision_без_ид` / `rfi_просрочен` / `goal_без_данных`), `formulation`, `rationale`, `reason_decision_id`, `reason_goal_id`, `existing_rfi_id`, `rfi_due_date`.

### POST /api/projects/{project_id}/rfis/from-proposal
Утвердить предложение — создать RFI. Тело: `RfiProposalApprove` (`formulation`, `rationale`, `rfi_due_date`, `rfi_state` — опционально; причина ровно одна: `rfi_cause_decision_id` XOR `rfi_cause_goal_id`). — 201: `RfiRead`; 400 — `ValueError`; 409 — конфликт: основание по причине-цели отпало (вердикт не `no_data`, цель не активна, цель не найдена — см. выше) либо по причине уже есть открытый RFI (уникальный индекс); 422 — ни одной причины или обе сразу. **Обратная совместимость:** старые запросы (только `rfi_cause_decision_id`) валидны; поле `rfi_cause_goal_id` добавлено аддитивно.

### GET /api/projects/{project_id}/rfis
Список RFI проекта. — 200: `RfiRead[]`.

### POST /api/projects/{project_id}/rfis
Создать RFI. Тело: `RfiCreate` — `title` (обязательное, 1–1000), XOR-причина `rfi_cause_decision_id` / `rfi_cause_goal_id`, `rfi_due_date`, `rfi_state` (по умолчанию `open`), `deadline`, `assignee_id`, `is_complex`. — 201: `RfiRead`; 400/409.

### GET /api/rfis/{rfi_id}
RFI по ID. — 200: `RfiRead`; 404.

### PATCH /api/rfis/{rfi_id}
Обновить RFI (частично: `title`, `deadline`, `assignee_id`, `is_complex`, причина, `rfi_due_date`, `rfi_state`). — 200: `RfiRead`; 400/404.

### DELETE /api/rfis/{rfi_id}
Удалить RFI. — 204; 400 — доменное ограничение.

### POST /api/rfis/{rfi_id}/escalate
Ручная эскалация RFI человеком (перевод в `escalated`). Доступна только `GIP`/`ADMIN`
(явная проверка `require_gip_or_admin` + `RfiService.require_decider`); `GROUP_LEAD`,
`ORG_HEAD`, `OBSERVER` → 403. Тело необязательно: `{reason?}` (до 2000 символов;
без причины основание в журнале — `manual`). — 200: `RfiRead`; 400 — RFI не найден;
403 — не ГИП/ADMIN.

**Журнал (MINOR-1):** ручная эскалация пишет `decision_journal` (`action="manual_escalation"`,
`entity_type="rfi"`, `entity_id`, `actor_user_id`, `actor_role`, `reason`, `from_status` →
`to_status="escalated"`, `details={manual, result, reason}`) и `AgentLog`
(`action="manual_escalation"`, `agent_name="manual"`, `actor_user_id`, `evidence` с
previous/new state, reason, result).

**Ошибки (общие для группы):** `ValueError` → 400 (доменное правило), `IntegrityError` → 409 (конфликт), не найдено → 404.
**Примечание:** эскалация — только переход состояния RFI (`rfi_state → escalated`), Action «Эскалировать» не создаётся: спека §11 приведена к §7 решением владельца 08.12.2026 (шаг 4.1).

---

## 15. Decisions (Решения)

### POST /api/projects/{project_id}/decisions

**Описание:** создать решение в проекте.

**Body:**
    {
      "formulation": "Определить способ реализации",
      "rationale": "Срок из вводных",
      "context": null,
      "deadline": "2026-12-01",
      "state": "plan",
      "premise_ids": ["uuid"],
      "goal_ids": ["uuid"]
    }

**Ответ 201:** созданное решение.

**Ошибки:** 400 — пустая формулировка, проект/вводные/цели не найдены или из другого проекта; 409 — конфликт БД.

### GET /api/projects/{project_id}/decisions

**Описание:** список решений проекта.

**Ответ 200:** `[Decision, ...]` (с реальными premise_ids и goal_ids).

### GET /api/projects/{project_id}/decisions/proposals

**Описание:** предложенные решения (2 правила: `goal_без_решения`, `срок_из_вводных`). Не сохраняются в БД.

**Ответ 200:**
    [
      {
        "id": "uuid",
        "formulation": "Определить способ реализации цели: X",
        "rationale": null,
        "state": "plan",
        "premise_ids": [],
        "goal_ids": ["uuid"],
        "rule": "goal_без_решения"
      }
    ]

### POST /api/projects/{project_id}/decisions/from-proposal

**Описание:** утвердить предложенное решение (ГИП может править).

**Body:**
    {
      "formulation": "Определить способ реализации цели: X",
      "rationale": "Срок из вводных",
      "premise_ids": ["uuid"],
      "goal_ids": ["uuid"]
    }

**Ответ 201:** созданное решение.

### GET /api/decisions/{decision_id}

**Описание:** решение по ID.

**Ответ 200:** решение.

**Ошибка 404:** не найдено.

### PATCH /api/decisions/{decision_id}

**Описание:** обновить решение.

**Body:** любое подмножество полей.

**Ответ 200:** обновлённое решение.

### DELETE /api/decisions/{decision_id}

**Описание:** удалить решение (CASCADE чистит decision_goals, decision_premises, decision_norms, decision_links).

**Ответ 204:** пусто.

---

## 16. Norms (Нормативные документы)

### POST /api/projects/{project_id}/norms

**Описание:** создать норму в проекте.

**Body:**
    {
      "code": "ГОСТ Р 21.101-2026",
      "title": "Основные положения",
      "norm_type": "gost",
      "issued_at": "2026-01-01",
      "source_url": "https://gost.ru",
      "document_id": null
    }

**Ответ 201:** созданная норма.

**Ошибки:** 400 — пустые code/title или code уже занят в проекте; 409 — конфликт уникальности (project_id, code).

### GET /api/projects/{project_id}/norms

**Описание:** список норм проекта.

**Ответ 200:** `[Norm, ...]`.

### GET /api/norms/{norm_id}

**Описание:** норма по ID.

**Ответ 200:** норма.

**Ошибка 404:** не найдена.

### PATCH /api/norms/{norm_id}

**Описание:** обновить норму.

**Body:** любое подмножество полей.

**Ответ 200:** обновлённая норма.

### DELETE /api/norms/{norm_id}

**Описание:** удалить норму (CASCADE чистит decision_norms).

**Ответ 204:** пусто.

---

## 17. Decision Links (Связи решений)

### POST /api/projects/{project_id}/decision-links

**Описание:** создать связь между решениями.

**Body:**
    {
      "from_decision_id": "uuid",
      "to_decision_id": "uuid",
      "link_type": "sequential"
    }

**Ответ 201:** созданная связь.

**Ошибки:** 400 — self-link, решения не найдены или из разных проектов, дубль связи; 409 — конфликт БД (uq_decision_links_triple, ck_decision_links_no_self).

### GET /api/projects/{project_id}/decision-links

**Описание:** список связей проекта.

**Ответ 200:** `[DecisionLink, ...]`.

### GET /api/decision-links/{link_id}

**Описание:** связь по ID.

**Ответ 200:** связь.

**Ошибка 404:** не найдена.

### DELETE /api/decision-links/{link_id}

**Описание:** удалить связь.

**Ответ 204:** пусто.

**Ошибка 404:** не найдена.

### GET /api/decisions/{decision_id}/links

**Описание:** связи решения (обе стороны: from и to).

**Ответ 200:** `[DecisionLink, ...]`.

---

## 18. Decision Norms (Связь Decision ↔ Norm)

### POST /api/decisions/{decision_id}/norms/{norm_id}

**Описание:** связать решение с нормой (идемпотентно — повторный link не ошибка).

**Ответ 204:** пусто.

**Ошибка 400:** решение/норма не найдены или из разных проектов.

### DELETE /api/decisions/{decision_id}/norms/{norm_id}

**Описание:** разорвать связь решения с нормой (идемпотентно).

**Ответ 204:** пусто.

### GET /api/decisions/{decision_id}/norms

**Описание:** UUID норм, связанных с решением.

**Ответ 200:** `["uuid", ...]`.

### GET /api/norms/{norm_id}/decisions

**Описание:** UUID решений, связанных с нормой.

**Ответ 200:** `["uuid", ...]`.

---

## 19. System

### GET /api/health

**Описание:** health-check.

**Ответ 200:**
    {"status": "ok", "app": "gip-assistant", "env": "dev"}

### GET /api/version

**Описание:** версия API.

**Ответ 200:**
    {"version": "0.1.0", "stage": "skeleton"}

### GET /api/ai/ping

**Описание:** проверка AI-порта (заглушка).

**Ответ 200:**
    {"ai_stub_response": "..."}

---

## 9. Коды ошибок

| Код | Когда | Тело |
|-----|-------|------|
| 200 | Успех (GET/PATCH) | объект/список |
| 201 | Создано (POST) | объект |
| 204 | Удалено (DELETE) | пусто |
| 400 | Bad Request | `{"detail": "..."}` |
| 401 | Unauthorized (auth) | `{"detail": "Неверный email или пароль"}` / `{"detail": "Требуется авторизация"}` |
| 404 | Not Found | `{"detail": "... not found"}` |
| 409 | Conflict (auth) | `{"detail": "Пользователь с таким email уже зарегистрирован"}` |
| 422 | Validation Error | `{"detail": [{...}]}` — от Pydantic |
| 500 | Internal Server Error | `{"detail": "Internal Server Error"}` |

**Валидация:**
- **422** — Pydantic (неверный формат тела, отсутствуют обязательные поля).
- **400** — доменные правила (например, «Тип сущности принадлежит другому проекту»).
- **404** — не найдено.

---

## 10. Аутентификация

**Статус: полный Auth (шаг 6.1, 09.12.2026).** JWT (HS256) + Argon2,
refresh-ротация, роль `ADMIN` (легаси-флаг `users.is_admin` — поле модели,
проверками не читается), изоляция по владельцу проекта.
**Все бизнес-эндпоинты требуют `Authorization: Bearer <access_token>`**;
без токена — 401. Без Bearer работают только `POST /api/auth/register|login`
(и `refresh|logout`, принимающие refresh-токен в теле), а также
`GET /api/health`, `GET /api/version`.

### POST /api/auth/register

**Описание:** регистрация по email и паролю. Пароль — не короче 8 символов
(валидация Pydantic → 422). Хранится только Argon2-хеш.

**Тело:**
    {"name": "Иван", "email": "ivan@example.com", "password": "secret123"}

**Ответ 201:**
    {"id": "...", "name": "Иван", "email": "ivan@example.com", "role": "OBSERVER"}

**Роли:** регистрация выдаёт `OBSERVER` (пакет «модель ролей», R1.1);
набор кодов — `GIP`, `ORG_HEAD`, `GROUP_LEAD`, `ADMIN`, `OBSERVER`.

**Почта (6.1a):** регистрация выдаёт код подтверждения и отправляет письмо через
порт `EmailPort` (SMTP-адаптер `adapters/notifications/email_sender.py`). Отказ
SMTP **не отменяет** регистрацию: ответ всё равно 201, в лог — warning без кода
и без хеша, повтор — `POST /api/auth/resend-verification`. Поле
`email_verified` в ответе — `false` до подтверждения. Пустой `SMTP_HOST`
означает «транспорт выключен» (письмо не уходит, код в БД выдан).

**Ошибки:** 409 — email уже занят; 422 — короткий пароль / невалидный email.

### POST /api/auth/login

**Описание:** вход по email и паролю. Access-токен — в теле, **refresh — только
в httpOnly-cookie** (`Set-Cookie`).

**Тело:**
    {"email": "ivan@example.com", "password": "secret123"}

**Ответ 200:**
    {"access_token": "<jwt>", "token_type": "bearer", "user": {"id": "...", "name": "Иван", "email": "ivan@example.com", "role": "OBSERVER", "is_admin": false}}

**Заголовок `Set-Cookie`** (единственный носитель refresh-токена):

    gip_refresh=<jwt>; HttpOnly; Secure; SameSite=Lax; Path=/api/auth; Max-Age=2592000

Атрибуты задаются настройками, а не кодом: `AUTH_REFRESH_COOKIE_NAME` (имя),
`AUTH_REFRESH_COOKIE_SECURE` (`null` = авто: `true` при `APP_ENV=prod`),
`AUTH_REFRESH_COOKIE_SAMESITE` (`lax` — фактическая топология «один origin»:
Vite-прокси в dev, Nginx в prod), `AUTH_REFRESH_COOKIE_PATH` (`/api/auth` —
cookie уходит только на auth-роуты), `AUTH_REFRESH_COOKIE_DOMAIN` (пусто =
host-only), `Max-Age` = `JWT_REFRESH_EXPIRE_DAYS × 86400`. Согласованность
(SameSite=None без Secure, `CORS_ORIGINS=*`) проверяется на старте —
`validate_auth_cookie_config`, приложение не поднимется.

**Топология (fail-fast, аудит 15.12.2026 F-1):** `AUTH_API_PUBLIC_BASE_URL` —
публичный адрес API. Пусто = API на том же origin, что и фронт (относительный
`/api`). Если адрес задан и его **site** (схема + регистрируемый домен:
порт и поддомены не важны, `app.example.ru` и `api.example.ru` — один site)
не совпадает с site любого из `CORS_ORIGINS`, а `SameSite != none`, приложение
**не стартует**: кросс-сайтовый XHR не получит cookie и refresh молча
возвращал бы 401. Разные сайты фронта и API допустимы только при
`AUTH_REFRESH_COOKIE_SAMESITE=none` + `AUTH_REFRESH_COOKIE_SECURE=true` (HTTPS).

**Со стороны клиента:** запросы к API идут с `credentials: 'include'` (фронт —
`withCredentials: true` в `frontend/src/api/client.ts`); CORS обязан отдавать
явный `Access-Control-Allow-Origin` фронта, а не `*`.

**Кросс-origin режим (решение владельца 16.12.2026, ветка `feat/auth-hardening`).**
Фронт и API могут жить на разных сайтах (`app.example.ru` ↔ `api.other.ru`) —
это поддержано по-настоящему, а не только отказом на старте:

- `AUTH_REFRESH_COOKIE_SAMESITE` принимает `lax` | `none` | `strict`;
  `none` требует `AUTH_REFRESH_COOKIE_SECURE=true`, иначе **старт падает**
  (`validate_auth_cookie_config`) — браузер молча отбросил бы такую cookie;
- при `SameSite=None` cookie уходит на любой сайт, поэтому `POST /api/auth/refresh`,
  `POST /api/auth/logout`, а также `POST /api/auth/login` и
  `POST /api/auth/register` дополнительно проверяют источник запроса
  (`adapters/api/origin_guard.py`): `Origin` должен совпадать с одним из
  `CORS_ORIGINS` (нормализованно, `scheme://host[:port]`), либо
  `Sec-Fetch-Site` должен быть `same-origin`/`none`. Иначе — **403**.
  Запрос без обоих заголовков тоже отклоняется (fail-closed);
  - `same-site` **не** доверяется (правка по аудиту M-2, 15.12.2026):
    это соседний поддомен, то есть другой origin, которого нет в белом
    списке, а при `SameSite=None` его cookie тоже уходит; поддомен, которому
    вход действительно нужен, добавляется в `CORS_ORIGINS` явно и проходит
    по ветке `Origin`. `same-origin` и `none` остаются;
  - `login`/`register` проверяют источник ради **login-CSRF** (правка по
    аудиту M-1): без проверки чужой сайт мог залогинить жертву под своей
    учётной записью; проверка стоит до анализа тела и до создания учётки;
- CORS: `allow_credentials=True` и только конкретные origin'ы
  (`configure_cors` в `adapters/api/cors.py`); preflight `OPTIONS` отвечает
  `Access-Control-Allow-Origin: <origin>` + `Allow-Credentials: true`;
- `SameSite=None` без непустого `CORS_ORIGINS` тоже не стартует: белого списка
  для проверки `Origin` нет — значит CSRF-защиты не остаётся;
- если `AUTH_API_PUBLIC_BASE_URL` задан и его site отличается от site
  `CORS_ORIGINS`, а `SameSite != none` — приложение по-прежнему **не стартует**
  (F-1: защита от тихой поломки refresh);
- при одном сайте (`SameSite=Lax`) поведение не изменилось: refresh работает
  без `Origin`-заголовка, CSRF-проверка не выполняется.

Тесты режима: `backend/tests/test_auth_cross_origin.py` (cookie `Secure; SameSite=None`,
ротация при разрешённом `Origin`, 403 на чужой `Origin`, 403 на `Sec-Fetch-Site:
same-site`, 403 на чужой `Origin` у `login`/`register`, preflight с credentials,
падение старта без `Secure`).

**Ошибки:** 401 — неверный email/пароль, пустой хэш пароля (telegram-пользователь)
или неактивный пользователь; detail всегда одинаковый. При ошибке cookie не
выставляется. 403 — источник запроса не подтверждён (только при `SameSite=None`,
см. выше).

### GET /api/auth/me

**Описание:** профиль текущего пользователя. Требует
`Authorization: Bearer <access_token>`.

**Ответ 200:**
    {"id": "...", "name": "Иван", "email": "ivan@example.com", "role": "OBSERVER", "is_admin": false, "telegram_id": null}

**Ошибки:** 401 — нет токена, токен недействителен/просрочен, пользователь не
найден или `is_active = false`.

**Модель токена:** access — `{"sub": "<user_id>", "jti": ..., "iat": ..., "exp": ..., "type": "access"}`,
TTL **15 минут** (`JWT_EXPIRE_MINUTES`); refresh — `type=refresh`,
TTL **30 дней** (`JWT_REFRESH_EXPIRE_DAYS`), одноразовый (ротация), передаётся
**только cookie**. Алгоритм — `JWT_ALG` (HS256), секрет — `JWT_SECRET`. В prod при пустом
секрете, плейсхолдере (`change_me`/`CHANGE_ME_RANDOM_64_CHARS`) или длине
< 32 символов приложение не стартует (fail-fast в `main.py`).

### POST /api/auth/refresh

**Описание:** обмен refresh-cookie на новый access; cookie ротируется
(атомарная ротация, старый jti гасится в `revoked_tokens`).

**Тела у запроса нет** — единственный источник токена — cookie `gip_refresh`
(Path `/api/auth`). Токен из JSON игнорируется: запрос с валидным
`{"refresh_token": ...}` и без cookie даёт 401.

**Ответ 200:** `{"access_token": "<jwt>", "token_type": "bearer", "user": {...}}`
+ `Set-Cookie` с новым refresh. `refresh_token` в теле **отсутствует** —
это инвариант (тест `backend/tests/test_auth_refresh_routes.py`).

**Ошибки:** 403 — источник запроса не подтверждён (только при
`SameSite=None`: чужой `Origin` либо отсутствие `Origin`/`Sec-Fetch-Site`);
401 — cookie нет, токен битый/просроченный/использованный
(detail «Требуется повторный вход», одинаковый для всех случаев).

### POST /api/auth/logout

**Описание:** гасит refresh-cookie (`Max-Age=0`, те же Path/Domain) и
серверную запись токена (`revoked_tokens`). Тела нет.

**Ответ всегда 204** (идемпотентно), в т.ч. без cookie и для
невалидного/просроченного токена — без oracle. Cookie гасится в любом случае:
клиент не остаётся с «вечной» нерабочей cookie. Сбой СУБД при серверной
ревокации тоже даёт 204 и погашенную cookie (аудит 15.12.2026 F-3); в лог при
этом уходит `warning`, что запись в `revoked_tokens` могла остаться живой до
истечения TTL — значение токена в лог не попадает.

**Ошибки:** 403 — источник запроса не подтверждён (только при `SameSite=None`,
проверка `origin_guard` выполняется **до** ревокации, чтобы чужой сайт не мог
разлогинить пользователя).

**Не входит в 6.1:** сброс пароля (см. `TASKS.md` §3). Подтверждение email —
шаг 6.1a, см. ниже.

### POST /api/auth/verify-email (6.1a, вход по коду)

**Описание:** подтверждение email по короткому коду из письма. Авторизация не
нужна: код вводят на публичной странице до входа.

**Что изменилось (решение владельца 15.12.2026, «меняй UX»).** Раньше в письме
уходила ссылка `APP_PUBLIC_BASE_URL/verify-email?token=...`, то есть токен
попадал в URL (access-логи, `Referer`, история браузера), а превью-сканеры
почтовых клиентов гасили одноразовый токен до пользователя. Теперь в письме
только **код из 6 цифр** и адрес страницы ввода; старый путь по ссылке
**удалён** (второй контракт не оставлен — переходного периода нет: страницы
`/verify-email?token=` во фронте не существовало, e2e-путь был нерабочим).

**Тело:** `{"email": "ivan@example.com", "code": "123456"}`

Пара «email + код» обязательна: код короткий и не уникален глобально, поэтому
сервер ищет его среди выдач конкретного пользователя. Код уходит **телом**, а не
в query-строке.

**Ответ 200:**
    {"email": "ivan@example.com", "email_verified": true}

Код и его хеш в ответ не попадают.

**Ошибки:**
- `400` — код неверен, неизвестен, уже использован, погашен перевыпуском или
  **заблокирован исчерпанием попыток** (detail «Код неверен или больше не
  действует — запросите новое письмо»; один и тот же текст для неизвестного
  адреса, чужого и «мусорного» кода — без оракула существования);
- `410` — срок действия истёк (detail «Срок действия кода истёк — запросите
  новое письмо»);
- `422` — код не из 6 цифр или отсутствует `email` (валидация Pydantic, без
  запроса в БД).

**Правила кода:**
- TTL — `EMAIL_VERIFICATION_TOKEN_TTL_HOURS` (по умолчанию **24 ч**);
- одноразовость — атомарный `UPDATE … WHERE used_at IS NULL AND expires_at > now`
  в `email_verification_tokens`;
- лимит попыток — `EMAIL_VERIFICATION_MAX_ATTEMPTS` (по умолчанию **5**):
  каждая неудача инкрементит `attempts` (один UPDATE), на лимите запись гасится,
  нужен новый запрос письма. Счётчик в БД, а не в памяти процесса — перезапуск
  лимит не обнуляет. Инкремент выполняется **отдельной транзакцией**
  (`register_failed_attempt` в SQL-адаптере): неверный код завершается
  `HTTPException(400)`, `get_db_session` откатывает транзакцию запроса, и
  счётчик в ней смывался бы — до правки по аудиту B-1 (15.12.2026) лимит не
  исполнялся вообще. Регресс-тесты на реальном PostgreSQL:
  `backend/tests/test_email_verification_repository.py::TestAttemptsSurviveRollback`
  (5 неверных попыток с откатом транзакции → код заблокирован, счётчик = 5,
  верный код тоже не принимается);
- в БД хранится **HMAC-SHA256** от `user_id:code` с ключом
  `EMAIL_VERIFICATION_CODE_SECRET` (пусто = `JWT_SECRET`): 6 цифр — это 10^6
  вариантов, такой хеш без ключа восстанавливается офлайн за секунды, поэтому
  «голый» sha256 не используется; привязка к `user_id` снимает коллизии кодов
  разных пользователей (уникальный индекс по `token_hash` сохраняется);
- **ограничение (не реализовано):** ротации ключа `EMAIL_VERIFICATION_CODE_SECRET`
  нет — смена ключа делает невалидными все живые коды (пользователь запрашивает
  письмо заново), а `key_id` в записи о выдаче не хранится, поэтому
  «перекрывающихся» ключей (старый + новый одновременно) не поддержать без
  миграции. Пока ключ живёт без ротации; процедура — при появлении требования
  (аудит Q-2/S-3);
- ни код, ни его хеш не логируются.

**UI:** экран `frontend/src/pages/VerifyEmailPage.tsx` (маршрут `/verify-email`,
публичный): поля «адрес» и «код» (6 цифр, ввод фильтруется), кнопка повторной
отправки письма, разбор ошибок 400/410/422/сеть. Значение кода в query-строку и
в адрес страницы не попадает.

**Правило для неподтверждённого пользователя:** вход **не блокируется**
(минимально-инвазивный вариант: ТЗ 8.0 §2.6 задаёт только инвариант
«публичный контур открывается после ввода Auth», отдельных правил
подтверждения не задаёт; блокировка сломала бы все учётки, созданные до
шага 6.1a). Вопрос «ограничивать ли функциональность неподтверждённых»
вынесен в открытый (см. записку `gip_email_confirmation.md`).

### POST /api/auth/resend-verification (6.1a)

**Описание:** перевыпуск письма с кодом. Прежние непогашенные коды гасятся —
живым остаётся ровно один. Гашение выполняется **после** успешной отправки
письма (правка по аудиту M2): отказ SMTP не оставляет пользователя без рабочего
кода — неудачная выдача компенсируется, прежний код остаётся живым.

**Тело:** `{"email": "ivan@example.com"}`

**Ответ всегда 202** — и для неизвестного адреса, и для уже подтверждённого,
и при отказе SMTP, и при срабатывании кулдауна: иначе эндпоинт стал бы
проверкой «кто зарегистрирован» (тот же принцип, что единый detail логина).

**Кулдаун (правка по аудиту M1):** повторная отправка на одного пользователя
не чаще одного раза в `EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS` (по
умолчанию **60 с**; `0` — лимит выключен). Внутри окна письмо не уходит,
живая ссылка не гасится, ответ — тот же 202. Выдача, отменённая из-за отказа
SMTP, окно не запускает (пользователь может повторить сразу). Лимит по IP —
на уровне прокси (`limit_req` в Nginx), приложение его не реализует.

**Инвариант (веха 6, правка по аудиту 08.12.2026):** публичный контур не открывается до ввода Auth — деплой держится во внутреннем периметре (закрытый контур, Swagger не публикуется). После ввода Auth (JWT + Argon2) — изоляция данных по `user_id` (MASTER_SPEC_8_0 §2.6).

---

## 21a. Admin LLM (админка 6.14c-d)

Все эндпоинты требуют Bearer-токен **и** роль `ADMIN` (`require_admin`):
без токена 401, member — 403. Легаси-поле `is_admin` в ответах auth-роутов
вычисляется из роли (шаг R2.x), а не из колонки `users.is_admin`; снятие поля
из контракта — отдельный шаг вместе с фронтом. Plaintext API-ключ не
возвращается никогда: только `api_key_last4`.

### GET /api/admin/llm/status

**Описание:** активная настройка LLM + результат `health_check()` адаптера.

**Ответ 200:** `{provider, model_name, is_active, updated_at, healthy}`.
Если активной настройки нет — `provider=null`, `healthy` отдаётся как есть.

### POST /api/admin/llm/switch

**Описание:** активировать настройку (`deactivate_all` + `save`) и сбросить
кэш адаптера (`RuntimeLLMAdapter.invalidate()`) — смена без перезапуска backend.

**Body:** `{"settings_id": "uuid"}`.
**Ответ 200:** активированная настройка.
**Ошибка 404:** настройка не найдена.

### GET /api/admin/llm/providers

**Описание:** все настройки провайдеров (без plaintext-ключа).
**Ответ 200:** `[LLMSettingsRead, ...]` — `id, provider, model_name, base_url,
api_key_last4, params, is_active, created_at, updated_at`.

### GET /api/admin/llm/settings

**Описание:** список настроек LLM. **Ответ 200:** `[LLMSettingsRead, ...]`.

### GET /api/admin/llm/settings/{settings_id}

**Описание:** настройка по ID. **Ответ 200:** `LLMSettingsRead`. **404:** нет.

### POST /api/admin/llm/settings

**Описание:** создать настройку. `api_key` шифруется Fernet (`LLM_ENCRYPTION_KEY`),
в БД — `api_key_encrypted` + `api_key_last4`.

**Body:** `{provider, model_name, base_url?, params?, api_key?}`.
**Ответ 201:** `LLMSettingsRead` (без ключа).
**Ошибка 400:** невалидные данные; для `openai_compatible` обязателен `base_url`.

### PUT /api/admin/llm/settings/{settings_id}

**Описание:** обновить настройку. Пустой/отсутствующий `api_key` = «не менять ключ».

**Body:** `{provider?, model_name?, base_url?, params?, api_key?}`.
**Ответ 200:** `LLMSettingsRead`. **404:** настройка не найдена.
**Ошибка 400:** невалидные данные / `openai_compatible` без `base_url`.

---

## 21b. Агенты — агент RFI (6.12e)

Агент RFI: находит просроченные RFI (`rfi_due_date < today`, `rfi_state` не в
`closed`/`answered`/`registered`/`escalated`) и эскалирует их через
существующий `RfiService` (единственная мутация агента). Каждое действие
пишется в `agent_logs` (`AgentLog`, RULES.md §12.5.5). Данные — проекция
существующих сервисов (DOMAIN.md §9.2.1): прямых SQL-запросов у агента нет.
До шага 4.3 (`gip-mcp-gateway`) агент работает внутри backend, без сторонних
MCP и сетевых вызовов. Планировщика нет — только ручной запуск.

Все эндпоинты требуют Bearer-токен (`get_current_user`) — без токена 401.
`project_id` — проект-периметр агента (query-параметр). Ошибки: `ValueError` → 400,
`IntegrityError` → 409.

### POST /api/agents/rfi/run

**Описание:** ручной запуск агента — эскалация всех просроченных RFI проекта.
Идемпотентно: уже эскалированные RFI повторно не эскалируются.

**Query:** `project_id` (UUID, обязателен).
**Ответ 200:** `{project_id, agent_name: "rfi_agent", checked, escalated: [{id, title, rfi_state}],
failed: [uuid], log_id}`.
**Ошибка 400:** доменное правило / действие вне границ автономии. **409:** конфликт.

### GET /api/agents/rfi/overdue

**Описание:** текущая просрочка в проекции агента (только идентификация, срок, состояние).

**Query:** `project_id` (UUID, обязателен).
**Ответ 200:** `[{id, project_id, title, rfi_due_date, rfi_state}]`.
**Ошибка 400:** доменное правило.

### GET /api/agents/rfi/log

**Описание:** журнал действий агента (последние записи, `created_at DESC`).

**Query:** `project_id` (UUID, **обязателен** для сервисного контура; без него 403), `limit` (1–200, по умолчанию 50).
**Без `project_id` — глобальный журнал:** требуется право `READ_GLOBAL_JOURNALS`
(роли `GIP` и `ADMIN`, шаг R2.x); остальные роли получают 403, без токена — 401.
**Ответ 200:** `[{id, agent_name, actor_user_id, project_id, action, entity_type, entity_id,
result, error, evidence, created_at}]`; `action` — `run` / `list_overdue` / `escalate_rfi`,
`result` — `success` / `partial` / `failed` / `skipped`.

---

## 21c. Gateway агента — сервисная поверхность (шаг 4.3)

Внутренняя поверхность для MCP-шлюза `gip-mcp-gateway`: единственный канал
доступа агента к данным (ARCHITECTURE.md §7.6, RULES.md §12.5). Роуты только
проксируют в существующие сервисы (`RfiService`, `RfiAgentService`,
`AgentLogService`) — SQL и дублей бизнес-логики нет.

**Аутентификация (G-B03):** два подписанных JWT HS256 (`GATEWAY_TOKEN_SECRET`).
`Authorization: Bearer <service token>` — транспортная идентичность gateway
(`token_use=service`, `aud=gip-backend`, `jti`, scope `gateway:proxy`; реестр
`gateway_service_tokens`). `X-Agent-Token: <agent token>` — проектно-привязанный
субъект (`token_use=agent`, `aud=gip-mcp-gateway`, `sub`/`jti`/`project_id`/
`organization_id`/`owner_user_id`/`profile=agent_rfi`/`scope`; реестры
`mcp_service_subjects` + `mcp_agent_tokens`). Выпуск/отзыв —
`python backend/scripts/manage_mcp_access.py issue-subject|issue-token|revoke-*`.
Пользовательский JWT из `/api/auth/login` здесь не действует.

**Проверка на каждом data-роуте:** подпись/issuer/audience/срок/jti/отзыв
service-токена; подпись/срок/jti/отзыв/статус субъекта и совпадение клеймов
agent-токена с БД; `project_id` (None → 403 `project_id required`; не
привязанный → 404); профиль `agent_rfi`; требуемый scope; организация проекта;
владелец активен и фактически состоит в проекте (для мутаций — глобальная роль
допускает CREATE и членство не `observer`). Всё это — до бизнес-сервиса.

**Коды периметра:** 401 — нет/битый/просроченный/отозванный токен, не тот
type/issuer/audience/секрет; 403 — нет scope/профиля/членства/полномочий или
`agent-log` без проекта; 404 — чужой/несуществующий проект.

### GET /api/agent-gateway/rfis/overdue

**Описание:** просроченные RFI проекта (проекция агента: идентификация, срок, состояние).
**Scope:** `rfi:read`. **Сервис:** `RfiAgentService.list_overdue(project_id)`.
**Query:** `project_id` (UUID, обязателен).
**Ответ 200:** `[{id, project_id, title, rfi_due_date, rfi_state}]`.
**Ошибка 400:** доменное правило (`ValueError`).

### GET /api/agent-gateway/agent-log

**Описание:** журнал `AgentLog` (последние записи, `created_at DESC`).
**Scope:** `agentlog:read`. **Сервис:** `RfiAgentService.list_log(project_id, limit)`.
**Query:** `project_id` (UUID, опционально — по умолчанию все проекты), `limit` (1–200, по умолчанию 50).
**Ответ 200:** `[{id, agent_name, actor_user_id, project_id, action, entity_type, entity_id, result, error, evidence, created_at}]`.

### POST /api/agent-gateway/rfis

**Описание:** создать RFI (единственная бизнес-мутация агента).
**Scope:** `rfi:write`. **Сервис:** `RfiService.create(...)`.
**Тело:** поля `RfiCreate` (`title`, `rfi_cause_decision_id`, `rfi_cause_goal_id`,
`rfi_due_date`, `rfi_state`, `deadline`, `assignee_id`, `is_complex`) + `project_id`
(UUID) — у пути нет path-параметра проекта, проект передаётся в теле
(схема `GatewayRfiCreate`).
**`rfi_state` от агента:** только `open` или отсутствует/null (→ `open`); любое
иное состояние (`escalated`/`closed`/`answered`/`registered`/`sent`) — 422 до
сервиса. Роут всегда передаёт в `RfiService.create` `RfiState.OPEN`; MCP-tool
`create_rfi` объявляет `rfi_state` как `Literal["open"] | None`. Человеческие
`POST /api/projects/{id}/rfis` и `PATCH /api/rfis/{id}` не ограничены.
**Ответ 201:** `RfiRead`.
**Ошибки:** 400 — доменное правило (`ValueError`); 409 — `IntegrityError` (`{"detail": "conflict"}`); 422 — `rfi_state` вне `open`/null (валидация DTO).

### POST /api/agent-gateway/agent-log

**Описание:** уведомление агента во внутренний журнал (`action="notify"`);
внешней доставки нет (Telegram — отдельное решение). **Scope:** `agentlog:write`.
**Сервис:** `AgentLogService.record(...)` поверх `AgentLogRepository` (шаг 4.2);
`RfiService` и `RfiAgentService` не задействованы.
**Тело (`GatewayNotificationCreate`):** `project_id` (UUID, обязателен и равен привязанному), `entity_type` (str | null),
`entity_id` (UUID | null), `message` (str, по умолчанию `""`).
**Ответ 201:** `AgentLogRead` (`agent_name="rfi_agent"`, `result="success"`,
`evidence={"message": ...}` — только если `message` непустой).
**Ошибка 400:** доменное правило.

### POST /api/agent-gateway/tool-calls

**Описание (G-B04):** доверенный приём durable-журнала `tool_call_logs` от gateway.
**Auth:** только service-токен со scope `audit:write` (agent-токен не подходит).
**Тело (`ToolCallLogCreate`, `extra=forbid`):** `request_id`, `correlation_id`,
`subject_id`, `subject_name`, `token_jti`, `project_id`, `profile`, `tool`,
`scopes`, `required_scope`, `decision` (allowed/denied), `status`
(allowed/success/denied/error), `duration_ms`, `argument_bytes`,
`argument_hash`, `argument_summary` (только type/length/sha256 по каждому
аргументу), `error_code`, `reason`. Сырые `title`/`message`/текст RFI и любые
значения аргументов отклоняются (422). **Ответ 201:** `ToolCallLogRead`.

---

## 21d. Спайн и решения со следом (шаг 5.2)

Все эндпоинты — под `get_current_user`; действия «вниз» (`sync`, `approve`,
`send`, `PATCH`, `flush`) — ГИП или `ADMIN` (`403` иначе; шаг R2.x: привилегия
по роли, легаси-флаг `users.is_admin` не читается). Контракты —
`docs/specs/SPINE_CONTRACTS_K1_K5.md` (не меняются).

**Коды ошибок спайна (единый маппинг `adapters/api/errors.py`):**
`409` — конфликт идемпотентности (`SpinePayloadConflictError`,
`ExternalIdLinkConflictError`); `400` — payload отклонён СОД; `403` — нет
scope; `502` — отказ аутентификации/базовый `SpineError`; `202`
(`status="queued"`) — СОД недоступен, вызов в `spine_outbox` (только для
push К1/К2; pull К3/К4/К5 отвечает `503`). `detail` фиксирован для каждого
кода — токен/текст исключения в тело не попадают (шаг 5.3, §6.2).

### POST /api/release-stages/{stage_id}/sync

«Утвердить и отправить состав/рамку этапа» (К1 + К2). Body:
`contracts` (`["K1","K2"]`), `goal_candidate` (`formulation`, `approved_by`,
`approved_at` — только утверждённое ГИПом), `force` (оживление `dead`).
Ответ: статусы по контрактам, `outbox_ids`, диагностика. `404` — этапа нет;
`400` — этап отменён/кандидат цели не утверждён; `202`-семантика — отказ СОД
переведён в `spine_outbox` (`status="queued"`).

**Область этапа в К2 (пакет Г9, контракт ред. 2.5 §5.2/§5.2.1/§8 Г9).**
`ReleaseStage.section_codes` уходит в СОД полем `section_scope: string[]` —
**кодами** разделов без наименований (схема `payload_version="k2-stage-v1"`,
путь `POST /api/v1/projects/{code}/release-stage/sync/`, scope
`release-stage:sync`). Груз несёт **все обязательные поля** §5.2 — включая
`status` (`plan`/`in_progress`/`accepted`/`closed`/`cancelled`) и плановые
границы; фактическая рамка (`actual_start_date`/`actual_end_date`) едет
необязательными полями и `null`, пока факта нет. Правила области:

- `section_codes = []` → поля `section_scope` в грузе **нет** («все разделы»;
  пустой массив не отправляется никогда);
- `null` тоже не отправляется: «все разделы» = поле отсутствует (СОД читает
  отсутствие и `null` одинаково, §5.2.1);
- непустой список уходит как есть: коды обрезаются по краям и
  дедуплицируются, порядок сохраняется;
- если **после обрезки не осталось ни одного кода** (все пусты/пробельны) →
  `400` **до** сети («область этапа задана, но не содержит ни одного кода
  раздела»): молча расширить область до «всех разделов» нельзя (§5.2.1,
  «Молчаливое игнорирование запрещено»). Одиночные пустые элементы рядом с
  валидными кодами отбрасываются молча — область от них не меняется.

Разбор отказа по К2 — **`409`**, а не «сбой сети» и не очередь. Причин у
`state_conflict` несколько, и тексты у них разные (аудит Г9, M1):

| Ответ СОД | Ответ ГИП | `outcome` и что видит человек |
|---|---|---|
| `409 state_conflict` + `details.unknown_section_codes` | `409` | `unknown_sections` — «обновите состав (К0-a) и повторите» + полный список кодов |
| `409 state_conflict` + `details.reason="external_id_object_mismatch"` | `409` | `external_id_mismatch` — идентификатор этапа занят другой записью (§7.1): состав тут не поможет, нужен разбор на стороне СОД |
| `409 state_conflict` без распознанного `reason` | `409` | `unrecognized_state_conflict` — «причина не детализирована»: честный текст без совета про К0-a |
| `409 idempotency_conflict`, `409` без конверта, `422`, `403`, `404` | как раньше | `{"detail": …}` (прежний маппинг `errors.py`) |

Тело `409` — то же, что у успеха, с `status="rejected"`:
`{status:"rejected", k1_status, k2_status, outbox_ids, diagnostics, skipped,
outcome, message, unknown_section_codes:[…]}`. `message` — человеческий текст
причины; для `unknown_sections` он заканчивается полным списком
(«Неизвестные коды: ЭОМ, ПОД.»), и интерфейс показывает его **как есть**, без
повторного перечисления (§5.2.1: заявка чинится одним шагом). Запись в
`spine_outbox` **не** выполняется: это решение СОД по факту, а не недоставка —
повторять заведомо отвергаемый груз вслепую нельзя. Ответ отдаётся
`JSONResponse`, а не `raise`, чтобы не откатить строку журнала
`spine_call_log` (то же решение, что у Г11 и pull К0/К3/К4/К5).

Тот же разбор работает и на втором пути отправки К2 — при передаче решения
(§ ниже): роут `/management-decisions/{id}/send` переносит `outcome`/`message`/
`unknown_section_codes` из доменного результата и не рапортует «в очереди»,
если очередь пуста (аудит Г9, M2).

### POST /api/management-decisions/{decision_id}/approve

`proposed → approved` (ГИП). `404`, `400` — неверный статус.

### POST /api/management-decisions/{decision_id}/send

Проверка следа (`ImplementationPlan` + элементы + план-периоды + человеко-часы
+ DoD) и передача К1 (`mode="trace"`) + К2. `400` — «решение без следа вниз не
передаётся»; `404`.

Ответ — тот же `SpineSyncResult`, что у `sync`, и разбор исхода у второго пути
К2 **тот же**: отказ СОД по К2 (`409 state_conflict` в трёх смыслах, см. выше)
приходит `409` с `status="rejected"`, `outcome`, `message` и
`unknown_section_codes`; `status="queued"` ставится **только** когда вызов
действительно положен в `spine_outbox` (непустой `outbox_ids`), иначе —
`status="failed"`. Тихий «поздний успех» исключён: событие «СОД отказал» всегда
доходит до человека (аудит Г9, M2).

### PATCH /api/management-decisions/{decision_id}

Ручные переходы `implemented`/`verified` (только вперёд, ГИП). Body:
`{"status": "implemented" | "verified"}`. `400` — переход назад/через шаг.

### GET /api/spine/call-log

Health: последние вызовы (`limit` ≤ 200, `contract`, `external_id` —
JSONB-вхождение). Доступно любому аутентифицированному.

### POST /api/spine/outbox/flush

Ручной разбор очереди (ГИП): `limit` (1–100), `call_key` (оживление `dead`).
Ответ: `processed/sent/failed/dead/errors/revived`.

---

## 21e. Контракты вверх К3/К4/К5 и страница релиз-этапа (шаг 5.3)

**Направление — PULL** (решение владельца 09.12.2026): Ассистент читает
СОД через `SpinePort` (`GET`-пути PROVISIONAL до спеки Ф3.2:
`/projects/{code}/increments/`, `/speed/`, `/presentations/`; схемы
`k3-sets-v1`/`k4-speed-v1`/`k5-presentations-v1`). Входящего приёма нет:
`/api/spine/ingest/*`, `SpineIngestTokenDep`, `SPINE_INGEST_TOKEN` не
вводятся. Факты хранятся append-only (`stage_progress`,
`presentation_outcomes`), замечания К5 не редактируются — из них создаются
`Task`/`Decision(decision_type=presentation, state=proposed)`.

Все эндпоинты — под `get_current_user`; pull и привязка RFI — ГИП или `ADMIN`
(`403` иначе; шаг R2.x: роль, не легаси-флаг). Идемпотентность — `source + external_id + payload_version`,
где версия считается **на факт** (`schema + hash(факта)`): инкрементальный
ответ не дублирует неизменные комплекты/протоколы. Повторный pull того же
ответа дублей не создаёт; пустой список фактов → `status="duplicate"`.
Отказ применения (схема, откат версии, чужой этап/проект) — `422` без
частичной записи, с телом `{status:"rejected", contract, diagnostics}` и
строкой `spine_call_log`. Недоступность СОД при pull — `503` (в очередь не
ставится). Журнал: одна строка на HTTP-вызов (`to_sod`) + одна строка
применения (`from_sod`), направления проставляются явно.

**Обязательный query-параметр К3/К4/К5 — `release_stage_external_id`**
(ред. 2.5, §4): ГИП передаёт `spine_external_id` этапа в запросе
(`GET /projects/{code}/increments/?release_stage_external_id=gip-stage-<hex>`).
После П2 это фильтр по **группировке циклов** (этапу), а не по проектной
сущности (§5.3) — без него СОД не знает, какой этап считать. Параметр
обязателен и для К4/К5, хотя те пока отвечают `501`: контракт задаёт форму
запроса, а не текущую готовность СОД. В `call_key` параметр **не входит** —
ключ уже содержит `stage_external_id` и схему (`call:pull-k3-<этап>-<схема>`),
поэтому повтор того же этапа даёт тот же ключ и не размножает вызовы (§7.1).
Путь контракта при этом остаётся нормативным: параметр кодируется транспортом
(`SpineRequest.query`), а не вклеивается в `path`.

**Отчёт о покрытии разделов К3 (ред. 2.1 §5.8, реализовано 15.12.2026).**
Ответ К3 несёт пять полей покрытия: `coverage_applied` (bool), `section_scope`
(эхо применённой области, `null` — этап по всем разделам), `section_coverage`
(строки §5.8.1: `code`, `section_state`, `waves_count`, `increments_count`,
`accepted_count`, `has_gap`; `null` при `coverage_applied=false`),
`uncovered_sections` (коды разделов области с `has_gap=true`),
`out_of_scope_waves` (циклы этапа вне области, §5.3.1). Разбор —
`parse_k3_coverage` (домен, чистые функции); хранение — строка-снимок
`stage_progress` (`external_id` = `spine_external_id` этапа), читается в
`progress` обзора этапа.

**Версия снимка покрытия — на факт, не на пакет (§7.1; правка D2 живого
прогона К3, 15.12.2026).** `payload_version` снимка считается по
каноническому JSON **факта** — тела конверта без волатильных полей
`generated_at` и `payload_version`
(`value_objects/spine.fact_payload_version`: `<schema>.<sha256[:12]>`).
Момент формирования снимка в СОД в версию не входит, поэтому два pull'а по
неизменным фактам с разными `generated_at` дают одну версию и **одну** строку
`stage_progress`; `§5.8.1 п. 3` («смена области меняет версию») сохраняется,
потому что блок покрытия входит в факт. Состав факта — ровно тот, из чего СОД
считает свой `payload_version` (`waves/domain/k3_sets.py`), поэтому версии
сторон совпадают; при этом ГИП считает версию сам и `payload_version` конверта
на веру не принимает.

**Границы этого утверждения (К3, не К4/К5).** Сверено построчно и
подтверждено прогоном **только для К3**: правило отбрасывания волатильных
полей действует на **верхний уровень** конверта (`fact_payload` фильтрует
ключи тела), поэтому:

- для **К4** вложенный `forecast.generated_at` из факта **не отбрасывается** —
  он остаётся в хеше, и смена этого поля даёт новую версию, хотя момент
  формирования прогноза фактом не является; приведение К4 к тому же правилу
  (отбрасывание вложенного волатильного) **не делалось**;
- **К4/К5 в СОД пока не реализованы**, поэтому сверить состав факта с
  источником (как для К3) нечем, и совпадение версий сторон для них **не
  проверено**.

Расчёт общий для всех трёх контрактов (`payload_hash` и версия считаются одной
функцией от факта и для `stage_progress`, и для `spine_call_log`), но
«фактичность» состава доказана только там, где источник сверен — то есть для
К3. Для К4/К5 формулировка «версия описывает факт» — это **применённое
правило**, а не подтверждённое соответствие конверту СОД; при реализации
К4/К5 в СОД состав факта подлежит отдельной сверке и, для вложенных
волатильных полей К4, — отдельному решению.

Правила разбора (границу держит домен, а не UI):

| Вход | Исход |
|---|---|
| блока покрытия нет (`coverage_applied` отсутствует) | факты комплектов применяются, покрытие не сохраняется, замечание в `diagnostics` (аддитивность: отсутствие блока не искажает статусы) |
| `uncovered_sections` ≠ множество кодов с `has_gap=true` (§5.8.1 п. 4) | `422 rejected`, запись фактов не начинается, **ответ СОД целиком сохраняется** в `spine_call_log.response_body` для разбора человеком |
| `has_gap` ≠ (`increments_count = 0`) (§5.8.1) | `422 rejected`, ответ в журнале |
| `coverage_applied=true` без `section_scope` (`null`/поле отсутствует) или с `section_coverage=null` | `422 rejected` |
| `coverage_applied=true`, но `section_scope=[]` (пустое эхо) | `422 rejected`, **запись фактов не начинается; снимок недействителен целиком (§5.8)**, ответ в журнале: «область применена и пуста» — самопротиворечивый конверт, симметрично `422` пустой области в К2 (§5.2.1). Сообщение называет поле и фактическое значение; правка ГИП-4 |
| `coverage_applied=false`, но `section_scope` не `null` (в том числе пустой `[]`) / `section_coverage` не `null` / `uncovered_sections` не пуст | `422 rejected` (штатный способ сказать «этап по всем разделам» — `null`; для `[]` поведение не менялось, уточнён только текст — ГИП-4, обратная несогласованность) |
| отрицательный счётчик, отсутствующий счётчик | `422 rejected` |
| неизвестный `section_state`, повтор `code`, `code` вне эха `section_scope` | принимается, замечание в `diagnostics` (факт не теряем; случай контрактом не описан) |

**ГИП-4 (пустое эхо области).** §5.8 контракта (ред. 2.6, дополнение 2.6,
пункт `ГИП-4`) уже содержит требование к паре `coverage_applied` /
`section_scope`: `coverage_applied=true` требует непустого `section_scope`,
такой снимок недействителен целиком, и приёмник **вправе** ответить
`422 payload_rejected` (симметрично §5.2.1). ГИП читает это требование
прямо и отказывает **всегда** (не «вправе» → «отказывает»): до правки разбор
ловил только `null`, пустой список проходил, проверка полноты П5 на пустом
эхе не находила пропусков (`missing=[]`) — то есть ровно тот ложный успех
«разделы покрыты», ради устранения которого вводилась П5. Теперь
`coverage_applied=true` + `section_scope=[]` — отказ разбора
(`PullValidationError` → `422 rejected`) с сохранением тела ответа в
`spine_call_log.response_body`, тем же механизмом, что для нарушения
§5.8.1 п. 4. СОД такое состояние не отдаёт: `_scope_codes` трактует пустой
перечень как «область не задана» (`if not section_scope: return None`,
`k3_sets.py`), и соответствующая ветка `section_coverage` уходит с
`coverage_applied=false` и `section_scope=null` — то есть правка бьёт только
по сторонним реализациям.

Счётчики `accepted`/`duplicates` ответа pull относятся к **фактам комплектов**;
снимок покрытия учитывается отдельно (`status=ok`, если новый факт — только
покрытие; `duplicate` при повторе того же тела).

### POST /api/spine/projects/{project_code}/pull/k3 | k4 | k5

Body: `{"release_stage_id": UUID}`. Ответ: `status` (`ok`/`duplicate`/
`rejected`), `contract`, `accepted`, `duplicates`, `diagnostics`,
`payload_version`, `fetched_at`; внутренние UUID не выходят. Ответ К3 дополнительно несёт `coverage_stored` (`bool`, только К3): `true` —
этим вызовом записан **снимок покрытия** (в том числе когда `increments[]`
пуст), `false` — такой снимок уже был, `null` — блока покрытия в ответе нет
(у К4/К5 поля нет). `accepted` считает **только факты комплектов** (§5.8.1),
поэтому `accepted=0` при `coverage_stored=true` — норма, а не отказ: покрытие
применено, комплектов в этапе не было. Тот же счётчик решает статус журнала:
`from_sod=skipped` («применять было нечего») ставится только когда не
применено **ни фактов, ни покрытия** — раньше покрытие без комплектов давало
`skipped` при записанном снимке (дефекты N1/N2 живого прогона К3, 15.12.2026).

`404` — нет
проекта по коду, актор не участник проекта, нет этапа или этап принадлежит
другому проекту (во всех случаях тело `{"detail": "Объект не найден"}` —
отказ изоляции неотличим от отсутствия); `503` — СОД недоступен;
`502/403/400/409` — маппинг ошибок спайна. `403` — не ГИП/не `ADMIN`
(роль проверяется после изоляции). `409` — стадия строки этапа/проекта не из
перечня (дефект данных): ответ приходит **после** проверки доступа, тело
`{"detail": <безопасный текст>, "reason": "unknown_stage"}`.

> **Адресация (вариант A, 06.07.2026).** Проект называется **путём** — тем же
> кодом, который уходит в СОД (`/projects/{code}/increments|speed|presentations`).
> Владельца по коду разрешает router-level гвард изоляции (`enforce_ownership`,
> ветка `project_code`), поэтому чужой код отвечает 404 до вызова СОД.
> `release_stage_id` остался ключом этапа в теле и обязан принадлежать проекту
> из адреса: иначе 404 (сверка «этап ∈ проект адреса»). Ключ идемпотентности
> журнала (`call:pull-k3-<stage_external_id>-<schema>`) адрес не содержит,
> поэтому пересчётов и миграций нет. Прежние пути `/api/spine/pull/k3|k4|k5`
> удалены без alias: единственный потребитель — свой фронтенд, обновлён тем же
> коммитом.
>
> **Допущение адресации (15.12.2026, аудит MAJOR-4): код проекта уникален.**
> Адрес называет **один** периметр, поэтому `projects.code` закрыт
> ограничением `uq_projects_code` (миграция `a4d5e6f7b8c9`), а
> `POST /api/projects` с занятым кодом отвечает `409` (проверка
> `ProjectService._ensure_code_free` + последний рубеж — `IntegrityError`
> из БД). Если на данных всё же окажутся дубли, гвард и обработчик **не
> берут первую попавшуюся строку**: ответ — `409`
> `{"detail": "код проекта не уникален: адрес не называет один проект"}`
> (`access._ambiguous_code`, `routes/spine._ambiguous_code`), потому что
> иначе членство проверялось бы не в том проекте, который назван адресом.

### GET /api/release-stages?project_id=

Список релиз-этапов проекта. `stage` этапа — `PP`/`PD`/`RD` (перечень
контракта спайна ред. 2.3, §1.3; `EP` исключён). `409` — стадия строки не из
перечня (дефект данных: бэкап, ручная правка), в `detail` фактическое значение
и объект, `reason: "unknown_stage"`; `500` в этом случае не выдаётся (решение
владельца Д2). Тот же `409` — у обзора этапа и у синхронизации
(`POST /api/release-stages/{stage_id}/sync`): код един на всех путях чтения
(правка по аудиту Г12, M1/S-2 — раньше overview отдавал `404`, sync `400`).

Тело `409` собирается **из полей** исключения, а не из его текста: значение
стадии очищается (управляющие и bidi/zero-width символы удаляются, обрезка до
20 символов), полный текст пишется только в лог. `reason` — машинночитаемая
причина контракта §1.3 п. 1.

**Вторая причина `409` дефекта данных — `unknown_enum_value`** (пакет «долг
№2»): значение enum-колонки вне перечня (`tasks.status`, `cross_tasks.status`,
`import_logs.status`) на записи строки. Форма конверта та же —
`{"detail": <безопасный текст со строкой и значением>, "reason":
"unknown_enum_value"}`; `500` в этом случае не выдаётся. На **чтении** те же
колонки терпимы (`status: null` + `status_raw`) — отказ только на изменении
строки.

### GET /api/release-stages/{stage_id}/overview

Агрегат страницы: `stage`, `milestones`, `backlog_items` (последний
`increment_status`, `presentation_outcome`, `remarks_count`, `rfi_links`,
`rfi_sla_overdue`), `progress` (снимки К3/К4), `latest_k4`, `presentations`
(исходы К5 + `decision` + `created_tasks`), `decisions` (core Decision из
К5), `rfi_links`, `diagnostics`. `404` — этапа нет (или он чужой: отказ
изоляции неотличим от отсутствия). `409` — стадия строки не из перечня.
Правило агрегации:
статус — последний снимок комплекта, при равенстве «худший» по шкале
`draft < ready < presented < accepted < accepted_with_remarks < rejected`;
исход/замечания — последний протокол по `presented_at`.

#### Статусы предъявления А/В/С в ответе (additive, ветка
`feat/presentation-statuses-receiver`)

Каждая строка `presentations` несёт два новых поля — **только чтение**, обратно
в СОД они не уходят и контракт СОД ими не меняется:

- `document_statuses: [{status, raw_status, external_id, title, field,
  recognized}]` — статусы **отдельных документов** протокола. `status` —
  канонический код `A` (согласовано без замечаний) / `B` (согласовано с
  неблокирующими замечаниями) / `C` (не согласовано, на доработку, есть
  блокирующие) либо `null`, если значение СОД не распознано (`recognized=false`,
  тогда человеку показывается `raw_status` как есть).
- `set_status: {state, raw_state, field, scope, recognized} | null` — состояние
  **комплекта/тома**: `A`/`B`/`C` (финальные) либо `under_review`
  (на согласовании) / `annulled` (аннулирован). `scope` — `комплект`/`том`,
  если это видно по имени поля.

**Правило приёма (решение владельца).** Статусы присваивают документам по
результату рассмотрения; комплект/том получает **наихудший** статус своих
документов — этот расчёт делает **СОД**, ГИП его **не пересчитывает**, а
принимает готовым. Пустой перечень `document_statuses` и `set_status = null`
означают «СОД статусов не прислал» — это **не** «согласовано»: панель говорит
об этом прямо.

**Терпимость разбора.** Перечень полей контракта статусов не ратифицирован,
поэтому имена полей не зашиты: контейнер документов опознаётся по смыслу
(`document`/`документ`, в том числе форма «шифр → статус»), статус комплекта —
по подсказкам `increment`/`комплект`/`том`/`volume`, а значение нормализуется
из кириллицы и латиницы (`А`/`A`, «согласовано», «согласовано с замечаниями»,
«не согласовано»/«на доработку», «на согласовании», «аннулирован»).
Неопознанное значение — **диагностика**, а не отказ: факты СОД сохраняются,
исходное значение видно человеку. Поле `outcome` (исход протокола) статусом
комплекта не считается — это другое измерение К5.

**Статус — только из явного поля статуса (правка по аудиту 15.12.2026).**
Статусом документа считается значение поля, имя которого говорит о статусе
(`status`/`state`/`verdict`/`result`/`статус`/`состояние`/`результат`).
Подстановки «по смыслу» нет: `outcome` и `title` (и любое другое поле записи)
статусом не становятся, даже если их текст читается как «согласовано» — иначе
документ без статуса получал бы зелёное «А», то есть молчание источника
превращалось бы в согласование. Одиночный объект документа под ключом-контейнером
(`document: {...}`) читается как **один** документ; форма «шифр → статус»
применяется только к объектам без собственных полей статуса/идентификатора.

**Статус комплекта/тома принимается только готовым.** Принимается значение,
распознанное как известное состояние комплекта/тома, и порядок полей в ответе
СОД на результат не влияет: сначала ищется готовый факт в поле
`increment`/`комплект`/`том`/`volume`/`package`, затем — в поле с общим именем
(`status`/`state`) при однозначном значении. Нераспознанное значение
показывается с диагностикой только если готового статуса в строке нет вовсе, и
готовый статус не подменяет.

Снимок покрытия разделов (§5.8) приходит в том же `progress`: у строки К3 с
`external_id` = `spine_external_id` этапа заполнены `coverage_applied`,
`section_scope`, `section_coverage`, `uncovered_sections`, `out_of_scope_waves`.
Отличительный признак — непустой `coverage_applied` (`null` у строк комплектов
и у снимка К4), поэтому потребителю не нужно знать соглашение об
`external_id`. Интерфейс этапа показывает по этому снимку блок «разделы в
области без покрытия» (`uncovered_sections`) и счётчик `out_of_scope_waves`,
а при `coverage_applied=false` — явный текст «область не ограничена, покрытие
не считается» вместо пустого блока.

### GET /api/management-decisions?release_stage_id=

Панель «Решения»: `ManagementDecision` этапа (5 статусов).

### GET /api/management-decisions/{decision_id}

Карточка решения. `404`.

### POST /api/backlog-items/{item_id}/rfi-links

Привязать RFI как SLA-зависимость (ГИП). Body: `rfi_task_id`, `sla_type`
(`response`/`delivery`/`escalation`), `affects_forecast`, `impact_days`
(0–365). `400` — не RFI/чужой проект/неверный SLA; `403` — не ГИП.

### GET /api/spine/health

Health-панель: `outbox` (счётчики `pending/in_flight/sent/dead`),
`last_calls` (последние 20 `spine_call_log`), `errors`.

---

## 21f. Контракты К0-a/К0-b: pull зеркала разделов (ред. 2.1 §3)

**Направление — PULL, источник истины — СОД** (правка П1): состав разделов
проекта и пресет-образец приходят из СОД, ГИП ведёт **зеркало**
(`project_sections.mirror_state`, `projects.object_type`). Пути СОД:
`GET /projects/{code}/sections/` (схема `k0-sections-v1`) и
`GET /section-presets/{stage}/{object_type}/` (схема `k0-preset-v1`).

Права: оба триггера — ГИП или `ADMIN` (`403` иначе), как у pull К3/К4/К5.
К0-a дополнительно проверяет **членство в проекте** (код проекта приходит
телом, гвард изоляции его не видит): чужой проект отвечает `404` с тем же
телом, что и отсутствующий. К0-b членства не требует: это глобальный
пресет-образец СОД, а не данные проекта.

Журнал (`spine_call_log`): на **каждый** исход pull — попытки `to_sod` плюс
ровно одна строка применения `from_sod`; в отказе её графа `error` содержит
причину, `http_status` — код ответа СОД. Правило одно для успеха, отказа и
ошибки (иначе число отправок и число применений расходится).

Маппинг исходов:

| status | HTTP | Смысл |
|---|---|---|
| `ok` / `duplicate` | 200 | снимок применён / уже применён (§3.4) |
| `skipped` | 200 | pull отключён: нет репозитория разделов или спайн выключен |
| `rejected` | 422 | схема, разбор, чужой проект/этап, отказ авторизации СОД — без частичной записи |
| `not_found` | 404 | СОД не нашёл источник (проект/пару пресета), §2.3 |
| `unavailable` | 503 | вызов не состоялся (транспорт/таймаут); тело фиксированное, причина — в журнале |

### POST /api/spine/projects/{project_code}/pull/k0-sections

Body: необязательный `{"project_code": "STR-1"}` — периметр задаёт **адрес**
(вариант A, 06.07.2026); поле в теле допускается только как копия кода из
пути, расхождение — `400` (два разных периметра в одном запросе). Ответ:
`status`,
`contract` (`K0`), `project_code`, `object_type` (`null` — СОД тип не
сообщил: состав применён, пресет по проекту недоступен), `object_type_source`
(`sod`/`gip`/`null` — кем задан тип объекта, §3.1), `stage` (`PP`/`PD`/`RD`
после применения), `stage_changed`, `created`,
`updated`, `archived`, `orphan_referenced`, `diagnostics`,
`payload_version`, `fetched_at`. Внутренние UUID не выходят.
`project_stage` снимка — стадия контракта ред. 2.3 (§1.3): `PP`/`PD`/`RD`;
legacy-код СОД `P` принимается как `PD` (единственный допустимый алиас, §1.3
п. 4), `EP` и любое иное значение — отказ снимка целиком (`422`, `diagnostics`
содержит `unknown_stage` и фактическое значение), ноль записи.
**Стадия применяется:** значение снимка пишется в проект (§3.1, §3.4, §8
Г4/Г5), факт применения виден в `stage`/`stage_changed` и строкой
диагностики «стадия проекта применена из снимка СОД: PD → RD».
**Признаки задания** (ред. 2.5): `object_type_source` и у разделов
`origin` (`preset`/`manual`/`assigned`) + `assigned_by_label`/`assigned_at`
сохраняются в зеркале; локальная правка признака перекрывается следующим
pull (§3.4), а «не сообщили» (`null`) известное значение не стирает.
`404` — проекта нет у актора или у СОД; `422` — отказ применения;
`503` — СОД недоступен; `403` — не ГИП/не `ADMIN`.

### POST /api/spine/pull/k0-presets

Body: `{"stage": "P", "object_type": "linear"}` — пара, потому что матрица
СОД `PRESETS[(stage, object_type)]` имеет 8 комбинаций. `stage` — код стадии
**в обозначении СОД** (`PD` после пакета С15, `P` у СОД до него): он уходит в
путь запроса как есть, нормализуется только ответ (стадия снимка `P` → `PD`).
Ответ: `status`,
`contract`, `preset_key`, `stage`, `object_type`, `template`
(`PD_87`/`RD_GOST`/`FULL`), `sections` (`code`, `name`, `order`,
`parent_code`, `canonical_mark`, `note`), `diagnostics`, `payload_version`,
`fetched_at`. Запись в БД не выполняется: К0-b — образец (§3.3).
`400` — тип объекта вне контракта `residential/public/industrial/linear`;
`422` — пресет отклонён (схема, другая пара, стадия вне `PP`/`PD`/`RD`);
`404`/`503` — как у К0-a.

### POST /api/spine/projects/{project_code}/assignments — задание сверху (Г11)

**Единственный исходящий поток, в котором ГИП меняет правду СОД.** Разовое
исключение из штатного режима (контракт спайна ред. 2.5 §1.4, §3.7): задать
пустой в СОД тип объекта проекта либо раздел/марку вне набора. Задание —
управленческое решение с основанием, а не режим: **один вызов — один объект**,
пакетной отправки нет. ГИП ничего не ждёт от СОД: после применения значение
живёт по правилам СОД и приходит обратно обычным pull'ом (К0-a).

Права: `require_gip_or_admin` (иначе `403`) + членство в проекте; код проекта
приходит путём и угадывается, поэтому чужой проект отвечает тем же `404`, что и
несуществующий. Write-scope СОД — `project:assign`; ГИП его не выдумывает,
токен выдаётся с ним в СОД (без него СОД ответит `403`, исход `forbidden`).

Body (`max_length` — по §3.7):

| Поле | Тип | Обяз. | Смысл |
|---|---|---|---|
| `kind` | `object_type` \| `section` | да | что задаётся; иных видов нет |
| `value` | str ≤20 | да | для `object_type` — `residential`/`public`/`industrial`/`linear`; для `section` — код по `^[A-Za-zА-Яа-я0-9_\-]+$` |
| `name` | str ≤255 | для `section` | наименование раздела по нормативу (для типа объекта не задаётся) |
| `reason` | str ≤500 | **да** | основание задания; пустое → `422 reason_required` **до** сети |

В грузе в СОД (`POST /api/v1/projects/{code}/assignments/sync/`, схема
`k6-assignment-v1`): `external_id` (`gip-assign-<hex16>`), `project_code`,
`kind`, `value`, `name` (только раздел), `reason`, `initiator_label`
(**отображаемое имя** текущего пользователя ГИП, не UUID), `assigned_at`
(момент решения, ISO-8601 UTC `Z`), `payload_version`. Внутренние UUID ГИП не
уходят; `Idempotency-Key` = ключ вызова по каноническому телу. Очередь
повторов (`spine_outbox`) не используется: недоставленное задание показывается
человеку как недоставленное, повтор — его осознанное действие.

Ответ: `outcome`, `ok`, `message` (человеческий текст), `external_id`,
`http_status` (код СОД), `applied_value`, `payload_version`, `sent` (`false` —
запрос в СОД не уходил). Маппинг исходов:

| outcome | HTTP | Смысл и что видит человек |
|---|---|---|
| `applied` | 200 | задание применено; значение вернётся синхронизацией |
| `duplicate` | 200 | СОД уже имеет это значение либо ГИП не повторял уже применённое задание (`sent=false`) — новой записи нет |
| `value_already_set` | 409 | в СОД **уже задано другое значение** — «разберите расхождение», это не сбой сети и не 5xx |
| `reason_required` | 422 | нет основания (отказ ГИП до сети либо `422` СОД) |
| `rejected` | 422 | иной отказ СОД; причина — из конверта §2.2 |
| `invalid_assignment` | 422 | форма не прошла проверку (код раздела, тип объекта, имя) — в СОД не уходило |
| `forbidden` | 403 | у токена нет scope `project:assign` (или роль не ГИП) |
| `unauthorized` | 401 | токен спайна не принят |
| `not_found` | 404 | проекта нет в СОД (или нет у актора в ГИП) |
| `unavailable` | 503 | сбой связи/таймаут — задание не отправлено |
| `skipped` | 503 | спайн отключён в настройках ГИП |
| `unexpected_response` | 502 | СОД ответил `2xx` без понятного `status` — тихого успеха нет |

Повтор: `external_id` выводится из существа решения (проект, вид, значение,
наименование, основание). Одинаковое решение → тот же `external_id` → ГИП
видит успешную отправку в журнале (`spine_call_log`, контракт `K6`) и **не
отправляет** повтор (`outcome=duplicate`, `sent=false`, строка `skipped` в
журнале). Другое основание/значение → другой `external_id` → новое задание,
и факт решает СОД (`applied`/`duplicate`/`409`). Заданием нельзя расширить
справочник разделов, переименовать раздел, изменить пресет, задать стадию или
поменять состав пачкой (§3.7).

---

## 21g. Ось времени — план-график (ветка `feat/timeline`)

### GET /api/projects/{project_id}/timeline

Плоский список строк плана-графика: задача, даты начала/окончания, статус,
признак просрочки. Доступ — ролевой гейт `ROLE_GUARD` (матрица прав) +
изоляция проекта; чужой проект → `404`.

Query-параметры:

| Параметр | Тип | Смысл |
|---|---|---|
| `date_from` | ISO-дата | Начало окна (включительно); полоса задачи пересекается с окном |
| `date_to` | ISO-дата | Конец окна (включительно) |
| `limit` | int 1..2000 | Предел задач в выборке (по умолчанию 500); применяется **после** фильтра по окну |

Ответ (`200`):

```json
{
  "project_id": "…",
  "range_start": "2026-02-01",
  "range_end": "2026-03-20",
  "rows": [
    {
      "task_id": "…",
      "title": "Сдать том 7",
      "status": "IN_PROGRESS",
      "status_raw": null,
      "start_date": "2026-02-01",
      "end_date": "2026-03-10",
      "is_overdue": true,
      "overdue_days": 9,
      "on_critical_path": false,
      "section_code": "АР",
      "to_section_code": "КР"
    }
  ],
  "critical_path": { "available": false, "reason": "…", "task_ids": [] },
  "truncated": false
}
```

Правила:

- Окно дат фильтруется в SQL **до** `limit`: задача, попавшая в окно, не теряется
  из-за порядка выборки (MAJOR-1 аудита 15.12.2026). `truncated = true` — строк в
  окне больше, чем помещается в `limit`; UI это подписывает.
- Дни (`start_date`, границы окна, «сегодня» для просрочки) считаются в зоне
  `TIMELINE_TZ` (`Europe/Moscow`), а не в UTC — левый край полосы не уезжает на
  день (MINOR-4).

- `start_date` — **дата создания задачи** (`created_at`): плановой даты начала в
  модели нет, это подписано, а не выдано за план.
- `is_overdue` — срок истёк (`deadline < сегодня`), статус не `DONE`/`CANCELLED`;
  строка с нераспознанным статусом (`status=null`, `status_raw`) считается
  открытой (решение M-3).
- `end_date = null` — задача без срока: полосы нет, UI показывает её отдельным
  списком.
- `critical_path.available = false` + `reason` — у `Task` нет связей
  «предшественник → последователь», критический путь **не считается**. Поле
  `on_critical_path` в строках тогда всегда `false`; UI не рисует жирных полос.
- `400` — `date_from` позже `date_to`.
- Пустой проект — `rows: []`, `range_start`/`range_end: null` (не ошибка).

---

## 22. Эндпоинты в планах

### MVP (нед. 3) — Шаблоны
- GET `/api/entity-type-templates`
- GET `/api/entity-type-templates/{code}`
- POST `/api/projects/{id}/entity-types/from-template/{code}`

---

## 23. Автогенерация (MVP-2)

**План:** GitHub Actions обновляет `API.md` из OpenAPI-схемы.

**Триггер:** изменение `backend/src/adapters/api/routes/**`.

**Инструмент:** `curl /openapi.json` + конвертация в Markdown.

**Workflow:** `.github/workflows/sync-ai-context.yml`.

**Статус:** пока не реализовано.

---

### G-B05/G-B06 (волна 0): RFI-эскалация — предложение + подтверждение; журнал решений

Полный контракт с payload/response/ошибками —
`C:\Users\abelo\Stream Harness\_analysis\mpi_wave0_rfi_api_contract.md`. Кратко:

* `POST /api/projects/{project_id}/agents/rfi/run` (и прежний
  `POST /api/agents/rfi/run?project_id=`) — детерминированное правило вне ИИ:
  создаёт предложение эскалации (`proposal_id`, `status="proposed"`, `items[]` с
  `basis`/`consequence`), **не меняет `rfi_state`**; `escalated`/`failed` всегда `[]`.
  Повтор по тому же набору переиспользует открытое предложение.
* `GET /api/projects/{project_id}/agents/rfi/proposals?status=&limit=` — предложения
  эскалации (proposed/confirmed/rejected) с решением человека (`decided_by`,
  `decided_at`, `reason`, `outcome`).
* `POST /api/projects/{project_id}/agents/rfi/proposals/confirm` — только `GIP`/`ADMIN`:
  эскалирует перечисленные RFI (проверка, что каждый всё ещё требует эскалации;
  устаревшее → 409 без мутаций), идемпотентно; журнал `decision_journal` +
  `AgentLog` (кто/когда/основание/результат).
* `POST /api/projects/{project_id}/agents/rfi/proposals/reject` — только `GIP`/`ADMIN`:
  `rfi_state` не меняется, отказ сохраняется; повтор идемпотентен; подтверждённое → 409.
* `POST /api/projects/{project_id}/goals|decisions|rfis/proposals/reject` —
  `{proposal_id, reason?}` → запись `decision_journal` (`action="reject_proposal"`,
  `entity_type=goal_proposal|decision_proposal|rfi_proposal`); идемпотентно;
  списки предложений возвращают отклонённые с `status="rejected"` и следом
  `rejected_by/rejected_at/rejection_reason`. Неизвестное → 404.
* `POST /api/rfis/{rfi_id}/escalate` — ручная эскалация человеком: только `GIP`/`ADMIN`
  (остальные роли → 403), необязательное `{reason?}`; пишет `decision_journal`
  (`action="manual_escalation"`) и `AgentLog` с актором/временем/причиной/результатом.
* `from-proposal` (цели/решения/RFI): необязательное `proposal_id`; отклонённое → 409;
  успех пишет `approve_from_proposal` (entity_type `goal|decision|rfi`) **только при
  заданном `proposal_id`**; без него (legacy-клиент) записи в журнале нет. В `GoalRead`/
  `DecisionRead`/`RfiRead` добавлены `source_proposal_id`, `proposal_approved_by`,
  `proposal_approved_at`.
* `GET /api/projects/{project_id}/decision-journal?entity_type=&entity_id=&action=&proposal_id=&limit=`
  — единый журнал решений/предложений (новые первыми).
* `GET /api/management-decisions/{decision_id}/transitions` — история переходов
  ManagementDecision (`from_status`, `to_status`, `actor_user_id`, `actor_role`,
  `reason`, `created_at`); `approve`/`send`/`PATCH` принимают необязательный `reason`.

**Доступ G-B05/G-B06:** все новые маршруты — под `AUTH_GUARDED` (JWT + членство
в проекте; чужой проект/объект → 404, без токена → 401). Чтения предложений,
`decision-journal` и `transitions` — любому участнику; `run` и
`goals|decisions|rfis/proposals/reject` — по `ROLE_GUARD` (OBSERVER → 403);
`agents/rfi/proposals/confirm|reject` и ручной `POST /api/rfis/{rfi_id}/escalate` —
только `GIP`/`ADMIN` (остальные роли → 403).

### GET /api/ready (деплой 25.12.2026, VPS <SERVER_HOST>)

Readiness-check для мониторинга: `200` с
`{"status":"ok","checks":{"db":"ok","storage":"ok","llm":"ok|down"}}`,
когда БД и хранилище доступны; `503` и `status:"unavailable"`, если
упала БД или проверка записи в хранилище. Статус LLM справочный и не
переводит сервис в `503` (пилот может работать без LLM).
В `APP_ENV=prod` маршруты `/api/docs`, `/api/redoc` и `/api/openapi.json`
не публикуются (`404`); в dev они остаются.

**Конец API.md.**
## 24. Приём конверта К4/К5 ред. 2.7 (ветка `feat/spine-k4-k5-new-contract`)

Ветка `feat/spine-k4-k5-new-contract`; СОД отдаёт оба обмена по схемам §4.1/§4.2
контракта ред. 2.7 — приёмник читает новый конверт целиком.

Признак новой формы **один** для обоих контрактов (`is_revision_27_form`):
в конверте есть `summary` **или** строки факта (`cycles[]` у К4,
`presentations[]` у К5). Конверт прежней формы — без `summary` и без строк.

`StageProgressRead` (снимок факта К3/К4/К5) получил три поля-проекции принятого
ответа (`raw`): `summary` — `summary` конверта (К4: сводка скорости
`cycles_total`/`cycles_accepted`/`increments_count`/`accepted_increments_count`/
`unassigned_cycles`/`norm_hours_cycles_with_acceptance`/
`norm_hours_per_accepted_cycle`/`approximation`/`basis`; К5: счётчики
`presentations_*` и `increments_*`), `cycles` — строки `cycles[]` К4,
`not_implemented_fields` — имена величин из `not_implemented[]`.

Семантика состояний (`data_state`, он же `completeness.state`):

- `complete` — `not_implemented[]` пуст **и** ядро данных на месте (`cycles[]`
  и/или `summary` у К4; `presentations[]` у К5): весь объявленный предмет
  отдаётся; `summary.approximation: true` **не** делает снимок частичным (это
  база расчёта, §4.3 п. 2) — оговорка видна в `completeness.approximation`/
  `reason`. Необъявленные не-ядерные группы (burn-up, прогноз, отклонение)
  перечисляются в `reason` и в `completeness.missing`, а не молчат;
- `partial` — есть `not_implemented[]`; причина собирается из `field`+`reason`
  (`completeness.not_implemented_fields`), объявленное не считается
  отсутствующим. Сюда же попадает конверт без ядра данных (`cycles[]`/
  `summary` нет и в `not_implemented[]` это не объявлено) — неполный набор не
  выдаётся за `complete`;
- `empty` — данных по этапу нет (нет циклов/предъявлений, счётчики нули):
  «данных ещё нет», а не «нулевая скорость»;
- `not_implemented` — состояние конверта прежней формы (без `summary` и без
  строк) с объявленным `not_implemented`.

Пустой `not_implemented: []` — контрактное «весь предмет отдаётся»: маркером
не считается, `completeness.not_implemented` = `false` (§4.3 п. 2).

Правило: приёмник не достраивает отсутствующее (§4.3 п. 5) — burn-up, прогноз и
отклонение из `cycles[]` не выводятся.

## 25. Планирование исполнителей по разделам (ветка `feat/executors-planning`)

Решение владельца (дословно): «скорость считается на основании объема работ,
далее в ГИП она должна сопоставляться с договорными сроками и вычисляется
количество исполнителей, оно спускается Руководителям разделов и они
определяют, какая часть работ будет выполнена собственными силами, а какая
должна быть отдана на субподряд».

Модуль: `backend/src/adapters/api/routes/executor_plans.py`; сервис —
`domain/services/section_executor_plan_service.py`; формула —
`domain/services/executor_demand_service.py` (домен без I/O).

### Формула расчёта (прозрачная и объяснённая)

```
V_remaining = max(0, V_total − V_accepted)     # остаток объёма, чел.-ч
D           = рабочих дней (Пн–Пт) в [max(начало_этапа, сегодня), окончание]
H_avail     = D × H_day                        # часы одного исполнителя, H_day = 8
N_req       = ceil(V_remaining / H_avail)
```

- `V_total`/`V_accepted` — факт К4: `stage_progress.burnup[].total_norm_hours` /
  `accepted_norm_hours` (последний снимок К4 по `received_at`), ключ — `section_code`;
- делитель — **договорный срок** релиз-этапа К2
  (`release_stages.planned_start_date`/`planned_end_date`), а не историческая
  скорость СОД: в К4 нет нормо-часов в день, а требуемая средняя скорость и есть
  «объём / срок»; `forecast_acceptance_date` К4 отдаётся **справкой** для сверки
  с договорным сроком и в расчёте не участвует;
- остаток, а не полный объём (принятое уже не требует людей), округление вверх
  (дробного исполнителя не бывает, «хватит 2.1 человека» — планирование
  заведомой просрочки);
- производственного календаря (праздники, переносы) в проекте нет — исключаются
  только выходные: это ограничение модели, а не недосмотр;
- `N_req = 0` означает «работ не осталось» (`V_remaining = 0`), это **не**
  «нет данных».

Нехватка данных — состояние `not_available` с причиной, а не ноль:

| `reason` | Когда | Что всё же отдаётся |
|---|---|---|
| `no_contract_dates` | у этапа не заполнены `planned_start_date`/`planned_end_date` | объём, если он есть |
| `no_volume` | в снимке К4 нет строки burn-up раздела (или К4 не принимался) | срок: `working_days`, `planned_end_date` |
| `deadline_expired` | рабочих дней в сроке не осталось (`D = 0`) | объём, `working_days = 0` |

### GET /api/projects/{project_id}/executor-plans?release_stage_id=

Карточки разделов: объём, срок, расчёт людей, принятое решение и **объяснение
формулы подстановкой** (`explanation` — строка вида «объём 800 ч − принято 0 ч
= 800 ч; рабочих дней 5 × 8 ч = 40 ч на исполнителя; 800 / 40 = 20 (округление
вверх) → требуется исполнителей: 20»).

`200`:

```json
[{
  "release_stage_id": "…", "project_section_id": "…", "section_code": "АР",
  "section_name": "Архитектурные решения", "section_order": 1,
  "demand": {
    "state": "available", "reason": null, "reason_text": null,
    "norm_hours_total": "800.00", "norm_hours_accepted": "0.00",
    "norm_hours_remaining": "800.00", "working_days": 5,
    "hours_per_day": "8.00", "available_hours": "40.00",
    "required_executors": 20,
    "planned_start_date": "2027-03-01", "planned_end_date": "2027-03-05",
    "counted_from": "2027-03-01"
  },
  "decision": {
    "id": "…", "own_hours": "100.00", "subcontract_hours": "40.00",
    "norm_hours_volume": "800.00", "unassigned_hours": "660.00",
    "required_executors": 20, "decided_by": "…", "decided_at": "…"
  },
  "own_executors": 3, "subcontract_executors": 1,
  "forecast_acceptance_date": "2027-03-09",
  "can_edit": true,
  "explanation": "Раздел АР: объём 800 ч − принято 0 ч = 800 ч; …"
}]
```

`decision = null` — решения ещё не было. `own_executors`/
`subcontract_executors` — те же часы в людях (та же арифметика `ceil`), чтобы
руководитель видел свои числа в шкале требования ГИПа.

**Кто что видит.** ГИП / руководитель организации / администратор — все разделы
проекта; участник проекта с ролью `group_lead` — только свои дисциплины
(`project_member_sections`); остальные — `403`. Новых ролей не вводится:
«руководитель раздела» — это участник проекта с дисциплиной.

Отказы: `401` без токена; `404` — этап не найден в этом проекте (чужой
неотличим от «нет»); `403` — актор не ГИП и не руководитель раздела.

**«ГИП проекта» — проектная привязка** `project_members.role_in_project = gip`
(как в `project_service.py`), а не глобальная роль: участник с глобальной
`group_lead` и проектной `gip` видит все разделы проекта. Глобальные
`GIP`/`ORG_HEAD`/администратор дают полный обзор поверх этого правила
(правка по аудиту 16.12.2026).

### PUT /api/projects/{project_id}/executor-plans

Тело: `release_stage_id`, `project_section_id`, `own_hours` (≥ 0),
`subcontract_hours` (≥ 0), необязательный `hours_per_day` (**1..24 ч**,
по умолчанию 8).

Правило: `own_hours + subcontract_hours ≤ norm_hours_volume` — по **полному**
объёму раздела, а не по остатку: свои силы и субподряд — части одного объёма,
который руководитель распределяет целиком. Проверка доменная
(`ensure_split_within_volume`) и в БД (`ck_section_executor_plans_within_volume`).
Повторная запись по паре «этап + раздел» — обновление, а не вторая строка
(`uq_section_executor_plans_stage_section`).

`hours_per_day` — норма рабочего дня, делитель формулы количества
исполнителей. Задаёт её **только ГИП проекта/руководитель организации/
администратор** (иначе `403`), а диапазон `1..24` проверяют и схема, и домен:
без верхней границы норма подделывала снимок `required_executors`
(`0.0001` ч → 2 000 000 человек и 500 на `smallint`). Расчёт, дающий больше
999 исполнителей, отвергается `422` — снимок не пишется.

`200` — карточка (как в GET). Отказы: `403` — раздел не его либо норму дня
задаёт не ГИП; `409` — сумма больше объёма, объём неизвестен (нет К4 по
разделу: тело корректно, проверять нечем) либо часы отрицательные (причина —
именно отрицательное значение); `422` — отрицательные часы по схеме, норма
дня вне `1..24` ч, расчёт больше 999 исполнителей.

### GET /api/projects/{project_id}/executor-plans/history?release_stage_id=&project_section_id=

История решений append-only, по образцу `task_status_history`: `action`
(`created`/`updated`), `old_*`/`new_*` часы, снимок `norm_hours_volume`,
`changed_by`, `changed_at` — от старого к новому. Отказы: `404` — этап/раздел
не найдены или решения ещё не было; `403` — раздел актору не виден.

**При истёкшем договорном сроке (`reason = deadline_expired`) число людей не
исчезает:** `required_executors` — оценка по исходному договорному окну
(`contract_working_days`), просрочка названа рабочими днями
(`overdue_working_days`) и в `reason_text`/`explanation`. `null` — числа нет
вовсе (в исходном окне рабочих дней не было). Причина
`result_out_of_range` — расчёт вне допустимого диапазона (`> 999`).

## G-B08 (P2): полный API-контур `ManagementDecision` + `ImplementationPlan`

Базовый префикс — `/api`; прежние маршруты (`GET /api/management-decisions`,
`GET /api/management-decisions/{id}`, `GET .../transitions`,
`POST .../approve`, `POST .../send`, `PATCH .../management-decisions/{id}`)
не менялись (кроме аддитивных полей ответа). Новые маршруты — в
`routes/release_stages.py`, под `AUTH_GUARDED` (JWT + `enforce_ownership`;
чужой проект/объект → `404`, тело гварда `"Объект не найден"`). Доступ к
проекту — по политике G-B07 (`can_access_project`): не-ADMIN проходит только
при заданной и совпадающей организации пользователя и проекта плюс членство
(`ORG_HEAD` своей организации — и без членства); `ADMIN` — глобально.
`ORG_HEAD` своей организации может читать решения и создать черновик
(`CREATE`/`UPDATE` по матрице), но план и переходы `approve`/`send`/`implemented`/
`verified` — только `GIP`/`ADMIN` (`403` иначе). Членство в проекте чужой
организации доступа не даёт (`404`), `organization_id = NULL` у не-ADMIN → `404`.
IDOR через `project_id`/`decision_id`/`plan_id` пути: `decision` и `plan`
обязаны принадлежать проекту из пути (`_decision_in_project`/`_plan_in_project`
→ `404`). Глобальные `GET/POST/PATCH /api/management-decisions…` проверяются
ветками `decision_id` того же гварда.

### Черновик решения (пишет участник с правом `CREATE`/`UPDATE`; `OBSERVER` → 403)

| Метод и путь | Назначение | Ответ |
|---|---|---|
| `POST /api/projects/{project_id}/management-decisions` | создать черновик | `201 ManagementDecisionRead` |
| `GET /api/projects/{project_id}/management-decisions?status=&release_stage_id=` | решения проекта (новые первыми) | `200 [ManagementDecisionRead]` |
| `PATCH /api/projects/{project_id}/management-decisions/{decision_id}` | правка черновика (только `proposed`, иначе `409`) | `200 ManagementDecisionRead` |

* `POST` тело: `release_stage_id`, `formulation` (10–1000), `basis`
  (`bi_slice|rule|llm_proposal`), `basis_ref` (≤300), `rationale` (≤4000),
  `proposal_id?`, `reason?`. Статус телом **не принимается** — создание
  всегда `proposed`; утверждение отдельное действие ГИП/ADMIN.
  `release_stage_id` чужого проекта/несуществующий → `400`.
* `proposal_id` (G-B06): если передан — в переходе создания и журнале есть
  `proposal_id`/`details.proposal_id`; отклонённое предложение решения → `409`;
  без `proposal_id` следа «из предложения» нет.
* `PATCH` тело (все поля необязательны, меняется только переданное):
  `formulation`, `rationale`, `basis`, `basis_ref`, `reason`. Текущий статус
  не `proposed` → `409`; `OBSERVER` → `403`; пустое изменение — `200` без
  записи журнала.
* Ответ `ManagementDecisionRead` дополнен `created_by` (аддитивно).

### План реализации (ведёт только ГИП/ADMIN; остальные роли → 403)

| Метод и путь | Назначение | Ответ |
|---|---|---|
| `POST /api/projects/{project_id}/management-decisions/{decision_id}/implementation-plans` | новая версия плана (`version = max+1`) | `201 ImplementationPlanRead` |
| `GET /api/projects/{project_id}/management-decisions/{decision_id}/implementation-plans` | версии плана (новые первыми) | `200 [...]` |
| `GET /api/projects/{project_id}/implementation-plans/{plan_id}` | план со строками | `200 ImplementationPlanRead` |
| `PATCH /api/projects/{project_id}/implementation-plans/{plan_id}` | правка `payload_version` (до передачи) | `200 ImplementationPlanRead` |
| `POST /api/projects/{project_id}/implementation-plans/{plan_id}/ready` | `draft → ready` (валидация следа) | `200 ImplementationPlanRead` |
| `POST /api/projects/{project_id}/implementation-plans/{plan_id}/items` | добавить строку | `201 ImplementationPlanItemRead` |
| `PATCH /api/projects/{project_id}/implementation-plans/{plan_id}/items/{item_id}` | правка строки | `200 ImplementationPlanItemRead` |
| `DELETE /api/projects/{project_id}/implementation-plans/{plan_id}/items/{item_id}?reason=` | удалить строку | `204` |

* План создаётся только у решения в статусе `approved`: `proposed`/`sent`/
  `implemented`/`verified` → `409`. Править план и строки можно только пока
  решение `approved`, а план `draft`/`ready`; после `send` (план `sent`) —
  `409`. Строка чужого плана/не найдена → `404`.
* Строка: `backlog_item_id` (элемент состава того же проекта и этапа),
  `plan_start_date ≤ plan_end_date`, `man_hours > 0`, `dod_criteria`
  (непустой список непустых строк), `priority` 1–5 | null, `order_index ≥ 0`;
  дубль `backlog_item_id` в плане → `409`. Нарушение доменных правил → `400`,
  схема тела → `422`.
* `ready`: пустой план/след → `400` («план пуст»); повторный `ready` или
  `ready` у уже переданного плана — `200` идемпотентно (без новой записи
  журнала). `ImplementationPlanRead`/`ImplementationPlanItemRead` дополнены
  `created_at`/`updated_at` (аддитивно).
* Версии плана привязаны к `management_decision_id` (→ проект/этап);
  строки ссылаются на `BacklogItem` (задача/работа с оценкой и сроком).
  Ответственных/связи с целями в модели плана нет — миграция не добавлялась.

### `send` идемпотентна (G-B08)

Повторный `POST /api/management-decisions/{id}/send` по уже переданному
решению (`sent`/`implemented`/`verified`) — `200 SpineSyncResult` с
`status="skipped"`, `k1_status="skipped"`, `k2_status="skipped"`,
`skipped=true`, диагностика «уже передано…». Вызовов СОД, нового перехода,
записи журнала и дубля плана нет. `approved` без плана/следа → `400`.

### Журнал G-B08 (кто/когда/основание/статус/результат)

* `status_transition` (`entity_type="management_decision"`): создание
  (`null→proposed`, `details.basis/basis_ref/rationale/proposal_id` при
  наличии), `approve` (`details.result="approved"`), `send` при K1 ok
  (`details.result="k1_ok"`, `k1_status`, `k1_call_key`, `plan_id`,
  `plan_version`), `mark_implemented` (`details.result="implemented"`,
  `plan_id`/`plan_version`), `mark_verified` (`details.result="verified"`).
  «Реализовано» без переданного плана (`plan.status=sent`) → `400`.
* План (G-B08): `entity_type="implementation_plan"`, `entity_id=plan.id`,
  действия `create_plan`, `update_plan`, `add_plan_item`,
  `update_plan_item`, `remove_plan_item`, `mark_plan_ready`; `details` —
  `management_decision_id`, `version`, `plan_status` + изменённые поля/итог.
  Черновик решения: `action="update_decision_draft"`, `details.changed`.
* `GET /api/management-decisions/{id}/transitions` дополнен полями
  `proposal_id`, `details` (аддитивно). Общий журнал —
  `GET /api/projects/{project_id}/decision-journal` (фильтры `entity_type`,
  `entity_id`, `action`, `proposal_id`, `limit`).

### Конкурентные изменения решения и плана (G-B08, блокировки)

Все изменяющие операции контура сериализуются блокировкой строки
`management_decisions` (`SELECT ... FOR UPDATE` + перечитывание атрибутов):
`approve`, `send`, `mark_implemented`, `mark_verified`,
`update_decision_draft`, `create_plan`, `update_plan`, `mark_plan_ready`,
`add/update/remove_plan_item`. Порядок захвата единый — решение → план →
строка плана. Проверка состояния и запись идут под одной блокировкой до конца
транзакции запроса; ждущий параллельный запрос после снятия блокировки видит
новый статус/версию. Поведение второго запроса прежнее по коду: неверный
статус перехода `approve`/`mark_implemented`/`mark_verified` → `400` (как у
последовательного повтора), правка черновика/плана после смены статуса →
`409` (`DecisionConflictError`), повторный `send` по переданному решению →
`200 skipped` без вызовов СОД/перехода/журнала. Дублей перехода, журнала,
строк плана и вызовов K1/K2 при гонке нет. `K2` на статус решения не влияет:
после успешной K1 отказ K2 (в т.ч. ошибка контура СОД) возвращается как
`k2_status="failed"` с диагностикой и не откатывает зафиксированный `sent`
(повтор K2 — штатный `/release-stages/{id}/sync`).

**Миграции G-B08 не требуется** (поля/связи существующих таблиц покрывают
контур). В интеграции G-B07×G-B08 (`feat/mpi-gip-p2-integrated`) единственный
Alembic head — `e0b7c1d2a3f4` (G-B07, после `d9e0f1a2b3c4`).

---

## Конструктор агентов СОД (К7) и сервисные инструменты GIP

change `gip-agent-builder-integration`, задачи 3.1–4.2 (ветка
`feat/agent-builder-integration`).

**BFF `/api/agent-builder/*`** — пользовательский JWT GIP (`get_current_user`),
доступ к проекту по `project_id` пути (`enforce_ownership`, нет доступа → 404
без вызова СОД), `ROLE_GUARD`:

| Метод | Путь (после `/api/agent-builder`) |
|---|---|
| GET | `/meta` — `{enabled, schema_version}` (без СОД) |
| GET, POST | `/projects/{project_id}/graphs` |
| GET, PUT | `/projects/{project_id}/graphs/{graph_id}` (`GET ?version=N`) |
| GET | `/projects/{project_id}/templates` |
| POST | `/projects/{project_id}/validate` |
| POST, GET | `/projects/{project_id}/runs` (POST: `Idempotency-Key` обязателен) |
| GET | `/projects/{project_id}/runs/{run_id}` |
| GET | `/projects/{project_id}/runs/{run_id}/events?after_seq=N` |
| GET | `/projects/{project_id}/runs/{run_id}/trace` |
| POST | `/projects/{project_id}/runs/{run_id}/cancel` |
| POST | `/projects/{project_id}/runs/{run_id}/resume` (`{decision, data?, comment?}`) |

Сервер подставляет `project_external_id` (из `SOD_AGENT_BUILDER_PROJECT_MAP`),
`actor_external_id` (UUID пользователя), `on_behalf_of` (email/имя); подмена
из тела → 422. Сервисный токен СОД в ответы не попадает. Маппинг ошибок СОД:
401/403 → 403 `agent_builder_forbidden`; 404 → 404 `agent_builder_not_found`
(`sod_code`); 422 → 422 `agent_builder_validation_error` (`issues[]`);
409 → 409 `agent_builder_conflict` (`sod_code`, `reason`); таймаут → 504
`agent_builder_timeout`; недоступность/выключенная интеграция → 503
`agent_builder_unavailable` / `agent_builder_disabled`; проект без привязки →
409 `project_not_bound` без вызова СОД.

**Сервисные инструменты GIP** (`/api/agent-gateway/agent-tools/*`; только
сервисный JWT HS256, пользовательский JWT → 401; scopes
`agent-tools:project:read`, `agent-tools:tasks:read`,
`agent-tools:tasks:write`, `agent-tools:rfi:read`; проект вне привязки → 404):

| Метод | Путь (после `/api/agent-gateway/agent-tools`) | Scope |
|---|---|---|
| GET | `/projects/{project_id}` | `agent-tools:project:read` |
| GET | `/projects/{project_id}/tasks` | `agent-tools:tasks:read` |
| GET | `/projects/{project_id}/tasks/{task_id}` | `agent-tools:tasks:read` |
| GET | `/projects/{project_id}/rfis/overdue` | `agent-tools:rfi:read` |
| POST | `/projects/{project_id}/tasks` | `agent-tools:tasks:write` |
| PATCH | `/projects/{project_id}/tasks/{task_id}` | `agent-tools:tasks:write` |

Пишущие вызовы: обязательны `approval_id` в теле и `Idempotency-Key` (нет →
422); повтор ключа с тем же телом → сохранённый ответ без дубля, с другим
телом → 409; удаления нет (405). Аудит — `agent_tool_audit` (кто/что/проект/
approval_id/статус, без секретов), миграция `b1c2d3e4f5a6`. Полные схемы,
примеры, семантика идемпотентности и выпуск сервисного токена —
[`docs/AGENT_BUILDER_INTEGRATION.md`](../AGENT_BUILDER_INTEGRATION.md).
Переменные окружения: `SOD_AGENT_BUILDER_ENABLED`, `SOD_BASE_URL`,
`SOD_AGENT_BUILDER_TOKEN`, `SOD_AGENT_BUILDER_SCOPES`,
`SOD_AGENT_BUILDER_TIMEOUT_SECONDS`, `SOD_AGENT_BUILDER_MAX_ATTEMPTS`,
`SOD_AGENT_BUILDER_BACKOFF_BASE_SECONDS`, `SOD_AGENT_BUILDER_BACKOFF_MAX_SECONDS`,
`SOD_AGENT_BUILDER_COMPANY`, `SOD_AGENT_BUILDER_PROJECT_MAP`.

**Потребитель BFF — фронтенд GIP (волна 2.4B, задачи 5.4–5.6):** новых
маршрутов не добавлено. Вкладка «Агенты» — `frontend/src/pages/AgentBuilderPage.tsx`
(маршрут `/projects/:projectId/agents`), транспорт — `frontend/src/api/agentBuilderApi.ts`
(`apiClient` GIP), адаптер `EditorApi` ядра `@sod/agent-builder-editor` —
`frontend/src/lib/agentBuilderAdapter.ts` (маппинг на перечисленные выше BFF-
маршруты, 409 `version_conflict` → выбор «Загрузить актуальную версию / Сохранить
как новую», 422 `invalid_graph` → `issues[]` с подсветкой узла/поля без потери
введённых данных). Доступ к проекту — существующий `GET /api/projects/{id}` до
первого запроса в `agent-builder/*`. Подробности и таблица соответствия —
[`docs/AGENT_BUILDER_INTEGRATION.md`](../AGENT_BUILDER_INTEGRATION.md) §6.

---

## CDE-tracker (change `cde-tracker`, ветка `feat/cde-tracker`)

Учёт замечаний рабочей документации (РД), план выдачи комплектов, аналитика и
экспорт. API — под существующей аутентификацией и ролями ГИП-Ассистента (Q4),
роутер `prefix="/api/cde"` под `dependencies=[*AUTH_GUARDED, *ROLE_GUARD]`:
`project_id` пути проверяется на владение (нет доступа → 404), `OBSERVER` —
только чтение (запись → 403).

**Маршруты (после `/api/cde`):**

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/meta` | `{enabled, source, ready, sync_enabled}` — без данных проекта и без сети |
| POST | `/projects/{project_id}/sync?mode=incremental\|full` | Ручной запуск синхронизации; итог в `cde_sync_log`; адаптер не настроен/выключен → 503 |
| GET | `/projects/{project_id}/sync/log?limit=` | Журнал синхронизаций (1–200, по умолчанию 50) |
| GET | `/projects/{project_id}/comments` | Реестр замечаний: фильтры + серверная пагинация и сортировка |
| GET | `/projects/{project_id}/filters` | Справочники каскада, статусов и категорий для фильтр-бара |
| GET | `/projects/{project_id}/analytics/summary` | Сводка по проекту (5 секций) |
| GET | `/projects/{project_id}/analytics/dynamics?date_from=&date_to=` | Динамика по месяцам (поступление / ответ / закрытие) |
| GET | `/projects/{project_id}/analytics/authors?limit=` | Авторы замечаний: ТОП (1–200, по умолчанию 30) |
| GET | `/projects/{project_id}/analytics/deadlines` | Сроки ответов и группы статусов листов |
| PATCH | `/projects/{project_id}/comments/{comment_id}/category` | Категория замечания (optimistic locking), тело `{category, version}`; 409 — конфликт версий |
| GET | `/projects/{project_id}/plan/overview` | План выдачи: общая таблица комплектов и числа бубликов |
| GET | `/projects/{project_id}/plan/sheets` | План выдачи: детальный план по листам комплекта за период |
| GET | `/projects/{project_id}/plan/export` | План выдачи: выгрузка детальной таблицы за период (Excel) |
| GET | `/projects/{project_id}/plan/template?kind=kits\|drawings` | Шаблон ведомости (Excel): комплектов или чертежей |
| POST | `/projects/{project_id}/plan/upload/kits` | Загрузка ведомости основных комплектов (multipart `files[]`, `replace`); ошибка формата → 422 |
| POST | `/projects/{project_id}/plan/upload/drawings` | Загрузка ведомостей чертежей (multipart `files[]`, `default_kit`) |
| PATCH | `/projects/{project_id}/plan/due-dates` | Сроки готовности комплектов, тело `{changes: {"<код>": "YYYY-MM-DD" \| null}}` |
| DELETE | `/projects/{project_id}/plan` | Очистить план (комплекты и чертежи) |
| GET | `/projects/{project_id}/plan/upload-log?limit=` | Журнал загрузок ведомостей (1–200, по умолчанию 30) |
| POST | `/projects/{project_id}/plan/update-statuses` | «Обновить статусы» во внешнем Excel (multipart `file`); ответ — xlsx, заголовок `X-Cde-Plan-Summary` |
| GET | `/projects/{project_id}/export/comments?fmt=xlsx\|pdf` | Экспорт замечаний по фильтрам; `limit` 1–100000 (по умолчанию 20000) |
| GET | `/projects/{project_id}/export/summary?kind=discipline\|complex&fmt=` | Экспорт сводки (по дисциплинам/комплектам), учитывает фильтры |
| GET | `/projects/{project_id}/export/analytics?kind=authors\|dynamics\|lagging&fmt=` | Экспорт аналитики (авторы / динамика / топ просрочек) |
| GET | `/projects/{project_id}/export/report?kind=discipline\|all&discipline=` | Форматированный XLSX (`xlsx_builder`); `kind=all` — сводная книга, `kind=discipline` — книга комплектов дисциплины; пустой проект / неизвестная дисциплина → 400 |

**Параметры реестра (`GET /comments`):** `page` (≥1, по умолчанию 1),
`page_size` (1–200, по умолчанию 50), `sort`
(`id|created|status|author|complex|category|sheet_number`, по умолчанию `id`),
`order` (`asc|desc`, по умолчанию `asc`). Неизвестное поле `sort` молча даёт
сортировку по `id`.

**Фильтры (query, повторяющиеся параметры — массивы):**
- `CdeCommentFilters` (реестр и аналитика): `discipline[]`, `section[]`,
  `location[]`, `complex[]`, `marka`, `status[]` (alias параметра; в модели —
  `remark_statuses[]`), `sheet_group[]`, `category[]`, `q` — поиск по тексту с
  нормализацией гомоглифов (`normalize_homoglyphs`).
- `CdePlanFilters` (план выдачи): `discipline[]`, `section[]`, `location[]`,
  `complex[]`, `marka`, `kit_status[]`, `only_dated`; для `overview`, `sheets`
  и `export` — ещё `date_from`/`date_to`.

**Ошибки:** `fmt` вне `xlsx|pdf` (или `kind` вне допустимых значений) — 422
(валидация FastAPI); `ExportError` (некорректная комбинация фильтров/формата,
пустой проект) — 400 с человеческим `detail`, без traceback (stack trace — в
логах backend); `PlanUploadError` — 422; 409 — только конфликт версий
категории (`PATCH .../category`, версия `category_version` уходит в теле;
успех возвращает `category_version + 1`).

**Окружение CDE-tracker (`.env.example`):** `CDE_ENABLED=false` (fail-closed),
`CDE_SOURCE=vitrocad|streamcad`, `CDE_STREAMCAD_ENABLED`, `CDE_STREAMCAD_SCOPES`,
`CDE_SYNC_ENABLED`, `CDE_SYNC_CRON`, `CDE_SYNC_FULL_ON_START`,
`CDE_SYNC_PROJECT_IDS` (UUID проектов ГИП через запятую),
`CDE_IMPORT_SQLITE_PATH`; источник Витрокад — `VITRO_USER`, `VITRO_PASSWORD`,
`VITRO_BASE_URL`, `VITRO_VERIFY_SSL`, `PROJECT_CODE`, `PROJECT_NAME`,
`PROJECT_NAME_SHORT` (те же подключения, что были в vitro-tracker).

**Фронтенд:** страница `/projects/:id/cde` (`frontend/src/pages/CdeTrackerPage.tsx`),
вкладки `?tab=registry|plan|summary|dynamics|authors|deadlines|management`;
фильтры, `sort`, `order` и `page` хранятся в URL. Экспорт — кнопки Excel/PDF на
вкладках и «Форматированный отчёт» в шапке (`frontend/src/components/cde/CdeExportButtons.tsx`).
Инструкция пользователя — [`docs/CDE_TRACKER_GUIDE.md`](../CDE_TRACKER_GUIDE.md).
Таблицы БД — [`DATABASE.md`](DATABASE.md) §2.51.

---

**Конец API.md.**
