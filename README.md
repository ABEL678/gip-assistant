# ГИП-Ассистент

> SaaS-система управления проектной разработкой для микро-студий, частных ГИПов и проектных институтов.

**Ключевая идея:** мы не заставляем менять рабочий процесс. Мы встраиваемся в существующий Excel ГИПа, превращаем его в удобный интерфейс с универсальными сущностями и на выходе отдаём календарь этапа, состав работ и прогнозы готовности. XML-выгрузка документов по ГОСТ — сторона СОД «Стрим-кад» (решение №11 ТЗ 8.0): Ассистент передаёт ей состав работ по спайну К1 и принимает статусы готовности выгрузки по К6.

---

## Что решает

| Боль ГИПа | Частота (из 12 интервью) | Решение |
|-----------|--------------------------|---------|
| Координация смежников | 10/12 | Матрица смежников + задачи пары |
| Контроль просрочек | 9/12 | Telegram-сводка в 09:00 |
| Потеря задач | 8/12 | Универсальные сущности (EntityType + Entity) |
| Согласования | 7/12 | MVP-2 |
| Изменения / РВИ | 6/12 | MVP-2 |

---

## Стек

| Слой | Технология |
|------|-----------|
| Backend | FastAPI + SQLAlchemy 2.0 async + PostgreSQL 15 + Alembic |
| Frontend (app) | React 18 + TypeScript + Vite + shadcn/ui + TanStack Query |
| Website | Next.js 14 + TypeScript |
| Bot | aiogram 3.x (Telegram) |
| Storage (MVP-1.5) | MinIO AIStor Free (S3-совместимое) |
| LLM (MVP-3) | Qwen 2.5 7B (локально, VPS 16 GB RAM) |
| AI-инструменты (разработка) | GigaCode + самописный агент на GigaChat API |
| Инфра | Docker Compose + Nginx + GitHub Actions |
| Python | 3.14+ |
| Node.js | 24+ |

---

## Архитектура

**Гексагональная** (порты и адаптеры):

    backend/src/
    ├── domain/       # чистая логика, не зависит от FastAPI/SQLAlchemy
    │   ├── entities/     # сущности (Project, Task, EntityType, Entity)
    │   ├── value_objects/# Enum'ы
    │   ├── ports/        # ABC-интерфейсы репозиториев
    │   └── services/     # доменные сервисы
    ├── application/  # use cases, DTO
    │   ├── dto/          # Pydantic-схемы
    │   └── use_cases/    # оркестрация
    ├── adapters/     # инфраструктура
    │   ├── db/           # SQLAlchemy, репозитории
    │   ├── api/          # FastAPI роуты, DI
    │   ├── notifications/# Telegram
    │   ├── import_export/# Excel
    │   ├── storage/      # MinIO (MVP-1.5)
    │   └── llm/          # Qwen (MVP-3)
    ├── config/       # настройки
    └── bootstrap.py  # composition root

**Правило:** зависимости идут **внутрь** (adapters → application → domain). Домен **не знает** про FastAPI, SQLAlchemy, HTTP.

---

## Статус

| Этап | Что | Статус |
|------|-----|--------|
| 0 | Подготовка (ИП, домен, интервью) | ✅ |
| 1 | Прототип (импорт Excel, матрица, TaskList, бот) | ✅ |
| 2 | MVP (Уровень 1 backend) | ✅ |
| 2 | MVP (Уровень 1 UI) | 🔄 в работе |
| 2 | MVP (нед. 3-5: шаблоны, MinIO, Auth, деплой, лендинг) | ⏳ |
| 2.5 | MVP-1.5 (MinIO-хранилище документов) | ⏳ |
| 3 | MVP-2 (согласования, тома, финансы) | ⏳ |
| 4 | MVP-3 (LLM-ассистент) | ⏳ |

## Развёртывание с нуля: администратор

После `alembic upgrade head` назначьте администратора (иначе approve/send/sync/pull
недоступны и проекты некому видеть):

    cd backend
    ..\.venv\Scripts\activate
    python -m backend.scripts.bootstrap_admin --email owner@example.com --role GIP --assign-legacy-projects

Скрипт идемпотентен: повышает `is_admin`, при `--role GIP` ставит доменную
роль ГИПа, при `--assign-legacy-projects` назначает владельцем все проекты с
`owner_user_id IS NULL`.

### Легаси-данные без организации (G-B07)

