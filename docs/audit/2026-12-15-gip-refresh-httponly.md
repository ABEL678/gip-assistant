# Аудит: refresh-токен в httpOnly-cookie

**Проект:** ГИП-Ассистент (`C:\Users\abelo\GIP-Assistant\gip-assistant`)
**Ветка:** `feat/refresh-httponly`, база `main` = `57da81c`
**Пакет (3 коммита):** `8855553` (backend: issue/rotate/logout + context sync),
`4bc59fd` (frontend: убрать refresh из localStorage, `withCredentials`),
`ebb74c3` (docs/context: журнал, метрики)
**Записка исполнителя:** `C:\Users\abelo\Stream Harness\_analysis\gip_refresh_httponly.md`
**Дата аудита:** 15.12.2026
**Роль:** внешний аудитор (код не менялся; БД не пересоздавалась; push не выполнялся)

## 0. Вердикт

**PASS с замечаниями (CHANGES REQUIRED по необязательным пунктам, блокеров нет).**

Ключевые инварианты задачи выполнены и подтверждены кодом + тестами:
refresh живёт только в `Set-Cookie` (HttpOnly), в JSON его нет; ротация
атомарна (гонка не даёт двух живых токенов); logout гасит и cookie, и запись;
CORS с credentials — на явный origin; фронт не хранит refresh в JS и чистит
старые ключи. Прогоны зелёные на базовых значениях.

Требуют решения перед мержем (не блокируют, но и не «косметика»):
1) отсутствует fail-fast/диагностика на сценарий «фронт и API на разных
origin» — сейчас это тихая неработоспособность (см. F-1);
2) порядок операций в `logout` может оставить живую cookie при ошибке БД (F-3);
3) `.env.example` не знает о новых `AUTH_REFRESH_COOKIE_*` (F-4).

## 1. Что проверено (факты, а не пересказ записки)

| Проверка | Как | Результат |
|---|---|---|
| Состояние ветки | `git rev-parse`, `git log --oneline main..HEAD`, `git diff --stat main..HEAD` | 3 коммита, 15 файлов, +670/−146; база `57da81c` совпадает с заданной |
| `pytest backend/tests/ -q` | полный прогон | **1922 passed**, 3 warnings, 165 s (норма ≥1922 соблюдена) |
| `ruff check backend/` | прогон | **23 errors** — ровно базовая величина; в изменённых файлах `ruff` даёт `All checks passed!` |
| `ruff` по 8 изменённым backend-файлам | точечный прогон | чисто |
| `tsc --noEmit` (frontend) | прогон | exit 0 |
| `npm run build` (frontend) | прогон | ✓ built, только предупреждение о размере чанка (не новое) |
| Starlette API | `inspect.signature(Response.set_cookie/delete_cookie)` | Starlette 1.7.0: `secure/httponly/samesite/partitioned` поддерживаются — `delete_cookie` не падает и не теряет атрибуты |
| Чтение кода | `auth_cookies.py`, `routes/auth.py`, `dto/auth.py`, `settings.py`, `main.py`, `auth_service.py`, `revoked_token_repo.py`, `session.ts`, `client.ts`, `AuthContext.tsx`, `authApi.ts`, тесты | см. разделы ниже |
| Остатки старого контракта | grep `refresh_token`, `gip_refresh`, `gip_token`, `auth/refresh|logout|login` по всему репозиторию (py/ts/tsx/md/yml, без node_modules/.venv) | активных потребителей `refresh_token` в JSON **не найдено** (детали — раздел 7) |
| Чужие untracked | `git status --porcelain -uall` | `?? .dsh/pytest_out.txt`, `?? .dsh/workflow-boost/repomap-index.json`, `?? frontend/src/lib/utils.ts`, `?? gip-assistant_plan_waves_M1-M5.md` — **не тронуты**, не добавлены в коммит |

## 2. Cookie-атрибуты

| Атрибут | Ожидание | Факт | Оценка |
|---|---|---|---|
| `HttpOnly` | всегда | `auth_cookies.py:39` (`httponly=True`), не настраивается | OK |
| `Secure` | по окружению, не жёстко | `settings.py:161-166`: `AUTH_REFRESH_COOKIE_SECURE: bool \| None = None`, авто `APP_ENV == "prod"`; явное значение переопределяет; передаётся в `set_cookie` (`auth_cookies.py:38`) и в `delete_cookie` (`:54`) | OK, тест `test_auth_cookie_config.py:59-69` |
| `SameSite` | соответствует топологии | `settings.py:59` дефолт `lax`; `refresh_cookie_samesite` нормализует регистр (`:168-171`); значение валидируется на старте (`:248-257`) | OK для текущей топологии (один origin: Vite-прокси dev / Nginx prod, `frontend/src/api/client.ts:43` baseURL `/api`) |
| `Path` | ограничен | `settings.py:62` = `/api/auth`; уходит на `/api/auth/*` (login/refresh/logout/me), не на остальной API | OK |
| `Max-Age` | согласован со сроком токена | `settings.py:173-176`: `JWT_REFRESH_EXPIRE_DAYS × 86400` (по умолчанию 30 дней); токен выпускается `jose_token_service` с тем же TTL | OK; cookie и запись `revoked_tokens` истекают одновременно |
| `Domain` | host-only по умолчанию | `settings.py:64` = `""` → `domain=None` | OK |

