"""Реестр долга: тестовые модули, глушащие `enforce_ownership` (гейт R3.1).

`backend/tests/auth_test_utils.py` ставит
`app.dependency_overrides[enforce_ownership] = lambda: None`, то есть
роут-тесты, собранные через `apply_auth_overrides`, проверяют бизнес-логику
при **отключённой** проверке владельца. Это осознанный долг: переписать все
такие тесты — отдельная работа. Проблема долга в том, что он невидим: по
цифрам «тестов много и все зелёные» нельзя понять, что часть из них ничего
не говорит об изоляции. Особенно до R3.1, когда изоляция переедет с
`projects.owner_user_id` на членство в проекте и любая непокрытая проверка
снова станет дырой доступа.

Здесь долг превращён в измеримую метрику с порогом:

* **`GUARD_STUB_MODULES`** — зафиксированный реестр: модуль → сколько
  тест-функций он держит при заглушённом гварде (baseline);
* новый модуль-заглушка или рост числа тестов под заглушкой → падение
  (`test_no_new_stub_modules`, `test_stub_test_functions_within_baseline`);
* уменьшение долга не проходит молча — реестр обязан быть актуальным
  (`test_debt_registry_is_actual`), иначе цифры в отчётах врут;
* источник долга фиксируется отдельно (`test_auth_utils_still_stubs_guard`):
  если заглушку уберут, метрика не должна тихо обнулиться.

Метрика считает **тест-функции** (`def test_*` в модуле), а не собранные
кейсы: параметризация размножает кейсы, но долг растёт модулями и тестами,
написанными «вслепую». Скан — по AST, без импорта тестовых модулей (импорт
запускал бы побочные эффекты и тянул БД).
"""

import ast
import re
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
AUTH_UTILS_MODULE = "auth_test_utils.py"

# Признак заглушки в модуле: импорт общего хелпера или подмена guard'а.
# Префикс модуля в скобках — любой (`deps.`, `access.`, без префикса):
# сужение до `deps.` пропускало `dependency_overrides[access.enforce_ownership]`.
# Формы скана: (1) `from …auth_test_utils import apply_auth_overrides`;
# (2) любой вызов хелпера через атрибут (алиас модуля, короткое имя модуля и
# полное имя без `as`); (3) строка подмены
# `dependency_overrides[<префикс>.]enforce_ownership`; (4) `.update({...})` и
# `.update(enforce_ownership=...)` на словаре подмен. Непокрытые формы
# (заранее собранный словарь подмен, передача хелпера параметром) перечислены
# в докстринге `_stubs_guard` и в отчёте
# `docs/audit/2026-12-15-gip-isolation-batch6.md` как известное ограничение.
_GUARD_OVERRIDE = re.compile(
    r"dependency_overrides\s*\[\s*[\w.]*enforce_ownership\s*\]"
)
_AUTH_HELPER = "apply_auth_overrides"
_AUTH_HELPER_MODULE = "auth_test_utils"
#: Имя guard-зависимости, которую подменяют заглушки (гейт изоляции R3.1).
_GUARD_NAME = "enforce_ownership"
#: Имя словаря подмен FastAPI; по нему распознаются `.update(...)`-формы.
_OVERRIDES_MAP = "dependency_overrides"

# Зафиксированный реестр долга (baseline 10.12.2026, ветка refactor/roles-model).
# Значение — число тест-функций модуля, которые выполняются с заглушённым
# `enforce_ownership`. Менять только осознанно: рост — новая слепая зона,
# снижение — долг закрыт, и об этом надо сказать в отчёте.
GUARD_STUB_MODULES = {}

