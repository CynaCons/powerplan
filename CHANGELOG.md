# Changelog

## 0.14.3 — 2027-01-01

- The MCP Registry, README and site title now say what the tool does: "PowerPlan:
  your PLAN.md, shared with your AI agents". The PyPI summary says it too. No code
  changes; the ID stays `io.github.CynaCons/powerplan`.

## 0.14.2 — 2026-12-31

- The MCP Registry entry is titled "PowerPlan", like the other Power tools, and
  has an icon. The ID stays `io.github.CynaCons/powerplan`; no code changes.

## 0.14.1 — 2026-12-17

- `powerplan web`: tab names and the agent chip no longer overlap. A tab keeps
  its width: a long plan name ellipsizes at 28 characters, the agent chip at
  128 px (full name on hover), and the progress ring and × never shrink. When
  the tabs no longer fit, the tab bar scrolls sideways; redraws keep its
  position and bring the active tab into view.

## 0.14.0 — 2026-12-10

The editor, embeddable with an Agent Board.

- `PowerPlanEditor.mount(root, options)` takes two optional host hooks, used by
  PowerScroll's plan page (which vendors `powerplan/web/editor.js` and
  `editor.css`): `links(version)` shows each task's board card (number and
  column) on its row, and `kickoff: { boards(), run({ version, boardId }) }`
  adds a **Kick off…** button and dialog: pick an iteration (default: the
  current one) and a board, preview one card per task (Done for ticked tasks,
  waiting for owner requests), run it, then copy one PowerSpawn `spawn_*` call
  per To do card.
- `api.refresh()` redraws without losing the caret; `api.reload()` re-reads
  the plan now.
- `powerplan web` is unchanged for users (it has no board, so no Kick off).

## 0.13.0 — 2026-12-10

The PowerPlan editor.

- **`powerplan web`** (also `uvx powerplan-mcp web`, `python -m powerplan web`)
  opens the PowerPlan editor in the browser, in PowerScroll's ink look, light
  and dark. Plans are edited in place: type in a row, Enter splits, Tab and
  Shift+Tab make subtasks, Backspace joins or deletes, Alt+↑/↓ moves (a task
  with its subtasks), Ctrl+Enter ticks, Ctrl+Z undoes. Titles and goals are
  edited in place, multi-line paste makes rows, and empty rows never reach the
  file. Search, All/Open/Done, a collapsible Units rail and iteration cards
  follow the owner's checklist-viewer spec.
- Every change goes through `edit_rows` with the version the page last saw.
  A concurrent write gets 409; the page retries once and each op finds its row
  by the text it had (`expect`, `after_expect`), so an agent's write and yours
  both land. The page follows the file and highlights rows others changed.
- A hand-written plan that the first write would reformat opens read-only
  until you choose **Tidy and save**. Files without iterations are read-only.
- Tabs for several plans, a recent-plans picker that also takes a pasted path,
  and **Run by** for the plan's `**Agent:**` line.
- **`open_plan(plan_path, agent)`** MCP tool: opens the plan in the running
  editor as a tab labelled with the agent (starting the editor if needed).
- Safety: 127.0.0.1 only, Host check, per-run token, JSON-only writes with an
  Origin check, strict CSP, Markdown files only. See [docs/WEB.md](docs/WEB.md).
- Parser: an empty checkbox line (`- [ ]`) is still a task. Row ops given an
  `expect` that no longer matches follow the row when exactly one row has that
  text. `edit_rows` takes a top-level `version` for ops that give none.
- 34 tools.

## 0.12.0 — 2026-12-10

Safe concurrent writes, subtasks, the plan's agent, editor operations.

