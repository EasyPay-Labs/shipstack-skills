#!/usr/bin/env python3
"""
codex_review.py — отправить план/код на ревью в Codex CLI и обновить план.

Usage:
  codex_review.py --plan <path> --round <pre-impl|post-impl|post-fix|ship-readiness>
                  [--no-resume] [--print-prompt-only] [--questions "..."]

Что делает:
  1. Читает Plans/<slug>.md (frontmatter + body).
  2. Собирает артефакты: план + contracts/* + git diff (для post-* раундов).
  3. Строит промпт по шаблону round-type.
  4. Вызывает `codex exec` (новая сессия) или `codex exec resume <id>` (продолжение).
  5. Парсит findings (P1/P2/P3) и verdict (ship/block/soft-block).
  6. Записывает session_id + history в frontmatter плана.
  7. Добавляет changelog в секцию «Codex review handoff» плана.
  8. Печатает structured отчёт в stdout.

Возвращает:
  exit 0 — ревью прошло, отчёт в stdout
  exit 2 — ошибка (rate limit, auth, timeout, etc.) — текст в stderr
"""
import argparse
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

# Windows encoding fix
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


ROUND_DESCRIPTIONS = {
    "pre-impl": (
        "Pre-implementation plan review. План написан, реализация ещё не "
        "началась. Задача — catch архитектурных дыр пока дёшево чинить: "
        "missing idempotency, race-conditions в логике, contracts gaps, "
        "слабые места в layer separation, тестируемость."
    ),
    "post-impl": (
        "Post-implementation code review. Реализация завершена, тесты/линтер "
        "зелёные. Задача — найти регрессии vs план, неучтённые edge cases, "
        "проблемы в коде которые тесты не поймали (race-conditions, "
        "side-effects вне executor, leaked secrets, missing error logging)."
    ),
    "post-fix": (
        "Post-fix verification. Точечная верификация diff'а после прошлого "
        "ревью. Все P1/P2 предыдущего раунда заявлены закрытыми — проверь, "
        "что фиксы реально работают и не создали upstream-регрессий. Не "
        "переоткрывать уже закрытые findings."
    ),
    "ship-readiness": (
        "Ship-readiness review. Финальный gate перед `/ship`. Был один или "
        "несколько раундов, последний без P1/P2. Confirm ship-ready или "
        "объясни почему всё ещё нет. Особое внимание: продакшн-side эффекты "
        "(БД миграции, secrets, deployment order)."
    ),
}


# Iteration policy — какие severity ловить и как ограничивать итерации.
# Подробнее в SKILL.md → "Iteration Policy".
POLICIES = {
    "strict": {
        "severity_floor": "P1",   # Codex возвращает только P1
        "p1_max_rounds": None,
        "p2_max_rounds": 0,        # P2 не итерируем — сразу backlog
        "scope_drift_threshold": None,
        "ignore_p3": True,
        "description": "Только P1 (блокеры). P2 сразу в backlog, P3 игнор.",
    },
    "standard": {
        "severity_floor": "P2",   # Codex возвращает P1 + P2, P3 не возвращает
        "p1_max_rounds": None,
        "p2_max_rounds": 3,        # Не больше 3 раундов вокруг чисто-P2
        "scope_drift_threshold": None,
        "ignore_p3": True,
        "description": "P1 без лимита; P2 максимум 3 итерации; P3 игнор.",
    },
    "pragmatic": {
        "severity_floor": "P1",   # только блокеры
        "p1_max_rounds": 3,        # P1 кап — анти-scope-ratchet
        "p2_max_rounds": 0,        # P2 сразу в backlog
        "scope_drift_threshold": 1.3,  # план может вырасти max в 1.3× от round 1
        "ignore_p3": True,
        "description": "P1 max 3 раунда; scope-drift guard 1.3×; для quick/small "
                       "feature-add задач которые НЕ должны превратиться в refactor.",
    },
    "all": {
        "severity_floor": "P3",   # Codex возвращает всё
        "p1_max_rounds": None,
        "p2_max_rounds": None,    # Без лимита
        "scope_drift_threshold": None,
        "ignore_p3": False,
        "description": "Всё чиним без лимита (поведение до 06.05.2026).",
    },
}


SEVERITY_RANK = {"P1": 1, "P2": 2, "P3": 3}


