"""v0.12.0: subtasks, the add_task / tag fixes, base_version, the cross-process
lock, the plan's Agent line and the editor's row operations."""

from __future__ import annotations

import multiprocessing as mp
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from powerplan import editing as ed  # noqa: E402
from powerplan import mutations as mut  # noqa: E402
from powerplan.plan_parser import parse_plan, parse_plan_file, plan_version  # noqa: E402
from powerplan.plan_writer import write_plan  # noqa: E402

PLAN = """# Demo plan

**Goal:** Ship it.

## v0.1 — Core

### v0.1.0 — First (ACTIVE)
**Goal:** Boot.
- [x] Scaffold [agent: claude]
- [ ] Lock [agent: codex]
  - [x] fcntl
  - [ ] msvcrt
- [ ] Docs

### v0.1.1 — Second
- [ ] Later

## Backlog
- Someday
"""


def _plan(tmp_path: Path, text: str = PLAN) -> Path:
    p = tmp_path / "PLAN.md"
    p.write_bytes(text.encode("utf-8"))
    return p


def test_subtasks_parse_and_round_trip():
    plan = parse_plan(PLAN)
    it = plan.find_iteration("v0.1.0")
    assert [t.text.split(" [")[0] for t in it.tasks] == ["Scaffold", "Lock", "Docs"]
    assert [s.text for s in it.tasks[1].subtasks] == ["fcntl", "msvcrt"]
    assert it.total_count == 3  # subtasks are not tasks
    assert write_plan(plan) == PLAN


def test_indented_checkbox_after_prose_stays_prose():
    text = PLAN.replace("- [ ] Docs\n", "- [ ] Docs\n\nSome note\n  - [ ] not a subtask\n")
    plan = parse_plan(text)
    assert plan.find_iteration("v0.1.0").tasks[2].subtasks == []
    assert write_plan(plan) == text


def test_add_task_keeps_previous_subtasks_in_place(tmp_path):
    text = PLAN.replace("- [ ] Docs\n", "")
    p = _plan(tmp_path, text)
    mut.mutate_and_save(p, lambda pl: mut.add_task(pl, "v0.1.0", "New one"))
    out = p.read_text()
    assert "  - [ ] msvcrt\n- [ ] New one\n" in out
    it = parse_plan_file(p).find_iteration("v0.1.0")
    assert [s.text for s in it.tasks[1].subtasks] == ["fcntl", "msvcrt"]
    assert it.tasks[2].subtasks == []


def test_tick_and_reopen_keep_the_agent_tag(tmp_path):
    p = _plan(tmp_path)
    mut.mutate_and_save(p, lambda pl: mut.complete_task(pl, "v0.1.0", index=2))
    assert "- [x] Lock [agent: codex]\n" in p.read_text()
    mut.mutate_and_save(p, lambda pl: mut.reopen_task(pl, "v0.1.0", index=2))
    assert "- [ ] Lock [agent: codex]\n" in p.read_text()
    mut.mutate_and_save(p, lambda pl: mut.complete_task(pl, "v0.1.0", index=2, agent="gemini-3.1"))
    assert "- [x] Lock [agent: gemini-3.1]\n" in p.read_text()


def test_multi_line_text_is_refused(tmp_path):
    p = _plan(tmp_path)
    before = p.read_bytes()
    for fn in (
        lambda pl: mut.add_task(pl, "v0.1.0", "two\nlines"),
        lambda pl: mut.update_task(pl, "v0.1.0", index=1, text="a\r\nb"),
        lambda pl: mut.add_subtask(pl, "v0.1.0", "x\ny", index=2),
    ):
        with pytest.raises(ValueError, match="single line"):
            mut.mutate_and_save(p, fn)
    assert p.read_bytes() == before


