# Спека на фронтенд «ГИП-Ассистент» — ред. 1.0

**Статус:** На приёмке (реализовано в ветке `feat/frontend-design-system`; формального утверждения решений отчёта §3 этот документ не заявляет).
**Версия:** 1.0. **Дата:** 18.12.2026. История: 0.1 (16.12.2026) — первичная выдача; 0.2 (17.12.2026) — правки по протоколу внешней сверки; 1.0 (18.12.2026) — актуализация под реализованное состояние (шаги 1–7), статусы шагов и ссылки на код; шаг 8 — настоящий документ.
**Пара документов:** ТЗ на фронтенд `docs/ТЗ_Фронтенд_ред1.0.md` («что и зачем»). Эта Спека отвечает на «как устроено и чем проверяется». UX-паттерны — `docs/UX_GUIDE.md` (веха 7.1, наследует §2). Предыдущие редакции — `docs/ТЗ_Фронтенд_ред0.2.md`, `docs/specs/FRONTEND_SPEC_ред0.2.md` — оставлены как история.
**Правила кода:** `AGENTS.md:86-96` (verbatimModuleSyntax, TanStack Query для server state, HTTP только через `api/client.ts`, Tailwind + shadcn/ui, без CSS-модулей, зависимости — с согласованием).
**Базис и границы:** документ привязан к ветке `feat/frontend-design-system` (head `af31b3c`, 18.12.2026 19:50 +0300; 31 коммит от `main@9debf3d`, диапазон `9debf3d..af31b3c`). Шаги 1–7 реализованы; пуш и мерж в `main` не выполнялись. `App.tsx` — 36 маршрутов (35 из ред. 0.2 + catch-all 404; три демо — только при `VITE_ENABLE_DEMO_ROUTES === "true"`). Фронтенд-дельта пакетов 1–2 (`feat/management-methods-p1` @ `91f7a1f`, `feat/management-methods-p2` @ `43ddac8`) в объём 1.0 не входит; перед мержем сверить ветку с ними.
**Обозначения:** «Р-N» — расхождение/риск (отчёт §2.1); «Р-N§3» — решение, предложенное в отчёте §3 (формальное утверждение в 1.0 не заявляется); «В-N» — открытый вопрос (отчёт §6). Упомянутые здесь: Р-1 — версии стека в док-контекстах; Р-2 — примитивы v4 на v3; Р-5 — эндпоинты «в коде, вне `API.md`»; Р-1§3 — акцент; Р-2§3 — шрифт; Р-3§3 — объём первого внедрения; Р-4§3 — демо-флаг; Р-5§3 — Tailwind 3.4; Р-6§3 — словарь ролей; Р-7 — `lang="ru"` и title; Р-7§3 — базис/пакеты 1–2; Р-8§3 — toast без новой зависимости; Р-9§3 — токен рамки контролов; Р-10 — расчёт контрастов; Р-11 — `.dark`; Р-12 — пакет `cn`; В-9 — кнопка 24px (`ctl-xs`).

## Оглавление

1. Общие положения
2. Дизайн-токены
3. Миграция текущих стилей на токены
4. Компонентная библиотека
5. Шаблоны страниц и раскладки
6. Данные и серверное состояние
7. Доступность и клавиатурная модель
8. Производительность и анимации
9. План внедрения
10. Критерии приёмки: чек-лист «экран × состояние»

## 1. Общие положения

### 1.1. Источники дизайна

- Язык рабочего интерфейса — токены СОД «Стрим-кад» (`sod-project/static/design-tokens/tokens.json`, v20261109.2): поверхности, статусы solid/subtle/on, шкала типографики, spacing, радиусы, тени, motion, focus-ring. Перенос — «по мотивам» (ТЗ §3), значения акцента и шрифта — по решениям Р-1§3/Р-2§3.
- Публичные экраны — паттерны лендинга (`stream-harness-landing/index.html`): тёмный hero, `:focus-visible` с offset, skip-link, работа анимаций под `prefers-reduced-motion`.
- Эталон статусной палитры — статусная машина комплекта СОД (draft/ready/presented/accepted/accepted_with_remarks/rejected, `ТЗ_8.0.md:226`); подписи статусов «ГИП-Ассистента» — по `DOMAIN.md` (Т1).

### 1.2. Технические рамки (не пересматриваются этой Спекой)

React 19 + TypeScript (~6.0) + Vite 8 (`package.json:27,47-48`); React Router 7; Tailwind **3.4** (не v4 — решение Р-5§3); shadcn/ui на `radix-ui`; TanStack Query 5 (server state), TanStack Table 9 (реестры), `@xyflow/react` 12 (канвас), Recharts 3 (графики), react-hook-form + zod (формы), axios через `api/client.ts`; иконки — `lucide-react`. Новых runtime-зависимостей Спека не назначает: тост строится на примитиве `radix-ui`, который уже в зависимостях (`package.json`: `radix-ui ^1.7.0`, §4.1); кандидат `sonner` — только по решению Р-8§3 как новая зависимость («требует согласования»).

### 1.3. Правила, которые валидируются на ревью

1. Типы — `import { type X }` (`AGENTS.md:86-88`).
2. Server state — только TanStack Query; прямой `axios` в компонентах запрещён, все вызовы — в `src/api/*Api.ts` через `apiClient`.
3. Стили — Tailwind-классы и токены; CSS-модули запрещены (`AGENTS.md:92`); инлайн-стили — только для вычисляемых величин (позиция бара timeline).
4. Моки/заглушки в prod-маршрутах запрещены; демо — за флагом (Р-4§3).

## 2. Дизайн-токены

### 2.1. Единый источник

Источник правды — CSS-переменные в `frontend/src/index.css` (секция `@layer base :root`), сгруппированные по разделам ниже. `tailwind.config.js` **не дублирует значения** — только `var()`-маппинг (образец: `sod-project/static/design-tokens/tailwind.config.js:15-91`). Генератор токенов (скрипт из JSON, как `scripts/build_design_tokens.py` у Стрим-када) — опция этапа 2, не внедряется в этом пакете (см. §9, шаг 6); до него правило «правим только переменные в `index.css`» проверяется ревью.

### 2.2. Цвет: поверхности, границы, текст, акцент

