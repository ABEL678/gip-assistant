# Независимый аудит: долг №1 (изоляция), батч 3 — три модуля на живом гварде

**Дата:** 15.12.2026
**Репозиторий:** `C:\Users\abelo\GIP-Assistant\gip-assistant`
**Ветка:** `fix/gip-isolation-batch3`, перебазирована на `main` `42ba923`
**Проверяемые коммиты:** `6f19f95` (norms) → `60386a7` (results) → `4915e86` (revisions); база `42ba923`
**Аудитор:** code-reviewer
**Код не изменялся.** `main` = `42ba923` (перепроверено `git rev-parse main`), HEAD = `4915e86`.

---

## 1. Вердикт

**APPROVE с замечаниями (MINOR).** Блокеров и MAJOR нет: все пять заявлений исполнителя
подтверждены независимыми средствами — пересчётом реестра по AST на каждом коммите,
прогоном мета-тестов реестра, полным прогоном suite, `ruff`, двумя мутациями в отдельном
worktree вне репозитория, побайтовым сравнением блобов до/после rebase. Замечания касаются
только комментариев/журнала (дубли и даты) и одного не-критичного места в мета-тесте реестра.

---

## 2. Что и как проверялось (факты)

### 2.1. Реестр долга: независимый пересчёт (`AST` по `def test_`)

Пересчёт сделан отдельным скриптом вне репозитория (собственная реализация детектора
`apply_auth_overrides` / `dependency_overrides[enforce_ownership]` и подсчёта `def test_*`),
файлы читались через `git show <commit>:backend/tests/<file>` — рабочее дерево не трогалось.

| Коммит | Замерено (модули / тест-функции) | Реестр в файле | Совпадение |
|---|---|---|---|
| `42ba923` (база, main) | 14 / 120 | 14 / 120 (`BASELINE_MODULES=14`, `BASELINE_TEST_FUNCTIONS=120`) | да |
| `6f19f95` (шаг 1) | 13 / 114 | 13 / 114 | да |
| `60386a7` (шаг 2) | 12 / 107 | 12 / 107 | да |
| `4915e86` (шаг 3) | 11 / 97 | 11 / 97 | да |

Состав на `4915e86`: `test_actions_routes` 7, `test_agents_routes` 10, `test_decisions_routes` 9,
`test_document_versions_routes` 7, `test_project_standards_routes` 7,
`test_release_stage_read_routes` 5, `test_release_stage_scope_route` 6, `test_rfis_routes` 19,
`test_spine_pull_routes` 6, `test_spine_k0_routes` 15, `test_spine_routes` 6 — сумма 97.

Вывод: **заявление 1 подтверждено.** Числа 13/114 → 12/107 → 11/97 консистентны на каждом
коммите ветки, реестр на каждой точке равен фактическому замеру (не «подогнан задним числом
в последнем коммите»).

Мета-тесты реестра (`backend/tests/test_auth_test_utils_debt.py`) прогонялись в составе
полного suite — все зелёные:
`test_detector_finds_known_stub_modules`, `test_no_new_stub_modules`,
`test_stub_test_functions_within_baseline`, `test_debt_registry_is_actual`,
`test_auth_utils_still_stubs_guard`.

### 2.2. Записи батча 2 не тронуты

`git diff --name-only 42ba923..4915e86` → ровно 5 путей:
`backend/tests/test_auth_test_utils_debt.py`, `backend/tests/test_norms_routes.py`,
`backend/tests/test_results_routes.py`, `backend/tests/test_revisions_routes.py`,
`docs/context/TASKS.md`.

Диф реестра `42ba923..4915e86` содержит только:
* удаление трёх строк батча 3 из `GUARD_STUB_MODULES` (`test_norms_routes`, `test_results_routes`,
  `test_revisions_routes`);
* `BASELINE_MODULES` 14 → 11, `BASELINE_TEST_FUNCTIONS` 120 → 97;
* добавленный блок комментариев батча 3.

Ни одна строка, абзац или цифра батча 2 (`test_decision_links_routes`, `test_decision_norms_routes`,
`test_route_200`, «15 / 121 → 14 / 120») не изменена — они остались контекстом дифа.

### 2.3. Живой гвард в трёх модулях

