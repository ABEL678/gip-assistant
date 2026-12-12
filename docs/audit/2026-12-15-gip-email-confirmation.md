# Аудит: email-подтверждение (задача 6.1a)

**Репозиторий:** `C:\Users\abelo\GIP-Assistant\gip-assistant`
**Ветка:** `feat/email-confirmation` (от `main` = `4878626`)
**Коммиты в диапазоне:** `e0bfff0` (данные: `users.email_verified_at`, таблица
`email_verification_tokens`, миграция `b8d1c6a4e2f7`), `8cdacb0` (порт `EmailPort`,
SMTP-адаптер, `EmailVerificationService`, `POST /api/auth/verify-email`,
`POST /api/auth/resend-verification`, DTO, DI, тесты, API.md/DATABASE.md/TASKS.md).
**Дата аудита:** 15.12.2026
**Тип:** приёмочный аудит пакета (2 коммита), фокус — безопасность токена и гонки.
**Код не изменялся.** Настоящий отчёт — единственный файл, добавленный аудитором.

---

## 0. Вердикт

**ОДОБРИТЬ С ЗАМЕЧАНИЯМИ (APPROVE WITH CHANGES).**
Блокеров нет: одноразовость держится на уровне БД, сырой токен в БД/ответы/логи
не попадает, миграция одна и обратима, новых зависимостей нет, 1875 тестов
зелёные, `ruff` ровно на базе 23. Замечания к внесению до публичного контура:
лимит на `resend-verification` (M1), компенсация при отказе SMTP после гашения
прежней ссылки (M2), автотест SQL-одноразовости (M3), `.env.example` +
`APP_PUBLIC_BASE_URL` (M4), судьба токена в URL письма (M5).

---

## 1. Выполненные проверки (факты прогонов)

| Проверка | Команда | Результат |
|---|---|---|
| Состояние ветки | `git rev-parse`, `git log --oneline`, `git status` | `feat/email-confirmation`, HEAD `8cdacb0`, база `main` = `4878626` — совпадает с заданием |
| Чужое в рабочем дереве | `git status --porcelain` | только чужие untracked: `.dsh/`, `frontend/src/lib/utils.ts`, `gip-assistant_plan_waves_M1-M5.md` — **не тронуты** |
| Тесты | `.venv\Scripts\python.exe -m pytest backend/tests/ -q` | **1875 passed**, 3 warnings, 158.83 s (база 1857 + 18 новых — число в записке подтверждено) |
| Линтер | `.venv\Scripts\ruff.exe check backend/` | **23 errors** — ровно база; все 23 в чужих файлах (`alembic/env.py`, `routes/entity_types.py`, `models/goal*.py`, `dto/revision.py`, `value_objects/document.py`, 2 теста, `worker/excel_worker.py`). Прогон по 7 новым/изменённым файлам фичи: `All checks passed!` |
| Alembic: головы | `alembic heads` (из `backend/`) | одна голова `b8d1c6a4e2f7 (head)` |
| Alembic: дрейф | `alembic check` | `No new upgrade operations detected.` (SAWarning про циклы `actions/documents/premises` — предсуществующий) |
| Зависимости | `git diff --name-only 4878626..8cdacb0` по `pyproject|requirements|.env|lock` | **пусто** — новых зависимостей и правок `.env` нет; SMTP на stdlib `smtplib`/`email.message` |
| Отправка в тестах | просмотр `email_verification_test_utils.py`, `test_auth_*.py` | реального SMTP нет нигде: везде `FakeEmailSender`, `dependency_overrides[get_email_sender]` |
| Секреты в диффе | чтение `config/settings.py` (новый блок) | только поля из окружения с пустыми дефолтами; `SMTP_PASSWORD` не логируется |
| Доки | дифф `API.md` / `DATABASE.md` / `TASKS.md` | HTTP-контракт и схема соответствуют коду (см. M/— ниже про §20 и ARCHITECTURE/CONTEXT) |