def severity_floor_to_codex_instruction(floor: str) -> str:
    """Текст инструкции для codex, какие severity возвращать."""
    if floor == "P1":
        return (
            "ВАЖНО: Возвращай ТОЛЬКО P1 findings (ship-блокеры: data corruption, "
            "security, race в payment/inventory, broken idempotency, missing migration). "
            "P2 и P3 не упоминай — даже если заметил."
        )
    if floor == "P2":
        return (
            "ВАЖНО: Возвращай только P1 (блокеры) и P2 (нежелательно ship'ить). "
            "P3 (стиль, naming, docs, мелкие комментарии) НЕ возвращай — мы их игнорируем "
            "по политике. Не тратить раунд на формулировку P3."
        )
    return "Возвращай findings всех severity (P1/P2/P3)."


def parse_frontmatter(text: str):
    """Возвращает (frontmatter_text, body, has_frontmatter)."""
    if not text.startswith("---\n"):
        return "", text, False
    end = text.find("\n---\n", 4)
    if end < 0:
        return "", text, False
    return text[4:end], text[end + 5 :], True


def get_session_id(plan_text: str):
    m = re.search(r"^codex_session_id:\s*(\S+)", plan_text, re.MULTILINE)
    if not m:
        return None
    val = m.group(1).strip().strip("\"'")
    return val if val and val != "unknown" else None


def get_prev_rounds_count(plan_text: str):
    """Считает уже записанные раунды по строкам -- {round: N, ..."""
    return len(re.findall(r"^\s*-\s*\{round:\s*\d+", plan_text, re.MULTILINE))


def get_policy_from_frontmatter(plan_text: str):
    """Возвращает имя политики из frontmatter поля iteration_policy, или None."""
    m = re.search(r"^iteration_policy:\s*(\S+)", plan_text, re.MULTILINE)
    if not m:
        return None
    val = m.group(1).strip().strip("\"'")
    return val if val in POLICIES else None


def parse_round_entry(line: str):
    """Извлекает finding-counts из строки вида:
    `  - {round: 2, type: post-fix, date: ..., findings: {P1: 0, P2: 1, P3: 0}, verdict: soft-block}`
    Возвращает dict с counts/verdict/type или None если не парсится.
    """
    m = re.search(
        r"round:\s*(\d+).*?type:\s*([\w-]+).*?"
        r"findings:\s*\{P1:\s*(\d+),\s*P2:\s*(\d+),\s*P3:\s*(\d+)\}.*?"
        r"verdict:\s*([\w-]+)",
        line,
    )
    if not m:
        return None
    return {
        "round": int(m.group(1)),
        "type": m.group(2),
        "P1": int(m.group(3)),
        "P2": int(m.group(4)),
        "P3": int(m.group(5)),
        "verdict": m.group(6),
    }


def get_prev_rounds(plan_text: str):
    """Возвращает list of dicts (parsed entries из codex_rounds)."""
    out = []
    for line in plan_text.splitlines():
        entry = parse_round_entry(line)
        if entry:
            out.append(entry)
    return out


def count_p2_only_rounds(rounds):
    """Считает кол-во последних подряд раундов где P1==0 и P2>0.
    Используется для проверки p2_max_rounds лимита.
    Не обнуляется на ship-readiness — это всё-равно итерации.
    """
    count = 0
    for entry in reversed(rounds):
        if entry["P1"] == 0 and entry["P2"] > 0:
            count += 1
        else:
            break
    return count


def count_p1_rounds(rounds):
    """Считает кол-во последних подряд раундов где P1>0.
    Используется для p1_max_rounds лимита (анти-scope-ratchet).
    """
    count = 0
    for entry in reversed(rounds):
        if entry["P1"] > 0:
            count += 1
        else:
            break
    return count


def get_plan_size_at_round_1(plan_text: str):
    """Возвращает размер плана зафиксированный при round 1 (frontmatter поле).
    Если не записан — None.
    """
    m = re.search(r"^plan_size_at_round_1:\s*(\d+)", plan_text, re.MULTILINE)
    if not m:
        return None
    return int(m.group(1))


def ensure_plan_size_at_round_1(plan_path: Path, body_size: int):
    """Один раз записывает размер body плана в frontmatter — для scope drift детектора.
    Записывает только если поле ещё не существует (round 1).
    """
    text = plan_path.read_text(encoding="utf-8")
    fm_text, body, has_fm = parse_frontmatter(text)
    if not has_fm:
        return
    if re.search(r"^plan_size_at_round_1:", fm_text, re.MULTILINE):
        return  # уже есть
    fm_text = fm_text.rstrip() + f"\nplan_size_at_round_1: {body_size}"
    plan_path.write_text("---\n" + fm_text + "\n---\n" + body, encoding="utf-8")


