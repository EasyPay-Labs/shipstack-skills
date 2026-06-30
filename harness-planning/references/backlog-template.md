# BACKLOG.md — шаблон

Локальный список задач проекта. Markdown с чекбоксами. Каждый пункт ссылается на план в `Plans/<slug>.md` (если у задачи есть план) или живёт без плана (мелкие правки).

## Минимальный шаблон

```markdown
# Backlog — <project>

## Active
Сейчас в работе. Один-два пункта максимум.

- [ ] [Stripe webhook retry](Plans/stripe-webhook-retry.md) — owner: agent, status: in-progress

## Next
Готовы к старту. Есть план или ясная формулировка.

- [ ] [Onboarding analytics](Plans/onboarding-analytics.md) — owner: agent
- [ ] Поправить опечатку в footer — owner: agent (план не нужен, мелочь)

## Backlog
Неприоритезированный пул идей.

- [ ] Перевести dashboard на новый дизайн
- [ ] Удалить legacy-роут /v1/payments

## Done
Завершённые задачи. Должны иметь ссылку на reflection (если требовалась).

- [x] [Fix onboarding chat_id drift](Plans/fix-onboarding-drift.md) → [reflection](Reflections/fix-onboarding-drift.md)
- [x] Обновить README — без рефлексии (правка текста)
```

## Правила

- **Active ≤ 2 пунктов.** Иначе фокус размывается. Если хочется добавить третий — сначала закрой один.
- **Owner.** `agent` (выполняет агент), `human` (выполняет пользователь), `alex` / `sam` (конкретный человек).
- **Status.** `planning` / `in-progress` / `ready-for-review` / `done`. Совпадает со status из frontmatter плана.
- **Без плана можно** только для тривиальных задач (см. критерии в [plan-template.md](plan-template.md)). Для всего остального — план обязателен.
- **Done не чистится.** История задач остаётся в файле — это летопись проекта. Если файл вырастает > 500 строк — выноси старое в `Done/<year>.md`, оставляя в BACKLOG ссылку.

## Жизненный цикл пункта

1. Появляется в `Backlog` или `Next` (одна строка).
2. Когда поднимаем в работу — создаётся `Plans/<slug>.md`, пункт переезжает в `Active` со ссылкой.
3. Когда план переходит в `ready-for-review` — статус пункта обновляется.
4. После ревью и закрытия — пункт переезжает в `Done` со ссылкой на `Reflections/<slug>.md`.

## Интеграция с внешними трекерами

Если проект ведёт задачи во внешнем трекере (Linear / Jira):
- BACKLOG.md остаётся локальным рабочим списком агента.
- В пункте можно дать ссылку на внешнюю задачу: `- [ ] [Stripe webhook retry](Plans/stripe-webhook-retry.md) — [LIN-123](https://linear.app/...)`.
- BACKLOG не дублирует Linear/Jira — в нём только то, над чем работает агент здесь и сейчас.
