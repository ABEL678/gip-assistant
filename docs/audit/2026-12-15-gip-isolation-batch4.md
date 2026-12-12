# Независимый аудит: долг №1 (изоляция), батч 4 — три модуля на живом гварде

**Дата:** 15.12.2026
**Репозиторий:** `C:\Users\abelo\GIP-Assistant\gip-assistant`
**Ветка:** `fix/gip-isolation-batch4`, база `main` `2ca5b9d`
**Проверяемые коммиты:** `c26c810` (actions) → `461cb22` (agents) → `676b876` (project_standards); база `2ca5b9d`
**Аудитор:** code-reviewer
**Код не изменялся.** `main` = `2ca5b9d` (перепроверено `git rev-parse main`), HEAD ветки = `676b876`.
Рабочее дерево содержало только чужие untracked (` .dsh/`, `frontend/src/lib/utils.ts`,
`gip-assistant_plan_waves_M1-M5.md`) — они не трогались.

---

## 1. Вердикт

**APPROVE с замечаниями (MINOR).** Блокеров и MAJOR нет: четыре из пяти заявлений
подтверждены независимыми средствами (пересчёт реестра по AST на каждом коммите, две
мутации в отдельном worktree вне репозитория, полный прогон suite, `ruff`, два
эксперимента с детектором заглушек). Заявление №1 подтверждено частично: у
`test_project_standards_routes.py` не 14 тест-функций, а 12 (7 бизнес + 5
изоляционных; 15 собранных кейсов) — расхождение только в цифре docstring'а и в
записке, поведение тестов корректно, реестр долга от этой цифры не зависит.

**Сторожевой кейс детектора — не ослаблен и действительно ловит** (раздел 3):
при возврате заглушки в модуль, вышедший из реестра, детектор краснеет тремя
мета-тестами; при поломке самого скана сторожевой кейс `test_detector_finds_known_stub_modules`
падает с целевым сообщением. Кейс проверяет не себя и не статическую метку: он
опирается на независимый файл `test_decisions_routes.py`, который по-прежнему
глушит гвард.

---

## 2. Заявления исполнителя: что проверено и чем

### 2.1. Заявление №1 — три модуля на живом гварде

Проверено чтением diff'а `2ca5b9d..676b876` и полным прогоном трёх модулей.

| модуль | `apply_auth_overrides` / прямой override гварда | изоляционные кейсы | тест-функций было → стало | собрано кейсов |
|---|---|---|---|---|
| `test_actions_routes.py` | нет / нет | `project_id` (GET список, POST), `task_id` (GET), `action_id` (GET/PATCH/DELETE) | 7 → **14** ✅ | 17 |
| `test_agents_routes.py` | нет / нет (был прямой `dependency_overrides[enforce_ownership]`) | query `project_id` на `POST /rfi/run`, `GET /rfi/overdue`, `GET /rfi/log?project_id=` | 10 → **14** ✅ | 16 |
| `test_project_standards_routes.py` | нет / нет | `premise_id` (GET, POST), `standard_id` (GET/PATCH/DELETE) | 7 → **12** ❌ (заявлено 14) | 15 |

Негатив во всех шести изоляционных кейсах проверяет **и** код `404`, **и** тело
`NOT_FOUND_DETAIL`; парные позитивы стоят рядом в тех же модулях
(`test_member_action_allowed`, `test_member_project_actions_allowed`,
`test_member_task_actions_allowed`, `test_member_project_agent_routes_allowed`,
`test_member_standard_allowed`, `test_member_premise_standards_allowed`).
Мета-тест `test_guard_is_not_stubbed` есть во всех трёх модулях и проверяет три
вещи: гвард и ролевой гейт **не** в `dependency_overrides`, гвард есть в
`router.dependencies`.

Довод «единственный источник 404 в негативе — политика доступа» проверен кодом:
фейки `_project_stub` / `_action_repo_stub` / `_task_repo_stub` / `_premise_repo_stub` /
`_standard_repo_stub` отдают **существующие** строки с запрошенным id, поэтому
ветка «объекта нет» недостижима; 404 от сервиса отдельно закреплён кейсами
`test_get_action_not_found` / `test_get_standard_not_found` с явной проверкой
`detail != NOT_FOUND_DETAIL`.