* `backend/tests/test_norms_routes.py` — `_app()` (157–177) подменяет только актора, сессию,
  репозитории проекта/членства/нормы и сервис; `apply_auth_overrides` не используется;
  мета-тест `test_guard_is_not_stubbed` (300–315) проверяет и отсутствие override, и наличие
  `enforce_ownership` в `norms_router.dependencies`; пары `test_foreign_norm_404` (317–340) /
  `test_member_norm_allowed` (342–362), `test_foreign_project_norms_404` (364–383) /
  `test_member_project_norms_allowed` (385–…); негатив требует и код 404, и тело
  `NOT_FOUND_DETAIL`.
* `backend/tests/test_results_routes.py` — та же схема: `_app()` (163–173), мета-тест (314–317),
  негативы с `NOT_FOUND_DETAIL` (347, 390).
* `backend/tests/test_revisions_routes.py` — `_app()` (294–309), мета-тест (598–601), негативы
  с `NOT_FOUND_DETAIL` (641, 702, 758), покрыты ветки `document_id`, `revision_id`
  (включая `/changes` и `/stop-flags`) и `change_id`.

Реестровый детектор это подтверждает машинно: на `4915e86` этих трёх модулей в
`_guard_stub_modules()` нет.

### 2.4. Прогоны

* `pytest backend/tests/ -q` → **1779 passed**, 3 warnings, 117.31 s. Ожидание «≥1779» выполнено.
* `ruff check backend/` → **Found 23 errors** — ровно база 23, новых замечаний батч не добавил.
* Точечно три модуля батча: **50 passed**.

---

## 3. Корректность rebase (отдельный раздел)

### 3.1. Код трёх модулей после rebase идентичен до-rebase-версиям

Доrebase-коммиты сохранены в reflog: `a4fc051` (norms), `7379f63` (results), `4d05e10` (revisions),
исходная база ветки — `ed59c68`.

| Модуль | Блоб до rebase | Блоб после rebase | Идентичны |
|---|---|---|---|
| `test_norms_routes.py` | `d5fad3a8…` (`a4fc051`) | `d5fad3a8…` (`6f19f95`) | **да** |
| `test_results_routes.py` | `cad58343…` (`7379f63`) | `cad58343…` (`60386a7`) | **да** |
| `test_revisions_routes.py` | `7daa948a…` (`4d05e10`) | `7daa948a…` (`4915e86`) | **да** |

Побайтовое совпадение блобов — сильнее, чем сравнение диффов: содержимое трёх модулей при
разрешении конфликтов не пострадало ни на байт. Потерянных/переписанных правок кода нет.

### 3.2. Реестр: цифры пересчитаны под новую базу, а не перенесены механически

Это главное место, где rebase мог испортить работу, и оно сделано правильно. Реестр в
до-rebase-цепочке считался от базы `ed59c68` (17 / 132): `a4fc051` → 16 / 126,
`7379f63` → 15 / 119, `4d05e10` → 14 / 109 (пересчитано независимо, совпадает с реестром
на каждом из этих коммитов). После rebase на `42ba923` (где уже влит батч 2: 14 / 120) цепочка
пересчитана от новой базы: 13 / 114 → 12 / 107 → 11 / 97, и добавлен явный абзац,
фиксирующий причину пересчёта («исходная точка — реестр батча 2, а не 17 / 132 из ветки
батча 3»). То есть конфликт реестра разрешён как **пересчёт от фактической базы**, а не как
«взять свою сторону».

Побочное следствие, важное для честности цифр: абсолютные числа до-rebase и после rebase
различаются (16/126 против 13/114 на шаге 1). Это не расхождение, а следствие того, что
батч 2 убрал из реестра 3 модуля / 12 тест-функций.

### 3.3. Чужие правки батча 2 при разрешении конфликтов не пропали

* `docs/context/TASKS.md`: диф `42ba923..4915e86` — чисто аддитивный (`@@ -1107,6 +1107,33 @@`),
  раздел батча 2 и ссылка на `_analysis/gip_debt1_batch2.md` остались контекстом, ничего не
  удалено и не переписано.
* Реестр: см. п. 2.2 — выбыли только три модуля батча 3.
* Файлы батча 2 (`test_decision_links_routes.py`, `test_decision_norms_routes.py`,
  `test_route_200.py`) в диф не входят вовсе.

