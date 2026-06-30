# Reflection — шаблон

Файл: `Reflections/<slug>.md`. Slug совпадает со slug плана.

```markdown
---
slug: <slug>
plan: Plans/<slug>.md
status: ready-for-review | reviewed | needs-rework
written-at: 2026-04-27
written-by: agent
---

# Reflection: <Title>

## TL;DR
2-3 предложения. Что сделано, что важно для ревьюера.

## Verification Criteria — что прошло

Скопируй критерии из плана и проставь актуальный статус.

- [x] `POST /api/subscribe` с валидным email → 201, запись в БД
  Проверено: tests/subscribe.test.ts:12, ручной запрос curl
- [ ] `POST /api/subscribe` с дублём → 409, без дубля в БД
  **Не пройден.** Текущая реализация возвращает 200 в обоих случаях. См. «Стрёмные места» #1.
- [x] Аналитика: `signup_completed` пишется в `events`-таблицу
  Проверено: SQL `SELECT * FROM events WHERE event_name='signup_completed' ORDER BY id DESC LIMIT 5`

## Изменения

### Файлы
```
contracts/types.ts        +12  -2
logic/subscribe.ts        +45  (new)
scripts/subscribe.ts      +28  -10
tests/subscribe.test.ts   +56  (new)
mocks/user.ts             +8   -0
```

### Коммиты
- `abc1234` feat: subscribe endpoint logic + executor
- `def5678` test: subscribe edge cases
- `ghi9012` chore: events.md contract

## Чеклист «сделано ли»

| # | Пункт | Статус | Детали |
|---|-------|--------|--------|
| 1 | Автотесты | ✓ | `bun test tests/subscribe.test.ts` — 5 пройдено |
| 2 | Линтер | ✓ | `bun run validate-layers` — clean |
| 3 | Изоляция бизнес-логики | ✓ | `logic/subscribe.ts` чистая, тесты не требуют БД/сети |
| 4 | Мок-режим UI | n/a | задача чисто бэкенд |
| 5 | Ручной чеклист | partial | прошёл happy path, edge case с дублем не успел |
| 6 | Playwright | n/a | задача чисто бэкенд |
| 7 | Аналитика | ✓ | событие `signup_completed`, контракт в `contracts/events.md`, виден в Metabase question #42 |
| 8 | Error logging | ✓ | catch пишет в `subscribe.errors`, алерт уходит в канал `#alerts` |
| 9 | Документация | partial | CLAUDE.md обновлён, README — нет |

Используй `✓` / `partial` / `not done` / `n/a`. `n/a` обязательно с обоснованием.

## Стрёмные места

Места, где агент сомневается. Каждое — что именно стрёмно + почему + как проверить.

### 1. Idempotency check может race-нуть
В `executor.ts:34-40` SELECT и INSERT не в одной транзакции. Под нагрузкой два конкурентных запроса с одним idempotency_key могут оба пройти SELECT и оба INSERT — нарушит UNIQUE с ошибкой 500.
**Как проверить:** прогнать `tests/subscribe.test.ts` с параллельностью >1. Сейчас тест последовательный.

### 2. Адаптер для Stripe не покрыт тестами в stage
`integrations/payments_stage.ts:12` возвращает hardcoded mock invoice. Не уверен, что mock соответствует реальной форме ответа Stripe — если форма отличается, code consumer упадёт в продакшне, а в тестах не заметим.

## Подсказки ревьюеру

Конкретные места, на которые посмотреть глазами кодекса:

- **Открой** `logic/subscribe.ts:23-45` — проверь, что pure (нет fetch/db клиентов).
- **Запусти** `bun test tests/subscribe.test.ts --concurrency 4` — должны падать на race из «Стрёмные места #1».
- **Сверь** `contracts/events.md` с реальной записью в БД (SELECT выше) — поля совпадают?
- **Проверь** канал алертов `#alerts` за последние 5 минут — есть тестовые алерты от `force_error=1` запроса?

## Кандидаты в проектные знания (для knowledge-скилла)

После reviewed-статуса архивист извлечёт это в `Knowledge/`. Каждый пункт — одна строка-инсайт + предложенный путь.

- **Idempotency требует одной транзакции SELECT+INSERT.** Knowledge/idempotency-pattern.md (обновить — добавить раздел про race condition).
- **Stripe stage adapters: формат ответа должен покрываться e2e**, не только unit. → Knowledge/adapter-testing.md (новая статья).

## Review (заполнит ревьюер или агент после ревью)

> *Пусто до ревью.*

## Follow-ups (если ревью требует правок)

> *Пусто до ревью.*
```

## Принципы

- **Конкретика везде.** Ссылки на файлы со строками, команды, SQL-запросы. Никаких «обновил тесты», «всё работает».
- **`n/a` нельзя без обоснования.** Если Playwright не нужен — напиши почему.
- **Стрёмные места обязательны.** Если правда всё чисто — напиши «нет стрёмных мест, обоснование: …». Пустота = недоверие у ревьюера.
- **Кандидаты в знания — отделимые от задачи.** Пиши то, что переживёт эту задачу: паттерны, грабли, найденные инварианты. Не пиши «как я починил баг #123».

## Размер

Ориентир — одна страница экрана. Если рефлексия больше — задача была слишком крупной, надо было разбивать на план +1.
