# Независимый аудит: долг №1 (изоляция), батч 5 — три модуля на живом гварде + правка `auth_test_utils.py`

**Дата:** 15.12.2026
**Репозиторий:** `C:\Users\abelo\GIP-Assistant\gip-assistant`
**Ветка:** `fix/gip-isolation-batch5`, база `main` `011142a`
**Проверяемые коммиты:** `cac1eac` (document_versions) → `1abafdb` (release_stage_read) → `4750f44` (release_stage_scope)
**Аудитор:** code-reviewer
**Код не изменялся.** `main` = `011142a` (перепроверено `git rev-parse main`), HEAD ветки = `4750f44`.
Рабочее дерево содержало только чужие untracked (`.dsh/`, `frontend/src/lib/utils.ts`,
`gip-assistant_plan_waves_M1-M5.md`) — они не трогались. Мутационные прогоны выполнялись
в отдельном worktree вне репозитория (`C:\Users\abelo\_audit_b5_mut`), worktree удалён после
проверки (`git worktree list` содержит только основной клон).

---

## 1. Вердикт

**APPROVE с замечаниями (MINOR).** Блокеров и MAJOR нет.

Пять заявлений исполнителя подтверждены независимыми средствами: пересчёт реестра долга по
трём коммитам, чтение diff'а, полный прогон suite (`1812 passed`), `ruff` (`23` — база),
три воспроизведённые мутации в отдельном worktree, AST-пересчёт тест-функций.

**Главный вывод по безопасности правки `auth_test_utils.py`:** заглушка гварда **не
ослаблена и новых способов обойти гвард не появилось** (раздел 3). Общие фейки, вынесенные в
утилиту, подменяют ровно то, что гвард читает (актор, сессия, репозитории проекта/членства/
ресурса) — ту же самую поверхность, которую батчи 1–4 подменяли локальными копиями в каждом
модуле. Ни один новый хелпер не подменяет `enforce_ownership` / `require_permission` и не
выдаёт привилегию: всеядный фейк проекта отдаёт `owner_user_id=uuid4()` (актор никогда не
владелец), решение о доступе по-прежнему принимает доменная политика по членству, а
мутация «членство всем» (`member_repo_stub` разрешает любой проект) роняет все три негатива.

---

## 2. Заявления исполнителя: что проверено и чем

### 2.1. Заявление: три модуля переведены на живой гвард

Проверено чтением diff'а `011142a..4750f44` (6 файлов: 3 тест-модуля, `auth_test_utils.py`,
`test_auth_test_utils_debt.py`, `docs/context/TASKS.md`), прогоном suite и AST-пересчётом.

| модуль | `apply_auth_overrides` / прямой override гварда | изоляционные кейсы | тест-функций (AST) | мутация ↓ |
|---|---|---|---|---|
| `test_document_versions_routes.py` | нет / нет | `document_id`, `version_id` (чтение + download) | 10 (7 бизнес + 3 изоляц.) | `test_foreign_document_version_404` |
| `test_release_stage_read_routes.py` | нет / нет | `stage_id`, query `release_stage_id`, `decision_id`, `item_id` | 8 (5 + 3) | `test_foreign_stage_resources_404` |
| `test_release_stage_scope_route.py` | нет / нет | `stage_id` (sync), `decision_id` (send) | 9 (6 + 3) | `test_foreign_stage_and_decision_404` |

Мета-тест `test_guard_is_not_stubbed` присутствует в каждом из трёх модулей и проверяет
`enforce_ownership not in app.dependency_overrides` + наличие гварда в
`router.dependencies` (в `test_document_versions_routes.py` дополнительно
`require_permission` — корректно, у этого роутера есть `ROLE_GUARD`; у spine-роутера
объявлен только `AUTH_GUARDED`, `backend/src/adapters/api/routes/spine.py:83`, поэтому
проверять там ролевой гейт было бы неверно).

### 2.2. Заявление: формат негативов `404` + `NOT_FOUND_DETAIL`, парные позитивы

