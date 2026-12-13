# Аудит ветки `feat/premise-notified` — признак `Premise.notified`

**Репозиторий:** `C:\Users\abelo\GIP-Assistant\gip-assistant`
**Ветка:** `feat/premise-notified`, база `main` = `cc7d497`
**Коммиты:** `47db585` (домен/БД/API), `ac8bde8` (тесты), `96c9b62` (фронт)
**Дата аудита:** 17.12.2026
**Роль:** аудитор (код не менялся, БД не пересоздавалась, чужие untracked не тронуты)

---

## 0. Исходное состояние (проверено до чтения вывода)

| Что | Факт |
|---|---|
| `git branch --show-current` | `feat/premise-notified` |
| `git rev-parse main` | `cc7d497a7331f0846da3a9789079c8bded4fdf64` — совпало |
| `git log --oneline -3` | `96c9b62`, `ac8bde8`, `47db585` — совпало |
| Чужие untracked | `.dsh/`, `frontend/src/lib/utils.ts`, `gip-assistant_plan_waves_M1-M5.md` — **не тронуты** |
| `alembic current` | `b8d2f0a1c3e7 (head)` — миграция накатана |
| `alembic heads` | одна голова `b8d2f0a1c3e7` |
| `alembic history -r a7c1e9d4b2f8:head` | `a7c1e9d4b2f8 -> b8d2f0a1c3e7 (head), add notified to premises` |

**Прогоны (фактические, этот аудит):**

| Проверка | Результат |
|---|---|
| `pytest backend/tests/ -q` | **2033 passed**, 0 failed, 3 warnings (193,61 с) |
| `ruff check backend/` | **23** ошибки — ровно базовая линия, новых нет |
| `npx tsc --noEmit` (frontend) | чисто (пустой вывод) |
| `npm run build` | успешно, `✓ built in 2.90s` (предупреждение о размере чанка — прежнее) |
| `alembic heads` / `current` | одна голова, БД на голове |

---

## 1. Достижимость `requires_check` в живом потоке — **достижим, сквозной путь подтверждён**

Цепочка прочитана по коду целиком (не по отдельным функциям):

1. `PATCH /api/premises/{id}` → `routes/premises.py:146` `service.update(...)` (единственный вход правки).
2. `PremiseService.update` (`premise_service.py:106-108`) — `changed_fields` непусто ⇒ `premise.notified = False`
   **до** `repo.save` (строка 110), то есть вердикт и запись не расходятся.
3. Персистентность: `premise_repository.py:63` (`_to_domain`: `notified=model.notified`) и `premise_repository.py:88`
   (`_to_model`: `notified=domain.notified`); колонка `models/premise.py:52`; миграция накатана (`alembic current` = head).
4. Ответ API: `PremiseRead.notified` (`dto/premise.py:92`), роут возвращает `PremiseRead` (`premises.py:156,180`).
5. Правка доказательства ⇒ `_sync_dependent_goals` (`premise_service.py:156-196`) ставит цели `changed_silently`
   (`verdict_after_evidence_change`, устойчиво по M-2).
6. `POST /api/premises/{id}/acknowledge` (`premises.py:159-180`) → `acknowledge_change` (`premise_service.py:118-140`)
   → `notified=True` (+save) → `_sync_dependent_goals_after_acknowledgement` (`:198-227`) →
   `verdict_after_acknowledgement` (`verdict_staleness.py:123-141`): `CHANGED_SILENTLY → REQUIRES_CHECK`, прочие — `None`.
7. Видимость: `GoalRead.verification_status` (DTO целей) отдаёт `requires_check`; фронт `GoalCard.tsx:26`
   «Требуется проверка»; `useAcknowledgePremise` (`usePremises.ts:52-66`) инвалидирует `["goals", projectId]`
   и `["goal"]` — ключи совпадают с `useGoals` (`useGoals.ts:6`) и `useGoal` (`useGoals.ts:14`), префиксное
   совпадение `["goal"]` покрывает `["goal", id]`. Бейдж и кнопка — `PremiseCard.tsx:70-73,105-116`,
   проброшены из `PremisesPage.tsx:124` (`onAcknowledge`).

