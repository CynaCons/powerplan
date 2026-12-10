"""powerplan web: the PowerPlan editor in the browser, editing plans in place.

    powerplan web [PLAN.md ...] [--port N] [--agent NAME] [--no-browser]

A stdlib HTTP server on 127.0.0.1 serves the ink editor and a small JSON API.
Every write goes through powerplan's own mutations (``editing.apply_edit_ops``
inside ``mutate_and_save``), under the cross-process lock and with the
version the page last saw, so an agent writing the same file through the MCP
server is never overwritten: the page gets 409 and merges.

Safety:
- binds 127.0.0.1 on a random free port unless --port is given;
- the Host header must name that address (DNS rebinding);
- every API call carries the per-run token from the page (X-PowerPlan-Token);
- writes must be application/json and, when the browser sends Origin, come
  from the page's own origin;
- only existing Markdown files are opened.

Agents open a plan in the running editor with the MCP tool ``open_plan``,
which finds the server through ``~/.powerplan/web.json`` (or starts one).
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from . import __version__
from . import editing as ed
from . import mutations as mut
from .plan_parser import parse_plan, plan_version
from .plan_writer import write_plan

STATIC = Path(__file__).resolve().parent / "web"
MAX_BODY = 1_000_000
MAX_RECENT = 30
MAX_TABS = 20


# ---------------------------------------------------------------------------
# State on disk: ~/.powerplan (or $POWERPLAN_HOME)
# ---------------------------------------------------------------------------


def home_dir() -> Path:
    d = Path(os.environ.get("POWERPLAN_HOME") or (Path.home() / ".powerplan"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1), "utf-8")
    os.replace(tmp, path)


def tab_id(path: Path) -> str:
    return hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:10]


def check_plan_path(raw: str) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("path is required")
    p = Path(raw.strip()).expanduser()
    if not p.is_absolute():
        p = Path.cwd() / p
    p = p.resolve()
    if p.suffix.lower() not in (".md", ".markdown"):
        raise ValueError(f"not a Markdown file: {p}")
    if not p.is_file():
        raise ValueError(f"no such file: {p}")
    return p


def tidy_info(data: bytes) -> Dict[str, Any]:
    """How many lines powerplan's first write would change besides the edit."""
    text = data.decode("utf-8")
    if text.startswith("﻿"):
        text = text[1:]
    plan = parse_plan(text)
    mut.normalize_plan(plan)
    out = write_plan(plan)
    if out == text:
        return {"needed": False, "lines": 0}
    a, b = text.splitlines(), out.splitlines()
    n = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            n += max(i2 - i1, j2 - j1)
    return {"needed": True, "lines": max(n, 1)}


# ---------------------------------------------------------------------------
# The app: open tabs, recent plans, reads and writes
# ---------------------------------------------------------------------------


