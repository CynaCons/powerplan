"""
Row-level editing for the plan editor (``powerplan web``) and the MCP
``edit_rows`` tool.

An iteration's checklist is seen as flat *rows*: every task and subtask in
file order, numbered from 0. Depth 0 is a task, depth 1 a subtask of the task
above it. This is the model the editor shows, so a keystroke maps to exactly
one operation here:

  Enter            -> insert (after the row, same depth), text split client-side
  Backspace empty  -> delete
  Tab / Shift+Tab  -> indent / outdent
  Alt+Up / Down    -> move
  Ctrl+Enter, box  -> tick

Rows that do not change keep their raw bytes, so a write touches only the
lines it has to. Every row operation may carry ``expect`` (the row's text
without agent tag); a mismatch refuses the whole batch.
"""

from __future__ import annotations

from typing import Any, List, Optional, Sequence, Tuple, Union

from . import mutations as mut
from .plan_model import Iteration, Plan, ProseBlock, Subtask, Task

Row = Union[Task, Subtask]

ROW_OPS = ("tick", "text", "insert", "delete", "indent", "outdent", "move")
OTHER_OPS = ("goal", "iteration_title", "major_title", "plan_title", "plan_agent")
OPS = ROW_OPS + OTHER_OPS
MAX_OPS = 100


def rows(it: Iteration) -> List[Row]:
    """Tasks and subtasks of an iteration in file order."""
    return [n for n in it.body if isinstance(n, (Task, Subtask))]


def row_depth(node: Row) -> int:
    return 1 if isinstance(node, Subtask) else 0


def row_text(node: Row) -> str:
    """Display text: the line's text without its ``[agent: …]`` tag."""
    return mut._strip_agent_tag(node.text)


def row_agent(node: Row) -> Optional[str]:
    return mut._existing_agent(node.text)


# ---------------------------------------------------------------------------
# Layout: body = prefix + units + suffix, a unit being a row and the prose
# that directly follows it (kept with it when rows move).
# ---------------------------------------------------------------------------


def _layout(it: Iteration) -> Tuple[list, List[Tuple[Row, list]], list]:
    body = it.body
    idx = [i for i, n in enumerate(body) if isinstance(n, (Task, Subtask))]
    if not idx:
        cut = mut._task_insert_index(it)
        return body[:cut], [], body[cut:]
    first, last = idx[0], idx[-1]
    prefix = body[:first]
    tail = body[last + 1:]
    # Trailing blank prose and anything after it stays in the suffix; prose
    # between rows travels with the row above it.
    units: List[Tuple[Row, list]] = []
    for n in body[first:last + 1]:
        if isinstance(n, (Task, Subtask)):
            units.append((n, []))
        else:
            units[-1][1].append(n)
    return prefix, units, tail


def _rebuild(it: Iteration, prefix: list, units: List[Tuple[Row, list]], suffix: list) -> None:
    body = list(prefix)
    tasks: List[Task] = []
    for i, (node, trailers) in enumerate(units):
        if isinstance(node, Subtask) and not tasks:
            # A subtask with no task above it becomes a task.
            node = _as_task(node)
            units[i] = (node, trailers)
        if isinstance(node, Task):
            node.subtasks = []
            tasks.append(node)
        else:
            tasks[-1].subtasks.append(node)
        body.append(node)
        body.extend(trailers)
    body.extend(suffix)
    it.body = body
    it.tasks = tasks


def _line(text: str, done: bool, agent: Optional[str], indent: str, like: str) -> str:
    base = mut.format_task_line(text, done=done, agent=agent)
    return mut._with_eol(indent + base, like)


def _as_task(node: Row) -> Task:
    if isinstance(node, Task):
        return node
    text, agent = row_text(node), row_agent(node)
    return Task(text=node.text, done=node.done, raw=_line(text, node.done, agent, "", node.raw))


def _as_subtask(node: Row, indent: str = "  ") -> Subtask:
    if isinstance(node, Subtask):
        return node
    text, agent = row_text(node), row_agent(node)
    return Subtask(
        text=node.text, done=node.done, raw=_line(text, node.done, agent, indent, node.raw), indent=indent
    )


def _indent_for(units: List[Tuple[Row, list]], at: int) -> str:
    """The indent the subtasks around row ``at`` already use."""
    for j in range(at, -1, -1):
        if isinstance(units[j][0], Subtask):
            return units[j][0].indent
        if isinstance(units[j][0], Task):
            for k in range(j + 1, len(units)):
                if isinstance(units[k][0], Subtask):
                    return units[k][0].indent
                if isinstance(units[k][0], Task):
                    break
            break
    return "  "


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------