**Вывод:** `requires_check` достижим в живом потоке, переход виден и в API, и в UI. Цепочка не «висит» на
неиспользуемом параметре правила — сигнатура `verdict_after_evidence_change` действительно не менялась
(`git diff` подтверждает). **Но** доказательство достижимости опирается на тесты с in-memory репозиториями
(см. п. 5.3) — кругового прогона «HTTP → живой ORM → БД → HTTP» нет.

Мелкая асимметрия UI: `useUpdatePremise` (`usePremises.ts:36-50`) инвалидирует только `["premise", id]`,
поэтому после правки `data` через форму список `["premises", projectId]` и цели не перезапрашиваются —
новый бейдж «Изменено без уведомления» и `changed_silently` в карточке цели появятся не сразу
(у `useAcknowledgePremise` набор инвалидаций полный). Хук не входит в диff ветки, но именно он определяет
видимость нового признака.

---

## 2. Логика `acknowledge`: порядок операций и обход сигнала

### 2.1 Идемпотентность — реализована, но через ранний выход, и это не «ремонт», а «игнор»

`premise_service.py:134-135`:

```python
if premise.notified:
    return premise
```

Повторный вызов безопасен (тест `test_acknowledgement_is_idempotent`). Но ранний выход означает: **если флаг
уже `true`, а цель всё ещё в `changed_silently`, ознакомление сигнал не снимет никогда**. Состояние
«`notified=true` + цель `changed_silently`» достижимо минимум двумя путями:

- **миграция** (см. п. 4): у всех существующих строк `notified=true` по `server_default`, а цели, попавшие в
  `changed_silently` до ветки, остаются в нём;
- **создание цели** с явным статусом: `GoalCreate` наследует `GoalSchema` с полем
  `verification_status` (`dto/goal.py:21,26`) — клиент может создать цель сразу в `changed_silently`;
  (`GoalUpdate` статус не принимает — `dto/goal.py:35-46`, — то есть через PATCH это не воспроизводится).

Серьёзность: **важно**. Рекомендация: синхронизацию целей выполнять **всегда**, а не только при смене флага
(правило идемпотентно: для не-`changed_silently` целей возвращает `None`), либо добавить отдельный
согласующий вход (`POST /goals/{id}/reconcile`-подобный). Запись `save` можно оставить под условием.

### 2.2 «Ознакомиться с изменением, которого ещё не было» — невозможно

Порядок операций корректен: флаг `False` ставит **только** правка `data` (`premise_service.py:106-108`),
`acknowledge` только возвращает `True`. Ознакомление по неизменённой вводной — no-op (ранний выход),
цели не трогаются. Обратный порядок (acknowledge → PATCH) тоже безопасен: PATCH снова ставит `False`,
цель из `requires_check` по правилу `verdict_after_evidence_change` не понижается (возвращает тот же статус,
`premise_service.py:185` пропускает запись).

### 2.3 «Закрыть сигнал без реального ознакомления» — да, два способа

**(а) Частичное ознакомление в многосвязной цели.** `_sync_dependent_goals_after_acknowledgement`
(`premise_service.py:198-227`) снимает `changed_silently` с цели, как только ознакомлена **одна** из
связанных вводных, и **не проверяет** флаги остальных вводных цели (`premise_ids` не обходятся).
Сценарий: цель `G confirmed` опирается на `A` и `B`; правят `B` (→ `G changed_silently`), затем правят `A`
и нажимают «Ознакомлен» у `A` ⇒ `G` уходит в `requires_check`, хотя молчаливое изменение `B` ещё никем не
принято. Самый сильный сигнал («изменено молча ⇒ остановись и выясни», DOMAIN.md §4.4) на уровне цели гаснет.
Серьёзность: **важно** (ослабление сигнала, не потеря данных: цель всё равно не `confirmed`).
Рекомендация: снимать сигнал, только если у **всех** вводных цели `notified=true` (нужен доступ к
`premise_ids` ⇒ либо `PremiseRepository` в `PremiseService` (сейчас есть только `repo`/`goal_repo` — он есть,
`self._repo.list_by_project` подойдёт), либо проверка `notified` по каждой `pid`).

