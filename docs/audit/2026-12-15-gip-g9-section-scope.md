# Аудит пакета Г9 — отправка `section_scope` в К2 (сторона ГИП)

**Репозиторий:** `C:\Users\abelo\GIP-Assistant\gip-assistant`, ветка `feat/section-scope-send`.
**Диапазон:** `main` (`901706b`) … `f353370` («feat(spine): этап отправляет область разделов (section_scope)…»).
**Состав:** 14 файлов, +1002 / −12 (`git diff --stat main...f353370`) — совпадает с заданием.
**Спека (источник истины):** `C:\Users\abelo\sod-project\docs\SPINE_CONTRACTS_K1_K5.md` ред. 2.5 — §5.2 (`k2-stage-v1`), §5.2.1 (валидация области), §5.3, §5.3.1, §5.5, §8 Г9; приёмная сторона — `sod-project`, `231c318` (пакет С4+С12: `external_api/views_release_stage.py`, `external_api/serializers.py`, `storage/domain/services/spine_stage_scope.py`).
**Дата аудита:** 15.12.2026. **Код не менялся; отчёт — единственный созданный файл.**

## Вердикт: CHANGES REQUIRED

**Основание (одной фразой):** правила груза Г9 выполнены точно (`[]` не уходит никогда, `null`/отсутствие = «все разделы», `trim`+дедупликация с сохранением порядка, дефект «все коды пусты» → `400` до сети), права не расширены, реестр долга изоляции записан честно, — но **классификатор `409` считает «неизвестные разделы» любой `state_conflict`**, включая второй смысл того же кода от той же приёмной стороны (`external_id_object_mismatch`), и **второй путь отправки К2 (передача решения `POST /management-decisions/{id}/send`) теряет разобранный исход целиком**, показывая человеку `status="queued"` при пустой очереди. То есть требования §8 Г9 «`409` показывается как „раздел не найден в СОД — обновите К0-a и повторите“, не как сбой» и «нет тихого успеха» выполняются на одном из двух путей и с ложным диагнозом на соседнем конфликте.

### Что проверено инструментально (и это не доказательство отсутствия дефектов)

| Проверка | Результат |
|---|---|
| `git status --short --branch` | ветка `feat/section-scope-send` на `f353370`; **3 посторонних untracked-объекта** (`.dsh/`, `frontend/src/lib/utils.ts`, `gip-assistant_plan_waves_M1-M5.md`) — не мои, не трогал (см. §«Посторонние изменения») |
| `git diff --name-status main...f353370` | 14 файлов: 3 A, 11 M — состав совпадает с заданием |
| `.venv\Scripts\ruff.exe check` по 8 изменённым backend-файлам | «All checks passed!», exit 0 |
| `pytest backend/tests/test_auth_test_utils_debt.py` | **5 passed** (1.57 с) — реестр долга самопроверяемый и сходится |
| Прямой вызов классификатора (репро M1) | `state_conflict` + `reason="external_id_object_mismatch"` → `[]` → исход `unknown_sections` (**воспроизведено**) |
| Полный прогон pytest / `tsc` / `npm run build` | **не выполнялся** — 1596 зелёных по заданию доказательством не считаются; БД и сборка вне рамок «только чтение» |
| Кросс-ревизия приёмной стороны | `git show 231c318:external_api/{views_release_stage,serializers}.py` (см. M1, M3) |

---

## BLOCKER

Нет. Дефектов с потерей данных, ослаблением доступа или разрушением контракта не найдено.

---

## MAJOR

### M1. `backend/src/domain/value_objects/release_stage_scope.py:159-166` / классификатор `409` считает «неизвестные разделы» **любой** `state_conflict`, а не только тот, что пришёл со списком кодов → человеку подставляется ложный диагноз «обновите К0-a», реальная причина теряется / **MAJOR** / требовать наличия `details.unknown_section_codes` (списка) либо `details.reason="unknown_section_codes"`; `state_conflict` с чужим `reason` и без списка — возвращать `None` (прежний путь)

**Что происходит.** Проверка сводится к «код конверта равен `state_conflict`»:

```python
matched = code == STATE_CONFLICT_CODE or reason == UNKNOWN_SECTION_CODES_REASON
```

