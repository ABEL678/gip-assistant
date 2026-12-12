# Аудит батча 6 долга №1 (изоляция) — последний обычный батч раскатки

**Ветка:** `fix/gip-isolation-batch6`, база `main` = `051fb9d`
**Коммиты батча:** `7d0a87b` (шаг 1, `test_decisions_routes.py`), `16dc7d6` (шаг 2, `test_rfis_routes.py`)
**Диапазон проверки:** `git diff 051fb9d..16dc7d6` — ровно 4 файла:
`backend/tests/test_auth_test_utils_debt.py`, `backend/tests/test_decisions_routes.py`,
`backend/tests/test_rfis_routes.py`, `docs/context/TASKS.md`.
**Записка исполнителя:** `C:\Users\abelo\Stream Harness\_analysis\gip_debt1_batch6.md`
**Аудитор:** код-ревьюер (независимая сессия, код не менялся)

---

## 1. Вердикт

**APPROVE с замечаниями MINOR.** Блокеров и MAJOR нет.

Сторожевой кейс детектора заглушек после переноса **не стал формальным** — он ловит
возврат заглушек и поломку обеих веток скана; это подтверждено собственными
экспериментами (раздел 4). Реестр согласован с фактом на обеих точках ветки
(5/55 → 4/46 → 3/27), spine-тройка не тронута, оба модуля действительно на живом
гварде, мутации M1/M2/M3 воспроизводятся с точностью до имён и чисел.

---

## 2. Проверки (что и как проверялось)

| проверка | результат | как |
|---|---|---|
| `main` не сдвинут | ✅ `051fb9d` | `git log --oneline main -1` |
| состав батча | ✅ 4 файла, spine-тройка не менялась | `git diff --name-only 051fb9d..16dc7d6` |
| полный прогон | ✅ **1818 passed**, 3 warnings, 125.40s (база 1812 + 6 новых тест-функций) | `.venv\Scripts\python.exe -m pytest backend/tests/ -q` |
| линтер | ✅ **23 errors** = база 23 | `.venv\Scripts\python.exe -m ruff check backend/` |
| реестр на типе ветки | ✅ 5 passed (`3 модуля / 27`) | `pytest backend/tests/test_auth_test_utils_debt.py` |
| реестр на `7d0a87b` | ✅ 5 passed, `BASELINE_MODULES = 4`, `BASELINE_TEST_FUNCTIONS = 46` | detached-worktree, `git show 7d0a87b:…` |
| заглушка `enforce_ownership` в модулях | ✅ отсутствует: только `assert enforce_ownership not in app.dependency_overrides` | grep по `backend/tests` |
| негативы 404 + тело | ✅ `test_foreign_decisions_404` (5 веток), `test_foreign_rfi_resources_404` (6 веток) — `status == 404` и `detail == NOT_FOUND_DETAIL` | `test_decisions_routes.py:363-365`, `test_rfis_routes.py:586-588` |
| отделение 404 роута от 404 гварда | ✅ `test_get_decision_not_found` / `test_get_rfi_not_found`: `detail != NOT_FOUND_DETAIL` | `test_decisions_routes.py:240`, `test_rfis_routes.py:363` |
| пары позитивов | ✅ `test_member_decisions_200` (200/201/204), `test_member_rfi_resources_200` (200/201/200/200/200/204) | `test_decisions_routes.py:369+`, `test_rfis_routes.py:592+` |
| мета-тест «гвард не заглушён» в каждом модуле | ✅ `test_guard_is_not_stubbed` в обоих, проверяет и `enforce_ownership`, и `require_permission` в `router.dependencies` | `:305-323`, `:526-544` |
| актор негатива не администратор | ✅ `make_actor()` → `UserRole.GIP` (`auth_test_utils.py:50`), поэтому 404 не может прийти от ролевого гейта | `auth_test_utils.py:50-57` |
| числа в `TASKS.md` | ✅ «5 → 4 модуля, 55 → 46 тест-функций», «4 → 3 модуля, 46 → 27», «3 модуля / 27 тестов» — совпадают с реестром и с замером | `docs/context/TASKS.md:1207,1224,1231,1239-1241` |
| отчёты батчей 2–5 на месте | ✅ `docs/audit/2026-12-15-gip-isolation-batch{2,3,4,5}.md` | листинг каталога |

### 2.1 Мутации (воспроизведены, отдельный worktree `C:\Users\abelo\gip-b6-audit` на `16dc7d6`)

Базовая точка (2 модуля + реестр): **39 passed** — совпало с запиской.