**(б) Нет следа действия.** `acknowledge_change` не пишет ни строки лога при отсутствии затронутых целей:
единственный `logger.info` — внутри `_sync_dependent_goals_after_acknowledgement` (`:220`), и он не
срабатывает, если целей нет / `goal_repo is None`. DOMAIN.md §, строка 144 («каждое действие системы имеет
след (лог)») требует обратного. Серьёзность: **важно** (аудит-трейл у действия, закрывающего сигнал).
Рекомендация: логировать `acknowledge_change` безусловно; в перспективе — `notified_at`/`notified_by`
(сейчас нельзя ответить, кто и когда ознакомился, — по `notified: bool` этого не восстановить).

### 2.4 Права на закрытие сигнала

Роут под `router = APIRouter(..., dependencies=[*AUTH_GUARDED, *ROLE_GUARD])` (`premises.py:41-45`),
изоляция проекта — по имени параметра `premise_id` (`enforce_ownership`), операция берётся из HTTP-метода
(`access.py:702-707`, `POST`), гейт fail-closed. То есть право «ознакомить» = право записи в проект; отдельного
права на закрытие сигнала нет. Это не дефект, но решение неявное — стоит зафиксировать в API.md
(сейчас там сказано лишь «`403` — роли без права записи»).

---

## 3. `notified=false` на всех путях изменения `data` — **покрыто, пропусков не найдено**

Проверено перебором, а не по описанию:

- Все роуты вводных: `routes/premises.py` — create (`:73`), list (`:105`), get (`:118`), patch (`:136`),
  acknowledge (`:164`), delete (`:188`), upload (`:206`), download file (`:258`). **Массовых обновлений нет.**
- Порт репозитория (`ports/repositories.py`, `PremiseRepository`) — только `get_by_id`, `list_by_project`,
  `list_by_source_goal`, `save`, `delete`. Bulk-методов нет.
- Единственные места, где код в `backend/src` конструирует/сохраняет вводную: `premise_service.py:70`
  (создание, `notified` по умолчанию `True` — верно), `:110`, `:138`.
- Прочие сервисы (`goal_service`, `goal_proposal_service`, `rule_based_goal_validator`,
  `similarity_matrix_service`, `decision_service`, `backlog_item_service`, `project_standard_service`,
  `access.py`) вводные **только читают**. `entity_service.py:82` пишет `entity.data` — другая сущность
  (`Entity`), не `Premise`.
- В `gip-mcp-gateway` и `backend/src/adapters/external_api` записи вводных нет (шлюз ходит через HTTP API).

**Остаточный риск (структурный):** инвариант «правка `data` ⇒ `notified=false`» живёт только в
`PremiseService.update`. Любой будущий код, дергающий `repo.save(premise)` напрямую, тихо его обойдёт.
Рекомендация: перенести инвариант в домен (`Premise.set_data()` / проверка в репозитории) — тогда дыра
невозможна по построению. Серьёзность: **предложение** (сейчас дыры нет).

---

## 4. Миграция `b8d2f0a1c3e7`: семантика `DEFAULT true NOT NULL`

Механика корректна: аддитивно (`ADD COLUMN`), `server_default=sa.text("true")` без backfill и без переписи
строк, `downgrade` — `DROP COLUMN` (обратимо, доказательства не затрагиваются). Одна голова, БД на голове.

**Семантика для существующих строк — вопрос, и ответ не «безусловно верно»:**

- `true` означает «непокрытых изменений нет». Для строк, по которым правок не было, это верно.
- Но в базе на момент накатки **могли уже быть** цели в `changed_silently` (статус введён предыдущей веткой
  `feat/validator-agent`), чьи вводные правились до появления колонки. Для них `notified=true` —
  утверждение, которое система не проверяла, и (вместе с п. 2.1) **новый вход не может их закрыть**:
  бейдж/кнопка не показываются (`PremiseCard.tsx:70,105` — только при `notified === false`), остаётся лишь
  `POST /goals/{id}/validate`.