**Ограничение аудита:** живой SMTP-прогон не выполнялся (стенд без `SMTP_HOST`), БД
не пересоздавалась, `downgrade` в этом прогоне не повторялся (проверен исполнителем
по записке §4; обратимость подтверждается чтением `downgrade()` — снимает индексы,
таблицу и колонку в обратном порядке, симметрично `upgrade()`).

---

## 2. Безопасность токена и гонки (отдельный разбор)

### 2.1 Сырой токен только в письме, в БД — хеш
- `domain/services/email_verification_service.py:110-115`: `secrets.token_urlsafe(32)`
  (256 бит энтропии) → в письмо уходит `raw_token`, в БД пишется `hash_token(raw)`
  (SHA-256 hex, `:51-58`). Колонка `token_hash VARCHAR(64) UNIQUE` —
  `adapters/db/models/email_verification_token.py`.
- **Вывод: подтверждено.** Сырое значение не сохраняется ни в `users`, ни в токенах;
  дамп БД не даёт возможности подтвердить чужой адрес. Отсутствие соли принято:
  значение случайное 256-битное, словарной атаки нет, а уникальность обеспечивает
  UNIQUE-индекс (обоснование в докстринге сервиса корректно).

### 2.2 Одноразовость атомарна (гонка двух подтверждений)
- `adapters/db/repositories/email_verification_repo.py:58-72` — единственный
  `UPDATE email_verification_tokens SET used_at = :now WHERE token_hash = :h AND
  used_at IS NULL AND expires_at > :now RETURNING user_id`.
- **Вывод: подтверждено, двух успехов быть не может.** В PostgreSQL (READ COMMITTED,
  настройка проекта по умолчанию) второй `UPDATE` того же ряда блокируется до
  завершения транзакции первого, затем перепроверяет предикат на новой версии
  строки; `used_at` уже не NULL → строка не попадает в `RETURNING` → `consume`
  вернёт `None` (`:71-72`) → сервис (`email_verification_service.py:145-149`)
  бросит `InvalidVerificationTokenError` → 400. Проверка `expires_at > now` идёт
  в том же предикате, поэтому «истёк между чтением и UPDATE» тоже не проходит.
  Предварительное чтение (`:138-143`) нужно только для различения 400/410 и на
  одноразовость не влияет — это правильная архитектура: решение в БД, не в коде.
- Гашение токена и выставление `users.email_verified_at` — statement'ы одной
  транзакции (commit в `get_db_session`), т.е. «токен погашен, но не подтверждён»
  не фиксируется.

### 2.3 Сравнение постоянного времени
- Литерального `secrets.compare_digest` нет: сравнение выполняется поиском по
  UNIQUE-индексу `token_hash` в БД. **Оценка: эквивалентно по стойкости** —
  атакующий сравнивает не байты секрета, а хеш, который он не контролирует;
  восстановление 256-битного значения по таймингам индекса невозможно. Формально
  требование «сравнение постоянного времени» закрыто архитектурой, а не вызовом
  `compare_digest`; отдельного действия не требуется.

### 2.4 Срок жизни настраиваемый и действительно проверяется
- `config/settings.py`: `EMAIL_VERIFICATION_TOKEN_TTL_HOURS: int = Field(default=24, gt=0)`
  (положительность валидируется на старте).
- `dependencies.py:559-570` передаёт настройку в сервис; `email_verification_service.py:89,114`
  кладёт `expires_at = now + ttl`; проверка — дважды (`is_expired` и предикат UPDATE).
- **Вывод: подтверждено**, см. замечание S6 (тест не доказывает, что значение
  берётся из настроек, а не захардкожено).

### 2.5 Утечки: ответы, логи, тексты ошибок
- Ответы: `application/dto/auth.py` — `EmailVerificationRead` содержит только
  `email`/`email_verified`; `AuthUserRead.email_verified` — вычисляемый bool.
  Токена и хеша в ответах нет.
- Логи: сервис пишет только `user_id` (`email_verification_service.py:124-126,157`,
  `:173-176`); адаптер — только `"SMTP: письмо не отправлено (%s)"` с типом
  исключения и `"SMTP: письмо отправлено"` без адресата
  (`adapters/notifications/email_sender.py:57-68`). Адрес получателя в логи не
  попадает — это осознанно и правильно.