def test_subtask_operations(tmp_path):
    p = _plan(tmp_path)
    mut.mutate_and_save(p, lambda pl: mut.add_subtask(pl, "v0.1.0", "Windows CI", task="Lock", agent="codex"))
    mut.mutate_and_save(p, lambda pl: mut.set_subtask_done(pl, "v0.1.0", True, index=2, subtask=2))
    mut.mutate_and_save(p, lambda pl: mut.update_subtask(pl, "v0.1.0", "fcntl (Linux, macOS)", index=2, subtask_text="fcntl"))
    mut.mutate_and_save(p, lambda pl: mut.add_subtask(pl, "v0.1.0", "Outline", task="Docs"))
    out = p.read_text()
    assert (
        "- [ ] Lock [agent: codex]\n  - [x] fcntl (Linux, macOS)\n  - [x] msvcrt\n"
        "  - [ ] Windows CI [agent: codex]\n- [ ] Docs\n  - [ ] Outline\n"
    ) in out
    mut.mutate_and_save(p, lambda pl: mut.remove_subtask(pl, "v0.1.0", task="Lock", subtask=3))
    assert "Windows CI" not in p.read_text()
    # Removing a task removes its subtasks too.
    mut.mutate_and_save(p, lambda pl: mut.remove_task(pl, "v0.1.0", task="Lock"))
    assert "fcntl" not in p.read_text() and "msvcrt" not in p.read_text()


def test_crlf_lines_stay_crlf(tmp_path):
    p = _plan(tmp_path, PLAN.replace("\n", "\r\n"))
    mut.mutate_and_save(p, lambda pl: mut.complete_task(pl, "v0.1.0", index=3))
    mut.mutate_and_save(p, lambda pl: mut.set_subtask_done(pl, "v0.1.0", True, index=2, subtask=2))
    data = p.read_bytes()
    assert b"- [x] Docs\r\n" in data and b"  - [x] msvcrt\r\n" in data
    assert b"\n" not in data.replace(b"\r\n", b"")


def test_base_version_refuses_a_stale_write(tmp_path):
    p = _plan(tmp_path)
    v0 = plan_version(p.read_bytes())
    assert parse_plan_file(p).version == v0
    plan = mut.mutate_and_save(p, lambda pl: mut.complete_task(pl, "v0.1.0", index=3), base_version=v0)
    v1 = plan_version(p.read_bytes())
    assert plan.version == v1 != v0
    with pytest.raises(mut.StaleVersionError) as err:
        mut.mutate_and_save(p, lambda pl: mut.add_task(pl, "v0.1.0", "x"), base_version=v0)
    assert err.value.current_version == v1
    assert err.value.current_text == p.read_text()
    assert "- [ ] x\n" not in p.read_text()


def _racer(path: str, who: str, n: int) -> None:
    sys.path.insert(0, str(ROOT))
    from powerplan import mutations as m

    for i in range(n):
        m.mutate_and_save(path, lambda pl, i=i: m.add_task(pl, "v0.1.1", f"{who}-{i}"))


def test_two_processes_lose_no_write(tmp_path):
    p = _plan(tmp_path)
    ctx = mp.get_context("spawn")
    n = 40
    procs = [ctx.Process(target=_racer, args=(str(p), w, n)) for w in ("a", "b")]
    for pr in procs:
        pr.start()
    for pr in procs:
        pr.join(60)
        assert pr.exitcode == 0
    texts = [t.text for t in parse_plan_file(p).find_iteration("v0.1.1").tasks]
    assert sum(t.startswith("a-") for t in texts) == n
    assert sum(t.startswith("b-") for t in texts) == n
    assert sorted(q.name for q in tmp_path.iterdir()) == ["PLAN.md"]