class PlanWeb:
    def __init__(self, *, token: Optional[str] = None):
        self.token = token or secrets.token_urlsafe(24)
        self.lock = threading.RLock()
        self.tabs: List[Dict[str, Any]] = []
        self.active: Optional[str] = None
        self.port = 0
        self._vcache: Dict[str, tuple] = {}

    # -- tabs and recent ---------------------------------------------------

    def _recent_path(self) -> Path:
        return home_dir() / "recent.json"

    def recent(self) -> List[dict]:
        items = _read_json(self._recent_path(), [])
        return [r for r in items if isinstance(r, dict) and r.get("path")][:MAX_RECENT]

    def _remember(self, path: Path, agent: Optional[str]) -> None:
        items = [r for r in self.recent() if r.get("path") != str(path)]
        items.insert(0, {"path": str(path), "opened_at": time.time(), "opened_by": agent or None})
        _write_json(self._recent_path(), items[:MAX_RECENT])

    def open(self, raw_path: str, agent: Optional[str] = None, focus: bool = True) -> dict:
        path = check_plan_path(raw_path)
        agent = mut.check_agent_name(agent) if agent else None
        with self.lock:
            tid = tab_id(path)
            tab = next((t for t in self.tabs if t["id"] == tid), None)
            if tab is None:
                if len(self.tabs) >= MAX_TABS:
                    self.tabs.pop(0)
                tab = {"id": tid, "path": str(path), "opened_by": agent, "opened_at": time.time()}
                self.tabs.append(tab)
            elif agent:
                tab["opened_by"] = agent
                tab["opened_at"] = time.time()
            if focus or self.active is None:
                self.active = tid
            self._remember(path, agent)
            return dict(tab)

    def close(self, tid: str) -> None:
        with self.lock:
            self.tabs = [t for t in self.tabs if t["id"] != tid]
            if self.active == tid:
                self.active = self.tabs[-1]["id"] if self.tabs else None

    def _tab(self, tid: str) -> dict:
        with self.lock:
            for t in self.tabs:
                if t["id"] == tid:
                    return t
        raise KeyError(tid)

    def version_of(self, path: Path) -> Optional[str]:
        try:
            st = path.stat()
        except OSError:
            return None
        key = (st.st_mtime_ns, st.st_size)
        hit = self._vcache.get(str(path))
        if hit and hit[0] == key:
            return hit[1]
        v = plan_version(path.read_bytes())
        self._vcache[str(path)] = (key, v)
        return v

    def _summary(self, path: Path) -> dict:
        """Name, progress and current iteration for tabs and the picker."""
        out: Dict[str, Any] = {"path": str(path), "name": path.name, "exists": path.is_file()}
        if not out["exists"]:
            return out
        try:
            data = path.read_bytes()
            plan = parse_plan(data.decode("utf-8").lstrip("﻿"), path=path)
            its = plan.all_iterations()
            total = sum(i.total_count for i in its)
            done = sum(i.done_count for i in its)
            cur = plan.current_iteration()
            out.update(
                title=plan.title,
                agent=plan.agent,
                pct=round(100 * done / total) if total else 0,
                current=(f"{cur.version} {cur.title}" if cur else None),
                plan=bool(its),
                version=plan_version(data),
            )
        except Exception as exc:  # a broken file still shows up, read-only
            out.update(error=str(exc), plan=False)
        return out

    def state(self) -> dict:
        with self.lock:
            tabs = [dict(t, **self._summary(Path(t["path"]))) for t in self.tabs]
            open_paths = {t["path"] for t in self.tabs}
            recent = []
            for r in self.recent():
                if len(recent) >= 12:
                    break
                p = Path(r["path"])
                s = self._summary(p) if p.is_file() else {"path": str(p), "name": p.name, "exists": False}
                recent.append(dict(r, **s, open=str(p) in open_paths))
            return {"tabs": tabs, "active": self.active, "recent": recent, "version": __version__}

    def plan(self, tid: str) -> dict:
        tab = self._tab(tid)
        path = Path(tab["path"])
        data = path.read_bytes()
        text = data.decode("utf-8").lstrip("﻿")
        plan = parse_plan(text, path=path)
        plan.version = plan_version(data)
        model = ed.plan_model(plan)
        tidy = tidy_info(data) if model["editable"] else {"needed": False, "lines": 0}
        with self.lock:
            self.active = tid
        return {"id": tid, "path": str(path), "name": path.name, "model": model, "tidy": tidy}

    def edit(self, tid: str, base_version: Optional[str], ops: list, tidy: bool) -> dict:
        tab = self._tab(tid)
        path = Path(tab["path"])
        if not isinstance(ops, list):
            raise ValueError("ops must be a list")
        if not ops and not tidy:
            raise ValueError("nothing to do")
        if not tidy:
            info = tidy_info(path.read_bytes())
            if info["needed"]:
                raise NeedsTidy(info["lines"])

        def mutator(plan):
            if not plan.all_iterations():
                raise ValueError("this file has no vX.Y.Z iterations: it opens read-only")
            return ed.apply_edit_ops(plan, ops) if ops else []

        plan = mut.mutate_and_save(path, mutator, base_version=base_version or None)
        return {"version": plan.version, "model": ed.plan_model(plan)}


class NeedsTidy(Exception):
    def __init__(self, lines: int):
        super().__init__(f"first write would tidy {lines} line(s)")
        self.lines = lines


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
_CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'")