- **No lost updates.** Every write takes a cross-process lock (fcntl / msvcrt,
  in the temp dir, so nothing appears next to `PLAN.md`) around read → mutate →
  write. Every successful result carries **`plan_version`** (first 16 hex of
  the file's sha256). Pass it back as **`base_version`** on any mutating tool:
  if the file changed in between, the write is refused with
  `error_type: "StaleVersion"` and the `current_version`, and nothing is
  written. Without `base_version` writes behave as before.
- **Subtasks.** An indented checkbox right under a task is now that task's
  subtask, round-tripped byte-exact. New tools `add_subtask`,
  `complete_subtask`, `reopen_subtask`, `update_subtask`, `remove_subtask`
  (address by `version` + `task`/`index`, then `subtask` (1-based) or
  `subtask_text`). Subtasks do not count towards an iteration's done/total.
- **The plan's agent.** `**Agent:** name` under the plan goal names the agent
  that runs the plan (letters, digits, dots, dashes, underscores; up to 64).
  `set_plan_agent(name)` writes it; an empty name removes it.
- **Editor support.** `get_plan` returns the plan as JSON (title, goal, agent,
  version, current iteration, units → iterations → rows with depth, done and
  agent tag). `edit_rows(ops, version?)` applies editor operations on an
  iteration's flat rows in one all-or-nothing write: `tick`, `text`, `insert`,
  `delete`, `indent`, `outdent`, `move`, plus `goal`, `iteration_title`,
  `major_title`, `plan_title`, `plan_agent`.
- Fixes: `add_task` no longer puts the new task between the last task and its
  subtasks; ticking, reopening or rewriting a task keeps its `[agent: x]` tag
  and its CRLF line ending; multi-line task text is refused instead of
  breaking the structure; removing a task removes its subtasks.
- 33 tools.

## 0.11.0 — 2026-11-23

Bulk operations.

- **`apply_ops`** — a new tool that applies a list of *different* mutations in
  one write. Each op is `{"op": "<tool name>", ...that tool's arguments}`, the
  14 op names are the existing mutating tools, and they run in order so
  create → populate → close works in one call. If any op fails **nothing is
  written**, and the error names the op by position
  (`failed_op: {"i": 3, "op": "close_iteration"}`), so `PLAN.md` is never left
  half-updated by a turn-end that went wrong partway.
- `version` is inherited by ops that address an existing iteration and resolved
  **once** before the first op, so a `close_iteration` in the batch cannot
  silently redirect the ops after it. `create_major` / `create_iteration` always
  need their own; `add_to_backlog` / `append_prose` take none. `agent` is
  inherited only where the underlying tool accepts one, and never by
  `update_task`, which would otherwise relabel another agent's work.
- `dry_run` applies a batch in memory and reports it without writing, raising
  everything a real call would.
- Addressing by index in an iteration where an earlier op in the same batch
  removed or deferred a row is refused, naming both ops: those positions have
  shifted. Appending never shifts, so index-after-add still works.
- The result carries `check_plan`'s verdict (`check.ok`, `check.issue_count`),
  so a batch that leaves the document dirty says so without another call.
- `write_plan_file` now writes via a temp file and `os.replace`, so a crash
  mid-write cannot truncate `PLAN.md` — it matters more now that one write
  carries a whole turn.
- `append_prose` separates a new block from the section above it, keeping one
  batch byte-identical to the same ops called one at a time.
- `_file_lock` is re-entrant, and the MCP `instructions` tell every client to
  send turn-end bookkeeping as a single `apply_ops` call.
- Format and rules: [docs/BULK.md](docs/BULK.md). 25 tools.

## 0.10.0 — 2026-10-29

Miniplan turn report.

- The server's MCP `instructions` now define the **miniplan**: a turn-end task
  report in PLAN.md's own format, printed in the chat and never written to a
  file. It is the `show_miniplan` block pasted verbatim with its checkboxes
  flipped, followed by an `## Off-plan` section for quick items the turn is
  tracking that are not in `PLAN.md`, each marked `-> plan`, `-> backlog` or
  `-> drop`. Every client (Claude Code, Codex, Cursor, Grok, ...) receives it at
  initialize.
- `show_miniplan` description says it seeds the turn-end report.
- `docs/MINIPLAN.md` owns the format, template and example.
- Project skill `miniplan` shipped for four agents — `.claude/skills/`,
  `.cursor/skills/`, `.codex/skills/`, `.grok/skills/` — plus
  `.cursor/rules/miniplan.mdc` and a repo-root `AGENTS.md`.

## 0.9.0 — 2026-10-08

Turn-end status view for every agent.

- The server now sends MCP `instructions` at initialize, so every client (Claude Code,
  Codex, Cursor, ...) gets the same rules: open a session with `show_miniplan`, register
  and tick work through powerplan, and end each major turn by pasting
  `show_current_iteration` verbatim in a code block.
- `show_current_iteration` description says the same.

## 0.8.0 — 2026-09-19

Miniplan.

- `show_miniplan(version?, before?, after?)` — the plan's own format as the
  agent view: the current (or named) iteration as raw PLAN.md text under its
  major header, with the neighbouring iterations collapsed to their header
  lines. Session opener for PowerFlow (D11: PLAN.md first and last).

## 0.7.0 — 2026-08-26

Batch mutations.

- `add_tasks(version, tasks)` — append several checkbox tasks in one locked
  write. Prefer this over repeated `add_task`. Shared `done` / `agent` apply
  to every item; empty list or blank items refuse the whole batch.
- Arity-independent mutations: `complete_task`, `reopen_task`, `remove_task`,
  and `defer_task` accept `indexes[]` or `tasks[]` for several items in one
  write (resolve-all then apply; cap 100; duplicates refused). `update_task`
  takes `changes[]` of `{text, index|task, expect?}`. `add_to_backlog` takes
  `texts[]`. Singular `index`/`task`/`text` still work. No new `*_tasks` tools.

## 0.6.1 — 2026-08-22

- MCP Registry namespace is `io.github.CynaCons/powerplan` (GitHub org casing;
  lowercase `cynacons` is rejected by OIDC).

## 0.6.0 — 2026-08-22

Public distribution.

- PyPI project name `powerplan-mcp` (PyPI `powerplan` is an unrelated Windows
  powercfg wrapper). Import and MCP server name stay `powerplan`.
- Console script `powerplan-mcp` so `uvx powerplan-mcp` starts the stdio server.
- `server.json` for official MCP Registry namespace `io.github.cynacons/powerplan`.
- README and site lead with the public install path.
- Tag-triggered publish workflow: PyPI trusted publishing, then `mcp-publisher`.
- Pin the Python MCP SDK to `mcp>=1.0.0,<2` (v2 changed the Server API).

## 0.5.1 — 2026-08-10

Task editing CRUD: `update_task` / `remove_task` / `defer_task` with text or
1-based `index`, plus an optional `expect` compare-and-swap guard.

## 0.5.0 — 2026-08-07

Backlog is always the last section of a plan. Mutations insert before it and
normalize a misplaced backlog.

## 0.3.2

Site polish and GitHub Pages deploy.

## 0.3.1

Scroll-driven “how agents use powerplan” story.

## 0.3.0

Plan example gallery on the landing page.

## 0.2.2

Lifecycle finish: `start_iteration` / `close_iteration` / `check_plan`; dogfood
this repo’s PLAN.md through the tools.

## 0.2.1

`create_plan` bootstrap tool.

## 0.2.0

Optional `plan_path` on every tool; default walk-up from cwd.

## 0.1.3

Lifecycle tools and minimal `check_plan`.

## 0.1.2

Mutation tools, optional `[agent: …]` tags, surgical writer.

## 0.1.1

Read/show tools.

## 0.1.0

Server scaffold, plan model, tolerant parser.
