# PR: CDE-tracker — учёт замечаний РД, аналитика, план выдачи комплектов, экспорт

**База:** `main` ← **ветка:** `feat/cde-tracker`
**Change:** `openspec/changes/cde-tracker` (этапы 1–8 закрыты, этап 9 — док.
часть закрыта, эксплуатационные 9.1–9.4 ждут пилота)
**Статус:** подготовлено и открыто 01.01.2027 (пуш ветки и PR — по
подтверждению владельца).

## Что

Перенос **CDE-tracker** (бывший vitro-tracker, Streamlit) в ГИП-Ассистент:
единая PostgreSQL-БД, FastAPI `/api/cde/*`, раздел React SPA
`/projects/:id/cde`. Решения владельца Q1–Q6 (`design.md`).

- **Ядро и БД.** Пакет `vitro_core` без Streamlit (`sheets`, `text_utils`,
  `time_utils`, `workdays`, `disciplines`, `xlsx_builder`, `pdf_builder`,
  `plan_core`, `kit_status_export`); `DataCatalogService` — единый источник
  активных замечаний (`holder`, бакеты, `category_flag`); «Закрыто» и
  «Выполнено» считаются раздельно. 10 таблиц `cde_*` привязаны к проекту
  (`project_id` → `projects.id` CASCADE), миграция `c9e1a7b3d542`
  (`backend/alembic/versions/c9e1a7b3d542_cde_tracker_tables.py`).
- **Источники и синхронизация.** `SourceAdapter`, `VitroSharePointAdapter`
  (прежние подключения Витрокада, read-only), `StreamCadAdapter` (контракт
  данных СОД, contract-тесты на JSON-моках), `CdeSyncService` (инкрементально и
  полно), APScheduler (`CDE_SYNC_ENABLED`/`CDE_SYNC_CRON`/`CDE_SYNC_PROJECT_IDS`),
  ручной запуск из «Управления», журнал `cde_sync_log`, импорт `data/vitro.db`.
- **API `/api/cde/*`** — 24 маршрута под существующей аутентификацией и ролями
  (`AUTH_GUARDED` + `ROLE_GUARD`, владение проектом, `OBSERVER` — только
  чтение): `meta`, синхронизация/журнал, реестр замечаний (каскадные фильтры,
  поиск с нормализацией гомоглифов, серверные пагинация и сортировка),
  справочники фильтр-бара, аналитика (сводка 5 секций, динамика, авторы,
  сроки), категории с optimistic locking (409), план выдачи (обзор, листы,
  выгрузка, шаблоны, загрузка ведомостей, сроки, очистка, журнал загрузок,
  «Обновить статусы»), экспорт Excel/PDF и форматированный XLSX (`xlsx_builder`).
  Ошибки генерации → 400 с текстом без traceback.
- **Frontend.** Раздел `/projects/:id/cde`: 7 вкладок (Замечания, План выдачи,
  Сводка, Динамика, Авторы, Сроки, Управление), единый каскадный фильтр-бар,
  состояние фильтров/сортировки/страницы в URL, реестр на `@tanstack/react-table`
  (сортировка, виртуализация), кнопки экспорта Excel/PDF на вкладках и
  «Форматированный отчёт» в шапке, вкладка «План выдачи» (шаблоны, загрузка,
  сроки, бублики, «Обновить статусы»), конфликт версий 409 → тост и
  перечитывание, наблюдатель read-only.
- **Документация.** `docs/context/API.md` (раздел «CDE-tracker»),
  `docs/context/DATABASE.md` §2.51, `docs/CDE_TRACKER_GUIDE.md`,
  `docs/README.md`, `CONTEXT.md` 2.27, `TASKS.md` 2.43,
  `openspec/changes/cde-tracker/pilot-checklist.md` (чек-лист пилота 9.1).

## Зачем

Свести два продукта в один: ГИП получает замечания РД, аналитику, план выдачи
комплектов и выгрузки в одном рабочем месте с существующими входами и ролями,
а расписание синхронизации уходит от Windows Task Scheduler к APScheduler.
Логика vitro-tracker сохранена 1:1 и проверена портированными тестами.

## Как проверить

