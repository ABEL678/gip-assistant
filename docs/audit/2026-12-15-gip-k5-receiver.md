# К5: приёмник готов к `k5-presentations-v1` (пустой ответ ≠ успех)

**Дата:** 2026-12-15
**Ветка:** `feat/k5-receiver-ready` (от `main` @ `2ee48a7`)
**Пакет:** К5, приёмник pull (ГИП-Ассистент)
**Предшественник:** тот же дефект для К4 — `docs/audit/2026-12-15-k4-speed.md`
(коммиты `aab775e`, `2ee48a7`).

## 1. Что было (факты по коду до правки)

К5 **был реализован**, но без обработки полноты конверта:

| Место | Состояние до правки |
|---|---|
| `PULL_SCHEMAS` / `PULL_PATHS` | `k5-presentations-v1`, `/projects/{project_code}/presentations/` — есть |
| `parse_k5` | читал только `presentations[]`; имя ключа зашито; маркеры (`not_implemented`, `approximation`, `basis`) не читались |
| `pull_k5` | пустой `presentations[]` → `status="duplicate"` (ноль принято, ноль дублей) → выглядело как «всё уже принято» |
| снимок | факты шли в `presentation_outcomes`; строки полноты в `stage_progress` не было, `data_state`/`completeness` не заполнялись |
| UI `PresentationOutcomesPanel` | при пустом списке — «Предъявлений пока нет — обновите К5 из СОД»: причина неотличима от «СОД ещё не реализовал К5» |

Дефект класса «молча пустая панель»: пустота не несла ни состояния, ни причины.

## 2. Что сделано

**Домен (`value_objects/spine_pull.py`)**
- состояния полноты К5 — тот же словарь, что у К4 (`complete|partial|empty|not_implemented`);
  `K5_PULL_STATUS_BY_STATE` (`empty`/`not_implemented` → `not_ready`, `partial` → `partial`);
- `K5Completeness` — второе имя `K4Completeness` (поля/поведение общие, дублирования нет);
- `K5PullResult.completeness` — причина доезжает до вызывающего.

**Разбор (`domain/services/spine_pull_validation.py`)**
- `_read_k4_markers` → `_read_pull_markers`: чтение маркеров общее для К4/К5
  (плоско, `true`, строкой, вложенно в `meta`/`markers`/`data_state`/`completeness`,
  а также `status`/`state = not_implemented`);
- `K5_CONTAINER_KEYS` + `_k5_rows`: имя контейнера перечня **не зашито** — сначала
  известные имена (`presentations`, `protocols`, `presentation_outcomes`, `items`,
  `results`, `data`), затем любой список объектов со строкой предъявления
  (`external_id`/`outcome`), одиночный объект = перечень из одной строки;
  незнакомое имя даёт диагностику, а не отказ;
- `k5_completeness(...)`: «пусто» — нет предъявлений, «не реализовано» — маркер
  `not_implemented`, «частично» — `not_implemented`/`approximation` при наличии
  фактов, иначе «полно»; `basis` сохраняется и в полном конверте;
- `parse_k5_snapshot(...)` → `K5Snapshot(presentations, diagnostics, completeness)`;
  `parse_k5(...)` оставлен обёрткой (совместимость прежних вызовов).

**Сервис (`domain/services/spine_sync_service.py`, `pull_k5`)**
- полнота читается до записи; `status` = `ok`/`duplicate` только у полного факта,
  иначе `partial`/`not_ready`; причина дублируется в `diagnostics`;
- в `stage_progress` пишется строка **состояния** на этап
  (`contract=K5`, `external_id=stage_external_id`) с `data_state`/`completeness`
  (`add_if_absent` по версии факта — холостой повтор строк не плодит);
- журнал вызова: `skipped`, когда факта нет (как у К4), иначе `ok`;
- правила версий К5 по-прежнему считаются по протоколам (`presentation_outcomes`),
  строка состояния фактом не является — комментарий в `_version_rejection` уточнён.

**UI (`frontend/src/…`)**
- `SpinePullStatus` расширен `partial`/`not_ready`; `PullDataState`/`PullCompleteness`
  как имена К5 при общей форме полей; `pullNotice` называет состояние первым;
