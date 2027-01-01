# Runbook отсечки CDE-tracker (этап 9: 9.1–9.4)

> **Назначение:** пошаговые действия владельца/эксплуатации для завершения
> этапа 9 change `cde-tracker`: пилот (9.1), переключение расписания на
> APScheduler и остановка Windows Task Scheduler (9.2), включение
> `StreamCadAdapter` при доступном API данных СОД (9.3), перевод Streamlit в
> read-only и архивация change (9.4).
>
> **Ветка:** `feat/cde-tracker`. **Составлено:** 01.01.2027.
> **Что уже готово в репозитории:** APScheduler и ручная синхронизация (3.3),
> догонка полным прогоном при старте (`CDE_SYNC_FULL_ON_START`, 9.2),
> `StreamCadAdapter` и contract-тесты (3.2), инструмент сверки источников
> `backend/scripts/compare_cde_sources.py` (9.3), чек-лист пилота
> `pilot-checklist.md` (9.1), документация (9.4).

---

## 0. Общие предпосылки

- Ветка `feat/cde-tracker` влита в `main` и выкачена (или выкатывается на
  стенд пилота) — решение владельца.
- Бэкап БД перед миграцией и перед сменой источника.
- Доступ к серверу backend (`systemctl restart gip-assistant.service`,
  `<GIP_DEPLOY_ROOT>/.env`) и к Windows-хосту, где работает прежний
  планировщик vitro-tracker (Task Scheduler + Streamlit).
- Все секреты (`VITRO_PASSWORD`, `SOD_AGENT_BUILDER_TOKEN`) — только в `.env`,
  в логи и отчёты не попадают.

## 9.1. Параллельный пилот

1. Пройти `openspec/changes/cde-tracker/pilot-checklist.md` (§0–§7): подготовка
   контура, включение разделов по очереди (План выдачи → Замечания → Аналитика
   → Экспорт → Агенты), сверка цифр с эталоном Streamlit на одном дампе.
2. Зафиксировать таблицу расхождений (§8 чек-листа) и подписи (§9).
3. Продолжительность параллельной работы — не менее 5 рабочих дней, Streamlit
   остаётся основным, CDE-tracker — на сверке.
4. Выход из 9.1: подписанный чек-лист, критических расхождений нет.

## 9.2. Переключение расписания на APScheduler, остановка Task Scheduler

**Шаг 1. Миграция и настройки backend (на сервере):**

```bash
cd <GIP_DEPLOY_ROOT>
sudo -u gip cp .env .env.bak-cde-$(date +%Y%m%d)
# в .env (600, gip:gip) задать:
#   CDE_ENABLED=true
#   CDE_SOURCE=vitrocad
#   CDE_SYNC_ENABLED=true
#   CDE_SYNC_CRON=0 2 * * *
#   CDE_SYNC_FULL_ON_START=true
#   CDE_SYNC_PROJECT_IDS=<UUID проекта-пилота>   (несколько — через запятую)
#   VITRO_USER=... VITRO_PASSWORD=... VITRO_BASE_URL=https://pdm-lakhta.ru
#   VITRO_VERIFY_SSL=true
#   PROJECT_CODE=... PROJECT_NAME=... PROJECT_NAME_SHORT=...
source .venv/bin/activate
cd backend && alembic upgrade head && alembic current   # голова c9e1a7b3d542
exit
sudo -u gip git fetch && sudo -u gip git checkout main && sudo -u gip git pull
sudo systemctl restart gip-assistant.service
```

**Шаг 2. Проверка старта:**

```bash
systemctl status gip-assistant.service --no-pager
curl -s http://127.0.0.1:8000/api/health
curl -s http://127.0.0.1:8000/api/cde/meta
# ожидаем: enabled=true, source=vitrocad, ready=true, sync_enabled=true
journalctl -u gip-assistant.service --since "5 min ago" | grep "CDE sync"
# ожидаем: "CDE sync: APScheduler запущен (cron=0 2 * * *, проектов=1, full_on_start=True)"
```

**Шаг 3. Разовая полная синхронизация при старте** (`CDE_SYNC_FULL_ON_START=true`
ставит APScheduler-задачу `cde_sync_start_full` сразу после запуска):

```sql
SELECT started_at, finished_at, source, mode, status, created, updated, errors, changed
FROM cde_sync_log
ORDER BY started_at DESC
LIMIT 5;
-- последняя запись: mode='full', status='OK'
```

**Шаг 4. Остановить Windows Task Scheduler** (на Windows-хосте vitro-tracker,
после успешной полной синхронизации — чтобы не было двух расписаний):

```powershell
schtasks /Query /FO LIST /V | Select-String -Context 2 "vitro|sync_runner"
schtasks /Query /TN "<имя задачи>" /V /FO LIST
schtasks /Change /TN "<имя задачи>" /DISABLE
```