Отдельно проверено соответствие записки коду по ветке глобального журнала агента:
`403` у `OBSERVER` действительно приходит из `enforce_ownership`
(`adapters/api/access.py:498-501`, `require_operation(user, Operation.READ_GLOBAL_JOURNALS)`),
а не из ролевого гейта роутера, и кейс `test_global_log_requires_permission`
дополнительно проверяет `mock_service.list_log.assert_not_awaited()`.

### 2.2. Заявление №3 — реестр долга на каждом коммите (независимый AST-пересчёт)

Пересчёт выполнен **своим** скриптом (собственная реализация детектора: и import
`apply_auth_overrides`, и regex `dependency_overrides[...][enforce_ownership]`;
подсчёт `def test_*` по AST), файлы читались через `git show <commit>:<path>`,
рабочее дерево не трогалось; реестр из файла разбирался через `ast.literal_eval`.

| Коммит | Замерено (модули / тест-функции) | `BASELINE_*` в файле | Реестр `GUARD_STUB_MODULES` | Совпадение |
|---|---|---|---|---|
| `2ca5b9d` (база, main) | 11 / 97 | 11 / 97 | 11 / 97 | да |
| `c26c810` (шаг 1) | 10 / 90 | 10 / 90 | 10 / 90 | да |
| `461cb22` (шаг 2) | 9 / 80 | 9 / 80 | 9 / 80 | да |
| `676b876` (шаг 3) | 8 / 73 | 8 / 73 | 8 / 73 | да |

Расхождений «только в замере» / «только в реестре» — нет ни на одной точке.
Состав на `676b876`: `test_decisions_routes` 9, `test_document_versions_routes` 7,
`test_release_stage_read_routes` 5, `test_release_stage_scope_route` 6,
`test_rfis_routes` 19, `test_spine_pull_routes` 6, `test_spine_k0_routes` 15,
`test_spine_routes` 6 — сумма 73. Заявление №3 **подтверждено**.

### 2.3. Заявление №4 — мутации M1/M2 воспроизведены независимо

Мутации ставились в отдельном `git worktree` (detached `676b876`) **вне**
репозитория (`C:\Users\abelo\Stream Harness\_audit\gip-b4-mut`, не `%TEMP%`),
импорт проверялся (`backend.src.adapters.api.access.__file__` указывал в worktree);
после опытов worktree удалён (`git worktree remove --force` + `prune`), каталога нет.

* **M1** — `domain/services/project_access.py::ensure_access` заменён на `return`
  (решение политики больше не бросает `AccessDeniedError`):
  `6 failed, 42 passed`.
* **M2** — `_not_found` (`adapters/api/access.py:114`) отдаёт `HTTP 200` вместо
  `404`: `6 failed, 42 passed`.
* Имена падений совпадают с заявленными **символ в символ**:
  `TestActionsRoutes::test_foreign_action_404`,
  `TestActionsRoutes::test_foreign_project_actions_404`,
  `TestActionsRoutes::test_foreign_task_actions_404`,
  `test_foreign_project_agent_routes_404`,
  `TestProjectStandardsRoutes::test_foreign_standard_404`,
  `TestProjectStandardsRoutes::test_foreign_premise_standards_404`.
* Позитивы и бизнес-кейсы остаются зелёными: без мутаций — `48 passed`;
  по модулям после мутации — actions 14 passed (17−3), agents 15 (16−1),
  standards 13 (15−2) = 42. Заявление №4 **подтверждено**.

### 2.4. Заявление №5 — журнал и числа

* `docs/context/TASKS.md:1110` — заголовок батча 3 исправлен на
  «11 модулей / 97 тестов» (было 13 / 114). ✅
* `docs/context/TASKS.md:1137` — новая запись батча 4 с числами 8 / 73 и
  пошаговыми 10/90 → 9/80 → 8/73; они совпадают с независимым пересчётом. ✅

### 2.5. Прогоны

```
.venv\Scripts\python.exe -m pytest backend/tests/ -q
1803 passed, 3 warnings in 113.72s        # ожидание ≥1803 — выполнено

.venv\Scripts\python.exe -m ruff check backend/ --no-cache
Found 23 errors.                          # база 23 — не хуже
ruff по четырём правленым файлам: All checks passed!
```

---

## 3. Сторожевой кейс детектора заглушек: отдельный разбор (ключевой пункт)