| Токен | Значение | Назначение | Происхождение |
|---|---|---|---|
| `--c-bg-app` | `#F6F6F4` | фон приложения | sod tokens.json:7 |
| `--c-bg-surface` | `#FFFFFF` | карточки, панели, таблицы | :8 |
| `--c-bg-surface-hover` | `#FAFAF8` | ховер поверхности | :9 |
| `--c-bg-surface-sunken` | `#EFEFEC` | утопленные зоны (шапки таблиц) | :10 |
| `--c-bg-header` | `#1E293B` | графитовый хедер | :12 |
| `--c-bg-header-hover` | `#2C3E57` | ховер на хедере | :13 |
| `--c-bg-row-hover` | `#EDF2F9` | ховер кликабельной строки | :14 |
| `--c-border-hairline` | `#E4E4E0` | тонкие разделители | :17 |
| `--c-border-default` | `#D4D4CE` | декоративные рамки карточек/блоков (для контролов не применяется — 1,49:1) | :18 |
| `--c-border-strong` | `#CBD5E1` | рамки hover/активных декоративных блоков (1,48:1 — для контролов не применяется; ховер рамки контрола = `--c-border-control`) | :20 |
| `--c-border-control` | `#82827C` | **рамки контролов** (input/select/textarea и их ховер) — ≥ 3:1 к surface/sunken/hover (WCAG 1.4.11); осознанное отступление от токенов Стрим-када — решение Р-9§3 | новое, расчёт §2.9 |
| `--c-border-header` | `#334155` | границы на хедере | :21 |
| `--c-text-primary` | `#191917` | основной текст | :25 |
| `--c-text-secondary` | `#6E6E68` | вторичный текст | :26 |
| `--c-text-muted` | `#71716A` | подписи, метаданные | :27 |
| `--c-text-faint` | `#94A3B8` | отключённый текст | :28 |
| `--c-text-on-dark` | `#F8FAFC` | текст на графите | :29 |
| `--c-text-on-dark-muted` | `#9AA7BD` | вторичный на графите | :30 |
| `--c-accent` | `#3D5A98` | **единственный акцент** (Р-1§3) | :34 |
| `--c-accent-hover` | `#33508A` | :35 |
| `--c-accent-pressed` | `#2A4478` | :36 |
| `--c-accent-subtle` | `#EDF1F7` | фон акцентных бейджей/строк | :37 |
| `--c-accent-on-subtle` | `#2F4A7E` | текст на subtle | :38 |
| `--c-accent-on-header` | `#9FB6DF` | акцент на хедере | :39 |

Запреты: `#2F5BEA` (лендинг) в коде не появляется; акцент не используется как статусный цвет (`tokens.css:12-13`).

**Разделение имени `accent` (важно для `tailwind.config.js`).** В shadcn-словаре ключ `accent`/`accent-foreground` — это фон ховера (`--accent` = `#EDF1F7`); его семантика не меняется. Солидный акцент `#3D5A98` выражается через shadcn `primary` (`var(--primary)`) и CSS-переменные `--c-accent`/`--c-accent-hover`/`--c-accent-pressed`; отдельная группа `accent.*` в `theme.extend.colors` не вводится (§2.8).

### 2.3. Статусы (solid / subtle / on)

Семь смысловых статусов переносятся из `tokens.json:49-92` без изменения значений:

| Токен | solid | subtle | on | Смысл в «ГИП-Ассистенте» |
|---|---|---|---|---|
| `--s-wait` | `#4674A4` | `#EBF2F9` | `#2D5C88` | открытые/план, «нет данных» (сигнал к RFI) |
| `--s-progress` | `#2E7D8C` | `#E6F3F5` | `#1F5F6B` | в работе |
| `--s-review` | `#9A650F` | `#F9F1DF` | `#7A5410` | требует проверки, на согласовании, В (с замечаниями) |
| `--s-attention` | `#B44E48` | `#F9EBEA` | `#96332E` | не соответствует, просрочено, changed_silently, С, stop-флаг |
| `--s-done` | `#3F7D56` | `#E9F3EC` | `#2C5F40` | выполнено/принято/подтверждено/А |
| `--s-closed` | `#5D6770` | `#F0F1F2` | `#4A545C` | закрыто/архив/заменено |
| `--s-canceled` | `#3F3F3C` | `#ECECEA` | `#262624` | отменено/аннулировано |

Присвоение смыслов домена — ТЗ §5.7; правило «один смысл — один цвет»: одна сущность не может показывать два статуса одним цветом в разных местах. Статус — всегда бейдж «иконка + текст» (§4.6) на solid (иконка/точка), subtle (фон) и on (текст).

### 2.4. Типографика

Семейство: **Geist Variable** (решение Р-2§3) — `@fontsource-variable/geist` импортируется в `src/main.tsx` (`import "@fontsource-variable/geist"`); fallback-стек: `"Geist Variable", "Geist", -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`. Кириллица — подтверждено проверкой глифов (Р-10). Mono — системный стек Tailwind (без новых зависимостей). `font-feature-settings: "rlig" 1, "calt" 1` — сохранить (`index.css:115`); к базовым добавить `"tnum" 1` для числовых классов (`tnum` включается утилитой `tabular-nums`).

Шкала (значения из `tokens.json:146-182`, переносится как есть):

| Токен | Размер/интерлиньяж | Вес | Применение |
|---|---|---|---|
| `text-display` | 22px/28px | 600 | заголовок экрана (H1) |
| `text-heading` | 18px/24px | 600 | заголовок панели/карточки |
| `text-subhead` | 16px/22px | 600 | подзаголовок |
| `text-body-lg` | 15px/22px | 400 | развёрнутые тексты, доказательства |
| `text-body` | 14px/20px | 400 | таблицы, реестры, формы |
| `text-second` | 13px/18px | 400 | лейблы фильтров, БЕЗ CAPS |
| `text-caption` | 12px/16px | 500 | метаданные, бейджи |

Правило: кегли вне шкалы не используются; произвольные кегли `text-[Npx]` заменены на шкалу при переносе экранов (шаг 6): факт на `af31b3c` — вне демо-файлов `text-[Npx]` нет (остались только на демо-страницах `CanvasDemoPage`, `SkeletonDemoPage`, `TimelineDemoPage`).

### 2.5. Spacing, контролы, радиусы, тени

- Spacing — 8pt-сетка с базовым шагом 4: 4/8/12/16/20/24/32/40/48/64 (`tokens.json:184-195`). Произвольные `px`-значения в новых экранах запрещены.
- Контролы: `--ctl-sm` 28px, `--ctl-md` 32px, `--ctl-lg` 40px; строки реестра `--row-compact` 36px / `--row-comfort` 48px (`tokens.json:196-202`). Высоты кнопок/инпутов привязаны к этим токенам.
- Радиусы: sm 6px, md 8px (default), lg 12px, pill 999px (`tokens.json:204-209`); `--radius` текущего shadcn остаётся = 8px (совпадает с md).
- Тени: `--shadow-1` (0 1px 2px 5%), `--shadow-2` (0 2px 8px 8%), `--shadow-3` (0 8px 24px 14%) (`tokens.json:210-215`); `shadow-doc` не переносится (вьювера PDF во фронте нет). Тень на модалках — `shadow-3`, на popover — `shadow-2`, на карточках — `shadow-1` или без.