def make_handler(app: PlanWeb):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"powerplan-web/{__version__}"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quiet by default
            if os.environ.get("POWERPLAN_WEB_LOG"):
                sys.stderr.write("powerplan web: " + fmt % args + "\n")

        # -- helpers ---------------------------------------------------------

        def _send(self, status: int, body: bytes, ctype: str, extra: Optional[dict] = None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", _CSP)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, obj: Any):
            self._send(status, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            port = self.server.server_address[1]
            return host in {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            if origin is None:
                return True
            port = self.server.server_address[1]
            return origin.lower() in {f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}"}

        def _token_ok(self) -> bool:
            got = self.headers.get("X-PowerPlan-Token") or ""
            return secrets.compare_digest(got, app.token)

        def _body(self) -> dict:
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                raise _Http(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Content-Type must be application/json")
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise _Http(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "request too large")
            raw = self.rfile.read(n) if n else b"{}"
            try:
                obj = json.loads(raw.decode("utf-8"))
            except ValueError:
                raise _Http(HTTPStatus.BAD_REQUEST, "body is not JSON")
            if not isinstance(obj, dict):
                raise _Http(HTTPStatus.BAD_REQUEST, "body must be a JSON object")
            return obj

        # -- routing ---------------------------------------------------------

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def _route(self, method: str):
            try:
                if not self._host_ok():
                    raise _Http(HTTPStatus.FORBIDDEN, "unexpected Host")
                url = urlparse(self.path)
                if not url.path.startswith("/api/"):
                    if method != "GET":
                        raise _Http(HTTPStatus.METHOD_NOT_ALLOWED, "GET only")
                    return self._static(url.path)
                if not self._token_ok():
                    raise _Http(HTTPStatus.FORBIDDEN, "missing or wrong token")
                if method == "POST" and not self._origin_ok():
                    raise _Http(HTTPStatus.FORBIDDEN, "cross-origin write refused")
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                self._api(method, url.path[5:], q)
            except _Http as e:
                self._json(e.status, {"error": e.message})
            except BrokenPipeError:
                pass
            except Exception as e:  # pragma: no cover - last resort
                self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(e).__name__}: {e}"})

        def _static(self, path: str):
            name = {"/": "index.html", "/index.html": "index.html"}.get(path, path.lstrip("/"))
            if name not in ("index.html", "editor.js", "editor.css", "app.js", "favicon.svg"):
                raise _Http(HTTPStatus.NOT_FOUND, "not found")
            f = STATIC / name
            body = f.read_bytes()
            if name == "index.html":
                body = body.replace(b"__POWERPLAN_TOKEN__", app.token.encode("ascii"))
                body = body.replace(b"__POWERPLAN_VERSION__", __version__.encode("ascii"))
            self._send(HTTPStatus.OK, body, _TYPES[f.suffix])

        def _api(self, method: str, name: str, q: dict):
            if method == "GET" and name == "ping":
                return self._json(200, {"ok": True, "version": __version__, "pid": os.getpid()})
            if method == "GET" and name == "state":
                return self._json(200, app.state())
            if method == "GET" and name == "plan":
                try:
                    return self._json(200, app.plan(q.get("id", "")))
                except KeyError:
                    raise _Http(HTTPStatus.NOT_FOUND, "no such tab")
            if method == "GET" and name == "version":
                try:
                    tab = app._tab(q.get("id", ""))
                except KeyError:
                    raise _Http(HTTPStatus.NOT_FOUND, "no such tab")
                return self._json(200, {"version": app.version_of(Path(tab["path"]))})
            if method != "POST":
                raise _Http(HTTPStatus.NOT_FOUND, "not found")
            body = self._body()
            if name == "open":
                try:
                    tab = app.open(str(body.get("path") or ""), body.get("agent"), focus=body.get("focus", True))
                except ValueError as e:
                    raise _Http(HTTPStatus.BAD_REQUEST, str(e))
                return self._json(200, {"tab": tab})
            if name == "close":
                app.close(str(body.get("id") or ""))
                return self._json(200, {"ok": True})
            if name == "edit":
                try:
                    out = app.edit(str(body.get("id") or ""), body.get("base_version"),
                                   body.get("ops") or [], bool(body.get("tidy")))
                except KeyError:
                    raise _Http(HTTPStatus.NOT_FOUND, "no such tab")
                except NeedsTidy as e:
                    return self._json(HTTPStatus.PRECONDITION_REQUIRED, {"error": str(e), "tidy_lines": e.lines})
                except mut.StaleVersionError as e:
                    cur = app.plan(str(body.get("id")))
                    return self._json(HTTPStatus.CONFLICT, {"error": "the plan changed on disk",
                                                            "version": e.current_version, "model": cur["model"]})
                except (ValueError, FileNotFoundError, TimeoutError) as e:
                    raise _Http(HTTPStatus.BAD_REQUEST, str(e))
                return self._json(200, out)
            raise _Http(HTTPStatus.NOT_FOUND, "not found")

    return Handler


class _Http(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = int(status)
        self.message = message


def serve(app: PlanWeb, port: int = 0, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("powerplan web only listens on this machine (127.0.0.1)")
    httpd = ThreadingHTTPServer((host, port), make_handler(app))
    httpd.daemon_threads = True
    app.port = httpd.server_address[1]
    return httpd


def _registry() -> Path:
    return home_dir() / "web.json"


def _register(app: PlanWeb) -> None:
    _write_json(_registry(), {"pid": os.getpid(), "port": app.port, "token": app.token,
                              "url": f"http://127.0.0.1:{app.port}/", "started": time.time()})
    try:
        os.chmod(_registry(), 0o600)
    except OSError:
        pass


def _unregister(app: PlanWeb) -> None:
    reg = _read_json(_registry(), {})
    if reg.get("pid") == os.getpid():
        try:
            _registry().unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Client side, for the MCP open_plan tool
# ---------------------------------------------------------------------------


def _call(reg: dict, method: str, name: str, body: Optional[dict] = None, timeout: float = 2.0) -> dict:
    url = f"http://127.0.0.1:{int(reg['port'])}/api/{name}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "X-PowerPlan-Token": str(reg.get("token") or ""), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def running() -> Optional[dict]:
    reg = _read_json(_registry(), None)
    if not isinstance(reg, dict) or not reg.get("port"):
        return None
    try:
        _call(reg, "GET", "ping", timeout=1.0)
        return reg
    except (OSError, ValueError, urllib.error.URLError):
        return None


def open_plan(path: str, agent: Optional[str] = None, *, start: bool = True, browser: bool = True) -> dict:
    """Open ``path`` as a tab in the running editor, starting one if needed."""
    p = check_plan_path(path)
    agent = mut.check_agent_name(agent) if agent else None
    reg = running()
    started = False
    if reg is None:
        if not start:
            raise RuntimeError("powerplan web is not running")
        cmd = [sys.executable, "-m", "powerplan", "web", str(p)]
        if agent:
            cmd += ["--agent", agent]
        if not browser:
            cmd.append("--no-browser")
        kw: Dict[str, Any] = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                              "stderr": subprocess.DEVNULL, "close_fds": True}
        if os.name == "nt":
            kw["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True
        subprocess.Popen(cmd, **kw)
        deadline = time.time() + 8
        while time.time() < deadline and reg is None:
            time.sleep(0.15)
            reg = running()
        if reg is None:
            raise RuntimeError("powerplan web did not start within 8 s")
        started = True
    else:
        _call(reg, "POST", "open", {"path": str(p), "agent": agent, "focus": True})
    return {"url": reg["url"], "path": str(p), "agent": agent, "started": started}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="powerplan web", description="Edit PowerPlan plans in the browser.")
    ap.add_argument("plans", nargs="*", help="plan files to open (default: the nearest PLAN.md)")
    ap.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: a free one)")
    ap.add_argument("--agent", help="open the plans on behalf of this agent")
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    args = ap.parse_args(argv)

    existing = running()
    if existing and not args.port:
        for p in args.plans:
            _call(existing, "POST", "open", {"path": p, "agent": args.agent})
        print(f"powerplan web is already running: {existing['url']}")
        if not args.no_browser:
            webbrowser.open(existing["url"])
        return 0

    app = PlanWeb()
    plans = list(args.plans)
    if not plans:
        from .discovery import resolve_plan_path

        try:
            plans = [str(resolve_plan_path(None))]
        except FileNotFoundError:
            plans = []
    for p in plans:
        try:
            app.open(p, args.agent)
        except ValueError as e:
            print(f"powerplan web: {e}", file=sys.stderr)
    httpd = serve(app, args.port)
    _register(app)
    url = f"http://127.0.0.1:{app.port}/"
    print(f"powerplan web {__version__}: {url}  (Ctrl+C to stop)", flush=True)
    if not args.no_browser:
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        _unregister(app)
        httpd.server_close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
