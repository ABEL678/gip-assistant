# Аудит ветки `feat/validator-agent` (агент-валидатор: статус `changed_silently`)

**Репозиторий:** `C:\Users\abelo\GIP-Assistant\gip-assistant`
**База:** `main` = `604bcc8` (`604bcc88dd3f02f313f411ba7ba14e2f3ef82ed0`)
**Ветка:** `feat/validator-agent`, 3 коммита: `3cb25ca`, `1d651f4`, `1aecc17`
**Записка исполнителя:** `C:\Users\abelo\Stream Harness\_analysis\gip_validator_agent.md`
**Аудитор:** code-reviewer
**Дата отчёта:** 15.12.2026
**Режим:** только чтение; код не менялся, база не пересоздавалась, `main` не тронут, push не выполнялся.

Состав ветки (`git diff --stat 604bcc8..1aecc17`): 13 файлов, **+688 / −9**.
Новое: `backend/src/domain/services/verdict_staleness.py` (117 строк),
`backend/alembic/versions/a7c1e9d4b2f8_add_changed_silently_status.py`,
`backend/tests/test_verdict_staleness.py` (305 строк).
Правки: `premise_service.py` (+76), `enums.py` (+3), `services/__init__.py` (+8),
`adapters/api/dependencies.py` (+3/−1), 3 файла frontend, 4 файла документации.

---

## 1. Проверка утверждения «ядро валидатора уже существовало»

**Вердикт: утверждение ПОДТВЕРЖДАЕТСЯ полностью. Подмены работы переименованием/косметикой нет.**

| Проверка (команда) | Результат |
|---|---|
| `git ls-tree -r 604bcc8 \| grep valid` | На `main` есть `domain/ports/goal_validator.py`, `domain/services/rule_based_goal_validator.py`, `application/dto/validation_result.py`, `tests/test_rule_based_goal_validator.py` |
| `git diff --stat 604bcc8..1aecc17 -- .../rule_based_goal_validator.py backend/tests/test_rule_based_goal_validator.py` | **пусто** — ветка валидатор не трогала вообще |
| `git show 604bcc8:.../test_rule_based_goal_validator.py \| count "def test"` | **13** тестов на `main` — совпадает с заявленным «13 тестов» |
| `git grep RuleBasedGoalValidator 604bcc8 -- backend` | 6 файлов, включая `dependencies.py` (DI) и `test_goals_routes.py` (эндпоинт покрыт) |
| `git show 604bcc8:backend/src/adapters/api/routes/goals.py \| grep validate` | `POST /goals/{goal_id}/validate` — строка **204** на `main` (эндпоинт уже был) |
| `git show 604bcc8:docs/context/TASKS.md` | 6.8a–6.8d отмечены ✅ (`:845-848`) с хешами коммитов; строка `:840` «⏳ Агент-валидатор — часть Вехи 1» действительно **устаревшая** |
| Правила в `rule_based_goal_validator.py` (`main`) | Rule 1–9 на месте (правила 1–5 в теле `validate()`, Step 7 — ProjectStandard, Step 8 — Result, Step 9 — achieved→Premise, Rule 6 — итог) |

Ветка добавляет **другую** вещь: правило «что делать с **ранее выданным** вердиктом, когда
доказательство изменилось» (`verdict_staleness.py`) + пятое значение enum. Это не дубль
валидатора (валидатор отвечает «достаточно ли данных *сейчас*» по запросу `POST .../validate`).
Записка §1.2 и §3.4 дают честную картину; расхождений с фактами в этой части не найдено.

---

## 2. Прогоны (выполнены аудитором)

| Проверка | Результат | Ожидание |
|---|---|---|
| `pytest backend/tests/ -q` | **2017 passed**, 3 warnings, 192.77 s | ≥2017 ✅ |
| `pytest backend/tests/test_verdict_staleness.py -q` | **17 passed** (15 функций, одна параметризована 3×) | заявлено 17 ✅ |
| `ruff check backend/` | **Found 23 errors** | база 23, дельта 0 ✅ |
| `npx tsc --noEmit` (в `frontend/`) | exit 0 | ✅ |
| `npm run build` | `✓ built in 2.72s` (предупреждение про chunk >500 kB — предсуществующее) | ✅ |
| `alembic heads` | **одна голова:** `a7c1e9d4b2f8 (head)` | ✅ |
| `alembic check` | `FAILED: Target database is not up to date` (exit 1) | см. §5 |