Проверка в тестах: `test_auth_refresh_routes.py:127-138` (`_assert_cookie_attributes`) сверяет атрибуты **из настроек**, а не хардкодом — правильное решение (тест не сломается при смене топологии).

**Отдельный вывод по «lax работает ли»:** да, при нынешней схеме — работает.
Фронт обращается к относительному `/api`, в dev это прокси Vite `5173 → 8000`,
в prod — тот же хост под Nginx. Для браузера это один site, cookie уходит
`same-site` → `Lax` не мешает. Отсюда же следует: `Lax` **не заработает**
при разделении origin'ов (см. F-1).

## 3. Ротация и повторное использование

- refresh читает токен **только** из cookie: `routes/auth.py:175` (`read_refresh_cookie`), тела нет; `test_refresh_ignores_body_token` (`test_auth_refresh_routes.py:232-242`) доказывает, что валидный `{"refresh_token": ...}` в теле без cookie → 401.
- старый `jti` гасится атомарно: `auth_service.py:49-57` → `revoked_token_repo.revoke_if_absent` (`revoked_token_repo.py:28-41`) — `INSERT ... ON CONFLICT (jti) DO NOTHING RETURNING jti`. Атомарность обеспечивает PK/уникальный индекс БД, а не проверка в приложении.
- повторное использование старого → `InvalidTokenError` → 401 с единым detail `«Требуется повторный вход»` (`routes/auth.py:184-189`); тест `:193-219`.
- **Гонка двух одновременных refresh с одинаковой cookie:** второй запрос либо блокируется на конфликте уникального индекса и получает `returning` пустым, либо (если первый уже закоммитил) сразу получает 0 строк → `revoke_if_absent == False` → 401. Двух живых токенов из одного jti не появляется. **Инвариант «не более одного живого refresh» выполняется.** Практическое следствие для клиента — F-2 (второй запрос ожидаемо падает 401, это «ожидаемое падение», а не уязвимость).
- Мелочь, не дефект: `delete_expired` вызывается в конце `refresh`/`logout` (`auth_service.py:64,82`) — уборка не влияет на корректность.

## 4. Утечки refresh

- В JSON: `AccessTokenRead` (`dto/auth.py:58-69`) содержит только `access_token/token_type/user`; `login` (`routes/auth.py:151-155`) и `refresh` (`:191-195`) возвращают именно его. Тесты: `test_auth_refresh_routes.py:157,188` (`assert "refresh_token" not in body`).
- В логах: во всём затронутом коде два логирующих вызова — `routes/auth.py:109` (warning без токена, `user_id`) и `auth_service.py:72` (info без значения токена). Логирования cookie/заголовков/тела нет; `main.py` добавляет только `CORSMiddleware`, request-body-logging middleware не появилось.
- **Чего нет:** отдельного `caplog`-теста «refresh-токен не попадает в лог» (аналогичный есть только для email-токена — `test_auth_email_verification.py:158-166`). Инвариант сегодня держится чтением кода, а не регрессионным тестом → F-8.

## 5. Logout

`routes/auth.py:203-217`: читает cookie → `auth_service.logout(token)` (`revoke_if_absent`, `reason="logout"`) → `clear_refresh_cookie` (Max-Age=0, те же Path/Domain/Secure/SameSite). Тест `:256-279` проверяет обе половины: `max-age=0` **и** что повторный refresh со старым токеном даёт 401. Без cookie — всё равно 204 и `max-age=0` (`:282-289`).

Замечание по порядку операций — F-3.

## 6. CSRF (отдельный вывод)

**Оценка: риск принят как низкий; SameSite для текущей топологии достаточно. Отдельный CSRF-токен не требуется.**