**Что изменилось.** В `c26c810` (шаг 1) из реестра выбыл `test_actions_routes.py`,
и вместе с ним сторожевой кейс `test_detector_finds_known_stub_modules`
(`backend/tests/test_auth_test_utils_debt.py:226-239`) переведён с него на
`test_decisions_routes.py`. Прослежено по всем четырём точкам:
`2ca5b9d` — `assert "test_actions_routes.py" in found`; `c26c810`, `461cb22`,
`676b876` — `assert "test_decisions_routes.py" in found` (плюс неизменный
`assert "test_spine_routes.py" in found`, закрывающий вторую ветку детектора —
regex прямого override'а, и `assert Path(__file__).name not in found` —
самометрия не должна считать себя заглушкой).

**Не ослаблен ли он — проверено экспериментом, а не рассуждением.**

*Эксперимент A («вернуть заглушку в модуль, вышедший из реестра»).* В мутационном
worktree файл `backend/tests/test_actions_routes.py` возвращён из базы
`2ca5b9d` (снова `import apply_auth_overrides` + `apply_auth_overrides(app)`),
затем прогнан `backend/tests/test_auth_test_utils_debt.py`:

```
3 failed, 2 passed
FAILED test_no_new_stub_modules            # «долг вырос: 9 модулей… Новые: ['test_actions_routes.py']»
FAILED test_stub_test_functions_within_baseline
FAILED test_debt_registry_is_actual        # реестр разошёлся с фактическим замером
```

То есть детектор **краснеет** — возврат заглушки не проходит молча.

*Эксперимент B («сломан ли сам скан»).* В том же worktree из
`_stubs_guard` удалена ветка, распознающая import `apply_auth_overrides`
(скан остаётся только с regex-веткой):

```
3 failed, 2 passed
FAILED test_detector_finds_known_stub_modules  -> "модуль на apply_auth_overrides не найден — сломан детектор…"
FAILED test_no_new_stub_modules
FAILED test_debt_registry_is_actual
```

Сторожевой кейс падает **с целевым сообщением** — значит он измеряет реальный
скан по AST, а не собственную метку и не «сам себя»: `test_decisions_routes.py`
независимый файл, он не участвует в работе метрики и по-прежнему глушит гвард
(9 тест-функций).

**Нюанс, который нужно понимать аудиту (не дефект).** Сам сторожевой кейс
отвечает только на вопрос «детектор видит известную заглушку». Возврат заглушки
в конкретный модуль ловят `test_no_new_stub_modules` / `test_debt_registry_is_actual`
/ `test_stub_test_functions_within_baseline`. Это ровно та же раскладка, что была
до переноса (тогда `test_actions_routes.py` был в реестре, и сторожевой кейс
тоже лишь подтверждал работоспособность скана), поэтому перенос ничего не
ослабил. Кейс «из реестра ушёл тест, проверявший, что детектор вообще способен
улавливать заглушку» **не подтверждается**: такой тест не ушёл, он переехал на
другой модуль реестра.

**Вывод по пункту: детектор ловит; сторожевой кейс не стал проверкой самого
себя и не превратился в статическую метку. MAJOR по этому пункту нет.**

---

## 4. Находки

### BLOCKER

Нет.

### MAJOR

Нет.

### MINOR

1. `backend/tests/test_project_standards_routes.py:1` /
   В docstring'е модуля заявлено «(14 тестов)», фактически **12** тест-функций
   (7 бизнес + 5 изоляционных) и **15** собранных кейсов. Заявление №1
   (7 → 14) для этого модуля неверно; у `test_actions_routes.py` и
   `test_agents_routes.py` 14 функций подтверждены. / **MINOR** /
   Исправить первую строку на «Тесты роутов ProjectStandard (12 тестов: 7 бизнес +
   5 изоляционных, 15 кейсов)» — либо, если считать кейсами, привести все три
   модуля к одной единице измерения и указать 15.

2. `C:\Users\abelo\Stream Harness\_analysis\gip_debt1_batch4.md:18` (записка,
   вне репозитория) / Строка таблицы «`7` → `14 (7 бизнес + 7 изоляционных)`»
   смешивает единицы: 7 изоляционных — это **кейсы** (1 мета + 3 по `standard_id` +
   1 по чужой вводной + 2 по `premise_id`), а функций в модуле 12. / **MINOR** /
   Записать «7 → 12 функций (7 бизнес + 5 изоляционных; 7 изоляционных кейсов)»,
   чтобы цифра в записке-доказательстве совпадала с кодом.