- Данные при этом не портятся: сигнал на уровне цели жив, противоречия «`notified=true` и одновременно
  непокрытое изменение» система не создаёт — она просто не знает о старых изменениях.

Вердикт по пункту: **допустимо как «не знаем прошлого — считаем покрытым»**, но это должно быть записано
явно (в миграции сказано «изменений по ним ещё не было» — это утверждение, а не факт). Опциональный
backfill, закрывающий дыру: `UPDATE premises SET notified = false WHERE id IN (SELECT premise_id FROM goal_premises
WHERE goal.verification_status = 'changed_silently')` — решение владельца (затрагивает исторические данные).
Серьёзность: **важно** (семантика + достижимость для исторических целей), **не** блокер.

Замечание по сопровождению: в модели колонка объявлена без `server_default` (`models/premise.py:52`,
только клиентский `default=True`), а в БД `server_default` есть — ближайший `alembic revision --autogenerate`
может предложить «drop server_default» как дрейф. Прецедент такой схемы в проекте уже есть
(`25cd82ea2cf7_add_is_complex_to_tasks.py:28`), поэтому это **предложение**, а не дефект: либо добавить
`server_default=sa.text("true")` в модель, либо зафиксировать расхождение как принятое.

---

## 5. Прочее по фокусам

### 5.1 `m-1` не зафиксирован молча — подтверждено

`verdict_after_evidence_change` (`verdict_staleness.py:110-121`) по-прежнему возвращает `REQUIRES_CHECK`
для всех не-`confirmed` статусов, включая `not_confirmed`; `git diff cc7d497..96c9b62` по этой функции
не содержит изменения логики. Новое правило `verdict_after_acknowledgement` переводит **только**
`changed_silently`; параметризованный тест фиксирует `NOT_CONFIRMED → None`
(`test_premise_notified_flow.py:199-214`), а `API.md` (§1.2) прямо пишет, что `not_confirmed → requires_check`
этим шагом не затронут и решается владельцем. Молчаливого решения нет. **OK.**

### 5.2 Fail-open умолчания (три штуки подряд)

`Premise.notified: bool = True` (`entities/premise.py:52`), `notified: Mapped[bool] = ... default=True`
(`models/premise.py:52`), `PremiseRead.notified: bool = True` (`dto/premise.py:92`). Смысл «`true` = непокрытых
изменений нет» означает: **забыли заполнить поле — значит «ознакомлен»**. Именно тот класс ошибки, который
признак призван ловить, будет выглядеть как «всё хорошо». Рекомендация: в DTO сделать поле обязательным
(убрать `= True`) — тогда пропуск поля падает на первом же тесте. Серьёзность: **предложение**
(поведение корректно, риск — на будущее).

Дополнительно: у `Revision` одноимённое поле имеет **противоположную полярность** (`notified=False` по
умолчанию = «не уведомил»), у `Premise` — `True` = «нет непокрытых изменений». Два разных смысла у одного
имени в двух сущностях легко перепутать в отчётах. Рекомендация — либо переименовать (`change_acknowledged`),
либо явно описать инверсию в DOMAIN.md.

### 5.3 Тесты: сквозной путь идёт по фейкам, маппинг `notified` не покрыт

`test_premise_notified_flow.py` поднимает `FastAPI` с живым роутером и живым гвардом, но репозитории —
in-memory (`InMemoryPremiseRepository`/`InMemoryGoalRepository`, `:62-107`), а `get_db_session` подменён
`AsyncMock()` (`:168`). Значит:

- маппинг `notified` в `premise_repository.py:63,88` **не проверяется** ни этим тестом, ни
  `test_premise_mapping.py`/`test_premise_repository.py` (они в диff не входили) — при ошибке в маппинге
  сквозной тест остался бы зелёным;
- утверждение «сквозной путь» в отчёте исполнителя точнее звучит как «сквозной по слоям HTTP→сервис→фейк»,
  без БД.

Серьёзность: **важно** (качество доказательства достижимости, не дефект кода). Рекомендация: 1−2 теста
round-trip через `SqlAlchemyPremiseRepository` на живой сессии (`save` → `get_by_id` → `notified`), плюс
параметризация `test_ownership_routes.py` новым путём `POST /api/premises/{premise_id}/acknowledge`
(сейчас статические списки покрытия в `test_ownership_routes.py:186-233` не обновлены; изоляция работает —
за счёт имени параметра `premise_id`, — но тестом не закреплена; `test_auth_coverage` только считает операции).