### 2.6. Motion

Длительности: fast 120ms, base 180ms, slow 240ms; easing `cubic-bezier(0.16, 1, 0.3, 1)` (`tokens.json:221-226`). Анимируются только: opacity, transform, цвета фона/рамки. Скрытие/появление модалок — fast; смены состояния бейджей — base. `@media (prefers-reduced-motion: reduce)` — отключить переходы/анимации глобально (правило ТЗ лендинга §9.3).

Маппинг в `tailwind.config.js`: `transitionDuration` — `fast`/`DEFAULT`/`slow` (120/180/240ms), `transitionTimingFunction.DEFAULT = var(--motion-ease)` (реализовано в `5a1320f`), поэтому `transition`/`transition-*` без явного класса длительности используют 180ms и целевую кривую, а не дефолт Tailwind.

### 2.7. Focus-ring

Двухслойное кольцо `tokens.json:227-229`: внешний слой — акцент 2px, внутренний — цвет подложки 2px: `box-shadow: 0 0 0 2px #FFFFFF, 0 0 0 4px #3D5A98` на светлых поверхностях (внутренний слой — `var(--focus-inner)` = `#FFFFFF` либо цвет подложки под элементом). На тёмных поверхностях (графитовый хедер) — внутренний слой `var(--c-bg-header)` (`#1E293B`), внешний — `var(--c-accent-on-header)` (`#9FB6DF`): контраст внешнего слоя 7,13:1 к подложке хедера `#1E293B` и 5,29:1 к фону активного/ховер-пункта `#2C3E57` (≥ 3:1, ТЗ §8.1, п. 1). Это осознанное уточнение §2.7 по ревью шага 4 (реализация — `37c948c`): вариант с внешним слоем-акцентом `#3D5A98` даёт на тёмном хедере 2,17:1 к `#1E293B` и 1,61:1 к `#2C3E57` — ниже порога ТЗ; поэтому на тёмном внешний слой — `--c-accent-on-header`, а не `#3D5A98`. Применяется ко всем интерактивным элементам через `focus-visible`; offset через box-shadow, не outline-offset (кольцо не обрезается контейнером). На тёмной поверхности `--focus-ring` переопределяется на элементе-носителе (`[--focus-ring:0_0_0_2px_var(--c-bg-header),0_0_0_4px_var(--c-accent-on-header)]` в `Layout.tsx`): одного `--focus-inner` на потомке недостаточно — значение `--focus-ring` из `:root` вычислено уже с `#FFFFFF` и потомками наследуется готовым.

### 2.8. Сводная таблица «что меняется в `tailwind.config.js`»

| Секция | Изменение |
|---|---|
| `theme.extend.colors` | добавить `app`, `surface.{DEFAULT,hover,sunken}`, `header`, `row-hover`, `hairline`, `line`, `ink.{DEFAULT,secondary,muted,faint}`, `status.{wait,progress,review,attention,done,closed,canceled}.{DEFAULT,subtle,on}`, `control` → `var(--c-border-control)` (рамки контролов, Р-9§3) — все через `var(...)` (образец `sod tailwind.config.js:15-55`); отдельная группа `accent.*` не вводится: shadcn-ключ `accent` сохраняет семантику фона ховера (`--accent` = `#EDF1F7`), солидный акцент — через `primary` и `--c-accent*` (§2.2); существующие shadcn-ключи `border`, `input`, `ring`, `background`, `foreground`, `primary(+foreground)`, `secondary(+foreground)`, `destructive(+foreground)`, `muted(+foreground)`, `accent(+foreground)`, `popover(+foreground)`, `card(+foreground)` — через color-function helper: без alpha helper возвращает `var(--X)`, с alpha — `color-mix(in srgb, var(--X) calc(<alpha> * 100%), transparent)`; «голый» `var(--X)` в Tailwind 3.4 не поддерживает opacity-модификатор `/NN` (утилиты пропадают из CSS) — не применять; переменные §3.1 остаются HEX (пример helper — ниже) |
| `theme.extend.fontFamily` | `sans: ["Geist Variable", "Geist", "-apple-system", "Segoe UI", "Roboto", "Helvetica Neue", "Arial", "sans-serif"]`, `mono` — без изменений |
| `theme.extend.fontSize` | шкала display/heading/subhead/body-lg/body/second/caption из §2.4 |
| `theme.extend.spacing` | `ctl-sm/ctl-md/ctl-lg`, `row-compact/row-comfort` |
| `theme.extend.borderRadius` | `sm: 6px`, `md: var(--radius-md)` (8px), `DEFAULT: var(--radius)` (8px), `lg: 12px`, `pill: 999px`; `--radius-md: 8px` определён в `:root` (`src/index.css`); shadcn-расчёт `md = calc(var(--radius) - 2px)` (6px) заменён — `md` = 8px, согласовано с §2.5 |
| `theme.extend.boxShadow` | `1/2/3` через `var(--shadow-*)`, `ring: var(--focus-ring)` |
| `theme.extend.transitionDuration` | `fast: 120ms`, `DEFAULT: 180ms`, `slow: 240ms`; при необходимости явного класса `duration-base` — алиас `base: var(--motion-base)` (необязателен) |
| `theme.extend.transitionTimingFunction` | `DEFAULT: var(--motion-ease)` — `transition`/`transition-*` по умолчанию используют `cubic-bezier(0.16, 1, 0.3, 1)` (§2.6; реализовано в `5a1320f`) |
| `plugins` | без изменений (tw-animate-css остаётся) |

Новые кастомные токены (`app`, `surface`, `status`, …) маппятся через `var(...)`; если к ним понадобится opacity-модификатор `/NN`, применяется тот же color-function helper. Пример helper (из `5a1320f`, `frontend/tailwind.config.js`):

```js
const tok = (name) => ({ opacityValue }) =>
  opacityValue === undefined
    ? `var(${name})`
    : `color-mix(in srgb, var(${name}) calc(${opacityValue} * 100%), transparent)`
```

### 2.9. Контроль контраста

Базовые текстовые пары (расчёт кодом, WCAG 2.x): акцент/белый 6,74:1; акцент/app-фон 6,23:1; белый/акцент (кнопка) 6,74:1; `on-subtle`/`subtle` 7,71:1; все 7 статусных пар `on`/`subtle` 6,02–12,82:1; `text-primary`/surface 17,61:1; `text-secondary`/surface 5,13:1; `text-muted`/surface 4,92:1; `on-dark`/графит 13,98:1; `on-dark-muted`/графит 6,02:1. Дефолт shadcn `--muted-foreground` (45,1%) — 4,74:1 на белом, целевой `#71716A` — 4,92:1.

