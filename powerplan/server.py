"""
powerplan MCP server

Standalone MCP: PLAN.md as the operational backbone of agentic development.
Server name: ``powerplan``. Public package name: ``powerplan-mcp``.

Every tool accepts optional ``plan_path`` (relative or absolute). Default:
walk up from cwd to nearest PLAN.md. Use ``create_plan`` when none exists.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Callable, Optional

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from powerplan import __version__ as SERVER_VERSION
from powerplan.discovery import find_plan_md, load_plan, resolve_plan_path
from powerplan import mutations as mut
from powerplan.views import (
    find_task_view,
    get_backlog_view,
    get_current_iteration_view,
    get_iteration_view,
    list_iterations_view,
    show_current_iteration,
    show_miniplan,
    show_plan,
)

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
    from mcp.server.models import InitializationOptions
    from mcp.server.lowlevel import NotificationOptions
except ImportError:
    print("ERROR: MCP SDK not installed. Run: pip install mcp", file=sys.stderr)
    sys.exit(1)

# Sent to every MCP client at initialize, so Claude, Codex, Cursor, ... all get
# the same operating rules without a project-specific prompt.
INSTRUCTIONS = """powerplan keeps this project's PLAN.md: majors, iterations and checkbox tasks.
- Start of a session: call show_miniplan (or get_current_iteration) to see what is in progress.
- Register work as tasks before doing it; tick each one with complete_task when it is done and
  verified. Change PLAN.md only through these tools, never by editing the file.
- When a turn needs several different changes (tick some tasks, add follow-ups, push an item to
  the backlog, close the iteration), send them as one apply_ops call instead of one tool call
  each: the whole list is applied in a single write, and if any op fails nothing is written, so
  PLAN.md is never left half-updated. apply_ops takes [{"op": "<tool name>", ...that tool's
  arguments}], runs them in order, and accepts dry_run to check a batch before committing it.