- Тексты ошибок: `EmailDeliveryError("SMTP: отправка не удалась")`,
  `EmailDeliveryError("SMTP не настроен: SMTP_HOST пуст")` — без токена и без
  учётных данных; `raise ... from err` сохраняет причину в traceback, но наружу
  FastAPI отдаёт только `detail` роута.
- Проверено тестом **самому** (не по записке): `test_auth_email_verification.py:148-156`
  `test_token_never_logged` — `caplog.at_level(logging.DEBUG)` вокруг регистрации и
  подтверждения, затем `assert raw_token not in caplog.text`. Тест валиден; дополнять
  его нужно только ветвью `resend` (S1-смежное). **Вывод: утечек в ответы/логи/
  ошибки не найдено.**
- Отдельно: параметр `expires_at`/`now` в логи не выводятся вообще, поэтому
  косвенной утечки по времени жизни нет.

### 2.6 Токен в URL
- API принимает токен **телом** (`VerifyEmailRequest`, `dto/auth.py`), и это
  правильный выбор: query-строка попала бы в access-логи Nginx/Uvicorn.
  Но ссылка в письме сама является query-URL фронтенда
  (`email_verification_service.py:63`: `{base}/verify-email?token={raw_token}`),
  поэтому при появлении UI токен окажется в access-логах фронтенда/прокси и в
  Referer. См. M5.

---

## 3. Находки

### 3.1 Важные (MAJOR) — внести до публичного контура

**M1. `backend/src/adapters/api/routes/auth.py:222-241`,
`backend/src/domain/services/email_verification_service.py:160-176` — у
`resend-verification` нет ни лимита, ни кулдауна. / Важно (до пилота — блокирующее
для публичного контура) / Последствия: (а) неограниченная рассылка писем на чужой
адрес (спам/репутация домена/расход SMTP-квоты), (б) каждый вызов гасит живую
ссылку жертвы (`invalidate_pending`), т.е. посторонний, зная email, бесконечно
«ломает» подтверждение, (в) каждый вызов занимает поток до `SMTP_TIMEOUT_SECONDS=10`
— дешёвый вектор истощения. Лимита нет нигде в `backend/src` (проверено поиском
`rate.?limit|slowapi|Limiter|throttl` — совпадений нет). Исправление: (1) кулдаун
на адрес — не чаще 1 раза в 60 с и не более N в час: перед `send_verification`
проверять `max(created_at)` по `email_verification_tokens` для `user_id` (отдельный
метод порта, например `last_issued_at(user_id)`), при превышении — тихий `return`
(ответ остаётся 202, анти-оракул не ломается); (2) лимит на IP — на уровне прокси
(Nginx `limit_req`) до появления приложения-лимитера; (3) то же для `register`
(создание писем там тоже не ограничено).

**M2. `backend/src/domain/services/email_verification_service.py:107-122` —
гашение прежних токенов выполняется **до** создания нового и **до** отправки. /
Важно / Если `send` бросает `EmailDeliveryError` (а `resend` его глотает, `:170-176`),
транзакция всё равно коммитится в `get_db_session`: старая рабочая ссылка погашена,
письмо с новой не ушло → пользователь остаётся без действующей ссылки, при этом
снаружи 202 «всё хорошо». То же при отказе `create` после успешного
`invalidate_pending`. Исправление: переставить порядок — создать токен, отправить
письмо, и только после успешной отправки гасить прежние (`invalidate_pending`
после `send`), либо при `EmailDeliveryError` откатывать транзакцию
(`await session.rollback()` на уровне зависимости/юнит-оф-ворка) и оставлять старую
ссылку живой; в `resend` — не глотать ошибку до записи токена.