`state_conflict` в §2.3 — **семейство** доменных конфликтов, а не синоним «нет раздела». Спека прямо перечисляет в этом коде как минимум три разных смысла (строки 236, 437, 525: отсутствующий раздел в `section_scope`, `value_already_set` задания, доменное противоречие вообще). Приёмная сторона того же маршрута К2 отдаёт **второй** `409` с этим же кодом:

```python
# sod-project 231c318: external_api/views_release_stage.py:167-175
except ExternalIdObjectMismatch as exc:
    body = error_payload('state_conflict', str(exc),
                         details={'reason': 'external_id_object_mismatch'})
    return Response(body, status=409)
```

ГИП на такой ответ выдаёт исход `unknown_sections` с текстом «СОД не нашёл в составе проекта разделы из области этапа — этап не записан. Обновите состав (К0-a) и повторите отправку», хотя причина другая (`external_id` уже связан с другой записью этапа, §7.1) и обновление К0-a её **никогда** не вылечит. Одновременно теряется настоящее сообщение СОД: исключение, которое ушло бы в `errors.py` с реальной причиной, подавлено (`spine_sync_service.py:651-652` не срабатывает, т.к. вернулся `[]`, а не `None`).

**Репро (только чтение, без сети и БД):**

```
.venv\Scripts\python.exe -c "... unknown_section_codes(code='state_conflict',
  reason='external_id_object_mismatch', details={'reason':'external_id_object_mismatch'})"
→ []            # matched, а списка нет
→ unknown_sections_message([]) → «…Обновите состав (К0-a) и повторите…»
```

**Почему это не MINOR.** Это ровно тот класс ошибки, который в Г11 уже чинили («два `409` одного кода человеку говорят разное», `spine_port.py:22-26`), и ровно то, что запрещает §5.2.1/§8 Г9 («подставлять здесь диагноз про К0-a значило бы врать о причине»). Комментарий в коде (`spine_sync_service.py:645-647`) обещает различать «второй смысл 409», но различает только `idempotency_conflict` — третий смысл того же кода не учтён, и обещание не выполняется.

**Как исправить.** Признак «отказ по области» — **наличие списка** (§5.2.1: ответ обязан нести `details.unknown_section_codes` полным списком), а `reason` — только запасной равнозначный признак:

```python
if code == IDEMPOTENCY_CONFLICT_CODE:
    return None
raw = (details or {}).get(UNKNOWN_SECTION_CODES_KEY)
has_list = isinstance(raw, list)
if not (has_list or reason == UNKNOWN_SECTION_CODES_REASON):
    return None
...
```

Тест `backend/tests/test_release_stage_section_scope.py:192-204` (`test_409_unknown_sections_without_list_still_explained`) сейчас **закрепляет** дефектное поведение (`state_conflict` + пустые `details` → исход `unknown_sections`) — его надо переписать в «пустые `details` → прежний путь (`pytest.raises`)», иначе правка не пройдёт. Плюс добавить кейс `details={'reason':'external_id_object_mismatch'}` → `pytest.raises(SpinePayloadConflictError)`.

---

### M2. `backend/src/adapters/api/routes/spine.py:309-337` / второй путь отправки К2 (`POST /management-decisions/{decision_id}/send`) не переносит `outcome`/`message`/`unknown_section_codes` и рапортует `status="queued"` при пустой очереди → отказ СОД по области превращается в «уйдёт из очереди» / **MAJOR** / перенести тот же разбор, что в `sync_release_stage` (`:247-280`), и покрыть тестом

**Что происходит.** `ManagementDecisionService.send()` вызывает `push_release_stage_calendar` (`management_decision_service.py:221-226`) — то есть новый разбор `409` **срабатывает** и здесь (`K2PushResult.outcome` заполняется). Но роут собирает `SpineSyncResult` заново и читает только `status`/`outbox_id`/`diagnostics`:

```python
result = SpineSyncResult(status="ok", k1_status=..., k2_status=..., diagnostics=[...])
if k2.outbox_id:
    result.outbox_ids.append(k2.outbox_id)
statuses = {k1.status.value, k2.status.value}
if "failed" in statuses:
    result.status = "queued"      # ← ничего в очередь не положено
```