- `PresentationOutcomesPanel`: заголовок и причина пустой панели по состоянию
  (`not_implemented` → «СОД сообщает, что К5 ещё не реализован», `empty` → «данных
  о предъявлениях пока нет», нет снимка → «снимок К5 ещё не получен»), плюс блок
  оговорок (`not_implemented`, `missing`, `approximation`, `basis`) и при непустом списке;
- `ReleaseStagePage` передаёт в панель `latestK5.data_state/completeness`.

## 3. Схема К5 не выдумана

Контракт перечень полей К5 не enumerated (ред. 2.7 не ратифицирована). Поэтому:
разбор терпим к имени контейнера и форме маркера, обязательными остаются только
те поля строки протокола, которые уже используются фактами (`external_id`, `outcome`) —
неизвестный `outcome` по-прежнему отказ (чужая правда о факте), неизвестная
`severity` — `minor` + диагностика.

## 4. Тесты (`backend/tests/test_k5_no_silent_empty.py`, 7 тестов)

| Требование | Тест |
|---|---|
| (а) пустой конверт → явное состояние с причиной, не `ok` | `test_k5_empty_envelope_is_not_ok` (status `not_ready`, `data_state=empty`, причина в снимке), `…_stays_not_ready_on_repeat` |
| (б) маркеры сохранены и видны | `test_k5_not_implemented_marker_is_stored_and_visible` (`not_implemented`/`approximation`/`basis` в JSONB-снимке), `test_k5_partial_envelope_with_data_is_partial` |
| (в) полный конверт работает | `test_k5_full_envelope_still_ok` (`ok`, `accepted=1`, `complete`, факты записаны) |
| (г) 501 | `test_k5_http_501_is_unavailable_and_writes_nothing` (`SpineUnavailableError`, ни фактов, ни снимка) |
| терпимость конверта | `test_parse_k5_reads_unknown_container_and_marker_forms` (`protocols`, незнакомое имя списка, отсутствие перечня, вложенный маркер, `status=not_implemented`) |

## 5. Прогоны

- `pytest backend/tests/ -q` → **1997 passed** (база 1990 + 7 новых), 3 warnings, 166 s.
- `ruff check backend/` → **23** (совпадает с базой; в затронутых файлах замечаний нет).
- `tsc --noEmit` → exit 0; `npm run build` → `✓ built`, exit 0 (после `npm ci`:
  `node_modules` в `frontend/` был пуст).
- Миграций нет: колонки `data_state`/`completeness` в `stage_progress` введены правкой К4.

## 6. Границы

- Код СОД и `docs/SPINE_CONTRACTS_K1_K5.md` не менялись; схема К5 не расширялась.
- Прочие untracked файлы в рабочем дереве (`.dsh/`, `frontend/src/lib/utils.ts`,
  `gip-assistant_plan_waves_M1-M5.md`) не мои и не трогались; `main` не менялся,
  пуш не выполнялся.
- Фронт-проверка `oxlint` не запускалась (не входила в требования задачи).

---

# 7. Независимая проверка (аудит ветки `feat/k5-receiver-ready`)

**Аудитор:** code-reviewer (subagent), 2026-12-15
**Диапазон:** `main` @ `2ee48a7` … `3c3aea3` (`eec598e` — код+тесты, `3c3aea3` — отчёт).
**Примечание о файле:** разделы 1–6 написаны исполнителем; этот файл — единственный
отчёт по пакету, поэтому независимая проверка добавлена разделом 7, а не перезаписью
(содержимое исполнителя сохранено дословно). Код в ходе аудита не менялся.

## 7.1. Вердикт

**CHANGES REQUIRED.** Дефект класса «молча пустая панель» для К5 закрыт по существу:
статусы `not_ready`/`partial`, причина в `diagnostics` и в снимке `stage_progress`,
объяснение в UI, `501` штатно, К4 не сломан. Но заявленная терпимость к форме
конверта доведена только до парсера: **сервис по-прежнему зашит на имя
`presentations`**, и на переименованном контейнере факты пишутся испорченными
(см. B1) — то есть пункт записки «схема не выдумана» верен частично.