**M3. `backend/src/adapters/db/repositories/email_verification_repo.py:58-72` —
ключевое свойство безопасности (одноразовость SQL-адаптера) не покрыто ни одним
автотестом. / Важно / Все роут-тесты используют `FakeEmailVerificationRepository`
(`backend/tests/email_verification_test_utils.py:46-97`), который реализует те же
правила в Python; SQL-адаптер не инстанцируется ни в одном тесте (`SmtpEmailSender`
— тоже, см. S4). Значит регрессию предиката (`used_at IS NULL`,
`expires_at > now`, `RETURNING`) набор не поймает. Исправление: интеграционный тест
на PostgreSQL (маркер `postgres`): `create` → два конкурентных `consume` в двух
сессиях (`asyncio.gather` с отдельными `AsyncSession`) → ровно один `user_id`,
второй `None`; плюс `consume` протухшего и повторного → `None`. Как минимум —
юнит-тест на скомпилированный SQL. Оговорка: живой прогон исполнителя (записка §4)
подтверждает поведение вручную, но не защищает от регрессии.

**M4. `.env.example` (78 строк, новых ключей нет) + `backend/src/config/settings.py:56-70`
— конфигурация почты не задокументирована в образце окружения. / Важно (деплой) /
`SMTP_HOST/PORT/USER/PASSWORD/FROM/USE_TLS/TIMEOUT_SECONDS`,
`APP_PUBLIC_BASE_URL`, `EMAIL_VERIFICATION_TOKEN_TTL_HOURS` вводятся кодом, но в
`.env.example` их нет; при выкатке на стенд письма молча не уходят (пустой
`SMTP_HOST` = только warning в лог, 201 наружу — по решению это корректно, но
диагностируется плохо). Дополнительно `APP_PUBLIC_BASE_URL` имеет рабочий дефолт
`http://localhost:5173`: при незаполненном значении в прод-письмах будет ссылка на
localhost. Исправление: добавить в `.env.example` закомментированный блок из 8
строк с пояснением «пустой SMTP_HOST = транспорт выключен»; на старте приложения
логировать один warning, если `SMTP_HOST` пуст, а окружение не dev.

**M5. `backend/src/domain/services/email_verification_service.py:61-63` — токен в
query-строке ссылки письма. / Важно (закрыть в шаге 6.1b/UI или сейчас в API.md) /
API специально принимает токен телом, но ссылка `.../verify-email?token=...` — это
URL фронтенда: он попадёт в access-логи Nginx/фронт-сервера, в `Referer` при
переходе по внешним ссылкам со страницы, в историю браузера и в превью-сканеры
почтовых клиентов (часть сканеров открывает ссылки — тогда подтверждение
сработает «само», это отдельный риск). Исправление: в UI-странице сразу после
чтения токена чистить адресную строку (`history.replaceState`), отдавать токен
только POST-телом, добавить `Referrer-Policy: no-referrer` для страницы; в
`API.md` зафиксировать это требование к 6.1b.

### 3.2 Рекомендации (MINOR)

**S1. `backend/src/domain/services/email_verification_service.py:170-176` —
`except Exception  # noqa: BLE001` слишком широк. / Рекомендация / Анти-оракул
оправдывает «не пробрасывать наружу», но не оправдывает потерю диагностики: ошибка
БД или опечатка в коде будет выглядеть как «письмо не отправлено». Исправление:
`except EmailDeliveryError` — как в `routes/auth.py:93-101`; для прочих исключений —
`logger.exception(...)` (в лог, не наружу) и всё равно 202.

**S2. `backend/src/adapters/api/dependencies.py:559-580` — блок вставлен между
секциями Auth и Security без визуального разделителя, а аннотации-алиасы
проаннотированы строками (`token_repo: "EmailVerificationRepoDep"`). / Рекомендация /
Строковые forward-ref не нужны: алиасы определяются на уровне модуля и доступны
при вызове; добавить пустую строку перед `# ---------- Security (сервисный токен
gateway→backend, шаг 4.3) ----------` (`:581`) для единообразия с остальным файлом.

