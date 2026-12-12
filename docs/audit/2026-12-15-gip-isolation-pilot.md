# Аудит пилота долга №1 (изоляция): `main` 8ae190b..`c074c4a`, ветка `fix/gip-isolation-pilot`

**Дата:** 2026-12-15
**Аудитор:** независимый (только чтение кода + собственный временный worktree; код репозитория не менялся)
**Предмет:** три коммита `18eab78` (test_projects_routes), `89dfb8e` (test_premises_routes), `c074c4a` (test_goals_routes + TASKS.md)
**Основания для сверки:** `_analysis/gip_debt1_isolation_inventory.md`, записка исполнителя `_analysis/gip_debt1_pilot.md`

**Вердикт: APPROVE** — блокеров и мажоров нет; заявленные свойства пилота воспроизведены независимо,
включая мутации защит (M1, M3, M4) в собственном worktree. Замечания — MINOR/INFO, не блокирующие.

---

## 0. Состояние дерева и красные линии

| Проверка | Факт |
|---|---|
| `git status --short` (перед работой и после) | только три чужих untracked: `.dsh/`, `frontend/src/lib/utils.ts`, `gip-assistant_plan_waves_M1-M5.md` |
| `git rev-parse main` | `8ae190b` — не сдвинут, `main` не тронут |
| `HEAD` ветки | `c074c4a` (`fix/gip-isolation-pilot`) |
| `git checkout --` / `git restore` в основном дереве | не выполнялись ни разу |
| Мутации | только в собственном worktree `C:\Users\abelo\Stream Harness\_tmp\gip_audit_mut` (detached на `c074c4a`), после — удалён |
| Изменения аудитора в коде | нет; единственный артефакт — этот файл отчёта |

