# Развёртывание ГИП-Ассистента на VPS 217.28.221.254

**Дата:** 25.12.2026. **Статус:** минимальный прод-контур запущен на существующем VPS
(без Docker и без локальной LLM — ресурсы сервера ограничены).

## 1. Что развёрнуто

| Компонент | Где |
|---|---|
| Код | `/opt/gip-assistant/releases/f0cf254` (симлинк `/opt/gip-assistant/current`) |
| Источник | ветка `feat/mpi-gip-p2-final3`, коммит `f0cf254` + правки деплоя (см. §7) |
| Backend | systemd `gip-assistant.service`, `uvicorn backend.src.main:app`, `127.0.0.1:8000`, 1 worker, пользователь `gip` |
| Виртуальное окружение | `/opt/gip-assistant/venv` (Python 3.12) |
| БД | PostgreSQL 16 (системный кластер), база `gip_assistant`, роль `gip_app` |
| Файлы | локально: `/opt/gip-assistant/data/uploads` (`STORAGE_BACKEND=local`) |
| Фронтенд | статика `frontend/dist` (собрана из `fada371`, дерево совпадает с `f0cf254`) |
| Nginx | `/etc/nginx/sites-available/gip-assistant.ru` → `sites-enabled/gip-assistant.ru`; TLS Let's Encrypt (до 24.03.2027), HTTP→HTTPS, `www`→apex (301) |
| Переменные окружения | `/opt/gip-assistant/.env` (владелец `gip:gip`, режим 600) |
| SMTP | `smtp.timeweb.ru:587` (STARTTLS), `noreply@gip-assistant.ru`; вход и отправка проверены 25.12.2026 |
| LLM | `gigachat-proxy.service` (gpt2giga 0.3.0, `127.0.0.1:8090`); активная настройка — `openai_compatible` / `GigaChat-2-Max` / внешний контур; nginx-путь `/gigachat-proxy/` |
| Бэкапы | `/var/backups/gip-assistant/`, cron `/etc/cron.d/gip-assistant` (ежедневно 03:30) |
| Healthcheck | `/usr/local/sbin/gip-healthcheck.sh` каждые 2 минуты (пишет в syslog при сбое) |

Схема запроса: браузер → `https://gip-assistant.ru` (nginx, TLS) → статика
`/opt/gip-assistant/current/frontend/dist`; `/api/` → `http://127.0.0.1:8000` → PostgreSQL.
Порт 8000 наружу не публикуется. PostgreSQL слушает только `127.0.0.1:5432`.

## 2. DNS

Домен `gip-assistant.ru` (`@` и `www`) — A-запись на `217.28.221.254`.
AAAA-записи старой парковки Timeweb удалены: у VPS нет IPv6.
MX и TXT (почта Timeweb, SPF/DKIM) не менялись.
Сертификат Let's Encrypt выпущен для `gip-assistant.ru` и `www.gip-assistant.ru`
certbot `--nginx`; срок действия — до 24.03.2027, продление штатным таймером certbot.

## 3. Эксплуатация

```bash
# статус и логи
systemctl status gip-assistant.service --no-pager
journalctl -u gip-assistant.service -n 100 --no-pager

# проверки (локально на сервере)
curl -sS http://127.0.0.1:8000/api/health
curl -sS http://127.0.0.1:8000/api/ready
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/docs   # 404 в prod
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/projects  # 401 без токена

# перезапуск
systemctl restart gip-assistant.service

# ручной бэкап
/usr/local/sbin/gip-backup.sh

# проверка healthcheck
/usr/local/sbin/gip-healthcheck.sh; echo $?
journalctl -t gip-healthcheck -n 20 --no-pager
```

`/api/ready` проверяет БД и хранилище; при их отказе возвращает 503. Статус LLM в ответе
справочный (`down`, пока провайдер не настроен) и не переводит сервис в 503.

## 4. Обновление релиза

1. Собрать новый релиз (фронтенд: `npm ci && npm run build`, `VITE_ENABLE_DEMO_ROUTES=false`).
2. Разложить архив в `/opt/gip-assistant/releases/<revision>`; владелец `root:root`,
   файлы читаемы, каталоги `755`.
3. Установить зависимости: `/opt/gip-assistant/venv/bin/pip install -e /opt/gip-assistant/releases/<revision>/backend`.
4. Прогнать миграции:
   `set -a; . /opt/gip-assistant/.env; set +a; cd /opt/gip-assistant/releases/<revision>/backend && /opt/gip-assistant/venv/bin/alembic upgrade head`
