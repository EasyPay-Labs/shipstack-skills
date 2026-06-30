---
name: harness-planning
description: Планирование разработки backend-сервисов, workflow-автоматизаций,
  веб- и mobile-приложений по принципам harness engineering. Создаёт Plans/<slug>.md
  и привязывает к пунктам в BACKLOG.md внутри проекта. Каждый план обязательно покрывает
  тестирование (auto, lint, изоляция бизнес-логики, мок-режим UI, ручной чеклист, e2e),
  аналитику (events-таблица + интерфейс просмотра для проектов с внешними юзерами),
  логирование ошибок + алертинг, verification criteria. **Adversarial review loop**:
  автоматически готовит сообщения для внешнего ревьюера (codex / другая модель) после
  создания плана, после правок плана, после имплементации, после фиксов прошлого ревью —
  не дожидаясь просьбы пользователя. Шаблон в references/codex-review-template.md.
  Используй когда пользователь просит "план", "спланируй", "CLAUDE.md", "contracts",
  "инструкция для агента", "новая задача", "добавить фичу", "бэклог", "ревью кодексу",
  "отправь на ревью". Также при упоминании harness engineering, context engineering.
  После выполнения плана — делегирует в task-reflect.
---

# Harness Planning — от бизнес-требований к агент-ready плану

## Когда использовать

Пользователь просит спланировать техническую работу И хочет, чтобы AI-агент мог выполнить план автономно или с минимальным контролем.

---

## Артефакты в проекте

Каждый план оставляет след в репозитории — это и есть «трекинг», который ищет пользователь. Никаких внешних борд: всё в git, читается человеком и агентом.

```
project/
├── CLAUDE.md              # как и раньше: contracts, anti-patterns
├── KNOWLEDGE.md           # архивист
├── BACKLOG.md             # локальный список задач (markdown с чекбоксами)
├── Plans/<slug>.md        # план задачи (этот скилл создаёт)
├── Reflections/<slug>.md  # рефлексия после выполнения (скилл task-reflect)
├── contracts/
└── Knowledge/
```

Шаблоны:
- [plan-template.md](references/plan-template.md) — структура плана
- [backlog-template.md](references/backlog-template.md) — структура BACKLOG

Имя файла плана — `<slug>.md`, slug в kebab-case описывает суть (`stripe-webhook-retry`). Дата в frontmatter, не в имени. Reflection использует тот же slug — `Reflections/<slug>.md`.

---

## Принципы

### Harness Engineering (обязательные)

**1. Context Engineering** — агент знает только то, что в контексте.

Знания из Slack, из головы, из прошлых разговоров — для агента не существуют. Обязательные артефакты:
- `contracts/types.ts` — enum-ы, интерфейсы запросов/ответов, конфиг-типы
- `contracts/db.md` — таблицы, колонки, типы, constraints, индексы, инварианты
- `CLAUDE.md` — оглавление: ссылки на contracts, шаблон кода, файловая структура, anti-patterns

Типы объявляются ОДИН раз в contracts. Скрипты импортируют, не дублируют. Если агент может написать два разных варианта и оба "правильные" — contracts недостаточно конкретны.

**2. Verification Loops** — правила, записанные текстом, нарушаются. Проверяемые автоматически — соблюдаются.

Форма зависит от стека: статический линтер (backend), evaluation webhook (workflow-движок), тест (фронтенд). Каждое правило = конкретная проверка с error message из трёх частей: что не так + как починить + где пример.

**3. Entropy Control** — contracts расходятся с реальностью за дни.

Периодическая сверка: schema drift (contracts vs БД), script inventory (CLAUDE.md vs файлы), enum drift (types vs данные). Для простых задач — ручной чекпоинт, для крупных — cron-скрипт.

### Архитектурные (применяй для stateful бэкендов)

**4. Layer Separation** — бизнес-логика в чистых функциях (`logic/`), entry points — тонкие обёртки (auth → read → logic → write → respond). logic/ не импортирует DB, API, конфиги — принимает данные, возвращает решения. Тестируется без инфры.

Для других стеков принцип адаптируется: workflow-движок — swim lanes (main/evaluation/error), фронтенд — components vs hooks/stores.