Подтверждено: все три негатива проверяют **и** статус `404`, **и**
`response.json()["detail"] == NOT_FOUND_DETAIL` импортированному из
`backend/src/adapters/api/access.py:81`, а не литералу. Пары позитивов
(`test_member_document_version_200`, `test_member_stage_resources_200`,
`test_member_stage_and_decision_200`) используют **те же строки и те же запросы**, меняется
только членство — заявленная парность выполняется буквально, а не на словах.

Проверено побочно: бизнес-кейс `test_download_version_not_found`
(`backend/tests/test_document_versions_routes.py`) дополнен утверждением
`detail != NOT_FOUND_DETAIL` — то есть различие «404 роута» и «404 гварда» зафиксировано
тестом, а не только комментарием.

### 2.3. Заявление: реестр 8/73 → 7/66 → 6/61 → 5/55

Пересчитано по каждому коммиту (`git show <c>:backend/tests/test_auth_test_utils_debt.py`):

| коммит | записей в `GUARD_STUB_MODULES` | сумма | `BASELINE_MODULES` | `BASELINE_TEST_FUNCTIONS` | внутренняя согласованность |
|---|---|---|---|---|---|
| `cac1eac` | 7 | 66 | 7 | 66 | ✅ |
| `1abafdb` | 6 | 61 | 6 | 61 | ✅ |
| `4750f44` | 5 | 55 | 5 | 55 | ✅ |

Совпадает с заявлением: 8/73 → 7/66 → 6/61 → 5/55, цифры консистентны на **каждой** точке
ветки (не только на HEAD). Косвенно подтверждено прогоном: `test_debt_registry_is_actual`
требует `measured == GUARD_STUB_MODULES` и `len(...) == BASELINE_MODULES`,
`sum(...) == BASELINE_TEST_FUNCTIONS` — все зелёные.

### 2.4. Заявление: `test_decisions_routes.py` и spine-тройка не тронуты

Подтверждено `git diff --name-only 011142a..4750f44`: `test_decisions_routes.py`,
`test_spine_routes.py`, `test_spine_k0_routes.py`, `test_spine_pull_routes.py` в diff'е
отсутствуют. `test_decisions_routes.py` по-прежнему содержит 9 тест-функций (AST) и остаётся
независимой опорой сторожевого кейса `test_detector_finds_known_stub_modules`.

### 2.5. Заявление: правка по существу в scope-модуле (`object()` → `ReleaseStage`)

Проверено по коду гварда. `enforce_ownership` для ветки `stage_id` вызывает
`stage_for_access(...)` → `stage_repo.get(stage_id)`, затем `_project(stage.project_id, ...)`
(`backend/src/adapters/api/access.py:454-461`, `209-223`). Прежняя заглушка `object()` при
**живом** гварде не могла работать вообще (`AttributeError` на `.project_id`), то есть
переход на доменную `ReleaseStage` — **предусловие**, а не подгонка под ожидаемый ответ.
Подгонки нет и по существу: `project_id` берётся из того же объекта этапа, который отдаёт
этап в тесте, у негативного кейса он **чужой** для актора (`member_scope=uuid4()`), у
позитива — тот же, что и членство. Фейк ветко-нейтрален по `stage_id` (как и всеядный
`project_repo_stub`) — это осознанный приём, чтобы 404 приходил от политики, а не от
«строки нет»; он зафиксирован в докстрингах модулей.

---

## 3. Отдельный раздел: правка `backend/tests/auth_test_utils.py` (главный риск батча)

**Вывод: безопасно. Заглушка не расширена, детектор не потерял чувствительность, нового
обхода гварда не появилось.**

### 3.1. Что именно изменилось

Добавлены `PERMISSIVE_MEMBERSHIP` (sentinel), `make_actor`, `project_repo_stub`,
`member_repo_stub`, `empty_session` (все — `backend/tests/auth_test_utils.py:41-105`) и
расширен докстринг модуля. Функция `apply_auth_overrides`
(`backend/tests/auth_test_utils.py:44-47`) **не изменилась ни на символ**:
`app.dependency_overrides[enforce_ownership] = lambda: None` на месте, `TEST_USER` не тронут.

### 3.2. Не стали ли заглушки шире