Разбор:
- Cookie отправляется автоматически, `Path=/api/auth` — значит под CSRF-поверхность попадают ровно `POST /api/auth/refresh` и `POST /api/auth/logout` (плюс `login` — но там нужен пароль, CSRF неприменим).
- При `SameSite=Lax` (текущий дефолт) браузер **не прикладывает** cookie к кросс-сайтовым `POST` (Lax отправляет cookie только на top-level GET-навигацию). Значит межсайтовый `<form action="https://app.../api/auth/refresh" method="POST">` уйдёт без cookie → 401. CSRF на refresh/logout в текущей схеме невозможен.
- Даже если `SameSite=None` когда-нибудь включат (F-1): `refresh` вернёт 200 и `Set-Cookie` ротации, но **тело ответа кросс-сайтовому скрипту недоступно** (CORS отдаёт только явный origin фронта, `main.py:82-89`), а новая cookie — это значение, неизвестное атакующему. Захвата сессии нет. Остаётся «griefing»: навязанная ротация (старый jti жертвы гасится — если у жертвы две вкладки/устройства, одна из них может разлогиниться) и навязанный logout (DoS выхода). Плюс современные браузеры блокируют third-party cookies — вектор дополнительно сужается.
- Следствие: защита держится на двух независимых свойствах (SameSite + CORS без чтения тела). Пока топология «один origin» — этого достаточно. **Если появится `SameSite=None`, добавить проверку `Origin`/`Sec-Fetch-Site` на `/api/auth/refresh|logout`** (дешёвая защита без инфраструктуры CSRF-токенов) → F-9.

## 7. Поломка клиентов (breaking change) — отдельный вывод

Проверено grep'ом по всему репозиторию (`refresh_token`, `gip_refresh`, `gip_token`, `auth/refresh|logout|login`), плюс чтение тестов/доков.

**Активных потребителей старого контракта не осталось:**
- backend: `TokenRead`/`RefreshRequest` удалены, в коде только `AccessTokenRead` (`dto/auth.py:58`); упоминания `TokenRead` в `routes/auth.py` — это `AccessTokenRead`.
- тесты: `test_auth_routes.py`, `test_auth_email_verification.py` логинятся и читают только `access_token`; `refresh_token`-утверждений в них нет; новый `test_auth_refresh_routes.py` — cookie-поток.
- gateway (`gip-mcp-gateway`): обращений к `/api/auth/refresh|logout` нет вообще (использует сервисный `GATEWAY_TOKEN_SECRET`) — поломки нет.
- скриптов/CI/e2e-сценариев, которые ждут `refresh_token` в JSON, в репозитории нет.
- фронт: `session.ts:20-26,37-42` хранит только access в памяти и **чистит** легаси-ключи `gip_refresh_token` и `gip_token` при старте и при очистке сессии; `localStorage` в `frontend/src` больше нигде не читается (grep). `client.ts:46` `withCredentials: true`, `session.ts:52-56` отдельный «голый» axios с `withCredentials` и без интерсепторов (цикла refresh→401→refresh нет).
- документация актуальна: `docs/context/API.md:1305-1378`, `ARCHITECTURE.md:276,285`, `TASKS.md:1149-1167` описывают cookie-контракт.

**Что осталось как исторический след (не ломает, но вводит в заблуждение):** F-6.

**Реальный риск поломки при выкатке** (принят и описан исполнителем в записке §4, подтверждаю):
- закешированный старый фронт после деплоя получит 401 на refresh → потребуется перелогин (одноразово);
- клиенты вне браузера (Swagger UI, ручные скрипты) теряют возможность refresh — им нужен cookie-джар; для gateway это неактуально.

## 8. CORS

`main.py:82-89`: `allow_origins=settings.cors_origins_list` (явный список, дефолт
`http://localhost:5173,http://localhost:3000`), `allow_credentials=True`,
`allow_methods=["*"]`. `*` в `CORS_ORIGINS` отсекается на старте
(`settings.py:258-262`, тест `test_auth_cookie_config.py:47-50`) — то есть
`Access-Control-Allow-Origin: *` вместе с credentials недостижим. **OK.**
Замечание: `allow_methods=["*"]` для credentialed-контура избыточен (не
дефект, т.к. methods не участвуют в CSRF-решении при SameSite, но сужение до
`["GET","POST","PATCH","DELETE"]` — гигиена).

## 9. Находки

Формат: `<файл>:<строка> / <проблема> / <серьёзность> / <как исправить>`.

### Блокеры

Нет.

### Важное

