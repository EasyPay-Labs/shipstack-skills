# Типы раундов ревью

Когда какой раунд запускать.

## pre-impl (Pre-implementation plan review)

**Когда:** план в `Plans/<slug>.md` написан, контракты в `contracts/` написаны, реализация ещё не началась (status: `planning` или `ready-for-review` плана).

**Что catch'им:**
- Архитектурные дыры: missing idempotency, race-conditions, contract gaps, нарушение layer separation
- Тестируемость: можно ли logic/ протестировать без сети/БД, есть ли мок-режим
- Аналитика: события покрывают воронку, или дыры
- Edge cases которых не предусмотрел в плане

**Cadence:** запускать каждый revision плана (revision 1 → ревью → revision 2 → ревью → …) пока 0 findings.

**Как запустить:**
```bash
python ~/.claude/skills/codex-review/scripts/codex_review.py \
  --plan Plans/my-feature.md --round pre-impl
```

После 0 findings подряд → переход в `status: in-progress`, начинай реализацию.

## post-impl (Post-implementation code review)

**Когда:** реализация завершена, **тесты + линтер + format зелёные**, миграции applied на dev, smoke-тесты на стейдже прошли.

**Что catch'им:**
- Регрессии vs план — что-то реализовано иначе чем планировали (ок если осознанно, плохо если случайно)
- Edge cases которые тесты не поймали (race-conditions, side-effects вне executor, leaked secrets в логах, missing error catching)
- Code quality: миксование слоёв (DB calls в logic/), violated invariants
- Production readiness: missing migrations, hardcoded values, debug-only code

**Cadence:** запускать после каждой существенной части реализации. После закрытия findings → `post-fix`.

```bash
python ~/.claude/skills/codex-review/scripts/codex_review.py \
  --plan Plans/my-feature.md --round post-impl
```

Скрипт автоматически прикладывает `git diff main...HEAD`.

## post-fix (Post-fix verification)

**Когда:** после прошлого раунда (post-impl или post-fix) все P1/P2 findings заявлены закрытыми. Нужно подтвердить что фиксы реально работают и не создали upstream-регрессий.

**Что catch'им:**
- Не закрытые findings прошлого раунда (заявлены done, реально нет)
- Регрессии созданные фиксами — типичный паттерн «починили A, сломали B»
- Не переоткрывать уже закрытые

**Важно:** post-fix всегда **продолжает сессию** (`--resume` по умолчанию через `codex_session_id`), чтобы Codex помнил предыдущие findings.

**Cadence:** до 0 P1/P2 за два раунда подряд → переход в `ship-readiness`.

## ship-readiness

**Когда:** последние 2 раунда без P1/P2. Финальный gate перед `/ship`.

**Что catch'им:**
- Upstream-регрессии (что-то ещё могло протечь)
- Production-side эффекты: БД миграции в правильном порядке, secrets в нужных env, deployment order
- Открытые product-вопросы — explicit launch decisions

**Cadence:** один раз. Если verdict `ship` — `/ship`. Если `block` или `soft-block` — закрываем и снова на `post-fix`.

## Severity guideline для ревьюера

| Severity | Когда | Iteration treatment |
|----------|-------|---------------------|
| **P1** | Блокирует ship. Data corruption, security, race в payment/inventory, broken idempotency, missing migration | Закрываем всегда, без лимита |
| **P2** | Нежелательно ship'ить. Analytics broken, error-logging gaps, contract mismatch, edge case с low impact | По дефолту max 3 итерации, потом backlog |
| **P3** | Nice to fix. Стиль, naming, docs | По дефолту игнор — Codex не возвращает |

**Iteration policy** управляется в SKILL.md → секция «Iteration Policy». Дефолт: P1 без лимита, P2 max 3, P3 игнор. Override через `--policy` или frontmatter `iteration_policy:`.

P1 блокирует ship всегда. P2 откладывается в backlog только с explicit product-апрувом пользователя (с записью в reflection).

## Verdict

| Verdict | Значение |
|---------|----------|
| **ship** | Всё OK, можно `/ship` |
| **block** | Есть P1 или критичный P2 — нельзя ship |
| **soft-block** | Ship-able с правками после launch (P2/P3 в backlog) |