Итог для человека: `outcome=null`, `message=null`, `unknown_section_codes=[]`, `status="queued"`. Требование §8 Г9 («`409` показывается как „раздел не найден в СОД — обновите К0-a и повторите“») на этом пути **не выполняется вообще**, а «`queued`» — ложное утверждение: `spine_outbox` не пополнялся (это же зафиксировано в документации: «Запись в `spine_outbox` не выполняется», `docs/context/API.md:1519-1521`), и повтор из очереди не спасёт. Это и есть «тихий успех» в его точном смысле: событие «СОД отказал» не доходит до человека.

Фронт на этот путь завязан: `frontend/src/hooks/useManagementDecision.ts:32` → `releaseStageApi.sendDecision` (`releaseStageApi.ts:463-466`), тело — тот же `SpineSyncResult`.

**Как исправить.** Вынести перенос исхода в один помощник и вызвать его из обоих роутов (или проставить поля прямо здесь):

```python
result.outcome, result.message = k2.outcome, k2.message
result.unknown_section_codes = list(k2.unknown_section_codes)
if result.outcome == SectionScopeOutcome.UNKNOWN_SECTIONS.value:
    result.status = "rejected"
    return JSONResponse(status_code=status.HTTP_409_CONFLICT,
                        content=result.model_dump(mode="json"))
```

и добавить роут-кейс по образцу `test_release_stage_scope_route.py:86-110` для `/management-decisions/{id}/send`.

---

### M3. `backend/src/domain/services/spine_sync_service.py:580-601` / груз К2 не содержит обязательного `status` (а также `actual_*`, `created_by_label`, `approved_at`) → приёмная сторона отвечает `422 payload_rejected` на **любой** К2, поэтому ни `section_scope`, ни разбор `409` не достижимы в бою; доки и `TASKS.md` при этом описывают отправку как состоявшуюся / **MAJOR** (корень — пакет Г6, вне этого diff; в объёме Г9 — требование честности доков и контрактного теста) / либо досылать `status` из `stage.status` (одно поле, §5.2 «обяз. да»), либо явно записать в `TASKS.md`/`API.md` зависимость «Г9 не проверяется end-to-end до Г6» и добавить тест «груз К2 проходит схему СОД»

**Что происходит.**

```python
body = {
    "payload_version": K2_SCHEMA, "project_code": ..., "external_id": ...,
    "stage": stage.stage.value, "name": stage.name,
    "planned_start_date": ..., "planned_end_date": ...,
    "milestones": ..., "goal_candidate": ..., "notified_by_owner": False,
}
# "status" здесь нет
```

Приёмная сторона (§5.2, «`status` — обяз. да»):

```python
# sod-project 231c318: external_api/serializers.py
status = serializers.CharField(max_length=20)        # required=True, default нет
notified_by_owner = serializers.BooleanField()
section_scope = serializers.ListField(..., required=False, allow_null=True, default=None)
```

и минимально достаточное тело её собственных контрактных тестов содержит `status`, `created_by_label`, `approved_at` (`external_api/tests/test_k2_release_stage_sync_api.py`, `payload()`). Значит отсутствие `status` — `422 payload_rejected`, а не «частичный приём»: §5.3 шаг 1 — «конверт не проходит схему → `422` и ноль записи».

**Почему это MAJOR, а не BLOCKER пакета.** Корень — не в этом diff: поля `status`/`actual_*`/`created_by_label`/`approved_at` — это строка §8 **Г6**, и её отсутствие в `main` (`901706b`) такое же. Но пакет Г9 (а) переименовал схему в `k2-stage-v1` с комментарием «согласовано с приёмной стороной (пакет С4)» (`spine_sync_service.py:147-153`), (б) заявил в `TASKS.md:906-970`, `CONTEXT.md` §4 п.15, `API.md:1491`, `ARCHITECTURE.md:648` что `section_scope` «уходит в СОД», и (в) нигде не сказал, что весь конверт до сих пор отвергается схемой. Приёмка «поле уходит в СОД» на этом основании недоказуема.

