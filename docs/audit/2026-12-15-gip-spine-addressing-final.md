# Аудит 15.12.2026 — адресация pull по коду проекта (повторное подтверждение)

Пакет: ветка `feat/spine-address-ownership`, правки `1f089e7` (MAJOR-4) и
`aebeb83` (MAJOR-1/2/3), коммит-база `5ffc994`. `main` = `f4ebf07` (сверено).
Код не правился; мутации гонялись в отдельном worktree на `aebeb83`
(импорт подтверждён: `...\.audit-wt\<wt>\backend\src\...`), после удалены.

## Подтверждение по четырём MAJOR

- **MAJOR-1 — ИСПРАВЛЕН.** Мутация M1a (в `access.py:365` ветка
  `project_code` отключена) роняет ровно 2 кейса:
  `test_spine_pull_routes.py::test_guard_alone_decides_by_project_code[FOREIGN-404]`
  и `test_spine_k0_routes.py::test_k0_sections_guard_alone_decides_by_project_code[FOREIGN-404]`
  (2 failed / 37 passed). Старые парные негативы при M1a зелёные — граница
  доказательства названа в докстрингах честно.
- **MAJOR-1 (вторая половина) — ИСПРАВЛЕН ЧАСТИЧНО.**
  `test_project_by_code_resolver_direct` при M1a **не падает** (он вызывает
  `access._project_by_code` напрямую и от ветки гварда не зависит); он падает
  при снятии `ensure_access` внутри резолвера. Формулировка в `aebeb83`/
  `TASKS.md` («падают при снятом резолве project_code — мутация M1a»)
  относится только к двум `*_guard_alone_*` кейсам. MINOR, докстринг кейса
  это уже оговаривает (`test_spine_pull_routes.py:412-419`).
- **MAJOR-2 — ИСПРАВЛЕН.** Мутация M2 (`spine.py:536`, сверка
  `stage.project_id != project.id` отключена) роняет ровно
  `test_pull_stage_of_other_project_404_member_of_both[foreign-stage-404]`
  (1 failed / 38 passed); парный позитив `own-stage-200` остаётся зелёным.
- **MAJOR-3 — ИСПРАВЛЕН.** `test_route_access_guards.py` фиксирует
  `len(UNGUARDED_PATH_PARAMS) == 3` машинно, проза и `docs/context/TASKS.md`
  приведены к «4 → 3»; расхождения с фактом нет (на `main` = 4).
- **MAJOR-4 — ИСПРАВЛЕН.** `alembic heads` → единственная голова
  `a4d5e6f7b8c9`; `alembic check` → «No new upgrade operations detected»
  (модель `uq_projects_code` и миграция согласованы); `--sql` upgrade даёт
  DO-блок с перечнем дублей + `ADD CONSTRAINT uq_projects_code UNIQUE (code)`,
  downgrade — `DROP CONSTRAINT uq_projects_code` (обратима). `get_by_code`/
  `get_id_by_code` читают `limit(2)` и при дубле бросают
  `DuplicateProjectCodeError` (`project_repo.py:45-84`), `.first()` нет;
  гвард отвечает `409` (`access.py:226-229`), создание с занятым кодом — `409`
  (`routes/projects.py:79-83`, тест `test_projects_routes.py:213`).
  Код меняется только через `create_project` (`ProjectUpdate` поля `code` не
  имеет), поэтому иных точек, где код мог бы «исторически повториться»,
  в репозитории нет; повтор кода теперь отвергается осознанно.

## Прогоны

`pytest backend/tests/ -q` — **1838 passed** (≥1838); `ruff check backend/` —
**23** (база 23, новых нет); `alembic heads`/`check` — чисто.

## Находки (не блокирующие)

- `backend/src/adapters/api/access.py:141-144` / дубли кода дают `409` любому
  аутентифицированному, то есть подтверждают существование «грязного» кода
  (до правки такой актор получал `404`) / MINOR / допустимо как сигнал
  дефекта данных: новые дубли блокирует БД, случай переходный; при желании —
  писать `404` не-администратору, `409` — участнику/админу.
- `backend/tests/test_route_access_guards.py:394-401` / число 3 зашито
  литералом рядом с машинной проверкой — при осознанном изменении реестра
  правятся два места / INFO / оставить как есть, это осознанный «замок».
- `docs/audit/2026-12-15-gip-spine-addressing.md` / прежний вердикт «4 → 3»
  теперь согласован с `TASKS.md`; расхождений не осталось / INFO.

## Вердикт

**APPROVE.** Все четыре MAJOR закрыты и подтверждены экспериментом (M1a, M2,
обратимая миграция, `409`, счётчики). Новых BLOCKER/MAJOR правки не внесли;
К1/К2, законный fail-open гварда (`access.py:592-595`) и реестр долга 0/0
(`test_auth_test_utils_debt.py` в зелёном прогоне) не задеты.

## Что осталось непокрытым

- Миграция **не накатывалась** на живую БД (dev не трогался): проверены
  `--sql`-DDL, `alembic check` и код; поведение на реальных дублях — только
  по явному `RAISE EXCEPTION`, без прогона на грязных данных.
- Внешние потребители вне репозитория (Postman/скрипты, ручные INSERT)
  теперь получат `409` там, где раньше создавали второй проект с тем же кодом.
- СОД-сторона контракта и фронтенд в этом заходе не перепроверялись.