def test_plan_agent_line(tmp_path):
    p = _plan(tmp_path)
    assert parse_plan_file(p).agent is None
    mut.mutate_and_save(p, lambda pl: mut.set_plan_agent(pl, "codex-5.3"))
    assert "**Goal:** Ship it.\n**Agent:** codex-5.3\n" in p.read_text()
    assert parse_plan_file(p).agent == "codex-5.3"
    mut.mutate_and_save(p, lambda pl: mut.set_plan_agent(pl, "claude-opus-5-5"))
    assert parse_plan_file(p).agent == "claude-opus-5-5"
    with pytest.raises(ValueError, match="not valid"):
        mut.mutate_and_save(p, lambda pl: mut.set_plan_agent(pl, "codex 5.3"))
    mut.mutate_and_save(p, lambda pl: mut.set_plan_agent(pl, ""))
    assert "**Agent:**" not in p.read_text()


def test_titles(tmp_path):
    p = _plan(tmp_path)
    mut.mutate_and_save(p, lambda pl: mut.set_iteration_title(pl, "v0.1.0", "Renamed"))
    mut.mutate_and_save(p, lambda pl: mut.set_major_title(pl, "v0.1", "Kernel"))
    mut.mutate_and_save(p, lambda pl: mut.set_plan_title(pl, "Better plan"))
    out = p.read_text()
    assert "### v0.1.0 — Renamed (ACTIVE)\n" in out
    assert "## v0.1 — Kernel\n" in out
    assert out.startswith("# Better plan\n")


# --- editor row operations -------------------------------------------------


def _edit(p: Path, *ops, **kw):
    return mut.mutate_and_save(p, lambda pl: ed.apply_edit_ops(pl, list(ops)), **kw)


def _rows(p: Path, v="v0.1.0"):
    it = parse_plan_file(p).find_iteration(v)
    return [("  " * ed.row_depth(r)) + ("x " if r.done else "o ") + ed.row_text(r) for r in ed.rows(it)]


def test_rows_model():
    model = ed.plan_model(parse_plan(PLAN))
    it = model["units"][0]["iterations"][0]
    assert it["current"] and it["done"] == 1 and it["total"] == 3
    assert [(r["depth"], r["text"], r["agent"]) for r in it["rows"]][:3] == [
        (0, "Scaffold", "claude"), (0, "Lock", "codex"), (1, "fcntl", None)
    ]


def test_edit_tick_text_insert_delete(tmp_path):
    p = _plan(tmp_path)
    _edit(p, {"op": "tick", "version": "v0.1.0", "row": 3, "done": True})
    _edit(p, {"op": "text", "version": "v0.1.0", "row": 4, "expect": "Docs", "text": "Docs page"})
    _edit(p, {"op": "insert", "version": "v0.1.0", "after": 4, "text": "Release", "depth": 0})
    _edit(p, {"op": "insert", "version": "v0.1.0", "after": 2, "text": "kqueue", "depth": 1})
    assert _rows(p) == [
        "x Scaffold", "o Lock", "  x fcntl", "  o kqueue", "  x msvcrt", "o Docs page", "o Release"
    ]
    _edit(p, {"op": "delete", "version": "v0.1.0", "row": 3})
    assert "kqueue" not in p.read_text()
    assert "- [ ] Lock [agent: codex]\n" in p.read_text()  # tag kept on an untouched row


def test_edit_indent_outdent_move(tmp_path):
    p = _plan(tmp_path)
    _edit(p, {"op": "indent", "version": "v0.1.0", "row": 4})  # Docs -> subtask of Lock
    assert _rows(p)[-1] == "  o Docs"
    assert "  - [ ] Docs\n" in p.read_text()
    _edit(p, {"op": "outdent", "version": "v0.1.0", "row": 2})  # fcntl -> task, takes msvcrt + Docs
    assert _rows(p) == ["x Scaffold", "o Lock", "x fcntl", "  o msvcrt", "  o Docs"]
    _edit(p, {"op": "move", "version": "v0.1.0", "row": 2, "dir": -1})  # fcntl block up over Lock
    assert _rows(p) == ["x Scaffold", "x fcntl", "  o msvcrt", "  o Docs", "o Lock"]
    _edit(p, {"op": "move", "version": "v0.1.0", "row": 3, "dir": -1})  # subtask swaps within its task
    assert _rows(p) == ["x Scaffold", "x fcntl", "  o Docs", "  o msvcrt", "o Lock"]
    _edit(p, {"op": "move", "version": "v0.1.0", "row": 2, "dir": -1})  # cannot leave its task
    assert _rows(p)[2] == "  o Docs"