| мутация | точки правки | упавшие кейсы | числа |
|---|---|---|---|
| **M1** `project_access.ensure_access` → `return` | `backend/src/domain/services/project_access.py` | `test_foreign_decisions_404`, `test_foreign_rfi_resources_404` | `2 failed / 37 passed` ✅ |
| **M2** `access._not_found` → HTTP 200 | `backend/src/adapters/api/access.py:114-115` | те же два | `2 failed / 37 passed` ✅ |
| **M3** членство «всем» (`member_repo_stub(PERMISSIVE_MEMBERSHIP)` в обоих `_app`) | `test_decisions_routes.py`, `test_rfis_routes.py` | те же два | `2 failed / 32 passed` ✅ |

Имена кейсов в задании совпали дословно: `test_foreign_decisions_404`,
`test_foreign_rfi_resources_404`. Мета-тесты `test_guard_is_not_stubbed` при всех
трёх мутациях **зелёные** — негатив падает именно на снятой защите изоляции.

---

## 3. Реестр долга и что осталось

`backend/tests/test_auth_test_utils_debt.py`:

* `GUARD_STUB_MODULES` = `{test_spine_pull_routes.py: 6, test_spine_k0_routes.py: 15, test_spine_routes.py: 6}`,
  `BASELINE_MODULES = 3`, `BASELINE_TEST_FUNCTIONS = 27` (строки 47–51, 72, 228);
* шаг 1 `7d0a87b`: 5/55 → **4/46** (проверено на detached-worktree коммита — 5 passed);
* шаг 2 `16dc7d6`: 4/46 → **3/27** (проверено на типе ветки — 5 passed);
* `test_debt_registry_is_actual` дополнительно сверяет `len(registry)` и сумму с
  константами, то есть «забыли поправить константу» тоже краснеет.

**В реестре осталась только spine-тройка осознанно** (комментарий 117–121, 206–207,
216–220): изоляция К0-a и pull К4/К5 решается по **телу** запроса, а
`enforce_ownership` тела не читает — заглушка гварда в этих модулях инертна,
конвертировать их ради метрики нечего; изоляцию этих путей закрывают парные кейсы
и `test_membership_isolation.py`. Это архитектурное решение владельца, в батче не
трогалось: диффа по трём spine-файлам нет.

---

## 4. Главный риск: сторож детектора заглушек — ловит или формален?

### 4.1 Что именно изменилось

До батча `test_detector_finds_known_stub_modules` опирался на
`test_decisions_routes.py` (ветка «импорт `apply_auth_overrides`»). Модуль выбыл из
реестра, поэтому сторож перенесён на модули, которые **остаются** в реестре
(цикл по `GUARD_STUB_MODULES`), а import-ветка скана поставлена под сторож на
синтетическом источнике `_STUB_BY_HELPER_IMPORT` / `_STUB_BY_OVERRIDE`
(`test_auth_test_utils_debt.py:264-306`).

### 4.2 Мои эксперименты (worktree `C:\Users\abelo\gip-b6-audit` на `16dc7d6`, вне репозитория и вне `%TEMP%`)

База во всех прогонах — только файл реестра (5 тест-функций), эталон — `5 passed`.

| # | эксперимент | ожидание | факт | вывод |
|---|---|---|---|---|
| **E1b** | заглушка через **импорт общего хелпера** возвращена в **переведённый** `test_rfis_routes.py` | мета-тесты красные | **3 failed / 2 passed**: `test_no_new_stub_modules`, `test_stub_test_functions_within_baseline`, `test_debt_registry_is_actual` | дыры нет: возврат заглушки в уже переведённый модуль замечается (именно за счёт сравнения множеств с реестром, а не сторожа) |
| **E2** | заглушка через **прямую строку** `app.dependency_overrides[enforce_ownership] = lambda: None` возвращена в переведённый `test_decisions_routes.py` | то же | **3 failed / 2 passed** (те же три) | то же по второй форме скана |
| **E3** | снять заглушку с модуля **реестра** (`test_spine_routes.py`) | красные | **3 failed / 2 passed**: `test_detector_finds_known_stub_modules`, `test_no_new_stub_modules`, `test_debt_registry_is_actual` | сторож смотрит на **живые** модули реестра, а не на выбывший файл |
| **E7** | **добавить** ещё одну заглушку в модуль, который **уже** в реестре | зелёные (долг не вырос) | **5 passed** | это не формализм: модуль уже посчитан как долг, число тест-функций не изменилось |
| **E8** | новая тест-функция под заглушкой в модуле реестра (6 → 7) | красные | **2 failed / 3 passed**: `test_stub_test_functions_within_baseline`, `test_debt_registry_is_actual` | рост долга внутри модуля тоже замечается — это и есть содержательный смысл пункта «заглушка в модуль реестра» |
| **E4** | **сломать import-ветку скана** (убрать обход `ast.ImportFrom` в `_stubs_guard`) — задание (б) | `test_detector_finds_known_stub_modules` падает | **1 failed / 4 passed** — ровно один `test_detector_finds_known_stub_modules` | требование (б) выполнено; без синтетического источника эта поломка прошла бы молча |
| **E5** | сломать regex прямой подмены (`_GUARD_OVERRIDE`) | красные | **4 failed / 1 passed** (сторож + `test_auth_utils_still_stubs_guard` + оба порога) | ветка прямой подмены держится на **живых** модулях реестра, не на синтетике |
| **E6** | сломать сам скан (`TESTS_DIR.glob("*.py")` → заведомо пустой) | красные | **3 failed / 2 passed** | поломка сборщика метрики тоже замечается |