def _row_index(units, op: dict, key: str = "row") -> int:
    try:
        i = int(op.get(key))
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be an integer row number")
    exp = op.get("expect")
    if exp is not None:
        want = mut._strip_agent_tag(str(exp)).strip()
        if 0 <= i < len(units) and row_text(units[i][0]).strip() == want:
            return i
        # Someone else added or removed rows since the caller read the plan:
        # follow the row to where it is now, when exactly one row matches.
        hits = [j for j, (n, _) in enumerate(units) if row_text(n).strip() == want]
        if len(hits) == 1:
            return hits[0]
        got = row_text(units[i][0]).strip() if 0 <= i < len(units) else None
        raise ValueError(f"row {i} changed: plan has {got!r}, expected {str(exp)!r}")
    if i < 0 or i >= len(units):
        raise ValueError(f"{key} {i} out of range (0..{len(units) - 1})")
    return i


def _apply_row_op(it: Iteration, op: dict, default_agent: Optional[str]) -> dict:
    name = op["op"]
    prefix, units, suffix = _layout(it)

    if name == "insert":
        text = str(op.get("text") or "")
        mut._single_line(text)
        depth = 1 if int(op.get("depth") or 0) else 0
        after = op.get("after")
        at = -1 if after is None else int(after)
        if at >= 0 and op.get("after_expect") is not None:
            at = _row_index(units, {"row": at, "expect": op["after_expect"]})
        if at < -1 or at >= len(units):
            raise ValueError(f"after {at} out of range (-1..{len(units) - 1})")
        if depth == 1 and at == -1:
            depth = 0
        agent = mut.check_agent_name(op.get("agent"))
        like = units[at][0].raw if at >= 0 else (units[0][0].raw if units else "\n")
        if depth:
            indent = _indent_for(units, at)
            node: Row = Subtask(
                text=text + mut._agent_suffix(agent), done=bool(op.get("done")),
                raw=_line(text, bool(op.get("done")), agent, indent, like), indent=indent,
            )
        else:
            node = Task(text=text + mut._agent_suffix(agent), done=bool(op.get("done")),
                        raw=_line(text, bool(op.get("done")), agent, "", like))
        # The position is honoured as given (line-based, like PowerScroll's
        # text editor): a task inserted above a subtask adopts it. Empty rows
        # are allowed while typing and are written as "- [ ] " lines.
        units.insert(at + 1, (node, []))
        _rebuild(it, prefix, units, suffix)
        return {"row": at + 1}

    i = _row_index(units, op)
    node, trailers = units[i]

    if name == "tick":
        done = bool(op.get("done", not node.done))
        agent = mut.check_agent_name(op.get("agent")) or None
        if isinstance(node, Task):
            mut._set_task_done(node, done, agent)
        else:
            mut._set_subtask_done(node, done, agent)
        return {"row": i}

    if name == "text":
        text = str(op.get("text") or "")
        mut._single_line(text)
        agent = row_agent(node)
        indent = node.indent if isinstance(node, Subtask) else ""
        node.text = mut._strip_agent_tag(text) + mut._agent_suffix(agent)
        node.raw = _line(mut._strip_agent_tag(text), node.done, agent, indent, node.raw)
        return {"row": i}

    if name == "delete":
        # Subtasks of a deleted task are kept: they move up under the task
        # above, or become tasks when there is none (line-based, like the
        # PowerScroll editor). Its trailing prose goes with it.
        units.pop(i)
        _rebuild(it, prefix, units, suffix)
        return {"row": max(0, i - 1)}

    if name == "indent":
        if i == 0:
            raise ValueError("the first row cannot become a subtask")
        if isinstance(node, Subtask):
            return {"row": i}  # one level deep is all a plan has
        units[i] = (_as_subtask(node, _indent_for(units, i - 1)), trailers)
        _rebuild(it, prefix, units, suffix)
        return {"row": i}

    if name == "outdent":
        if isinstance(node, Task):
            return {"row": i}
        units[i] = (_as_task(node), trailers)
        _rebuild(it, prefix, units, suffix)
        return {"row": i}

    if name == "move":
        step = -1 if int(op.get("dir") or 0) < 0 else 1
        if isinstance(node, Task):
            # A task moves with its subtasks, over the neighbouring task block.
            end = i + 1
            while end < len(units) and isinstance(units[end][0], Subtask):
                end += 1
            block = units[i:end]
            if step < 0:
                j = i - 1
                while j >= 0 and isinstance(units[j][0], Subtask):
                    j -= 1
                if j < 0:
                    return {"row": i}
                units[j:end] = block + units[j:i]
                new = j
            else:
                if end >= len(units):
                    return {"row": i}
                k = end + 1
                while k < len(units) and isinstance(units[k][0], Subtask):
                    k += 1
                units[i:k] = units[end:k] + block
                new = i + (k - end)
        else:
            j = i + step
            if j < 0 or j >= len(units) or isinstance(units[j][0], Task):
                return {"row": i}  # a subtask stays under its task
            units[i], units[j] = units[j], units[i]
            new = j
        _rebuild(it, prefix, units, suffix)
        return {"row": new}

    raise ValueError(f"unknown row op {name!r}")


