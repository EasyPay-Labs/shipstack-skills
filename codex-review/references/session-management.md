# Session management

Codex CLI поддерживает резюмирование предыдущих сессий — это ключевая фича для multi-round ревью.

## Как живёт session_id

После каждого `codex exec` Codex создаёт сессию в `~/.codex/sessions/`. Файл `*.jsonl` содержит весь обмен сообщениями. ID сессии вытаскивается из имени файла или из stderr.

## Frontmatter плана

Скрипт `codex_review.py` пишет в frontmatter `Plans/<slug>.md`:

```yaml
---
last_updated: 2026-05-05
status: in-progress
codex_session_id: 01957ab2-3e4f-7890-abcd-ef0123456789
codex_rounds:
  - {round: 1, type: pre-impl, date: 2026-05-04, findings: {P1: 2, P2: 3, P3: 0}, verdict: block}
  - {round: 2, type: pre-impl, date: 2026-05-05, findings: {P1: 0, P2: 1, P3: 0}, verdict: soft-block}
---
```

Формат однострочный (flow-style YAML) — простая регулярка для добавления записи.

## Resume vs new session

По умолчанию скрипт **резюмирует** существующую сессию, если в frontmatter есть `codex_session_id`. Это правильно для:
- post-impl после pre-impl: Codex помнит план и его findings
- post-fix: Codex помнит что просил пофиксить
- ship-readiness: видна вся история раундов

**Когда форсить новую сессию** (`--no-resume`):
- План радикально перерабатывался — старая сессия не релевантна
- Сессия из другого проекта по ошибке скопирована
- Codex выдаёт `session not found` — скрипт сам автоматически переключается на новую

## Где Codex хранит сессии

- Linux/macOS: `~/.codex/sessions/`
- Windows: `C:\Users\<user>\.codex\sessions\`

Файлы `.jsonl` — каждый exchange как JSON-line. Можно посмотреть полную историю руками если нужен контекст.

## Утилитные команды Codex CLI

```bash
# Resume последней сессии в interactive режиме
codex resume --last

# Resume по id в interactive
codex resume <session_id>

# Continue в exec режиме (это и использует скрипт)
codex exec resume <session_id> "новое сообщение"

# Список сессий — нет нативной команды, но можно глянуть директорию
ls -lt ~/.codex/sessions/ | head -10
```

## Лимиты ChatGPT-подписки

Codex CLI использует ChatGPT-подписку (или OpenAI API ключ). Лимиты:
- 5-часовое окно (динамическое)
- Недельный квот

Скрипт **не делает pre-flight проверку** — это бессмысленно, лимит может быть достигнут любой следующей командой. При rate-limit ошибке скрипт показывает понятное сообщение и предлагает подождать.

Если rate-limit бьёт часто — переключиться на другой профиль `codex login` (другой OpenAI account) или на API ключ через `~/.codex/config.toml`:

```toml
[profiles.api]
model_provider = "openai"
api_key = "sk-..."
```

И вызвать через `--profile api`.