def find_project_root(plan_path: Path) -> Path:
    cur = plan_path.resolve().parent
    while cur != cur.parent:
        if (cur / ".git").exists() or (cur / "CLAUDE.md").exists():
            return cur
        cur = cur.parent
    return plan_path.resolve().parent.parent


def collect_contracts(project_root: Path, max_files=10, max_per_file=8000):
    """Читает contracts/ если есть. Возвращает список (rel_path, content)."""
    contracts_dir = project_root / "contracts"
    if not contracts_dir.exists() or not contracts_dir.is_dir():
        return []
    out = []
    for f in sorted(contracts_dir.rglob("*")):
        if not f.is_file():
            continue
        if f.suffix not in (".md", ".ts", ".sql", ".json", ".yaml", ".yml"):
            continue
        try:
            content = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        out.append((f.relative_to(project_root), content[:max_per_file]))
        if len(out) >= max_files:
            break
    return out


def collect_git_diff(project_root: Path, max_chars=80_000):
    """Возвращает git diff main...HEAD или master...HEAD. Пусто если не git repo."""
    for base in ("main", "master"):
        try:
            out = subprocess.check_output(
                ["git", "diff", f"{base}...HEAD"],
                cwd=str(project_root),
                stderr=subprocess.DEVNULL,
                timeout=30,
            ).decode("utf-8", errors="replace")
            if out.strip():
                return out[:max_chars], base
        except Exception:
            continue
    return "", None


def build_prompt(round_type, round_num, plan_path, plan_body, contracts, diff, diff_base, questions, policy):
    parts = [
        f"## Round {round_num}: {round_type} review",
        "",
        ROUND_DESCRIPTIONS[round_type],
        "",
        severity_floor_to_codex_instruction(policy["severity_floor"]),
        "",
        "Сообщение самодостаточно — прошлой истории чата ты не видишь, но если "
        "это resume сессии, помнишь предыдущие раунды.",
        "",
        f"=== План ({plan_path.name}) ===",
        "",
        plan_body,
    ]

    for rel, content in contracts:
        parts.append("")
        parts.append(f"=== contracts/{rel.as_posix() if hasattr(rel, 'as_posix') else rel} ===")
        parts.append("")
        parts.append(content)

    if diff:
        parts.append("")
        parts.append(f"=== git diff {diff_base}...HEAD ===")
        parts.append("")
        parts.append(diff)

    if questions:
        parts.append("")
        parts.append("### Конкретные вопросы")
        parts.append("")
        parts.append(questions)

    floor = policy["severity_floor"]
    if floor == "P1":
        severity_note = "Возвращай только P1 (блокеры). P2/P3 пропускай по политике."
    elif floor == "P2":
        severity_note = "Возвращай P1 и P2. P3 пропускай (стиль/naming/docs не итерируем)."
    else:
        severity_note = "Возвращай P1, P2, P3."

    parts.append("")
    parts.append(
        f"""### Scope discipline (важно — читай до того как формулировать findings)

Этот раунд про **конкретное изменение** в плане/diff'е. Не про идеальную систему.

1. **Категория finding'а — обязательна.** Каждый finding пометь:
   - `[NEW]` — баг введён ИЛИ обнажён (стал реально достижим) ЭТИМ изменением
   - `[PRE-EXISTING]` — баг существует в main до этого PR; новое изменение его трогает но не создаёт

   `[PRE-EXISTING]` НЕ блокирует ship этого PR. Максимум P2 с пометкой
   «follow-up plan recommended». Если для фикса нужен архитектурный refactor —
   НЕ предлагай фикс в этом раунде, рекомендуй создать отдельный hardening plan.

2. **Real-world likelihood — обязательна для P1.** К каждому P1 добавь строку:
   `Real-world likelihood: high | medium | low | theoretical`

   - `theoretical` (требует поведения системы которого автор плана явно не описывает —
     revocation flow, admin override которого нет, race в endpoint известно
     не-concurrent'ном) → понижай до P2 или отбрасывай.
   - `low` для платежей/денег = всё ещё P1; для аналитики/логов = P2.
   - Если не уверен в likelihood — пиши `unknown` и формулируй как открытый вопрос
     для product, не как P1.

3. **Scope inflation — антипаттерн.** Не предлагай фиксы которые требуют:
   - >3 новых нод в workflow / >2 новых файлов
   - >1 нового поля в contract / новой таблицы / нового миграционного шага
   - изменения fingerprint canonical / добавления versioning / runtime compat path

   Если фикс реально требует этого — это сигнал что задача больше чем выглядит.
   Рекомендуй split: «оставить минимальный scope, вынести X в follow-up plan
   `<feature>-fundament-hardening.md`», а не закрывать через rework.

4. **Уважай явные out-of-scope.** Если в плане есть секция «Out of scope»
   или «Resolved decisions» — finding'и из этих списков НЕ возвращай. Автор
   уже принял решение, твой раунд не должен переоткрывать.

### Что хочу на выходе

1. **Findings** — строго формата (один на строку):
   `[NEW|PRE-EXISTING] [P1|P2|P3] <title> | <file>:<line-range> | <rationale>`

   Для каждого P1 — отдельная следующая строка:
   `Real-world likelihood: <high|medium|low|theoretical|unknown>`

   Severity:
   - P1 — блокирует ship (data corruption, security, race в payment/inventory, broken idempotency, missing migration). Только если likelihood ≥ low И категория [NEW].
   - P2 — нежелательно ship'ить (analytics broken, error-logging gaps, contract mismatch, edge case с low impact)
   - P3 — nice to fix (стиль, naming, docs)

   {severity_note}

2. **Verdict** — одна строка:
   `Verdict: ship` | `Verdict: block` | `Verdict: soft-block`

3. **Открытые вопросы для product** (только если есть launch decisions требующие явного апрува).

Ответ на русском. Если ship-able — скажи explicit. Если post-fix — подтверди закрытие предыдущих findings или объясни что не закрыто."""
    )
    return "\n".join(parts)