**Как исправить (минимум, в объёме Г9).** Добавить в груз `"status": stage.status.value` (это ровно одно поле §5.2 и оно уже есть в модели) и тест «собранный груз К2 содержит все обязательные поля §5.2» — либо, если `status` отдан пакету Г6, записать зависимость в `TASKS.md` §2/§5 и в `API.md:1491` строкой «до Г6 конверт отвергается схемой СОД (`status` обязателен), поэтому отправка области проверена только на уровне сервиса». Оставлять как есть — значит оставить в доках утверждение, которое факт не подтверждает.

---

## MINOR

### m1. `frontend/src/pages/ReleaseStagePage.tsx:179-187` / коды неизвестных разделов печатаются дважды: `message` уже заканчивается на «Неизвестные коды: ЭОМ, ПОД.», и UI добавляет «. Коды: ЭОМ, ПОД.» / **MINOR** / показывать `refusal.message` как есть (список в нём уже полный, §5.2.1), а `unknownSectionCodes` использовать только для подсветки/копирования

Фактический текст человека: «…Неизвестные коды: ЭОМ, ПОД.. Коды: ЭОМ, ПОД.» — двойная точка и двойной список (`release_stage_scope.py:181-184` + `ReleaseStagePage.tsx:182-186`).

### m2. `frontend/src/pages/ReleaseStagePage.tsx:181` (+`:295-299`) / отказ СОД выводится в **нейтральный** `notice`-алерт — тот же канал, что сообщение об успешной синхронизации («К1/К2: ok») / **MINOR** / завести отдельное состояние с тоном предупреждения, как в Г11 (`AssignmentPanel.tsx:49`, `assignmentApi.ts:85` — `value_already_set` → `warning`), и оставить `notice` только для успеха

Текст внутри честный («этап не записан»), но визуально отказ неотличим от успеха; в Г11 для этого класса исходов уже введён отдельный `warning`-тон — здесь паттерн не повторён.

### m3. `backend/src/domain/value_objects/release_stage_scope.py:78-80` / висячий комментарий: описывает текст «когда СОД отказал по области, но списка кодов не прислал», за которым **нет кода** / **MINOR** / удалить комментарий (текст уже задан `UNKNOWN_SECTIONS_MESSAGE:72-76`) или завести описанную константу, если она нужна отдельно

### m4. `backend/src/domain/value_objects/release_stage_scope.py:25-31` против `:103-106` / докстрока обещает, что пустой/пробельный код «не выбрасывается молча» («такой груз не собирается (`ValueError`)»), а фактически пустые коды отбрасываются молча, как только в списке есть хоть один валидный (`["АР", ""]` → уходит `["АР"]`); `ValueError` только когда пусты **все** / **MINOR** / либо формулировать правило как «груз не собирается, только если после `trim` в области не осталось ни одного кода» (и это же в `API.md:1481-1485`), либо действительно отказывать на любом пустом коде

Практическое следствие: у этапа с `section_codes=[""]` бэкенд отвечает `400`, а карточка фронта (`ReleaseStagePage.tsx:101`) после фильтра пробелов показывает «Все разделы проекта» — интерфейс и поведение расходятся.

### m5. `frontend/src/pages/ReleaseStagePage.tsx:120-145` / текст «Чтобы вернуть этап по всем разделам, нужно очистить область целиком» обещает действие, которого на странице нет и (по `TASKS.md:944-947`) нет вообще в продукте — формы редактирования этапа не существует / **MINOR** / заменить на факт: «Область меняется там, где этап создавался/ведётся; очистка области означает „все разделы“»

Требование «тексты не обещают того, чего нет» здесь нарушено ровно на один клик.

### m6. `backend/src/adapters/api/routes/spine.py:208` / возвращаемый тип ослаблен с `SpineSyncResult` до `Any` / **MINOR** / `-> SpineSyncResult | JSONResponse` (FastAPI корректно обрабатывает `Response` в объединении; `response_model` в декораторе уже задан, OpenAPI не страдает)

### m7. `backend/src/domain/ports/spine_port.py:69-70` / докстрока `SpinePayloadConflictError` по-прежнему «конфликт идемпотентности (тот же ключ, другое тело)», хотя после Г9 этот класс несёт и `state_conflict` по области / **MINOR** / дописать второй смысл и сослаться на §5.2.1, как это сделано в `SpineError:20-26`