Проверено построчно:

* `make_actor(role=UserRole.GIP)` — `is_admin` по умолчанию `False`
  (`backend/src/domain/entities/user.py:19`), а `is_administrator()` читает только роль
  (`user.py:27-36`), значит актор изоляционных кейсов **не** администратор и проходит
  политику только по членству. Это не шире прежнего: локальные копии в батчах 1–4
  (`test_actions_routes.py:85-…`, `test_agents_routes.py:113`, `test_norms_routes.py:119`,
  `test_project_standards_routes.py:134`) делали ровно это же.
* `project_repo_stub` — «всеядный по id» фейк проекта. Ключевое: `owner_user_id=uuid4()`,
  то есть актор **никогда** не владелец проекта; колонка владельца в решении о доступе не
  участвует (`access.py:8-11`), политика спрашивает членство. Значит фейк не может выдать
  доступ — он лишь снимает «строки нет», чтобы 404 в негативе приходил от политики.
* `member_repo_stub(scope)` — решение по конкретному `project_id`; `PERMISSIVE_MEMBERSHIP`
  действует только там, где модуль явно его передал (все такие места — бизнес-кейсы, форма
  ответа, а не изоляция; см. 3.4).
* `empty_session` — генератор `None`; БД гварду не нужна, и это не влияет на решение о
  доступе (гвард читает репозитории, которые модуль подменяет).

### 3.3. Не появилось ли нового способа обойти гвард

Нет. Поверхность подмены расширилась **не качественно, а по факту переиспользования**: те же
`get_project_repo` / `get_project_member_repo` / `get_db_session` подменялись локально в
модулях батчей 1–4. Ни один новый хелпер не трогает `enforce_ownership`,
`require_permission`, `AccessDeniedError`, `NOT_FOUND_DETAIL` и не подменяет
`stage_repo`/`document_repo` глобально. Проверено мутацией M3 (раздел 4): если сделать
`member_repo_stub` всеядным («членство всем»), **все три** негатива падают — то есть даже
при ослаблении нового общего фейка защита ловится тестами.

### 3.4. Не потерял ли чувствительность детектор

Не потерял. Изменения в `backend/tests/test_auth_test_utils_debt.py` — только вычёркивание
трёх строк реестра и пересчёт baseline'ов; регэксп `_GUARD_OVERRIDE`
(`dependency_overrides[enforce_ownership]`), признак `_AUTH_HELPER` (`apply_auth_overrides`),
функции `_stubs_guard` / `_guard_stub_modules` и сторожевой кейс
`test_detector_finds_known_stub_modules` не изменялись. Опора сторожа —
`test_decisions_routes.py` — в diff'е отсутствует, то есть сторож не переориентирован на
собственный файл.

Граница чувствительности (не дефект батча, но её надо знать): детектор видит только
**заглушку гварда**. Класс «живой гвард + всеядный фейк» им не измеряется; от него защищают
только парные негативы (и M3 это подтверждает). См. находку INFO-3.

### 3.5. Остаточная дублируемость

Модули батчей 1–4 **не** переводились на новые общие фейки: локальные `_empty_session`,
`_project_repo_stub`, `_member_repo_stub` остались в ~10 модулях (`test_goals_routes.py:100`,
`test_premises_routes.py:93`, `test_projects_routes.py:72`, `test_decision_links_routes.py:100`,
`test_results_routes.py:114`, `test_revisions_routes.py:226`, `test_norms_routes.py:119`,
`test_project_standards_routes.py:134`, `test_agents_routes.py:113`,
`test_actions_routes.py:144` и др.). Заявка батча — «вынес общие фейки, чтобы не копировать по
модулям»; фактически копии пока сосуществуют. Это MINOR-недоделка консолидации, а не риск.

---

## 4. Мутации: независимое воспроизведение (worktree вне репозитория)

Окружение: отдельный git-worktree `C:\Users\abelo\_audit_b5_mut` (detached `4750f44`), прогон
тем же `.venv`, cwd = worktree (проверено, что `import backend` резолвится в копию worktree).
Запускались три модуля батча (`test_document_versions_routes.py`,
`test_release_stage_read_routes.py`, `test_release_stage_scope_route.py`).

