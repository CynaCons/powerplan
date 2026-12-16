# PowerPlan for agents

PowerPlan (`powerplan-mcp`) is an MCP server over a project's plan file
(`PLAN.md`, or a `pln_*.md`). The plan is Markdown: iterations with goals and
checkbox tasks. You read and change it through small tools, never by editing the
file. The person may have the same plan open in the PowerPlan editor
(`powerplan web`) and sees your changes live.

This file has two parts: **using PowerPlan** (you have its tools) and **working on
this repository** (you were asked to change PowerPlan itself).

## Part 1: using PowerPlan

### The plan format

```markdown
# Pulse — Plan
**Goal:** A status page a small team can set up in ten minutes.
**Agent:** claude                         ← the agent that runs this plan (optional)

## v0.1 — Status page MVP                 ← a unit (major)
### v0.1.2 — Public page (ACTIVE)         ← an iteration; the current one is worked now
**Goal:** Visitors see what is up and what is down.
- [x] Status page layout [agent: aider]   ← a task, signed by who did it
- [ ] Incident timeline [agent: aider]
  - [x] Timeline component                ← a subtask (two spaces in)
- [ ] Owner request: pick the DNS provider  ← waits on the person

## Backlog
- Dark theme
```

Anything else in the file (prose, tables) is kept as it is.

### Every session

1. `show_miniplan`: the current iteration, verbatim. Start here; never read the
   whole file. (`create_plan` if there is no plan yet.)
2. Register work as tasks **before** doing it (`add_task`, `add_tasks`,
   `add_subtask`). Pass `agent="your-name"` so the line is signed `[agent: your-name]`.
3. Tick with `complete_task` / `complete_subtask` only when the work is done **and
   verified** (tests run, result checked), not when a worker says so.
4. Several different changes at once → one `apply_ops` call (atomic; `dry_run` to
   check first). See [docs/BULK.md](docs/BULK.md).
5. End the turn with a miniplan in your reply ([docs/MINIPLAN.md](docs/MINIPLAN.md)),
   then `show_current_iteration` pasted verbatim in a code block.

### Writing safely next to others

Every write result carries `plan_version`. Pass it back as `base_version` on your
next write. If the person (in the editor) or another agent changed the plan in
between, your write is refused with `StaleVersion` and the current version:
re-read (`show_miniplan` or `get_iteration`), then redo your change. Never retry
blindly with a fresh version; you would overwrite their edit.

### Other tools you will want

| Need | Tool |
|---|---|
| One iteration, as JSON | `get_iteration(version)`, `get_current_iteration` |
| Find something | `find_task`, `list_iterations`, `get_backlog` |
| Lifecycle | `create_iteration`, `start_iteration`, `close_iteration`, `defer_task` |
| Say who runs the plan | `set_plan_agent(name)` → `**Agent:** name` |
| Show the person the plan | `open_plan(plan_path, agent)`: opens it in the editor as a tab with your name |
| Check structure | `check_plan` |

Every tool takes an optional `plan_path`; by default the nearest `PLAN.md` above
the working directory.

### With the rest of the Power tools

[PowerSpawn](https://github.com/CynaCons/PowerSpawn)'s `kickoff_plan(plan=…)` turns
the current iteration into cards on an Agent Board and returns one ready
`spawn_*` per card; each worker ticks its own task when it succeeds, and
`sync_plan` reconciles board and plan. [PowerScroll](https://github.com/CynaCons/PowerScroll)
shows the plan as a page beside its Agent Board.

## Part 2: working on this repository

**UI work: read the [Power tools app template](https://github.com/CynaCons/PowerScroll/blob/main/docs/APP.md) first.** It is the one
shared spec for every Power tools app (shipping form, update flow, header and
logo, Settings, toolbars, panels, theme, agent bridge, MCP parity) and lists
where this app still differs. Update its lines for this app when you change them.

`PLAN.md` is the backbone of this repo and is written **only** through the
powerplan MCP tools (`uvx powerplan-mcp`). Never hand-edit it.

- **Session start:** `show_miniplan` (or `get_current_iteration`). Do not read
  all of `PLAN.md`.
- **During the turn:** register work as tasks before doing it; tick with
  `complete_task` once it is done and verified. Several *different* changes at
  once (tick, add, backlog, close) → one `apply_ops` call, which applies them
  atomically — see [docs/BULK.md](docs/BULK.md).
- **Turn end:** print a **miniplan** — see [docs/MINIPLAN.md](docs/MINIPLAN.md)
  — then paste `show_current_iteration` verbatim in a ``` code block.
- **Tests:** `pip install -e ".[dev]"`, then `pytest -q`.
- **Code map:** `powerplan/plan_parser.py` (tolerant reader), `plan_writer.py`
  (surgical writer), `mutations.py`, `views.py`, `server.py` (MCP tools),
  `editing.py` (editor row ops), `web.py` + `web/` and [docs/WEB.md](docs/WEB.md) (the editor).
- **Releasing:** [docs/RELEASING.md](docs/RELEASING.md).

Skills: `.claude/skills/`, `.cursor/skills/`, `.codex/skills/`, `.grok/skills/`
(`miniplan`, `release-powerplan`). `.cursor/rules/miniplan.mdc` mirrors the
miniplan rule for Cursor rule-based setups.
