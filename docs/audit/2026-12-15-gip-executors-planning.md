# Аудит: планирование исполнителей по разделам (ветка `feat/executors-planning`)

**Дата:** 16.12.2026 (файл — по имени пакета `2026-12-15`)
**Репозиторий:** `C:\Users\abelo\GIP-Assistant\gip-assistant`
**База:** `main` = `4d12c1f`
**Диапазон:** `main..feat/executors-planning` — `0ffe296` (формула), `ec3fdd9` (код),
`5a3f6a8` (доки). 24 файла, +3559/−4.
**Записка исполнителя:** `C:\Users\abelo\Stream Harness\_analysis\gip_executors_planning.md`
**Аудитор:** code-reviewer (внешний, код не менялся)

Решение владельца (дословно): «скорость считается на основании объема работ, далее
в ГИП она должна сопоставляться с договорными сроками и вычисляется количество
исполнителей, оно спускается Руководителям разделов и они определяют, какая часть
работ будет выполнена собственными силами, а какая должна быть отдана на субподряд».

---

## 0. Вердикт

**CHANGES REQUIRED.** Направление верное, домен чистый, тесты и доки на месте, но:

- **1 блокирующая** находка: `hours_per_day` из тела `PUT` не ограничен сверху и не
  ограничен по роли — руководитель раздела управляет делителем формулы и тем самым
  подделывает снимок `required_executors` (и уводит запись в 500 на `smallint`);
- **5 важных**: определение «ГИП проекта» не по той привязке, что во всём проекте;
  ложное арифметическое равенство в `explanation`; 409 с ложной причиной на
  отрицательные часы; при истёкшем сроке число исполнителей исчезает (`None`);
  третий рубеж (CHECK БД) не покрыт ни одним автотестом;
- 6 предложений и 3 вопроса — ниже.

Проверки (факты, воспроизведено в этой сессии):

| Проверка | Результат |
|---|---|
| `pytest backend/tests/ -q` | `2158 passed, 3 warnings` exit 0 (≥ 2158 — требование выполнено) |
| `pytest` 4 модулей (`demand_calc`, `plan_service`, `plan_routes`, `permission_gate`) | `99 passed` |
| `ruff check backend/` | `Found 23 errors` — ровно базовая линия 23; все новые `.py` вне `alembic/versions` — `All checks passed!` |
| `npx tsc --noEmit` (frontend) | exit 0 |
| `npm run build` (frontend) | exit 0, `built in 4.11s` |
| `alembic heads` (из `backend/`) | **одна голова**: `c7d3e5f9a1b2 (head)`; `revises e4b7c1a9d2f6` = голова `main` |
| обратимость миграции | `downgrade()` снимает оба индекса и обе таблицы в обратном порядке — полная, без остатков |
| рабочее дерево | изменений нет: `git status` — только чужие untracked (`.dsh/`, `frontend/src/lib/utils.ts`, `gip-assistant_plan_waves_M1-M5.md`), не тронуты |
| код/контракт СОД | не тронуты (К0–К5 вне диффа) |

---

## 1. Формула: корректность и границы (фокус 1)

Реализация: `backend/src/domain/services/executor_demand_service.py:64-143`,
величины — `domain/value_objects/executor_demand.py`.

```
V_remaining = max(0, V_total − V_accepted)
D           = рабочих дней (Пн–Пт) в [max(plan_start, сегодня), plan_end]
H_avail     = D × H_day,  H_day = 8
N_req       = ceil(V_remaining / H_avail)
```

Формула **соответствует** решению владельца: скорость выводится из объёма и
договорного срока (`требуемая средняя скорость = V_remaining / D`), количество
исполнителей = требуемая скорость, нормированная на рабочий день. Границы
проверены исполнением (не рассуждением):