**F-1** `backend/src/config/settings.py:228-262` (и вызов `backend/src/main.py:64-70`) / Fail-fast есть для `SameSite=None` без `Secure`, для `*` в CORS, для неизвестного SameSite и пустого имени, но **нет проверки согласованности «SameSite=lax + фронт и API на разных origin»**. При появлении `app.gip-assistant.ru` + `api.gip-assistant.ru` приложение стартует штатно, login выдаёт cookie, браузер её сохраняет (host-only), а на каждый кросс-сайтовый XHR cookie не отправляется → `refresh` всегда 401 → пользователь после F5 «гость» каждые 15 минут. Это именно тихая неработоспособность, которую запрещает ТЗ задачи (в записке §3 п.2—3 она описана как «нужно настроить», но кодом/логом не диагностируется) / **Важное** / добавить в `validate_auth_cookie_config` проверку топологии: если `refresh_cookie_samesite != "none"` и существует CORS-origin, чей host не совпадает с host `APP_PUBLIC_BASE_URL` (или с host самого API), — `RuntimeError` с текстом «фронт и API на разных origin: нужен SameSite=None + Secure»; при пустом `APP_PUBLIC_BASE_URL` — как минимум `logger.warning` на старте. Плюс smoke-тест на новую ветку проверки.

**F-2** `frontend/src/auth/session.ts:65-79`, `frontend/src/auth/AuthContext.tsx:83-105` / Single-flight ограничен вкладкой. Ротация делает refresh одноразовым, а cookie общая на все вкладки: два одновременных bootstrap-refresh (вторая вкладка после F5, «дублирование» при восстановлении сессии) — один выигрывает, второй получает 401 и **молча показывает «гость»**, хотя сессия жива в соседней вкладке. Пользователь видит спонтанный разлогин. Риск был и до правки (общий localStorage), но теперь проигравшая вкладка вообще не может получить новый refresh (JS его не видит — восстановление невозможно, только перелогин) / **Важное** / (а) зафиксировать в `TASKS.md` §4 как явный долг с оценкой UX (в записке он есть только про single-flight «в пределах вкладки», без сценария «вторая вкладка теряет сессию»); (б) предпочтительно — окно идемпотентности на сервере: при повторе погашенного `jti` в течение N секунд (30–60) с `reason="rotation"` возвращать тот же результат ротации (таблица `rotated_to`) вместо 401; (в) или передавать свежий access между вкладками через `BroadcastChannel`, чтобы вкладка не делала свой refresh.

**F-3** `backend/src/adapters/api/routes/auth.py:214-217` / `clear_refresh_cookie` вызывается **после** `await auth_service.logout(token)`. Если ревокация бросит (недоступна БД, ошибка транзакции), ответ будет 500 и cookie **не погашена**: клиент остаётся с рабочей refresh-cookie и не может выйти (фронт при этом локально сессию уже почистил — `AuthContext.tsx:69-71`, т.е. состояние «вышел, но cookie жива»). Асимметрия: logout обязан гасить cookie независимо от серверной записи / **Важное** / гасить cookie **до** обращения к БД (или в `try/finally` вокруг `auth_service.logout`), а ошибку ревокации логировать как warning без токена. Тест: `test_logout_clears_cookie_when_revoke_raises` (репозиторий-заглушка бросает).

**F-4** `.env.example` (нет блока `AUTH_REFRESH_COOKIE_*`; рядом `JWT_REFRESH_EXPIRE_DAYS=30` — стр. 17, `CORS_ORIGINS` — стр. 39-40) / Новые настройки (`AUTH_REFRESH_COOKIE_NAME/SECURE/SAMESITE/PATH/DOMAIN`, `backend/src/config/settings.py:51-64`) не задокументированы в образце окружения. Эксплуатация не узнает, что `Secure` в prod включается сам, и как переключиться на cross-origin. Риск: стенд поднимут без TLS с `APP_ENV=prod` → cookie молча не сохранится (браузер отбросит `Secure` по http), и это будет выглядеть как «refresh не работает» / **Важное** / добавить в `.env.example` блок с комментариями (5 переменных + предупреждение «`AUTH_REFRESH_COOKIE_SECURE=false` только для стенда без TLS») и сослаться на `docs/context/API.md:1320-1327`.

### Предложения

**F-5** `backend/src/adapters/api/routes/auth.py:176-189` / На 401 (`нет cookie` / битый / повтор) сервер **не гасит** протухшую cookie. Браузер держит мёртвую cookie до 30 дней, а bootstrap-эффект (`AuthContext.tsx:86`) на каждой загрузке страницы делает заведомо провальный refresh — лишний 401 в сети и в консоли / **Предложение** / при `InvalidTokenError` тоже вызывать `clear_refresh_cookie(response, app_settings)` (ответ остаётся 401) — клиент перестанет таскать мусор; тест `test_refresh_invalid_cookie_clears_cookie`.