Про `alembic check`: падение вызвано **не расхождением моделей**, а тем, что миграция не
накатана на dev-базу (исполнитель это указал, база по условию задачи не пересоздаётся).
Проверить отсутствие autogenerate-дрейфа на текущей базе этим вызовом невозможно — это
ограничение окружения, а не дефект ветки. Дрейф по enum-полю `goals.verification_status`
исключён: модель использует `Enum(..., name="verification_status", create_type=False)`,
значение добавлено только в Python-enum + `ALTER TYPE`.

Незакоммиченных изменений в ветке нет; untracked в рабочем дереве (`.dsh/`,
`frontend/src/lib/utils.ts`, `gip-assistant_plan_waves_M1-M5.md`) — **не мои, не тронуты**.

---

## 3. Находки

Формат: `<файл>:<строка>` / проблема / серьёзность / как исправить.

### MAJOR

**M-1. `backend/src/domain/services/verdict_staleness.py:65-79` (+ `premise_service.py:122-156`)**
/ **`confirmed` всё ещё залипает при добавлении поля без владельца.** Правило считает
доказательством только поля с `owner` (`evidence_fields`), а валидатор правилом 2
(`rule_based_goal_validator.py:80-86`) объявляет `no_data` при **любом** поле `data` без
владельца. Значит: цель `confirmed` → в вводную через `PATCH /api/premises/{id}`
(`PremiseUpdate.data: dict[str, Any]`, полная замена словаря) добавляется новое поле **без**
`owner` → `changed_data_fields` возвращает `{'note'}`, пересечение с `evidence_fields` пусто →
`verdict_after_evidence_change` = `None` → вердикт остаётся `confirmed`, а повторный
`POST /goals/{id}/validate` дал бы `no_data`. Воспроизведено на чистой функции:

```
changed: {'note'}
verdict for CONFIRMED goal: None       ← ожидалось changed_silently/requires_check
```

Это ровно тот класс дефекта, который ветка объявляет закрытым (DOMAIN.md §4.4.1,
«изменено молча ≠ принято»; «нет данных ≠ не соответствует»).
/ **MAJOR** /
Исправить: расширить набор «полей-доказательств» до **всех** полей `data`, которые
просматривает валидатор, а не только владельческих — в `evidence_fields()` добавлять
`name` при наличии ключа в `data` (owner-less поле тоже основание вердикта: оно даёт
`no_data`), либо отдельно обрабатывать «появилось/исчезло поле без owner» как изменение
основания. Переинвалидация здесь безопаснее залипания. Тест: цель `confirmed`, две вводные
с владельцами, затем `update(..., data={... , "note": "уточнение"})` → вердикт обязан
перестать быть `confirmed`.

**M-2. `backend/src/domain/services/verdict_staleness.py:104-106`**
/ **Второе изменение доказательства стирает сигнал «изменено молча».** Из
`CHANGED_SILENTLY` правило уводит вердикт в `REQUIRES_CHECK`. По DOMAIN.md §4.4.1
`changed_silently` — это «сигнал к остановке и выяснению»; после второго изменения
доказательства ГИП видит «требуется проверка» и теряет признак, что смежник менял молча.
Тест `test_verdict_staleness.py:test_changed_silently_is_idempotent` назван и
задокументирован («Повторное изменение не «повышает» и не «понижает» статус»), но
**утверждает обратное** — статус как раз меняется (`CHANGED_SILENTLY → REQUIRES_CHECK`).
/ **MAJOR (логика) + MINOR (тест)** /
Исправить: сделать `CHANGED_SILENTLY` «липким» (`current is CHANGED_SILENTLY → return None`
или `CHANGED_SILENTLY`), пока ГИП не снял флаг; тест переименовать в
`test_changed_silently_survives_further_change` и привести docstring в соответствие с
утверждением. Решение о том, кто снимает `changed_silently` (валидатор/ГИП) — за владельцем.

### MINOR

**m-1. `backend/src/domain/services/verdict_staleness.py:102-106`**
/ **`not_confirmed` (доказательство обратного) молча повышается до `requires_check`.**
Для цели с зафиксированным противоречием любая правка поля-доказательства снимает
«не соответствует» и заменяет на «требуется проверка». Формально это следует правилу
«нет данных ≠ не соответствует», но обратный переход не оговорён ни в DOMAIN.md §4.4.1,
ни в API.md, и записанное противоречие теряется без следа (в отличие от `changed_silently`,
где сигнал виден человеку). Покрыто тестом `test_not_confirmed_evidence_changed_becomes_requires_check`
— то есть поведение осознанное.
/ **MINOR (требует решения владельца, см. вопросы)** /
Исправить (вариант): для `NOT_CONFIRMED` тоже отдавать `CHANGED_SILENTLY` (доказательство
изменилось без уведомления — буквальное чтение §4.4.1) либо добавить явную строку в
API.md/DOMAIN.md «`not_confirmed` при изменении доказательства переходит в `requires_check`»
с обоснованием. Сейчас такого текста нет ни в одном документе.