def call_codex(prompt: str, session_id, resume, project_root, timeout=600, model=None):
    """Возвращает (response, new_session_id, error)."""
    # Resolve full path to codex (Windows: codex.CMD/.cmd; *nix: codex).
    # subprocess.run без shell=True не находит .CMD по basename.
    codex_bin = shutil.which("codex")
    if not codex_bin:
        return None, None, "codex CLI не найден в PATH. Проверь установку Codex (`where codex` / `which codex`)."

    # `-c mcp_servers={}` — отключаем MCP-серверы из user config.toml на это
    # вызывание. Если у пользователя есть «битый» mcp_server (например, путь
    # к Cursor extension, которое обновилось/переустановилось), codex exec
    # падает на этапе init с `failed to start: cannot find the path`. Для
    # ревью MCP-серверы не нужны, надёжнее отключить.
    # `codex exec` принимает `-C <path>`, а `codex exec resume` — нет
    # (codex CLI 0.128.0). Поэтому для resume не передаём `-C`, а
    # запускаем subprocess в нужном `cwd=` — даёт тот же эффект,
    # codex resume берёт project root из текущей директории.
    is_resume = resume and session_id
    if is_resume:
        cmd = [codex_bin, "exec", "resume", session_id]
    else:
        cmd = [codex_bin, "exec"]
    if model:
        cmd.extend(["-m", model])
    cmd.extend(["-c", "mcp_servers={}", "--skip-git-repo-check"])
    if not is_resume:
        cmd.extend(["-C", str(project_root)])
    cmd.append("-")

    try:
        result = subprocess.run(
            cmd,
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(project_root),
        )
    except subprocess.TimeoutExpired:
        return None, None, f"Timeout: codex не ответил за {timeout}с. Попробуй позже или сократи план."
    except FileNotFoundError:
        return None, None, "codex CLI не запустился (FileNotFoundError). Возможно нужен `codex login`."

    err_lower = (result.stderr or "").lower()
    if result.returncode != 0:
        # Precise rate-limit markers ONLY. A bare "rate limit"/"quota" substring also shows up
        # in codex's INFORMATIONAL banner ("X% of rate limit used", reset-time notices), which
        # falsely flagged an available codex as rate-limited (2026-06-20: a failed session-resume
        # printed a banner mentioning "rate limit" → wrapper said rate-limit while `codex exec`
        # worked fine and the real failure was the resume). Match only actual error phrasings;
        # anything else falls through to the generic branch that surfaces the real stderr.
        rate_markers = (
            "429",
            "too many requests",
            "rate_limit_exceeded",
            "rate limit reached",
            "rate limit exceeded",
            "rate-limited",
            "usage limit reached",
            "you've hit your usage limit",
            "quota exceeded",
        )
        if any(m in err_lower for m in rate_markers):
            return None, None, (
                "Rate limit от Codex. Подожди 5-15 минут и попробуй снова. "
                "Окно лимита у ChatGPT-подписки динамическое (5 час / неделя). "
                "NB: квота CLI и UI ОБЩАЯ — проверь прямым `codex exec \"Reply OK\"`; "
                "если работает, это ложный детект → перезапусти (можно --no-resume). "
                f"Stderr: {result.stderr.strip()[:300]}"
            )
        if "requires a newer version of codex" in err_lower or "model requires a newer" in err_lower:
            return None, None, (
                "Модель из ~/.codex/config.toml требует более новый Codex CLI. "
                "Варианты: (1) `npm i -g @openai/codex@latest` чтобы обновить CLI, "
                "(2) запустить с `--model gpt-5` чтобы override на стабильную модель, "
                "(3) поменять `model = ...` в `~/.codex/config.toml` на поддерживаемую."
            )
        if "auth" in err_lower or "login" in err_lower or "unauthorized" in err_lower:
            return None, None, "Codex CLI не авторизован — запусти `codex login`."
        if "not found" in err_lower and session_id:
            # Session expired or invalid — retry as new session
            return call_codex(prompt, None, False, project_root, timeout, model=model)
        return None, None, f"Codex error (exit {result.returncode}): {result.stderr.strip()[:500]}"

    response = result.stdout or ""
    new_sid = extract_session_id(result.stdout, result.stderr) or session_id
    return response, new_sid, None