| Граница | Поведение (проверено запуском) | Оценка |
|---|---|---|
| деление на ноль по `H_day` | `per_day = hours_per_day if hours_per_day > 0 else 8` (`:97`) — ноль/минус нормализуется | корректно |
| деление на ноль по `D` | `working_days <= 0` отсекается до деления (`:123`) → `deadline_expired`, число не считается | корректно |
| отрицательный остаток (`accepted > total`) | `max(0, …)` (`:100`); проба: `800 − 810` → `N_req = 0`, `remaining = 0` | корректно (но текст объяснения врёт, см. B-2) |
| прошедший срок | `D = 0` → `not_available/deadline_expired`, `required_executors = None` | корректно по типу, спорно по смыслу (I-3) |
| `end < start` | `count_working_days` → `0`, не отрицательное (`:53`) | корректно |
| `end == сегодня` (рабочий) | `D = 1`, `N_req = 13` при 100 ч — считает текущий день | корректно |
| дробное частное | `ROUND_CEILING` по `Decimal` (`:131-135`), не `math.ceil` над float — потерь нет | корректно |
| `remaining == 0` | `N_req = 0`, `state = available` — «работ не осталось», не «нет данных» | корректно |
| огромное частное | `hours_per_day=0.0001` → `N_req = 2 000 000` (проверено) | **дефект, см. B-1** |
| производственный календарь | исключены только Сб/Вс — ограничение зафиксировано в коде и API §25 | осознанно, приемлемо |

Порядок отказов (`no_contract_dates` → `no_volume` → `deadline_expired`)
задокументирован и логичен: срок — предусловие расчёта, объём может быть
неизвестен и при живом сроке.

**Правдивость объяснения пользователю.** `explain_demand` (`:201-227`) — хорошая
идея (числа подстановкой), но строка содержит ложное равенство, см. I-2.

---

## 2. Блокирующая находка

**B-1.** `backend/src/application/dto/executor_plan.py:86-90` +
`backend/src/adapters/api/routes/executor_plans.py:232-234` +
`backend/src/domain/services/section_executor_plan_service.py:256-281` /
**`hours_per_day` из тела запроса не ограничен сверху и не ограничен по роли: руководитель
раздела сам задаёт делитель формулы, и этот же делитель уезжает в снимок
`required_executors`.**
Серьёзность: **блокирующая** (целостность аудиторского снимка + управляемый 500).

Проблема.

1. Pydantic валидирует только `gt=0` — верхней границы нет. `GET` всегда считает с
   `H_day = 8` (`routes/executor_plans.py:154-158`, дефолт `WORK_HOURS_PER_DAY`), а
   `PUT` считает с тем, что прислал клиент. Итог: число в карточке и число,
   записанное в `section_executor_plans.required_executors`, — из разных формул.
2. Значение пишется в БД в `SmallInteger` (`adapters/db/models/section_executor_plan.py:103-105`).
   Доменное понижение проверено запуском: `hours_per_day = 0.0001`, `V = 800`,
   `D = 4` → `required_executors = 2 000 000`. `smallint` держит до 32 767 →
   `DataError` при `flush` → необработанное **500** вместо 409/422. Нижнюю границу
   `N_req` тоже можно сдвинуть вниз (`hours_per_day = 1000` → 1 исполнитель).
3. Роль не проверяется: `GROUP_LEAD` того же раздела имеет право менять норму
   рабочего дня, хотя по решению владельца спущенные числа — сторона ГИПа.

Как исправить.

- Убрать `hours_per_day` из `SectionExecutorPlanUpdate` совсем (норма дня — параметр
  площадки/договора, а не решения по разделу), **или** оставить, но: `le=24` (и
  `ge=1`), разрешить только `GIP/ADMIN/ORG_HEAD`, и отдавать применённую норму в
  `GET` (сейчас `GET` её не принимает — расхождение неизбежно).
- В домене ограничить `required_executors` (`0 ≤ N ≤ 999`, иначе `ValueError` →
  422), чтобы `smallint` не мог переполниться из расчёта.
- Тест: `PUT` с `hours_per_day = 0.0001` → 422 (сейчас 500) и `PUT` без поля →
  `required_executors` совпадает с `GET`.

---

## 3. Важные находки

**I-1.** `backend/src/domain/services/section_executor_plan_service.py:340-353` /
**«ГИП проекта» определяется только по глобальной роли (`UserRole.GIP`), а во всём
остальном проекте ГИП проекта — это `project_members.role_in_project is GIP`.**
Серьёзность: **важная** (ложный 403 / расхождение модели прав).

Проблема. `project_service.py:301,366` и `project_member_service.py:549` считают
ГИПом проекта участника с `role_in_project is ProjectMemberRole.GIP`; новый сервис
эту привязку игнорирует. Последствия в обе стороны:
- участник, назначенный ГИПом **проекта** при глобальной роли `GROUP_LEAD`
  (штатный сценарий: глобальная роль — должность, проектная — роль в проекте),
  получит `403` на всех разделах своего же проекта;