Не-текстовые значимые пары (≥ 3:1, WCAG 2.2, 1.4.11): `--c-border-control`/surface 3,87:1, /surface-sunken 3,35:1, /surface-hover 3,70:1; focus-ring (акцентный слой)/подложка — минимум 5,85:1 (surface-sunken `#EFEFEC`), 6,74:1 (surface), 6,23:1 (app), 6,45:1 (surface-hover); на тёмном хедере — `--c-accent-on-header` `#9FB6DF`/header 7,13:1 и /header-hover 5,29:1 (акцент `#3D5A98` на тёмных подложках — 2,17:1/1,61:1 и во внешнем слое кольца фокуса не применяется, §2.7); solid-иконки/точки статусов на белом 4,74–10,57:1 (в бейджах — на subtle-фоне рядом с `on`-текстом). `--c-border-default` (1,49:1), `--c-border-strong` (1,48:1) и `--c-border-hairline` (1,27:1) критерий 3:1 не проходят и применяются только как декоративные разделители, не как единственный индикатор границы контрола или состояния.

Исключения из критерия: отключённые элементы (`--c-text-faint` 2,56:1 — только для disabled-состояния; их рамки — исключение 1.4.11) и декоративные линии, не несущие смысловой границы.

Правило: новая пара цветов добавляется в токены только после расчёта ≥ 4,5:1 (текст) / ≥ 3:1 (не-текст) — расчёт вкладывается в PR.

## 3. Миграция текущих стилей на токены

### 3.1. Маппинг переменных `index.css` → целевые токены

Таблица — история миграции ред. 0.2 → 1.0; факт: шаг 1 (`18cbc0e`) выполнен — shadcn-переменные в `index.css:86-105` уже ссылаются на целевые токены, `.dark`-блок удалён.

| Текущая переменная (до миграции, ред. 0.2) | Целевое значение | Комментарий |
|---|---|---|
| `--background: 0 0% 100%` | `#F6F6F4` (app) | фон приложения становится тоновым; surface переезжает в `--card` |
| `--foreground: 0 0% 3.9%` | `#191917` | text-primary |
| `--card / --popover` | `#FFFFFF` | surface |
| `--card-foreground / --popover-foreground` | `#191917` | |
| `--primary: 0 0% 9%` | `#3D5A98` | **главная смена**: primary — акцент, не чёрный |
| `--primary-foreground` | `#FFFFFF` | |
| `--secondary` | `#EDF1F7` | accent-subtle |
| `--secondary-foreground` | `#2F4A7E` | accent-on-subtle |
| `--muted` | `#EFEFEC` | surface-sunken |
| `--muted-foreground: 45.1%` | `#71716A` | контраст поднимается с 4,74 до 4,92 |
| `--accent` | `#EDF1F7` | в shadcn-семантике accent — фон ховера; значениями — accent-subtle |
| `--accent-foreground` | `#191917` | |
| `--destructive` | `#B44E48` | status.attention.solid вместо дефолтного красного shadcn |
| `--destructive-foreground` | `#FFFFFF` | |
| `--border: 89.8%` | `#D4D4CE` | border-default — декоративные рамки (для контролов — `--c-border-control`, Р-9§3) |
| `--input` | `#82827C` | `--c-border-control`: рамка контрола ≥ 3:1 (Р-9§3, 1.4.11) |
| `--ring: 0 0% 3.9%` | `#3D5A98` | кольцо фокуса получает акцент |
| `--radius: 0.5rem` | 8px | совпадает с целевым md — без смены значения |
| `.dark`-блок (был до шага 1) | удалён (Р-11) | мёртвый код; возвращается отдельным решением с тёмной парой токенов |

Переменные формата `H S% L%` переводятся в HEX-эквиваленты (единый формат — HEX, упрощает сверку с `tokens.json` Стрим-када). Все shadcn-переменные (кроме `--radius`) становятся HEX, поэтому обёртки `hsl(var(--X))` в `tailwind.config.js` для ключей `border`, `input`, `ring`, `background`, `foreground`, `primary(+foreground)`, `secondary(+foreground)`, `destructive(+foreground)`, `muted(+foreground)`, `accent(+foreground)`, `popover(+foreground)`, `card(+foreground)` заменяются на color-function helper: без alpha он возвращает `var(--X)`, с alpha — `color-mix(in srgb, var(--X) calc(<alpha> * 100%), transparent)` (пример — §2.8). «Голого» `var(--X)` недостаточно: Tailwind 3.4 не генерирует для него alpha-утилиты `/NN` — пропадают `bg-destructive/10`, `ring-ring/50`, `hover:bg-primary/80`, `bg-primary/5`, `bg-muted/50` и др. (§2.8, §9 шаг 1).

### 3.2. Порядок миграции экранов

1. Токены + конфиг + шрифт + примитивы (§9, шаг 1-3) — после этого весь существующий UI, использующий shadcn-примитивы и утилиты `bg-background/text-foreground/...`, автоматически получает целевые значения.
2. Жёсткие цвета заменены статусными токенами при переносе экранов (шаги 5–6): легаси-палитры в экранах и `RFI_STATE_COLORS` в API-слое удалены (шаг 6.8, `1214d73`). Греп-гейт на приёмке: `grep -rEn "(text|bg)-(red|amber|blue|green|gray|indigo|zinc|yellow)-" src/` → 0 вхождений вне демо-файлов (факт на `af31b3c`: совпадения только в `CanvasDemoPage.tsx`, `SkeletonDemoPage.tsx`, `TimelineDemoPage.tsx`).
3. Демо-страницы не мигрируют (за флагом).

## 4. Компонентная библиотека

Базис — shadcn/Radix. 12 существовавших примитивов (`components/ui/`) перегенерированы под Tailwind 3.4 (Р-5§3, Р-2) в шаге 3а (`053f841`), состав дополнен в шаге 3б (`19dff15`); факт на `af31b3c`: в `components/ui/` 20 файлов — alert, badge, button, card, checkbox, dialog, dropdown-menu, form, input, label, popover, radio-group, select, sheet, skeleton, table, tabs, textarea, toast, tooltip. Все компоненты: состояния default/hover/active/focus-visible/disabled (+loading/error где указано); клавиатура — по Radix; фокус — кольцо §2.7.

### 4.1. Перегенерация и дополнение состава

