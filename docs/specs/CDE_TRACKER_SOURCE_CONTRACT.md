# CDE-tracker — контракт источников данных (Витрокад ⟷ СОД)

> Справочник для `VitroSharePointAdapter` (legacy) и `StreamCadAdapter` (целевой).
> Решение Q1 (29.12.2026): REST-эндпоинты данных СОД берутся **по аналогии с Витрокадом** —
> тот же состав сущностей, полей, внешних идентификаторов и принцип инкрементальной выборки.
> Источник: репозиторий vitro-tracker (`C:\Users\abelo\Vitro-tracker`, `main` @ `66ad073`),
> `vitro/sharepoint.py`, `vitro/sqlite_db.py`, `vitro/sheets.py`.

## 1. Эталон (для регресс-сверки)

| Параметр | Значение |
|---|---|
| Дамп | `C:\Users\abelo\Vitro-tracker\data\vitro.db` |
| Размер | 48 771 072 байт |
| SHA-256 | `13BC9C367F281B0658558A30CAEFDFC7652444341FAA14003BEC2F19E24F4AA9` |
| `documents` | 12 057 |
| `comments` | 68 217 |
| `complexes` | 282 |
| `history_status` | 132 265 |
| `history_summary` | 544 |
| `users_activity` | 11 |
| `plan_kits` / `plan_drawings` | 0 / 0 (пусто) |
| `ui_exclusions` | 0 |

Исходные модули (переносятся 1:1 в `backend/src/domain/cde/vitro_core/`):
`text_utils.py`, `time_utils.py`, `workdays.py`, `disciplines.py`, `sheets.py`, `exclusions.py`,
`plan_xlsx.py`, `xlsx_builder.py`, `pdf_builder.py`.

## 2. Витрокад (legacy, read-only) — что запрашивается

Подключение — **те же параметры, что были в vitro-tracker** (`VITRO_USER`, `VITRO_PASSWORD`,
`VITRO_BASE_URL` + `/okhta`, NTLM `HttpNtlmAuth`, `VITRO_VERIFY_SSL` по умолчанию `true`,
заголовок `Accept: application/json;odata=verbose`). Базовый URL списков:
`{VITRO_OKHTA_URL}/_api/web/lists(guid'{guid}')/items`; пагинация по `__next`.

| Ресурс | GUID списка | Поля (SharePoint) |
|---|---|---|
| Документы (РД) | `0ef108b5-50ea-4dfe-a70f-f7714e4c47b0` | `Id`, `UniqueId`, `OData__UIVersionString`, `FileLeafRef`, `FileDirRef`, `VitroBaseStatus`, `VitroBaseDocumentRevision`, `VitroBaseFullName`, `VitroBaseStatusDate`, `VitroBaseDocSheetNumber`, `VitroBaseSendDate`, `VitroBaseWorkflowId` |
| Замечания | `1cbbafc5-1d8d-423a-a417-eec9a41859de` | `Id`, `VitroBaseLibraryItemId`, `VitroBaseCommentNote`, `VitroBaseCommentStatus`, `VitroBaseCommentAuthor`, `Created`, `VitroBaseCommentFixDate`, `VitroBaseLibraryItemGroupNum`, `VitroBaseLibraryItemGroupId` |
| Статусы документов | `a00854d8-6130-4f26-89ea-6f4f940350e3` | `Id`, `Title` |
| Статусы замечаний | `4eb52759-616f-4541-b41e-602a03079247` | `Id`, `Title` |
| Авторы | `28e41ba2-1a23-4b2d-aa05-55a203388a61` | `Id`, `Title` |
| Комплексы (имена комплектов) | `0ef108b5-50ea-4dfe-a70f-f7714e4c47b0` | `FileDirRef`, `VitroBaseFullName` (имена папок комплектов) |