### 5.4 Документация

- `docs/context/API.md` (§1.2), `docs/context/DATABASE.md` (запись 17.12.2026), `docs/context/TASKS.md` —
  обновлены корректно и по делу, число эндпоинтов 159→160 совпадает с `test_auth_coverage` (117→118 операций).
- **`docs/context/DOMAIN.md` не обновлён** — а это по AGENTS.md «главный документ проекта». Строки 531-534
  до сих пор утверждают: сигнал `changed_silently` снимает «перепроверка вердикта (`POST /goals/{id}/validate`)»,
  и не упоминают ознакомление как второй вход. Расхождение «документ ⟷ код» у **доменного правила**, а не у
  API-справочника. Серьёзность: **важно** (правило домена описано неполно). Исправление — абзацем в §4.4/§5.4
  DOMAIN.md: «снимает перепроверка вердикта **либо** ознакомление с изменением
  (`POST /api/premises/{id}/acknowledge`, `notified`), переводящее цель в `requires_check`».

---

## 6. Итоговый список находок

Формат: `<файл>:<строка>` / проблема / серьёзность / как исправить.

### Блокеры

Не найдено. Код не ломает существующее поведение, миграция аддитивна и накатана, прогоны зелёные.

### Важно

1. `backend/src/domain/services/premise_service.py:134` / ранний выход при `notified=True` лишает
   `acknowledge` роли «ремонта»: состояние «флаг `true`, цель в `changed_silently`» (исторические строки после
   миграции; цель, созданная сразу в `changed_silently` через `GoalCreate`, `dto/goal.py:21,26`) новым входом
   не закрывается — остаётся только `POST /goals/{id}/validate` / **важно** / выполнять синхронизацию целей
   безусловно (она идемпотентна: для не-`changed_silently` целей правило возвращает `None`) либо добавить
   отдельный reconcile-вход; `save` вводной можно оставить под условием смены флага.
2. `backend/src/domain/services/premise_service.py:198-227` / `_sync_dependent_goals_after_acknowledgement`
   снимает `changed_silently` с цели, не проверяя `notified` остальных вводных той же цели ⇒ частичное
   ознакомление гасит самый сильный сигнал / **важно** / снимать, только если у всех `premise_ids` цели
   `notified=true` (проверка через `self._repo`), иначе оставить статус.
3. `backend/src/domain/services/premise_service.py:118-140` / действие, закрывающее сигнал, не оставляет следа:
   лог пишется только при фактической смене вердикта цели, `notified_at`/`notified_by` нет (DOMAIN.md стр. 144) /
   **важно** / логировать `acknowledge_change` безусловно; в перспективе — поля `notified_at`, `notified_by`.
4. `backend/alembic/versions/b8d2f0a1c3e7_add_notified_to_premises.py:38-48` / `DEFAULT true` для существующих
   строк объявляет «непокрытых изменений нет», что не подтверждено для вводных, чьи цели уже в
   `changed_silently`; такие цели недостижимы для нового UI-входа / **важно** / зафиксировать семантику в
   миграции и DATABASE.md как явное допущение; опционально backfill `notified=false` по целям в
   `changed_silently` (решение владельца).
5. `backend/tests/test_premise_notified_flow.py:148-193` / «сквозной» тест идёт по in-memory репозиториям с
   `get_db_session=AsyncMock()`, маппинг `notified` (`premise_repository.py:63,88`) не покрыт ни одним тестом ⇒
   ошибка маппинга прошла бы мимо 2033 зелёных / **важно** / добавить round-trip тест через
   `SqlAlchemyPremiseRepository` на живой сессии; добавить путь `POST /premises/{id}/acknowledge` в
   параметризацию `backend/tests/test_ownership_routes.py:186-233`.
6. `docs/context/DOMAIN.md:531-534` / главный доменный документ не знает второго входа снятия
   `changed_silently` (ознакомление) — расхождение с кодом / **важно** / дописать правило в §4.4/§5.4.

