---
name: codex-review
description: Автоматическая отправка плана/кода на ревью в Codex CLI. Делает то, что раньше делалось руками — собирает план + контракты + git diff, формирует промпт по типу раунда (pre-impl / post-impl / post-fix / ship-readiness), вызывает `codex exec` с резюмированием сессии, парсит findings и verdict, обновляет frontmatter плана и changelog. Используй когда пользователь говорит "отправь на codex ревью", "pre-impl review", "post-impl review", "post-fix verification", "ship-readiness", "проверь план codex'ом", "codex review", "/codex-review". Используй автоматически из harness-planning после revision плана и после impl-fix — это указано в harness-planning SKILL.md.
---

# codex-review — отправить план/код на ревью в Codex

## Зачем

Раньше adversarial review шёл через ручной copy-paste: harness-planning генерил markdown сообщение → ты копировал в codex chat → ждал ответа → копировал ответ обратно в чат → закрывал findings → новый раунд → повтор.

Этот скилл автоматизирует цикл:
- Собирает артефакты из репозитория (план, contracts/, git diff)
- Вызывает `codex exec` напрямую (использует твою ChatGPT-подписку через `~/.codex/auth.json`)
- Сохраняет `codex_session_id` в frontmatter плана → следующие раунды резюмируют ту же сессию (Codex помнит предыдущие findings)
- Парсит findings (P1/P2/P3) и verdict, печатает в чат structured отчёт
- Добавляет changelog в секцию «Codex review handoff» плана

## Когда запускать

См. [references/round-types.md](references/round-types.md) для деталей. Коротко:

| Раунд | Когда |
|-------|-------|
| `pre-impl` | План написан, реализация не началась. Запускать каждую revision плана |
| `post-impl` | Реализация готова, тесты+линтер зелёные |
| `post-fix` | После закрытия findings прошлого раунда |
| `ship-readiness` | Финальный gate перед `/ship` |

**Cadence:** 0 P1/P2 за два раунда подряд → ship-ready.

## Как запустить

```bash
python ~/.claude/skills/codex-review/scripts/codex_review.py \
  --plan <project>/Plans/<slug>.md \
  --round <pre-impl|post-impl|post-fix|ship-readiness>
```

Опции:
- `--no-resume` — форсировать новую сессию (по умолчанию резюмирует если в frontmatter есть `codex_session_id`)
- `--questions "..."` — конкретные вопросы для ревьюера, добавятся в промпт
- `--print-prompt-only` — не вызывать codex, просто напечатать промпт (для отладки)
- `--timeout <sec>` — таймаут (default 600 = 10 мин)
- `--policy strict|standard|pragmatic|all` — iteration policy (см. ниже)
- `--p1-max-rounds N` — override P1-капа (анти-scope-ratchet)
- `--p2-max-rounds N` — override P2-капа итераций вокруг чисто-P2 findings
- `--scope-drift-threshold X` — override порога scope drift (например 1.3 = плану позволено вырасти max в 1.3× от round 1)
- `--severity-floor P1|P2|P3` — override какие severity Codex вообще возвращает
- `--force` — игнорировать все cap'ы и scope-drift guard, запустить раунд всё-равно

## Iteration Policy — кап на бесконечные итерации

**Две проблемы:**
1. **P3-вылизывание:** без лимита Codex в десятый раз правит naming/формулировки в docstring.
2. **Scope ratchet:** Claude закрывает P1 finding'и через расширение плана (новые ноды, fingerprint v2, runtime compat). Каждое расширение обнажает новое противоречие в раунде N+1. План растёт, P1 не обнуляется. Реальный кейс 2026-05-07 — 13 раундов, ~178K токенов впустую, план вырос с 29K до 57K chars, в итоге откат к round-1 версии и ship с первого захода.

**Severity-нумерация:**

| Severity | Что | Действие по умолчанию |
|----------|-----|----------------------|
| **P1** | Блокирует ship: data corruption, security, race в payment/inventory, broken idempotency, missing migration | **Закрываем всегда, без лимита раундов** в `standard`/`strict`. В `pragmatic` — max 3 раунда (анти-ratchet). |
| **P2** | Нежелательно ship'ить: analytics broken, error-logging gaps, contract mismatch, edge case с low impact | **Максимум 3 итерации**, потом — backlog с product-апрувом |
| **P3** | Nice-to-fix: стиль, naming, docs, мелкие комментарии | **Игнор** — Codex не возвращает P3 в дефолте |

### Политики

