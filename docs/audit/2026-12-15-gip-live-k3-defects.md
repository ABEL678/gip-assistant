# Аудит ветки `fix/live-k3-defects` — дефекты живого прогона К3

**Дата:** 15.12.2026 (по часам хоста — 12.12.2026)
**Репозиторий:** `gip-assistant`, рабочая копия `C:\Users\abelo\GIP-Assistant\gip-assistant`
**Ветка:** `fix/live-k3-defects`, HEAD `85c140c` (база `main` = `486e356`), 2 коммита
**Основание:** отчёт живого прогона `C:\Users\abelo\Stream Harness\reports\live_k3_e2e.md`,
записка `_analysis/gip_live_k3_defects.md`
**Скоуп ревью:** `git diff main...HEAD` — 9 файлов, +316/−8
(`backend/scripts/bootstrap_admin.py`, `backend/src/adapters/api/routes/spine.py`,
`backend/src/application/dto/spine_pull.py`, `backend/src/domain/services/spine_sync_service.py`,
`backend/src/domain/value_objects/spine.py`, `backend/tests/test_bootstrap_admin_entry_point.py`,
`backend/tests/test_k3_coverage_pull.py`, `docs/context/API.md`, `docs/context/TASKS.md`)
**Роль:** аудитор; код не изменялся, пуш не выполнялся, другие ветки не затрагивались.

---

## 1. Итоговый вердикт

**Согласен с оговорками (APPROVE WITH COMMENTS).** Блокеров нет.
Заявленные D1/D2/N1/N2 закрыты по существу и подтверждены тестами; состав «факта» для версии
сверен с СОД построчно и **совпадает** — значимое не выброшено, волатильное не осталось.
Противоположный дефект («изменение факта не меняет версию») на текущем коде невозможен, но
**тестом закрыт только частично** — см. п. 2.1 (единственная содержательная находка).
Есть три замечания к читаемости/наблюдаемости и один вопрос к распространению правки на К4/К5.

---

## 2. Проверка по фокусным направлениям

### 2.1. Состав «факта» для версии — СООТВЕТСТВУЕТ §7.1, но нет сторожа от «пере-нормализации»

**Что сделано.** `value_objects/spine.py:67-88`: `VOLATILE_PAYLOAD_KEYS = {"generated_at",
"payload_version"}`; `fact_payload()` отбрасывает ровно эти два ключа верхнего уровня;
`fact_payload_version()` = `<schema>.<sha256(canonical_json факта)[:12]>`. В
`spine_sync_service.py:1855-1857` (`_start_pull`) версия и хеш pull'а считаются от факта.

**Сверка с СОД (только чтение).** СОД формирует `fact` из 10 ключей
(`C:\Users\abelo\sod-project\waves\domain\k3_sets.py:439-450`): `schema_version`,
`release_stage_external_id`, `project_code`, `increments`, `unassigned_increments`,
`coverage_applied`, `section_scope`, `section_coverage`, `uncovered_sections`,
`out_of_scope_waves`; затем `payload_version = f'{SCHEMA_SETS}.{_digest12(fact)}'` и
`generated_at` добавляются **после** хеша (`k3_sets.py:451-453`). Эндпоинт отдаёт этот словарь
как есть, без дополнительных полей (`C:\Users\abelo\sod-project\external_api\views_k3.py:94-107`),
то есть тело ответа = факт + `payload_version` + `generated_at` — ровно те два поля, которые
ГИП отбрасывает.

Выводы по двум рискам:

* **«Выброшено значимое» — нет.** Все 10 полей факта СОД остаются в хеше ГИП: `increments`,
  `unassigned_increments`, весь блок покрытия, `project_code`, `release_stage_external_id`.
  Отбрасываются только самоописание (`payload_version`) и момент формирования снимка
  (`generated_at`) — оба не факт по §7.1.
* **«Осталось волатильное» — нет** на верхнем уровне: в ответе К3 СОД других
  пересчитываемых-на-запрос полей нет (проверено по `views_k3.py:94-107` и `k3_sets.py:401-454`).
* **Канонизация совместима:** `canonical_json` ГИП (`value_objects/spine.py:43-51`) и СОД
  (`C:\Users\abelo\sod-project\storage\domain\services\spine_sections.py:87-94`) идентичны
  (`sort_keys=True`, `separators=(",",":")`, `ensure_ascii=False`); дополнительный
  `default=_json_default` у ГИП на JSON-теле ответа не срабатывает.

