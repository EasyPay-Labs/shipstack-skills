# Backend Patterns — Stack Reference

Паттерны для stateful-бэкендов (serverless-функции, Node/Deno-сервис, любой
runtime с доступом к БД). Принципы стек-агностичны — примеры на TypeScript +
PostgreSQL, переноси на свой язык/БД 1:1.

## Script Template (entry point)

Тонкая обёртка: auth → read state → call logic → execute side effects → respond.

```typescript
import { Client } from "<your-postgres-client>";

export async function main(
  conn: DbConfig,            // из секрет-стора / env, не хардкод
  // ... typed arguments ...
): Promise<ApiResponse<ResultType>> {
  const client = new Client(conn);
  await client.connect();
  try {
    // business logic (delegируется в logic/, см. ниже)
    return { success: true, /* data */ };
  } catch (e) {
    return { success: false, error: e.message };
  } finally {
    await client.end();
  }
}
```

## Secrets & Config

- **Connections / tokens / service accounts** — из секрет-стора рантайма или env,
  никогда не в коде и не в git. В контракте описывается только *тип* конфига.
- **Business config** (цены, лимиты, feature flags) — в конфиг-таблице или
  переменных окружения, читается одним хелпером.
- **Restricted secrets** (пароли, ключи с ограниченным доступом) — нативный
  секрет-механизм твоего рантайма.

## Endpoints

Каждый скрипт/функция доступен как HTTP-endpoint (webhook). Auth — Bearer-токен,
HMAC, init-data, или другой механизм твоего рантайма. Контракт фиксирует метод,
путь, формат запроса/ответа.

## Scheduled Jobs

Регулярные процессы (cron). Один пример расписаний:

```
draw_winner       # weekly  — "0 12 * * 0"
validate_contracts # daily  — "0 6 * * *"
dump_to_sheets    # hourly  — "0 * * * *"
```

Каждый шаг — отдельная функция с собственным retry и error-handling, а не один
монолитный flow.

---

## Архитектурные паттерны

### Layer Separation: logic/ vs Entry Points

Бизнес-логика живёт в чистых функциях (`logic/`). Entry points — тонкие обёртки:
auth → read state → call logic → execute side effects → respond.

`logic/` не импортирует DB-клиенты, API-клиенты, конфиг-менеджеры. Принимает данные
как аргументы, возвращает решения как результат. Тестируется без инфраструктуры.

**Шаблон logic/ функции:**
```typescript
// logic/calculate_bonus.ts
import { BonusConfig, UserState, BonusDecision } from "../contracts/types.ts";

export function calculateBonus(
  user: UserState,
  config: BonusConfig
): BonusDecision {
  // Pure logic — no DB, no API, no side effects
  if (user.totalSpent >= config.threshold) {
    return {
      commands: [
        { type: "credit", userId: user.id, amount: config.bonusAmount },
        { type: "notify", userId: user.id, template: "bonus_credited" }
      ]
    };
  }
  return { commands: [] };
}
```

**Шаблон entry point:**
```typescript
// scripts/credit_bonus.ts
export async function main(
  conn: DbConfig,
  userId: string,
  idempotencyKey: string
) {
  // 1. Auth (verify caller)
  // 2. Read state
  const user = await getUserState(conn, userId);
  const config = await loadConfig("bonus_config");
  // 3. Call pure logic
  const decision = calculateBonus(user, config);
  // 4. Execute via executor (with idempotency)
  await executeCommands(conn, decision.commands, idempotencyKey);
  // 5. Respond
  return { success: true, commands: decision.commands.length };
}
```

### Idempotency Pattern

Каждый write-endpoint принимает `idempotency_key` от клиента. Бэкенд проверяет
дубликат перед записью. На дубликат — return success с текущим состоянием, НЕ ошибку.

**Формат ключа:** `{action}:{entity_id}:{qualifier}:{nonce}`
**Хранение:** transaction/event log table с UNIQUE constraint на ключ.

