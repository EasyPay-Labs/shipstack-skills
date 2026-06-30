# Мок-режим интерфейсов

Любой UI-проект с внешними пользователями (фронтенд, mini app, dashboard) должен иметь мок-режим. Включается флагом — рендерит интерфейс на фейковых данных, без сетевых запросов. Нужен для:

1. **Дизайн-сессий** — посмотреть UI на разных состояниях (пустое, загрузка, ошибка, max content) без подготовки данных в БД.
2. **Ручного тестирования** — пройти все экраны без реального бэкенда.
3. **Playwright e2e** — детерминированные тесты без подъёма stage-окружения.
4. **Скриншот-тестов** — стабильные фикстуры.

## Как включается

Один из подходов (выбирается под стек):

| Подход | Где живёт | Когда подходит |
|--------|-----------|---------------|
| Query param `?mock=1` | client-side проверка в начале запроса | SPA, mini app — быстро, не трогает деплой |
| Env var `MOCK_MODE=1` | build-time или runtime | Next.js, SSR — один билд, разные конфиги |
| Localstorage flag | dev-only переключатель в UI | Удобно для дизайн-сессии — переключаешься без перезагрузки |

Рекомендация: для mini-app и SPA — query param + localstorage (комбо), для Next.js — env var.

## Архитектура

Мок-режим живёт на уровне data layer, не компонентов. Компоненты не знают про мок.

```
Component
  ↓
Hook / store (useUser, useOrders)
  ↓
api client (fetchUser, fetchOrders)
  ↓
[если mock=1] mocks/user.ts → возвращает фикстуру
[иначе]       fetch('/api/...') → реальный бэкенд
```

Ключевая точка переключения — api client. Один if на уровне клиента, не в каждом хуке.

```typescript
// api/client.ts
import { mocks } from './mocks';

export async function fetchUser(id: string) {
  if (isMockMode()) return mocks.user(id);
  const r = await fetch(`/api/users/${id}`);
  return r.json();
}
```

## Фикстуры

Живут в `mocks/` (frontend) или `src/mocks/` (Next.js). Структура соответствует контрактам.

```typescript
// mocks/user.ts
import { User } from '../contracts/types';

export const mocks = {
  user: (id: string): Promise<User> => Promise.resolve({
    id,
    email: 'mock@example.com',
    plan: 'pro',
    created_at: '2026-04-27T00:00:00Z',
  }),
  
  // Сценарии для разных состояний:
  userEmpty: () => Promise.resolve(null),
  userError: () => Promise.reject(new Error('mock_network_error')),
  userLoading: () => new Promise(() => {}),  // никогда не резолвится
};
```

Каждое состояние — отдельная функция. Дизайн-сессия переключается между ними через UI-переключатель в dev-режиме.

## Сценарии для дизайн-сессий

В мок-режиме хочется быстро посмотреть:
- Empty state (нет данных)
- Loading state (всё в скелетонах)
- Error state (бэкенд упал)
- Single item (минимум контента)
- Many items (max content, scroll)
- Edge values (длинные имена, нули, отрицательные числа)

Помоги дизайнеру и себе: сделай в `mocks/scenarios.ts` карту:

```typescript
export const scenarios = {
  default: 'orders-3',
  empty: 'orders-0',
  loading: 'orders-loading',
  error: 'orders-error',
  many: 'orders-100',
  longNames: 'orders-long-names',
};
```

И переключатель в углу экрана (только в mock-mode):

```tsx
{isMockMode() && <ScenarioPicker />}
```

## Playwright

В тестах включается через query param:

```typescript
await page.goto('/dashboard?mock=1&scenario=many');
await expect(page.locator('.order-row')).toHaveCount(100);
```

Без мок-режима e2e тесты требуют:
- Подъём stage-БД с предсказуемыми данными
- Откат состояния между тестами
- Координацию между тестами (один не должен ломать другой)

С мок-режимом тесты — pure UI checks, без оркестрации бэкенда.

## Design walkthrough с пользователем — ОБЯЗАТЕЛЬНЫЙ шаг перед закрытием

**Правило:** если в задаче есть UI-изменения через мок-режим — агент **показывает дизайн пользователю и ждёт явный ack/feedback** до того, как пометить задачу как `ready-for-review`. Не «проверил сам через Chrome MCP и записал в reflection» — это unit-проверка функциональности. Дизайн-ревью с человеком — отдельный шаг.

**Что показывать:**
- Скриншот(ы) ключевых экранов/состояний из мок-сценариев (минимум: default + один edge case типа empty/error/long-content).
- Конкретные UI-решения, где принимались выборы: copy текста, расположение элементов, что preselect'нуто, что свёрнуто, как выглядит индикатор partial-state, цвета warning/error.
- Ссылку для самостоятельного клика: `?mock#<route>` + кратко как переключить сценарии.

**Когда показывать:**
- Сразу после имплементации UI (до того как идти в backend smoke и ingest changes — UI быстрее переделать на ранней стадии).
- Если задача делалась bottom-up (backend сначала) — после frontend-шага, до /task-reflect.

**Чего достаточно для ack:**
- Явное «ок» / «годится» / «move on» / 👍 в чате.
- Список правок («поменяй copy», «убери preselect», «индикатор слишком блёклый») — закрываешь правки, показываешь снова.
- «Принесу новый дизайн» / «передизайним» — НЕ продолжаешь имплементацию текущего варианта.

**Anti-pattern:** «прошёл 4 user-flow через Claude_in_Chrome, получил зелёный console.log mock — закрыл». Это покрывает функциональность. Дизайн = эстетика + UX = решения, в которых агент по умолчанию не уверен. Без явного ack от пользователя — продолжать имплементацию рискованно: переделывать готовый код дороже, чем переделать на этапе мокапа.

## Чек-лист в плане

- [ ] Описан способ включения (query param / env var / localstorage)
- [ ] Перечислены фикстуры (минимум: default, empty, error, loading)
- [ ] Указана точка переключения (api client) — не в компонентах
- [ ] Если есть Playwright — тесты используют мок-режим (или явно обоснован stage)
- [ ] В UI dev-режима есть переключатель сценариев
- [ ] **Design walkthrough с пользователем перед `ready-for-review`** — скриншоты ключевых состояний в чате, ждать ack или список правок

## Anti-patterns

- **Моки в компонентах**: `if (mock) return <FakeData />` внутри `Dashboard.tsx`. → Один if в api client, компоненты не знают про мок.
- **Моки только для тестов**: фикстуры закрыты в `__tests__/`, недоступны в браузере. → Моки = full-fledged режим UI, доступный руками.
- **Мок-режим ходит в сеть**: «отключим только запись, чтение оставим». → Полный mock = ноль fetch к реальному бэкенду. Это инвариант.
- **Один сценарий**: только default. → Минимум 4 (default, empty, error, loading), плюс edge cases для конкретного UI.
- **Мок-данные в JSX**: фикстуры разбросаны по компонентам. → `mocks/<entity>.ts`, переиспользуются между сценариями.