| мутация | что снято | результат | упавшие |
|---|---|---|---|
| **M1** | `ensure_access(...)` в `access._project` заменён на `return project` | `3 failed, 24 passed` | `test_foreign_document_version_404`, `test_foreign_stage_resources_404`, `test_foreign_stage_and_decision_404` |
| **M2** | `_not_found()` отдаёт `200` вместо `404` | `3 failed, 29 passed` (с учётом модуля детектора) | те же три |
| **M3** (доп., главный риск батча) | `member_repo_stub`: `if True` — членство на любой проект | `3 failed, 24 passed` | те же три |

Имена упавших совпадают с заявленными в записке `_analysis/gip_debt1_batch5.md`. Все
парные позитивы (`test_member_*`) и все мета-тесты `test_guard_is_not_stubbed` при M1/M2/M3
**зелёные** — негатив падает именно на снятой защите, а не на посторонней поломке.
Worktree удалён (`git worktree remove --force`), каталог отсутствует, `git status` основного
клона не изменился (только чужие untracked).

---

## 5. Прогоны

| проверка | результат | ожидание |
|---|---|---|
| `pytest backend/tests/ -q` | **1812 passed**, 3 warnings, 111.9 s | ≥1812 ✅ |
| `ruff check backend/` | **Found 23 errors** | база 23 ✅ (не выросло) |
| `git rev-parse main` | `011142a1d091dc87044de01ac3665ef1c36af55d` | `011142a` ✅ |
| HEAD ветки | `4750f44` | ✅ |
| изменённые файлы батча | 6: 4 теста + `docs/context/TASKS.md` + `auth_test_utils.py` | только тесты/доки, production-код не тронут ✅ |

---

## 6. Находки

Формат: `<файл>:<строка>` / проблема / серьёзность / как исправить.

**Блокеров нет. MAJOR нет.**

1. `backend/tests/test_document_versions_routes.py:100`,
   `backend/tests/test_release_stage_read_routes.py:225`,
   `backend/tests/test_release_stage_scope_route.py:144` /
   `member_scope=PERMISSIVE_MEMBERSHIP` — **значение по умолчанию** в `_app` каждого из трёх
   модулей: изоляционный кейс, забывший передать `member_scope`, получит доступ и станет
   вакуумным (зелёным при снятой защите) — ровно тот класс ошибки, который батч закрывает.
   Сейчас все шесть изоляционных кейсов передают scope явно, поэтому дефекта нет. /
   **MINOR** /
   Сделать `member_scope` обязательным (keyword-only без дефолта) в `_app` либо добавить в
   `test_guard_is_not_stubbed` проверку, что изоляционные кейсы не используют дефолт
   (например, обязательный аргумент `scope_kind: Literal["allow", "deny"]`).

2. `backend/tests/auth_test_utils.py:89-96` / `member_repo_stub` **игнорирует `user_id`**:
   фейк вернёт членство при любом акторе, поэтому подмена актора в изоляционном кейсе
   (например, чужой пользователь того же проекта) этим фейком не ловится. / **MINOR** /
   Принимать ожидаемый `user_id` и возвращать `None` при несовпадении либо в докстринге
   зафиксировать ограничение («фейк по проекту, не по пользователю») и не писать на нём
   кейсы про смену актора.

3. `backend/tests/auth_test_utils.py:50-56` / `make_actor(role=UserRole.ADMIN)` молча создаёт
   администратора, который обходит политику членства: негативный кейс с таким актором будет
   вакуумным. / **MINOR** /
   `assert role != UserRole.ADMIN` (или отдельный хелпер `make_admin_actor()` для
   админ-кейсов), чтобы привилегированный актор изоляционных кейсов нельзя было получить
   неявно.

4. `backend/tests/test_release_stage_scope_route.py:151` / актор собирается inline
   (`User(id=uuid4(), name="Test", role=UserRole.GIP)`) вместо общего `make_actor()`: модуль
   выпадает из заявленной унификации фейков, а при появлении проверки `user_id` в
   `member_repo_stub` (находка 2) разъедется с соседними модулями. / **MINOR** /
   Заменить на `make_actor()` (роль та же — `GIP`, `is_admin=False`).