**5. Idempotency** — каждый write-endpoint принимает `idempotency_key`. На дубликат — return success, не ошибку. Формат: `{action}:{entity_id}:{qualifier}:{nonce}`. Хранится в event log с UNIQUE constraint.

Критично для бэкендов с финансовыми операциями. Для фронтенда и workflow-автоматизаций — опционально.

**6. Side Effects на периферии** — logic/ возвращает `Command[]` (credit, debit, notify). Отдельный executor выполняет внутри транзакции. Единственное место для записей, единственное место для idempotency checks.

Детали реализации бэкенд-паттернов — в `references/backend-patterns.md`.

---

## Процесс (7 шагов)

### 0. Knowledge pre-flight scan (обязательно)

**Перед составлением плана прочитай проектный `KNOWLEDGE.md` и подтяни релевантное.** Это снимает риск «наступил на грабли, которые мы уже описали неделю назад».

Алгоритм:
1. **Открой `KNOWLEDGE.md`** в корне проекта (если есть). Прочитай секцию `## Index` целиком — это карта статей с тегами и одной фразой описания каждой.
2. **Выдели 3-7 ключевых тем** из формулировки задачи. Примеры:
   - «webhook retry для Stripe» → теги: `webhook`, `idempotency`, `stripe`, `retry`, `race-condition`
   - «миграция БД с новыми колонками» → теги: `db`, `migration`, `ddl`, `backfill`, `schema-drift`
   - «новый bot endpoint» → теги: `bot`, `backend`, `auth`, `state-machine`
3. **Найди матчи** в Index по тегам и заголовкам. Если совпадений мало или нет — Grep по `Knowledge/` директории на ключевые слова. Часто всплывают anti-pattern-ы и gotcha из похожих задач.
4. **Прочитай найденные статьи** (или хотя бы первый абзац — TL;DR). Запиши в черновик плана секцию **«Prior knowledge / гречи»** с буллетами:
   ```
   - [Knowledge/jsonb_cas_in_memory_refresh.md] CAS-флаг затирается full-replace'ом session_data → читай ДО executeResult
   - [Knowledge/bot_dual_exit_helper.md] Финальное действие в двух exit point'ах → extract в pure helper, не дублируй inline
   ```
5. **Найди похожие прошлые рефлексии**: `Reflections/*.md` со схожим slug или темой — там часто описаны грабли которые избежали или на которые наступили.
6. **Если ничего релевантного не нашлось** — напиши в плане «Knowledge scan: нет релевантных статей для тегов [X, Y, Z]». Это явный сигнал ревьюеру и пользователю что pre-flight был сделан, а не забыт.

**Принцип:** ни одна статья из Knowledge не должна быть «забытой при планировании». Если статья есть — она должна попасть либо в раздел «Prior knowledge», либо в anti-patterns CLAUDE.md, либо стать тестом в verification criteria.

**Cross-проектный поиск (опционально):** если задача затрагивает кросс-проектную тему (платежи, боты, бэкенд-паттерны) — посмотри в KNOWLEDGE.md соседних проектов: знание из одного продукта часто экономит раунд в соседнем.

### 0.5 Project baseline check (обязательно для Standard / Full)

**Прогони чеклист [project-baseline.md](references/project-baseline.md) по репо ДО составления плана.** Per-task планирование не создаёт project-level контур: репо растёт задачами и никогда не получает валидаторы/CI/hooks, если их не требовать явно (типичный кейс — money-ledger репозиторий с пятью воркерами и нулём валидаторов, при том что в соседнем сервисе был полный контур).

Каждый missing пункт чеклиста (валидаторы, тесты+канонический запуск, CI, pre-push hook, deploy gate, contracts/, рантайм-алертинг, секрет-гигиена):
- либо включается **bootstrap-workstream'ом в план** (предпочтительно),
- либо фиксируется **явным n/a с ack пользователя** + пунктом в BACKLOG.

**Перманентный n/a запрещён для репо с деньгами или продом.** «Линтер: n/a — нет валидаторов» в таком репо — не обоснование, а сигнал bootstrap'ить.

### 1. Scope

Определи:
- Что строим (endpoints, скрипты, страницы, workflows)
- Стек (backend-сервис, workflow-движок, фронтенд, комбинация)
- Размер задачи (см. Sizing ниже)
- Внешние системы (БД, API, Telegram, Stripe)
- Есть ли внешние пользователи? (если да — аналитика обязательна)

