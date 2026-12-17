"""v0.13.0: powerplan web — the editor's HTTP API, its safety checks and open_plan."""

from __future__ import annotations

import asyncio
import http.client
import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from powerplan import mutations as mut  # noqa: E402
from powerplan import web  # noqa: E402

PLAN = """# Demo plan

**Goal:** Ship it.

## v0.1 — Core

### v0.1.0 — [SAFE-01] First (ACTIVE)
**Goal:** Boot.
- [x] Scaffold [agent: claude]
- [ ] Lock [agent: codex]
  - [x] fcntl
  - [ ] msvcrt
- [ ] Docs

## Backlog
- Someday
"""


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("POWERPLAN_HOME", str(tmp_path / "home"))
    app = web.PlanWeb(token="tok")
    httpd = web.serve(app, 0)
    web._register(app)
    t = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    yield app
    httpd.shutdown()
    httpd.server_close()


def _req(app, method, path, body=None, *, token="tok", host=None, ctype="application/json", origin=None):
    c = http.client.HTTPConnection("127.0.0.1", app.port, timeout=5)
    h = {"Host": host or f"127.0.0.1:{app.port}"}
    if token is not None:
        h["X-PowerPlan-Token"] = token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = ctype
    if origin:
        h["Origin"] = origin
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    raw = r.read()
    c.close()
    try:
        return r.status, json.loads(raw), dict(r.getheaders())
    except ValueError:
        return r.status, raw, dict(r.getheaders())


def _plan(tmp_path, text=PLAN, name="PLAN.md"):
    p = tmp_path / name
    p.write_bytes(text.encode())
    return p


def _open(app, p, agent=None):
    s, b, _ = _req(app, "POST", "/api/open", {"path": str(p), "agent": agent})
    assert s == 200, b
    return b["tab"]["id"]


# -- safety ------------------------------------------------------------------

def test_page_is_served_with_token_and_strict_headers(srv):
    s, body, h = _req(srv, "GET", "/", token=None)
    assert s == 200 and b'content="tok"' in body
    assert "frame-ancestors 'none'" in h["Content-Security-Policy"]
    assert h["X-Content-Type-Options"] == "nosniff"
    for f in ("editor.js", "editor.css", "app.js", "favicon.svg"):
        assert _req(srv, "GET", "/" + f, token=None)[0] == 200
    assert _req(srv, "GET", "/../pyproject.toml", token=None)[0] == 404


def test_foreign_host_is_refused(srv):
    assert _req(srv, "GET", "/", host="evil.example")[0] == 403
    assert _req(srv, "GET", "/api/state", host=f"evil.example:{srv.port}")[0] == 403


def test_api_needs_the_token(srv):
    assert _req(srv, "GET", "/api/state", token=None)[0] == 403
    assert _req(srv, "GET", "/api/state", token="nope")[0] == 403
    assert _req(srv, "GET", "/api/state")[0] == 200


def test_writes_must_be_json_from_our_origin(srv, tmp_path):
    p = _plan(tmp_path)
    assert _req(srv, "POST", "/api/open", {"path": str(p)}, ctype="text/plain")[0] == 415
    assert _req(srv, "POST", "/api/open", {"path": str(p)}, origin="https://evil.example")[0] == 403
    assert _req(srv, "POST", "/api/open", {"path": str(p)}, origin=f"http://127.0.0.1:{srv.port}")[0] == 200


def test_only_existing_markdown_opens(srv, tmp_path):
    (tmp_path / "x.txt").write_text("hi")
    assert _req(srv, "POST", "/api/open", {"path": str(tmp_path / "x.txt")})[0] == 400
    assert _req(srv, "POST", "/api/open", {"path": str(tmp_path / "nope.md")})[0] == 400


def test_only_loopback_binds():
    with pytest.raises(ValueError):
        web.serve(web.PlanWeb(), 0, host="0.0.0.0")


# -- tabs, recent, reads --------------------------------------------------------