```powershell
# backend
.\.venv\Scripts\activate
pytest backend/tests/test_cde_export.py backend/tests/test_cde_api.py `
  backend/tests/test_cde_catalog.py backend/tests/test_cde_core.py `
  backend/tests/test_cde_sources.py backend/tests/test_cde_plan.py `
  backend/tests/test_cde_plan_patch22.py backend/tests/test_cde_plan_patch22_3.py `
  backend/tests/test_cde_plan_patch22_5.py backend/tests/test_route_access_guards.py `
  backend/tests/test_permission_gate.py backend/tests/test_role_access_matrix.py -q

ruff check backend/src/domain/services/cde_export_service.py `
  backend/src/adapters/api/routes/cde.py backend/tests/test_cde_export.py

# frontend
cd frontend
npm run build
npm run lint          # 0 ошибок (16 предупреждений, pre-existing)
npm run test:unit     # node --test: 179
npm run test:ui       # vitest: 74
```

Результаты на момент подготовки: pytest **398 passed, 4 skipped**, ruff — 0,
build OK, `node --test` — 179 passed, Vitest — 74 passed.

**Ручная проверка в браузере** (стенд с проектом-пилотом, см.
`openspec/changes/cde-tracker/pilot-checklist.md`):
1. Открыть `/projects/:id/cde` — раздел и 7 вкладок доступны, фильтры
   сохраняются в URL (ссылка воспроизводит вид).
2. «Управление» → запустить синхронизацию — запись в журнале `cde_sync_log`.
3. «Замечания» — пагинация, сортировка по клику заголовка, поиск с гомоглифом,
   категория с правом записи; у наблюдателя — без селекта.
4. «План выдачи» — скачать шаблоны, загрузить ведомости, править срок,
   «Выгрузить Excel за период», «Обновить статусы» (файл открывается без
   восстановления).
5. Экспорт: Excel/PDF на вкладках и «Форматированный отчёт» — файл открывается,
   PDF с кириллицей.
6. Ошибка генерации (пустой проект) — 400 с сообщением, страница жива.

## Миграция и выкатка

1. `cd backend && alembic upgrade head` — применить `c9e1a7b3d542`
   (**к реальной БД не применялась**; откат — `alembic downgrade b1c2d3e4f5a6`).
2. Задать env: `CDE_ENABLED=true`, `CDE_SOURCE`, `CDE_SYNC_ENABLED`,
   `CDE_SYNC_CRON`, `CDE_SYNC_PROJECT_IDS`; для Витрокада — прежние `VITRO_*`
   и `PROJECT_*` (`.env.example`, секция CDE-tracker).
3. Деплой backend/frontend, проверить `/api/cde/meta`.
4. Привязать проект к источнику существующим механизмом и запустить полную
   синхронизацию.
5. Пилот по `pilot-checklist.md`; по его итогам — 9.2 (остановка Task
   Scheduler), 9.3 (`StreamCadAdapter` при доступном API СОД), 9.4 (Streamlit
   read-only → архивация change).

## Риски и откат

- **Миграция не применена к прод-БД** — накат только после бэкапа; downgrade
  удаляет таблицы `cde_*`.
- **Данные проекта привязаны к `project_id`** — без привязки проекта раздел
  пуст; источник выключен (`CDE_ENABLED=false`) — раздел показывает
  предупреждение и остаётся read-only.
- **Откат:** `CDE_ENABLED=false` + `CDE_SYNC_ENABLED=false` и перезапуск;
  Streamlit продолжает работать, данные в БД сохраняются. Новая зависимость
  `reportlab`/`APScheduler` согласована (Q6).
- **e2e-замер 68k и e2e двух сессий не запускались** — вынесены в пилот
  (`pilot-checklist.md` §5); покрыты unit- и UI-тестами.

## Что не входит в PR / открытые пункты

- 9.1 пилот и подписанный чек-лист (подготовлен: `pilot-checklist.md`).
- 9.2 остановка Windows Task Scheduler на проде.
- 9.3 включение `StreamCadAdapter` при доступном API данных СОД и сверка с
  Витрокадом.
- 9.4 Streamlit в read-only → архивация `cde-tracker`.

> **Как создать PR (после подтверждения владельца):**
> `git push -u origin feat/cde-tracker` →
> `gh pr create --base main --head feat/cde-tracker --title "feat(cde): CDE-tracker — замечания РД, аналитика, план выдачи, экспорт" --body-file openspec/changes/cde-tracker/pr-description.md`