### m8. `docs/context/TASKS.md:355` / «**Тесты:** +15 в `backend/tests/test_release_stage_section_scope.py`» — неверно: там 11 тест-функций, а +15 нет нигде (журнал в том же файле, `:950`, говорит правильно: 11 + 3 = 14) / **MINOR** / «+14: 11 сервисных в `test_release_stage_section_scope.py` + 3 роут-кейса в `test_release_stage_scope_route.py`»

### m9. `docs/context/API.md:1512` / строка таблицы «`409 idempotency_conflict`, `409` без конверта, `422`, `403`, `404` → как раньше» описывает **не** текущее поведение: любой `state_conflict` (в т.ч. `external_id_object_mismatch`) сейчас перехватывается как отказ по области (см. M1) / **MINOR** / после правки M1 привести строку к факту; дополнительно явно указать значение `status="rejected"` в теле `409` (`API.md:1511` перечисляет поле, но не значение)

### m10. `backend/tests/test_release_stage_section_scope.py:126-137` / тест объявлен `async`, но ни одного `await` не содержит — асинхронность здесь ничего не проверяет / **MINOR** / убрать `async`/`pytest.mark.asyncio` (он юнит-уровня, как соседний `test_classifier_ignores_other_conflicts:257`)

### m11. `backend/tests/test_release_stage_scope_route.py:113-127` / имя `test_route_200_unchanged_when_scope_sent` обещает проверку «область отправлена», а кейс поднимает заглушку с `status=OK` и область не участвует / **MINOR** / переименовать в `test_route_200_unchanged_without_refusal`

---

## INFO

- **i1. Реестр долга изоляции записан честно.** `backend/tests/test_auth_test_utils_debt.py:61` (+3), `:71` (20→21), `:96` (172→175); сумма значений `GUARD_STUB_MODULES` = 175 = `BASELINE_TEST_FUNCTIONS`, сходится с замером, и это проверяется автоматически (`test_debt_registry_is_actual:182-192`). Прогон модуля: **5 passed**. Новый модуль действительно глушит гвард (`_app:66-72`, `dependency_overrides[enforce_ownership]`), то есть долг **не спрятан**, а внесён с обоснованием (`:88-95`), как у соседних спайн-модулей. Второй новый модуль (`test_release_stage_section_scope.py`) гвард не трогает и в реестр не попал — тоже верно.
- **i2. Старые тесты не ослаблены.** В диапазоне изменён ровно один существующий тест-файл — тот самый реестр долга (`git diff --name-status`); ни одного удаления/`skip`/ослабления ассертов в чужих тестах нет.
- **i3. 14 новых тестов = 11 + 3** (подсчёт по AST: 11 `test_*` в `test_release_stage_section_scope.py`, 3 в `test_release_stage_scope_route.py`).
- **i4. Права не расширены.** `require_gip_or_admin(user)` на месте и до нового кода (`routes/spine.py:209`), новых зависимостей/скоупов не появилось, ветка `JSONResponse` идёт после проверки прав и после `stage_repo.get`; изоляция по компании не тронута — роут не даёт доступа к чужим этапам больше, чем раньше.
- **i5. Правила груза выполнены точно** (§8 Г9 дословно): `[]` → поля нет (`release_stage_scope.py:118-128`, тест `:115-123`); `None`/отсутствие → поля нет; непустой список уходит кодами без наименований, с `trim`, дедупликацией и сохранением порядка (`:99-115`, тест `:141-151`); «все коды пусты» → `ValueError` → `400` до сети (`routes/spine.py:260-261`, тест `:155-161`, проверено чтением лога: `assert k2_bundle.port.calls == []`).
- **i6. Переименование `k2-frame-v1` → `k2-stage-v1` корректно** и согласовано с приёмной стороной (`sod-project`, `external_api/serializers.py`, `VERSION_RE = ^k2-stage-v1\.`) — комментарий «прежнее `k2-frame-v1` было временным обозначением» соответствует факту: маршрута К2 в СОД до `231c318` не существовало.
- **i7. `409` отдаётся `JSONResponse`, а не `raise`** — решение верное и обоснованное (`routes/spine.py:268-280`): иначе транзакция откатилась бы вместе со строкой `spine_call_log`, и отказ СОД не оставил бы следа. `outbox_ids` при этом пуст — тело не противоречит себе (тест `:110`).
- **i8. Изоляция/архитектура соблюдены:** новый модуль — чистый stdlib в `domain/value_objects` (без fastapi/sqlalchemy/pydantic), правило «`[]` не уходит» собрано в одной функции, а не размазано по веткам сборки груза (`spine_sync_service.py:601` — одна строка).