def test_open_lists_tabs_and_recent_with_the_agent(srv, tmp_path):
    a = _open(srv, _plan(tmp_path))
    b = _open(srv, _plan(tmp_path, name="pln_two.md"), agent="codex-5.3")
    s, st, _ = _req(srv, "GET", "/api/state")
    assert [t["id"] for t in st["tabs"]] == [a, b]
    assert st["active"] == b
    assert st["tabs"][1]["opened_by"] == "codex-5.3"
    assert st["tabs"][0]["pct"] == 33 and st["tabs"][0]["plan"] is True
    assert [r["name"] for r in st["recent"]][:2] == ["pln_two.md", "PLAN.md"]
    _req(srv, "POST", "/api/close", {"id": b})
    assert [t["id"] for t in _req(srv, "GET", "/api/state")[1]["tabs"]] == [a]
    assert _req(srv, "POST", "/api/open", {"path": str(tmp_path / "PLAN.md"), "agent": "bad name"})[0] == 400


def test_plan_model_and_version(srv, tmp_path):
    p = _plan(tmp_path)
    tid = _open(srv, p)
    s, d, _ = _req(srv, "GET", f"/api/plan?id={tid}")
    it = d["model"]["units"][0]["iterations"][0]
    assert it["wp"] == "SAFE-01" and it["title"] == "First" and it["current"]
    assert [r["depth"] for r in it["rows"]] == [0, 0, 1, 1, 0]
    assert d["tidy"] == {"needed": False, "lines": 0}
    v = _req(srv, "GET", f"/api/version?id={tid}")[1]["version"]
    assert v == d["model"]["version"]


# -- writes --------------------------------------------------------------------

def test_edit_writes_only_the_changed_line(srv, tmp_path):
    p = _plan(tmp_path)
    tid = _open(srv, p)
    v = _req(srv, "GET", f"/api/plan?id={tid}")[1]["model"]["version"]
    s, d, _ = _req(srv, "POST", "/api/edit", {"id": tid, "base_version": v, "ops": [
        {"op": "tick", "version": "v0.1.0", "row": 3, "expect": "msvcrt"}]})
    assert s == 200, d
    assert p.read_text() == PLAN.replace("  - [ ] msvcrt", "  - [x] msvcrt")
    assert d["version"] != v and d["model"]["version"] == d["version"]


def test_stale_write_is_409_and_the_retry_follows_rows_by_text(srv, tmp_path):
    p = _plan(tmp_path)
    tid = _open(srv, p)
    v = _req(srv, "GET", f"/api/plan?id={tid}")[1]["model"]["version"]
    # An agent adds a task at the top of the iteration meanwhile.
    def agent(plan):
        mut.add_task(plan, "v0.1.0", "Agent work", agent="codex")
        it = plan.find_iteration("v0.1.0")
        it.body.insert(it.body.index(it.tasks[0]), it.body.pop(it.body.index(it.tasks[-1])))
        it.tasks.insert(0, it.tasks.pop())
    mut.mutate_and_save(p, agent)
    assert "- [ ] Agent work [agent: codex]\n- [x] Scaffold" in p.read_text()
    op = {"op": "text", "version": "v0.1.0", "row": 4, "text": "Docs and guide", "expect": "Docs"}
    s, d, _ = _req(srv, "POST", "/api/edit", {"id": tid, "base_version": v, "ops": [op]})
    assert s == 409 and d["version"] != v and "model" in d
    s, d, _ = _req(srv, "POST", "/api/edit", {"id": tid, "base_version": d["version"], "ops": [op]})
    assert s == 200, d
    text = p.read_text()
    assert "- [ ] Docs and guide\n" in text and "- [ ] Agent work [agent: codex]" in text