def extract_session_id(stdout: str, stderr: str):
    """Пытается достать session_id из вывода codex или из ~/.codex/sessions/."""
    for text in (stderr or "", stdout or ""):
        m = re.search(r"session[_\s-]?id[:\s\"']+([a-f0-9-]{8,})", text, re.IGNORECASE)
        if m:
            return m.group(1)
    # Fallback: latest session file in ~/.codex/sessions/
    sessions_dir = Path.home() / ".codex" / "sessions"
    if sessions_dir.exists():
        candidates = list(sessions_dir.rglob("*.jsonl"))
        if candidates:
            latest = max(candidates, key=lambda p: p.stat().st_mtime)
            m = re.search(r"([a-f0-9]{8}-[a-f0-9-]+)", latest.stem)
            if m:
                return m.group(1)
    return None


def parse_response(response: str):
    """Извлечь findings (severity, title, location, rationale) и verdict."""
    findings = []
    pattern = re.compile(
        r"\[?(P[123])\]?\s+(.+?)\s*\|\s*([^|\n]+?)\s*\|\s*([^\n]+)",
    )
    for m in pattern.finditer(response):
        findings.append(
            {
                "severity": m.group(1),
                "title": m.group(2).strip().strip("*").strip(),
                "location": m.group(3).strip(),
                "rationale": m.group(4).strip(),
            }
        )

    verdict = None
    for v_pattern, label in (
        (r"verdict[:\s]+\**ship[\s-]*ready\**", "ship"),
        (r"verdict[:\s]+\**ship[\s-]*able\**", "ship"),
        (r"verdict[:\s]+\**ship\**(?!-)", "ship"),
        (r"verdict[:\s]+\**soft[\s-]*block\**", "soft-block"),
        (r"verdict[:\s]+\**block\**", "block"),
    ):
        if re.search(v_pattern, response, re.IGNORECASE):
            verdict = label
            break

    counts = {"P1": 0, "P2": 0, "P3": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1

    return findings, counts, verdict


def ensure_policy_in_frontmatter(plan_path: Path, policy_name: str):
    """Если в frontmatter ещё нет `iteration_policy:` — записать.
    Идея: первый run скрипта фиксирует политику в плане, дальше она не меняется
    без явного override. Это делает frontmatter single source of truth.
    """
    text = plan_path.read_text(encoding="utf-8")
    fm_text, body, has_fm = parse_frontmatter(text)
    if not has_fm:
        return  # frontmatter добавит update_plan, политику впишем в следующий раз
    if re.search(r"^iteration_policy:", fm_text, re.MULTILINE):
        return  # уже есть
    fm_text = fm_text.rstrip() + f"\niteration_policy: {policy_name}"
    plan_path.write_text("---\n" + fm_text + "\n---\n" + body, encoding="utf-8")


def update_plan(plan_path: Path, round_num, round_type, session_id, counts, verdict):
    text = plan_path.read_text(encoding="utf-8")
    today = date.today().isoformat()
    sid = session_id or "unknown"
    round_line = (
        f"  - {{round: {round_num}, type: {round_type}, date: {today}, "
        f"findings: {{P1: {counts['P1']}, P2: {counts['P2']}, P3: {counts['P3']}}}, "
        f"verdict: {verdict or 'unknown'}}}"
    )

    fm_text, body, has_fm = parse_frontmatter(text)

    if has_fm:
        # Update or add codex_session_id
        if re.search(r"^codex_session_id:", fm_text, re.MULTILINE):
            fm_text = re.sub(
                r"^codex_session_id:.*$",
                f"codex_session_id: {sid}",
                fm_text,
                count=1,
                flags=re.MULTILINE,
            )
        else:
            fm_text = fm_text.rstrip() + f"\ncodex_session_id: {sid}"

        # Append round to codex_rounds (or create)
        if re.search(r"^codex_rounds:", fm_text, re.MULTILINE):
            lines = fm_text.split("\n")
            insert_at = None
            in_rounds = False
            for i, line in enumerate(lines):
                if line.startswith("codex_rounds:"):
                    in_rounds = True
                    insert_at = i + 1
                    continue
                if in_rounds:
                    if line.startswith("  -") or line.startswith("    "):
                        insert_at = i + 1
                    elif line and not line.startswith(" "):
                        break
            if insert_at is None:
                insert_at = len(lines)
            lines.insert(insert_at, round_line)
            fm_text = "\n".join(lines)
        else:
            fm_text = fm_text.rstrip() + f"\ncodex_rounds:\n{round_line}"

        text = "---\n" + fm_text + "\n---\n" + body
    else:
        new_fm = f"codex_session_id: {sid}\ncodex_rounds:\n{round_line}"
        text = "---\n" + new_fm + "\n---\n" + text

    # Append changelog block
    changelog_entry = (
        f"\n### Round {round_num} ({round_type}) — {today}\n\n"
        f"Findings: P1×{counts['P1']}, P2×{counts['P2']}, P3×{counts['P3']}. "
        f"Verdict: **{verdict or 'unknown'}**.\n\n"
        f"Codex session: `{sid}`. Полный ответ — см. чат / `~/.codex/sessions/`.\n"
    )

    section_re = re.compile(
        r"(## Codex review handoff[\s\S]*?)(?=\n## |\Z)", re.MULTILINE
    )
    if section_re.search(text):
        text = section_re.sub(
            lambda m: m.group(1).rstrip() + "\n" + changelog_entry, text, count=1
        )
    else:
        text = (
            text.rstrip()
            + "\n\n## Codex review handoff\n\n### Уже отработанные блокеры\n"
            + changelog_entry
        )

    plan_path.write_text(text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, help="Путь к Plans/<slug>.md")
    parser.add_argument(
        "--round",
        required=True,
        choices=list(ROUND_DESCRIPTIONS.keys()),
        help="Тип раунда ревью",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Запустить новую сессию даже если есть codex_session_id",
    )
    parser.add_argument(
        "--print-prompt-only",
        action="store_true",
        help="Не вызывать codex, просто напечатать промпт (для отладки)",
    )
    parser.add_argument(
        "--questions",
        default="",
        help="Дополнительные вопросы для ревьюера",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="Таймаут codex exec в секундах (default 600)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override модели codex exec (например `gpt-5`). Без флага — берётся из ~/.codex/config.toml",
    )
    parser.add_argument(
        "--policy",
        choices=list(POLICIES.keys()),
        default=None,
        help=(
            "Iteration policy. По умолчанию читается из frontmatter поля "
            "`iteration_policy:`, иначе `standard` (P1 без лимита, P2 max 3 итерации, P3 игнор). "
            "Варианты: strict (только P1), standard (default), pragmatic (P1 max 3 + scope-drift guard), all (всё без лимита)."
        ),
    )
    parser.add_argument(
        "--p2-max-rounds",
        type=int,
        default=None,
        help="Override P2-итерационного капа из политики (0 = P2 сразу backlog).",
    )
    parser.add_argument(
        "--p1-max-rounds",
        type=int,
        default=None,
        help="Override P1-итерационного капа (анти-scope-ratchet). По умолчанию из политики.",
    )
    parser.add_argument(
        "--scope-drift-threshold",
        type=float,
        default=None,
        help="Override порог scope drift (например 1.3 = плану позволено вырасти max в 1.3× от round 1).",
    )
    parser.add_argument(
        "--severity-floor",
        choices=["P1", "P2", "P3"],
        default=None,
        help="Override какие severity вообще возвращать (P1 — только блокеры, P2 — P1+P2, P3 — всё).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Игнорировать iteration cap'ы и scope-drift guard, запускать раунд всё-равно.",
    )
    args = parser.parse_args()

    plan_path = Path(args.plan).resolve()
    if not plan_path.exists():
        print(f"ERROR: план не найден: {plan_path}", file=sys.stderr)
        sys.exit(2)

    text = plan_path.read_text(encoding="utf-8")
    fm_text, body, has_fm = parse_frontmatter(text)
    session_id = None if args.no_resume else get_session_id(text)
    prev_rounds = get_prev_rounds(text)
    round_num = len(prev_rounds) + 1

    # --- Iteration policy ---
    policy_name = args.policy or get_policy_from_frontmatter(text) or "standard"
    policy = dict(POLICIES[policy_name])  # копия — чтобы override не мутировал глобал
    if args.p2_max_rounds is not None:
        policy["p2_max_rounds"] = args.p2_max_rounds
    if args.p1_max_rounds is not None:
        policy["p1_max_rounds"] = args.p1_max_rounds
    if args.scope_drift_threshold is not None:
        policy["scope_drift_threshold"] = args.scope_drift_threshold
    if args.severity_floor:
        policy["severity_floor"] = args.severity_floor

    # P2-iteration cap check (только для post-fix — pre-impl и post-impl всегда запускаем)
    p2_only_count = count_p2_only_rounds(prev_rounds)
    cap = policy["p2_max_rounds"]
    if (
        args.round == "post-fix"
        and cap is not None
        and p2_only_count >= cap
        and not args.force
    ):
        print("=" * 60)
        print(f"⚠️  P2 iteration cap reached: {p2_only_count} раунд(ов) подряд только-P2.")
        print(f"   Политика '{policy_name}' допускает максимум {cap} итераций вокруг чисто-P2 findings.")
        print("   Рекомендация: оставшиеся P2 — в backlog с product-апрувом, переход на /ship.")
        print(f"   Если хочешь продолжить итерироваться — добавь --force или --policy all.")
        print("=" * 60)
        sys.exit(3)

    # P1-iteration cap check (анти-scope-ratchet) — для всех round-types кроме первого
    p1_count = count_p1_rounds(prev_rounds)
    p1_cap = policy.get("p1_max_rounds")
    if (
        round_num > 1
        and p1_cap is not None
        and p1_count >= p1_cap
        and not args.force
    ):
        print("=" * 60)
        print(f"⚠️  P1 iteration cap reached: {p1_count} раунд(ов) подряд с открытыми P1.")
        print(f"   Политика '{policy_name}' допускает максимум {p1_cap} P1-раундов.")
        print(f"   Это сигнал scope ratchet: каждый новый раунд закрывается через расширение")
        print(f"   плана, что обнажает новое противоречие. Перестань итерироваться.")
        print()
        print(f"   Что делать:")
        print(f"   1. Откатить план к минимальной версии (round 1) и принять оставшиеся P1")
        print(f"      как known limitations с записью в Out of scope / follow-up plan.")
        print(f"   2. Пересмотреть scope с пользователем — возможно задача больше чем выглядела.")
        print(f"   3. Если действительно надо продолжить — `--force` или `--policy all`.")
        print("=" * 60)
        sys.exit(4)

    # Scope drift detection — план растёт, P1 не закрывается
    drift_threshold = policy.get("scope_drift_threshold")
    plan_size_now = len(body)
    plan_size_at_r1 = get_plan_size_at_round_1(text)
    if (
        round_num > 1
        and drift_threshold is not None
        and plan_size_at_r1 is not None
        and plan_size_now / plan_size_at_r1 > drift_threshold
        and p1_count > 0
        and not args.force
    ):
        ratio = plan_size_now / plan_size_at_r1
        print("=" * 60)
        print(f"⚠️  SCOPE DRIFT detected:")
        print(f"   План вырос в {ratio:.2f}× с round 1 ({plan_size_at_r1:,} → {plan_size_now:,} chars).")
        print(f"   P1 findings всё ещё открыты ({p1_count} раунд(ов) подряд).")
        print(f"   Порог '{policy_name}': {drift_threshold:.2f}×.")
        print()
        print(f"   Это scope ratchet: закрытие finding'ов через расширение плана.")
        print(f"   Рекомендация: rollback к round-1 версии плана, вынести архитектурные")
        print(f"   находки в follow-up `<feature>-fundament-hardening.md`.")
        print(f"   Если действительно надо продолжить — `--force` или `--policy all`.")
        print("=" * 60)
        sys.exit(4)

    project_root = find_project_root(plan_path)
    contracts = collect_contracts(project_root)
    diff, diff_base = ("", None)
    if args.round in ("post-impl", "post-fix", "ship-readiness"):
        diff, diff_base = collect_git_diff(project_root)

    prompt = build_prompt(
        args.round, round_num, plan_path, body, contracts, diff, diff_base, args.questions, policy
    )

    if args.print_prompt_only:
        print(prompt)
        return

    print(f"→ Round {round_num} ({args.round}) — {plan_path.name}")
    print(f"  Project root: {project_root}")
    print(f"  Policy: {policy_name} ({policy['description']})")
    if session_id:
        print(f"  Resuming codex session: {session_id}")
    else:
        print("  New codex session")
    if contracts:
        print(f"  Contracts attached: {len(contracts)} file(s)")
    if diff:
        print(f"  Git diff attached: {len(diff)} chars (base: {diff_base})")
    if p2_only_count > 0:
        print(f"  P2-only rounds so far: {p2_only_count} (cap: {cap if cap is not None else '∞'})")
    if p1_count > 0:
        print(f"  P1 rounds in a row: {p1_count} (cap: {p1_cap if p1_cap is not None else '∞'})")
    if plan_size_at_r1 is not None and round_num > 1:
        ratio = plan_size_now / plan_size_at_r1
        threshold_str = f"{drift_threshold:.2f}×" if drift_threshold is not None else "off"
        print(f"  Plan size: {plan_size_now:,} chars ({ratio:.2f}× round 1; drift cap: {threshold_str})")
    print()

    response, new_sid, error = call_codex(
        prompt,
        session_id=session_id,
        resume=bool(session_id),
        project_root=project_root,
        timeout=args.timeout,
        model=args.model,
    )

    if error:
        print(f"⚠️  {error}", file=sys.stderr)
        sys.exit(2)

    findings, counts, verdict = parse_response(response)

    print("=" * 60)
    print(
        f"## Round {round_num} ({args.round}) — "
        f"{len(findings)} findings, verdict: {verdict or 'unknown'}"
    )
    print(f"   P1×{counts['P1']}, P2×{counts['P2']}, P3×{counts['P3']}")
    if findings:
        print()
        print("### Findings")
        for f in findings:
            print(
                f"- [{f['severity']}] {f['title']} | {f['location']} | {f['rationale']}"
            )
    print()
    print("### Полный ответ Codex")
    print(response.strip())
    print("=" * 60)

    update_plan(plan_path, round_num, args.round, new_sid, counts, verdict)
    print(f"\n✅ План обновлён: {plan_path}")
    if new_sid:
        print(f"   codex_session_id: {new_sid}")

    # Сохраняем policy в frontmatter если её там не было — чтобы зафиксировать как single source.
    if get_policy_from_frontmatter(text) is None:
        ensure_policy_in_frontmatter(plan_path, policy_name)

    # Зафиксировать размер плана при первом раунде — для scope drift детектора в следующих раундах.
    if round_num == 1 and plan_size_at_r1 is None:
        ensure_plan_size_at_round_1(plan_path, plan_size_now)

    # Iteration cap warning после раунда — для post-fix считаем «новый» счётчик.
    if args.round == "post-fix" and counts["P1"] == 0 and counts["P2"] > 0:
        new_count = p2_only_count + 1
        if cap is not None:
            remaining = cap - new_count
            if remaining <= 0:
                print(
                    f"\n⚠️  P2 iteration cap достигнут ({new_count}/{cap}). "
                    f"Следующий post-fix будет блокирован без --force. "
                    f"Рекомендация: оставшиеся P2 — в backlog, переход на /ship."
                )
            elif remaining == 1:
                print(
                    f"\n⚠️  Остался 1 раунд до P2 iteration cap ({new_count}/{cap})."
                )

    # P1 cap / scope drift early warning — после раунда, до следующего вызова.
    if counts["P1"] > 0 and round_num > 1:
        new_p1_count = p1_count + 1
        if p1_cap is not None and new_p1_count >= p1_cap:
            print(
                f"\n⚠️  P1 cap почти достигнут ({new_p1_count}/{p1_cap}). "
                f"Если следующий раунд снова вернёт P1 — будет блок без --force. "
                f"Рекомендация: проверь, не ratchet ли это (план растёт, а не закрывается)."
            )
        if drift_threshold is not None and plan_size_at_r1:
            ratio = plan_size_now / plan_size_at_r1
            if ratio > drift_threshold * 0.85:  # за 15% до порога — предупреждение
                print(
                    f"\n⚠️  План приближается к scope drift cap "
                    f"({ratio:.2f}× / {drift_threshold:.2f}×). "
                    f"Подумай — это закрытие finding'ов или scope ratchet?"
                )


if __name__ == "__main__":
    main()