def test_edit_batch_is_all_or_nothing(tmp_path):
    p = _plan(tmp_path)
    before = p.read_bytes()
    with pytest.raises(ValueError, match="ops\\[1\\]"):
        _edit(p, {"op": "tick", "version": "v0.1.0", "row": 4}, {"op": "text", "version": "v0.1.0", "row": 0, "expect": "Nope", "text": "x"})
    assert p.read_bytes() == before


def test_edit_header_ops(tmp_path):
    p = _plan(tmp_path)
    _edit(
        p,
        {"op": "goal", "version": "v0.1.1", "text": "Later things"},
        {"op": "iteration_title", "version": "v0.1.1", "text": "Third"},
        {"op": "plan_agent", "agent": "codex-5.3"},
    )
    out = p.read_text()
    assert "### v0.1.1 — Third\n**Goal:** Later things\n" in out
    assert "**Agent:** codex-5.3" in out


def test_unchanged_rows_keep_their_bytes(tmp_path):
    odd = PLAN.replace("- [ ] Docs\n", "*   [ ]  Docs   \n")
    p = _plan(tmp_path, odd)
    _edit(p, {"op": "tick", "version": "v0.1.0", "row": 0, "done": False})
    assert "*   [ ]  Docs   \n" in p.read_text()


# --------------------------------------------------------------------------
# MCP surface
# --------------------------------------------------------------------------

import asyncio  # noqa: E402
import json  # noqa: E402

from powerplan.server import call_tool, list_tools  # noqa: E402


def _call(tool, path, **kw):
    out = asyncio.run(call_tool(tool, {"plan_path": str(path), **kw}))
    return json.loads(out[0].text)


def test_new_tools_are_listed_and_mutators_take_base_version():
    tools = {t.name: t for t in asyncio.run(list_tools())}
    for name in ("add_subtask", "complete_subtask", "reopen_subtask", "update_subtask",
                 "remove_subtask", "set_plan_agent", "get_plan", "edit_rows"):
        assert name in tools, name
    for name in ("add_task", "complete_task", "edit_rows", "set_plan_agent"):
        assert "base_version" in tools[name].inputSchema["properties"], name


def test_get_plan_then_edit_rows_with_the_version(tmp_path):
    p = _plan(tmp_path)
    model = _call("get_plan", p)
    assert model["agent"] is None
    v = model["version"]
    it = model["units"][0]["iterations"][0]
    assert [r["text"] for r in it["rows"]][:3] == ["Scaffold", "Lock", "fcntl"]
    out = _call("edit_rows", p, version="v0.1.0", base_version=v,
                ops=[{"op": "tick", "row": 3}])
    assert out.get("plan_version") and out["plan_version"] != v
    assert "  - [x] msvcrt\n" in p.read_text()


def test_stale_base_version_is_refused_with_the_current_version(tmp_path):
    p = _plan(tmp_path)
    v = _call("get_plan", p)["version"]
    _call("add_task", p, version="v0.1.0", text="Someone else")
    before = p.read_bytes()
    out = _call("complete_task", p, version="v0.1.0", index=3, base_version=v)
    assert out["error_type"] == "StaleVersion"
    assert out["current_version"] == plan_version(before)
    assert p.read_bytes() == before


def test_set_plan_agent_tool_validates_the_name(tmp_path):
    p = _plan(tmp_path)
    _call("set_plan_agent", p, name="claude-opus-5.5")
    assert "**Agent:** claude-opus-5.5" in p.read_text()
    bad = _call("set_plan_agent", p, name="no spaces please")
    assert "error" in json.dumps(bad).lower()
    assert "**Agent:** claude-opus-5.5" in p.read_text()