| Политика | severity_floor | p1_max_rounds | p2_max_rounds | scope_drift | Когда использовать |
|----------|----------------|---------------|---------------|-------------|--------------------|
| `strict` | P1 | ∞ | 0 | off | Production ship под жёстким сроком, только блокеры |
| **`standard` (default)** | P2 | ∞ | 3 | off | Обычный режим — P1 закрываем, P2 даём 3 раунда |
| **`pragmatic`** | P1 | **3** | 0 | **1.3×** | Quick/small feature-add задачи которые НЕ должны превратиться в refactor — анти-scope-ratchet защита |
| `all` | P3 | ∞ | ∞ | off | «Вылизываем» — публичный open-source плагин |

**Когда брать `pragmatic`:**
- Quick (1-3 файла, 1 input field, известный паттерн)
- Standard где scope явно зафиксирован «минимально, без architectural rework»
- Любой план с секцией «Out of scope» где fundament вопросы вынесены в follow-up

В этих случаях каждый раунд с открытыми P1 = подозрение на scope ratchet, не «новая работа». Cap=3 + drift=1.3× ловит проблему до того как сожгли 13 раундов.

### Точка настройки

**На этапе планирования ревью** (первый pre-impl run или вручную):
1. **Через CLI:** `--policy strict` / `--policy all` — override на конкретный run
2. **Через frontmatter плана** — single source of truth:
   ```yaml
   ---
   iteration_policy: standard
   ---
   ```
   Скрипт читает поле автоматически. Первый run без override записывает дефолт `standard` в frontmatter — дальше политика не меняется без явного override.

### Что происходит при достижении капа

**P2 cap (post-fix only):** если `count_p2_only_rounds(prev_rounds) >= p2_max_rounds`:
- exit code 3, скрипт отказывается запускать раунд:
  ```
  ⚠️  P2 iteration cap reached: 3 раунд(ов) подряд только-P2.
     Рекомендация: оставшиеся P2 — в backlog с product-апрувом, переход на /ship.
  ```
- Claude в основной сессии должен:
  1. Показать пользователю «дошли до P2-кап, что дальше?»
  2. Дождаться ответа: «продолжаем» (`--force`), «фиксируем как backlog» (записать P2 в `Codex review handoff` как «отложено» + `/ship`), «политика `all`».

**P1 cap (anti-scope-ratchet, любой round-type кроме первого):** если `count_p1_rounds(prev_rounds) >= p1_max_rounds` (актуально для `pragmatic`):
- exit code 4, скрипт отказывается запускать раунд:
  ```
  ⚠️  P1 iteration cap reached: 3 раунд(ов) подряд с открытыми P1.
     Это сигнал scope ratchet. Перестань итерироваться.
     Что делать:
     1. Откатить план к минимальной версии (round 1) и принять оставшиеся P1
        как known limitations с записью в Out of scope / follow-up plan.
     2. Пересмотреть scope с пользователем.
     3. Если действительно надо продолжить — `--force` или `--policy all`.
  ```
- Claude в основной сессии должен **остановиться** и:
  1. Показать пользователю diff текущей версии плана vs round-1 версии (через `git log -p Plans/<slug>.md`).
  2. Спросить: «откатываем к минимальному scope с follow-up'ом, продолжаем с force, или меняем scope?»
  3. **Не закрывать P1 finding'и через расширение плана** до явного ответа.

**Scope drift (любой round-type кроме первого):** если `плана_текущий_размер / плана_размер_at_round_1 > scope_drift_threshold` И `p1_count > 0`:
- exit code 4, скрипт отказывается запускать раунд:
  ```
  ⚠️  SCOPE DRIFT detected:
     План вырос в 1.97× с round 1 (29,123 → 57,392 chars).
     P1 findings всё ещё открыты (4 раунд(ов) подряд).
     Порог 'pragmatic': 1.30×.
     Это scope ratchet. Рекомендация: rollback к round-1 версии плана,
     вынести архитектурные находки в follow-up `<feature>-fundament-hardening.md`.
  ```
- Та же реакция Claude что и для P1 cap.

**Размер плана при round 1** автоматически записывается в frontmatter (`plan_size_at_round_1: <chars>`) для drift-сравнения в следующих раундах.

## Workflow

```
1. Скрипт читает план Plans/<slug>.md (frontmatter + body)
2. Определяет round_num (счёт + 1 от уже записанных раундов)
3. Если в frontmatter есть codex_session_id и нет --no-resume → resume
4. Собирает артефакты:
   - План (полный текст)
   - contracts/ (если есть в project root)
   - git diff main...HEAD (только для post-impl/post-fix/ship-readiness)
5. Строит промпт по шаблону round-type
6. codex exec [resume <id>] — ждёт до timeout
7. Парсит ответ:
   - Findings: [P1|P2|P3] <title> | <file>:<line> | <rationale>
   - Verdict: ship / block / soft-block
8. Записывает в frontmatter плана:
   - codex_session_id: <id>
   - codex_rounds: append entry
9. Добавляет changelog в секцию "Codex review handoff"
10. Печатает structured отчёт в stdout
```