3. `backend/tests/test_agents_routes.py:395-430` и парные места в двух других
   модулях / Кейс `test_global_log_requires_permission` закрывает только отказ
   (`OBSERVER → 403`) и «сервис не вызван»; позитивной половины пары нет:
   если ветка гварда начнёт отказывать всем (включая `GIP`/`ADMIN`), ни один тест
   батча не покраснеет. Записка это признаёт («пар 404 у него нет»), но по
   остальным веткам парность заявлена — здесь она неполная. / **MINOR** /
   Добавить позитив: тот же `GET /api/agents/rfi/log` без `project_id` для `GIP`
   → `200` и `list_log.assert_awaited_once()`.

4. `backend/tests/test_actions_routes.py:110-230`, `backend/tests/test_agents_routes.py:97-160`,
   `backend/tests/test_project_standards_routes.py:120-235` / Хелперы
   `_project_stub`, `_member_repo_stub`, `_empty_session`, `_request`, `_PERMISSIVE`
   продублированы дословно в трёх модулях (и, судя по diff'у, поедут в следующие
   батчи). Копии разойдутся при следующей правке политики. / **MINOR** /
   Вынести в общий модуль (например `backend/tests/project_isolation_utils.py`:
   фейки репозиториев проекта/членства + `_request`), оставив в модулях только
   ветко-специфичные фейки (`_action_repo_stub`, `_premise_repo_stub`).

### INFO

5. `docs/context/TASKS.md:1137` / Новая запись журнала датирована `05.07.2026`,
   тогда как коммиты батча — `12.12.2026` (`git log --date=iso`), а отчёт аудита
   батча 3 — `15.12.2026`. Так же датированы и предыдущие записи, то есть
   расхождение не введено этим батчем. / **INFO** / Уточнить у владельца, какая
   дата каноническая, и выровнять журнал (правка вне рамок этого батча).

### Вопросы

6. `backend/tests/test_auth_test_utils_debt.py:188` — комментарий «Строки
   spine-модулей ниже остаются в реестре осознанно (изоляция по телу запроса —
   отдельное решение владельца)»: подтверждается ли это решением владельца
   документом, или это запись намерения исполнителя? Проверить: `docs/audit/`
   и `TASKS.md` на явное решение по spine-модулям.

---

## 5. Что вне проверки

* Frontend, alembic, схема БД — diff их не касается.
* Батчи 1–3 и ранее влитые отчёты — принимались как данность (`main` `2ca5b9d`).
* Оставшиеся 8 модулей реестра (`test_decisions_routes`, `test_rfis_routes`,
  spine-модули и др.) — их перевод на живой гвард не проверялся.
* Мутационные опыты ставятся только на трёх модулях батча; поведение остального
  suite под мутациями гварда не измерялось.
* Чужие untracked-файлы рабочего дерева (`.dsh/`, `frontend/src/lib/utils.ts`,
  `gip-assistant_plan_waves_M1-M5.md`) — не открывались.
* CI/удалённый репозиторий: push не выполнялся, `main` не менялся.

---

## 6. Что стоит отметить (плюсы)

* Trap-кейсы из аудитов батчей 2–3 усвоены: фейки отдают существующие строки,
  404 от сервиса отделён от 404 гварда через `detail != NOT_FOUND_DETAIL`,
  тело позитивного POST собирается из id вводной из пути (`_with_premise`).
* Изоляционные кейсы параметризованы по операциям (`ACTION_OPERATIONS`,
  `STANDARD_OPERATIONS`, `AGENT_PROJECT_PATHS`) — новая операция над ресурсом
  попадает под проверку одной строкой, а не новым кейсом.
* Реестр долга обновляется в том же коммите, что и модуль: числа консистентны на
  любой точке ветки, что подтверждено независимым пересчётом на всех четырёх.
* Мутации воспроизведены посторонним лицом в отдельном worktree и дают ровно
  заявленный набор падений — доказательство «тесты измеряют защиту» не голословно.

---

**Аудитор:** code-reviewer
**Код не изменён; `main` = `2ca5b9d`; push не выполнялся.**