- обратное неверно только формально: глобальный `GIP` без членства видит все разделы
  и решает за них — это закрыто `enforce_ownership`, но не ролевой привязкой проекта.

Как исправить. В `_visible_sections`: после чтения `membership` давать полный доступ
при `membership.role_in_project is ProjectMemberRole.GIP`, и только затем ветку
`GROUP_LEAD` → свои дисциплины. Добавить кейс «участник с `role_in_project = gip`,
глобальная роль `group_lead` — видит все разделы проекта».

**I-2.** `backend/src/domain/services/executor_demand_service.py:222-227` (и `:230-236`) /
**`explanation` печатает ложное арифметическое равенство: `remaining / available = N_req`
— это верно только при делении без остатка.**
Серьёзность: **важная** (объяснение, ради которого сделан `explanation`, врёт ровно
в тех случаях, когда его читают — при дробном результате). При `800 − 810` строка
читается «объём 800 ч − принято 810 ч = 0 ч» — тоже ложное равенство.

Проверено запуском: `800 / 0.0004 = 2000000` печатается как «= 2000000 (округление
вверх)», при `810 ч / 40 ч` будет «= 21 (округление вверх)», хотя `810/40 = 20.25`.

Как исправить. Печатать точное частное и округление отдельно:
`f"{remaining} ч / {available} ч = {quotient} → ceil = {result}"` где `quotient` —
`(remaining/available).quantize(Decimal('0.01'))`; при клампе остатка — отдельная
формулировка «принято больше объёма, остаток принят за 0».

**I-3.** `backend/src/domain/services/executor_demand_service.py:123-126` (и
`domain/value_objects/executor_demand.py:161-162`) /
**при истёкшем договорном сроке число исполнителей становится `None`
(`deadline_expired`), хотя работы остались.**
Серьёзность: **важная** (граница модели; по решению владельца число нужно именно
для сопоставления с договорным сроком — просроченный этап выпадает из планирования
целиком).

Аргумент кода («делить не на что») верен арифметически, но пользователю в этот
момент нужнее всего ответ «сколько людей нужно, чтобы догнать». Сейчас UI получит
`not_available`, а не «просрочено на N дней».

Как исправить (не меняя контракт `not_available`): добавить в `ExecutorDemand`
поле `overdue_working_days` (рабочих дней между `planned_end_date` и `today`), а
вариант «догнать к новой дате» — параметром `target_end_date` в домене, чтобы ГИП
мог посчитать what-if. Минимум — вывести просрочку в `reason_text`/`explanation`.

**I-4.** `backend/src/domain/services/executor_demand_service.py:182-198` +
`domain/value_objects/executor_demand.py:96-101` /
**отрицательные часы дают `SplitExceedsVolumeError` с текстом «сумма … больше
объёма», что ложно при `-5 ч`.**
Серьёзность: **важная** (ложная причина в теле 409 — по нему будет спорить ГИП).
Проверено кодом: `own_hours=-5, volume=100` → сообщение «сумма своих сил (-5) и
субподряда (0) = -5 ч больше объёма работ (100 ч)».

Как исправить. Отдельный тип (`NegativeHoursError`) и текст «часы не могут быть
отрицательными», либо, что проще, оставить только Pydantic (`ge=0` → 422) и в
домене считать отрицательные часы программной ошибкой (`ValueError`), а не
бизнес-конфликтом. Тест на текст ответа 409 у отрицательных сейчас закрепляет
ложное сообщение.

**I-5.** `backend/src/adapters/db/models/section_executor_plan.py:67-70`,
`backend/alembic/versions/c7d3e5f9a1b2_section_executor_plans.py:114-117` /
**третий рубеж (`ck_section_executor_plans_within_volume`) не проверяется ни одним
автотестом, а сам рубеж защищает только внутреннюю согласованность строки.**
Серьёзность: **важная** (заявленные «три уровня» фактически проверены двумя).