**S3. `backend/tests/test_auth_email_verification.py:322-330` — тест TTL не
доказывает, что значение берётся из настроек. / Рекомендация / Проверяется только
дефолт 24 ч: если бы `dependencies.get_email_verification_service` игнорировал
`settings.EMAIL_VERIFICATION_TOKEN_TTL_HOURS` и передавал литерал 24, тест прошёл
бы. Добавить вариант с не-дефолтным TTL (monkeypatch
`backend.src.adapters.api.dependencies.settings` либо override
`get_email_verification_service` сервисом с `ttl_hours=1`) и проверить
`expires_at` ≈ 1 ч.

**S4. `backend/src/adapters/notifications/email_sender.py` (весь файл) — у
SMTP-адаптера нет ни одного теста. / Рекомендация / Не покрыты: ветка пустого
`SMTP_HOST` → `EmailDeliveryError` (её сейчас имитирует только
`FakeEmailSender.fail`), сборка `EmailMessage` (From/To/Subject, plain text),
преобразование `OSError`/`SMTPException` в `EmailDeliveryError`, отсутствие
`login` при пустом `SMTP_USER`. Дешёвый тест — monkeypatch `smtplib.SMTP` на
контекстный менеджер-заглушку; сети не требуется. Отдельно: поддерживается только
STARTTLS-сценарий (порт 587); неявный TLS (465) не реализован — зафиксировать в
докстринге/`.env.example`.

**S5. Доки не синхронизированы полностью. / Рекомендация** (правило `AGENTS.md`
§«Обновление AI-контекста»):
- `docs/context/TASKS.md:779` ссылается на «API.md §20» — такой секции нет: auth —
  это `docs/context/API.md:1272` «§10. Аутентификация» (verify-email — `:1352`,
  resend — `:1387`). Поправить номер.
- `docs/context/ARCHITECTURE.md:150` (`notifications/ # Telegram-бот`) и `:423`
  (таблица зависимостей адаптера) не отражают новый `email_sender.py`/`EmailPort` —
  архитектурная карта теперь неполна.
- `docs/context/CONTEXT.md` — упоминаний `verify-email`/`email_verified` нет.
- `docs/context/DATABASE.md` — файл заканчивается без перевода строки (в диффе
  `\ No newline at end of file`).

**S6. `backend/src/adapters/db/repositories/email_verification_repo.py` — нет
уборки просроченных токенов. / Рекомендация** / Каждая регистрация и каждый
`resend` добавляют строку навсегда; при росте это мусор в таблице и в UNIQUE-индексе.
Добавить либо периодическое `DELETE ... WHERE expires_at < now() - interval '30 days'`
(в существующий контур обслуживания/CLI), либо хотя бы задачу в `TASKS.md`.

**S7. `backend/src/adapters/api/routes/auth.py:93-101` — письмо уходит до commit
регистрации. / Рекомендация** / Если commit после отправки упадёт (например,
конкурентный `register` того же email выиграет гонку уникальности), письмо уже
отправлено, а ссылка мертва (409 в ответе — пользователь, скорее всего, не
заметит). Вероятность низкая, но исправление простое: отправлять письмо после
успешного commit (в `BackgroundTasks`/после `await session.commit()` в зависимости
от принятого в проекте способа), либо зафиксировать это как принятый риск.

**S8. `backend/src/adapters/api/routes/auth.py:203-219` — 410/400 различают
«протухла» и «уже использована». / Рекомендация (принять как есть)** / Само по
себе различие раскрывает лишь факт, что токен когда-то существовал, и помогает
пользователю; анти-оракул существования учётки не задет (нужен сам 256-битный
токен). Решение верное, просто фиксирую как осознанный компромисс — стоит строкой
в `API.md` (сейчас сказано, но без слова «почему не оракул» — уже есть в
записке §3).

---

## 4. Что проверено и признано корректным (не переделывать)

1. **Анти-оракул перевыпуска.** `routes/auth.py:222-241` + `service:160-176`:
   неизвестный адрес, telegram-учётка без email, уже подтверждённый адрес и отказ
   SMTP — все дают 202 (`test_resend_unknown_email_is_uniform_202`,
   `test_resend_for_verified_user_sends_nothing`, `test_resend_survives_smtp_failure`).