Фильтр документов: `startswith(FileDirRef, '<work_path>/') and substringof('.pdf', FileLeafRef)` по двум
папкам (`ATP_WORK`, `GIS_WORK` — «01_В процессе»), плюс одиночные реестровые PDF `Р-NNN.pdf` в папках
комплектов. Дедупликация по `UniqueId` (старшая `OData__UIVersionString` → `vitro_version`).

## 3. Целевые сущности в БД ГИП-Ассистента

| Сущность | Поля (домен) | Кол-во в эталоне |
|---|---|---|
| `documents` (листы/файлы Витро) | `id`, `leaf`, `discipline`, `section`, `complex`, `status`, `revision`, `dir_ref`, `name`, `status_date`, `sheet_number`, `vitro_guid`, `vitro_version`, `send_date`, `workflow_id` | 12 057 |
| `comments` (замечания) | `id`, `doc_id`, `comment`, `status`, `author`, `created`, `fix_date`, `category`, `category_date`, `category_user`, `category_version`, `category_updated_at`, `vitro_group_num`, `vitro_group_id` | 68 217 |
| `complexes` | `code`, `name`, `discipline` | 282 |
| `history_status` | `snapshot_date`, `comment_id`, `status`, `complex` | 132 265 |
| `history_summary` | `snapshot_date`, `complex`, `total`, `closed`, `annulled`, `active`, `percent` | 544 |
| `plan_kits` | `code`, `name`, `discipline`, `section`, `plan_status`, `due_date`, `due_comment`, `updated_at`, `updated_by` | 0 |
| `plan_drawings` | `id`, `kit_code`, `sheet_no`, `title`, `discipline`, `section`, `qty`, `planned_date`, `source`, `source_file`, `uploaded_at`, `uploaded_by` | 0 |
| `ui_exclusions` | `kind`, `value` (правило «суффикс ЗД») | 0 |

## 4. REST-контракт данных СОД (по аналогии с Витрокадом)

Структура — зеркало Витрокада: те же пять ресурсов и те же поля. Базовый путь: `{SOD_BASE_URL}/cde/…`
(уточняется в СОД; данные — только чтение). Аутентификация — Bearer `ApiToken` (как К7).
Инкрементальная выборка — по `updated_since` (или эквиваленту версии/даты изменения).

| Метод | Путь (аналог) | Ответ |
|---|---|---|
| `GET` | `cde/doc-statuses/` | `[{id, title}]` (аналог `LIST_DOC_STATUSES`) |
| `GET` | `cde/comment-statuses/` | `[{id, title}]` (аналог `LIST_COMMENT_STATUSES`) |
| `GET` | `cde/authors/` | `[{id, title}]` (аналог `LIST_AUTHORS`) |
| `GET` | `cde/documents/?updated_since=…` | `[{id, leaf, discipline, section, complex, dir_ref, status, revision, name, status_date, sheet_number, vitro_guid, vitro_version, send_date, workflow_id, updated_at}]` |
| `GET` | `cde/comments/?updated_since=…` | `[{id, doc_id, comment, status, author, created, fix_date, category, category_date, category_user, category_version, category_updated_at, vitro_group_num, vitro_group_id, updated_at}]` |
| `GET` | `cde/complexes/?updated_since=…` | `[{code, name, discipline}]` |

Правила маппинга 1:1 к Витрокаду:
- `complex` нормализуется `sheets.normalize_kit_code` (trim, верхний регистр, латинские двойники → кириллица);
- `status` документов разворачивается из справочника статусов; статус замечаний — как есть;
- внешние ключи сохраняются: `vitro_guid` (UniqueId), `vitro_version`, `vitro_group_id`, `id` (id Витро);
- дедупликация листов — только `sheets.unique_vitro_sheets()`, замечания не дедуплицируются.

## 5. Проверка соответствия

- Contract-тесты адаптеров — на JSON-моках этих ответов (поля и типы как в §2–4).
- Регресс: счётчики и уникальные листы на дампе эталона должны совпасть со Streamlit-эталоном.