**Итог по риску:** сторож **ловит**. Синтетическая часть (`_detects`) — это
юнит-тест самого детектора, а не проверка «сам себя»: строка-литерал живёт в
тесте, функция `_stubs_guard` — в рабочем коде, и их поломка по отдельности
различима (E4 ловит поломку кода при неизменном литерале, E5 — поломку regex).
Плюс независимый второй сторож `test_auth_utils_still_stubs_guard` смотрит на
**реальный** файл `auth_test_utils.py`. Задание (в) закрыто E1b/E2: дыры нет.

### 4.3 Остаточный риск (не формализм, но зафиксировать)

| файл:строка | проблема | серьёзность | как исправить |
|---|---|---|---|
| `backend/tests/test_auth_test_utils_debt.py:299-302` | после батча 6 import-ветку скана не проверяет **ни один живой модуль**: она держится только на синтетическом литерале. Одновременная правка `_stubs_guard` и `_STUB_BY_HELPER_IMPORT` (осознанный рефакторинг «заодно») прошла бы незамеченной — живого якоря нет | MINOR | оставить как есть приемлемо, но дешевле закрыть: добавить в `_detects`-блок проверку на **реальном** файле — `assert _stubs_guard(auth_test_utils_src, ast.parse(auth_test_utils_src))` для `auth_test_utils.py` (якорь для ветки прямой подмены на реальном исходнике), а в комментарии строк 269–272 явно записать: «import-ветка покрыта только синтетикой; при появлении нового модуля-заглушки покрытие вернётся автоматически через `test_no_new_stub_modules`» |
| `backend/tests/test_auth_test_utils_debt.py:268-271` / `271-278` | формулировка комментария «Обе строки — ровно те формы, которые скан обязан узнавать» читается как гарантия полноты, хотя скан узнаёт лишь **две** формы (см. ниже) | INFO | уточнить: «две обязательные формы; прочие формы подмены (см. …) сканом не покрыты» |

---

## 5. Находки

### Блокеры

Нет.

### MAJOR

Нет.

### MINOR

| файл:строка | проблема | серьёзность | как исправить |
|---|---|---|---|
| `backend/tests/test_auth_test_utils_debt.py:38-41` | скан распознаёт только две формы заглушки: `from … import apply_auth_overrides` (AST) и `dependency_overrides[deps.]enforce_ownership` (regex). Мимо проходят: `import backend.tests.auth_test_utils as u; u.apply_auth_overrides(app)`, `app.dependency_overrides[access.enforce_ownership]` (regex допускает только префикс `deps.`), `app.dependency_overrides.update({enforce_ownership: …})`, а также условная подмена вида `if os.getenv(…): overrides[enforce_ownership] = …` | MINOR | расширить `_GUARD_OVERRIDE` до `r"dependency_overrides\s*\[\s*[\w.]*enforce_ownership\s*\]"` (любой префикс модуля) и добавить в `_stubs_guard` ветку «в модуле есть и `import … auth_test_utils`, и обращение `.apply_auth_overrides`»; на каждую новую форму — строка в `_detects`-стороже |
| `backend/tests/test_auth_test_utils_debt.py:254` | скан не рекурсивный (`TESTS_DIR.glob("*.py")`): модуль-заглушка в подпакете `backend/tests/<sub>/` выпал бы из метрики. Сейчас подпакетов с тестами нет (проверено: 0 файлов `test_*.py` вне корня `backend/tests`), поэтому это не сегодняшняя дыра | MINOR | заменить на `TESTS_DIR.rglob("test_*.py")` (при этом `path.name` как ключ реестра сохранится) либо оставить, но добавить сторожевой assert `not any(TESTS_DIR.glob("*/test_*.py"))` |
| `backend/tests/test_auth_test_utils_debt.py:332-336` | новый модуль-заглушка даёт не внятное падение, а `KeyError` в `GUARD_STUB_MODULES[name]` внутри `grew`-словаря: тест краснеет, но сообщение «долг вырос: …» не выводится, диагностика хуже, чем у соседнего `test_no_new_stub_modules` (правилось не в этом батче) | MINOR | `GUARD_STUB_MODULES.get(name, 0)` — тогда `grew` покажет новый модуль с его фактическим числом |