## 7.2. Блокирующие (обязательно к правке)

**B1. `backend/src/domain/services/spine_sync_service.py:1266-1270` — сырые строки ищутся только под ключом `presentations` / 阻断 / исправить:**
`raw_by_id = {str(item.get("external_id")): item for item in start.body.get("presentations") or [] ...}`.
Парсер (`_k5_rows`) читает перечень под любым именем, а сервис — только под
`presentations`. Если СОД пришлёт перечень как `protocols` или под незнакомым
именем (ровно сценарий, ради которого сделан терпимый разбор), то для каждой
строки `raw_protocol = {}` и далее:
- `remarks=list(raw_protocol.get("remarks") or [])` → в `presentation_outcomes`
  **замечания СОД сохраняются пустыми**, при этом Task/Decision материализуются
  из `presentation.remarks` (`map_remarks`) → факт в БД расходится с материализацией;
- `payload_version = message_payload_version(schema, {})` и `payload_hash` —
  одинаковые для всех протоколов, поэтому изменённый протокол под тем же
  `external_id` даст тот же хеш и будет молча принят за дубль (обновление теряется);
- `raw={}` → в факте нет исходника.

Исправление: положить сырые строки в снимок разбора (`K5Snapshot.rows`) или
вернуть из `_k5_rows` пару «строки + ключ» наружу и строить `raw_by_id` из них:
`for item in snapshot_k5.rows`. Обязательно сервисный тест с контейнером
`protocols` (сейчас есть только тест парсера).

## 7.3. Важные

**I1. `backend/src/domain/services/spine_pull_validation.py:756-775` (`_k5_rows`) — конверт-обёртка `data`/`items` с объектом внутри отклоняется целиком / 重要 / исправить:**
Проверка «известный ключ → `dict` = одна строка» стоит раньше эвристики, поэтому
`{"data": {"presentations": [...]}}` даёт `rows=[{"presentations": [...]}]` и отказ
`presentations[0].external_id` → `pull_k5` возвращает `rejected` и не пишет ничего,
хотя данные в конверте есть. Предложение: одиночный объект считать строкой только
при наличии `external_id`/`outcome`; иначе искать перечень в значениях объекта
(в т.ч. в `data`/`payload`), а при неудаче — пустой снимок с диагностикой, а не
`PullValidationError`. Тест: `{"data": {"presentations": [...]}}` → 1 предъявление.

**I2. `backend/src/domain/services/spine_pull_validation.py:706-760` — слишком общие имена контейнеров / 重要 / исправить:**
`K5_CONTAINER_KEYS` включает `items` и `results`. Конверт с `items: [...]`
(элементы состава, а не исходы предъявлений) будет прочитан как перечень
предъявлений и даст отказ по отсутствующему `outcome`. Сузить известные имена до
`presentations`/`protocols`/`presentation_outcomes` и оставить эвристику по
`external_id`+`outcome`.

**I3. `frontend/src/components/PresentationOutcomesPanel.tsx:129-165` — причина не видна, когда строки есть, а снимок говорит `empty` / 重要 / исправить:**
`CompletenessNotes` показывает `reason` только для `state === "partial"`. Если СОД
на текущий pull вернул пустой конверт, а в БД остались ранее принятые факты,
панель показывает список и **не сообщает**, что свежий ответ пуст (расхождение
«снимок `empty` + непустой список»). Добавить: если `state !== "complete"`,
показывать `completeness.reason` независимо от наличия строк.

## 7.4. Рекомендации

**S1. `backend/src/domain/services/spine_pull_validation.py:969-979`** — обёртка `parse_k5` в продакшене не вызывается (только docstring упоминает её); она молча отбрасывает `completeness`, поэтому будущий вызов вернёт «пустой успех». Удалить или пометить deprecated явно.
**S2. `spine_pull_validation.py:769-772`** — `_k5_rows` возвращает `value`, хотя проверка шла по отфильтрованному `rows`: смешанный список (dict+str) после «успешного» распознавания даст отказ «ожидался объект». Возвращать `rows`.
**S3. `backend/src/domain/value_objects/spine_pull.py:246-331`** — `K5Completeness = K4Completeness`, `K5_STATE_* = K4_STATE_*`, `K5_PULL_STATUS_BY_STATE = dict(K4_...)` — алиасы без собственного типа. Приемлемо (нет дублирования), но стоит зафиксировать в docstring запрет расширять K4-форму без К5, иначе следующий шаг по К4 незаметно изменит словарь К5.