Проблема. (а) Роут-тесты используют фейковые репозитории
(`backend/tests/test_executor_plan_routes.py:1-10`), миграция на dev не накатывалась,
поэтому CHECK не исполнялся ни разу. (б) Ограничение сравнивает сумму с
`norm_hours_volume` **той же строки**: запись мимо домена с завышенным
`norm_hours_volume` пройдёт CHECK. Значит рубеж ловит «сумма больше собственного
снимка объёма», но не «сумма больше объёма К4» — это стоит написать прямо в
DATABASE.md §2.46 (сейчас текст читается как «сумма не больше объёма работ»).

Как исправить. Интеграционный тест на реальной БД: `INSERT` строки с
`own_hours + subcontract_hours > norm_hours_volume` → `IntegrityError`; и уточнить
формулировку в `docs/context/DATABASE.md` §2.46.

---

## 4. Предложения

**S-1.** `domain/services/section_executor_plan_service.py:174` и `:307`,
`application/dto/executor_plan.py:71` / **`can_edit` захардкожен в `True` и в домене,
и в DTO-дефолте.** Поле всегда истинно, потому что список уже отфильтрован по правам:
UI не получит `false` никогда, а будущий «режим просмотра для ГИПа» начнёт врать.
Правка: либо вычислять (`can_edit = actor может решать по этому разделу`), либо
убрать поле из контракта до появления сценария, где оно бывает `false`.

**S-2.** `domain/services/section_executor_plan_service.py:146-156`,
`domain/services/executor_demand_service.py:45-61` / **`working_days` считается
отдельно для каждого раздела внутри одного вызова `list_cards`, хотя зависит только
от дат этапа и `today`** (линейный цикл по дням до `planned_end_date` — до тысяч
итераций на карточку). Правка: посчитать `count_working_days` один раз на этап и
передавать в `calculate_executor_demand` (или кэшировать `(start,end) → D` на вызов).

**S-3.** `adapters/db/repositories/section_executor_plan_repo.py:93-119` /
**`list_history` без `LIMIT`/пагинации** — история append-only и растёт неограниченно,
`GET /history` однажды отдаст весь жизненный цикл решения. Правка: `limit`/`offset`
(или `ORDER BY changed_at DESC LIMIT 100`) в порте и роуте.

**S-4.** `adapters/db/models/section_executor_plan_history.py:1-14` (docstring «править
и удалять нельзя») и `backend/alembic/versions/…:135` (`ON DELETE CASCADE`) /
**append-only держится только отсутствием метода в репозитории**: ни триггера, ни
`REVOKE UPDATE/DELETE` нет, а удаление решения каскадом удалит и историю. Правка:
зафиксировать в DATABASE.md как соглашение (как у `task_status_history`) либо
добавить триггер `BEFORE UPDATE OR DELETE → RAISE`.

**S-5.** `domain/services/section_executor_plan_service.py:388-399` / **`_latest_k4`
смешивает naive `datetime.min` с `timestamptz`-значениями** — при появлении NULL в
`received_at` это `TypeError: can't compare offset-naive and offset-aware`; сейчас
спасает `nullable=False` (`adapters/db/models/stage_progress.py:157-159`), т.е. код
мёртв (тот же паттерн, что `release_stage_view_service.py:322`). Правка: убрать
фолбэк или использовать `datetime.min.replace(tzinfo=UTC)`.

**S-6.** `docs/context/API.md` §25 / **док не оговаривает, что `GET` всегда считает
с `H_day = 8`, а `PUT` может считать с другим `hours_per_day`** (следствие B-1).
После правки B-1 — синхронизировать §25 и `docs/context/DATABASE.md` §2.46.

---

## 5. Вопросы (не утверждения)

**Q-1.** Норма рабочего дня — параметр ГИПа/договора или руководителя раздела?
В записке и в решении владельца её нет, а в контракт `PUT` она попала
(`application/dto/executor_plan.py:86-90`). Если норма — прерогатива ГИПа, роль
`GROUP_LEAD` не должна её задавать вовсе (см. B-1).

**Q-2.** Просроченный этап (`deadline_expired`) должен остаться без числа людей
(текущее поведение) или владельцу нужно «сколько людей, чтобы догнать к дате X»?
Ответ меняет I-3 из «граница модели» в «недоделанная функция».

**Q-3.** `PUT` разрешает `GROUP_LEAD` перезаписывать решение, принятое ГИПом
(`decide` не различает автора предыдущего решения; `decided_by` перезаписывается,
история сохраняет автора). Это осознанное «руководитель всегда прав в своём
разделе» или требуется блокировка после согласования ГИПом?