**Вывод по rebase:** содержимое не потеряно, конфликты разрешены корректно, код трёх модулей
идентичен до-rebase-версиям, реестр и журнал пересчитаны от новой базы и внутренне согласованы.

---

## 4. Мутации: независимое воспроизведение

Worktree создан **вне репозитория** (`git worktree add --detach` на `4915e86`), после проверки
удалён (`git worktree remove --force`, `git worktree list` — только основной рабочий каталог).
Код основного репозитория не изменялся. Базовая линия в worktree до мутаций: 50 passed.

**M1** — `ensure_access` → `return` в `backend/src/domain/services/project_access.py`
(гвард перестаёт отказывать):

```
7 failed, 43 passed
test_norms_routes.py::TestNormsRoutes::test_foreign_norm_404
test_norms_routes.py::TestNormsRoutes::test_foreign_project_norms_404
test_results_routes.py::TestResultsRoutes::test_foreign_result_404
test_results_routes.py::TestResultsRoutes::test_foreign_project_results_404
test_revisions_routes.py::TestRevisionsRoutes::test_foreign_document_revisions_404
test_revisions_routes.py::TestRevisionsRoutes::test_foreign_revision_404
test_revisions_routes.py::TestRevisionsRoutes::test_foreign_change_decision_404
```

**M2** — `_not_found()` в `backend/src/adapters/api/access.py` отдаёт 200 вместо 404:

```
7 failed, 43 passed — ровно те же семь имён
```

Имена упавших **совпадают посимвольно** со списком в задании. Показательно, что при M2
бизнес-404-кейсы (`test_get_norm_not_found` и т.п.) не падают: они получают 404 от сервиса, а
не от гварда — то есть новые изоляционные кейсы измеряют именно решение политики доступа.

---

## 5. Заявление про 422 в revisions

Проверено по коду, а не по рассказу.

* Механизм: `_ID = "<id>"` (`test_revisions_routes.py:70`) — плейсхолдер в таблицах операций
  (`DOCUMENT_OPERATIONS` 74–87, `REVISION_OPERATIONS` 90–105, `CHANGE_OPERATIONS` 108–115);
  `_body()` (320–325) подставляет id объекта **из пути** кейса.
* Прежний позитивный кейс `test_create_revision` уже отправлял `document_id` в теле и на базе
  `42ba923` (`rev_base.py:180–199` совпадает с HEAD `400–420`) — то есть 422 возник не в старом
  кейсе, а в **новых парных POST-кейсах**, где тело писалось без id объекта.
* Подстановка id из пути — не ослабление проверки: тело и путь обязаны ссылаться на один объект,
  иначе позитив падает на валидации DTO. Настоящая проверка доступа при этом остаётся в силе —
  подтверждено мутациями: при M1 и M2 все три negative-POST-кейса (`/revisions`, `/changes`,
  `/stop-flags`, `/decision`) падают, то есть после правки они упираются в гвард, а не в 422.
* Проверки валидации не заглушены: `test_create_revision_invalid_version` (550–561) и
  `test_create_change_empty_field` (563–572) по-прежнему требуют 422.

**Оценка: заявление исполнителя корректно.** Плейсхолдер — законное исправление тестовых данных
(«тело ссылается на тот же объект, что и путь»), а не подгонка проверки под зелёный результат.
Остаточное наблюдение (INFO, не дефект батча): `test_create_revision_invalid_version`
отправляет тело вообще без `document_id`, поэтому 422 там может прийти и от отсутствия id, и от
`version < 1` — кейс не различает, какой валидатор сработал (так было и до батча 3).

---

## 6. Находки

Формат: `<файл>:<строка>` / проблема / серьёзность / как исправить.

**BLOCKER — нет.**

**MAJOR — нет.**

**MINOR:**

1. `docs/context/TASKS.md:1110` / заголовок раздела батча 3 говорит «(13 модулей / 114 тестов)»,
   хотя тот же раздел ниже и реестр дают итог «11 модулей / 97 тест-функций»; 13/114 — это
   промежуточная точка шага 1, отсюда расхождение с метрикой на момент коммита / **MINOR** /
   переписать заголовок на «(11 модулей / 97 тестов)» либо «(13/114 → 12/107 → 11/97)».