Политика доступа G-B07 работает **fail-closed**: `ADMIN` видит всё, а для
остальных ролей пользователь и проект обязаны иметь заданную и совпадающую
организацию. Пользователи/проекты с `organization_id IS NULL`, созданные до
G-B07, поэтому теряют доступ у не-`ADMIN` (проекты с NULL-организацией
доступны только `ADMIN`; пользователь с NULL-организацией не видит ни одного
проекта). Скрипт ничего не назначает сам — только показывает, что осталось
без организации:

    .venv\Scripts\python.exe backend/scripts/audit_unscoped_organizations.py
    .venv\Scripts\python.exe backend/scripts/audit_unscoped_organizations.py --verify
    .venv\Scripts\python.exe backend/scripts/audit_unscoped_organizations.py --json

Скрипт только читает: транзакция принудительно `READ ONLY`
(`SHOW transaction_read_only` печатается в отчёте), `commit` не вызывается.
Отчёт: количество и список пользователей с NULL-организацией, проектов с
NULL-организацией, строк членства с NULL хотя бы с одной стороны (проект или
пользователь), плюс членство с несовпадающими организациями. `--verify`
проверяет по той же политике `can_access_project`, что и HTTP-гвард/gateway,
что NULL-организация не даёт доступа не-`ADMIN` и членство с NULL-стороной
доступа не открывает (exit 1 при нарушении).

**Как владелец исправляет данные** (осознанно, вручную; авто-назначения нет):

1. Сделать резервную копию БД; выполнить аудит и зафиксировать id из списков.
2. Создать/выбрать организацию-владельца (UI для `organizations` нет, запись
   в справочник — SQL): `INSERT INTO organizations (id, name) VALUES
   (gen_random_uuid(), '<название>') RETURNING id;`
3. В одной транзакции назначить организацию конкретному пользователю и/или
   проекту, которые по данным принадлежат этой организации:

       BEGIN;
       UPDATE users SET organization_id = '<org_uuid>'
        WHERE id = '<user_uuid>' AND organization_id IS NULL;
       UPDATE projects SET organization_id = '<org_uuid>'
        WHERE id = '<project_uuid>' AND organization_id IS NULL;
       COMMIT;

   Назначать только по факту принадлежности: NULL — это не «все компании», а
   отказ; пользователь и проект одной организации получают доступ по
   прежним правилам (членство/`ORG_HEAD`). Членство с другой организацией
   доступ не даёт — такие строки аудит показывает отдельно (исправлять
   сменой членства/владельца, а не назначением чужой организации).
4. Повторить аудит с `--verify` → `OK`; затем проверить доступ под нужной
   ролью (список проектов / `GET /api/projects/{id}`).

**Тесты:** 520 passed (pytest, 08.12.2026).
**Таблиц в БД:** 23 + служебная `alembic_version` (см. `docs/context/DATABASE.md`).
**Эндпоинтов API:** 119 (116 в роутерах + 3 системных, сверено с кодом 08.12.2026).

---

## Быстрый старт

### С Docker (рекомендуется)

    git clone https://github.com/ABEL678/gip-assistant.git
    cd gip-assistant
    copy .env.example .env
    docker compose -f docker/docker-compose.yml up -d --build
    curl http://localhost/api/health

| URL | Назначение |
|-----|-----------|
| http://localhost/ | Лендинг (Next.js) — MVP-1.5 |
| http://localhost/app | Приложение (React) |
| http://localhost/api | Backend (FastAPI) |
| http://localhost/api/docs | Swagger UI |
| http://localhost/storage | MinIO Console (MVP-1.5) |

### Локально (без Docker)

**Backend:**

    python -m venv .venv
    .venv\Scripts\activate
    pip install -e "backend[dev]"
    uvicorn backend.src.main:app --reload

**Frontend:**

    cd frontend
    npm ci
    npm run dev

Вкладка «Агенты» — `/projects/:projectId/agents` (конструктор ИИ-агентов СОД, К7):
пакет `@sod/agent-builder-editor@0.1.0` ставится из вендоренного tarball
`frontend/vendor/sod-agent-builder-editor-0.1.0.tgz` (`npm ci`), тема —
`data-ab-theme="gip"` в `src/components/agent-builder/agent-builder-theme.css`
(переменные `--ab-*` → токены GIP/shadcn, Bootstrap не подключается),
адаптер `EditorApi` — `src/lib/agentBuilderAdapter.ts` поверх BFF
`/api/agent-builder/*`. Подробности — `docs/AGENT_BUILDER_INTEGRATION.md` §6.

Рабочее место «Агенты» — `/projects/:projectId/agents/runs` (волна 2.5): запуск
графов и шаблонов, история запусков с фильтрами, наблюдение за запуском (опрос
событий с `after_seq`), трасса и пошаговый replay, HITL-форма одобрения. Вход из
вкладки «Агенты» → «Запуски и история»; при выключенной интеграции вкладка
скрывается. Подробности — `docs/AGENT_BUILDER_INTEGRATION.md` §7.

