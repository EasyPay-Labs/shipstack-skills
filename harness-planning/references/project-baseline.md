# Project Harness Baseline — контур, который обязан иметь сам РЕПО

Per-task планирование не создаёт project-level контур: репо растёт задачами и
никогда не получает валидаторы/CI/hooks, если их не требовать явно. Типичный
кейс: репозиторий с master-ledger денег и пятью воркерами — ноль валидаторов,
при том что в соседнем сервисе того же стека был полный контур. Лечится отдельным
bootstrap-планом (`Plans/harness-parity-and-ci.md`).

## Когда применять

При планировании **Standard / Full** задачи — прогнать чеклист по репо ДО
составления плана (вместе с Knowledge pre-flight). Каждый missing пункт:

- либо **bootstrap-workstream в плане** (предпочтительно),
- либо **явный n/a с ack пользователя** + пункт в BACKLOG.

**Перманентный n/a запрещён для репо с деньгами или продом** — там bootstrap
обязателен (можно отдельным планом, но с датой в BACKLOG).

## Чеклист

| # | Компонент | Признак «есть» |
|---|-----------|----------------|
| 1 | **Валидаторы** | `validators/` (или аналог по стеку), headless-запуск (`import.meta.main` + `process.exit`), error message из трёх частей (что / FIX / пример) |
| 2 | **Тесты + канонический запуск** | suite зелёный одной командой; набор флагов зафиксирован в одном месте (ci.yml = single source) |
| 3 | **CI** | `.github/workflows/ci.yml`: тесты + валидаторы + секрет-чек на каждый push/PR, без секретов в workflow |
| 4 | **Pre-push hook** | committed в `scripts/git-hooks/`, подключён через `core.hooksPath` (не ручной `cp` в `.git/hooks`) |
| 5 | **Deploy gate** | committed скрипт: гейты → push в рантайм; bypass только явным флагом. Критично если рантайм деплоит мимо git (CLI push из working tree) — тогда CI прод НЕ гейтит |
| 6 | **Self-healing wiring** | deploy gate сам чинит `core.hooksPath`; setup-скрипт прогревает кэш зависимостей (fresh clone не падает по dependency-резолву) |
| 7 | **Contracts** | `contracts/` по стеку (types / db.md / events.md) — см. SKILL.md шаг 3 |
| 8 | **Структура трекинга** | BACKLOG.md + Plans/ + Reflections/ + CLAUDE.md с «Гейты»-секцией |
| 9 | **Рантайм-алертинг** (stateful) | error_handler / on_failure → канал алертов, watchdog-крон, fetch с timeout+retry |
| 10 | **Секреты** | `*.secret.json` / `*.resource.json` в .gitignore; git-index чист (проверяется валидатором + CI + hook) |
| 11 | **Версия CLI деплоя запинена** (если деплой мимо git) | committed version-файл (= версия сервера) + проверка, врезанная в deploy-gate + CI; разные версии CLI = version-skew churn, ломающий git = source of truth |

## Три слоя enforcement (почему CI, а не только хуки)

| Слой | Failure mode, который ловит | Чем ограничен |
|------|------------------------------|---------------|
| pre-push hook | быстрый локальный фидбэк до origin | opt-in per clone; обходится `--no-verify`; среда автора («забыл закоммитить файл» проходит) |
| CI | безусловный server-side гейт: чистая среда, след на каждом коммите | НЕ гейтит прод, если деплой идёт мимо git (CLI push из working tree) |
| deploy gate | единственные ворота в прод | живёт дисциплиной «деплой только скриптом» — поэтому в CLAUDE.md это MUST |

Слои дополняют, не заменяют друг друга. Принцип: proof-first — верификация
независима от среды реализации.