#: 2026-07-05, пилот долга №1 (ветка fix/gip-isolation-pilot), шаги 1–3:
#: `test_projects_routes.py` (4), `test_premises_routes.py` (15) и
#: `test_goals_routes.py` (18) переведены на живой `enforce_ownership` —
#: 21 → 18 модулей, 178 → 141 тест-функция. Модули больше не строят
#: приложение с заглушённым гвардом: подменяются только актор, сессия и
#: репозитории, которые гвард читает, а отказ изоляции проверяется парными
#: кейсами (участник → 200 / чужой → 404 с телом `NOT_FOUND_DETAIL`) плюс
#: мета-тестом «гвард не заглушён». Доказательство — мутации M1–M3 в записке
#: пилота (`_analysis/gip_debt1_pilot.md`): тесты падают при снятой защите.
#: 05.07.2026 (долг №1, остаток, ветка fix/gip-isolation-debt), шаг 1:
#: `test_cross_project_refs.py` (8) выбыл из реестра — 7 из 8 кейсов сервисные
#: (приложение не строится, заглушка гварда к ним не относилась), восьмой
#: переведён на живой гвард без заявки на изоляцию. 18 → 17 модулей,
#: 141 → 133 тест-функции.
#: 05.07.2026 (долг №1, шаг 2): `test_storage_error_type_importable` —
#: проверка типа исключения порта: приложение не строится, гвард к ней не
#: относится; вынесена в `test_storage_port_contract.py` (вне реестра).
#: `test_document_versions_routes.py` 8 → 7 тест-функций, 17 модулей,
#: 133 → 132.
#: 2026-07-06 (долг №1, ветка `feat/spine-address-ownership`, вариант A смены
#: адресации): реестр **закрыт** — 3 модуля / 27 тест-функций → 0 / 0.
#: `test_spine_pull_routes.py` (6), `test_spine_k0_routes.py` (15) и
#: `test_spine_routes.py` (6) переведены на живой `enforce_ownership`:
#: подменяются только актор, сессия и репозитории, которые гвард читает;
#: добавлены парные кейсы («свой код/этап → 200», «чужой → 404 с телом
#: `NOT_FOUND_DETAIL`») и мета-тест «гвард не заглушён».
#: Причина выбывания — не косметика: pull-маршруты К3/К4/К5 и К0-a получили
#: код проекта **в путь** (`/api/spine/projects/{project_code}/pull/…`), поэтому
#: гвард научился разрешать владельца по `project_code` (ветка
#: `access._project_by_code`), а не оставался инертным. К1/К2 адресацию не
#: меняли (`stage_id` в пути был и раньше) — там снята только заглушка.
#: Доказательство — мутации M1 (резолв владельца по коду снят) и M3 (чужой
#: `project_code`/`stage_id` подменён на свой) в записке
#: `_analysis/gip_spine_addressing_impl.md`: негативы падают, позитивы зелены.
BASELINE_MODULES = 0
#: R2.x добавил `test_admin_passes_all_spine_mutations` в `test_spine_routes.py`
#: (156 → 157): модуль глушит `enforce_ownership` своей `_app`, но кейс
#: проверяет именно отсутствие 403 по роли — то есть заглушка гварда не влияет
#: на измерение. Рост реестра — следствие нового кейса, а не нового долга.
#: 12.12.2026: `test_spine_k0_routes.py` (15) — роут-тесты исходов применения
#: К0 (HTTP-коды, тело, отсутствие UUID); изоляцию они не измеряют, гвард
#: заглушён так же, как в уже учтённых `test_spine_pull_routes.py`/
#: `test_spine_routes.py`, поэтому модуль в реестре, а не вне его.
#: 13.12.2026: `test_stages_pp_pd_rd.py` (16) — стадии ПП/ПД/РД (перечень,
#: legacy `P` от СОД, терпимое чтение неизвестной стадии). Роут-кейсы поднимают
#: роутер этапов на подменённом репозитории, поэтому `enforce_ownership`
#: заглушён; изоляцию они не измеряют — долг тот же, что у соседних модулей.
#: 14.12.2026 (правка по вердикту аудита Г12, S-8): долг **закрыт** — роут-кейсы
#: переведены на живой `enforce_ownership` (образец `test_rfis_isolation.py`),
#: подменяются только актор и репозитории; `test_stages_pp_pd_rd.py` из реестра
#: убран (21 → 20 модулей, 188 → 172 тест-функции).
#: 15.12.2026 (пакет Г9): `test_release_stage_scope_route.py` (3) — роут-кейсы
#: отказа СОД по области этапа (`409` с `outcome`/`message`/
#: `unknown_section_codes` и прежний маппинг остальных кодов). Модуль поднимает
#: роутер спайна на подменённом репозитории этапа, поэтому `enforce_ownership`
#: заглушён; изоляцию владельца кейсы не измеряют — форма ответа и текст для
#: человека. Сервисные правила области (что уходит в груз) живут в
#: `test_release_stage_section_scope.py` — без роутера и без заглушки гварда,
#: поэтому в реестр не попадают (20 → 21 модуль, 172 → 175 тест-функций).
#: 15.12.2026 (правка по вердикту аудита Г9, M2): +3 кейса того же модуля —
#: второй путь отправки К2 (`POST /management-decisions/{id}/send`) переносит
#: исход отказа и не рапортует ложное «в очереди». Гвард заглушён так же, как
#: в остальных кейсах модуля (изоляция не измеряется), поэтому 175 → 178
#: тест-функций, модулей по-прежнему 21.
#: 05.07.2026 (пилот долга №1, шаги 1–3): `test_projects_routes.py` (4),
#: `test_premises_routes.py` (15) и `test_goals_routes.py` (18) вышли из
#: реестра — 178 → 141 тест-функция, 21 → 18 модулей. Гвард в них живой,
#: изоляция проверяется парными кейсами; доказательство — мутации M1–M3
#: (записка `_analysis/gip_debt1_pilot.md`).
#: 05.07.2026 (долг №1, шаг 3, три кейса-ловушки). Цифры не изменились
#: (17 модулей / 132 тест-функции), изменилось **качество** трёх кейсов:
#: `test_k0_sections_without_membership_404` стал парным параметризованным
#: `test_k0_sections_isolation_by_body_membership` (участник 200 / чужой 404 с
#: телом `NOT_FOUND_DETAIL` — прежний проверял только код 404 из кода роута);
#: `test_pull_k4_non_gip_403` стал `test_pull_k4_access_refusal_source`
#: (роль 403 / нет членства 404 / участник 200 — прежний утверждал лишь 403
#: ролевого гейта); `test_create_project_writes_gip_membership_for_owner`
#: дополнен парными кейсами через живой гвард. Доказательство — мутации M1/M2
#: в записке `_analysis/gip_debt1_traps.md`.
#: Строки двух spine-модулей ниже остаются в реестре осознанно: изоляция К0-a
#: и pull К4/К5 решается по **телу** запроса (гвард тела не читает), заглушка
#: гварда там инертна, и конвертировать модули ради метрики смысла нет —
#: изоляцию этих путей проверяют парные кейсы выше плюс
#: `test_membership_isolation.py`.
#: 05.07.2026 (долг №1, батч 2, ветка fix/gip-isolation-batch2): из реестра
#: выбыл `test_decision_links_routes.py` (6) — модуль переведён на живой гвард:
#: подменяются только актор, сессия и репозитории, которые читает гвард,
#: добавлены парные кейсы «участник / чужой 404 с `NOT_FOUND_DETAIL`» на ветки
#: `project_id`, `link_id`, `decision_id` и мета-тест «гвард не заглушён».
#: 17 модулей / 132 тест-функции → 16 / 126. Доказательство — мутации M1
#: (`ensure_access` → `return`) и M2 (404 гварда → 200) в записке
#: `_analysis/gip_debt1_batch2.md`.
#: 05.07.2026 (долг №1, батч 2, шаг 2): из реестра выбыл
#: `test_decision_norms_routes.py` (5) — модуль переведён на живой гвард с
#: парными кейсами на ветки `decision_id` и `norm_id` (участник → 204/200,
#: чужой → 404 с `NOT_FOUND_DETAIL`) и мета-тестом «гвард не заглушён».
#: 16 / 126 → 15 / 121. Доказательство — те же мутации M1/M2.
#: 05.07.2026 (долг №1, батч 2, шаг 3): из реестра выбыл `test_route_200.py`
#: (1) — он был **не про изоляцию**: кейс проверял доступность роута
#: (валидный токен → 200) при заглушённом гварде, то есть изоляцию не
#: измерял вовсе. Модуль переклассифицирован и переведён: гвард живой, тот же
#: список из 20 роутеров проходит парно (участник → 200, без членства → 404 с
#: `NOT_FOUND_DETAIL`), два маршрута без владельца в пути (`document_types`,
#: `projects`) зафиксированы явным перечнем `FAIL_OPEN` — гвард для них
#: fail-open по устройству, и это не ослабляет 18 остальных проверок.
#: 15 / 121 → 14 / 120.
#: 05.07.2026 (долг №1, батч 3, ветка fix/gip-isolation-batch3): из реестра
#: выбыл `test_norms_routes.py` (6) — модуль переведён на живой гвард:
#: подменяются только актор, сессия и репозитории, которые читает гвард,
#: добавлены парные кейсы «участник / чужой 404 с `NOT_FOUND_DETAIL`» на ветки
#: `project_id` и `norm_id` и мета-тест «гвард не заглушён».
#: 14 модулей / 120 тест-функций → 13 / 114 (батч 2 уже в `main`, поэтому
#: исходная точка — его реестр, а не 17 / 132 из ветки батча 3). Доказательство
#: — мутации M1 (`ensure_access` → `return`) и M2 (404 гварда → 200) в записке
#: `_analysis/gip_debt1_batch3.md`.
#: 05.07.2026 (долг №1, батч 3, шаг 2): из реестра выбыл
#: `test_results_routes.py` (7) — модуль переведён на живой гвард с парными
#: кейсами на ветки `project_id` и `result_id` (участник → 200/201/204, чужой
#: → 404 с `NOT_FOUND_DETAIL`) и мета-тестом «гвард не заглушён».
#: 13 / 114 → 12 / 107.
#: 05.07.2026 (долг №1, батч 3, шаг 3): из реестра выбыл
#: `test_revisions_routes.py` (10) — модуль переведён на живой гвард с парными
#: кейсами на ветки `document_id`, `revision_id` (включая `/changes` и
#: `/stop-flags`) и `change_id` (участник → 200/201, чужой → 404 с
#: `NOT_FOUND_DETAIL`) и мета-тестом «гвард не заглушён». 12 / 107 → 11 / 97.
#: 05.07.2026 (долг №1, батч 4, ветка fix/gip-isolation-batch4), шаг 1: из
#: реестра выбыл `test_actions_routes.py` (7) — модуль переведён на живой
#: гвард с парными кейсами на ветки `project_id` (список/создание),
#: `task_id` (действия задачи) и `action_id` (чтение/правка/удаление)
#: (участник → 200/201/204, чужой → 404 с `NOT_FOUND_DETAIL`) и мета-тестом
#: «гвард не заглушён». 11 / 97 → 10 / 90. Доказательство — мутации M1
#: (`ensure_access` → `return`) и M2 (404 гварда → 200) в записке
#: `_analysis/gip_debt1_batch4.md`.
#: 05.07.2026 (долг №1, батч 4, шаг 2): из реестра выбыл
#: `test_agents_routes.py` (10) — модуль переведён на живой гвард: периметр
#: агента задаётся query-параметром `project_id`, пары «участник → 200 /
#: чужой → 404 с `NOT_FOUND_DETAIL`» стоят на `POST /rfi/run`,
#: `GET /rfi/overdue` и `GET /rfi/log?project_id=…`; журнал без `project_id`
#: (глобальное чтение) закрыт ролью отдельным кейсом. 10 / 90 → 9 / 80.
#: 05.07.2026 (долг №1, батч 4, шаг 3): из реестра выбыл
#: `test_project_standards_routes.py` (7) — модуль переведён на живой гвард с
#: парными кейсами на ветки `premise_id` (список/создание стандарта вводной) и
#: `standard_id` (чтение/правка/удаление; гвард идёт по цепочке стандарт →
#: вводная → проект) (участник → 200/201/204, чужой → 404 с
#: `NOT_FOUND_DETAIL`) и мета-тестом «гвард не заглушён». 9 / 80 → 8 / 73.
#: 12.12.2026 (долг №1, батч 5, ветка fix/gip-isolation-batch5), шаг 1: из
#: реестра выбыл `test_document_versions_routes.py` (7) — модуль переведён на
#: живой гвард с парными кейсами на ветки `document_id` (загрузка версии) и
#: `version_id` (чтение и скачивание; гвард идёт по цепочке версия → документ
#: → проект) (участник → 200/201, чужой → 404 с `NOT_FOUND_DETAIL`) и
#: мета-тестом «гвард не заглушён». 8 / 73 → 7 / 66. Доказательство — мутации
#: M1 (`ensure_access` → `return`) и M2 (404 гварда → 200) в записке
#: `_analysis/gip_debt1_batch5.md`.
#: 12.12.2026 (долг №1, батч 5, шаг 2): из реестра выбыл
#: `test_release_stage_read_routes.py` (5) — модуль переведён на живой гвард на
#: четырёх ветках: `stage_id` (обзор этапа), query-параметр
#: `release_stage_id` (решения этапа), `decision_id` (карточка решения) и
#: `item_id` (привязка RFI к элементу бэклога) — участник → 200, чужой → 404 с
#: `NOT_FOUND_DETAIL`, плюс мета-тест «гвард не заглушён». 7 / 66 → 6 / 61.
#: 12.12.2026 (долг №1, батч 5, шаг 3): из реестра выбыл
#: `test_release_stage_scope_route.py` (6) — модуль переведён на живой гвард:
#: подменяются только актор, сессия и репозитории, которые он читает, а
#: фейк репозитория этапа отдаёт доменную сущность (`project_id` читает гвард).
#: Пары стоят на обеих ветках: `stage_id` (`POST /release-stages/{id}/sync`) и
#: `decision_id` (`POST /management-decisions/{id}/send`) — участник → 200,
#: чужой → 404 с `NOT_FOUND_DETAIL`, плюс мета-тест «гвард не заглушён».
#: 6 / 61 → 5 / 55. Доказательство — мутации M1/M2 в записке
#: `_analysis/gip_debt1_batch5.md`.
#: Строки spine-модулей ниже остаются в реестре осознанно (изоляция по телу
#: запроса — отдельное решение владельца).
#: 12.12.2026 (долг №1, батч 6, ветка fix/gip-isolation-batch6), шаг 1: из
#: реестра выбыл `test_decisions_routes.py` (9) — модуль переведён на живой
#: гвард: подменяются только актор, сессия и репозитории, которые он читает,
#: пары стоят на ветках `project_id` (список/создание/предложения) и
#: `decision_id` (чтение/правка/удаление) — участник → 200/201/204, чужой →
#: 404 с `NOT_FOUND_DETAIL`, плюс мета-тест «гвард не заглушён».
#: 5 / 55 → 4 / 46. Доказательство — мутации M1 (`ensure_access` → `return`)
#: и M2 (404 гварда → 200) в записке `_analysis/gip_debt1_batch6.md`.
#: Сторожевой кейс детектора (`test_detector_finds_known_stub_modules`) в этом
#: же шаге перенесён с `test_decisions_routes.py` на модули, которые остаются в
#: реестре (spine-тройка). Живых модулей с `apply_auth_overrides` в реестре
#: больше нет, поэтому import-ветка скана держится сторожем на синтетическом
#: источнике — иначе она сломалась бы молча.
#: 12.12.2026 (долг №1, батч 6, шаг 2): из реестра выбыл `test_rfis_routes.py`
#: (19) — модуль переведён на живой гвард: подменяются только актор, сессия и
#: `task_repo` (RFI — это `Task` с `is_rfi=true`), пары стоят на ветках
#: `project_id` (список/создание) и `rfi_id` (чтение/правка/эскалация/удаление)
#: — участник → 200/201/204, чужой → 404 с `NOT_FOUND_DETAIL`, плюс мета-тест
#: «гвард не заглушён». 4 / 46 → 3 / 27. Доказательство — мутации M1/M2/M3 в
#: записке `_analysis/gip_debt1_batch6.md`.
BASELINE_TEST_FUNCTIONS = 0