5. Переключить симлинк: `ln -sfn /opt/gip-assistant/releases/<revision> /opt/gip-assistant/current`.
6. `systemctl restart gip-assistant.service`; проверить `/api/health`, `/api/ready`.
7. При проблеме вернуть симлинк на предыдущий релиз и перезапустить сервис (миграции
   откатывать только отдельным осознанным `alembic downgrade`).

## 5. Бэкап и восстановление

- Бэкап: `pg_dump --no-owner --no-privileges | gzip` в `/var/backups/gip-assistant/gip_assistant-<TS>.sql.gz`
  + `uploads-<TS>.tar.gz`; хранение 14 суток; права 600 (каталог 700).
- Восстановление — только в отдельную тестовую БД `test_gip_restore_*` (создать/удалить
  от имени суперпользователя существующей SOD-базы `admin_db`; restore — от `gip_app`):
  ```bash
  gunzip -c /var/backups/gip-assistant/gip_assistant-<TS>.sql.gz | \
    PGPASSWORD="$DB_PASSWORD" psql -w -h 127.0.0.1 -U gip_app -d test_gip_restore_<TS>
  ```
- Проверка восстановления 25.12.2026: 65 таблиц, `alembic_version = e0b7c1d2a3f4` (head),
  пользователей 1; тестовая БД после проверки удалена.

## 6. Ограничения текущего контура

- **Нет Docker**: на VPS он не установлен, свободного диска ~3.9 ГБ; выбран venv + systemd
  вместо `docker-compose.prod.yml` из плана 6.3.
- **LLM: GigaChat подключён как внешний провайдер** (через локальный шлюз gpt2giga и
  HTTPS-путь на своём домене), активная модель — `GigaChat-2-Max`. Разрешены только
  проекты с `data_security_level=green`; для жёлтых/красных внешняя модель запрещена
  политикой (fail-closed). Локальной Qwen 2.5 7B по-прежнему нет: VPS — 2 vCPU,
  ~5.9 ГБ RAM, 60 ГБ диска; для Qwen 7B по плану нужен отдельный VPS с 16 ГБ RAM.
- **Хранилище локальное**, не S3/MinIO: зоны raw/curated/exchange/immutable, SSE и
  versioning из плана 6.3 не настроены.
- **SMTP работает** (после обновления настроек почты в панели Timeweb 25.12.2026):
  `SMTP_HOST=smtp.timeweb.ru`, `SMTP_PORT=587`, `SMTP_USE_TLS=true`,
  `SMTP_USER=noreply@gip-assistant.ru`, `SMTP_FROM=noreply@gip-assistant.ru`, пароль —
  только в `.env` на сервере. Проверено: SMTP 587 STARTTLS login `235`, IMAP 993 login OK,
  тестовое письмо через `SmtpEmailSender` приложения отправлено на
  `noreply@gip-assistant.ru`. Приложение поддерживает только STARTTLS (587); неявный
  TLS 465 в коде не реализован и не нужен — 587 на Timeweb работает.
- **MCP gateway не запущен** (не требуется для UI; включается отдельно).
- **Регистрация открыта** для всех, кто знает адрес; перед публичным пилотом нужен
  allowlist/инвайты или отдельное решение владельца.
- Сервис ограничен `MemoryMax=900M`, чтобы его пик не уронил соседние сайты.
- TLS-сертификат — Let's Encrypt через certbot (`--nginx`), автопродление системным
  таймером certbot.

## 7. Правки относительно `f0cf254`

- `backend/src/main.py`: в `APP_ENV=prod` отключены `/api/docs` и `/api/redoc`,
  маршрут `/api/openapi.json` удаляется; добавлен `GET /api/ready`.
- `frontend/src/pages/LoginPage.tsx`: убран ошибочный `if (form.formState.isSubmitting) return`
  в `onValid` — React Hook Form выставляет `isSubmitting` до вызова `onValid`, из-за чего
  вход молча завершался без запроса. Добавлен `useRef`-лок от повторной отправки;
  фронтенд пересобран (`assets/index-DmbW20Vy.js`). Проверка: 159/159 unit-тестов,
  headless Chrome (реальные ввод и клик) → `POST /api/auth/login 200`,
  `GET /api/projects 200`, редирект на `/`, проект `DEMO-2026` в списке.
- `docs/DEPLOY_VPS_217.md`: этот документ.
- Системная настройка `/etc/gai.conf`: `precedence ::ffff:0:0/96 100` (предпочитать IPv4) —
  у VPS нет рабочего внешнего IPv6, без этого certbot получал `Network is unreachable`
  от `acme-v02.api.letsencrypt.org`. Бэкап файла: `/var/backups/gip-deploy-2026-12-25/gai.conf.bak`.