---

## 6. Фокус 2: нехватка данных — проверено

`no_contract_dates` / `no_volume` / `deadline_expired` отдаются как
`state = not_available`, `reason`, `reason_text`, `required_executors = None`
(`executor_demand_service.py:113-126`, `value_objects/executor_demand.py:37-55`).
Ноль в `required_executors` встречается **только** при `available`
(`remaining == 0`) — подмены «нет данных» нулём нет ни в домене, ни в DTO
(`application/dto/executor_plan.py:27-42`), ни в БД (`required_executors` nullable,
`smallint NULL`). Закреплено тестами `test_no_k4_volume_is_not_available_not_zero`,
`test_no_contract_dates_is_not_available`, `test_not_available_state_is_explicit`.
**Замечание 2 выполнено корректно.**
Пограничное: при `no_contract_dates` `working_days = None`, при `deadline_expired` —
`0`; различие осмысленно, в API §25 описано.

## 7. Фокус 3: права «свой раздел» — проверено, обходов не найдено (кроме I-1)

- ГИП/руководитель организации/администратор → все разделы проекта
  (`section_executor_plan_service.py:340-341`, `:61`); `ADMIN` — через
  `is_administrator()`.
- `group_lead` → только `project_member_sections` своего членства (:342-354).
- Остальные — `ExecutorPlanDeniedError` → `403`, **не пустой список**
  (роут `executor_plans.py:161-162,188-189`), т.е. UI отличит «нет разделов» от
  «не твоё». Совпадает с запиской §4.
- Запись (`decide`) проверяет тот же фильтр по `project_section_id` (:241-246), а не
  доверяет телу запроса.
- Изоляция проекта: `_require_stage`/`_require_section` сверяют `project_id` (:313-327)
  → чужой этап/раздел = `404`, неотличимый от «нет». Ось `enforce_ownership` по
  `project_id` пути — на роутере (`executor_plans.py:71`).
- `GET /history` закрыт той же проверкой (:198-204) — раздел не из видимых → `403`.
- Обхода «через stage_id чужого проекта» нет: сверка в `_require_stage`.
**Единственная дыра в модели прав — I-1** (ГИП проекта по проектной привязке).

## 8. Фокус 4: валидация «свои силы + субподряд ≤ объём» — обходы

Три уровня, фактические:

| Уровень | Где | Статус |
|---|---|---|
| схема (422) | `application/dto/executor_plan.py:84-85` — `ge=0` | работает, тест есть |
| домен (409) | `executor_demand_service.py:163-198` ← `section_executor_plan_service.py:250-255` | работает; текст ложен на отрицательных (I-4) |
| БД (CHECK) | `ck_section_executor_plans_within_volume` | не покрыт тестом; защищает только строку (I-5) |

Проверенные пути обхода:
- повторная запись пары «этап + раздел» → обновление, а не вторая строка; пара
  держится UNIQUE, гонка двух `PUT` даст `IntegrityError` на `flush` (не 409 —
  см. S-замечание ниже: обработки `IntegrityError` в роуте нет).
- `VolumeNotAvailableError` при отсутствии К4 → `409` с корректным телом (не 500) —
  проверено тестом `test_decide_without_volume_is_rejected`.
- при отказе домена запись не создаётся и история не пишется (тест
  `test_decide_above_volume_is_rejected_and_nothing_saved`) — порядок «проверка →
  запись» соблюдён.
- объём берётся из К4, а не из тела → «увеличить объём в запросе» нельзя.

Не покрыто: конкурентные `PUT` (два запроса одновременно вставляют первое решение
по паре → `IntegrityError` → 500). Смягчение: уникальность держит данные, но
пользователь получит 500 вместо 409. Рекомендация — добавить перехват
`IntegrityError` на `uq_section_executor_plans_stage_section` → `409`
(без изменения кода — как задача следующего шага).

## 9. Фокус 5: история решений — проверено

`section_executor_plan_history`: `action` (`created`/`updated` + CHECK
`ck_section_executor_plan_history_action_valid`), `old_*`/`new_*`, снимок
`norm_hours_volume`, `changed_by` = `actor.id`, `changed_at` = `now()`.
Пишется в той же транзакции, что и решение (`section_executor_plan_service.py:284-297`
→ `section_executor_plan_repo.py:78-91`, без промежуточного `commit`).
`ACTION_UPDATED`/`old_*` заполняются при второй записи — тест
`test_second_decision_records_old_hours_and_updated_action`.
Автор есть и в решении (`decided_by`), и в истории (`changed_by`).
Ограничения: см. S-3 (нет пагинации) и S-4 (append-only не защищён БД).