---

## Вопросы (не утверждения)

### Q1. `details.reason="unknown_section_codes"` — согласованный признак?
`release_stage_scope.py:54-55` вводит запасной признак `reason == "unknown_section_codes"`. Приёмная сторона (`sod-project`, `231c318`) в `409` по области присылает **только** `details.unknown_section_codes`, без `reason` (а `reason` использует для `external_id_object_mismatch`). Является ли этот признак частью договорённости, или это защитная выдумка? Если выдумка — после правки M1 он остаётся безвредным, но его стоит либо согласовать в §5.2.1, либо убрать, чтобы не закреплять в тестах (`test_409_unknown_sections_by_reason_only:207-220`) несуществующий сигнал.

### Q2. Кто и когда выставит `status` в грузе К2?
Спека §8 относит `status`/`actual_*`/`created_by_label`/`approved_at` к Г6. Подтверждает ли владелец, что Г6 идёт следующим и что приёмка Г9 «поле уходит в СОД» откладывается до него (см. M3)? Если Г6 не в ближайших планах — одна строка `"status": stage.status.value` закрывает вопрос без миграций и без нового пакета.

### Q3. Есть ли у `ГИП` обязанность показывать отказ по области при передаче решения?
`POST /management-decisions/{id}/send` — второй путь К2. Ожидается ли, что отказ по области **отменяет** пометку решения `sent` (`management_decision_service.py:213-219` ставит её по одному лишь `k1`)? Сейчас решение помечается переданным, даже если К2 отвергнут; это стоит подтвердить как намеренное (§5.4/§5.5 молчат об этом сценарии).

---

## Посторонние изменения (вне диапазона, не трогал)

В рабочем дереве на момент аудита присутствуют untracked-объекты, к пакету Г9 не относящиеся: `.dsh/`, `frontend/src/lib/utils.ts`, `gip-assistant_plan_waves_M1-M5.md`. Возможно, это незакоммиченная работа другой сессии. Ничего не удалялось, не перемещалось и не восстанавливалось (`git checkout --` / `git restore` не выполнялись).

---

## Итог по направлениям задания

| Направление | Итог |
|---|---|
| 1. Правила отправки (`[]`, `null`, дедуп, порядок, пустые строки) | **выполнено**, кроме расхождения «доки vs факт» по пустым кодам (m4) |
| 2. Разбор ответов (`409` по области vs прочие `409`/`422`/`403`/`404`, «нет тихого успеха») | **не выполнено полностью**: M1 (ложный диагноз на соседнем `state_conflict`), M2 (путь передачи решения теряет исход) |
| 3. Права и изоляция | выполнено (i4) |
| 4. Фронт (нельзя случайно очистить, тексты, типы) | выполнено по сути; m1, m2, m5 — тексты/подача |
| 5. Реестр долга изоляции | записан честно, проверяется автоматически (i1) |
| 6. Тесты (14, поведение, старые не ослаблены) | выполнено; m10, m11 — мелочи; тест `:192-204` придётся переписать вместе с M1 |
| 7. Доки соответствуют факту | частично: M3 (не сказано, что конверт отвергается схемой), m8, m9 |

> **Операционное примечание (не дефект кода).** `.gitignore:89` содержит `docs/*`, поэтому новый файл отчёта в `git status` **не виден**; предыдущие отчёты `docs/audit/` попадали в репозиторий через `git add -f`. Координатору при коммите отчёта нужен `git add -f docs/audit/2026-12-15-gip-g9-section-scope.md`. Сам я ничего не добавлял и не коммитил.

**Вердикт: CHANGES REQUIRED.** Обязательны к правке: M1, M2. M3 — либо правка груза, либо явная запись зависимости в доках; m1, m5, m8, m9 — вместе с ними (одна строка каждая).