| Компонент | Статус | Действие |
|---|---|---|
| button, input, textarea, label, checkbox, radio-group, select, dialog, card, badge, alert, table | есть, но с v4-классами | **сделано (шаг 3а)**: перегенерированы под v3.4, высоты — `ctl-sm/md/lg`, радиусы — §2.5; `cn` из `@/lib/utils` |
| skeleton | нет | **сделано (шаг 3б)**: `ui/skeleton.tsx` — скелетоны §5 состояний |
| toast | нет | **сделано (шаг 3б)**: `ui/toast.tsx` на примитиве Toast из `radix-ui` (монопакет `^1.7.0` уже в зависимостях) + императивный `ToastHost`/`useToast` (§4.6); `sonner` не подключался |
| dropdown-menu, popover, tooltip | нет | **сделано (шаг 3б)** — меню действий таблиц, подсказки; `TooltipProvider` смонтирован в `App.tsx` |
| tabs | нет | **сделано (шаг 3б)** — `ui/tabs.tsx` (лента разделов реализована отдельным `ProjectSectionNav`, §5.1) |
| sheet | нет | **сделано (шаг 3б)** — `ui/sheet.tsx` |
| switch, separator, avatar, pagination, form (RHF-обёртка) | нет | `ui/form.tsx` — **сделано (шаг 3б)**, используется всеми формами (§4.3); switch/separator/avatar/pagination **не добавлялись** (потребности в реализованных экранах не возникло) |
| scroll-area, command, chart | не добавлять | обоснование: `command` — нет серверного поиска; `chart`-компонент shadcn тянет recharts-обёртку — избыточно, графики пишутся на Recharts напрямую |

Кнопка `ui/button.tsx` использует `cn` из `@/lib/utils` (строка 3); импортов из пакета `cn` в `frontend/src` нет (Р-12; факт ниже).

**Факт на `af31b3c`:** импортов из пакета `cn` в `frontend/src` нет — код использует `@/lib/utils`; при этом пакеты `cn` (`package.json:24`) и `shadcn` (`package.json:33`) остаются в `dependencies` — перенос `shadcn` в devDependencies и удаление `cn` (Р-12, «требует согласования») не выполнялись.

### 4.2. Кнопка (Button)

Варианты: primary (`bg-primary`, текст `text-primary-foreground` — белый; см. разделение имени `accent` в §2.2), secondary (subtle-фон, текст on-subtle), outline (рамка border-control — border-default для контролов не применяется, §2.2), ghost (прозрачная, ховер surface-hover), destructive (bg-attention/10, текст attention-on), link. Размеры: sm(28)/md(32)/lg(40) по `ctl-*` (размер 24 не вводится: токена `ctl-xs` в `tokens.json:196-202` нет; если подтвердится сценарий — осознанное расширение, вопрос В-9). Состояния: hover — `--c-accent-hover`/поверхности; active — `--c-accent-pressed` + сдвиг 1px; disabled — 50% + `cursor-not-allowed`; loading — спиннер + блокировка двойного сабмита; destructive-confirm — destructive после первого клика на разрушительных действиях. Иконка — `size-4`, слева/справа; текст никогда не только иконкой для статусных действий. Реализация — `src/components/ui/button.tsx` (правки по ревью шага 3 — `bebd50b`).

### 4.3. Поля ввода и формы

Input/textarea/select: высоты ctl-sm/md; `aria-invalid` → рамка attention + кольцо; ошибки — текст под полем (`aria-describedby`); hint — muted. Формы собираются через shadcn `form`-обёртку над react-hook-form + zod; схема zod рядом с `*Api.ts`-типом; 422 `detail[]` маппится в поля по имени (`API.md:1384-1388`). Двойной submit блокируется состоянием `isSubmitting`. Разрушительная форма — подтверждение именем объекта (ТЗ §7.4). Реализация: `src/components/ui/form.tsx`, схемы `src/lib/validation/{premise,goal,action,rfi,common}.ts`; на RHF+zod переведены все формы (19 файлов с `useForm`, шаги 5–6; правки по ревью шага 5 — `2b68440`).

### 4.4. Таблицы (TanStack Table 9)

Реестр = `table.tsx` + TanStack Table (`@tanstack/react-table` используется в `ProjectsPage.tsx`; остальные реестры — на `ui/table.tsx`): сортировка (клиентская), выделение строки, sticky-шапка, `tabular-nums` для числовых колонок, плотность строк 36/48. Состояния: загрузка — скелетон строк (по количеству вмещающихся), пусто — блок §5.2 ТЗ, ошибка — строка-баннер с «Повторить». На <1024px — горизонтальный скролл со sticky первой колонкой (ТЗ §8.2); колонок >8 — приоритет видимости с скрытием второстепенных (конфиг колонок в описании экрана). Доступность: `aria-sort` на сортируемых заголовках, caption/aria-label таблицы, выбор — чекбоксы с `aria-label` «Выбрать <имя>».

### 4.5. Бейджи статусов (StatusBadge)

Единый компонент: вход — `{tone: wait|progress|review|attention|done|closed|canceled, icon, label}`; рендер — subtle-фон + on-текст + solid-иконка (§2.3). Запрещены самодельные цветные `<span>` (гейт §3.2.2). Компоновка «иконка + текст» обязательна (инвариант ТЗ §3.4.2). Tooltip с расшифровкой — опционально. Реализация — `src/components/StatusBadge.tsx` (неизвестный/отсутствующий `tone` → `wait`, без падения экрана); словари тонов — `src/lib/statusTones.ts` (подписи — `api/*.ts`, `api/spineDictionary.ts`); легаси-карты тонов и тип `LegacySpineTone` удалены шагом 6.8 (`1214d73`), `spineDictionary.ts` — только подписи; тоны и бейджи — `lib/statusTones.ts` и `StatusBadge`.

### 4.6. Модалки, сайд-панели, поповеры, тосты

Dialog: для коротких подтверждений; первая кнопка — безопасное действие; Escape + возврат фокуса; заголовок — `text-heading`. Sheet: длинные формы и diff-разборы (ревизии, конструкторы). Popover/DropdownMenu: контекстные действия строк. Toast: успех — done-tone с текстом действия; ошибка — attention-tone, не автозакрывается < 6 с; все тосты — в live-регион. Подтверждение разрушительного действия — Dialog с именем объекта в заголовке.

Реализация (шаг 5, `fc2c31a` и правки ревью `3e8fc02`): `src/components/ConfirmDialog.tsx` (заголовок с именем объекта, `onOpenAutoFocus` → «Отмена», `pending` блокирует закрытие/Escape), `src/components/ToastHost.tsx` + `useToast()` (`ui/toast.tsx`: успех — 5 с, ошибка — 8 с; Radix Toast даёт live-регион), `ui/sheet.tsx`, `ui/popover.tsx`, `ui/dropdown-menu.tsx`, `ui/tooltip.tsx`. `window.confirm` в шаге 5 заменён на `ConfirmDialog`; дубль `components/canvas/ConfirmDialog.tsx` удалён в шаге 6.10 (`f3fbd92`).