2. `backend/tests/test_auth_test_utils_debt.py:160` (и `:69`, `:124`, `:137`) / реестр ссылается
   на записки `_analysis/gip_debt1_batch3.md`, `_analysis/gip_debt1_batch2.md`,
   `_analysis/gip_debt1_pilot.md`, `_analysis/gip_debt1_traps.md` как на доказательство мутаций,
   но каталога `_analysis/` в репозитории нет вовсе (`git ls-files` пуст, каталог отсутствует);
   провенанс доказательств из коммита недоступен / **MINOR** / либо положить записки в
   репозиторий (например `docs/analysis/`), либо сослаться в комментарии на отчёт аудита в
   `docs/audit/`, который содержит воспроизводимые мутации; на будущее — не ссылаться из
   отслеживаемого файла на неотслеживаемый артефакт.
3. `backend/tests/test_auth_test_utils_debt.py:110–114` / в блоке комментариев реестра остался
   дубль ранней записи о пилоте («178 → 141 тест-функция, 21 → 18 модулей»), который
   противоречит фактической истории того же файла (пакет Г9: 172 → 175 → 178, затем 188 → 172
   по вердикту Г12) и делает цепочку чисел нечитаемой / **MINOR** / удалить дублирующий абзац
   110–114, оставив одну каноническую запись о пилоте (61–74).
4. `backend/tests/test_auth_test_utils_debt.py:43` и новые абзацы (`:152–170`) / все записи
   батча 3 датированы «05.07.2026», тогда как коммиты ветки — 12.12.2026, абазовый комментарий
   говорит «baseline 10.12.2026»; даты в реестре вводят в заблуждение при сверке истории /
   **MINOR** / привести даты новых абзацев к дате коммита (12.12.2026) или к дате отчёта.
5. `backend/tests/test_auth_test_utils_debt.py:242–254` / `test_stub_test_functions_within_baseline`
   делает `GUARD_STUB_MODULES[name]` без проверки наличия: если появится новый модуль-заглушка,
   тест упадёт с `KeyError`, а не с внятным сообщением (диагностика хуже, чем у
   `test_no_new_stub_modules`) / **MINOR** / заменить на `GUARD_STUB_MODULES.get(name, 0)` и
   выводить список новых модулей в сообщении.

**INFO:**

6. `backend/tests/test_revisions_routes.py:550–561` / `test_create_revision_invalid_version`
   отправляет тело без `document_id`, поэтому 422 не доказывает срабатывание именно правила
   `version < 1` / **INFO** / добавить `document_id: str(document_id)` в тело, чтобы 422
   однозначно приходил от проверки версии.
7. `backend/tests/test_norms_routes.py:337–340`, `test_results_routes.py`, `test_revisions_routes.py` /
   негативные изоляционные кейсы проверяют 404 циклом по таблице операций, а не
   `parametrize` (в отличие от парных позитивов) — при падении в отчёте видно один тест, а не
   конкретную операцию; различимость есть через `assert ..., (method, response.text)` /
   **INFO** / при желании привести к `parametrize` для поштучной диагностики.

---

## 7. Что вне проверки

* Модули батча 2 (`test_decision_links_routes.py`, `test_decision_norms_routes.py`,
  `test_route_200.py`) как таковые не переаудированы — проверено только, что батч 3 их не
  задел и не потерял их записи в реестре и `TASKS.md`.
* Остальные 11 модулей реестра (`test_rfis_routes`, spine-модули и др.) — только как числа;
  качество их кейсов не переоценивалось.
* Семантика самого гварда (`adapters/api/access.py`, `domain/services/project_access.py`)
  принята как есть; аудит не пересматривал правило fail-closed/404.
* Frontend, БД, миграции, `docs/context/*` кроме диффа `TASKS.md` — вне периметра.
* Push/merge не выполнялись (запрещено условиями). Ветка остаётся на `4915e86`.

## 8. Состояние рабочего дерева на момент аудита

`git status --short` до и после аудита одинаков: три чужих untracked-пути (`.dsh/`,
`frontend/src/lib/utils.ts`, `gip-assistant_plan_waves_M1-M5.md`) — не тронуты.
Ни `git checkout --`, ни `git restore`, ни чистка не применялись. Временный worktree для
мутаций удалён, `git worktree list` содержит только основной каталог.