**F-6** `docs/tasks/6.1_plan.md:144-148` (и `:443-481`, `:732-750`), `docs/tasks/5.3_plan.md:815` / Исторические планы описывают **старый** контракт (`refresh_token` в `TokenRead`, refresh телом, `localStorage["gip_token"]`). Это план-артефакты, они не ломают код, но следующий агент/ревьюер может принять их за актуальный контракт / **Предложение** / в шапку `6.1_plan.md` и `5.3_plan.md` добавить одну строку «контракт refresh изменён 15.12.2026 — см. `docs/context/API.md` §auth; здесь историческая запись».

**F-7** `frontend/src/api/authApi.ts:54-57` / `refresh()` — мёртвый дубль: `session.ts:52-79` использует собственный axios, а этот экспорт никем не вызывается (grep). Если его когда-нибудь вызовут через `apiClient`, он пойдёт мимо single-flight (интерсептор `client.ts:19,78` такие URL пропускает) → двойная ротация и 401 / **Предложение** / удалить `refresh()` либо сделать его тонкой обёрткой над `refreshSession()`; `logout()` оставить.

**F-8** `backend/tests/test_auth_refresh_routes.py` (нет caplog-проверки) / Инвариант «refresh не в логах» не защищён регрессионным тестом (для email-токена такой есть — `test_auth_email_verification.py:158-166`) / **Предложение** / добавить `test_refresh_token_never_logged(caplog)`: login/refresh/logout при `caplog.at_level(DEBUG)`, `assert token not in caplog.text`.

**F-9** `backend/src/config/settings.py:253-257` / Защита от `SameSite=None` без `Secure` есть, но при включении `None` CSRF-поверхность растёт (навязанная ротация / навязанный logout) / **Предложение** / если/когда включат `None` — добавить на `/api/auth/refresh` и `/api/auth/logout` проверку `Origin`/`Sec-Fetch-Site` (allow только для своего origin фронта; несовпадение → 403). Сейчас (Lax) не требуется — обоснование в §6.

**F-10** `backend/src/main.py:88` / `allow_methods=["*"]` при `allow_credentials=True` — избыточно для контура cookie / **Предложение** / сузить до фактически используемых методов.

**F-11** `backend/src/application/dto/auth.py:64` / Docstring ссылается на несуществующий тест `test_auth_refresh_cookie.py` (фактический файл — `test_auth_refresh_routes.py`) / **Предложение** / исправить имя файла (иначе ссылка в документации кода ведёт в никуда).

### Вне области аудита (зафиксировано, не проверялось)

- `?? gip-assistant_plan_waves_M1-M5.md` (untracked, чужая сессия): стр. 334, 568 описывают старый контракт и `localStorage "gip_token"`. Не трогал; владельцу — решить судьбу файла.
- `?? frontend/src/lib/utils.ts` (untracked, чужая сессия) — не относится к задаче.
- Долг 6.1 (вне пакета): access-токен не проверяется по `revoked_tokens` (окно 15 мин) и не переживает перезагрузку — см. `TASKS.md` §4.

## 10. Итог по фокусным пунктам задания

| Пункт | Вывод |
|---|---|
| Cookie-атрибуты | HttpOnly — всегда; Secure — по окружению (не жёстко); SameSite=lax соответствует текущей топологии «один origin»; Path ограничен; Max-Age = TTL токена. Замечание: нет fail-fast на смену топологии (F-1) |
| Ротация / повтор | Атомарная (PK `jti`, `ON CONFLICT DO NOTHING`), повтор → 401; гонка двух refresh не даёт двух живых токенов, второй падает 401. UX-следствие для нескольких вкладок — F-2 |
| Утечки | refresh отсутствует в JSON (тесты) и в логах (код); нет caplog-теста — F-8 |
| Logout | Гасит cookie (`Max-Age=0`, те же Path/Domain) и запись; порядок операций — F-3 |
| Поломка клиентов | Активных потребителей `refresh_token` в JSON не осталось (тесты, gateway, скрипты, доки); фронт не хранит refresh в JS и чистит легаси-ключи. Исторические планы — F-6 |
| CSRF | SameSite=Lax достаточно для текущей топологии; при `SameSite=None` — добавить проверку Origin (F-9) |
| CORS | Явный origin, `*` отсекается на старте; `allow_methods=["*"]` — гигиена (F-10) |
| Прогоны | pytest 1922 passed; ruff 23 (база); tsc 0; build ✓ |

**Вердикт: PASS с замечаниями.** Блокеров безопасности нет; F-1, F-3, F-4
рекомендую закрыть отдельным коммитом до мержа в `main`, остальное — по
усмотрению владельца.

---
Аудитор: code-reviewer