def apply_edit_ops(plan: Plan, ops: Sequence[dict], *, agent: Optional[str] = None) -> List[dict]:
    """Apply editor operations in order (in memory). Any failure raises."""
    if not isinstance(ops, (list, tuple)) or not ops:
        raise ValueError("ops must be a non-empty list")
    if len(ops) > MAX_OPS:
        raise ValueError(f"at most {MAX_OPS} ops per call")
    out: List[dict] = []
    for n, op in enumerate(ops):
        if not isinstance(op, dict) or op.get("op") not in OPS:
            raise ValueError(f"ops[{n}]: op must be one of {', '.join(OPS)}")
        try:
            name = op["op"]
            if name in ROW_OPS:
                it = mut._iteration_or_raise(plan, str(op.get("version") or ""))
                out.append(_apply_row_op(it, op, agent))
            elif name == "goal":
                text = mut._single_line(str(op.get("text") or "").strip(), "goal")
                mut.set_iteration_goal(plan, str(op.get("version")), text)
                out.append({})
            elif name == "iteration_title":
                mut.set_iteration_title(plan, str(op.get("version")), str(op.get("text") or ""))
                out.append({})
            elif name == "major_title":
                mut.set_major_title(plan, str(op.get("major")), str(op.get("text") or ""))
                out.append({})
            elif name == "plan_title":
                mut.set_plan_title(plan, str(op.get("text") or ""))
                out.append({})
            elif name == "plan_agent":
                mut.set_plan_agent(plan, op.get("agent"))
                out.append({})
        except ValueError as exc:
            raise ValueError(f"ops[{n}] ({op.get('op')}): {exc}") from None
    return out


# ---------------------------------------------------------------------------
# JSON model for the editor: the counts here are PowerPlan's own.
# ---------------------------------------------------------------------------


def plan_model(plan: Plan) -> dict[str, Any]:
    from .plan_model import MajorSection

    current = plan.current_iteration()

    def it_dict(it: Iteration) -> dict:
        rs = rows(it)
        title = it.title
        wp = None
        import re

        m = re.match(r"^\[([A-Za-z0-9][A-Za-z0-9._-]*)\]\s*(.*)$", title)
        if m:
            wp, title = m.group(1), m.group(2)
        return {
            "version": it.version,
            "title": title,
            "wp": wp,
            "status": it.status,
            "goal": it.goal,
            "complete": it.is_complete,
            "current": it is current,
            "done": it.done_count,
            "total": it.total_count,
            "rows": [
                {"depth": row_depth(r), "text": row_text(r), "done": r.done, "agent": row_agent(r)}
                for r in rs
            ],
        }

    units: List[dict] = []
    loose: List[dict] = []
    for block in plan.blocks:
        if isinstance(block, MajorSection):
            its = [it_dict(c) for c in block.children if isinstance(c, Iteration)]
            units.append({"version": block.version, "title": block.title, "iterations": its})
        elif isinstance(block, Iteration):
            loose.append(it_dict(block))
    if loose:
        units.insert(0, {"version": "", "title": "Iterations", "iterations": loose})
    goal = None
    import re

    for b in plan.blocks:
        if not isinstance(b, ProseBlock):
            break
        for line in b.raw.splitlines():
            g = re.match(r"^\*\*Goal:\*\*\s*(.*)$", line.strip())
            if g and goal is None:
                goal = g.group(1).strip()
    return {
        "title": plan.title,
        "goal": goal,
        "agent": plan.agent,
        "version": plan.version,
        "current": current.version if current else None,
        "units": units,
        "backlog": [i.text for i in plan.all_backlog_items()],
        "editable": bool(plan.all_iterations()),
    }