**m-2. `backend/src/adapters/api/dependencies.py:739-743`**
/ **`get_premise_service` теперь зависит от `GoalRepoDep` — необязательный параметр
`goal_repo` в сервисе (backward compatible) остаётся «тихим» переключателем: если
кто-то в будущем создаст `PremiseService(repo=...)` по образцу тестов
(`test_service_without_goal_repo_keeps_old_behaviour`), залипание вернётся молча, без
ошибки.** Тесты `test_premises_routes.py` переопределяют `PremiseServiceDep`, поэтому
через них этот путь не проверяется.
/ **MINOR** /
Исправить: добавить в `test_premises_routes.py` один интеграционный кейс на **реальный**
`get_premise_service` (или `Depends`-граф), asserting, что `goal_repo` передан; либо
сделать `goal_repo` обязательным, а «режим без целей» вынести в явный отдельный класс/флаг.

**m-3. `backend/src/domain/services/premise_service.py:139`**
/ **`list_by_project` на каждую правку вводной + `save` в цикле** — при массовой правке
вводных проекта это N+1 (полная выборка целей проекта на каждый `PATCH`). Функционально
верно, но на проекте с сотнями целей и пакетной правке даст заметную деградацию.
/ **MINOR (производительность)** /
Исправить: вынести поиск целей в репозиторий —
`list_by_premise_id(premise_id)` (запрос по `premise_ids`) вместо полной выборки проекта;
сохранение собирать в один `save_many`/flush.

**m-4. `backend/alembic/versions/a7c1e9d4b2f8_add_changed_silently_status.py:31-38`**
/ **Миграция аддитивна и идемпотентна, но необратима: `downgrade()` — no-op.**
Требование «обратима» не выполнено буквально (PostgreSQL действительно не умеет удалять
значение enum; в репозитории есть прецедент — `de7ac71d9ae0` с `pass` в downgrade, но там
это артефакт autogenerate). Данные с `changed_silently` при откате останутся в БД и старый
код упадёт на `LookupError` при чтении.
/ **MINOR** /
Исправить: либо добавить в `downgrade()` явный `UPDATE goals SET verification_status =
'requires_check' WHERE verification_status = 'changed_silently'` перед no-op (снимает
риск падения старого кода), либо в теле миграции зафиксировать это предупреждение и
сослаться на него в `DATABASE.md` (сейчас предупреждение есть только в docstring, в
DATABASE.md — «откат no-op» без указания на последствия для данных).

### SUGGESTION

**s-1. `frontend/src/components/ProtocolSummaryPanel.tsx:15-27`**
/ Карты `VERIFICATION_LABELS` / `VERIFICATION_BADGE` типизированы как `Record<string, …>`,
поэтому `tsc` не поймал отсутствие нового статуса: при `changed_silently` в протоколе
3 прогонов подпись отрендерится как `undefined` (пустая). В `GoalCard.tsx:22-38` и
`GoalForm.tsx:28-33` карты — `Record<VerificationStatus, …>` и дополнены, здесь — нет.
/ **SUGGESTION** /
Исправить: заменить тип на `Record<VerificationStatus, string>` и добавить
`changed_silently: "Изменено молча"` / `"destructive"`; заодно уберёт дублирование трёх
одинаковых карт (вынести в общий модуль, например `frontend/src/lib/verificationStatus.ts`).

**s-2. `docs/context/API.md:890-906, 1010-1020`**
/ Документация точна по существу, но в двух местах после добавленных блоков остались
двойные пустые строки перед `---` (ломает единый вид файла).
/ **SUGGESTION** /
Убрать лишние пустые строки.

**s-3. `_analysis/gip_validator_agent.md:139-144` (записка исполнителя, вне репозитория)**
/ Формулировка «ветка `requires_check` … достижима только когда появится признак
уведомления» **противоречит коду** и собственным документам исполнителя (`API.md`:
«любой другой статус → `requires_check`»; `TASKS.md` §5: то же). Подробный разбор — §4.
/ **SUGGESTION** /
Переписать п. 3.4.2 записки: «`requires_check` достижим уже сейчас для любого
не-`confirmed` вердикта; недостижимо корректное **различение** „уведомил/не уведомил“
(`notified`), поэтому `changed_silently` выдаётся только для `confirmed`».

---

## 4. Отдельный раздел: достижимость `requires_check` (мёртвый ли код)

