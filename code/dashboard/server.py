# code/dashboard/server.py
"""Realtime Mission-Control dashboard for the KSP Aircraft Design agent.

Becomes the primary way to run the agent: type a prompt, watch each DAG node
light up, stream the logs, and graph the live kRPC telemetry — all in the
browser. Purely additive — it spawns `flow.py` as a subprocess and *reads* the
state the engine already persists:

  - node status : state/sessions/<sid>/nodes/n_NNN.json   (via persistence)
  - DAG shape   : state/sessions/<sid>/graph.json         (via persistence)
  - logs        : flow.py stdout (we pump the subprocess pipe)
  - telemetry   : state/telemetry/live.jsonl              (ksp_runtime tap)

flow.py / recovery.py / sandbox.py / persistence.py are untouched.

Run it:  cd code && uv run python -m dashboard.server   →  http://localhost:8200
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

CODE_DIR = Path(__file__).resolve().parent.parent          # .../code
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))                       # import the agent's modules

import ksp_runtime          # noqa: E402  (TELEMETRY_LIVE path)
import persistence          # noqa: E402  (SessionStore, list_sessions)

STATIC_DIR = Path(__file__).resolve().parent / "static"
GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://127.0.0.1:8108")
PORT = int(os.environ.get("DASHBOARD_PORT", "8200"))
SID_RE = re.compile(r"session\s+(s8-[0-9a-f]+)")
RULE_CHAR = "═"

# Real Part 1–5 queries, surfaced as one-click chips in the chat box.
EXAMPLES = [
    {"label": "hello", "query": "hello", "part": "warm-up"},
    {"label": "Shannon bio", "part": "Part 1 · research",
     "query": "Summarize Claude Shannon's life and three key contributions to information theory"},
    {"label": "City populations", "part": "Part 1 · parallel fan-out",
     "query": "Find the populations of London, Paris, and Berlin and tell me which is largest"},
    {"label": "Compare engines", "part": "Part 2 · fan-out",
     "query": "Compare the Juno, Wheesley, and Panther jet engines and tell me which to use"},
    {"label": "Design & fly a plane", "part": "Part 3 · build → fly → verify",
     "query": "Design a plane that flies faster than 300 m/s and verify it in flight"},
    {"label": "Stall + takeoff", "part": "Part 4 · compute",
     "query": "Compute the stall speed and minimum takeoff run for an 8000 kg aircraft with 12 m^2 wing area"},
]

app = FastAPI(title="KSP Agent Dashboard")


class RunHandle:
    """One agent run: its subprocess, captured stdout, parsed session id and
    final answer. A daemon thread pumps the subprocess pipe into `logs`."""

    def __init__(self, query: str):
        self.query = query
        self.sid: str | None = None
        self.logs: list[str] = []
        self.proc: subprocess.Popen | None = None
        self.done = False
        self.exit_code: int | None = None
        self.final: str | None = None
        self._final_lines: list[str] = []
        self._in_final = False


RUNS: dict[str, RunHandle] = {}            # keyed by session id once known


def _pump(handle: RunHandle) -> None:
    """Drain the subprocess stdout line-by-line: collect logs, learn the sid
    from flow.py's `session s8-…` banner, and capture the FINAL answer block
    (everything between `FINAL:` and the closing `═` rule)."""
    proc = handle.proc
    assert proc is not None and proc.stdout is not None
    for raw in proc.stdout:
        line = raw.rstrip("\n")
        handle.logs.append(line)
        if handle.sid is None:
            m = SID_RE.search(line)
            if m:
                handle.sid = m.group(1)
                RUNS[handle.sid] = handle
        if line.startswith("FINAL:"):
            handle._in_final = True
            handle._final_lines = [line[len("FINAL:"):].strip()]
        elif handle._in_final:
            if line and set(line) == {RULE_CHAR}:        # closing rule
                handle._in_final = False
            else:
                handle._final_lines.append(line)
    proc.wait()
    handle.exit_code = proc.returncode
    handle.final = "\n".join(handle._final_lines).strip() or None
    handle.done = True


def _node_snapshot(store: persistence.SessionStore) -> list[dict]:
    """Current status of every node, ordered by the DAG. Nodes present in the
    graph but without a state file yet show as `pending`."""
    try:
        graph = store.read_graph()
    except Exception:
        graph = None
    states = {s.node_id: s for s in store.read_all_nodes()}
    order = list(graph.nodes()) if graph is not None else list(states)
    out: list[dict] = []
    for nid in order:
        s = states.get(nid)
        if s is None:
            skill = graph.nodes[nid].get("skill", "?") if graph is not None else "?"
            out.append({"id": nid, "skill": skill, "status": "pending",
                        "elapsed": None, "detail": ""})
            continue
        elapsed = None
        if s.started_at:
            end = s.completed_at or time.time()
            elapsed = round(end - s.started_at, 1)
        detail = ""
        if s.result and s.result.error:
            detail = (s.result.error or "")[:200]
        out.append({"id": s.node_id, "skill": s.skill, "status": s.status,
                    "elapsed": elapsed, "detail": detail})
    return out


def _sse(event: str, data: str) -> str:
    """Format one Server-Sent Event. Multi-line data is split across `data:`
    lines per the SSE spec."""
    body = "".join(f"data: {ln}\n" for ln in data.split("\n"))
    return f"event: {event}\n{body}\n"


async def _event_stream(sid: str, request: Request):
    store = persistence.SessionStore(sid)
    tele_path = ksp_runtime.TELEMETRY_LIVE
    sent_logs = 0
    # Skip telemetry left over from a prior flight: only rows appended during
    # THIS run should stream. A new flight truncates the file (len drops below
    # this cursor), which the loop detects as a reset and starts from 0.
    try:
        sent_tele = len(tele_path.read_text().splitlines())
    except OSError:
        sent_tele = 0
    last_nodes = None
    while True:
        if await request.is_disconnected():
            break
        handle = RUNS.get(sid)

        # logs (new lines since last tick)
        if handle:
            while sent_logs < len(handle.logs):
                yield _sse("log", handle.logs[sent_logs])
                sent_logs += 1

        # node status snapshot (only when it changed)
        nodes = _node_snapshot(store)
        nodes_json = json.dumps(nodes)
        if nodes_json != last_nodes:
            last_nodes = nodes_json
            yield _sse("nodes", nodes_json)

        # telemetry rows; a shrinking file means a new flight reset it
        try:
            tele_lines = tele_path.read_text().splitlines()
        except OSError:
            tele_lines = []
        if len(tele_lines) < sent_tele:
            sent_tele = 0
            yield _sse("telemetry_reset", "{}")
        while sent_tele < len(tele_lines):
            row = tele_lines[sent_tele]
            sent_tele += 1
            if row.strip():
                yield _sse("telemetry", row)

        if handle and handle.done:
            yield _sse("final", json.dumps({"answer": handle.final or "",
                                            "exit_code": handle.exit_code}))
            break
        await asyncio.sleep(0.4)


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/examples")
async def examples():
    return {"examples": EXAMPLES}


@app.get("/api/sessions")
async def sessions():
    return {"sessions": list(reversed(persistence.list_sessions()))}


@app.get("/api/health")
async def health():
    ok = False
    try:
        async with httpx.AsyncClient(timeout=2.0) as c:
            r = await c.get(f"{GATEWAY_URL}/v1/routers")
            ok = r.status_code < 500
    except Exception:
        ok = False
    return {"gateway": ok, "gateway_url": GATEWAY_URL}


@app.post("/api/run")
async def run(request: Request):
    body = await request.json()
    query = (body.get("query") or "").strip()
    if not query:
        return JSONResponse({"error": "empty query"}, status_code=400)

    handle = RunHandle(query)
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    handle.proc = subprocess.Popen(
        [sys.executable, "-u", "flow.py", query],
        cwd=str(CODE_DIR), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    )
    threading.Thread(target=_pump, args=(handle,), daemon=True).start()

    # flow.py prints `session s8-…` before any LLM call, so this resolves fast.
    for _ in range(200):                   # up to ~20s
        if handle.sid:
            return {"sid": handle.sid}
        if handle.done:                    # crashed before printing a banner
            break
        await asyncio.sleep(0.1)
    tail = "\n".join(handle.logs[-12:])
    return JSONResponse(
        {"error": "agent never reported a session id (did flow.py crash on "
                  "startup? is the gateway up on :8108?)", "log_tail": tail},
        status_code=502,
    )


@app.get("/api/stream/{sid}")
async def stream(sid: str, request: Request):
    return StreamingResponse(
        _event_stream(sid, request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                 "X-Accel-Buffering": "no"},
    )


# Mounted last so it doesn't shadow the /api routes.
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def main() -> None:
    import uvicorn
    print(f"KSP Agent Dashboard → http://localhost:{PORT}  (gateway: {GATEWAY_URL})")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