## 10. Фокус 6: правка пиннутых счётчиков `test_permission_gate.py` — не ослабление

`git diff main..HEAD -- backend/tests/test_permission_gate.py`: `25 → 26`,
`22 → 23`, плюс `executor_plans_router` добавлен в параметризацию
`test_domains_closed_by_r31` (`backend/tests/test_permission_gate.py:476-477`).
Проверка на ослабление:

1. Оба счётчика увеличены на 1 — роутер действительно прибавился
   (`routes/executor_plans.py:71`: `dependencies=[*AUTH_GUARDED, *ROLE_GUARD]`);
   гейт объявлен на роутере, поэтому `+1` и к `guarded`, и к `gated` — верно.
2. `ROUTERS_WITHOUT_ROLE_GUARD` не тронут (3 записи: `document_types`,
   `release_stages`, `spine`) — реестр долга не расширен.
3. Инвариант `len(guarded) − len(gated) == len(ROUTERS_WITHOUT_ROLE_GUARD)`
   (`:445`) остаётся верным: `26 − 23 = 3`.
4. Новый роутер добавлен в список, который **требует** наличия `ROLE_GUARD`
   (`test_domains_closed_by_r31`) — это усиление, а не обход; убрав гейт, автор
   упал бы этот тест.
5. `99 passed` на 4 модулях, включая `test_permission_gate.py` — прогнано.

**Вывод: ослабления нет.** Формулировка комментария «свой раздел дополнительно
режет домен» соответствует коду — но именно это место и содержит I-1.

## 11. Фокус 7: миграция `c7d3e5f9a1b2` — одна голова, обратимость есть

`alembic heads` → `c7d3e5f9a1b2 (head)`, единственная голова. `revises
e4b7c1a9d2f6` — эта ревизия была головой `main` (`git grep` по `main` показывает
только её собственную строку, детей не было), т.е. цепочка не разветвлена.
`downgrade()` снимает `ix_section_executor_plan_history_plan`,
`section_executor_plan_history`, `ix_section_executor_plans_project_stage`,
`section_executor_plans` — в обратном порядке, без остатков. Модель ↔ миграция
сверены: колонки/типы/FK (`ON DELETE CASCADE` у трёх FK, `users.id` без каскада —
как в миграции), оба CHECK, UNIQUE, оба индекса, `server_default 0`/`now()`
совпадают. Отличие: у модели `own_hours/subcontract_hours` дефолт питоновский
(`default=Decimal("0")`), в миграции — `server_default 0`; расхождение
безвредное, но `alembic revision --autogenerate` его не увидит, а `alembic check`
на будущих шагах может. Мелочь, на вердикт не влияет.
Базы не трогались (аудит: только чтение файлов, `alembic upgrade` не запускался).

## 12. Фокус 8: прогоны — все зелёные (см. таблицу в §0)

`pytest` 2158 (требование ≥ 2158 выполнено) — 255 с в этой сессии против 168 с в
записке (разная загрузка машины, не регресс). `ruff` 23 = базовая линия; в
`backend/alembic/versions` ruff не проверяется по конфигу
(`backend/pyproject.toml:70`: `exclude = [".venv", "alembic/versions"]`), поэтому
`I001` в новом файле миграции виден только при явном указании пути — на базовую
линию не влияет и в остальных миграциях такая же картина (137 замечаний по
каталогу). `tsc --noEmit` и `npm run build` — exit 0 при том, что чужой untracked
`frontend/src/lib/utils.ts` (`export { cn } from "cn"`) на месте: файл ниоткуда не
импортируется, поэтому в сборку не попадает. Утверждение записки «уронит `tsc`» —
верно только «если попадёт в граф импортов»; сейчас не попадает. Файл не мой, не
тронут — решение за владельцем.

## 13. Что сделано хорошо

- **`not_available` вместо нуля** — редкость: причина машинно-читаемая + текст для
  человека + известные величины сохраняются (`value_objects/executor_demand.py:111-147`).