**Вывод: `requires_check` — НЕ мёртвый код, ветка достижима уже сейчас. Заявление
исполнителя о недостижимости ошибочно; «мёртвого кода» MAJOR по этому основанию НЕТ.**

Доказательства:

1. Код (`verdict_staleness.py:104-106`): `if current is CONFIRMED → CHANGED_SILENTLY;
   return REQUIRES_CHECK`. То есть `REQUIRES_CHECK` возвращается для **любого** другого
   текущего статуса (`no_data`, `requires_check`, `not_confirmed`, `changed_silently`).
2. Тест это фиксирует явно:
   `test_not_confirmed_evidence_changed_becomes_requires_check` параметризован по
   `[NO_DATA, REQUIRES_CHECK, NOT_CONFIRMED]` и проходит (17 passed локально) — три
   достижимых входа, не один.
3. Сквозной путь в потоке: `PATCH/DELETE /api/premises/{id}` → `PremiseService.update/delete`
   → `_sync_dependent_goals` (`premise_service.py:122-156`) → правило. Признак `notified`
   для этого не нужен: неподтверждённая цель с изменённым доказательством получает
   `requires_check` **сегодня**.
4. Собственная документация ветки описывает именно это: `docs/context/API.md`
   («любой другой статус → `requires_check`»), `docs/context/TASKS.md` §5 (та же строка).

Что действительно отсутствует (и это не «мёртвый код», а **неполнота признака**):
`Premise` не имеет флага `notified`, поэтому правило не может отличить «смежник уведомил»
от «смежник изменил молча» — и в модели DOMAIN.md §4.4.1 (где `changed_silently` = «есть
изменение, но смежник **не** уведомил», ср. `DOMAIN.md:327` про `Revision` и `notified`)
`changed_silently` выдаётся только для ранее `confirmed`. Это осознанное упрощение,
зафиксированное в документации, а не недостижимая ветка.

**Связь с M-1:** настоящая проблема достижимости — обратная: не «статус недостижим»,
а «`confirmed` может остаться при фактически `no_data`» (см. M-1) и «второе изменение
стирает `changed_silently`» (M-2).

Что стоит сделать (проверка достижимости как регресс-тест): добавить сквозной
сервисный тест `NO_DATA → update(evidence) → REQUIRES_CHECK` и `NOT_CONFIRMED → update →
REQUIRES_CHECK` на уровне `PremiseService` (сейчас сервисные тесты покрывают только
`CONFIRMED`, `delete` и «без goal_repo»).

---

## 5. Enum, миграция, видимость человеку

| Пункт | Проверка | Итог |
|---|---|---|
| Enum аддитивен | `enums.py:436-441`, добавлено только `CHANGED_SILENTLY = "changed_silently"`; остальные значения не тронуты | ✅ аддитивно |
| Миграция аддитивна | `ALTER TYPE verification_status ADD VALUE IF NOT EXISTS 'changed_silently'` в `autocommit_block()` | ✅ (PostgreSQL требует autocommit — учтено корректно) |
| Одна голова | `alembic heads` → `a7c1e9d4b2f8 (head)`, `down_revision = e2f3a4b5c6d7` | ✅ цепочка линейна |
| Обратимость | `downgrade()` — no-op | ⚠️ см. m-4 |
| Видимость в API | `GoalRead.verification_status: VerificationStatus` (`application/dto/goal.py:73`) → значение попадает в `GET /api/goals`; запись идёт через `GoalRepository.save()` в транзакции запроса (коммит — `get_db_session`) | ✅ видно в API |
| Видимость в UI | `GoalCard.tsx:29` — метка «Изменено молча» + бейдж `destructive`; `goalApi.ts:78-83` — union расширен | ✅ видно на карточке |
| Пробел в UI | `ProtocolSummaryPanel.tsx:15-27` без нового статуса | ⚠️ см. s-1 |

Итого: пункт 4 задания выполнен — `changed_silently` виден человеку (API + карточка цели),
а не только записан в БД; миграция аддитивна, одна голова; «обратимость» — только
документально (m-4).

---

## 6. Покрытие путей изменения доказательств

Проверено `git grep` по `backend/src`: вводные пишутся **только** через `PremiseService`
(единственная инстанциация в `dependencies.py:743`; репозиторий вводных в других сервисах
используется только на чтение: `access.py`, `goal_service.py`, `decision_service.py`,
`backlog_item_service.py`, `project_standard_service.py`, `similarity_matrix_service.py`).
`verification_status` пишется только двумя местами: валидатор (`rule_based_goal_validator.py:216`)
и новое правило (`premise_service.py:154`).

