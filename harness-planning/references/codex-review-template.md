# Codex review request — шаблон сообщения

Сообщение **самодостаточно**: ревьюер не видит истории чата, не имеет доступа к прошлым раундам. Каждое сообщение — full handoff.

**MANDATORY вывод**: после генерации это сообщение **обязательно выводится в чат пользователю одним fenced-блоком** (markdown, кнопка copy), а не только сохраняется в `Plans/<slug>.md`. Если сообщение содержит тройные backticks — обернуть в **четыре** или больше. Один блок, один клик копирования. См. секцию «MANDATORY: вывести копируемое сообщение в чат» в SKILL.md.

## Базовый шаблон

```markdown
## Round <N>: <тип ревью> — <feature name>

Привет. <pre-impl plan review | post-impl code review | post-fix verification |
ship-readiness review> для фичи «X» в проекте Y. Это <первый | N-й> раунд.

### Контекст проекта (1-2 абзаца)

<Что за продукт. Стек. Ключевые архитектурные паттерны (например: backend +
Postgres, layer separation, Command/executor pattern, idempotency-keys).
Уровень maturity (greenfield / mature codebase / mid-migration).>

### Что в этом раунде

<Одно из:>
- **Pre-impl**: ревью плана до начала кодинга. Хочу catch архитектурных дыр
  пока дёшево чинить.
- **Post-impl**: реализация завершена, все тесты зелёные. Хочу catch регрессий
  vs план и неучтённых edge cases.
- **Post-fix**: точечная верификация diff'а после прошлого ревью. Все P1/P2
  предыдущего раунда закрыты, проверь что фиксы реально работают.
- **Ship-readiness**: финальный gate перед `/ship`. Был один или несколько
  раундов, последний без P1. Проверь нет ли upstream-регрессий и confirm
  ship-ready.

### История ревью (если не первый раунд)

| Раунд | Тип | Findings | Закрыто |
|-------|-----|----------|---------|
| 1 | pre-impl plan | 5 (P1×2, P2×3) | revision 1 changelog |
| 2 | pre-impl plan | 3 (P2×3) | revision 2 changelog |
| 3 | pre-impl plan | 0 | ack |
| 4 | post-impl code | 4 (P1×1, P2×3) | этот раунд закрывает |
| **5** | **post-fix** | **<этот>** | — |

См. `Plans/<slug>.md` секция «Codex review handoff → Уже отработанные блокеры»
для подробностей по каждому раунду.

### Артефакты для ревью

**Обязательно прочитать:**
- `Plans/<slug>.md` — план с changelog (revision 1..N)
- `docs/contracts.md` § X — финальные контракты
- <ключевой файл с самым сложным кодом>

**Diff в этом раунде (если post-fix):**
- <file>:<line-range> — что изменилось и почему
- ...

**Не менялось** (если post-fix):
- <file> — для контекста, но diff'а нет
- ...

### Конкретные вопросы — куда смотреть особо

1. **<Слабое место 1>** — где сам сомневаюсь, что есть. Описание + что
   беспокоит.
2. **<Слабое место 2>** — ...

### Verification status

- ✅ <тесты> — N passed
- ✅ <линтер> — clean
- ✅ <format> — clean
- ⚠️ <известные ограничения> — например integration тестов нет, в backlog
- ❌ <что ещё не сделано>

### Что хочу на выходе

1. **Findings** — список блокеров формата:
   `[P1|P2|P3] <title> | file:line-range | <rationale>`
2. **Подтверждение revision-фиксов** (если post-fix) — реализованы ли как
   ожидал, нет ли регрессий.
3. **Verdict**:
   - **ship**: всё ОК, можно `/ship`
   - **block**: ещё что-то осталось — назови
   - **soft block**: ship-able с правками после launch
4. **Открытые вопросы для product** (если есть launch decisions, требующие
   явного апрува пользователя — slot-prize inventory, payment flow и т.п.)

Ответ — на русском, в максимуме деталей. Если ship-able — explicit подтверди.
```

## Severity guideline для ревьюера

- **P1** — блокирует ship (data corruption, security, race-condition в
  payment/inventory, broken idempotency)
- **P2** — нежелательно ship'ить (analytics broken, error-logging gaps, API
  contract mismatch, missing edge cases с low impact)
- **P3** — nice to fix, не блокер (код-стиль, naming, documentation gaps)

## Anti-patterns в сообщении

- ❌ «Посмотри код, что не так» — ревьюер должен сам выяснить scope
- ❌ Упоминать историю чата без копирования контекста («как мы обсуждали»)
- ❌ Просить «полный аудит» когда нужна точечная diff-верификация
- ❌ Не указывать verdict-format → ревьюер вернёт длинный текст без actionable
  списка
- ❌ Скрывать слабые места, ждать что ревьюер сам найдёт — назови их
  напрямую, ревьюер всё равно найдёт, лучше сэкономить раунд