### 2. Backlog hookup

- Если в проекте нет `BACKLOG.md` — создай по [backlog-template.md](references/backlog-template.md).
- Найди или создай пункт в BACKLOG, к которому относится задача. Slug пункта совпадает со slug плана.
- В пункте проставь ссылку на план (даже если файла плана ещё нет — поставь будущий путь): `Plans/<slug>.md`.

### 3. Contracts

Написать contracts ДО кода. Содержание зависит от стека:

| Стек | contracts/types | contracts/db.md | Другое |
|------|----------------|-----------------|--------|
| Backend-сервис | enum-ы, интерфейсы, Command types | Таблицы, constraints, индексы | — |
| Workflow-движок | JSON-структура payload-ов | Используемые credentials/resources | Описание workflow nodes |
| Фронтенд | Component props, API response types | — | Component tree, routing |
| TG Mini App | Bot commands, callback data types | — | Screens, navigation flow |

Если у проекта внешние пользователи — добавь `contracts/events.md` (см. [analytics.md](references/analytics.md)).

### 4. Plan файл

Создай `Plans/<slug>.md` по [plan-template.md](references/plan-template.md). Шаблон сам перечислит обязательные секции:
- Контекст / объём / контракты
- Архитектура (изоляция бизнес-логики, side effects, idempotency)
- Тестирование: автотесты, линтер, изоляция, мок-режим, ручной чеклист, Playwright
- Аналитика *(обязательно для проектов с внешними пользователями)*
- Логирование ошибок (`{schema}.errors` + канал алертов)
- Verification Criteria
- Документация
- Порядок реализации

Если секция не применима — оставь её и напиши `n/a — обоснование`. Удалять нельзя: ревьюер должен видеть, что это решение, а не забывчивость.

### 5. Agent-ready CLAUDE.md

Обнови (или создай) CLAUDE.md проекта:
1. "Read before you code" — ссылки на contracts и текущий план
2. Файловая структура — что где лежит
3. Шаблон кода — копируемый и рабочий
4. Anti-patterns — "вот так НЕ надо" с объяснением why
5. Ссылки на reference скиллов (для HOW-инструкций)

### 6. Verification Criteria (Spec-driven)

Каждая спецификация должна отвечать на вопрос: **«Как я пойму, что это сделано?»**

До начала кодинга определи для каждого компонента:

| Что проверяем | Формат критерия | Пример |
|---------------|----------------|--------|
| Endpoint работает | Сценарий: запрос → ожидаемый ответ | `POST /pay {amount: 100}` → `{status: "success", tx_id: "..."}` |
| Workflow корректен | Артефакт: webhook возвращает правильный payload | Тестовый запрос в workflow-движок → JSON с полями X, Y, Z |
| UI отображается | Сценарий: пользователь делает X → видит Y | Открыть /dashboard → видно 3 карточки с метриками |
| Интеграция связана | e2e проверка: от входа до результата | Telegram команда /start → бот отвечает приветствием |
| Аналитика пишется | После действия событие в `events`-таблице | `cta_click` с `properties.cta='subscribe'` после клика |

**Плохие критерии** (не используй):
- «Должно работать корректно» — не проверяемо
- Unit-тесты как единственная проверка — слишком хрупкие
- «Код чистый» — субъективно

Спецификация — живой документ. По ходу реализации verification criteria обновляются: появляются edge cases, уточняются сценарии. Финальная спецификация = документация к реализации.

---

## Adversarial review loop — обязательно для standard и full задач

Текстовый ревью одной модели = слабая верификация: автор и ревьюер мыслят одинаково и пропускают одни и те же дыры. Решение — **независимый ревьюер на другой модели** (codex / GPT / другой Claude-агент). Опыт показывает 1-3 P1 + 2-5 P2 за раунд, даже после внутренней проверки.

### Когда отправлять на adversarial review

**Автоматически, не дожидаясь просьбы пользователя**, после каждого из этих событий:

| Событие | Тип ревью |
|---------|-----------|
| План создан (Standard / Full размер) | **pre-impl review** плана |
| Substantive правка плана (новые контракты, поменялась архитектура) | **pre-impl review** дельты |
| Имплементация завершена, тесты/линтер зелёные | **post-impl review** кода |
| Закрыты findings прошлого раунда | **post-fix review** (точечная верификация diff'а) |
| Ship-decision (последний gate перед `/ship`) | **ship-readiness review** |

Не ждать пока пользователь скажет «отправь codex». Если есть changes → есть message.

### Как отправлять — скилл `codex-review`

**Дефолт — скилл `codex-review`** (автоматизирует весь цикл): собирает план + contracts + git diff, вызывает `codex exec` напрямую через установленную локально CLI и ChatGPT-подписку, резюмирует сессию через `codex_session_id` в frontmatter плана, парсит findings (P1/P2/P3) и verdict, обновляет changelog в плане, печатает structured отчёт в чат.

```bash
python ~/.claude/skills/codex-review/scripts/codex_review.py \
  --plan <project>/Plans/<slug>.md \
  --round <pre-impl|post-impl|post-fix|ship-readiness>
```

См. `~/.claude/skills/codex-review/SKILL.md` для деталей. Многораундовые ревью одного плана автоматически продолжают codex-сессию — не нужно копировать историю руками.

**Manual copy-paste — fallback** когда скилл недоступен:
- `codex` CLI не установлен или сломалась авторизация
- Rate limit от ChatGPT-подписки и нужно отправить через GPT-чат вручную
- Пользователь явно попросил «дай мне сообщение, я сам отправлю»
- Ревью на другую модель (не Codex)

В fallback-режиме — следуй секции «MANDATORY: вывести копируемое сообщение в чат» ниже.

### Формат сообщения для ревьюера

Сообщение **самодостаточно** — ревьюер не видит истории чата. Включает:

1. **Контекст проекта** (1-2 абзаца): что строим, стек, существующие паттерны
2. **Что в этом раунде ревью** — pre-impl плана / post-impl кода / post-fix / ship-readiness
3. **Краткая история** — какой это раунд, что нашли в прошлых, что закрыто
4. **Артефакты** для ревью — пути к плану, контрактам, ключевым файлам реализации
5. **Конкретные вопросы / open issues** — где сам сомневаюсь, что просить проверить особо
6. **Verification status** — что у меня уже зелёное (тесты/линтер/format/migration applied)
7. **Format вывода** — список блокеров (P1/P2/P3, file:line, rationale) + verdict (ship / block / soft-block)

Шаблон сообщения хранится в `references/codex-review-template.md`.

### MANDATORY (fallback): вывести копируемое сообщение в чат

Применимо **только когда скилл `codex-review` недоступен** (см. выше). По умолчанию ревью идёт через скилл и сообщение в чат не нужно — Claude сразу покажет findings и verdict.

Если fallback на ручной режим: после ревью-триггерного события (план создан / план существенно правлен / имплементация готова / fix-раунд закрыт / ship-readiness) — вывести **полное self-contained сообщение в чат пользователя одним fenced-блоком**, готовым к копированию одной кнопкой.

**Правила вывода:**
- Один code-fence на сообщение. Если сообщение содержит markdown с тройными backticks — обернуть в **четыре** backticks (` ```` `) или больше. Никогда не разбивать на несколько блоков «потому что длинно» — пользователь должен скопировать одной кнопкой.
- Язык fence — `markdown` (для подсветки и читаемости).
- **Не сокращать** ради экономии чата. Сообщение для ревьюера, не для пользователя — full context критичен.
- Над блоком — одна строка-заголовок: «Копируемое сообщение для codex (round N)».
- Под блоком — одна строка с подсказкой куда вставить (например: «Вставь в codex-чат / новый Claude Code / GPT-задачу. Жди findings-список.»).
- Не спрашивать «отправить?» — выводить автоматически. Это **дефолт после создания/правки нетривиального плана**, а не опция.

**Когда не выводить:**
- Quick-задачи (1-2 файла, известный паттерн) — для них adversarial review необязателен по cadence-правилам.
- Чисто-текстовые правки в плане (опечатки, переименования) — нет changes → нет message.

**Anti-pattern:** сохранить handoff в файл и закончить ответ строкой «копируй секцию X из плана». Пользователь не должен **искать** что копировать — оно уже в чате одним блоком.

### Cadence-правила

- **0 P1/P2 за два раунда подряд** → ship-readiness ack, можно `/ship`. Один зелёный раунд недостаточен — мог быть пропуск.
- **Каждый раунд закрывает все P1/P2 предыдущего** перед отправкой следующего. Не накапливать долг.
- **P1 блокирует ship**, P2 откладывается в backlog только с явным product-апрувом пользователя (с записью в reflection).
- **Каждый revision плана получает changelog-блок** в секции «Codex review handoff → Уже отработанные блокеры». Ревьюер видит, что было исправлено и не возвращается.
- **Iteration cap (по умолчанию):** P1 — без лимита, P2 — максимум 3 post-fix раунда, P3 — игнор (Codex не возвращает). Cap исключает «вылизывание naming/docs» в десятый раз. Override через `--policy strict|all` или frontmatter плана `iteration_policy:`. Подробнее — `codex-review/SKILL.md` → Iteration Policy.

### Жизненный цикл ревью в плане

```
status: planning
  → pre-impl review #1 (вернул 5 findings)
  → revision 1 changelog в плане (закрыто 5)
  → pre-impl review #2 (вернул 3 findings)
  → revision 2 changelog (закрыто 3)
  → pre-impl review #3 (0 findings = ack плана)

status: in-progress (имплементация)
  → tests/lint зелёные

status: ready-for-review
  → post-impl review #1 (вернул 4 findings)
  → fix + revision 4 changelog
  → post-fix review #2 (0 findings = ship-ready)

status: done после /ship
```

---

## После выполнения — task-reflect

Когда план реализован (status: `in-progress` → `ready-for-review`):

1. Запусти скилл `task-reflect` — он создаст `Reflections/<slug>.md` по шаблону, заполнит «что было запланировано / что реально сделано / стрёмные места / чеклист».
2. Reflection самодостаточен: его можно скопипастить в codex (или другой ревьюер на иной модели) с одной строчкой «сделай ревью». **Но** для крупных задач reflection — это материал для финального ship-readiness review, не первого. Первый post-impl review должен пройти ДО создания reflection (rеflection включает результаты ревью как часть «что сделано»).
3. После прохождения всех ревью — статус плана `done`, пункт в BACKLOG переезжает в `Done`, знания из reflection извлекаются в `Knowledge/`.

Скилл планирования сам не пишет код и не пишет рефлексию. Его задача — оставить артефакты, по которым кодинг и ревью пройдут детерминированно.

---

## Sizing

| Размер | Признаки | Артефакты |
|--------|----------|-----------|
| **Quick** | 1-2 скрипта, нет новых таблиц, известный паттерн | Обновить contracts + задача в CLAUDE.md |
| **Standard** | 3-6 endpoints, новые таблицы, кросс-сервисное | contracts/ (types + schema) + CLAUDE.md + порядок реализации |
| **Full** | Новый домен, 10+ endpoints, несколько стеков | contracts/ + validators + CLAUDE.md + stack references |

---

## Stack Delegation

Скилл планирует ЧТО делать. Для HOW — делегируй к существующим скиллам.

| Стек / тема | Reference (внутри этого скилла) | Делегировать к |
|-------------|---------------------------------|---------------|
| Plan-файл | `references/plan-template.md` | — |
| BACKLOG | `references/backlog-template.md` | — |
| Project baseline | `references/project-baseline.md` (контур репо: валидаторы, CI, hooks, deploy gate) | — |
| Аналитика | `references/analytics.md` | твой скилл записи событий / error-catching |
| Мок-режим UI | `references/mock-mode.md` | `frontend-design`, `webapp-testing` |
| Backend-паттерны | `references/backend-patterns.md` (прочитай перед планированием) | твой backend-/деплой-скилл |
| Adapters (prod/stage) | `references/adapter-pattern.md` (prod/stage isolation) | твой staging-скилл |
| Frontend / Mini App | — | `frontend-design` (UI), `webapp-testing` (e2e) |
| Website | — | `frontend-design` (дизайн), `shadcn` (компоненты), `webapp-testing` (тесты) |
| Reflection | — | `task-reflect` (после выполнения крупной задачи) |
| Adversarial review | `references/codex-review-template.md` (fallback шаблон) | `codex-review` (автоматизированный pre-impl / post-impl / post-fix / ship-readiness, frontmatter session_id, парсинг findings) |

Перед генерацией плана: прочитай reference стека (если есть) + SKILL.md делегируемых скиллов. Не дублируй их содержимое в плане.

---

## Completeness Check

Перед отдачей плана проверь:

1. **Plan-файл** создан в `Plans/<slug>.md`, slug совпадает с пунктом в `BACKLOG.md`?
2. **BACKLOG.md** содержит пункт со ссылкой на план?
3. **Contracts** покрывают все сущности и их отношения?
4. **CLAUDE.md** содержит "read before you code" + файловую структуру + anti-patterns?
5. **Порядок** реализации определён (contracts → logic/tests → entry points → validators → analytics → UI/mock → playwright)?
6. **Verification**: как проверить соответствие кода contracts? (линтер, тест, ручной чеклист)
7. **Verification Criteria**: для каждого компонента есть конкретный ответ на «как я пойму что это сделано?» (сценарий → результат)?
8. **Delegation**: для каждого стека есть ссылка на reference или скилл?

### Тестирование (обязательно)

9. **Автотесты**: где лежат, какая команда, что покрывают?
10. **Линтер**: какие правила должны проходить (имена правил из validators)?
11. **Изоляция бизнес-логики**: чистые функции в `logic/`, тесты не требуют сети/БД?
12. **Мок-режим интерфейсов** *(если есть UI)*: способ включения, минимум 4 сценария (default/empty/error/loading), переключение в api client (не в компонентах)? См. [mock-mode.md](references/mock-mode.md)
13. **Ручной чеклист**: что прокликать перед merge?
14. **Playwright** *(если есть UI)*: e2e сценарии описаны, либо явно обоснован отказ?

### Аналитика (обязательно для проектов с внешними пользователями)

15. **События**: контракт в `contracts/events.md` (имя, поля, триггер)?
16. **Таблица**: схема + индексы описаны?
17. **Запись**: через единый helper (`track()` / `logEvent()`), не дублируется?
18. **Интерфейс просмотра**: BI-question (Metabase/Superset) / страничка / wiki-страница со SQL?
См. [analytics.md](references/analytics.md)

### Для stateful бэкендов (дополнительно)

19. logic/ слой определён — чистые функции без side effects?
20. Write endpoints принимают idempotency_key?
21. Записи идут через executor, не напрямую?
22. Layer boundaries проверяются линтером?
23. **Error logging**: каждый entry point пишет ошибки в `{schema}.errors` из catch-блока + алерт в канал (Slack/Telegram/email)? (многие workflow-движки ловят ошибки автоматически через error-handler; кастомные backend-скрипты — НЕТ, нужен явный INSERT)

### Project baseline (обязательно для Standard / Full)

24. **Baseline репо проверен** по [project-baseline.md](references/project-baseline.md)? Каждый missing пункт → bootstrap-workstream в плане ИЛИ явный n/a с ack пользователя + пункт в BACKLOG?
25. **Для репо с деньгами/продом**: перманентного n/a по валидаторам/CI/hooks нет — bootstrap включён или запланирован с датой?

### Adversarial review (обязательно для Standard / Full)

26. **Pre-impl review**: после создания плана и контрактов отправлен ли план на ревью внешнему ревьюеру (codex / другая модель)? Сообщение собрано по `references/codex-review-template.md`?
27. **Копируемое сообщение в чат**: handoff-блок выведен **в чат пользователя одним fenced-блоком** (markdown, кнопка copy), а не только сохранён в `Plans/<slug>.md`? Пользователь не должен искать что копировать.
28. **Revision changelog**: каждый раунд ревью оставил блок в плане (`Codex review handoff → Уже отработанные блокеры`)?
29. **Post-impl review**: после реализации (тесты/линтер зелёные) отправлен ли код на ревью? **До** создания reflection.
30. **Post-fix review**: после закрытия findings прошлого раунда отправлен ли diff на verification? Не накапливать долг.
31. **Ship-readiness**: 0 P1/P2 за два раунда подряд получено перед `/ship`?

### Shared module change rule

When planning changes to shared modules (`utils/`, `integrations/`, `contracts/`):
1. Grep all importers: `grep -r "from.*<module>" src/ -l`
2. Include ALL importers in the change plan — not just the files you need to modify
3. If the shared module signature changes, every caller MUST be updated in the same deploy
4. After deploy, smoke-test every affected endpoint

This prevents the class of bugs where a shared module changes signature but some callers are left on the old version.
