# Аналитика — обязательное в проектах с внешними пользователями

Если у проекта есть пользователи снаружи команды (партнёры, клиенты, посетители сайта) — каждое значимое действие пишется в таблицу событий, у таблицы есть лёгкий интерфейс просмотра.

Принцип: **события без интерфейса = не существуют**. Если их нельзя посмотреть за 30 секунд — никто не будет смотреть.

## Что считается «значимым действием»

- Открытие страницы / экрана (page_view)
- Клик по CTA / кнопке (cta_click)
- Отправка формы (form_submit)
- Старт/завершение флоу (flow_started / flow_completed)
- Ошибка в UI (ui_error)
- Платёж / создание подписки (payment_initiated / payment_succeeded / payment_failed)

Технические события (cron-тики, internal calls) — в `errors` / технические логи, не сюда.

## Схема таблицы

Минимум:

```sql
CREATE TABLE {schema}.events (
  id BIGSERIAL PRIMARY KEY,
  event_name TEXT NOT NULL,
  user_id TEXT,                    -- может быть NULL для анонимных
  session_id TEXT,
  properties JSONB DEFAULT '{}',
  created_at TIMESTAMPTZ DEFAULT NOW(),
  source TEXT NOT NULL             -- 'web' | 'tg-mini-app' | 'api' | 'webhook'
);

CREATE INDEX events_name_created ON {schema}.events (event_name, created_at DESC);
CREATE INDEX events_user_created ON {schema}.events (user_id, created_at DESC);
CREATE INDEX events_props_gin ON {schema}.events USING GIN (properties);
```

## Контракт событий

В `contracts/events.md` — список всех событий с типами полей:

```markdown
## events.signup_started
Триггер: пользователь открыл /signup
Поля:
- referrer: string
- utm_source: string | null
- experiment_variant: string | null

## events.signup_completed
Триггер: успешное создание аккаунта
Поля:
- user_id: string
- signup_method: 'email' | 'oauth-google' | 'oauth-apple'
- duration_ms: number  // от signup_started
```

Без этого контракта аналитика разрастается мусором: одно и то же событие пишется под разными именами, поля непредсказуемы.

## Запись событий

### Frontend / Mini App

```typescript
// utils/track.ts
export async function track(eventName: string, properties: Record<string, unknown> = {}) {
  await fetch('/api/track', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      event_name: eventName,
      properties,
      session_id: getSessionId(),
      source: 'web',
    }),
  });
}
```

Endpoint `/api/track` — entry point с минимальным auth (rate limit + анти-спам), пишет в `events`-таблицу. Не в logic/, не в executor — это телеметрия, не бизнес-логика.

### Backend

```typescript
// utils/events.ts
export async function logEvent(client: Client, event: {
  event_name: string;
  user_id?: string;
  properties?: Record<string, unknown>;
  source: string;
}) {
  await client.queryObject(`
    INSERT INTO ${schema}.events (event_name, user_id, properties, source)
    VALUES ($1, $2, $3, $4)
  `, [event.event_name, event.user_id ?? null, JSON.stringify(event.properties ?? {}), event.source]);
}
```

Вызывается из entry point после успешной операции. Не оборачивай в транзакцию с бизнес-логикой — пусть event log падает независимо, не блокируя основной флоу.

## Интерфейс просмотра — обязателен

Один из вариантов (выбирается под проект):

| Вариант | Когда подходит |
|---------|---------------|
| **BI-question** (Metabase/Superset) | У проекта уже есть BI-инструмент. Создать SQL question + дашборд с базовыми воронками |
| **Wiki page с готовыми SQL** | Команда читает SQL, нет BI. Страница с шаблонами запросов |
| **Простая страница `/admin/events`** | Нет ни того ни другого. Минимальный UI: фильтр по event_name + дате, список последних 1000 |

Без интерфейса аналитика бесполезна — данные пишутся, никто не смотрит. Pull-модель (зайти в BI) или push (еженедельный отчёт в командный чат) — не важно, важно что просмотр занимает < 30 секунд.

## Чек-лист в плане

- [ ] Контракт событий описан в `contracts/events.md`
- [ ] Таблица создана с индексами
- [ ] Запись событий идёт через `track()` / `logEvent()`, не дублирует код
- [ ] Создан минимум один интерфейс просмотра (BI-question / страница / wiki)
- [ ] Базовая воронка задокументирована (что считаем успехом флоу)

## Anti-patterns

- **События с произвольными именами**: `button_clicked_v2`, `user_did_thing` — без контракта в `events.md`. → Все имена snake_case, согласованы со схемой и зафиксированы в contracts.
- **Запись из бизнес-логики через executor**: события не должны блокировать транзакцию. → Отдельный helper `logEvent`, вызывается после COMMIT.
- **Поля внутрь properties без типов**: `properties: { foo: "bar", x: 1 }` без описания. → contracts/events.md фиксирует поля каждого события.
- **Нет интерфейса**: «потом сделаем дашборд». → Минимальный интерфейс — часть плана, не отдельная задача.