def _test_functions(tree: ast.AST) -> int:
    """Число тест-функций модуля (`def test_*`, включая методы классов)."""
    return sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    )


def _helper_module_aliases(tree: ast.AST) -> set[str]:
    """Локальные имена модуля `auth_test_utils` (`import … as u`).

    Оставлено для диагностики и как исторический якорь: с 16.12.2026 ветка
    вызова хелпера не сверяется по `aliases` (см. `_stubs_guard`), потому что
    `import …auth_test_utils` **без** `as` связывает полное имя, а не
    короткое, и сверка по `aliases` такую форму пропускала.
    """
    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.rsplit(".", 1)[-1] == _AUTH_HELPER_MODULE:
                    aliases.add(alias.asname or _AUTH_HELPER_MODULE)
    return aliases


def _mentions_guard_name(node: ast.AST) -> bool:
    """В поддереве есть ссылка на `enforce_ownership` (`Name` или `Attribute`)."""
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id == _GUARD_NAME:
            return True
        if isinstance(sub, ast.Attribute) and sub.attr == _GUARD_NAME:
            return True
    return False


def _is_overrides_map(node: ast.AST) -> bool:
    """Выражение читается как словарь подмен `dependency_overrides`."""
    if isinstance(node, ast.Attribute):
        return node.attr == _OVERRIDES_MAP or _is_overrides_map(node.value)
    if isinstance(node, ast.Name):
        # Локальная копия словаря (`overrides = app.dependency_overrides`):
        # имя обязано само говорить, что это карта подмен, иначе получилось бы
        # ложное срабатывание на любом `.update({...})` в модуле.
        return "override" in node.id.lower()
    return False


