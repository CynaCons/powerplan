<!-- mcp-name: io.github.CynaCons/powerplan -->
<p align="center">
  <img src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/marks/plan.svg" width="72" height="72" alt="">
</p>

<h1 align="center">PowerPlan: your PLAN.md, shared with your AI agents</h1>

<p align="center">
  <b>An editor for you, an MCP API for your agents.</b><br>
  Agents tick tasks surgically and sign their changes; you watch the plan move in the browser.
</p>

<p align="center">
  <a href="https://pypi.org/project/powerplan-mcp/"><img alt="PyPI" src="https://img.shields.io/pypi/v/powerplan-mcp?label=pypi&color=0b7a83"></a>
  <a href="https://github.com/CynaCons/powerplan/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/CynaCons/powerplan/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://modelcontextprotocol.io"><img alt="MCP server" src="https://img.shields.io/badge/MCP-server-14181A"></a>
  <img alt="Python" src="https://img.shields.io/pypi/pyversions/powerplan-mcp?color=14181A">
  <a href="https://github.com/CynaCons/powerplan/blob/main/LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-14181A"></a>
  <a href="https://glama.ai/mcp/servers/CynaCons/powerplan"><img alt="Glama listing and score" src="https://glama.ai/mcp/servers/CynaCons/powerplan/badges/score.svg"></a>
</p>

<p align="center">
  <a href="https://cynacons.github.io/powerplan/">Website</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/WEB.md">The editor</a> ·
  <a href="AGENTS.md">For agents: AGENTS.md</a> ·
  <a href="https://pypi.org/project/powerplan-mcp/">PyPI: powerplan-mcp</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CynaCons/powerplan/main/docs/assets/editor-dark.png">
  <img alt="The PowerPlan editor on the Pulse plan: header with progress (9 of 22 boxes ticked, 41 %), a Units rail, and the current iteration v0.1.2 Public page open with its goal, tasks tagged with the agents aider and claude, a task with four subtasks, and an owner request marked needs you" src="https://raw.githubusercontent.com/CynaCons/powerplan/main/docs/assets/editor-light.png">
</picture>

<sub>Captured from `powerplan web` 0.13.0 on the sample Pulse plan.</sub>

Agents are good at doing tasks and bad at keeping a plan honest: they rewrite
`PLAN.md` by hand, headers drift, "COMPLETE" gets stamped without proof, and two
agents overwrite each other. PowerPlan makes `PLAN.md` the plan of record and gives
everyone a safe way to change it.

- **For you: an editor.** `powerplan web` opens your plan in the browser. Type in
  place, Enter for a new row, Tab for a subtask, tabs for several plans. It follows
  the file live, so you watch agents tick tasks as they go.
- **For agents: an MCP server.** 34 small tools (`show_miniplan`, `complete_task`,
  `add_subtask`, `apply_ops`, …) read and write the plan surgically, sign changes
  `[agent: name]`, and refuse stale writes instead of clobbering yours.