```sql
CREATE TABLE event_log (
  id SERIAL PRIMARY KEY,
  idempotency_key TEXT UNIQUE NOT NULL,
  action TEXT NOT NULL,
  payload JSONB,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### Command[] Executor

logic/ возвращает `Command[]` — массив команд (credit, debit, insert, notify).
Отдельный executor выполняет команды внутри DB-транзакции. Это единственное место
где происходят записи.

```typescript
async function executeCommands(
  conn: DbConfig,
  commands: Command[],
  idempotencyKey: string
) {
  const client = new Client(conn);
  await client.connect();
  try {
    await client.queryObject("BEGIN");
    // Idempotency check
    const existing = await client.queryObject(
      "SELECT id FROM event_log WHERE idempotency_key = $1",
      [idempotencyKey]
    );
    if (existing.rows.length > 0) {
      await client.queryObject("COMMIT");
      return { duplicate: true };
    }
    // Execute commands
    for (const cmd of commands) {
      await executeCommand(client, cmd);
    }
    // Log event
    await client.queryObject(
      "INSERT INTO event_log (idempotency_key, action, payload) VALUES ($1, $2, $3)",
      [idempotencyKey, commands[0]?.type, JSON.stringify(commands)]
    );
    await client.queryObject("COMMIT");
    return { duplicate: false };
  } catch (e) {
    await client.queryObject("ROLLBACK");
    throw e;
  } finally {
    await client.end();
  }
}
```

---

## Validator Patterns

### validate_scripts — линтер coding rules

```typescript
const RULES = [
  {
    name: "auth_verification",
    check: (content: string, filename: string) => {
      if (SKIP_AUTH.includes(filename)) return null;
      if (!content.includes("verifyAuth") && !content.includes("verify_")) {
        return `${filename} не выполняет авторизацию. FIX: импортируй verify из utils/.`;
      }
      return null;
    }
  },
  {
    name: "sql_transactions",
    check: (content: string, filename: string) => {
      const hasWrite = /(?:UPDATE|INSERT|DELETE)\s/i.test(content);
      const hasTx = /BEGIN/i.test(content) && /COMMIT/i.test(content);
      if (hasWrite && !hasTx) {
        return `${filename} пишет в БД без транзакции. FIX: BEGIN → FOR UPDATE → write → COMMIT.`;
      }
      return null;
    }
  }
];
```

### Layer-specific linter rules

| Правило | Check | Error message |
|---------|-------|---------------|
| logic/ purity | logic/ НЕ импортирует DB, API, executor | "logic/{file} импортирует {module}. Logic — чистые функции. Передай данные через аргументы." |
| Entry points use logic | write entry points импортируют из logic/ | "scripts/{file} не вызывает logic/. Бизнес-логика в logic/, entry point только auth→read→logic→write." |
| Idempotency key | write entry points принимают idempotency_key: string | "{file} не принимает idempotency_key. Без него retry = двойная запись." |
| Executor usage | write entry points используют executeCommands | "{file} пишет в БД напрямую. Все записи через executor." |
| No SQL in logic | logic/ не содержит INSERT/UPDATE/DELETE | "logic/{file} содержит SQL. Return Command[], пусть entry point выполнит." |

### Headless-запуск валидаторов (обязательно)

Каждый валидатор должен запускаться без рантайма приложения — один и тот же код
работает локально, в pre-push hook и в CI. Никаких импортов рантайма/БД в
валидаторе — только статическое чтение файлов:

```typescript
if (import.meta.main) {
  process.exit(await main());
}
export { main as validateLayers, type Violation };
```

### validate_contracts — schema drift detector

```typescript
// Connect to PostgreSQL
// Query information_schema
// Compare with parsed contracts/db.md
// Report diffs

const dbColumns = await client.queryObject(`
  SELECT table_name, column_name, data_type, is_nullable
  FROM information_schema.columns
  WHERE table_schema = $1
  AND table_name = ANY($2)
`, [schema, tableNames]);

// Compare with expected from contracts
```

**Обязательные проверки:**

| Проверка | Что сверяет |
|----------|-------------|
| Schema drift | contracts/db.md vs реальные таблицы в БД |
| Script inventory | CLAUDE.md vs реально существующие скрипты |
| Config completeness | типы конфига в contracts vs реальные значения |
| Enum drift | enum-ы в contracts/types.ts vs реальные значения в БД |

---

## Enforcement: три слоя (hook → CI → deploy gate)

Гейты, которые срабатывают «по памяти агента», не срабатывают. Три слоя с
разными failure modes (полный чеклист — [project-baseline.md](project-baseline.md)):

| Слой | Что гоняет | Ловит | Не ловит |
|------|-----------|-------|----------|
| **pre-push hook** (`scripts/git-hooks/pre-push`) | тесты + валидаторы + секрет-чек | локальные ошибки до origin, за секунды | обходится `--no-verify`; среда автора |
| **CI** (`.github/workflows/ci.yml`) | то же в чистой среде | «забыл закоммитить файл», любой push любого клона | **прод**, если деплой идёт мимо git (CLI push из working tree) |
| **deploy gate** (`scripts/deploy.sh`) | гейты → деплой в рантайм | единственные ворота в прод | дисциплину «деплой только скриптом» держит CLAUDE.md |

Правила wiring:
- Хуки committed в `scripts/git-hooks/`, подключаются `git config core.hooksPath scripts/git-hooks` — НЕ ручной `cp` в `.git/hooks/` (он не выживает clone). Deploy gate чинит hooksPath сам при каждом запуске (self-healing).
- `scripts/setup.sh` на новой машине: hooksPath + прогрев кэша зависимостей (fresh clone не падает по dependency-резолву в хуке).
- Канонический набор флагов тестов фиксируется в ci.yml (single source), hook и deploy gate используют тот же.
- CI без секретов: всё статическое. Проверки live-состояния сервера живут в deploy gate, не в CI.
- **Если рантайм деплоит мимо git** (CLI push из working tree, а не из merged-ветки) — CI прод НЕ гейтит. Версию CLI деплоя запинь к версии сервера (committed version-файл + проверка в deploy-gate): разные версии CLI сериализуют артефакты по-разному → version-skew churn, ломающий «git = source of truth».