def _stubs_guard_by_update(tree: ast.AST) -> bool:
    """Подмена через `.update({...})`-формы (слепая зона (б) аудита батча 6).

    Ищется вызов `update(...)` **на словаре подмен** (`dependency_overrides`
    или переменная с `overrides` в имени), в аргументах которого есть
    `enforce_ownership` (ключ словаря) или одноимённый kwargs. Условие
    узкое намеренно: `.update({...})` с чужим ключом — обычная подмена другой
    зависимости, ложных срабатываний на переведённых модулях быть не должно.
    """
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "update"):
            continue
        if not _is_overrides_map(func.value):
            continue
        if any(_mentions_guard_name(arg) for arg in node.args):
            return True
        if any(keyword.arg == _GUARD_NAME for keyword in node.keywords):
            return True
    return False


def _stubs_guard(source: str, tree: ast.AST) -> bool:
    """Модуль подменяет `enforce_ownership` заглушкой?

    Четыре распознаваемые формы:

    1. `from …auth_test_utils import apply_auth_overrides` (и вызов по имени);
    2. любой вызов хелпера через атрибут — `helpers.apply_auth_overrides(...)`
       (алиас модуля), `auth_test_utils.apply_auth_overrides(...)` и
       `backend.tests.auth_test_utils.apply_auth_overrides(...)` (импорт **без**
       `as` + полное имя — слепая зона (а) аудита батча 6: сверка по `aliases`
       её пропускала, потому что без `as` связывается полное имя);
    3. строка подмены `dependency_overrides[<любой префикс>.]enforce_ownership`;
    4. `.update({<…>enforce_ownership…})` / `.update(enforce_ownership=…)` на
       словаре подмен — `_stubs_guard_by_update` (слепая зона (б)).

    Известные ограничения (скан — эвристика по исходнику, а не анализ потока
    данных; реестр долга — вторая линия):

    * подмена через **заранее собранный словарь**
      (`patch = {enforce_ownership: …}; app.dependency_overrides.update(patch)`) —
      ключа в аргументах вызова нет, а поиск «любой `.update` рядом с
      `enforce_ownership`» дал бы ложные срабатывания на посторонних словарях;
    * `dependency_overrides` передан в чужую функцию параметром и подменён
      внутри неё; хелпер передан параметром (`def f(helper): helper(app)`);
    * `dependency_overrides |= {enforce_ownership: …}` (расширенное
      присваивание) — не покрыто, практически не встречается.

    Условная подмена под `if os.getenv(...)` покрыта: форма (3) ищется по
    строке, а не по контексту вызова, поэтому `if`-обёртка не мешает.
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(
            alias.name == _AUTH_HELPER for alias in node.names
        ):
            return True
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == _AUTH_HELPER:
            return True
    if _stubs_guard_by_update(tree):
        return True
    return bool(_GUARD_OVERRIDE.search(source))


def _guard_stub_modules() -> dict[str, int]:
    """Модули backend/tests, глушащие гвард: модуль → число тест-функций."""
    found: dict[str, int] = {}
    for path in sorted(TESTS_DIR.glob("*.py")):
        if not path.name.startswith("test_") or path.name == Path(__file__).name:
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        if _stubs_guard(source, tree):
            found[path.name] = _test_functions(tree)
    return found


def _detects(source: str) -> bool:
    """Распознаёт ли скан заглушку в этом исходнике (обе ветки детектора)."""
    return _stubs_guard(source, ast.parse(source))


#: Синтетические источники для сторожа детектора: после батча 6 в реестре не
#: осталось модулей, глушащих гвард через общий хелпер (`apply_auth_overrides`),
#: поэтому import-ветка скана проверяется на минимальном исходнике, а не на
#: живом модуле. Каждая строка — **обязательная** форма, которую скан обязан
#: узнавать; полноты перечня они не обещают (непокрытые формы — в докстринге
#: `_stubs_guard`).
_STUB_BY_HELPER_IMPORT = (
    "from backend.tests.auth_test_utils import apply_auth_overrides\n"
    "\n"
    "def test_x():\n"
    "    apply_auth_overrides(app)\n"
)
_STUB_BY_OVERRIDE = "app.dependency_overrides[enforce_ownership] = lambda: None\n"
#: Та же подмена, но с префиксом модуля — до правки по аудиту батча 6
#: (MINOR) regex допускал только `deps.`, и такая строка проходила мимо.
_STUB_BY_OVERRIDE_PREFIXED = (
    "app.dependency_overrides[access.enforce_ownership] = lambda: None\n"
)
#: Хелпер вызывается через алиас модуля, а не импортируется по имени.
_STUB_BY_ALIASED_HELPER = (
    "import backend.tests.auth_test_utils as helpers\n"
    "\n"
    "def test_x():\n"
    "    helpers.apply_auth_overrides(app)\n"
)
#: Слепая зона (а) аудита батча 6: `import …` **без** `as` + вызов через
#: полное имя. Вызов — `ast.Attribute` с `value` вида
#: `backend.tests.auth_test_utils` (не `ast.Name`), поэтому сверка по алиасам
#: её пропускала (`5 passed` в отчёте `-gip-minor-cleanup.md`, п. 4.1).
_STUB_BY_FULL_NAME_HELPER = (
    "import backend.tests.auth_test_utils\n"
    "\n"
    "def test_x():\n"
    "    backend.tests.auth_test_utils.apply_auth_overrides(app)\n"
)
#: Слепая зона (б): подмена через `.update({...})` (M5 отчёта батча 6).
_STUB_BY_OVERRIDES_UPDATE = (
    "app.dependency_overrides.update({enforce_ownership: lambda: None})\n"
)
#: Та же форма, но ключ пришёл с префиксом модуля и через kwargs.
_STUB_BY_OVERRIDES_UPDATE_DOTTED = (
    "app.dependency_overrides.update({deps.enforce_ownership: lambda: None})\n"
)
_STUB_BY_OVERRIDES_UPDATE_KWARG = (
    "app.dependency_overrides.update(enforce_ownership=lambda: None)\n"
)
#: Локальная копия словаря подмен — форма `.update` закрыта и для неё.
_STUB_BY_OVERRIDES_COPY_UPDATE = (
    "overrides = app.dependency_overrides\n"
    "overrides.update({enforce_ownership: lambda: None})\n"
)
#: Негативный контроль: `.update` чужой зависимости — не заглушка гварда.
_FOREIGN_OVERRIDES_UPDATE = (
    "app.dependency_overrides.update({get_current_user: lambda: None})\n"
)


def test_detector_finds_known_stub_modules():
    """Скан видит долг (иначе метрика «0 модулей» означала бы сломанный скан).

    Долг №1, батч 6: сторож опирается на модули, которые **остаются** в
    реестре (spine-тройка), а не на выбывший `test_decisions_routes.py`.
    Все ветки скана под сторожем: реальные модули реестра — для прямой
    подмены гварда, синтетические источники — для импорта общего хелпера, для
    алиаса модуля, для полного имени без `as` (слепая зона (а)), для подмены с
    префиксом модуля и для `.update({...})`-форм (слепая зона (б)) — плюс
    негативный контроль «`.update` чужой зависимости не заглушка». Плюс
    проверка, что скан не теряет подпакеты.
    """
    found = _guard_stub_modules()
    for name in GUARD_STUB_MODULES:
        assert name in found, (
            "модуль реестра не найден сканом — сломан детектор, а не долг: "
            f"{name} отсутствует в {sorted(found)}"
        )
    assert Path(__file__).name not in found, (
        "тест-метрика не должна считать себя заглушкой гварда"
    )
    assert _detects(_STUB_BY_HELPER_IMPORT), (
        "сломана import-ветка скана: модуль, импортирующий "
        "`apply_auth_overrides`, больше не считается заглушкой гварда"
    )
    assert _detects(_STUB_BY_OVERRIDE), (
        "сломана ветка прямой подмены: строка "
        "`dependency_overrides[enforce_ownership]` больше не распознаётся"
    )
    assert _detects(_STUB_BY_OVERRIDE_PREFIXED), (
        "сломана ветка прямой подмены с префиксом модуля: строка "
        "`dependency_overrides[access.enforce_ownership]` больше не "
        "распознаётся"
    )
    assert _detects(_STUB_BY_ALIASED_HELPER), (
        "сломана ветка вызова хелпера через алиас модуля: "
        "`import … auth_test_utils as helpers` + "
        "`helpers.apply_auth_overrides(...)` больше не распознаётся"
    )
    assert _detects(_STUB_BY_FULL_NAME_HELPER), (
        "сломана ветка вызова хелпера через полное имя: "
        "`import backend.tests.auth_test_utils` (без `as`) + "
        "`backend.tests.auth_test_utils.apply_auth_overrides(...)` больше не "
        "распознаётся — это слепая зона (а) аудита батча 6"
    )
    assert _detects(_STUB_BY_OVERRIDES_UPDATE), (
        "сломана ветка подмены через `.update({...})`: "
        "`dependency_overrides.update({enforce_ownership: ...})` больше не "
        "распознаётся — это слепая зона (б) аудита батча 6"
    )
    assert _detects(_STUB_BY_OVERRIDES_UPDATE_DOTTED), (
        "сломана ветка `.update({...})` с ключом `deps.enforce_ownership`"
    )
    assert _detects(_STUB_BY_OVERRIDES_UPDATE_KWARG), (
        "сломана ветка `.update(enforce_ownership=...)` (kwargs-форма)"
    )
    assert _detects(_STUB_BY_OVERRIDES_COPY_UPDATE), (
        "сломана ветка `.update` на локальной копии словаря подмен"
    )
    assert not _detects(_FOREIGN_OVERRIDES_UPDATE), (
        "ложное срабатывание: `.update` чужой зависимости (`get_current_user`) "
        "не должен считаться заглушкой гварда — иначе переведённые модули "
        "начнут попадать в реестр долга без причины"
    )
    # Скан не рекурсивный (`glob("*.py")`): модуль-заглушка в подпакете выпал
    # бы из метрики молча. Сейчас подпакетов нет — сторож держит это состояние.
    nested = sorted(path.name for path in TESTS_DIR.glob("*/test_*.py"))
    assert not nested, (
        "в backend/tests появился подпакет с тестами — скан долга (`glob`) его "
        f"не видит: {nested}. Переведите скан на рекурсивный обход вместе с "
        "ключом реестра (сейчас ключ — `path.name`)."
    )


def test_no_new_stub_modules():
    """Порог по модулям: новый модуль с заглушённым гвардом — падение."""
    measured = set(_guard_stub_modules())
    registry = set(GUARD_STUB_MODULES)
    added = sorted(measured - registry)
    removed = sorted(registry - measured)
    assert not added, (
        f"долг вырос: {len(measured)} модулей глушат enforce_ownership, "
        f"baseline — {BASELINE_MODULES}. Новые: {added}. Пишите роут-тест с "
        "живым гвардом (образец: test_rfis_isolation.py) или явно расширяйте "
        "реестр с обоснованием."
    )
    assert not removed, (
        f"долг уменьшился, реестр устарел: {removed} больше не глушат гвард. "
        "Уменьшите BASELINE_MODULES/BASELINE_TEST_FUNCTIONS и отметьте это "
        "в docs/context/TASKS.md."
    )


def test_stub_test_functions_within_baseline():
    """Порог по тестам: рост числа тестов под заглушкой — падение."""
    measured = _guard_stub_modules()
    total = sum(measured.values())
    grew = {
        name: count
        for name, count in measured.items()
        if count > GUARD_STUB_MODULES.get(name, 0)
    }
    assert total <= BASELINE_TEST_FUNCTIONS, (
        f"тестов с заглушённым enforce_ownership: {total}, "
        f"baseline — {BASELINE_TEST_FUNCTIONS}. Выросло в: {grew}"
    )


def test_debt_registry_is_actual():
    """Реестр совпадает с замером: цифры в отчётах не должны врать."""
    measured = _guard_stub_modules()
    assert measured == GUARD_STUB_MODULES, (
        "реестр долга разошёлся с фактическим замером: "
        f"замерено {sum(measured.values())} тестов в {len(measured)} модулях, "
        f"в реестре {sum(GUARD_STUB_MODULES.values())} в "
        f"{len(GUARD_STUB_MODULES)}"
    )
    assert len(GUARD_STUB_MODULES) == BASELINE_MODULES
    assert sum(GUARD_STUB_MODULES.values()) == BASELINE_TEST_FUNCTIONS


def test_auth_utils_still_stubs_guard():
    """Источник долга на месте: `apply_auth_overrides` глушит гвард."""
    source = (TESTS_DIR / AUTH_UTILS_MODULE).read_text(encoding="utf-8")
    assert _GUARD_OVERRIDE.search(source), (
        "в auth_test_utils.py больше нет подмены enforce_ownership: долг "
        "закрыт — пересмотрите весь этот реестр и уберите метрику"
    )
    assert _AUTH_HELPER in source, (
        "auth_test_utils.py больше не предоставляет apply_auth_overrides: "
        "реестр долга опирается на него, обновите скан"
    )