2. **Одноразовость на уровне API**: повторный `verify-email` — 400 с тем же
   detail, что «чужой/мусорный» токен; чужой токен подтверждает только своего
   владельца (`test_foreign_token_confirms_only_its_owner`).
3. **Обратная совместимость со старыми учётками**: `email_verified_at` nullable,
   данных не заполняет (`alembic/versions/b8d1c6a4e2f7_email_verification.py:13-15,36-39`),
   ни одна существующая проверка входа не тронута — в диффе `routes/auth.py`
   `login`/`refresh`/`me` не менялись, добавлено только поле ответа
   `email_verified: bool = False`; неподтверждённый входит как раньше
   (`test_login_allowed_and_flag_false`). ТЗ 8.0 §2.6 отдельных правил
   подтверждения не задаёт — минимально-инвазивный выбор обоснован.
4. **Зависимости не добавлены**, `.env` не менялся; `smtplib`/`email.message` —
   stdlib; `asyncio.to_thread` для синхронного SMTP — верное решение против
   блокировки event loop.
5. **Домен чистый**: `domain/ports/email_port.py` и
   `domain/entities/email_verification_token.py` не импортируют FastAPI/SQLAlchemy;
   `EmailVerificationRepository` — отдельный порт, а не методы `UserRepository`
   (иначе сломались бы in-memory дублёры) — архитектурно правильно и обосновано в
   докстринге.
6. **Миграция**: одна голова, `alembic check` без дрейфа, `downgrade()`
   симметричен, `server_default=now()` на `created_at`, FK `ON DELETE CASCADE`,
   индексы объявлены в `__table_args__` модели (требование `AGENTS.md`) и совпадают
   с миграцией.
7. **Проводка DI**: сервис собирается из настроек, порт/репозиторий подменяются в
   тестах — сервис в тестах настоящий, проверяются и правила, и проводка.
8. **Журнал в записке соответствует фактам**: 1875/23/одна голова/downgrade —
   подтверждено прогонами; 18 новых тестов посчитаны верно.

---

## 5. Что вне проверки (не покрыто этим аудитом)

- **Живая отправка по SMTP** (стенд без `SMTP_HOST`): сетевой обмен, STARTTLS,
  аутентификация, поведение при таймауте — не проверялись. Тесты используют только
  `FakeEmailSender`.
- **Реальная конкуренция на PostgreSQL** (два `UPDATE` в двух сессиях) — вывод §2.2
  сделан по семантике READ COMMITTED и по тексту одного statement, а не живым
  параллельным прогоном; закрывается тестом из M3.
- **Повторный `alembic downgrade -1` → `upgrade head`** в этом прогоне не
  выполнялся (запрет трогать БД); обратимость оценена чтением `downgrade()`.
- **Nginx/прокси и фронтенд** (access-логи, `Referer`, сканеры ссылок в почте) —
  вне репозитория; требование вынесено в M5.
- **UI-страница `/verify-email`** отсутствует (отдельный шаг 6.1b) — UX-
  поведение после перехода по ссылке не проверялось.
- **Ограничения функциональности для неподтверждённых** (продуктовое решение) —
  по-прежнему открытый вопрос, аудитом не разрешается.
- Чужие untracked файлы (`.dsh/`, `frontend/src/lib/utils.ts`,
  `gip-assistant_plan_waves_M1-M5.md`) не читались и не изменялись.

---

Подготовил: **code-reviewer**

---

## 6. Правки по вердикту (ветка `feat/email-confirmation-fixes`)

Внесены после вердикта §0; отчёт аудитора выше не изменялся. База ветки —
`feat/email-confirmation` (`3af1989` = `main` `4878626` + 3 коммита фичи):
в `main` кода подтверждения ещё нет, поэтому «от `main`» буквально означало бы
ветку без предмета правок. `main` не тронут.