### Предложения

7. `backend/src/application/dto/premise.py:92` / `notified: bool = True` — fail-open умолчание в ответе API:
   забытое поле выглядит как «ознакомлен» / **предложение** / убрать значение по умолчанию (обязательное поле).
8. `backend/src/domain/entities/premise.py:52` + `backend/src/adapters/db/models/premise.py:52` / та же
   полярность умолчаний в домене и модели / **предложение** / оставить явное умолчание только в одном месте
   (модель/миграция) либо задокументировать инверсию относительно `Revision.notified` (`entities/revision.py:21`).
9. `backend/src/adapters/db/models/premise.py:52` / в модели нет `server_default`, в БД он есть — возможный
   «drop server_default» в ближайшем `--autogenerate` / **предложение** / добавить `server_default=sa.text("true")`
   в модель либо зафиксировать расхождение.
10. `backend/src/domain/services/premise_service.py:106-108` / инвариант «правка `data` ⇒ `notified=false»
    держится только в сервисе: прямой `repo.save(premise)` в будущем коде обойдёт его молча / **предложение** /
    перенести инвариант в домен (`Premise.set_data()`), чтобы дыра стала невозможной по построению.
11. `backend/src/domain/services/premise_service.py:106` / правка «туда-обратно» (значение вернули к исходному)
    оставляет `notified=false`, и ознакомление поднимает цель в `requires_check`, хотя чистого изменения
    доказательства нет / **предложение** / хранить базовое значение или снимать флаг при равенстве снимков
    с последним ознакомленным.
12. `frontend/src/hooks/usePremises.ts:46-49` / `useUpdatePremise` не инвалидирует `["premises", projectId]` и
    `["goals", projectId]` ⇒ новый бейдж и `changed_silently` в карточке цели появляются не сразу (хук вне диff,
    но определяет видимость нового признака) / **предложение** / добавить те же инвалидации, что у
    `useAcknowledgePremise`.
13. `backend/src/domain/services/verdict_staleness.py:142` / три пустые строки между функциями (PEP8 E303, ruff
    не ловит при текущем конфиге) / **предложение** / одна пустая строка.
14. `backend/src/adapters/api/routes/premises.py:159-180` / право «закрыть сигнал» совпадает с общим правом записи
    (операция выводится из `POST`, `access.py:702-707`); явного решения нет / **предложение** / зафиксировать
    в API.md, что ознакомление доступно любой роли с правом записи в проект.

### Вопросы (не утверждения)

15. Должен ли `acknowledge` быть доступен роли, которая не является ГИПом (сейчас — любая пишущая роль)? Если
    «ознакомлен» — это действие исполнителя по смыслу DOMAIN.md, возможно, стоит ограничить ролью/участником
    секции — решение владельца.
16. Считается ли изменение `category` вводной (без правки `data`) поводом для `notified=false`? Сейчас — нет
    (`changed_data_fields` смотрит только `data`), и правило вердикта ведёт себя так же; вопрос на согласование,
    а не дефект.

---

## 7. Вердикт

**APPROVE WITH CHANGES (без блокеров).** Признак `Premise.notified` реализован цельно: единственный путь правки
`data` сбрасывает флаг, миграция аддитивна и накатана, `requires_check` **достижим в живом потоке** и виден в
API и UI, `m-1` не зафиксирован молча, прогоны зелёные (2033 passed, ruff 23 = база, tsc/build чисто).

Перед приёмкой пакета рекомендуется устранить пункты 1-6 (особенно 1-2: вход, который не может закрыть уже
существующий сигнал, и ослабление сигнала при частичном ознакомлении многосвязной цели), а также дописать
доменное правило в `DOMAIN.md`.

**Ограничения аудита:** живой end-to-end прогон «HTTP → ORM → БД» не выполнялся (тесты ветки идут по фейкам
и по dev-БД); конкуренция двух одновременных `acknowledge` не проверялась; проверка шла по коду, тестам и
прогонам, БД не изменялась, код не менялся.

---

Подпись: **code-reviewer**