- At the end of every major turn (files changed, tasks ticked or added, a check run, an
  iteration closed), report a miniplan in the chat, then call show_current_iteration and
  paste its output verbatim inside a ``` code block, so the user sees the plan's state at
  a glance.
- A miniplan is a turn-end task report written in PLAN.md's own format, printed in the
  reply and never written to a file: the show_miniplan block pasted verbatim with its
  checkboxes flipped to this turn's real state, followed by an "## Off-plan" section for
  quick items this turn tracks that are not in PLAN.md, each marked -> plan, -> backlog
  or -> drop. Mirror -> plan with add_tasks and -> backlog with add_to_backlog before the
  turn ends; drop the rest.
- Every successful write returns plan_version. Pass it back as base_version on your next
  write: if someone else (the editor, another agent) changed PLAN.md in between, the write
  is refused with StaleVersion and the current version, so re-read and retry instead of
  overwriting their change. Subtasks (indented checkboxes) have their own tools
  (add_subtask, complete_subtask, ...). The plan's "**Agent:** name" line says which agent
  runs the plan; set it with set_plan_agent.
"""

server = Server("powerplan", instructions=INSTRUCTIONS)

_PLAN_PATH_PROP = {
    "plan_path": {
        "type": "string",
        "description": (
            "Optional path to PLAN.md (relative to cwd or absolute). "
            "Default: walk up from cwd to nearest PLAN.md."
        ),
    }
}
_OP_NAMES = mut._op_names()
_OPS_CAP = mut._OPS_CAP
_AGENT_PROP = {
    "agent": {
        "type": "string",
        "description": "Optional agent id tag written as [agent: id] on touched lines.",
    }
}
# Shared task addressing: one of task / index / tasks / indexes.
# expect is singular-only (scalar task or index).
_TASK_ADDRESS_PROPS = {
    "task": {
        "type": "string",
        "description": "One task (exact, else unique substring). One addressing mode.",
    },
    "index": {
        "type": "integer",
        "minimum": 1,
        "description": "One 1-based position. One addressing mode.",
    },
    "tasks": {
        "type": "array",
        "minItems": 1,
        "items": {"type": "string"},
        "description": (
            "Several task texts (exact, else unique substring). "
            "One write. One addressing mode."
        ),
    },
    "indexes": {
        "type": "array",
        "minItems": 1,
        "items": {"type": "integer", "minimum": 1},
        "description": (
            "Several 1-based positions. Prefer this after get_iteration. "
            "One write. One addressing mode."
        ),
    },
    "expect": {
        "type": "string",
        "description": (
            "Optional guard for a single task: current text must match or the "
            "edit is refused. Ignored/rejected with tasks/indexes. Agent tags "
            "are ignored in the comparison."
        ),
    },
}


def _text(payload: str) -> list:
    return [TextContent(type="text", text=payload)]


def _err(msg: str, **extra: Any) -> list:
    return _text(json.dumps({"success": False, "error": msg, **extra}, indent=2))


def _ok(**extra: Any) -> list:
    body = {"success": True, **extra}
    return _text(json.dumps(body, indent=2))


def _load(arguments: dict[str, Any]):
    return load_plan(plan_path=arguments.get("plan_path"))


def _resolve_existing(arguments: dict[str, Any]) -> Path:
    return resolve_plan_path(arguments.get("plan_path"), must_exist=True)


# Version of the plan after the last write made by the current tool call; the
# call_tool wrapper adds it to the result as ``plan_version``.
_last_version: dict[str, Optional[str]] = {"v": None}


def _save(path, fn, arguments: dict[str, Any], **kw):
    plan = mut.mutate_and_save(
        path, fn, allow_create=False, base_version=arguments.get("base_version"), **kw
    )
    if not kw.get("dry_run"):
        _last_version["v"] = plan.version
    return plan


def _mutate(arguments: dict[str, Any], fn: Callable) -> list:
    path = _resolve_existing(arguments)
    plan = _save(path, fn, arguments)
    return _ok(
        path=str(path),
        iterations=len(plan.all_iterations()),
        message="plan updated",
    )


def _mutate_result(arguments: dict[str, Any], fn: Callable):
    """Load → mutator(plan) → save; return (plan, mutator_return, path)."""
    path = _resolve_existing(arguments)
    holder: dict[str, Any] = {}

    def wrapped(p):
        holder["r"] = fn(p)

    plan = _save(path, wrapped, arguments)
    return plan, holder.get("r"), path


def _pairs_ok(path, version: str, verb: str, pairs) -> list:
    rows = [{"index": i, "text": t.text, "done": t.done} for i, t in pairs]
    return _ok(
        path=str(path),
        version=version,
        updated=len(rows),
        tasks=rows,
        message=f"{verb} {len(rows)} task(s)",
    )


_MUTATING = {
    "create_major", "create_iteration", "set_iteration_goal", "add_task", "add_tasks",
    "complete_task", "reopen_task", "update_task", "remove_task", "defer_task",
    "add_to_backlog", "append_prose", "start_iteration", "close_iteration", "apply_ops",
    "add_subtask", "complete_subtask", "reopen_subtask", "update_subtask", "remove_subtask",
    "set_plan_agent", "edit_rows",
}
_BASE_VERSION_PROP = {
    "base_version": {
        "type": "string",
        "description": (
            "Optional plan_version from your last read or write. If the file changed "
            "since, nothing is written and the error carries current_version."
        ),
    }
}
_SUBTASK_ADDRESS_PROPS = {
    "task": {"type": "string", "description": "The parent task (exact, else unique substring)."},
    "index": {"type": "integer", "minimum": 1, "description": "The parent task's 1-based position."},
    "subtask": {"type": "integer", "minimum": 1, "description": "1-based subtask position under that task."},
    "subtask_text": {"type": "string", "description": "Subtask text (exact, else unique substring)."},
}


def _extra_tools() -> list:
    sub_common = {**_SUBTASK_ADDRESS_PROPS, **_PLAN_PATH_PROP}
    return [
        Tool(
            name="add_subtask",
            description=(
                "Add a subtask (indented checkbox) under one task: version + task or index, "
                "text. Optional position (1-based, insert before), done, agent."
            ),
            inputSchema={
                "type": "object",
                "required": ["version", "text"],
                "properties": {
                    "version": {"type": "string"},
                    "text": {"type": "string"},
                    "task": _SUBTASK_ADDRESS_PROPS["task"],
                    "index": _SUBTASK_ADDRESS_PROPS["index"],
                    "expect": {"type": "string", "description": "Assert the parent task's text first."},
                    "position": {"type": "integer", "minimum": 1},
                    "done": {"type": "boolean"},
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
        Tool(
            name="complete_subtask",
            description="Tick one subtask: version, task or index, subtask or subtask_text.",
            inputSchema={"type": "object", "required": ["version"],
                         "properties": {"version": {"type": "string"}, **sub_common, **_AGENT_PROP}},
        ),
        Tool(
            name="reopen_subtask",
            description="Untick one subtask: version, task or index, subtask or subtask_text.",
            inputSchema={"type": "object", "required": ["version"],
                         "properties": {"version": {"type": "string"}, **sub_common, **_AGENT_PROP}},
        ),
        Tool(
            name="update_subtask",
            description="Rewrite one subtask's text, keeping its tick and agent tag.",
            inputSchema={"type": "object", "required": ["version", "text"],
                         "properties": {"version": {"type": "string"}, "text": {"type": "string"},
                                        **sub_common, **_AGENT_PROP}},
        ),
        Tool(
            name="remove_subtask",
            description="Delete one subtask.",
            inputSchema={"type": "object", "required": ["version"],
                         "properties": {"version": {"type": "string"}, **sub_common}},
        ),
        Tool(
            name="set_plan_agent",
            description=(
                "Set who runs this plan: writes '**Agent:** <name>' under the plan's goal. "
                "name is letters, digits, dots and dashes (e.g. claude-opus-5-5, codex-5.3). "
                "An empty name removes the line."
            ),
            inputSchema={"type": "object", "required": ["name"],
                         "properties": {"name": {"type": "string"}, **_PLAN_PATH_PROP}},
        ),
        Tool(
            name="open_plan",
            description=(
                "Open a plan in the PowerPlan editor (powerplan web) on this machine, as a tab "
                "labelled with your agent name, so the user can watch and edit it while you work. "
                "Starts the editor (and a browser window) if it is not running. Returns the URL."
            ),
            inputSchema={"type": "object", "properties": {
                "agent": {"type": "string", "description": "Your agent name (letters, digits, dots, dashes)."},
                "browser": {"type": "boolean", "description": "Open a browser window when starting the editor (default true)."},
                **_PLAN_PATH_PROP}},
        ),
        Tool(
            name="get_plan",
            description=(
                "The whole plan as JSON for tools and editors: title, goal, agent (who runs it), "
                "plan_version, current iteration, units with their iterations and rows "
                "(tasks depth 0, subtasks depth 1, done, agent tag)."
            ),
            inputSchema={"type": "object", "properties": {**_PLAN_PATH_PROP}},
        ),
        Tool(
            name="edit_rows",
            description=(
                "Editor operations on an iteration's flat rows (tasks and subtasks in file order, "
                "numbered from 0), applied in one write; any failure writes nothing. ops: "
                "{op: tick, version, row, done?} | {op: text, version, row, text} | "
                "{op: insert, version, after (-1 for first), text, depth 0|1} | "
                "{op: delete|indent|outdent, version, row} | {op: move, version, row, dir -1|1} | "
                "{op: goal|iteration_title, version, text} | {op: major_title, major, text} | "
                "{op: plan_title, text} | {op: plan_agent, agent}. Row ops accept expect "
                "(the row's current text). A top-level version is used by ops that give none."
            ),
            inputSchema={
                "type": "object",
                "required": ["ops"],
                "properties": {
                    "ops": {"type": "array", "minItems": 1, "maxItems": 100, "items": {"type": "object"}},
                    "version": {"type": "string", "description": "Default iteration for ops that give none."},
                    **_PLAN_PATH_PROP,
                },
            },
        ),
    ]


@server.list_tools()
async def list_tools() -> list:
    tools = _base_tools() + _extra_tools()
    for tool in tools:
        if tool.name in _MUTATING:
            tool.inputSchema.setdefault("properties", {}).update(_BASE_VERSION_PROP)
    return tools


def _base_tools() -> list:
    return [
        # --- agent-first reads ---
        Tool(
            name="get_current_iteration",
            description=(
                "JSON for the *current* iteration (what to work on now). "
                "Preferred agent entry — avoids reading all of PLAN.md."
            ),
            inputSchema={"type": "object", "properties": {**_PLAN_PATH_PROP}},
        ),
        Tool(
            name="get_iteration",
            description="JSON for one iteration by version (goal, tasks, progress).",
            inputSchema={
                "type": "object",
                "required": ["version"],
                "properties": {"version": {"type": "string"}, **_PLAN_PATH_PROP},
            },
        ),
        Tool(
            name="list_iterations",
            description="List iterations filtered by open | complete | all.",
            inputSchema={
                "type": "object",
                "properties": {
                    "filter": {
                        "type": "string",
                        "enum": ["open", "complete", "all"],
                        "default": "all",
                    },
                    **_PLAN_PATH_PROP,
                },
            },
        ),
        Tool(
            name="find_task",
            description="Locate tasks by substring match (JSON).",
            inputSchema={
                "type": "object",
                "required": ["text"],
                "properties": {"text": {"type": "string"}, **_PLAN_PATH_PROP},
            },
        ),
        Tool(
            name="get_backlog",
            description="Backlog section items (JSON).",
            inputSchema={"type": "object", "properties": {**_PLAN_PATH_PROP}},
        ),
        Tool(
            name="show_miniplan",
            description=(
                "Raw PLAN.md snippet: the current (or named) iteration byte-for-byte "
                "under its major header, with the neighbouring iterations collapsed "
                "to their header lines. The plan's own format is the view — start "
                "every session here instead of reading the whole file, and seed the "
                "turn-end miniplan report from this block (verbatim, checkboxes "
                "flipped, plus an \"## Off-plan\" section for items not in PLAN.md)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "version": {
                        "type": "string",
                        "description": "Iteration to show; default = the current iteration.",
                    },
                    "before": {
                        "type": "integer",
                        "minimum": 0,
                        "default": 1,
                        "description": "Preceding iterations shown as header lines only.",
                    },
                    "after": {
                        "type": "integer",
                        "minimum": 0,
                        "default": 1,
                        "description": "Following iterations shown as header lines only.",
                    },
                    **_PLAN_PATH_PROP,
                },
            },
        ),
        Tool(
            name="show_current_iteration",
            description=(
                "Status view of the current iteration: status, progress count, goal and "
                "tasks. Paste it verbatim in a ``` code block at the end of every major "
                "turn so the user sees the plan's state at a glance."
            ),
            inputSchema={"type": "object", "properties": {**_PLAN_PATH_PROP}},
        ),
        Tool(
            name="show_plan",
            description=(
                "Compact index: counts + current iteration. Agents should prefer "
                "get_current_iteration / get_iteration over this or full PLAN.md."
            ),
            inputSchema={"type": "object", "properties": {**_PLAN_PATH_PROP}},
        ),
        Tool(
            name="check_plan",
            description="Structure lint: duplicates, multiple current, complete-with-open-tasks.",
            inputSchema={"type": "object", "properties": {**_PLAN_PATH_PROP}},
        ),
        # --- bootstrap ---
        Tool(
            name="create_plan",
            description=(
                "Bootstrap a new PLAN.md when none exists (powernote-style skeleton). "
                "Default path: ./PLAN.md in cwd. Refuses overwrite unless force=true."
            ),
            inputSchema={
                "type": "object",
                "required": ["title"],
                "properties": {
                    "title": {"type": "string"},
                    "goal": {"type": "string"},
                    "philosophy": {"type": "string"},
                    "force": {
                        "type": "boolean",
                        "default": False,
                        "description": "Overwrite existing file if true.",
                    },
                    "seed_major": {
                        "type": "boolean",
                        "default": True,
                        "description": "Include v0.1 / v0.1.0 starter shell (default true).",
                    },
                    **_PLAN_PATH_PROP,
                },
            },
        ),
        # --- mutations ---
        Tool(
            name="create_major",
            description="Create ## vX.Y — Title major section.",
            inputSchema={
                "type": "object",
                "required": ["version", "title"],
                "properties": {
                    "version": {"type": "string"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    **_PLAN_PATH_PROP,
                },
            },
        ),
        Tool(
            name="create_iteration",
            description="Create ### vX.Y.Z — Title iteration.",
            inputSchema={
                "type": "object",
                "required": ["version", "title"],
                "properties": {
                    "version": {"type": "string"},
                    "title": {"type": "string"},
                    "major": {"type": "string"},
                    "goal": {"type": "string"},
                    "status": {"type": "string"},
                    "description": {"type": "string"},
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
        Tool(
            name="set_iteration_goal",
            description="Set/replace **Goal:** on an iteration.",
            inputSchema={
                "type": "object",
                "required": ["version", "goal"],
                "properties": {
                    "version": {"type": "string"},
                    "goal": {"type": "string"},
                    **_PLAN_PATH_PROP,
                },
            },
        ),
        Tool(
            name="add_task",
            description="Append a checkbox task to an iteration.",
            inputSchema={
                "type": "object",
                "required": ["version", "text"],
                "properties": {
                    "version": {"type": "string"},
                    "text": {"type": "string"},
                    "done": {"type": "boolean", "default": False},
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
        Tool(
            name="add_tasks",
            description=(
                "Append several checkbox tasks in one write. Prefer this over "
                "repeated add_task. Shared done/agent apply to every item."
            ),
            inputSchema={
                "type": "object",
                "required": ["version", "tasks"],
                "properties": {
                    "version": {"type": "string"},
                    "tasks": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                        "description": "Task texts to append, in order.",
                    },
                    "done": {
                        "type": "boolean",
                        "default": False,
                        "description": "Mark every added task done (default false).",
                    },
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
        Tool(
            name="complete_task",
            description=(
                "Tick one or many tasks in one write. For several, pass indexes "
                "(preferred after get_iteration) or tasks. For exactly one, "
                "index or task still work."
            ),
            inputSchema={
                "type": "object",
                "required": ["version"],
                "properties": {
                    "version": {"type": "string"},
                    **_TASK_ADDRESS_PROPS,
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
        Tool(
            name="reopen_task",
            description=(
                "Untick one or many tasks in one write. For several, pass "
                "indexes or tasks. For exactly one, index or task still work."
            ),
            inputSchema={
                "type": "object",
                "required": ["version"],
                "properties": {
                    "version": {"type": "string"},
                    **_TASK_ADDRESS_PROPS,
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
        Tool(
            name="update_task",
            description=(
                "Rewrite task text, preserving done state. One task: text + "
                "index/task. Several: changes[{text, index|task, expect?}]."
            ),
            inputSchema={
                "type": "object",
                "required": ["version"],
                "properties": {
                    "version": {"type": "string"},
                    "text": {"type": "string", "description": "New text for a single task."},
                    "changes": {
                        "type": "array",
                        "minItems": 1,
                        "description": (
                            "Several rewrites in one write. Do not mix with the "
                            "singular text + index/task shape."
                        ),
                        "items": {
                            "type": "object",
                            "required": ["text"],
                            "properties": {
                                "text": {"type": "string"},
                                "index": {"type": "integer", "minimum": 1},
                                "task": {"type": "string"},
                                "expect": {"type": "string"},
                            },
                        },
                    },
                    **_TASK_ADDRESS_PROPS,
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
        Tool(
            name="remove_task",
            description=(
                "Delete one or many tasks in one write. For several, pass "
                "indexes or tasks. Resolve-all then drop (indexes do not shift)."
            ),
            inputSchema={
                "type": "object",
                "required": ["version"],
                "properties": {
                    "version": {"type": "string"},
                    **_TASK_ADDRESS_PROPS,
                    **_PLAN_PATH_PROP,
                },
            },
        ),
        Tool(
            name="defer_task",
            description=(
                "Move one or many tasks to the backlog in one write. For several, "
                "pass indexes or tasks. Shared reason/agent apply to every item."
            ),
            inputSchema={
                "type": "object",
                "required": ["version"],
                "properties": {
                    "version": {"type": "string"},
                    "reason": {
                        "type": "string",
                        "description": "Optional why, appended to the backlog entry.",
                    },
                    **_TASK_ADDRESS_PROPS,
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
        Tool(
            name="add_to_backlog",
            description=(
                "Append one (text) or many (texts) items to Future (Backlog) "
                "in one write."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "One backlog item."},
                    "texts": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                        "description": "Several backlog items, in order. One write.",
                    },
                    "checkbox": {"type": "boolean", "default": False},
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
        Tool(
            name="append_prose",
            description="Append freeform markdown at top level.",
            inputSchema={
                "type": "object",
                "required": ["text"],
                "properties": {"text": {"type": "string"}, **_PLAN_PATH_PROP},
            },
        ),
        Tool(
            name="start_iteration",
            description="Mark iteration ACTIVE / current; clears other current markers.",
            inputSchema={
                "type": "object",
                "required": ["version"],
                "properties": {"version": {"type": "string"}, **_PLAN_PATH_PROP},
            },
        ),
        Tool(
            name="close_iteration",
            description=(
                "Mark iteration COMPLETE. Requires force=true if open tasks remain. "
                "Optional stamp (e.g. date) appended to title."
            ),
            inputSchema={
                "type": "object",
                "required": ["version"],
                "properties": {
                    "version": {"type": "string"},
                    "force": {"type": "boolean", "default": False},
                    "stamp": {"type": "string"},
                    **_PLAN_PATH_PROP,
                },
            },
        ),
        Tool(
            name="apply_ops",
            description=(
                "Apply several DIFFERENT mutations in one atomic write. Prefer this "
                "for turn-end bookkeeping (tick, add, backlog, close) and for any "
                "multi-step edit: one load/normalize/write, and if any op fails "
                "NOTHING is written, so PLAN.md is never left half-updated. Ops run "
                "in order and see earlier ops' changes, so create-then-populate-then-"
                "close works in one call. Each op is {\"op\": \"<tool name>\", ...that "
                "tool's own arguments}. version is inherited by ops that address an "
                "existing iteration and omit it (resolved once, before the first op); "
                "create_major / create_iteration always need their own, and "
                "add_to_backlog / append_prose take none. Use dry_run to validate a "
                "batch without writing. Indexes shift after remove_task/defer_task, so "
                "address by text in batches that also drop rows."
            ),
            inputSchema={
                "type": "object",
                "required": ["ops"],
                "properties": {
                    "ops": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": _OPS_CAP,
                        "description": (
                            "Mutations to apply in order. Each item is an object with "
                            "\"op\" plus that tool's arguments."
                        ),
                        "items": {
                            "type": "object",
                            "required": ["op"],
                            "properties": {
                                "op": {
                                    "type": "string",
                                    "enum": _OP_NAMES,
                                    "description": "Which mutating tool to run.",
                                }
                            },
                            "additionalProperties": True,
                        },
                    },
                    "version": {
                        "type": "string",
                        "description": (
                            "Default iteration for ops that address one and omit it. "
                            "Resolved once up front; defaults to the current iteration."
                        ),
                    },
                    "dry_run": {
                        "type": "boolean",
                        "default": False,
                        "description": (
                            "Validate and apply in memory, report the outcome, write "
                            "nothing. Raises everything a real call would."
                        ),
                    },
                    **_PLAN_PATH_PROP,
                    **_AGENT_PROP,
                },
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> list:
    _last_version["v"] = None
    result = await _call_tool(name, arguments)
    if _last_version["v"] and result:
        try:
            body = json.loads(result[0].text)
            if isinstance(body, dict) and body.get("success"):
                body["plan_version"] = _last_version["v"]
                return _text(json.dumps(body, indent=2))
        except (ValueError, AttributeError, IndexError):
            pass
    return result


def _sub_addr(args: dict[str, Any]) -> dict[str, Any]:
    return {
        "task": args.get("task"),
        "index": args.get("index"),
        "subtask": args.get("subtask"),
        "subtask_text": args.get("subtask_text"),
    }


def _sub_ok(path, ver: str, verb: str, pair) -> list:
    parent, sub = pair
    return _ok(
        path=str(path),
        version=ver,
        task=parent.text,
        subtask={"text": sub.text, "done": sub.done},
        message=f"{verb} 1 subtask",
    )


async def _call_tool(name: str, arguments: dict[str, Any]) -> list:
    try:
        args = arguments or {}

        if name in ("add_subtask", "complete_subtask", "reopen_subtask", "update_subtask", "remove_subtask"):
            ver = args.get("version")
            if not ver:
                return _err("version is required")
            sa = _sub_addr(args)
            if name == "add_subtask":
                fn = lambda p: mut.add_subtask(
                    p, ver, args.get("text") or "", task=sa["task"], index=sa["index"],
                    expect=args.get("expect"), done=bool(args.get("done", False)),
                    agent=args.get("agent"), position=args.get("position"),
                )
                verb = "added"
            elif name == "complete_subtask":
                fn = lambda p: mut.set_subtask_done(p, ver, True, agent=args.get("agent"), **sa)
                verb = "completed"
            elif name == "reopen_subtask":
                fn = lambda p: mut.set_subtask_done(p, ver, False, agent=args.get("agent"), **sa)
                verb = "reopened"
            elif name == "update_subtask":
                fn = lambda p: mut.update_subtask(p, ver, args.get("text") or "", agent=args.get("agent"), **sa)
                verb = "updated"
            else:
                fn = lambda p: mut.remove_subtask(p, ver, **sa)
                verb = "removed"
            _, pair, path = _mutate_result(args, fn)
            return _sub_ok(path, ver, verb, pair)

        if name == "set_plan_agent":
            agent_name = args.get("name")
            _, _, path = _mutate_result(args, lambda p: mut.set_plan_agent(p, agent_name))
            return _ok(path=str(path), agent=mut.check_agent_name(agent_name),
                       message="plan agent set" if agent_name else "plan agent removed")

        if name == "edit_rows":
            from powerplan import editing as ed

            ops = [dict(o) for o in (args.get("ops") or [])]
            default_version = args.get("version")
            if default_version:
                for o in ops:
                    o.setdefault("version", default_version)
            _, result, path = _mutate_result(args, lambda p: ed.apply_edit_ops(p, ops or []))
            return _ok(path=str(path), applied=len(result), results=result)

        if name == "open_plan":
            from powerplan import web

            path = resolve_plan_path(args.get("plan_path"))
            out = web.open_plan(str(path), args.get("agent") or None, browser=args.get("browser", True) is not False)
            return _ok(**out, message=("started powerplan web and opened " if out["started"] else "opened ")
                       + f"{path.name} at {out['url']}")

        if name == "get_plan":
            from powerplan import editing as ed

            plan = _load(args)
            return _ok(path=str(plan.path), **ed.plan_model(plan))

        if name == "create_plan":
            title = args.get("title")
            if not title:
                return _err("title is required")
            path = resolve_plan_path(
                args.get("plan_path"),
                must_exist=False,
            )
            # default name PLAN.md when only directory implied — resolve_plan_path
            # already returns cwd/PLAN.md when missing
            plan = mut.create_plan(
                title=title,
                goal=args.get("goal"),
                philosophy=args.get("philosophy"),
                plan_path=path,
                force=bool(args.get("force", False)),
                seed_major=args.get("seed_major", True) is not False,
            )
            return _ok(
                path=str(path),
                created=True,
                title=plan.title,
                iterations=len(plan.all_iterations()),
            )

        if name == "get_current_iteration":
            return _text(get_current_iteration_view(_load(args)))
        if name == "get_iteration":
            version = args.get("version")
            if not version:
                return _err("version is required")
            return _text(get_iteration_view(_load(args), version))
        if name == "list_iterations":
            return _text(list_iterations_view(_load(args), args.get("filter", "all")))
        if name == "find_task":
            text = args.get("text")
            if text is None or str(text).strip() == "":
                return _err("text is required")
            return _text(find_task_view(_load(args), str(text)))
        if name == "get_backlog":
            return _text(get_backlog_view(_load(args)))
        if name == "show_miniplan":
            try:
                snippet = show_miniplan(
                    _load(args),
                    version=args.get("version"),
                    before=args.get("before", 1),
                    after=args.get("after", 1),
                )
            except ValueError as exc:
                return _err(str(exc))
            return _text(snippet if snippet else "No iterations found in plan.\n")
        if name == "show_current_iteration":
            return _text(show_current_iteration(_load(args)))
        if name == "show_plan":
            return _text(show_plan(_load(args)))
        if name == "check_plan":
            plan = _load(args)
            report = mut.check_plan(plan)
            report["path"] = str(plan.path) if plan.path else None
            report["success"] = True
            return _text(json.dumps(report, indent=2))

        if name == "create_major":
            ver, title = args.get("version"), args.get("title")
            if not ver or not title:
                return _err("version and title are required")
            return _mutate(
                args,
                lambda p: mut.create_major(p, ver, title, description=args.get("description")),
            )
        if name == "create_iteration":
            ver, title = args.get("version"), args.get("title")
            if not ver or not title:
                return _err("version and title are required")
            return _mutate(
                args,
                lambda p: mut.create_iteration(
                    p,
                    ver,
                    title,
                    major=args.get("major"),
                    goal=args.get("goal"),
                    status=args.get("status"),
                    description=args.get("description"),
                ),
            )
        if name == "set_iteration_goal":
            ver, goal = args.get("version"), args.get("goal")
            if not ver or goal is None:
                return _err("version and goal are required")
            return _mutate(args, lambda p: mut.set_iteration_goal(p, ver, goal))
        if name == "add_task":
            ver, text = args.get("version"), args.get("text")
            if not ver or text is None:
                return _err("version and text are required")
            return _mutate(
                args,
                lambda p: mut.add_task(
                    p, ver, text, done=bool(args.get("done", False)), agent=args.get("agent")
                ),
            )
        if name == "add_tasks":
            ver, tasks = args.get("version"), args.get("tasks")
            if not ver:
                return _err("version is required")
            if not isinstance(tasks, list) or not tasks:
                return _err("tasks must be a non-empty list of strings")
            plan, added, path = _mutate_result(
                args,
                lambda p: mut.add_tasks(
                    p,
                    ver,
                    tasks,
                    done=bool(args.get("done", False)),
                    agent=args.get("agent"),
                ),
            )
            it = plan.find_iteration(ver)
            n = len(added or [])
            start_idx = (it.total_count - n + 1) if it is not None else 1
            return _ok(
                path=str(path),
                version=ver,
                added=n,
                tasks=[
                    {"index": start_idx + i, "text": t.text, "done": t.done}
                    for i, t in enumerate(added or [])
                ],
                message=f"added {n} task(s)",
            )
        if name in ("complete_task", "reopen_task", "update_task", "remove_task", "defer_task"):
            ver = args.get("version")
            if not ver:
                return _err("version is required")
            addr = {
                "task": args.get("task"),
                "index": args.get("index"),
                "expect": args.get("expect"),
                "tasks": args.get("tasks"),
                "indexes": args.get("indexes"),
            }
            singular = {
                "task": addr["task"],
                "index": addr["index"],
                "expect": addr["expect"],
            }

            if name == "update_task":
                changes = args.get("changes")
                if changes is not None:
                    _, result, path = _mutate_result(
                        args,
                        lambda p: mut.update_task(
                            p, ver, changes=changes, agent=args.get("agent")
                        ),
                    )
                    return _pairs_ok(path, ver, "updated", result)
                if addr["tasks"] is not None or addr["indexes"] is not None:
                    return _err("for several updates, pass changes (not tasks/indexes)")
                text = args.get("text")
                if text is None or str(text).strip() == "":
                    return _err("text is required (or pass changes)")
                _, result, path = _mutate_result(
                    args,
                    lambda p: mut.update_task(
                        p, ver, text=text, agent=args.get("agent"), **singular
                    ),
                )
                return _pairs_ok(path, ver, "updated", result)

            if name == "complete_task":
                fn = lambda p: mut.complete_task(p, ver, agent=args.get("agent"), **addr)
                verb = "completed"
            elif name == "reopen_task":
                fn = lambda p: mut.reopen_task(p, ver, agent=args.get("agent"), **addr)
                verb = "reopened"
            elif name == "remove_task":
                fn = lambda p: mut.remove_task(p, ver, **addr)
                verb = "removed"
            else:  # defer_task
                fn = lambda p: mut.defer_task(
                    p, ver, reason=args.get("reason"), agent=args.get("agent"), **addr
                )
                verb = "deferred"

            _, result, path = _mutate_result(args, fn)
            if name == "defer_task":
                rows = [
                    {"index": i, "text": t.text, "done": t.done}
                    for i, t, _item in result
                ]
                backlog = [{"text": item.text} for _i, _t, item in result]
                return _ok(
                    path=str(path),
                    version=ver,
                    updated=len(rows),
                    tasks=rows,
                    backlog=backlog,
                    message=f"{verb} {len(rows)} task(s)",
                )
            return _pairs_ok(path, ver, verb, result)
        if name == "add_to_backlog":
            text, texts = args.get("text"), args.get("texts")
            if text is not None and texts is not None:
                return _err("pass either text or texts, not both")
            if text is None and texts is None:
                return _err("text or texts is required")
            _, result, path = _mutate_result(
                args,
                lambda p: mut.add_to_backlog(
                    p,
                    text=text,
                    texts=texts,
                    agent=args.get("agent"),
                    checkbox=bool(args.get("checkbox", False)),
                ),
            )
            items = result if isinstance(result, list) else [result]
            return _ok(
                path=str(path),
                added=len(items),
                backlog=[{"text": i.text} for i in items],
                message=f"added {len(items)} backlog item(s)",
            )
        if name == "append_prose":
            text = args.get("text")
            if text is None:
                return _err("text is required")
            return _mutate(args, lambda p: mut.append_prose(p, text))
        if name == "start_iteration":
            ver = args.get("version")
            if not ver:
                return _err("version is required")
            return _mutate(args, lambda p: mut.start_iteration(p, ver))
        if name == "close_iteration":
            ver = args.get("version")
            if not ver:
                return _err("version is required")
            return _mutate(
                args,
                lambda p: mut.close_iteration(
                    p, ver, force=bool(args.get("force", False)), stamp=args.get("stamp")
                ),
            )

        if name == "apply_ops":
            ops = args.get("ops")
            if not isinstance(ops, list) or not ops:
                return _err("ops must be a non-empty list of operations")
            dry = bool(args.get("dry_run", False))
            path = _resolve_existing(args)
            holder: dict[str, Any] = {}

            def run(p):
                holder["r"] = mut.apply_ops(
                    p, ops, version=args.get("version"), agent=args.get("agent")
                )

            try:
                plan = _save(path, run, args, dry_run=dry)
            except ValueError as exc:
                extra: dict[str, Any] = {}
                if isinstance(exc, mut._OpFailed):
                    extra["failed_op"] = {"i": exc.i, "op": exc.op}
                # Nothing was written: the whole batch is rolled back by never
                # reaching write_plan_file.
                return _err(
                    str(exc),
                    error_type="ValueError",
                    written=False,
                    applied=0,
                    **extra,
                )

            result = holder.get("r") or {}
            applied = result.get("applied", 0)
            return _ok(
                path=str(path),
                dry_run=dry,
                written=not dry,
                applied=applied,
                ops=result.get("ops", []),
                resolved_version=result.get("resolved_version"),
                check=result.get("check", {}),
                iterations=len(plan.all_iterations()),
                message=(
                    f"dry run: {applied} op(s) would apply, nothing written"
                    if dry
                    else f"applied {applied} op(s) in one write"
                ),
            )

        return _err(f"Unknown tool: {name}")
    except mut.StaleVersionError as e:
        return _err(
            str(e),
            error_type="StaleVersion",
            written=False,
            base_version=e.base_version,
            current_version=e.current_version,
        )
    except FileNotFoundError as e:
        return _err(str(e), error_type="FileNotFoundError", hint="create_plan")
    except FileExistsError as e:
        return _err(str(e), error_type="FileExistsError", hint="force=true")
    except Exception as e:
        return _err(str(e), error_type=type(e).__name__)


async def main() -> None:
    async with stdio_server() as (read_stream, write_stream):
        init_options = InitializationOptions(
            server_name="powerplan",
            server_version=SERVER_VERSION,
            instructions=INSTRUCTIONS,
            capabilities=server.get_capabilities(
                notification_options=NotificationOptions(),
                experimental_capabilities={},
            ),
        )
        await server.run(read_stream, write_stream, init_options)


def run_sync() -> None:
    """Console entry: ``powerplan`` runs the MCP server; ``powerplan web`` the editor."""
    if len(sys.argv) > 1 and sys.argv[1] == "web":
        from powerplan import web

        raise SystemExit(web.main(sys.argv[2:]))
    asyncio.run(main())


if __name__ == "__main__":
    run_sync()