| Находка | Что сделано | Где |
|---|---|---|
| **M1** | Кулдаун повторной выдачи на пользователя, значение — из настроек (`EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS`, 60 с; `0` — выкл.). Внутри окна письмо не уходит, живая ссылка не гасится, наружу тот же 202. Основание — `last_pending_issued_at` (считаются только живые выдачи, поэтому отказ SMTP окно не запускает). Лимит по IP — за прокси (в приложении не реализуется). | `email_verification_service.py` (`resend`, `_is_cooling_down`), `ports/repositories.py`, `settings.py` |
| **M2** | Порядок: создать токен → отправить → погасить прежние (`invalidate_pending(..., keep_token_hash=...)`). При `EmailDeliveryError` — компенсация `invalidate(token_hash)`, прежняя ссылка остаётся рабочей. | `email_verification_service.py:send_verification`, `email_verification_repo.py` |
| **M3** | Интеграционный тест на реальном PostgreSQL в savepoint-транзакции: повторный `consume` → `None`; двойной `confirm` → один успех + `InvalidVerificationTokenError`; просрочка; `invalidate`/`invalidate_pending(keep=…)`; `purge_expired` не задевает живые строки. Оговорка: конкуренция двух соединений в savepoint-изоляции невоспроизводима — проверен последовательный повтор на том же SQL-предикате. | `backend/tests/test_email_verification_repository.py` |
| **M4** | `.env.example`: блок email-ключей без секретов (SMTP, TTL, кулдаун, retention, `APP_PUBLIC_BASE_URL`) + пометка «только STARTTLS». Дефолт `http://localhost:5173` убран; `validate_email_config` на старте: warning в dev, `RuntimeError` в prod при настроенном SMTP. | `.env.example`, `config/settings.py`, `main.py`, `backend/tests/test_email_sender.py::TestConfigValidation` |
| **M5** | Полный уход от ссылки-URL (одноразовый код в письме) меняет UX и требует решения владельца — вынесено в записку. Реализовано минимальное смягчение: обязательный контракт UI 6.1b зафиксирован в `API.md` §10 (`history.replaceState`, токен только телом, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`). | `docs/context/API.md` |
| **S1** | `except EmailDeliveryError` + отдельная ветка `logger.exception` для прочих сбоев (анти-оракул сохранён, диагностика не теряется). | `email_verification_service.py:resend` |
| **S3** | Тесты доказывают чтение настроек: TTL 2 ч (не дефолт), кулдаун 45 с в сервисе, база ссылки из `APP_PUBLIC_BASE_URL`. | `test_auth_email_verification.py` |
| **S4** | Тесты SMTP-адаптера без сети (`smtplib.SMTP` — заглушка): пустой `SMTP_HOST`, сборка `EmailMessage`, `starttls`/`login` по настройкам, `OSError`/`SMTPException` → `EmailDeliveryError` без утечки текста письма/учётных данных/адресата. | `backend/tests/test_email_sender.py` |
| **S5** | `TASKS.md`: «API.md §20» → §10 (такой секции нет). `ARCHITECTURE.md`: `notifications/email_sender.py` в карте адаптеров. `CONTEXT.md`: упоминание verify-email/resend. `DATABASE.md`: перевод строки в конце + раздел уборки. | доки |
| **S6** | `purge_expired(cutoff)` удаляет строки с `expires_at < now − EMAIL_VERIFICATION_TOKEN_RETENTION_DAYS` (30 суток) при каждой выдаче. | `email_verification_repo.py`, `email_verification_service.py` |

**Не вносилось (осознанно):** S2 закрыт попутно (алиасы-аннотации перенесены
выше сервиса, строковые forward-ref убраны, разделитель секций восстановлен);
S7 (письмо до commit регистрации) и S8 (400/410) оставлены как принятые риски
вердикта — правка S7 требует выбора механизма отложенной отправки, это
отдельное решение.

**Прогоны после правок:** `pytest backend/tests/ -q` — см. записку
`_analysis/gip_email_fixes.md` (число тестов и статус); `ruff check backend/` —
23 (база); `alembic heads` — одна голова `b8d1c6a4e2f7`, `alembic check` — без
дрейфа (модели не менялись, миграций нет).