**Находка (единственная содержательная).**

`backend/src/domain/value_objects/spine.py:67` · единственный сторож состава факта —
константа `VOLATILE_PAYLOAD_KEYS`; нет теста «изменение `increments[]` меняет версию» ·
**ВАЖНО (тест-гэп)** · добавить тест:

```python
# backend/tests/test_k3_coverage_pull.py
async def test_increments_change_changes_fact_version(spine_session):
    sod = SodMock(); bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(project.code)
    first = await bundle.sync.pull_k3(stage.id)
    body = k3_with_coverage(project.code)
    body["increments"][0]["status"] = "rejected"
    body["increments"][0]["status_changed_at"] = "2026-06-02T09:00:00+00:00"
    sod.bodies["/increments/"] = body
    second = await bundle.sync.pull_k3(stage.id)
    assert second.payload_version != first.payload_version
    assert second.coverage_version != first.coverage_version
```

**Что уже покрыто (важно для вердикта):** направление «изменение факта → другая версия»
тестом **есть**, но только для блока покрытия —
`backend/tests/test_k3_coverage_pull.py:402-427`
(`test_scope_change_creates_new_coverage_version`: `second.coverage_version !=
first.coverage_version`, новая строка `stage_progress`). Плюс на уровне комплектов
`backend/tests/test_stage_progress_pull.py:100-132`
(`test_k3_new_version_keeps_history_and_latest_wins`: смена статуса `INC-1` → `accepted=1`,
новая строка). Поэтому «вечного duplicate и потери обновлений» в текущем коде нет:
`increments[]` и блок покрытия остаются внутри хешируемого объекта. Риск — **регрессионный**:
если состав `VOLATILE_PAYLOAD_KEYS` расширят (или появится нормализатор тела), все нынешние
тесты останутся зелёными, а обновления начнут теряться. Тест из находки закрывает ровно это.

### 2.2. Противоположный дефект (изменение фактов теряется) — не подтверждён

Разбор см. в п. 2.1: версия считается от объекта, в котором `increments[]` присутствуют,
`coverage_version` берётся из той же версии (`spine_sync_service.py:966`), поэтому смена состава
комплектов меняет и версию снимка покрытия, и версию фактов комплектов (у них отдельный
расчёт — `spine_sync_service.py:922-926`, не затронут). Проверено прогоном: тесты
`test_k3_new_version_keeps_history_and_latest_wins`,
`test_k3_incremental_response_does_not_duplicate_unchanged`,
`test_scope_change_creates_new_coverage_version` — зелёные.

---

## 3. Остальные дефекты ветки — по существу согласен

* **D2** (`spine_sync_service.py:1840-1857`, `value_objects/spine.py:64-88`): версия и
  `payload_hash` — от факта; `coverage_version = start.payload_version`
  (`spine_sync_service.py:966`), `payload_hash = start.payload_hash` (`:987`). Тест
  `test_new_generated_at_does_not_create_new_snapshot`
  (`backend/tests/test_k3_coverage_pull.py:325-370`) проверяет независимо посчитанную
  величину `<schema>.<sha256(canonical_json(тело без generated_at))[:12]>`. Формула проверки
  согласована с §7.1 контракта (стр. 733: `payload_hash = sha256(canonical_json факта)`).
  Ожидание СОД `k3-sets-v1.3480ef78bdcf` из живого прогона соответствует этой же формуле.
* **D1** (`backend/scripts/bootstrap_admin.py:235-241`): guard добавлен; провал бутстрапа
  по-прежнему громкий (`raise ValueError` — `:119-136`, `parser.error` — `:227-231`), тихого
  `exit 0` больше нет. Тест `test_bootstrap_admin_entry_point.py:56-84` запускает **дочерний
  процесс** документированной командой и проверяет и stdout (`role=GIP`), и строку в БД.
* **N1** (`spine_sync_service.py:1005-1007`): `skipped` только при «не применено ни фактов,
  ни покрытия» — соответствует §5.8 (снимок покрытия — применённый факт).
* **N2** (`dto/spine_pull.py:139-144`, `routes/spine.py:487-489`,
  `spine_sync_service.py:1031`): аддитивное `coverage_stored: bool | None`, у К4/К5 —
  `None` через `getattr`; обратная совместимость ответа сохранена.