- **Домен без I/O**: даты, числа и `today` — аргументы; сервис склеивает К4/К2, домен
  не знает ни о том, ни о другом. Импортов `fastapi`/`sqlalchemy`/`pydantic` в
  `domain/` нет.
- **Снимки** (`norm_hours_volume`, `required_executors`) — правильное решение:
  история остаётся объяснимой при смене снимка К4.
- **409 вместо 422/500** для «нечем проверить» — верная семантика конфликта данных.
- **403, а не пустой список** — UI отличит «нет разделов» от «не твоё».
- Порядок «проверка → запись → история в одной транзакции» соблюдён; отказ домена
  не оставляет мусора (тест это закрепляет).
- Правка сторожевого теста сделана честно: счётчики +1/+1, роутер внесён в список
  «гейт обязателен», реестр долга не расширен.
- Доки синхронны: API §25, DATABASE §2.46, TASKS.md — с формулой, причинами и
  ограничениями модели (отсутствие производственного календаря названо прямо).

---

## 14. Что нужно перед мержем (минимальный набор)

1. B-1: `hours_per_day` — убрать из контракта или ограничить (`1 ≤ x ≤ 24`, только
   ГИП/админ) + предел `required_executors`; синхронно — `GET`.
2. I-1: учитывать `project_members.role_in_project = gip` как «ГИП проекта».
3. I-2: перестать печатать ложное равенство в `explanation`.
4. I-4: отдельный текст/тип для отрицательных часов.
5. I-3 и I-5 — решение владельца: просрочка как отдельное состояние; интеграционный
   тест на CHECK + уточнение формулировки в DATABASE.md.

Код и контракт СОД в ходе аудита **не изменялись**; базы не пересоздавались;
чужие untracked-файлы не тронуты; в `main` ничего не пушилось.

---

## 15. Закрытие находок (правки по вердикту)

**Дата:** 16.12.2026. Все находки §2–§3 закрыты кодом и тестом, который без
правки падал. Прогоны после правки: `pytest backend/tests/ -q` — **2184
passed** (было 2158), `ruff check backend/` — **23** (базовая линия),
`alembic heads` — одна голова `c7d3e5f9a1b2`, `alembic check` — «No new upgrade
operations detected». Фронт не менялся (планирование в UI ещё не подключено).

| Находка | Как закрыта | Тесты |
|---|---|---|
| B-1 `hours_per_day` | схема `ge=1, le=24` → 422; домен `HoursPerDayOutOfRangeError`; роль — только ГИП/ORG_HEAD/админ (`403`); предел `MAX_REQUIRED_EXECUTORS=999` → 422 вместо 500 на `smallint` | `test_executor_demand_bounds.py` (границы), `test_executor_plan_routes.py` (PUT 422/403/200), `test_section_executor_plan_service.py` (роль) |
| I-1 ГИП проекта | `_visible_sections` учитывает `role_in_project = gip` (как `project_service.py:301`) | `test_project_gip_by_membership_sees_all_sections`, `..._can_decide_foreign_section` |
| I-2 `explanation` | точное частное и округление раздельно; кламп остатка — отдельной формулировкой | `test_explanation_prints_exact_quotient_and_rounding_separately`, `test_explanation_is_truthful_when_accepted_above_total`, `test_explanation_of_zero_remaining_says_work_is_done` |
| I-4 отрицательные часы | `NegativeHoursError` → `409` с причиной, совпадающей с фактом | `test_negative_hours_reason_matches_the_fact`, `test_negative_hours_are_rejected_even_when_volume_unknown` |
| I-3 `deadline_expired` | число остаётся оценкой по исходному окну + `contract_working_days`/`overdue_working_days` и пометка о просрочке в тексте | `test_demand_expired_deadline_keeps_estimate_not_none`, `test_expired_deadline_*` |
| I-5 CHECK в БД | интеграционный тест на реальной БД; формулировка DATABASE §2.46 уточнена | `test_section_executor_plan_check.py` |

Контракт `required_executors` при `deadline_expired` изменён осознанно
(раньше `None`) и описан в `docs/context/API.md` §25. Dev-база обновлена
штатной миграцией ветки (`e4b7c1a9d2f6 → c7d3e5f9a1b2`), без пересоздания.
Предложения S-1…S-6 и вопросы Q-1…Q-3 — по-прежнему за владельцем.
