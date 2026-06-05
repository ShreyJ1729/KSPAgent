# EAGV3 Session 8 — Student Scaffolding

Multi-agent growing-graph orchestrator built on the Session 7 cognitive
architecture. The graph itself is the agent loop: each node is a typed
skill (Planner, Researcher, Distiller, Critic, Formatter, …), edges
carry the predecessor's `AgentResult`, and the runtime executes ready
nodes in parallel via `asyncio.gather`.

Your assignment is to ship one missing skill (the **Coder**) so the
agent can write code, run it in a subprocess sandbox, and feed the
result back through the graph. Full spec in [ASSIGNMENT.md](ASSIGNMENT.md).

---

## Session 8 build — KSP Aircraft Design & Flight-Test Agent

This build extends the scaffolding into a DAG agent that **designs a KSP
aircraft, flies it in the live game via kRPC, and gates the result with a
tool-grounded Critic that re-plans on failure.** The new "trust-and-verify"
diamond is upgraded from arithmetic to a real flight: the Coder builds a
craft, a new **`flight_tester`** skill flies it through a new
**`run_flight_test`** MCP tool, and the Critic verifies the telemetry with a
**`check_threshold`** tool.

### What changed (reportability)

The orchestration engine was **not** modified. New capability is expressed as
config + prompts + a new tool/skill, exactly as the assignment requires:

| Touched | What |
|---|---|
| `code/agent_config.yaml` | add `flight_tester` skill; give `critic` `tools_allowed: [check_threshold]`; fill `coder` description |
| `code/prompts/` | real `coder.md` (compute **or** copy-craft); new `flight_tester.md`; KSP flows + skill in `planner.md`; tool-grounded `critic.md` |
| `code/mcp_server.py` + `code/skills.py` | register `run_flight_test` + `check_threshold` MCP tools (+ catalog) |
| `code/ksp_paths.py`, `code/ksp_runtime.py`, `code/ksp_templates/*.craft`, `code/tests/*` | new KSP runtime (simulate table, craft poll, live flight), 3 live-validated Aeris-3A engine variants, tests |
| `gateway/agent_routing.yaml` | pin `flight_tester → github`, `critic → groq` (the documented `agent: provider` extension point — no gateway code change) |
| **Unchanged (byte-identical)** | `flow.py`, `recovery.py`, `persistence.py`, `sandbox.py`, and every S7 carryover module. `tests/test_recovery.py` stays green (22). Full suite: **28 passed**. |

### Results (verified end-to-end against this code)

Sessions live in `code/state/sessions/<sid>/`; walk any with `replay.py <sid>`.

**Part 1 — base queries**
- `hello` (`s8-6b941d7f`): `planner → formatter`.
- **A — Shannon** (web fetch): `planner → researcher → distiller → formatter` →
  *born April 30 1916, died February 24 2001; bit/entropy, channel entropy,
  Shannon–Hartley.* (Route correctly to a `researcher` requires a clean memory —
  see "Operational notes".)
- **I — populations** (`s8-ae0843d7`): `planner → 3× researcher (parallel) → formatter`
  → London ~9M, Paris ~2M, Berlin ~3.9M; *Berlin & Paris closest.*
- **J — graceful failure** (`s8-da1679f7`): `planner → coder → sandbox_executor → formatter`
  → *"unable to read … [Errno 2] No such file or directory."*
- **K — resumable** (`s8-6d3bafc3`): `SIGKILL -9` mid-parallel-layer (3 researchers
  `running`), then `flow.py --resume s8-6d3bafc3` continued from the persisted
  `graph.json` — re-ran only the interrupted researchers + formatter (the
  `planner` stayed `complete`, not re-run) → *Kinshasa largest (~18.5–21.8M).*

**Part 2 — parallel fan-out** (`s8-59266a06`)
Query: *"Compare the Juno, Wheesley, and Panther engines … which to use."*
`planner → 3× coder (concurrent) → formatter`. Node timings overlap:
**wall-clock 12.1 s vs sum-of-durations 24.7 s → 2.05× (max, not sum).**

**Part 3 — Critic pass / fail / recovery**
- **Live pass** (`s8-c8887a2a`): `coder(wheesley) → flight_tester (74 s real KSP flight) → critic → formatter`.
  Real telemetry **328.5 m/s @ 721.8 m**; critic `check_threshold(328.5, ">=", 300) → pass`.
  The formatter quotes the **executed** number (the KSP chain wires `formatter ← flight_tester`).
- **Fail → recover → pass** (`s8-c6803dc5`, deterministic SIMULATE): clean 2-round trace —
  `coder(wheesley) → flight_tester 235 → critic FAIL (235<300) → ↪ recovery →
  coder(whiplash) → flight_tester 360 → critic PASS (360≥300) → formatter`.