### 4.7. Скелетоны, пустые и ошибочные состояния

Skeleton-компонент + три готовых блока: `RegistrySkeleton` (таблица; `rows/cols`, `role="status"`, `aria-busy`, `sr-only`-подпись), `CardSkeleton`, `ChartSkeleton` (Recharts-габариты). Пустые состояния — компонент `EmptyState {title, hint?, action?, icon?}`. Ошибочные — `ErrorState {message, hint?, detail?, onRetry?, action?}`; частичные данные — per-block (ТЗ §5.5). Дополнительно: `RegistryError` (разбор `toApiError`: 403 «Нет доступа», 404 «Объект не найден» + ссылка, сеть/5xx — «Повторить») и `lib/apiError.ts` (`toApiError`/`describeApiError`). Реализация — `src/components/{RegistrySkeleton,CardSkeleton,ChartSkeleton,EmptyState,ErrorState,RegistryError}.tsx`.

### 4.8. Канвас (React Flow) и графики (Recharts)

Канвас: узлы Premise/Goal — на токенах (карточка узла: surface, hairline, бейдж статуса); предложения — subtle-акцент + бейдж «предложено системой»; фон — светлый (по умолчанию), линии — `border-strong`. Графики (burn-up — `BurnupChart.tsx`): цвета серий — акцент + `--s-*` статусов; подписи осей — `text-second`; сетка — hairline; легенда обязательна; данные графика дублируются таблицей (§7.4). Тёмный canvas вьювера не переносится (ТЗ §3.3).

## 5. Шаблоны страниц и раскладки

### 5.1. Сетка и брейкпоинты

Контент — `max-width: 1280px`, центрирование, гуттер 24px; реестры — во всю ширину контента. Брейкпоинты: sm 640 / md 768 / lg 1024 / xl 1280 (Tailwind по умолчанию). Лента разделов проекта — sticky под хедером (48px), горизонтальный скролл на <1024. Хедер — 48px (шаг 4 заменил прежний h-14=56px; `Layout.tsx:44-46` — выравнивание на паттерн Стрим-када `app.css:5`). Реализовано шагом 4 (`cc17630`): `Layout.tsx` (skip-link, live-регион, графитовый хедер, роль на `<md` скрыта), `ProjectSectionNav.tsx` (13 пунктов, `aria-current`, автопрокрутка активного), `NotFoundPage.tsx`.

### 5.2. Шаблон «Реестр» (основа: проекты, вводные, цели, решения, задачи, RFI, документы, нормы, сущности)

Структура: H1 (display) + счётчик → панель фильтров (second-кегль) → таблица (§4.4) → пагинация/счётчик. Действия первичные — в шапке справа («Добавить вводную»); строчные — dropdown. Карточная раскладка — режим по умолчанию для сущностей с формулировками длиннее одной строки (цели, решения, RFI): сетка карточек 1/2/3 колонки на sm/lg/xl.

### 5.3. Шаблон «Карточка/деталь»

H1 + бейдж статуса → панель метаданных (таблица определений: поле — значение, owner — если есть, «нет данных» при пустоте) → блоки содержимого (Card, heading) → доказательства/связи → история/журнал. Действия — шапка (primary) + dropdown (вторичные). Разрушительное — в dropdown с confirm.

### 5.4. Шаблон «Канвас» и «Дашборд»

Канвас: toolbar (зум, фит, легенда) + рабочая область + панель предложений справа (380px — `panel-remarks` паттерн `tokens.json:202`). Дашборд (страница этапа): сетка 12 колонок; burn-up 8 колонок × health 4; блоки самостоятельны (ошибка блока не валит экран — ТЗ §5.5).

### 5.5. Шаблон «Админка»

Одна колонка настроек + таблицы журналов; секретные поля — password-input с раскрытием по явному действию; опасные действия (switch провайдера) — confirm с описанием последствий.

### 5.6. Шаблон «Вход/верификация»

Публичный шаблон: тёмный фон hero (graphite) или светлый — оба на токенах; карточка формы по центру (max-w 400px); логотип; фокус-кольцо работает на тёмном (§2.7); skip-link не нужен (один блок), но порядок фокуса — логин → регистрация → форма.

### 5.7. Шаблон «404/Нет доступа»

NotFoundPage (catch-all `*`): «Страница не найдена» + выход на `/`; NoAccess для 403-блоков внутри страницы. Оба — на `EmptyState`-базе. Реализовано: `pages/NotFoundPage.tsx` (catch-all `*` под `ProtectedRoute` → `Layout`, `App.tsx:106`); 403/404 внутри страницы — через `RegistryError`/`ErrorState`.

## 6. Данные и серверное состояние

### 6.1. Клиент

`apiClient` (`client.ts`) — без изменений по механике: Bearer из памяти, `withCredentials`, single-flight refresh на 401, 403/404 — без редиректа (ТЗ §5.4). Таймаут 30 с. Дополнение: централизованный разбор ошибки в хелпер `toApiError(error) → {status, detail, fields[]}` — единый для форм и тостов. Реализовано: `src/lib/apiError.ts` (`toApiError`, `describeApiError`), `components/RegistryError.tsx`; 403 → «Нет доступа» без «Повторить», 404 → «Объект не найден» + ссылка к списку.

### 6.2. Ключи TanStack Query

Схема ключей: `['projects']`, `['projects', id]`, `['projects', id, section]`, `['projects', id, section, params]`, `['entity-types', project]`, `['admin-llm']`, `['agents-rfi', 'log'|'overdue']`, `['release-stage', stageId]`, `['spine-health']`. Правило: ключ отражает путь запроса; все хуки — в `src/hooks/use*.ts` (27 существующих сохраняются, дополняются). В шаге 5 мутации `useUpdateGoal`/`useUpdatePremise` дополнены инвалидацией списочных ключей (ревью шага 5, M6; `3d5ab32`).

### 6.3. Инвалидация

Мутация инвалидирует минимальный набор: создание цели → `['projects', id, 'goals']` (+ канвас, если он на экране); `acknowledge` вводной → `['projects', id, 'premises']` + `['projects', id, 'goals']` (вердикты пересчитываются — `API.md:1077-1093`); синхронизация этапа → `['release-stage', stageId]` + `['spine-health']`. Кросс-разделные инвалидации перечисляются в хуке мутации, не на экране.

### 6.4. Состояния и ошибки

`staleTime 30s, retry 1, refetchOnWindowFocus false` (`queryClient.ts`) — сохраняются. Ошибка запроса — через `toApiError`; 401 обрабатывается клиентом (refresh), экран не видит; 403/404 → ErrorState по ТЗ §5.4. Загрузка — isPending → скелетоны.