5. `backend/tests/test_release_stage_read_routes.py:237-247` / скелет гварда
   (`get_project_repo`, `get_project_member_repo`, `get_db_session`, репозитории этапа и
   бэклога) ставится **до** `for key, value in overrides.items()`, а `_base_overrides()`
   содержит `get_management_decision_repo` — то есть репозиторий решения для гварда
   приходит из бизнес-оверрайда, а не из изоляционного скелета (скрытая связь, порядок
   важен). / **MINOR** /
   Явно перенести `deps.get_management_decision_repo` в скелет `_app` (или добавить
   комментарий «guard читает этот же ключ; значение приходит из `_base_overrides`»), чтобы
   изоляционная обвязка читалась целиком в одном месте.

6. `backend/tests/test_auth_test_utils_debt.py:38-41, 223-243` / детектор долга измеряет
   только заглушку `enforce_ownership`; новый класс «живой гвард + всеядный фейк»
   (`PERMISSIVE_MEMBERSHIP` в изоляционном кейсе) им не виден. Защита сейчас — парные
   негативы (M3 подтверждает). / **INFO** /
   Опционально: расширить скан — модуль, импортирующий `PERMISSIVE_MEMBERSHIP` **и**
   содержащий изоляционный негатив, помечать как «требует ручной проверки», либо требовать
   явный `member_scope` в изоляционных кейсах (см. находку 1).

7. `backend/tests/auth_test_utils.py:59-77`, `backend/tests/test_document_versions_routes.py:62-89`,
   `backend/tests/test_release_stage_read_routes.py:196-220`, `test_release_stage_read_routes.py:257`,
   `backend/tests/test_release_stage_scope_route.py:80-100` / всеядность фейков по id:
   `project_repo_stub`, `_GuardRepos.document_repo/version_repo`, `_stage_repo_stub`,
   `_backlog_repo_stub` отдают строку на любой id. Для негативов это правильно (404 от
   политики, а не от «нет строки») и зафиксировано докстрингами, но означает, что кейсы
   «объекта нет» нельзя писать на этих же фейках. / **INFO** /
   Оставить как есть; при добавлении кейсов «объекта нет» использовать отдельный фейк с
   `return None` и проверять `detail`, а не только статус (в модуле версий это уже сделано
   через `detail != NOT_FOUND_DETAIL`).

8. `backend/tests/test_release_stage_scope_route.py:305` / мета-тест проверяет только
   `enforce_ownership` в `router.dependencies`, но не `require_permission`. / **INFO** —
   не замечание: spine-роутер объявляет `dependencies=AUTH_GUARDED`
   (`backend/src/adapters/api/routes/spine.py:83`), ролевой гейт живёт в обработчиках
   (`require_gip_or_admin`), проверять `ROLE_GUARD` на этом роутере было бы неверно. Факт
   зафиксирован, чтобы отличие от `test_document_versions_routes.py` не читалось как пропуск.

---

## 7. Что вне проверки

* Frontend, `gip-mcp-gateway`, alembic-миграции — вне diff'а батча.
* Поведение гварда на **реальных** репозиториях/БД: все прогоны — на фейках;
  интеграционный слой (реальная `project_members`, реальная цепочка версия → документ →
  проект) этой работой не покрывается.
* Модули батчей 1–4 (в этом батче не менялись) и оставшиеся в реестре spine-модули —
  предмет следующих батчей; их локальные копии фейков не рецензировались.
* `docs/context/TASKS.md` — проверено на согласованность чисел (8/73 → 7/66 → 6/61 → 5/55)
  и соответствие diff'у; стиль журнала не рецензировался.
* CI/пуш/мерж: не выполнялись, `main` не трогался, remote-ветки не затрагивались.
* Записка `_analysis/gip_debt1_batch5.md` сверена по цифрам, именам мутаций и именам
  тестов; фактическое содержимое её таблиц совпало с замером.