**Part 4 — Coder computation** (`s8-7055e1a3`)
`planner → coder → sandbox_executor → formatter`. The sandbox **really executed**
(node `n:4`, `exit_code 0`): `Stall Speed: 94.33 m/s`, `Minimum Takeoff Run: 1112.24 m`
for the 8000 kg / 12 m² airframe (high wing loading → high stall speed; physically
correct). *Caveat: for a bare compute query the base engine runs `sandbox_executor`
as a parallel verification leaf, so the **executed** numbers live in the sandbox node
while the formatter renders its own reading — the executed result is authoritative.*

**Part 5 — new skill + tool, live demo**
New `flight_tester` skill + `run_flight_test` (live kRPC flight or `SIMULATE`
fallback) + `check_threshold` (grounded numeric verdict). The live build→fly→verify
loop above (`s8-c8887a2a`) is the demo; the Executor was not modified.

### Operational notes

- **kRPC**: KSP 1.12.5 under CrossOver; the kRPC server must be started in-game
  (Space Center) on `127.0.0.1:50000`. `run_flight_test` polls for the craft
  file (≤30 s) before launching, so the Coder's craft-copy and the flight test
  race safely.
- **Deterministic SIMULATE**: the MCP SDK scrubs the subprocess env, so `SIMULATE=1`
  doesn't reach the live tool. Touch **`code/.ksp_simulate`** (its numeric contents
  pace simulated flights, e.g. `printf 12 > code/.ksp_simulate`) to force the
  deterministic fail→recover→pass without the game. Remove it for live flights.
- **Free-tier rate limits**: instant simulated flights fire the whole DAG back-to-back;
  on free-tier keys this can trip provider cooldowns during the recovery loop. Mitigated
  by splitting `flight_tester`/`critic` across providers, pacing, and
  `LLM_ORDER=groq,github,gemini` in `gateway/.env` (restrict the failover ladder to
  providers that actually have keys). Live flights space requests out naturally and
  don't hit this.

---

## Layout

```
S8SharedCode/
├── README.md          ← you are here
├── ASSIGNMENT.md      ← what you implement, how it gets graded
├── .env.example       ← copy to .env, fill in keys you have
├── .gitignore
│
├── code/              ← the agent. Run from here.
│   ├── flow.py        ← orchestrator (Graph + Executor + CLI). Read this first.
│   ├── skills.py      ← skill registry, prompt rendering, run_skill
│   ├── recovery.py    ← failure classification + critic-fail splice
│   ├── persistence.py ← session writes (graph.json + per-node JSON)
│   ├── mcp_runner.py  ← multi-turn tool-use loop wrapper
│   ├── sandbox.py     ← subprocess Python runner (usability boundary; NOT security)
│   ├── replay.py      ← stdin-driven trace viewer
│   ├── schemas.py     ← AgentResult, NodeSpec, NodeState, MemoryItem, …
│   ├── agent_config.yaml  ← skills catalogue (this is where you confirm Coder wiring)
│   ├── prompts/       ← one .md per skill. You edit coder.md.
│   ├── tests/         ← starts with test_recovery.py; you add yours.
│   ├── mcp_server.py  ← MCP tools: web_search, fetch_url, search_knowledge, …
│   ├── memory.py / vector_index.py / artifacts.py  ← S7 carryover (don't touch)
│   ├── perception.py / decision.py / action.py     ← S7 carryover (don't touch)
│   └── sandbox/papers/  ← five arxiv abstracts for indexed-corpus queries
│
└── gateway/           ← LLM Gateway V8 (FastAPI). Runs on :8108.
    ├── main.py
    ├── client.py      ← the SDK code/gateway.py imports from
    ├── providers.py / router.py / embedders.py / db.py / cache.py
    ├── agent_routing.yaml  ← agent → preferred provider mapping
    ├── pyproject.toml
    └── run.sh
```

---

## Quickstart