## 7.5. Вопросы (не утверждения)

**Q1.** Полнота К5 считается по наличию строк: конверт с одной строкой — уже `complete`. Контракт не даёт `total`/`expected_count`, поэтому «СОД отдал 1 из 10 протоколов без маркера» неотличим от полного. Проверить: согласовать с ред. 2.7 поле объёма перечня (или маркер `basis`). Сейчас риск маскируется тем, что СОД обязан ставить `approximation`, — это допущение, а не контракт.
**Q2.** `backend/src/adapters/db/repositories/stage_progress_repo.py:21-26` — ключ идемпотентности `(contract, source, external_id, payload_version)` **без `release_stage_id`** (пре-существующее, не этой правкой). У К4 это уже так, у К5 теперь тоже: два этапа с одинаковым `stage_external_id` в разных релизах «склеятся» — второй снимок не запишется. Уточнить у владельца модели, допустимо ли (вне scope правки, но теперь затрагивает и К5).

## 7.6. Что проверено (факты прогонов, 2026-12-15)

| Проверка | Команда | Результат |
|---|---|---|
| Тесты | `.venv\Scripts\python.exe -m pytest backend/tests/ -q` | **1997 passed**, 3 warnings, 190.70 s (база 1990 + 7) — требование ≥1997 выполнено |
| Линт | `.venv\Scripts\python.exe -m ruff check backend/` | **23** — совпадает с базой, регрессий нет |
| Типы | `npx tsc --noEmit` (frontend) | exit 0 |
| Сборка | `npm run build` (frontend) | `✓ built in 3.34s`, exit 0 |
| Миграции | `alembic heads` / `current` / `check` (из `backend/`) | одна голова `e2f3a4b5c6d7`; `current` = она; `check`: «No new upgrade operations detected» — дрейфа нет |
| Обратимость | `backend/alembic/versions/e2f3a4b5c6d7_k4_data_state_in_stage_progress.py:31-45` | `downgrade` снимает `data_state` и `completeness`; новых ревизий в диапазоне нет |

Дополнительно по коду (без изменения файлов):
- **К4 не сломан:** `_read_k4_markers` → `_read_pull_markers` — переименование с тем же
  телом, `parse_k4` и `pull_k4` не тронуты, статусы/снимок К4 прежние; K4-тесты в общем
  прогоне зелёные.
- **К5-строки не подменяют К4 в представлении:** `release_stage_view_service.py:254-270`
  группирует снимки по `(contract, external_id)`, `BurnupChart.tsx:44` фильтрует `K4`,
  `ReleaseStagePage.tsx:261/286` фильтруют по контракту — коллизий нет.
- **`spine_contract` содержит `K5`** с первой миграции (`97e9e6e85214:39`), вставка
  снимка К5 валидна на уровне БД; `data_state` — `String(20)`, `not_implemented` (15) влезает.
- **Честность статусов (фокус 2):** `duplicate` больше не выдаётся за пустоту —
  статус считается по `completeness`, а не по счётчикам; `501` → `SpineUnavailableError`
  до записи (тест зелёный); пустой повтор остаётся `not_ready` (тест зелёный).
- **Схема не выдумана (фокус 1):** обязательны только `external_id`/`outcome`;
  `K5_CONTAINER_KEYS` — расширяемый список, незнакомое имя даёт диагностику, а не отказ;
  маркеры читаются в терпимых формах. Оговорка — B1: терпимость парсера не доведена до
  записи факта.
- **Границы:** код СОД, контракт и миграции не менялись; чужие untracked
  (`.dsh/`, `frontend/src/lib/utils.ts`, `gip-assistant_plan_waves_M1-M5.md`) не тронуты;
  база не пересоздавалась; `main` = `2ee48a7`; пуш не выполнялся.