* **Доки** `docs/context/API.md:1659-1674`, `:1713-1722` и `docs/context/TASKS.md:1084-1135`
  описывают поведение точно (сверено с кодом и с прогоном); цифры прогона в TASKS.md
  воспроизвелись (см. п. 5).

---

## 4. Предложения (не блокируют)

1. `backend/src/domain/services/spine_sync_service.py:987-988` · `payload_hash` считается от
   факта, а в `raw` кладётся тело целиком, включая `generated_at`, — сохранённый `raw` больше
   не пересчитывается в собственный `payload_hash` · **предложение** · либо `raw=fact_payload(
   start.body)`, либо абзац в docstring о том, что `payload_hash` описывает факт, а `raw` —
   исходный пакет (контракт §7.1 это допускает, но при ручной сверке хеша «в лоб» это ловушка).
2. `backend/src/domain/services/spine_sync_service.py:1053` · `digest = start.payload_hash or
   payload_digest(fact_payload(start.body))` — `payload_hash` выставляется всегда в
   `_start_pull:1857`, а все ранние выходы уже вернули `rejected`, поэтому вторая половина
   выражения недостижима · **предложение** · оставить `digest = start.payload_hash` (или
   `assert start.payload_hash is not None`), чтобы не заводить второй путь канонизации.
3. `backend/src/domain/services/spine_sync_service.py:2079-2081` · `body_digest()` — публичный
   хелпер, хеширующий тело **целиком**; использований в `backend/src` и `backend/tests` нет,
   но это ровно тот путь, который дал D2 · **предложение** · удалить или переименовать в
   `raw_body_digest` с явным предупреждением в docstring (правка вне diff, но рядом).
4. `backend/src/domain/services/spine_sync_service.py:966` · версия снимка покрытия = версия
   всего факта К3, поэтому любая смена статуса комплекта добавляет ещё одну строку покрытия
   с неизменным содержимым (append-only рост `stage_progress`) · **предложение** · либо
   принять осознанно (сейчас версия совпадает с объявленной версией СОД — это плюс), либо
   хешировать только `{внешний id этапа + блок покрытия}`; во втором случае версия ГИП
   перестанет совпадать с `payload_version` СОД — компромисс зафиксировать в API.md.
   Рекомендую **оставить как есть** и дописать одну строку о росте строк.
5. `backend/tests/test_k3_coverage_pull.py:78-83` (`k3_with_coverage` → `k3_body`) · в фикстурах
   К3 в теле **нет** `payload_version`, хотя в живом ответе СОД оно есть; значит отбрасывание
   `payload_version` в `fact_payload` тестом не проверяется, и «независимость» ожидаемой
   величины в `test_new_generated_at_does_not_create_new_snapshot:361-370` верна только для
   части `generated_at` · **предложение** · добавить `body["payload_version"] =
   "k3-sets-v1.deadbeef0001"` в фикстуру (ожидаемая величина от этого не изменится, а
   регрессия «`payload_version` попал в хеш» станет видимой).
6. `backend/tests/test_bootstrap_admin_entry_point.py:56-84` · тест пишет в **рабочую**
   dev-базу через дочерний процесс и завязан на текст вывода (`role=GIP`) · **предложение**
   (принято осознанно, прецедент — `test_bootstrap_admin_end_to_end.py`): оставить, но
   добавить в docstring требование доступной БД, чтобы падение в окружении без PostgreSQL не
   читалось как регрессия D1.

---

## 5. Прогон (фактические цифры и объяснение расхождения с ожиданием)

Команды из корня репозитория, `.venv\Scripts\activate`:

* `pytest backend/tests/ -q` → **1842 passed, 8 failed** (149.87 s, exit 1).
* `ruff check backend/` → **23 errors** (совпадает с базой); по 7 затронутым файлам —
  `All checks passed!`.

**Почему не «1847 passed / 0 failed».** Две независимые причины, обе проверены:

1. **База не пустая.** В dev-базе остались строки живого прогона 12.12.2026 (в отчёте §8 они
   оставлены намеренно): `SELECT count(*) FROM spine_call_log` = **8**,
   `FROM stage_progress` = **5** (проверено read-only запросом через `AsyncSessionLocal`).
   Все 8 падений — сравнения по всей таблице, а не по своим строкам:
   `test_spine_client.py:93` `assert 9 == 1`; `:165` и `:184` `assert 10 == 3`;
   `:198` `assert OK == TIMEOUT` (проверка идёт другой сессией и видит **чужую** committed-строку
   журнала как «последнюю»); `test_spine_artifacts.py:34` `assert 10 == 1`;
   `test_stage_progress_pull.py:78` и `:227` `assert 4 == 1`. Ни один из этих тестов не
   касается изменённых файлов, и сама ветка лишних строк не создаёт. То есть это
   пред-существующая проблема изоляции тестов на «грязной» базе, а не регрессия ветки;
   TASKS.md:1127-1135 описывает её верно.
2. **+3 новых теста.** Ветка добавляет `test_new_generated_at_does_not_create_new_snapshot`,
   `test_coverage_without_increments_logged_as_applied`,
   `test_bootstrap_admin_entry_point` → всего собрано 1850 тестов (1847 базовых + 3).
   На чистой базе ожидание для этой ветки — **1850 passed / 0 failed**; «1847 / 0» — цифра
   базы `main`, и на текущей непустой dev-базе она недостижима ни на `main`, ни на ветке.

Уборка строк не выполнялась (нет разрешения владельца, и правило «чужие данные не удалять»);
рекомендация остаётся прежней — изолировать тесты по `request_id`/этапу либо согласовать
уборку 8+5 строк.

Рабочее дерево: HEAD `85c140c`, `main` = `486e356` (совпадает с заданием). В дереве есть
посторонние **untracked** файлы (`.dsh/`, `frontend/src/lib/utils.ts`,
`gip-assistant_plan_waves_M1-M5.md`) — не мои, не трогал; ветка `fix/test-data-independence`
не затрагивалась; `git checkout --` / `git restore` не выполнялись.

---

## 6. Вопросы

1. **`_start_pull` общий для К3/К4/К5** (`spine_sync_service.py:1754-1857`), поэтому правка D2
   молча перевела на «версию факта» и К4/К5. У К4 в теле есть **вложенное** поле
   `forecast.generated_at` (`backend/tests/spine_test_utils.py:480-483`), которое
   `fact_payload` не отбрасывает (он работает по верхнему уровню). Если СОД будет
   перештамповывать момент расчёта прогноза на каждый запрос, дубли снимков К4 останутся —
   а API.md:1674 утверждает, что расчёт «используется для снимков К3/К4/К5» без этой
   оговорки. Сейчас проверить нечем: pull-эндпоинтов К4/К5 в СОД ещё нет (поиск по
   `waves/`, `storage/`, `external_api/`, `sod_core/` не нашёл `k4-speed`/`k5-presentations`).
   **Как проверить:** при реализации К4 в СОД — либо версия факта К4 у СОД тоже без вложенного
   `generated_at`, либо расширить нормализацию. Пока предлагаю дописать в API.md, что гарантия
   доказана на К3.
2. `docstring` `fact_payload` (`value_objects/spine.py:70-72`) называет `payload_version`
   «самоописанием, которое в свой хеш не входит». Это верно для К3; для потенциальных будущих
   схем, где `payload_version` объявлен независимо от содержимого (например версия протокола
   К5 — `spine_sync_service.py:1157-1169`), отбрасывание может скрыть смену версии схемы.
   Вопрос-наблюдение, не дефект: сейчас схемы валидируются отдельно (`_start_pull:1817-1822`).

---

## 7. Что сделано хорошо

* Дефект D2 закрыт **в причине**, а не в симптоме: версия и хеш описывают один и тот же факт,
  «версия на пакет» не подменена доверием к `payload_version` конверта — приёмник считает сам
  (правильное решение: дефектный источник не может склеить разные факты под одной версией).
* Комментарии в коде фиксируют **почему** (D2/N1), а не только **что**; состав факта сверен с
  кодом СОД и это указано.
* Тест D2 считает ожидаемую величину независимо от кода сервиса — не тавтология.
* N2 сделан аддитивно (`coverage_stored: bool | None`), ответы К4/К5 не изменились.
* Числа прогона в TASKS.md честные: 1842/8 воспроизвелись точно, причина падений названа
  верно, лечение не выдано за сделанное.

---

**Вердикт:** блокеров нет; одно ВАЖНО (тест-сторож «изменение `increments[]` меняет версию» —
`backend/src/domain/value_objects/spine.py:67` / `backend/tests/test_k3_coverage_pull.py`);
остальное — предложения и два вопроса. Код не изменялся.
