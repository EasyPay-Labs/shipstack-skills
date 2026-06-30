# ShipStack Skills

Harness-engineering skills for shipping apps fast with AI coding agents — plan,
review, reflect. Built for [Claude Code](https://docs.claude.com/en/docs/claude-code)
and compatible agent CLIs that load Markdown skills.

The premise: vibe-coding gets you a prototype, but shipping needs a **harness** —
explicit contracts, verification loops, adversarial review, and an honest paper
trail. These three skills give an agent that harness without you babysitting
every step.

## The loop

```
  ┌──────────────────┐     ┌──────────────┐     ┌───────────────┐
  │ harness-planning │ ──► │ codex-review │ ──► │ task-reflect  │
  │  plan + contracts│     │  adversarial │     │  honest close │
  └──────────────────┘     │    review    │     │  + knowledge  │
            ▲              └──────────────┘     └───────┬───────┘
            └─────────────── next task ◄────────────────┘
```

## Skills

| Skill | What it does |
|-------|--------------|
| [harness-planning](harness-planning/SKILL.md) | Turns business requirements into an agent-ready plan: contracts, file structure, testing/analytics/error-logging coverage, and verification criteria. Leaves a `Plans/<slug>.md` + `BACKLOG.md` trail in your repo. |
| [codex-review](codex-review/SKILL.md) | Sends the plan or the diff to an independent reviewer (OpenAI Codex CLI) for adversarial review — pre-impl, post-impl, post-fix, ship-readiness. Parses findings (P1/P2/P3) and verdict, tracks rounds, and caps runaway iteration loops. |
| [task-reflect](task-reflect/SKILL.md) | After a task is built, writes a self-contained `Reflections/<slug>.md`: plan vs reality, a "did I actually do it" checklist, sketchy spots, reviewer hints, and knowledge candidates. Pasteable into any reviewer model with one line. |

Each skill is self-documenting — open its `SKILL.md`.

## Why these together

Single-model review is weak verification: the author and the reviewer think
alike and miss the same holes. The loop fixes that with an **independent reviewer
on a different model** and a verification trail that survives the conversation:

- **Plan before code** — contracts written once; the agent imports, never guesses.
- **Verify with a tool, not a vibe** — rules that aren't auto-checked get broken.
- **Adversarial review** — a different model catches what your model won't.
- **Honest reflection** — `not run` is written as `not run`, never dressed up.

## Install

Skills live in `~/.claude/skills/`. Copy the folders you want:

```bash
git clone https://github.com/EasyPay-Labs/shipstack-skills
cp -r shipstack-skills/harness-planning ~/.claude/skills/
cp -r shipstack-skills/codex-review     ~/.claude/skills/
cp -r shipstack-skills/task-reflect     ~/.claude/skills/
```

Then ask your agent to "plan this feature", "send it to codex review", or
"write the reflection" — the skills trigger by description.

### Requirements

- **harness-planning** / **task-reflect** — no dependencies; pure Markdown.
- **codex-review** — the [OpenAI Codex CLI](https://github.com/openai/codex) in
  `PATH` (`codex login`) and Python 3.10+. The reviewer model is pluggable; Codex
  is the default.

## License

[MIT](LICENSE) — © 2026 ShipStack.