### INFO

| файл:строка | наблюдение | как исправить |
|---|---|---|
| `backend/tests/test_auth_test_utils_debt.py:72`, `:228` | `BASELINE_MODULES` / `BASELINE_TEST_FUNCTIONS` теперь дублируют `len(GUARD_STUB_MODULES)` / `sum(...)` — два источника правды, но `test_debt_registry_is_actual` сверяет их между собой, поэтому рассинхрон краснеет | можно оставить; при следующем батче проще удалить константы и считать из словаря |
| `backend/tests/test_decisions_routes.py:155-161`, `test_rfis_routes.py:155-161` | бизнес-кейсы идут с актором `TEST_USER` (`role=ADMIN`, `is_admin=False`) и `member_scope=PERMISSIVE_MEMBERSHIP`: ветку гварда «членство» они не исполняют вовсе (админ проходит по политике, членство — «всем»). Изоляцию измеряют только парные кейсы, и это ровно то, что заявлено в отчёте — но стоит помнить: 9+17+3 бизнес-кейсов о гварде ничего не говорят | ничего не менять; в докстринге модулей уже сказано, что гвард живой, важна формулировка «изоляцию измеряют парные кейсы», она есть |
| `backend/tests/test_auth_test_utils_debt.py:53,102` и `docs/context/TASKS.md:1207` | даты в записях реестра/журнала («12.12.2026») не совпадают с датой файлов отчётов (`2026-12-15-…`). Так же было в батчах 2–5 — не регрессия батча 6, но журнал и отчёты расходятся по дате | привести дату записи батча 6 к дате отчёта либо явно указать в `TASKS.md`, что дата записи — дата работы, а отчёт датируется датой приёмки |
| записка `_analysis/gip_debt1_batch6.md:149-150` | «реестр на detached-worktree `7d0a87b` — 17 passed»: у меня на `7d0a87b` файл реестра даёт **5 passed** (в файле 5 тест-функций), 17 не воспроизводится — вероятно, в том прогоне участвовали другие файлы. Цифра в записке без указания состава прогона | указать в записке состав прогона (`pytest <список файлов>`) либо заменить на 5 passed |
| `docs/audit/2026-12-15-gip-isolation-batch6.md` (эта строка) | артефакт аудита добавлен в репозиторий через `git add -f` (каталог отчётов игнорируется) — так же, как отчёты батчей 2–5 | — |

### Замечания вне диапазона (не раскрываю)

* `backend/src/adapters/api/access.py` — изоляция по-прежнему на
  `projects.owner_user_id` + членство; переезд на членство целиком — R3.1, вне батча.
* Spine-тройка в реестре — архитектурное решение владельца (изоляция по телу
  запроса), батч 6 её не касается.

---

## 6. Отдельно про качество самих тестов батча

* **Негатив и позитив — настоящая пара:** одна и та же строка (`guard.decision.id`,
  `guard.task.id`), одни и те же запросы, меняется только членство актора
  (`member_scope=uuid4()` ↔ `guard.project_id`). Негатив не может «позеленеть»
  из-за посторонней поломки — E3/M1/M2/M3 это подтверждают поимённо.
* **Строки существуют:** фейки гварда отдают реальные сущности, поэтому 404 в
  негативе — решение политики доступа, а не отсутствие строки; собственные 404
  роутов отделены проверкой `detail != NOT_FOUND_DETAIL`.
* **Поймана и исправлена содержательная ошибка сборки теста** (оба `_GuardRepos`
  расходились, если не передать `guard=guard`) — исправление по существу, а не
  подгонка фейка: проект негатива остаётся чужим, позитива — своим.
* **Дедупликация RFI** (`TestRfiProposalDedup`) переведена на тот же живой гвард,
  поведение не менялось — регрессии нет (полный прогон 1818 passed).
* Новых хелперов не заведено: `make_actor`, `project_repo_stub`, `member_repo_stub`,
  `PERMISSIVE_MEMBERSHIP`, `empty_session` из `backend/tests/auth_test_utils.py`
  переиспользованы — копий фейков по модулям нет.

---

## 7. Условия выполнения задания

* Код не менялся: все эксперименты шли в отдельном worktree
  `C:\Users\abelo\gip-b6-audit` (detached на `16dc7d6`), после каждого опыта файлы
  восстанавливались (`git -C … checkout --`), worktree удалён после работы;
  `git worktree list` — только основное дерево.
* Чужие untracked-файлы не тронуты: `.dsh/`, `frontend/src/lib/utils.ts`,
  `gip-assistant_plan_waves_M1-M5.md` — как были.
* `main` = `051fb9d`, пуша не было; текущая ветка `fix/gip-isolation-batch6`
  на `16dc7d6` + этот отчёт.