Волна 2.6 (задачи 7.1–7.8): общие JSON-фикстуры К7 — `backend/tests/fixtures/k7/`
(копия `agent_builder/contracts/k7/` СОД, `manifest.json` SHA-256), сквозной
сценарий BFF → мок СОД (`backend/tests/test_agent_builder_contract_flow.py`),
страж отсутствия токена/URL СОД в собранном бандле и ответах BFF
(`backend/tests/test_agent_builder_secret_guard.py`; порядок `cd frontend; npm run
build` → `pytest`), порядок выкатки/отката и smoke — `docs/AGENT_BUILDER_INTEGRATION.md`
§8 (данные в СОД при откате остаются; миграция `b1c2d3e4f5a6` — голова alembic,
к БД в этой сессии не применялась).

Тесты фронтенда: `npm test` (`node --test` + Vitest/RTL), `npm run lint`,
`npm run test:e2e` (Playwright; один раз `npx playwright install chromium`;
стенд — Vite на `127.0.0.1:4317` с замоканным через `page.route` BFF, без
СОД/LLM и прод-`.env`).

**Тесты:**

    cd /d C:\Users\abelo\GIP-Assistant\gip-assistant
    .venv\Scripts\activate
    pytest backend/tests/ -v

**Контрактные матрицы G-B12 (без БД и сети):**

    .venv\Scripts\python.exe -m pytest backend/tests/test_gb12_llm_policy_matrix.py backend/tests/test_gb12_llm_call_log_matrix.py backend/tests/test_gb12_mcp_authz_matrix.py backend/tests/test_gb12_mcp_journal_matrix.py -q

**Живой MCP smoke (Docker Compose, эфемерная `test_*`-БД):** команды и
`prepare`/`run` — в `gip-mcp-gateway/README.md` § «Живой smoke G-B12»; в CI —
job `live-mcp-smoke` (`.github/workflows/ci.yml` + `docker/docker-compose.smoke.yml`).
Dev-БД и `.env` локально не используются: `prepare` отказывается работать с
БД, имя которой не начинается с `test_`.

**Alembic:**

    cd backend
    alembic current
    alembic upgrade head

---

## Документация

Карта документации — **[`docs/README.md`](docs/README.md)**: что читать
и в каком порядке (Закон → Спеки → Статус → Рабочее).

- `docs/context/DOMAIN.md` — онтология ядра, главный документ.
- `docs/context/CONTEXT.md` — резюме продукта (2 страницы).
- `docs/context/TASKS.md` — статус и журнал.
- `docs/specs/` — спеки вех.
- `docs/AGENT_BUILDER_INTEGRATION.md` — интеграция с конструктором агентов СОД (К7): BFF `/api/agent-builder/*`, сервисные инструменты `/api/agent-gateway/agent-tools/*`, переменные `SOD_AGENT_BUILDER_*` и `SOD_BASE_URL`.
- `AGENTS.md` — правила для ИИ-агентов.

---

## Структура репозитория

    gip-assistant/
    ├── backend/          # FastAPI + SQLAlchemy
    │   ├── src/
    │   │   ├── domain/
    │   │   ├── application/
    │   │   ├── adapters/
    │   │   ├── config/
    │   │   └── main.py
    │   ├── alembic/
    │   ├── tests/
    │   └── scripts/      # ai_agent/, generate_ai_context.py
    ├── frontend/         # React + Vite
    ├── website/          # Next.js (лендинг, MVP-1.5)
    ├── docker/           # Dockerfile'ы, docker-compose.yml, nginx.conf
    ├── docs/             # документация — карта docs/README.md
    ├── .github/workflows/# CI
    ├── AGENTS.md         # правила для ИИ-агентов
    └── README.md         # этот файл

---

## Технологические запреты (MVP)

**НЕ используем:**

- Celery, Redis, RabbitMQ
- Webhooks
- Публичные облачные LLM
- MinIO Community Edition (архивирован)
- Claude Code (недоступен без VPN)
- Cursor Composer (требует иностранных карт)

**Используем:**

- Синхронные запросы
- BackgroundTasks FastAPI + отдельный воркер
- Docker Compose с первого дня
- MinIO AIStor Free
- Qwen 2.5 7B локально (MVP-3)
- GigaCode (PyCharm) + самописный агент на GigaChat API

---

## Контакты

- **GitHub:** https://github.com/ABEL678/gip-assistant
- **Домен (план):** gip-assistant.ru
- **Автор:** ИП, ГИП-руководитель

**Статус:** вехи 1–3 закрыты, веха 4 (LLM, MinIO, Auth) в работе; спайн К1–К5 — веха 7, пакеты 7.2–7.4 (`docs/specs/MASTER_SPEC_8_0.md`).