def test_hand_written_plan_asks_before_tidying(srv, tmp_path):
    messy = PLAN.replace("- [ ] Docs\n\n## Backlog", "- [ ] Docs\n## Backlog")
    p = _plan(tmp_path, messy)
    tid = _open(srv, p)
    d = _req(srv, "GET", f"/api/plan?id={tid}")[1]
    assert d["tidy"]["needed"] is True
    v = d["model"]["version"]
    s, b, _ = _req(srv, "POST", "/api/edit", {"id": tid, "base_version": v, "ops": [
        {"op": "tick", "version": "v0.1.0", "row": 0}]})
    assert s == 428 and b["tidy_lines"] >= 1
    assert p.read_text() == messy
    s, b, _ = _req(srv, "POST", "/api/edit", {"id": tid, "base_version": v, "ops": [], "tidy": True})
    assert s == 200
    assert _req(srv, "GET", f"/api/plan?id={tid}")[1]["tidy"]["needed"] is False


def test_outline_without_iterations_is_read_only(srv, tmp_path):
    p = _plan(tmp_path, "# Notes\n\n- [ ] just a list\n", name="notes.md")
    tid = _open(srv, p)
    d = _req(srv, "GET", f"/api/plan?id={tid}")[1]
    assert d["model"]["editable"] is False
    s, b, _ = _req(srv, "POST", "/api/edit", {"id": tid, "ops": [{"op": "plan_title", "text": "X"}]})
    assert s == 400 and "read-only" in b["error"]
    assert p.read_text() == "# Notes\n\n- [ ] just a list\n"


def test_bad_op_writes_nothing(srv, tmp_path):
    p = _plan(tmp_path)
    tid = _open(srv, p)
    s, b, _ = _req(srv, "POST", "/api/edit", {"id": tid, "ops": [
        {"op": "tick", "version": "v0.1.0", "row": 0}, {"op": "text", "version": "v0.1.0", "row": 99, "text": "x"}]})
    assert s == 400 and "ops[1]" in b["error"]
    assert p.read_text() == PLAN


# -- open_plan -------------------------------------------------------------------

def test_open_plan_reaches_the_running_editor(srv, tmp_path):
    p = _plan(tmp_path)
    out = web.open_plan(str(p), "claude-opus-5-5", start=False)
    assert out["started"] is False and out["url"].endswith(f":{srv.port}/")
    st = _req(srv, "GET", "/api/state")[1]
    assert st["tabs"][0]["opened_by"] == "claude-opus-5-5"


def test_open_plan_mcp_tool(srv, tmp_path):
    from powerplan.server import call_tool

    p = _plan(tmp_path)
    out = json.loads(asyncio.run(call_tool("open_plan", {"plan_path": str(p), "agent": "codex-5.3"}))[0].text)
    assert out["success"] and out["started"] is False
    assert _req(srv, "GET", "/api/state")[1]["tabs"][0]["opened_by"] == "codex-5.3"


def test_open_plan_without_editor_and_no_start(tmp_path, monkeypatch):
    monkeypatch.setenv("POWERPLAN_HOME", str(tmp_path / "home"))
    p = _plan(tmp_path)
    with pytest.raises(RuntimeError):
        web.open_plan(str(p), start=False)


def test_tab_pieces_never_shrink_under_their_text():
    # `.pp *` sets min-width: 0, so a tab whose pieces could shrink drew the
    # agent chip and the × over the plan name (0.14.0). Tabs keep their size
    # and the bar scrolls instead.
    import re
    from pathlib import Path
    css = (Path(__file__).parent.parent / "powerplan" / "web" / "editor.css").read_text()
    def rule(sel):
        m = re.search(r"(?m)^" + re.escape(sel) + r" \{([^}]*)\}", css)
        assert m, sel
        return m.group(1)
    assert "overflow-x: auto" in rule(".pp-tabs")
    for sel in (".pp-tab", ".pp-tab__n", ".pp-tab .pp-chipag", ".pp-tab__x"):
        assert "flex: none" in rule(sel), sel
    assert "text-overflow: ellipsis" in rule(".pp-tab__n")
    assert "text-overflow: ellipsis" in rule(".pp-tab .pp-chipag")