## Что в чате увидит пользователь

```
→ Round 2 (post-fix) — stripe-webhook-retry.md
  Project root: ~/projects/my-app
  Resuming codex session: 01957ab2-3e4f-7890-abcd-ef0123456789
  Contracts attached: 3 file(s)
  Git diff attached: 12450 chars (base: main)

============================================================
## Round 2 (post-fix) — 2 findings, verdict: soft-block
   P1×0, P2×1, P3×1

### Findings
- [P2] Idempotency-key collision не обработан | utils/retry.ts:47-58 | при повторе с той же key но разным payload — silently overwrite
- [P3] Имя переменной retry_count vs retries — несогласованно | utils/retry.ts:12 | не блокер

### Полный ответ Codex
<полный текст ответа codex>
============================================================

✅ План обновлён: ~/projects/my-app/Plans/stripe-webhook-retry.md
   codex_session_id: 01957ab2-3e4f-7890-abcd-ef0123456789
```

После этого:
- Если verdict = `block` или есть P1 — закрываем findings, новый раунд `post-fix`
- Если verdict = `soft-block` — обсуждаем product-апрув для P2/P3 в backlog
- Если verdict = `ship` и это второй подряд раунд без P1/P2 — `/ship`

## Frontmatter плана после раунда

```yaml
---
last_updated: 2026-05-05
status: in-progress
iteration_policy: pragmatic
plan_size_at_round_1: 8932         # автоматически зафиксировано после round 1 — для scope drift детектора
codex_session_id: 01957ab2-3e4f-7890-abcd-ef0123456789
codex_rounds:
  - {round: 1, type: pre-impl, date: 2026-05-04, findings: {P1: 2, P2: 3, P3: 0}, verdict: block}
  - {round: 2, type: pre-impl, date: 2026-05-05, findings: {P1: 0, P2: 1, P3: 0}, verdict: soft-block}
---
```

См. [references/session-management.md](references/session-management.md) для деталей.

## Scope discipline в prompt'е

Prompt включает обязательную секцию для codex про дисциплину scope (новое с 2026-05-07):

1. **Категория finding'а** — каждый помечен `[NEW]` (введён этим изменением) или `[PRE-EXISTING]` (баг на main до PR). `[PRE-EXISTING]` максимум P2 с пометкой «follow-up plan recommended», не блокирует ship.
2. **Real-world likelihood** для P1 — `high|medium|low|theoretical|unknown`. `theoretical` (фантастический сценарий, поведение системы которого нет) понижается до P2 или отбрасывается.
3. **Scope inflation** — codex не предлагает фиксы требующие >3 новых нод / >1 нового contract field / fingerprint canonical changes. Вместо этого рекомендует split в follow-up plan.
4. **Out of scope в плане** — codex обязан уважать секцию «Out of scope» / «Resolved decisions» и не возвращать findings из этих списков.

Это снижает шанс scope ratchet'а на уровне prompt'а (даже без cap'ов).

## Обработка ошибок

- **Rate limit от Codex** — скилл ловит ошибку и показывает «подожди 5-15 минут». Не делает pre-flight (бессмысленно — лимит может смениться в следующий момент).
- **Auth not set** — `codex login` нужен.
- **Timeout** — увеличить `--timeout` или сократить план/diff.
- **Session not found** — скрипт автоматически переключается на новую сессию.

## Интеграция с harness-planning

`harness-planning` упоминает этот скилл как способ выполнить adversarial review loop. После каждой:
- Substantive правки плана → `pre-impl` review
- Завершения реализации → `post-impl` review
- Закрытия findings → `post-fix` review
- Ship-decision → `ship-readiness` review

Скилл — рекомендованный путь. Fallback на ручной copy-paste по `harness-planning/references/codex-review-template.md` остаётся доступен.

## Не делает

- **Background mode** — пока foreground only (ждём 30-120 сек). Если codex отвечает >5 мин — увеличить `--timeout` или v2 фича.
- **Pre-flight quota check** — не имеет смысла для динамического лимита ChatGPT-подписки.
- **Auto-fix findings** — скилл только показывает, фиксы делает Claude в основной сессии.
- **Multi-plan параллельные ревью** — один план за раз. Если нужно несколько — запустить в разных терминалах.

## Зависимости

- `codex` CLI в PATH (проверка: `codex --version`)
- `~/.codex/auth.json` — авторизация ChatGPT (`codex login`)
- Python 3.10+
- `git` для post-* раундов (опционально — diff просто будет пустой)