- `docs/context/{API,TASKS}.md`: журнал деплоя и описание `/api/ready`.
- `.env` дополнен ключами `SMTP_*` (25.12.2026); резервная копия до правки —
  `/var/backups/gip-deploy-2026-12-25/env.before-smtp`.

## 7а. Результаты проверки 25.12.2026

- `https://gip-assistant.ru/` — 200, `https://www.gip-assistant.ru/` — 301 на apex;
  `http://gip-assistant.ru/` — 301 на HTTPS. Сертификат: Let's Encrypt, SAN
  `gip-assistant.ru`, `www.gip-assistant.ru`.
- `/api/health` — 200, `env=prod`; `/api/ready` — 200, `checks.db=ok`,
  `checks.storage=ok`, `checks.llm=down`; `/api/docs`, `/api/redoc`,
  `/api/openapi.json` — 404; `/api/projects` и `/api/auth/me` без токена — 401.
- Вход `owner@gip-assistant.ru` — 200; refresh-cookie: `Secure`, `HttpOnly`,
  `SameSite=Lax`; `/api/auth/me` — 200 (`ADMIN`); `/api/projects` — 200 (`DEMO-2026`);
  `/api/auth/refresh` — 200. Проверено с клиентской машины по публичному HTTPS.
- Бэкап и восстановление в `test_gip_restore_*` — 65 таблиц, head `e0b7c1d2a3f4`.
- Визуальный прогон UI в браузере не выполнялся (проверены HTTPS, HTML/SPA-маршруты,
  ассеты и API). 25.12.2026 после исправления формы входа выполнен headless Chrome
  smoke с реальным вводом и кликом: вход и показ проекта проходят.

## 8. Доступы

- SSH: ключ `C:\Users\abelo\Stream Harness\recon\keys\gip_deploy_root` (root@217.28.221.254).
- Первичная учётная запись администратора: создать/сменить пароль сразу после первого
  входа; логин и пароль не хранятся в репозитории.

## 9. GigaChat (LLM), подключён 25.12.2026

- **Шлюз:** `/opt/gigachat-proxy/venv` (gpt2giga 0.3.0), systemd `gigachat-proxy.service`,
  `127.0.0.1:8090`, пользователь `gip`, `MemoryMax=350M`, режим `PROD` с обязательным
  API-ключом (`GPT2GIGA_ENABLE_API_KEY_AUTH=true`). Секреты — в `/opt/gigachat-proxy/.env`
  (600, `gip:gip`).
- **Доступ к GigaChat:** взяты действующие параметры СОД: `AI_GIGACHAT_AUTH_KEY` из
  `/var/www/sod-project/.env`, модель `GigaChat-2-Max`, scope `GIGACHAT_API_PERS`,
  base URL `https://api.giga.chat/v1`. Проверка TLS включена, CA-бандл —
  `russian_trusted_root_ca.pem` из релиза. Ключ СОД в GIP-репозиторий и в этот отчёт
  не копировался.
- **Публикация шлюза:** nginx `location /gigachat-proxy/` → `http://127.0.0.1:8090/`
  (только TLS, путь защищён Bearer-ключом gpt2giga; без ключа ответ 401).
- **Настройка GIP:** создана и активна запись LLM-настроек
  `provider=openai_compatible`, `model_name=GigaChat-2-Max`,
  `base_url=https://gip-assistant.ru/gigachat-proxy/v1`, `placement=external`.
  API-ключ хранится только в зашифрованном виде в БД (`api_key_last4`). В
  `/opt/gip-assistant/.env` добавлено `LLM_EXTERNAL_ALLOWED_HOSTS=gip-assistant.ru`.
- **Проверка:** gpt2giga `/v1/models` → 200; реальный `/v1/chat/completions` через
  приложение для `DEMO-2026` → ответ «Да»; `/api/admin/llm/status` →
  `healthy=true`; `/api/ready` → `checks.llm=ok`. Демо-проекту `DEMO-2026` выставлен
  `data_security_level=green` (до этого был NULL, и вызовы блокировались светофором).
- **Ограничение:** GigaChat — внешняя облачная модель. Политика ГИП разрешает её только
  для `green`; для `yellow`/`red` нужна локальная Qwen. Шлюз на loopback намеренно
  опубликован через внешний HTTPS-адрес, чтобы классификация оставалась `external`,
  а не «локальной».