- `POST /premises` (создание) — целей с этой вводной ещё нет, пересмотр не нужен ✅
- `PATCH /premises/{id}` — единственный путь правки, покрыт ✅
- `DELETE /premises/{id}` — вызов **до** удаления, `changed_fields = set(premise.data)` ✅
- Массовых/bulk-эндпоинтов вводных нет (`routes/premises.py` — только create/patch/delete/upload/read) ✅
- Импорт вводных из внешних систем (спайн K5) в API записи вводных не использует ✅
- Остаточный риск — см. M-1 (поля без owner) и m-2 (`goal_repo` необязателен) ⚠️
- Вне области аудита (одной строкой): DOMAIN.md §4.4.1 объявляет `verification_status` и у
  `Action`, но у `Action` в коде такого поля нет — предсуществующий разрыв документации,
  к этой ветке не относится.

**Чистота правила:** `verdict_after_evidence_change` (`verdict_staleness.py:82-106`) —
детерминированная, без БД/ORM/Pydantic/сети, аргументы не мутируются, исходы
взаимоисключающие (`None` | `CHANGED_SILENTLY` | `REQUIRES_CHECK`), противоречивый исход
невозможен: решение принимается только по непустому пересечению `changed ∩ evidence`.
Требование «чистое, без БД внутри» выполнено; вся работа с БД — в
`PremiseService._sync_dependent_goals`, как и задумано.

**Сценарий «залипание снято» (подтверждён):** цель `G` (2 вводные с `owner`, есть
ProjectStandard и Result) → `POST /goals/G/validate` → `confirmed` → `PATCH
/premises/P` меняет `value`/`owner` поля-доказательства → `PremiseService.update`
пишет `changed_silently` через `GoalRepository.save` → `GET /api/goals/G` и карточка
показывают «Изменено молча», бейдж `destructive`. Покрыто тестами
`test_update_changes_verdict_of_dependent_goal`, `test_removing_owner_counts_as_evidence_change`.
**Кроме пути M-1** (добавление поля без владельца) — там залипание остаётся.

---

## 7. Сводные оценки по направлениям задания

| Направление (из ТЗ аудита) | Оценка |
|---|---|
| 1. Утверждение «уже было» (validator существовал, не косметика) | **APPROVE** — подтверждено диффом и кодом `main` |
| 2. Правило `verdict_after_evidence_change`: чистота, покрытие ветвей, непротиворечивость | **APPROVE** (чистое, 3 исхода взаимоисключающие) / **MAJOR** M-1 по полноте набора доказательств |
| 3. Залипание `confirmed` снято | **CHANGES REQUIRED (MAJOR M-1)** — остаётся путь «поле без owner»; **MAJOR M-2** — сигнал `changed_silently` стирается вторым изменением |
| 4. Enum + миграция + видимость в API/UI | **APPROVE** с m-4 (обратимость) и s-1 (ProtocolSummaryPanel) |
| 5. Достижимость `requires_check` / мёртвый код | **APPROVE** — ветка достижима, мёртвого кода нет; заявление исполнителя о недостижимости ошибочно (s-3) |

### ВЕРДИКТ: **CHANGES REQUIRED**

Блокеров нет. Ветка решает реальную и верно диагностированную проблему; правило написано
чистой функцией, enum/миграция/DI/UI/docs сделаны аккуратно, все прогоны в норме
(2017 passed, ruff 23 = база, tsc 0, build OK, одна голова Alembic).
Перед приёмкой требуется устранить **M-1** (остаточное залипание `confirmed` при добавлении
поля без владельца — это тот же дефект, который ветка закрывает) и **M-2** (второе изменение
доказательства стирает `changed_silently`; тест назван «idempotent», но утверждает обратное).
m-1 (переход `not_confirmed → requires_check`) — на решение владельца, требуется одна строка
в DOMAIN.md/API.md.

---

## 8. Вопросы (не утверждения)

1. **M-1:** считать ли поле `data` без `owner` основанием вердикта для целей пересмотра?
   По валидатору (правило 2) — да (`no_data`), поэтому правило устаревания обязано
   реагировать на его появление. Подтверждение владельца закрывает вопрос.
2. **m-1:** переход `not_confirmed → requires_check` при изменении доказательства —
   намеренное поведение? Если да, зафиксировать строкой в DOMAIN.md §4.4.1, иначе
   противоречие «есть доказательство обратного» теряется молча.
3. **M-2:** кто и каким действием снимает `changed_silently` (валидатор по запросу ГИПа,
   отдельный эндпоинт «выяснено»)? Ответ определяет, делать ли статус «липким».

---

**Подпись:** code-reviewer