### 6.5. Оптимистичные обновления

Разрешены только: смена «текущей версии» документа (set-current — обратимая, `API.md:851`), отметка прочтения/ознакомления (`acknowledge`), локальные настройки UI. Запрещены: создание/удаление сущностей, синхронизации спайна, решения по ревизиям (сервер возвращает след/журнал — оптимизм создаёт ложь). Правило: оптимизм — только если откат показывается пользователю честно.

### 6.6. Перечень эндпоинтов по экранам

Полный перечень — ТЗ §6 (каждый эндпоинт с номером строки `API.md`; исключения Р-5 помечены «в коде `api/*.ts`»). Спека не вводит ни одного эндпоинта, отсутствующего там; типы ответов — из `src/api/*Api.ts` (источник типов для DTO на переходный период, пока OpenAPI-автогенерация не реализована — `API.md:2412-2425`).

## 7. Доступность и клавиатурная модель

### 7.1. Базовые правила

`lang="ru"` на `<html>` (Р-7); один H1; skip-link «Перейти к содержимому» — первый фокусируемый, `href` → `main tabindex="-1"` (паттерн ТЗ лендинга §9.8); все интерактивы — Tab-достижимы; Escape — закрыть модалку/меню + возврат фокуса на триггер; `prefers-reduced-motion` — отключение анимаций.

### 7.2. Фокус и видимость

Кольцо §2.7 на всех интерактивных; фокус не «съедается» скелетонами (скелетон — `aria-hidden`, контейнер — `aria-busy`); после мутации фокус остаётся на месте действия или переносится на результат (создано → на новую строку/карточку).

### 7.3. Live-регионы

`aria-live="polite"`: тосты, статус сохранения форм, счётчик «загружаю…» ленты разделов; `aria-live="assertive"`: ошибки сессии (экспирация). Статусы запросов озвучиваются текстом, не спиннером. **Факт на `af31b3c`:** отдельного assertive-региона нет (в `Layout.tsx` — только `aria-live="polite"`); ошибки сессии assertive-озвучиванием не покрыты — открытый пункт ревью шага 4 (см. `UX_GUIDE.md` §10).

### 7.4. Таблицы, канвас, графики

Таблицы: `caption` (или aria-label), `aria-sort` на сортировке, заголовки — `scope="col"`, строки-ссылки — доступная ссылка в первой ячейке (не только onClick строки). Канвас (React Flow): каждый узел фокусируем (tabIndex), Enter — открыть карточку; альтернатива клавиатуре — таблица тех же сущностей на реестрах (канвас — дополнение, не единственный путь); контейнер — `aria-label` «Карта связей проекта: N целей, M вводных». Графики: `role="img"` + aria-label с выводом («Burn-up: 12 разделов, покрыто 8»), данные — таблицей рядом (§4.8).

### 7.5. Формы

Label связан с полем; ошибка — `aria-describedby` + `aria-invalid`; обязательные поля — текстом в лейбле (не только звёздочкой); группы — fieldset/legend; прогресс многошаговых форм (импорт) — `aria-current="step"`.

## 8. Производительность и анимации

### 8.1. Бюджеты

Предупреждение Vite 500 КБ/chunk — не превышать (настроить `build.chunkSizeWarningLimit` не ниже дефолта — не поднимать). Первичный вход (`/login` → `/`): без кода секций. Ленивые маршруты: все `/projects/:id/*` — `React.lazy` по секциям; `@xyflow/react` и `recharts` — только в chunk канваса/дашборда (динамический `import()` в соответствующих шаблонах).

**Факт на `af31b3c`:** ленивые маршруты **не внедрены** — `App.tsx` импортирует все страницы статически; `npm run build` (18.12.2026) даёт один чанк `index-*.js` ≈ 1 720 КБ (gzip 489 КБ) и предупреждение Vite о чанке > 500 КБ. Пункт остаётся открытым (шаги 1–7 его не закрывали; в объём шага 6 входили состояния/права/токены экранов).

### 8.2. Виртуализация

Реестры проекта ограничены серверными лимитами (`limit` в query-параметрах, например `GET /api/projects/{id}/timeline` — лимит 1..2000, по умолчанию 500, `API.md:2353`); виртуализация длинных списков **не вводится** в этом пакете — она станет обоснованной, когда появится серверный сценарий с тысячами строк (обязательство — при вводе: `@tanstack/react-virtual`, пункт «требует согласования» как новая зависимость).

### 8.3. Анимации

Только из §2.6; скелетоны — shimmer 1.2s loop, останавливается при reduced-motion; списки не анимируются построчно (перфоманс и сканируемость).

## 9. План внедрения

Порядок файлов и шаги; «без изменения домена и API» — все шаги касаются только `frontend/` и одного файла документации.

