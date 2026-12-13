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