You need: Python 3.11+, [uv](https://docs.astral.sh/uv/), Ollama
(`brew install ollama` then `ollama pull nomic-embed-text`), and at least
one provider API key from `.env.example`.

```bash
# 1. Secrets
cp .env.example .env
$EDITOR .env                  # add the keys you have

# 2. Install
cd gateway && uv sync && cd ..
cd code    && uv sync && cd ..

# 3. Start the gateway (one terminal)
cd gateway && uv run main.py
# (or: ./run.sh)
# It boots on http://localhost:8108; /v1/routers should answer.

# 4. Run the agent from the dashboard (another terminal)  ← primary entrypoint
cd code
uv run python -m dashboard.server      # or: ./dashboard/run.sh
# open http://localhost:8200
```

A successful first run prints two node lines (planner, formatter) and a
greeting. Sessions land in `code/state/sessions/<sid>/`. Walk one with
`uv run python replay.py <sid>`. The plain CLI still works too:
`uv run python flow.py "hello"`.

---

## Run it from the dashboard

`code/dashboard/` is a realtime **Mission-Control** web UI — the primary way to
run the agent. Start the gateway (step 3), then
`cd code && uv run python -m dashboard.server` and open
**http://localhost:8200**. Type a prompt (or click an example chip) and watch a
run unfold live:

- **Agents · DAG** — every node, colored by status (pending ○ / running ⟳ /
  complete ✓ / failed ✗), with elapsed time. Parallel siblings (e.g. three
  researchers, or a recovery re-plan) light up together.
- **kRPC Telemetry** — live speed and altitude graphs of the actual flight. For
  a `Design a plane …` query you watch the curve climb past 300 m/s; on a
  fail→recover the graph resets and the second (whiplash) flight overshoots it.
- **Logs** — the streamed `flow.py` stdout.
- **Chat** — example prompts for Parts 1–5 + the final answer.

How it stays out of the engine's way (the reportability rule holds): the
dashboard **spawns `flow.py` and only reads** the state the engine already
persists — `state/sessions/<sid>/{graph.json,nodes/*.json}` for node status
(via `persistence.SessionStore`) and the subprocess stdout for logs. The only
new data path is the kRPC telemetry tap in `ksp_runtime.py`, which appends each
flight sample to `state/telemetry/live.jsonl` for the graph to tail. The
orchestration engine (`flow.py`, `recovery.py`, `sandbox.py`, `persistence.py`)
is **byte-identical**. Transport is Server-Sent Events; charts are Chart.js via
CDN (no build step). Set `SIMULATE` (touch `code/.ksp_simulate`) to drive the
telemetry graph and the fail→recover→pass demo without the live game.

---

## How to think about the architecture

The Planner reads the user query and emits a small DAG of skill nodes
to run. Each ready node fires through the gateway in parallel with its
ready siblings. When a skill's yaml entry has `internal_successors`,
the orchestrator appends those automatically — that's how **Coder →
SandboxExecutor** chains without the Planner having to ask for it.

Critic nodes get auto-inserted on edges out of skills tagged
`critic: true` in `agent_config.yaml` (currently Distiller). A
verdict=fail from a Critic splices a recovery Planner into the graph,
capped at one re-plan per branch.

Failure handling is in `recovery.py`. Transient gateway errors don't
re-plan (the gateway already retries); validation errors don't re-plan
(it's a prompt bug); upstream-failures do. `tests/test_recovery.py`
pins the classifier against the actual gateway error strings.

Read `flow.py`'s 300 lines top-to-bottom before you write a single
line of your Coder prompt. The orchestrator is small enough to fit in
your head.

---

## When things go wrong

| symptom | first place to look |
|---|---|
| `[gateway] launching … failed to start within 45s` | `cd gateway && uv run main.py` in another terminal; read its stderr. Probably a missing API key or port :8108 already taken. |
| `httpx.HTTPStatusError: '503 Service Unavailable'` | All worker providers in cooldown / unconfigured. Add another key to `.env` or wait a minute. |
| coder ran but `sandbox_executor` reports `no code in upstream coder output` | Your prompt isn't emitting the JSON shape the orchestrator expects. See ASSIGNMENT.md §"Output contract". |
| The final answer is short / wrong | Run `replay.py <sid>` and inspect what each node actually saw (the `prompt_sent` field captures the exact bytes sent to the gateway). |

---

## What NOT to touch

- `agent7_s7_carryover.py` (if present) — the Session 7 single-loop agent kept for reference. Out of scope.
- `perception.py`, `decision.py`, `action.py`, `memory.py`,
  `vector_index.py`, `artifacts.py`, `mcp_server.py` — carry over
  byte-identical from Session 7. The tool-blindness contract on
  Perception depends on these staying as-is.
- `gateway/` — treat as a service you call. If you find a real bug,
  open an issue; do not patch it inside your assignment.

---

## Provenance and version

This package is the Session 8 build that passes the round-3 review.
22 unit tests cover the failure-recovery + critic-splice mechanics.
Five validation queries (hello, S7 carryover Shannon, parallel fan-out
populations, graceful-fail nonexistent path, SIGKILL+resume) have been
verified end-to-end on the same code you have here.

If your `uv run python flow.py "hello"` produces a final answer, the
build runs cleanly on your machine. The next step is ASSIGNMENT.md.