| Шаг | Содержание | Файлы | Риск/примечание | Статус на 18.12.2026 |
|---|---|---|---|---|
| 1. Токены и конфиг | Переменные §2, маппинг §3.1, `tailwind.config.js` §2.8 — включая перевод всех shadcn-ключей `border`, `input`, `ring`, `background`, `foreground`, `primary(+foreground)`, `secondary(+foreground)`, `destructive(+foreground)`, `muted(+foreground)`, `accent(+foreground)`, `popover(+foreground)`, `card(+foreground)` на color-function helper (`var(--X)` без alpha / `color-mix(in srgb, var(--X) calc(<alpha> * 100%), transparent)` при alpha; переменные §3.1 — HEX; §2.8, §3.1) и `control` → `var(--c-border-control)`; `lang="ru"`, title, словарь ролей (Р-6§3). Проверка: в собранном CSS присутствуют alpha-утилиты `bg-destructive/10`, `ring-ring/50`, `hover:bg-primary/80`, `bg-primary/5`, `bg-muted/50`, `bg-input/30` | `src/index.css`, `tailwind.config.js`, `index.html`, `src/api/authDictionary.ts` | Низкий: обратимо, без логики | **Сделано**: `18cbc0e` (шаги 1–2), исправления `5a1320f` (color-mix, `--radius-md`, easing) |
| 2. Шрифт | Импорт Geist в `main.tsx`, fontFamily | `src/main.tsx`, `tailwind.config.js` | Низкий: зависимость уже в lock | **Сделано**: `18cbc0e` (`main.tsx:4` — `import "@fontsource-variable/geist"`) |
| 3. Примитивы | Перегенерация 12 компонентов под v3.4 + skeleton/toast/dropdown-menu/popover/tabs/sheet/form (§4.1), `cn` → `@/lib/utils` (Р-12) | `src/components/ui/*`, `package.json` (devDep shadcn) | Средний: перегенерация может менять классы вызовов — прогон `npm run build` и осмотр экранов | **Сделано** (3а `053f841`, 3б `19dff15`, правки `bebd50b`); `shadcn`/`cn` в `package.json` остаются (Р-12 открыт) |
| 4. Оболочка | Layout: хедер 48px, лента разделов проекта, skip-link, live-регионы, 404-маршрут | `src/components/Layout.tsx`, `src/App.tsx`, `src/pages/NotFoundPage.tsx` | Средний: навигация затрагивает все экраны | **Сделано**: `cc17630`, правки `37c948c` (фокус на тёмном, роль на `<md`, скролл ленты) |
| 5. Ядро экранов (объём Р-3§3) | Реестр/карточка/форма/статусы на: проекты, проект-хаб, вводные, цели, задачи/действия, RFI; паттерн предложений §5.6 ТЗ; замена жёстких цветов (§3.2.2) | `src/pages/{Projects,Project,Premises,Goals,Actions,Rfi}Page.tsx`, соответствующие `components/*` | Средний: по одному экрану за коммит (AGENTS.md «маленькие шаги») | **Сделано**: `fc2c31a`, `b7a35b2`, `cdcb6ea`, `b4bd368`, `0488f45`, `838acb1`; ревью — `frontend-step5-review.md` («частично»), исправления `3e8fc02`, `3d5ab32`, `2b68440`, `ce1d8b1`; повторное ревью `frontend-step5-fix-review.md` |
| 6. Остальные группы | Документы/ревизии, матрица, импорт, этапы/спайн, канвас/время, сущности, админка, вход/верификация | по группам | После приёмки шага 5 | **Сделано** (10 коммитов): `ec472d8`, `069eb43`, `9e6e4d1`, `b375821`, `1458307`, `9425fde`, `806008d`, `1214d73`, `16e5207`, `f3fbd92` |
| 7. Демо-флаг | Маршруты 33-35 за `VITE_ENABLE_DEMO_ROUTES` | `src/App.tsx` | Низкий | **Сделано**: `af31b3c`; добавлен `frontend/.env.example` (значение по умолчанию `false`) |
| 8. Документация | Подъём ТЗ/Спеки до ред. 1.0; `UX_GUIDE.md` (веха 7.1) наследует §2; `ARCHITECTURE.md`/`AGENTS.md` — версии стека (Р-1) | `docs/*` | — | **Сделано**: коммит шага 8 (ТЗ 1.0, Спека 1.0, `UX_GUIDE.md`, версии стека, синхронизация `TASKS`/`CONTEXT`, пометки в 0.2 и отчёте) |

**Требует согласования (по `AGENTS.md:96`):** перенос `shadcn` в devDependencies и отказ от пакета `cn` (Р-12) — изменения зависимостей; `sonner` (Р-8§3) — только если владелец выберет его вместо примитива `radix-ui`; любая будущая виртуализация (§8.2); генератор токенов как скрипт в репо (шаг 6 опционален).

**Не трогается:** домен, API, роли/матрица прав, эндпоинты, `AGENTS.md`-правила кода.

## 10. Критерии приёмки: чек-лист «экран × состояние»

Для каждой строки: группа экранов × состояние — ожидаемый результат. Прогоняется на приёмке каждого шага.

| Экран \ Состояние | Загрузка | Пусто | Ошибка сети/5xx | 401 | 403 | 404 | 422 | Частичные данные |
|---|---|---|---|---|---|---|---|---|
| `/login`, `/verify-email` | кнопки disabled+спиннер | — | баннер+повтор | — | — | — | подсветка полей | — |
| Реестры (проекты, вводные, цели, решения, задачи, RFI, документы, нормы, сущности) | RegistrySkeleton | EmptyState+действие | строка-баннер+«Повторить» | → /login (refresh) | скрыть действия заранее; при прямом вызове — «Нет доступа» | «Объект не найден» | поля формы | — |
| Карточки (проект, вводная, цель, RFI, этап) | CardSkeleton | «Сущность не найдена»→выход | ErrorState на блоке | → /login | «Нет доступа» | «Объект не найден» | — | блоки независимы (ТЗ §5.5) |
| Канвас | ChartSkeleton | «Структура пуста — создайте первую цель» | панель ошибок+список-альтернатива | → /login | «Нет доступа» | 404-экран | — | узлы без данных показывают «нет данных» |
| Дашборд этапа (burn-up, health) | ChartSkeleton | «Этап без данных К3/К4/К5» + причина | health-панель показывает недоступность СОД; кнопки disabled | → /login | «Нет доступа» (спайн-действия — GIP/ADMIN) | «Этап не найден» | разбор исходов sync (ТЗ §6.9) | каждый блок самостоятелен |
| Админка LLM | скелетон | «Настройки не заведены» | баннер | → /login | 403→редирект на `/` (AdminRoute) | — | поля | статус/провайдеры независимы |
| Импорт Excel | шаг-индикатор | «Файл не выбран» | баннер шага | → /login | 403 на confirm (OBSERVER) | — | разбор `detail` | предпросмотр до записи |
| Дифф ревизии | скелетон строк diff | «Изменений нет» | ErrorState+повтор | → /login | «Нет доступа» | «Ревизия не найдена» | — | пары «было/стало» независимы |
| Любой экран × `prefers-reduced-motion` | — | — | — | — | — | — | — | анимации отключены (§8.3) |
| Любой экран × клавиатура | skip-link первый; обход полный; Escape+возврат фокуса | — | — | — | — | — | — | фокус на результате мутации |

Числовой приёмочный минимум шага 5 (ядро): все 6 экранов ядра проходят строки таблицы выше; греп-гейт §3.2.2 и критерии ТЗ-1…ТЗ-13 из §10 ТЗ зелёные; `npm run build` и `npm test` зелёные.

**Факт на `af31b3c` (перепроверено 18.12.2026):** `npm run build` — успешно (один чанк `index-*.js` ≈ 1 720 КБ, предупреждение Vite > 500 КБ — открытый пункт §8.1); `npm test` — 10/10 (`tests/timeline-layout.test.ts`); `npm run lint` (oxlint) — 0 ошибок, 12 предупреждений; греп-гейт §3.2.2 — совпадения только в `CanvasDemoPage.tsx` (13), `SkeletonDemoPage.tsx` (29), `TimelineDemoPage.tsx` (14), в остальном `src` — 0; отдельного assertive-региона нет (§7.3 — открытый пункт). Браузерный прогон чек-листа в этой сессии не выполнялся (статическая проверка по коду и сборке).

---

*Конец Спеки ред. 1.0 (изменения против 0.2 — актуализация под реализацию шагов 1–7, статусы шагов, ссылки на код; §1.5 ТЗ).*