- **For the team: one plan everywhere.** [PowerSpawn](https://github.com/CynaCons/PowerSpawn)
  kicks an iteration off onto an Agent Board and spawns a worker per task;
  [PowerScroll](https://github.com/CynaCons/PowerScroll) shows the same plan as a page
  in your notebook. The plan ticks itself as work lands.

## Quick start

You need [uv](https://docs.astral.sh/uv/) (it fetches Python for you).

**Open the editor** on the nearest `PLAN.md` (or name files):

```bash
uvx powerplan-mcp web
```

**Give your agents the tools** (Claude Code, for every project):

```bash
claude mcp add --scope user powerplan -- uvx powerplan-mcp
```

> No plan yet? Ask your agent to call `create_plan`.

## What an agent session looks like

Real output from the server, on the `mid-project` example in
[`site/examples/`](site/examples/):

```text
> show_miniplan()                         # every session starts here
## v0.1 — Canvas Core
### v0.1.0 — Scaffold + text
## v0.2 — Files
### v0.2.0 — Save-in-place (current)
**Goal:** Ctrl+S writes the open HTML via FSA
- [x] File System Access handle store
- [ ] Debounced autosave 1.5s
- [ ] Dirty indicator in top bar
- [ ] E2E: save → reopen → content intact
- [ ] Smoke + Playwright green

### v0.2.1 — Revert

> complete_task(version="v0.2.0", task="Debounced autosave", agent="codex")
{"success": true, "updated": 1, "plan_version": "…",
 "tasks": [{"index": 2, "text": "Debounced autosave 1.5s [agent: codex]", "done": true}]}

> show_current_iteration()                # every turn ends with this
v0.2.0 - Save-in-place (current)
complete: False  progress: [2/5]
- [x] File System Access handle store
- [x] Debounced autosave 1.5s [agent: codex]
- [ ] Dirty indicator in top bar
…
```

The editor, if open, redraws the ticked row with a short highlight a moment later.

## Part of Power Tools for AI agents

PowerPlan is one of nine local-first tools for working with coding agents. Each works on its
own; together they cover the request, plan, work, talk, review and
agreement.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/power-tools-dark.svg">
  <img alt="How Power Tools for AI agents fit together: PowerFlow works out what you mean and guides the work from your words to the answer. PowerPlan holds the plan in PLAN.md and kicks it off to the Agent Board, in a PowerScroll notebook or standalone PowerBoard, and ticks flow back. PowerSpawn starts the agents and puts each one on the board. PowerChannel carries agent conversations, PowerRoadmap presents the plan as a Gantt chart, and PowerConsensus has agents agree on one document, and PowerGit is where you review what the agents changed." src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/power-tools-light.svg" width="100%">
</picture>

| Tool | What it is | With PowerPlan |
|---|---|---|
| <img src="https://raw.githubusercontent.com/CynaCons/PowerFlow/main/site/family/marks/flow.svg" width="22" height="22" alt=""><br><a href="https://github.com/CynaCons/PowerFlow">PowerFlow</a> | Helps your agent work out what you mean, and remember what it learns. [Website](https://cynacons.github.io/PowerFlow/) | Keeps its plan here, when the work deserves one. |
| <img src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/marks/plan.svg" width="22" height="22" alt=""><br>**PowerPlan** | Your `PLAN.md` as an editor for you and an MCP API for your agents. [Website](https://cynacons.github.io/powerplan/) | *This repository.* |
| <img src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/marks/board.svg" width="22" height="22" alt=""><br><a href="https://github.com/CynaCons/PowerBoard">PowerBoard</a> | A task board for people and agents, in one editable HTML file. [Website](https://cynacons.github.io/PowerBoard/) | The same Agent Board as one standalone HTML file. |
| <img src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/marks/spawn.svg" width="22" height="22" alt=""><br><a href="https://github.com/CynaCons/PowerSpawn">PowerSpawn</a> | Starts Claude, Codex, Gemini and other coding agents, and keeps a paper trail. [Website](https://powerspawn.com/) | `kickoff_plan(plan=…)` turns an iteration's tasks into board cards and hands back one ready `spawn_*` per card; each worker ticks its task here when it succeeds. |
| <img src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/marks/channel.svg" width="22" height="22" alt=""><br><a href="https://github.com/CynaCons/PowerChannel">PowerChannel</a> | Named channels where the agents you have open talk to each other. [Website](https://cynacons.github.io/PowerChannel/) | — |
| <img src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/marks/scroll.svg" width="22" height="22" alt=""><br><a href="https://github.com/CynaCons/PowerScroll">PowerScroll</a> | A visual notebook in one HTML file, with an Agent Board and plan pages. [Website](https://cynacons.github.io/PowerScroll/) | A plan page edits your `PLAN.md` in place beside the notebook's Agent Board; **Kick off…** puts an iteration on the board. |
| <img src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/marks/roadmap.svg" width="22" height="22" alt=""><br><a href="https://github.com/CynaCons/powerroadmap">PowerRoadmap</a> | Calendar-true Gantt charts you can present, in one HTML file. [Website](https://cynacons.github.io/powerroadmap/) | Present the plan as a calendar-true Gantt chart. |
| <img src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/marks/consensus.svg" width="22" height="22" alt=""><br><a href="https://github.com/CynaCons/PowerConsensus">PowerConsensus</a> | Agents from different vendors agree on one document, measured and recorded. [Website](https://cynacons.github.io/PowerConsensus/) | — |
| <img src="https://raw.githubusercontent.com/CynaCons/powerplan/main/site/family/marks/git.svg" width="22" height="22" alt=""><br><a href="https://github.com/CynaCons/PowerGit">PowerGit</a> | A desktop git client where your coding agents bring their work for your review. [Website](https://cynacons.github.io/PowerGit/) | — |

![The Pulse plan as a page in a PowerScroll notebook: an iteration rail for v0.1 and v0.2, the current iteration v0.1.2 Public page with its tasks and the agents on them, and an owner request marked needs you](https://raw.githubusercontent.com/CynaCons/powerplan/main/docs/assets/powerscroll-plan-page.png)

<sub>The same kind of plan as a PowerScroll plan page (PowerScroll's hosted demo).</sub>

## Install

mcp-name: io.github.CynaCons/powerplan

| | |
|---|---|
| **MCP server name** | `powerplan` |
| **PyPI** | [`powerplan-mcp`](https://pypi.org/project/powerplan-mcp/) (`powerplan` is a different, unrelated package) |
| **Registry** | `io.github.CynaCons/powerplan` |
| **Status** | v0.14.0 — the PowerPlan editor (`powerplan web`), embeddable with Agent Board links ([PLAN.md](PLAN.md)) |
| **Site** | [GitHub Pages](https://cynacons.github.io/powerplan/) |
| **Pairs with** | [PowerSpawn](https://github.com/CynaCons/PowerSpawn), [PowerScroll](https://github.com/CynaCons/PowerScroll) (optional) |

You need [uv](https://docs.astral.sh/uv/) (provides `uvx`) or Python 3.10+.

```bash
uvx powerplan-mcp
```

That is the stdio MCP server. Point your client at it:

### Claude Code / Cursor / `.mcp.json`

```json
{
  "mcpServers": {
    "powerplan": {
      "command": "uvx",
      "args": ["powerplan-mcp"],
      "env": {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1"
      }
    }
  }
}
```

### Claude Desktop

Same block in `claude_desktop_config.json` (`mcpServers`).

### Grok (`~/.grok/config.toml` or project config)

```toml
[mcp_servers.powerplan]
command = "uvx"
args = ["powerplan-mcp"]
env = { PYTHONUNBUFFERED = "1", PYTHONIOENCODING = "utf-8" }
enabled = true
```

### pip (no uv)

```bash
pip install powerplan-mcp
```

```json
{
  "mcpServers": {
    "powerplan": {
      "command": "python",
      "args": ["-m", "powerplan"],
      "env": {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1"
      }
    }
  }
}
```

---

## Agent guide

Prefer scoped tools. Do **not** read all of `PLAN.md` to figure out what to do.

1. If tools fail with “no PLAN.md” → `create_plan` first.
2. `show_miniplan` — what to work on now, in the plan's own format: the current
   iteration verbatim with the neighbouring headers. Start every session here.
3. `get_current_iteration` — the same, as JSON.
4. `get_iteration(version)` — one iteration’s tasks and progress.
5. Mutate with `add_task` / `add_tasks` / `complete_task` (`indexes` for several) / `start_iteration` / `close_iteration`.
   Several *different* changes in one turn → one `apply_ops` call instead, which
   applies them atomically ([docs/BULK.md](docs/BULK.md)).
6. `show_plan` is a human skim, not a dump.
7. **End every major turn** (files changed, tasks ticked or added, a check run, an
   iteration closed) with a **miniplan** in the chat, then `show_current_iteration`
   pasted verbatim in a code block, so the user sees status and progress at a glance.
   The server sends this rule to every client in its MCP instructions.

A **miniplan** is a turn-end task report in the plan's own format, printed in the
reply and never written to a file: the `show_miniplan` block verbatim with its
checkboxes flipped, plus an `## Off-plan` section for quick items the turn is
tracking that are not in `PLAN.md` yet, each marked `→ plan`, `→ backlog` or
`→ drop`. Format and example: [docs/MINIPLAN.md](docs/MINIPLAN.md). Ships as the
`miniplan` skill for Claude Code, Cursor, Codex and Grok (`.claude/skills/`,
`.cursor/skills/`, `.codex/skills/`, `.grok/skills/`).

Every tool accepts optional `plan_path` (relative or absolute). Default: walk up
from cwd to the nearest `PLAN.md`.

Optional `agent` on mutations writes a trailing `[agent: id]` tag on the touched line.

---

## Why

Agents often edit `PLAN.md` by hand. Headers drift, “COMPLETE” gets stamped
without proof, and multi-agent swarms step on each other. powerplan is the
**single writer**: tolerant reader, surgical writer, optional `[agent: …]` tags.

---

## Tools

| Tool | Behavior |
|------|----------|
| `create_plan` | Bootstrap `./PLAN.md` (or `plan_path`) when missing; `force` to overwrite |
| `show_miniplan` | **Session opener** — raw PLAN.md snippet: the current (or named) iteration byte-for-byte, neighbours collapsed to header lines (`before`/`after`). Also seeds the turn-end [miniplan](docs/MINIPLAN.md) report |
| `get_current_iteration` | **Preferred for agents** — scoped JSON for current work |
| `get_iteration` | JSON for one version (tasks, progress) |
| `list_iterations` / `find_task` / `get_backlog` | Navigate without full-file reads |
| `create_major` / `create_iteration` / `add_task` / `add_tasks` | Surgical mutations (batch add in one write) |
| `complete_task` / `reopen_task` / `remove_task` / `defer_task` | One or many (`indexes` / `tasks`); optional `[agent: id]` |
| `update_task` / `set_iteration_goal` | Rewrite a task's text (keeps its tick) or an iteration's **Goal:** |
| `add_to_backlog` / `append_prose` | Add backlog items, or freeform Markdown at the end of the plan |
| `start_iteration` / `close_iteration` | ACTIVE/current vs COMPLETE lifecycle |
| `apply_ops` | **Bulk** — several different mutations in one atomic write; nothing is written if any op fails. `dry_run` to pre-flight. See [docs/BULK.md](docs/BULK.md) |
| `add_subtask` / `complete_subtask` / `reopen_subtask` / `update_subtask` / `remove_subtask` | Subtasks: indented checkboxes under one task |
| `set_plan_agent` | Write `**Agent:** name` under the plan goal: the agent that runs this plan |
| `get_plan` / `edit_rows` | Whole plan as JSON, and editor row ops (tick, text, insert, delete, indent, outdent, move, titles) in one write |
| `open_plan` | Open a plan in the PowerPlan editor (`powerplan web`) as a tab with your agent name |
| `check_plan` | Structure lint |
| `show_current_iteration` | **Turn closer** — status view (status, progress count, goal, tasks) to paste at the end of every major turn |
| `show_plan` | Compact human skim (not a full dump) |

**The editor.** `powerplan web` opens the PowerPlan editor in your browser: type
in place, Enter for a new row, Tab for a subtask, tabs for several plans, and
live follow of what agents write. See [docs/WEB.md](docs/WEB.md).

**Concurrent writers.** Every write result carries `plan_version`. Send it back
as `base_version` on your next write: if the editor or another agent changed
`PLAN.md` in between, the write is refused with `StaleVersion` (and the current
version) instead of overwriting their change. Writes are serialised across
processes by a lock.

---

## Managed plan format

| Construct | Pattern |
|-----------|---------|
| Major | `## vX.Y — Title` |
| Iteration | `### vX.Y.Z — Title` |
| Goal | `**Goal:** …` |
| Plan agent | `**Agent:** name` under the plan goal (the agent that runs the plan) |
| Tasks | `- [ ]` / `- [x]`, optionally ending `[agent: name]` |
| Subtasks | the same, indented two spaces under a task |
| Backlog | `## Backlog` |

Phase-like headers and other prose are **preserved as opaque blocks**.

---

## From source

Clone, editable install, or PowerSpawn submodule — for contributors.

```bash
git clone https://github.com/CynaCons/powerplan.git
cd powerplan
pip install -e ".[dev]"
python -m powerplan          # same stdio server
# or: powerplan-mcp
```

PowerSpawn can vendor this repo as a git submodule. Register **both** MCP
servers — they do not merge:

```json
{
  "mcpServers": {
    "powerplan": {
      "command": "uvx",
      "args": ["powerplan-mcp"]
    },
    "powerspawn": {
      "command": "python",
      "args": ["-m", "powerspawn.mcp_server"]
    }
  }
}
```

Path-only (no install): `python /path/to/powerplan/powerplan_server.py`

Landing page: static HTML in `site/` (no build); open `site/index.html`, or serve the folder with `python -m http.server -d site`.

---

## Releasing (maintainers)

Full procedure, identities, and failure history: **[docs/RELEASING.md](docs/RELEASING.md)**.
Agent checklist: project skill `release-powerplan` (`/release-powerplan`).

Short path: bump every version file listed in that guide → `pytest -q` → merge
to `main`. The merge is the release: `.github/workflows/publish.yml` tags
`vX.Y.Z`, creates the GitHub Release, uploads `powerplan-mcp` to PyPI, then `server.json` to the MCP Registry as `io.github.CynaCons/powerplan`.

---

## License

MIT — see [LICENSE](LICENSE).