Замечание по окружению (не дефект пилота): Python-процессы в этой сессии не могут писать ни в `%TEMP%`,
ни в `C:\Users\abelo\_tmp` (`PermissionError` на `tempfile.mkstemp`), запись разрешена только под корнем
рабочей области. Поэтому worktree и `TMP`/`TEMP` размещены в `C:\Users\abelo\Stream Harness\_tmp\` —
воспроизводит оговорку исполнителя (§4 записки).

---

## 1. Что и как проверено (не «по докстрингам», а механически)

### 1.1. Заглушка действительно убрана, а не переименована

- `grep` по `apply_auth_overrides` во всех `backend/tests/*.py`: в трёх пилотных модулях строка осталась
  **только в докстринге** (`test_projects_routes.py:10`, `test_premises_routes.py:7`,
  `test_goals_routes.py:7`); импорта нет ни в одном (в остальных 15 модулях — импорт и вызов на месте).
- Полный список `dependency_overrides`, которые ставят `_app()` пилотных модулей:
  `get_current_user` (конкретный актор, не «всегда-системный»), `get_db_session` (`None`-сессия),
  репозитории, которые читает гвард (`get_project_repo`, `get_project_member_repo`, `get_premise_repo`,
  `get_goal_repo`), сервисы/хранилище/секции. **Ни одного** `dependency_overrides[enforce_ownership]`
  или `[require_permission]` (кроме самих мета-тестов, где они читаются).
- `app.dependency_overrides.clear()` (`test_premises_routes.py:235`, `test_goals_routes.py:358`) — это
  уборка **после** `yield` в фикстуре `client`, не обход гварда.
- «Тихий no-op» через пустой резолвер исключён: если бы какая-то репозиторная зависимость гварда
  осталась реальной, она получила бы `session=None` и упала бы исключением (500), а не пропустила запрос.
- Ключевое: `enforce_ownership` — router-level зависимость (`access.py:623-626`), поэтому «живой
  гвард» для негативных кейсов подтверждается не докстрингом, а падением кейсов при снятии защиты
  (см. §2).

### 1.2. Негативные кейсы различают гвард и ролевой гейт

- Все изоляционные кейсы идут с `ACTOR_ROLE = UserRole.GIP` (`test_projects_routes.py:53`,
  `test_premises_routes.py:~48`, `test_goals_routes.py:~44`) — при роли ниже ГИП негатив получил бы 403
  от `require_permission` (порядок `[*AUTH_GUARDED, *ROLE_GUARD]`).
- Каждый негативный кейс утверждает **и код 404, и тело**: `response.json()["detail"] == NOT_FOUND_DETAIL`
  (`test_projects_routes.py:367-369`, `test_premises_routes.py:566-567`, `:591-592`,
  `test_goals_routes.py:748-749`, `:794-795`). Это отсекает 404 «строки нет в фейке».
- Парные положительные кейсы есть во всех трёх модулях и проходят по тем же маршрутам:
  `test_member_reads_own_project` / `test_admin_reads_foreign_project` (projects),
  `test_member_premise_operations_allowed[3]` + `test_member_project_premises_list_and_create_allowed[2]`
  + `test_admin_reads_foreign_premise` (premises), `test_member_project_goal_allowed[4]` +
  `test_member_project_goals_list_and_create_allowed[2]` + `test_admin_reads_foreign_goal` (goals).
  «Тривиальный 404 на всём» не проходит: положительные кейсы требуют 200/201/204.
- Сервисы-моки в негативных кейсах отдают **найденный** объект (`mock_service.get.return_value = premise`,
  `mock_goal_service.get/update`, `mock_validator_service.validate`), поэтому при снятой защите кейс
  получает 200/204/201 и падает — подтверждено мутацией M1 (§2.2).

### 1.3. Мета-тест `test_guard_is_not_stubbed` — содержателен

Проверяется три инварианта на приложении, собранном тем же `_app()`, что и остальные кейсы:
`enforce_ownership not in app.dependency_overrides`, `require_permission not in app.dependency_overrides`,
`enforce_ownership in {d.dependency for d in router.dependencies}`
(`test_projects_routes.py:313-327`, `test_premises_routes.py:504-518`, `test_goals_routes.py:660-683`).
Это **не** поиск строки в исходнике: тест падает при реальном возврате заглушки — воспроизведено (M4, §2.3).
Ограничение (см. F1) — проверяется только `_app()`, не отдельный тест.

### 1.4. Реестр и отсутствие «тихого» ослабления

| Коммит | `BASELINE_MODULES` | `BASELINE_TEST_FUNCTIONS` | Прогон `test_auth_test_utils_debt.py` |
|---|---|---|---|
| `18eab78` | 20 | 174 | 5 passed (мой прогон в worktree) |
| `89dfb8e` | 19 | 159 | 5 passed (мой прогон в worktree) |
| `c074c4a` | 18 | 141 | 5 passed (в полном прогоне) |

Арифметика сходится: 178 − 4 (projects) = 174; 174 − 15 (premises) = 159; 159 − 18 (goals) = 141.
Реестр в каждом коммите соответствует своему дереву — промежуточные коммиты самосогласованы.

- Удалённых тестов нет: `git diff 8ae190b..c074c4a -U0 -- backend/tests` не содержит ни одной строки
  `-def test_`; удалённых `assert` — одна (`assert "test_premises_routes.py" in found` в
  `test_detector_finds_known_stub_modules`, заменена на `test_actions_routes.py`, т.к. premises вышла
  из долга; детектор по-прежнему утверждает два разных механизма — `apply_auth_overrides` и прямую подмену).
- `skip`/`xfail`/`no cover` в диапазоне не добавлено ни одной строки.
- `pytest backend/tests/ -q` (мой прогон в worktree на `c074c4a`, с локальным `.env`): **1696 passed**
  (111.65 s) — совпадает с заявленным.
- `ruff check backend/` (основное дерево, только чтение): **23 ошибки** — совпадает с базой.

### 1.5. Мутационная проверка исполнителя

Заявленные M1/M2/M3/M4 и их результаты воспроизведены независимо минимум в объёме M1/M3/M4 — §2.
Расхождений с запиской исполнителя не найдено (списки упавших кейсов совпали до имени).

---

## 2. Воспроизведение мутаций (собственный worktree)

**Где:** `git worktree add 'C:\Users\abelo\Stream Harness\_tmp\gip_audit_mut' --detach c074c4a`
(вне репозитория `gip-assistant`, `TMP`/`TEMP` перенаправлены в тот же каталог). Импорт проверен:
`import backend` → `...\_tmp\gip_audit_mut\backend\__init__.py` (мутации бьют по коду worktree, а не
основного дерева; editable-установка не перехватывает). `PYTHONPATH` = корень worktree.
Копия `.env` из основного дерева — только для интеграционного кейса на живой БД.

### 2.1. M0 — контроль

```
pytest test_projects_routes.py test_premises_routes.py test_goals_routes.py test_auth_test_utils_debt.py -q
→ 65 passed   (60 collected в трёх модулях: 8 + 24 + 28, плюс 5 реестра)
```
Совпадает с заявленным «65 passed». Восстановление после мутаций — копией файла из бэкапа /
`git checkout --` **внутри worktree**; `git status --short` после каждой — пусто.

### 2.2. M1 — «защита снята» (главная мутация)

Правка: `backend/src/domain/services/project_access.py`, `ensure_access(...)`:
`if not can_access_project(...)` → `if False:  # MUTATION M1` (политика всегда «доступ есть»).

```
pytest test_projects_routes.py test_premises_routes.py test_goals_routes.py -q -rf
→ 5 failed, 55 passed
FAILED test_projects_routes.py::test_foreign_project_returns_404_not_403
FAILED test_premises_routes.py::TestPremisesRoutes::test_foreign_project_premise_404
FAILED test_premises_routes.py::TestPremisesRoutes::test_foreign_project_premises_list_and_create_404
FAILED test_goals_routes.py::TestGoalsRoutes::test_foreign_project_goal_404
FAILED test_goals_routes.py::TestGoalsRoutes::test_foreign_project_goals_list_and_create_404
```
Падают **ровно** негативные кейсы (имена совпали с запиской исполнителя), все 55 положительных и
бизнес-кейсов остаются зелёными; характер падения — `assert 200 == 404`, то есть кейс действительно
измеряет отказ, а не побочный эффект.

### 2.3. M3 — «членство подделано» (антиподгонка фикстуры)

Правка: в `_member_repo_stub` модуля premises условие «членство только в своём проекте» заменено на
«членство на любой проект».

```
pytest test_premises_routes.py -q -rf → 2 failed, 22 passed
FAILED ...::test_foreign_project_premise_404
FAILED ...::test_foreign_project_premises_list_and_create_404
```
Фикстура не игнорируется: ключ по `project_id` — несущая часть доказательства. Положительные кейсы
остаются зелёными.

### 2.4. M4 — «возврат заглушки» (проверка мета-теста)

Правка: в каждый `_app(...)` трёх модулей добавлено `app.dependency_overrides[enforce_ownership] = lambda: None`.

```
pytest ... -k guard_is_not_stubbed -rf → 3 failed, 57 deselected
FAILED test_projects_routes.py::test_guard_is_not_stubbed
FAILED test_premises_routes.py::TestPremisesRoutes::test_guard_is_not_stubbed
FAILED test_goals_routes.py::TestGoalsRoutes::test_guard_is_not_stubbed
```
Мета-тест содержателен: тихий возврат заглушки ломает прогон.

**Постусловие:** все мутации сняты (`git -C <worktree> status --short` пуст), worktree удалён
(`git worktree list` — только основное дерево), основное дерево — те же три чужих untracked.

---

## 3. Находки

Формат: `файл:строка` / проблема / серьёзность / как исправить.

**BLOCKER: нет. MAJOR: нет.**

1. `backend/tests/test_projects_routes.py:313-327` (и аналоги `test_premises_routes.py:504-518`,
   `test_goals_routes.py:660-683`) / мета-тест проверяет только приложение, собранное `_app()`; заглушка,
   добавленная внутри конкретного кейса (`app.dependency_overrides[enforce_ownership] = ...` прямо в теле
   теста) или подмена `_member_repo_stub` через `monkeypatch`, мета-тестом не ловится / **MINOR** /
   добавить autouse-фикстуру, которая после каждого теста модуля сверяет `enforce_ownership`/
   `require_permission` во всех встреченных `dependency_overrides`, либо строить негативные кейсы только
   через `_app()` и запретить `monkeypatch` на репозиторные фейки правилом модуля.
2. `backend/tests/test_auth_test_utils_debt.py:135-145` (метрика `_guard_stub_modules`) / реестр считает
   модуль «закрытым» по одному признаку — отсутствию заглушки; модуль можно убрать из `GUARD_STUB_MODULES`,
   сняв заглушку и **не добавив ни одного** изоляционного кейса, и метрика этого не заметит (риск 1
   инвентаризации: считаются модули, а не доказательства) / **MINOR** / добавить второй порог
   «модули с живым гвардом И ≥1 кейсом, утверждающим 404 + `NOT_FOUND_DETAIL`» (AST/литеральный поиск),
   либо мета-тест уровня реестра «в модуле есть негативный изоляционный кейс».
3. `_analysis/gip_debt1_pilot.md:14-16` и `docs/context/TASKS.md` (журнал 05.07.2026) / числа «4 → 8»,
   «15 → 24», «18 → 28 функций» — это число **запускаемых кейсов** (collected), тогда как реестр считает
   `def test_*`: фактически определений 8 / 21 / 24 (проверено `pytest --collect-only` = 60 и подсчётом
   `def test_`). Две разные базы счёта в одном пакете — источник будущих ошибок при следующем снижении
   baseline / **MINOR** / писать «24 кейса (21 функция)» либо унифицировать базу счёта с реестром.
4. `backend/tests/test_premises_routes.py:551-575`, `:585-605`; `backend/tests/test_goals_routes.py:735-755`,
   `:780-800` / негативные кейсы итерируют несколько операций в одном тесте (`for method, suffix, body, _ in ...`),
   поэтому падение останавливается на первой незащищённой операции и остальные не проверяются; в мутационном
   выводе «какая именно операция не защищена» теряется / **MINOR** / параметризовать негатив так же, как
   положительные пары (`@pytest.mark.parametrize("method,suffix,body,_", OPERATIONS)`) — получится 5 → 11
   независимых кейсов с точной атрибуцией.
5. `backend/tests/test_goals_routes.py:930-950` / интеграционный кейс на живой БД идёт с живым гвардом и
   **реальным** `get_project_member_repo` (SQL `get_by_project_and_user` по `project_members`), то есть
   репозиторный уровень частично покрыт — записка (§7.4) заявляет «не проверен», что хуже факта; но
   негативного кейса на этом уровне нет (только положительный путь) / **INFO** / уточнить §7.4 («положительный
   путь SQL проверен интеграционным кейсом, негативный — нет») и по возможности добавить интеграционный
   негатив «чужой актор → 404 из живой БД».
6. `backend/tests/test_projects_routes.py:368` / только в projects негатив явно утверждает `!= 403`; в
   premises/goals 403 не исключается явно (его отсекает только `detail == NOT_FOUND_DETAIL`) / **INFO** /
   вынести общий хелпер `assert_isolation_404(response)` (код + тело + «не 403») и использовать во всех трёх
   модулях — тогда следующая конверсия получит готовый образец.
7. `backend/tests/test_goals_routes.py` (раздел изоляции) / пары «чужой → 404» нет для
   `POST /api/projects/{project_id}/goals/proposals` (`approve_goal_proposal`, там же ролевой гейт) и
   `GET .../goals/proposals`: ветка `project_id` закрыта соседними кейсами, но сами операции не проверены,
   а в инвентаризации они названы отдельным пунктом / **INFO** / добавить пару «член 200 / не-член 404»
   на `approve` с ролью `GIP` (иначе поймается 403 по роли) — операция меняющая, приоритет выше, чем у
   proposals-чтения.
8. `backend/tests/test_projects_routes.py:72-78` (`_project_repo_stub` отдаёт проект на **любой** id) /
   фейк «проект всегда существует» — не дефект (он нужен, чтобы 404 приходил именно от членства), но он же
   исключает проверку ветки «проекта нет» (`access.py:158-159`) из этих модулей / **INFO** / оставить как
   есть и знать: 404 «объекта нет» в пилоте не отличим от 404 «нет доступа» по построению — различает их
   только мутация (M1/M3), что и сделано.

### Замечания по честности отчёта исполнителя

Заявленное сверено:

| Заявление | Проверка | Итог |
|---|---|---|
| заглушка убрана в трёх модулях | grep импортов + M1/M4 | подтверждено |
| негативы требуют 404 + `NOT_FOUND_DETAIL`, не 403 | чтение кейсов; роль `GIP` | подтверждено |
| мета-тест в каждом модуле, падает при заглушке | M4 | подтверждено |
| реестр 21→18 / 178→141 | три коммита + прогон реестра | подтверждено |
| M1–M4 в отдельном worktree | M1/M3/M4 воспроизведены | подтверждено |
| `pytest 1696 passed`, `ruff 23` | прогон в worktree / основное дерево | подтверждено |
| «не покрыто: SQL, создание проекта (fail-open), spine/release_stage» | §3.5 + чтение политики | согласен, с оговоркой F5 (SQL-позитив есть) |

Скрытого/завышенного не найдено. Занижение одно — §7.4 записки (см. F5): репозиторный SQL на
положительном пути уже проверяется интеграционным кейсом.

---

## 4. Вердикт

**APPROVE.**

Пилот выполняет критерий приёмки инвентаризации в применённой части: тесты трёх модулей **падают при
снятии защиты** (M1) и при подмене членства (M3), мета-тест ловит возврат заглушки (M4), негативные кейсы
отличают отказ гварда (404 + `NOT_FOUND_DETAIL`) от ролевого 403, у каждого негатива есть парный
положительный, реестр долга снижен с доказательством, посторонние тесты не удалены и не заглушены.
Находки 1–4 — MINOR, их разумно внести в образец конверсии для оставшихся 18 модулей (особенно F2 —
иначе метрика продолжит считать модули, а не доказательства), но приёмку они не блокируют.

---

## 5. Что осталось вне проверки

1. **Репозиторный SQL в негативе** — не проверен ни пилотом, ни аудитом (фейки репозиториев; живая БД
   использована только в положительном интеграционном кейсе целей).
2. **Spine-тройка и `release_stage_*`** — вне пилота осознанно; изоляция там по телу запроса, гвард тела
   не читает (`access.py:271-275`, 502-505). Аудитом не перепроверялось (вне диапазона).
3. **Остальные 18 модулей реестра (141 кейс)** — не проверялись; их цифры приняты по прогону реестра.
4. **Изоляция создания проекта** — fail-open по конструкции, кейсами не проверяется (зафиксировано
   исполнителем и подтверждено чтением `access.py:502-505`).
5. **M2 исполнителя** (подмена 404→200 в `access._project`) не воспроизводился отдельно: ожидаемый
   результат совпадает с M1 по построению (обе ломают один путь решения), дополнительной информации он
   не даёт.
6. **Прогон в прочих окружениях/CI** — не выполнялся; локальный прогон был в worktree с локальным `.env`.

---

*Аудит выполнен в режиме только чтения кода; изменён единственный файл — этот отчёт. Код репозитория,
`main` и чужие untracked-файлы не тронуты; временный worktree удалён.*

— code-reviewer
