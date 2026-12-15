# powerplan web — the PowerPlan editor

```bash
powerplan web                 # opens the nearest PLAN.md
powerplan web plans/pln_x.md PLAN.md --agent claude-opus-5-5
uvx --from git+https://github.com/CynaCons/powerplan powerplan-mcp web   # same, without installing
```

The editor arrived in 0.13.0. PyPI still serves 0.11.0, so install from GitHub as above
until a newer version is published there.

A small server on `127.0.0.1` (a free port unless `--port`) serves the editor
and opens it in your browser. You edit the plan in place: no import box, no
separate edit mode.

## Editing

| Key | Does |
|-----|------|
| type | edits the row; saved about half a second after you stop |
| Enter | splits the row at the caret (at the start: opens a row above) |
| Tab / Shift+Tab | task ↔ subtask (one level, like PLAN.md) |
| Backspace at the start | empty row: deletes it; subtask: outdents; task: joins the row above |
| Alt+↑ / Alt+↓ | moves the row (a task moves with its subtasks) |
| Ctrl+Enter, or the box | ticks / unticks |
| Ctrl+Z / Ctrl+Shift+Z | undo / redo |
| / | search |

Titles (plan, unit, iteration) and goals are edited in place; Enter commits.
Pasting several lines makes one row per line (`- [ ]` prefixes are dropped).
**Run by** sets `**Agent:** name` under the plan goal.

## Many writers, no lost updates

The page never writes the file itself. Each change is an `edit_rows` op sent
with the plan version the page last saw; powerplan applies it under the same
cross-process lock the MCP tools use. If an agent wrote in between, the server
answers 409, the page retries once, and every op finds its row again by the
text it had. Only if that fails does the page reload and say so.

The page follows the file: it checks the version every 1.5 s and redraws
changed rows with a short highlight.

A plan that was written by hand and that powerplan would reformat on its first
write (for example a missing blank line before a section) opens read-only with
a banner: **Tidy and save** or **Keep it read-only**. A file with no
`### vX.Y.Z — Title` iterations is shown read-only.

## Tabs, recent plans, agents

Several plans open as tabs. **+** shows recent plans (`~/.powerplan/recent.json`)
and takes a pasted path. Agents open a plan in the running editor with the MCP
tool `open_plan(plan_path, agent)`: the plan appears as a tab with the agent's
name, and the editor is started if it was not running.

## Safety

- Listens on 127.0.0.1 only; the `Host` header must name it (DNS rebinding).
- Every API call carries a per-run token that only the served page knows.
- Writes must be `application/json`, and when the browser sends `Origin` it
  must be the page's own.
- Only existing Markdown files open. Strict CSP, no framing, no caching.
- The token and port are in `~/.powerplan/web.json` (mode 600) for `open_plan`.
  Set `POWERPLAN_HOME` to move that folder.