Streamlit продолжает работать для чтения; фоновая синхронизация
(Windows-задача) больше не запускается.

**Шаг 5. Наблюдение 7 рабочих дней:**

- [ ] Каждый день в 02:00 MSK в `cde_sync_log` появляется запись
      `mode='incremental'`; пропусков нет:

```sql
SELECT date_trunc('day', started_at) AS day, count(*), max(status)
FROM cde_sync_log
WHERE started_at > now() - interval '8 days'
GROUP BY 1 ORDER BY 1 DESC;
```

- [ ] Ошибок нет (`errors = 0`, `status = 'OK'`); при единичном провале
      (например, недоступен SharePoint) — сообщение в `message` разобрано и
      повторный ручной запуск из «Управления» успешен.
- [ ] Цифры на страницах CDE-tracker совпадают с эталоном (повторная проверка
      §2 `pilot-checklist.md`).

**Откат 9.2:** `CDE_SYNC_ENABLED=false` в `.env` → `systemctl restart` →
включить Windows-задачу обратно (`schtasks /Change /TN "<имя>" /ENABLE`);
данные в `cde_*` сохраняются.

## 9.3. Включение StreamCadAdapter (при доступном API данных СОД)

**Предпосылки:** API данных СОД реализован по контракту
`docs/specs/CDE_TRACKER_SOURCE_CONTRACT.md` (ресурсы `cde/documents/`,
`cde/comments/`, `cde/complexes/` и др.), есть `SOD_BASE_URL` и токен со
scope на CDE-данные.

**Шаг 1. Настройки (источник пока Витрокад):**

```bash
# .env
#   CDE_STREAMCAD_ENABLED=true
#   CDE_STREAMCAD_SCOPES=<scope CDE-данных>   (или общие SOD_AGENT_BUILDER_SCOPES)
#   SOD_BASE_URL=...                           (общий с К7)
#   SOD_AGENT_BUILDER_TOKEN=...                (общий с К7)
#   CDE_SOURCE=vitrocad                        (пока сверяемся)
sudo systemctl restart gip-assistant.service
```

**Шаг 2. Параллельная сверка источников** (оба адаптера опрашиваются
параллельно, ничего в БД не пишется):

```bash
cd <GIP_DEPLOY_ROOT>
source .venv/bin/activate
python -m backend.scripts.compare_cde_sources            # текстовый отчёт
python -m backend.scripts.compare_cde_sources --json > cde_compare.json
echo $?   # 0 — данные совпадают; 1 — есть расхождения; 2 — источник не настроен/ошибка
```

Сверяются: счётчики (листы, уникальные листы по `unique_vitro_sheets`,
замечания, комплекты), контрольные листы (ключи `sheet_key` уникальных листов)
и идентификаторы замечаний. Отчёт приложить к чек-листу пилота.

**Шаг 3. Переключение после совпадения:**

```bash
# .env: CDE_SOURCE=streamcad
sudo systemctl restart gip-assistant.service
curl -s http://127.0.0.1:8000/api/cde/meta     # source=streamcad, ready=true
# «Управление» → Полная синхронизация; проверить cde_sync_log: source='streamcad'
```

**Откат 9.3:** `CDE_SOURCE=vitrocad` + restart → ручная синхронизация; данные
Витрокада остаются рабочим источником до устранения расхождений.

## 9.4. Streamlit в read-only → архивация

1. После 9.1–9.2 (или одновременно с 9.2) Streamlit переводится в режим
   «только чтение»: Windows-задача синхронизации уже остановлена (9.2),
   пользователи ведут работу в CDE-tracker; Streamlit используется только для
   сверки.
2. Через 2–4 недели read-only без нареканий — закрыть вход в Streamlit
   (остановить сервис/закрыть доступ), зафиксировать в `TASKS.md` §5.
3. Проверить, что документация в репо актуальна (`API.md`, `DATABASE.md` §2.51,
   `docs/CDE_TRACKER_GUIDE.md`, `CONTEXT.md`, `TASKS.md`) — обновлена 01.01.2027.
4. Отметить 9.1–9.4 в `openspec/changes/cde-tracker/tasks.md` как `[x]` и
   архивировать change:

```bash
npx openspec archive cde-tracker --yes
```

Архивация переносит change в архив и обновляет основные спеки; выполнять
только после того, как все задачи `tasks.md` закрыты.

---

**Связанные документы:** `pilot-checklist.md`, `pr-description.md`,
`tasks.md`, `docs/context/API.md` (раздел «CDE-tracker»),
`docs/context/DATABASE.md` §2.51, `docs/CDE_TRACKER_GUIDE.md`,
`docs/specs/CDE_TRACKER_SOURCE_CONTRACT.md`.
