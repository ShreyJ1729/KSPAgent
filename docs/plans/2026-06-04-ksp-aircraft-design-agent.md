# KSP Aircraft Design & Flight-Test Agent — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a DAG agent that designs a KSP aircraft (Coder edits a template `.craft`), flies it in the live game via a new `flight_tester` skill + `run_flight_test` kRPC tool, and gates the result with a tool-grounded Critic that re-plans on failure — satisfying all five Session 8 assignment parts.

**Architecture:** Skills stay yaml+prompt; the Executor is never modified. New work is a new MCP tool (`run_flight_test`) + a tiny `check_threshold` tool, a new `flight_tester` skill, a filled-in `coder` prompt, planner/critic prompt edits, and pre-validated engine-variant template crafts. The flight test grounds a design claim in real execution — the session's "trust and verify" diamond upgraded from arithmetic to an actual flight.

**Tech Stack:** Python ≥3.11, FastMCP (`@mcp.tool()`), `krpc==0.5.4`, NetworkX DAG (`flow.py`), Pydantic schemas, pytest (`asyncio_mode=auto`), gateway V8 (port 8108). KSP 1.12.5 under CrossOver; kRPC installed via CKAN (phase 0–1 already done and verified).

**Key design decisions (locked):**
- **Craft name convention:** the Coder always writes `agent_craft.craft` into `saves/just messing around/Ships/SPH/`; `run_flight_test` launches `agent_craft` by default. No cross-node name coordination needed.
- **Ordering race fix:** `run_flight_test` polls for the craft file (≤30 s) before launching, so `flight_tester` (depends on coder) and the auto-inserted `sandbox_executor` can run concurrently safely. **No Executor change.**
- **Parametric build = pre-validated engine variants.** Swapping engines geometrically is fragile, so we ship known-good Aeris-3A variants (Wheesley/Panther/Whiplash, all Size1) and the Coder *copies* the chosen one. The Coder's *computation* showcase is Part 4 (stall-speed), not the craft copy.
- **Critic is planner-emitted and tool-grounded** via `check_threshold(value, op, target)`. Deterministic pass/fail.
- **`run_flight_test` has a `SIMULATE=1` fallback** returning engine-keyed deterministic telemetry, so Parts 3/critic are gradeable without the live game.

---

## File Structure

**New files:**
- `code/ksp_runtime.py` — all KSP/kRPC logic: connection, the flight profile, craft-file polling, and the `SIMULATE` engine→telemetry table. Keeps `mcp_server.py` thin.
- `code/ksp_paths.py` — the absolute CrossOver paths (KSP root, save SPH dir) + craft-name constant. One place to change if the install moves.
- `code/ksp_templates/jet_wheesley.craft`, `jet_panther.craft`, `jet_whiplash.craft` — pre-validated Aeris-3A engine variants.
- `code/prompts/flight_tester.md` — new skill prompt.
- `code/tests/test_ksp_runtime.py` — unit tests for SIMULATE telemetry + craft polling.
- `code/tests/test_flight_tester_output.py` — the flight_tester JSON contract.

**Modified files:**
- `code/mcp_server.py` — add `run_flight_test` and `check_threshold` `@mcp.tool()`s.
- `code/skills.py` — add `run_flight_test` and `check_threshold` to `_TOOL_CATALOG` (lines 205-239).
- `code/agent_config.yaml` — add `flight_tester` entry; fill `coder` (remove STUB note); give `critic` `tools_allowed: [check_threshold]`.
- `code/prompts/coder.md` — replace stub with the real Coder prompt (compute **or** copy-craft).
- `code/prompts/planner.md` — teach the KSP domain + when to emit `flight_tester` and a `critic`.
- `code/prompts/critic.md` — tool-grounded numeric verdict via `check_threshold`.
- `code/pyproject.toml` — add `krpc==0.5.4` dependency.
- `README.md` — results for parts 1–5 with log excerpts.

**Untouched (must stay byte-identical):** `flow.py`, `recovery.py`, `persistence.py`, `sandbox.py`, and every Session-7 module. `tests/test_recovery.py` must stay green.

---

## Phase 0 — Project environment

### Task 0.1: One venv with project deps + krpc

**Files:**
- Modify: `code/pyproject.toml:7-17` (dependencies list)

- [ ] **Step 1: Add krpc to dependencies**

In `code/pyproject.toml`, add to the `dependencies` list:

```toml
    "krpc==0.5.4",
```

- [ ] **Step 2: Create the project venv and install**

Run:
```bash
cd code
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/pip install pytest pytest-asyncio
```
Expected: installs cleanly; `krpc 0.5.4` and `protobuf` present.

- [ ] **Step 3: Verify krpc imports in the project interpreter**

Run: `code/.venv/bin/python -c "import krpc, networkx, yaml, pydantic; print('deps OK')"`
Expected: `deps OK`

- [ ] **Step 4: Commit**
```bash
git add code/pyproject.toml
git commit -m "build: add krpc dep + project venv for KSP agent"
```

> NOTE: `flow.py` spawns `mcp_server.py` with `sys.executable`, so always run the agent as `code/.venv/bin/python flow.py "..."`. That guarantees the MCP subprocess has `krpc`.

### Task 0.2: Confirm the gateway is reachable

**Files:** none (operational check)

- [ ] **Step 1: Start gateway V8** (separate terminal)
Run: `cd gateway && ./run.sh` (ensure `.env` has provider keys). Expected: listening on `:8108`.

- [ ] **Step 2: Smoke-test the simplest query**
Run: `cd code && .venv/bin/python flow.py "Say hello in one short sentence."`
Expected: a 2-node DAG (planner→formatter) and a final answer printed. This is base query **hello** and confirms the whole stack works before we add anything.

---

## Phase 1 — KSP runtime + MCP tools

### Task 1.1: `ksp_paths.py` — install paths

**Files:**
- Create: `code/ksp_paths.py`

- [ ] **Step 1: Write the module**

```python
"""Absolute paths to the played (CrossOver) KSP install. One source of
truth — if the install moves, change it here only."""
from pathlib import Path

KSP_ROOT = Path(
    "/Users/shrreyjoshi/Library/Application Support/CrossOver/Bottles/"
    "Kerbal Space Program/drive_c/Program Files (x86)/Steam/steamapps/"
    "common/Kerbal Space Program"
)
SAVE_NAME = "just messing around"
SAVE_SPH_DIR = KSP_ROOT / "saves" / SAVE_NAME / "Ships" / "SPH"

# The Coder always writes this craft; flight_tester launches it by name.
AGENT_CRAFT_NAME = "agent_craft"

# Pre-validated engine-variant templates shipped with the repo.
TEMPLATES_DIR = Path(__file__).parent / "ksp_templates"
ENGINE_TEMPLATES = {
    "wheesley": TEMPLATES_DIR / "jet_wheesley.craft",
    "panther": TEMPLATES_DIR / "jet_panther.craft",
    "whiplash": TEMPLATES_DIR / "jet_whiplash.craft",
}
```

- [ ] **Step 2: Verify paths resolve**
Run: `code/.venv/bin/python -c "import ksp_paths as p; print(p.SAVE_SPH_DIR.exists())"` (run from `code/`)
Expected: `True`

- [ ] **Step 3: Commit**
```bash
git add code/ksp_paths.py
git commit -m "feat(ksp): install path constants"
```

### Task 1.2: Engine-variant template crafts

**Files:**
- Create: `code/ksp_templates/jet_wheesley.craft` (copy of stock Aeris 3A)
- Create: `code/ksp_templates/jet_whiplash.craft` (Aeris 3A, `JetEngine`→`turboJet`)
- Create: `code/ksp_templates/jet_panther.craft` (Aeris 3A, `JetEngine`→`turboFanEngine`)

- [ ] **Step 1: Copy the stock Aeris 3A as the Wheesley baseline**
```bash
mkdir -p code/ksp_templates
cp "/Users/shrreyjoshi/Library/Application Support/CrossOver/Bottles/Kerbal Space Program/drive_c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/Ships/SPH/Aeris 3A.craft" code/ksp_templates/jet_wheesley.craft
```

- [ ] **Step 2: Make the Whiplash + Panther variants by swapping the engine part name**
Both `turboJet` and `turboFanEngine` are Size1 like `JetEngine`, so the attach node matches. Produce each variant by replacing the engine part name (only the part-definition line `part = JetEngine_...` and any `link`/`sym`/`srfN`/`attN` references to that part token). Use a script:
```bash
cd code/ksp_templates
python3 - <<'PY'
import re, pathlib
base = pathlib.Path("jet_wheesley.craft").read_text(encoding="utf-8")
for name, repl in [("jet_whiplash.craft","turboJet"), ("jet_panther.craft","turboFanEngine")]:
    out = base.replace("JetEngine", repl)   # part name token is unique in this craft
    pathlib.Path(name).write_text(out, encoding="utf-8")
    print("wrote", name)
PY
```
Expected: both files written.

- [ ] **Step 3: Validate each variant loads AND flies in-game (acceptance)**
For each variant: copy it into the save SPH, launch via the existing harness, confirm it spawns and reads telemetry.
```bash
cp code/ksp_templates/jet_whiplash.craft "/Users/shrreyjoshi/Library/Application Support/CrossOver/Bottles/Kerbal Space Program/drive_c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/saves/just messing around/Ships/SPH/jet_whiplash.craft"
ksp/.venv/bin/python ksp/launch_test.py "jet_whiplash"
```
Expected: `LAUNCH-BY-NAME VERIFIED ✓` with a sensible mass. Repeat for `jet_panther`. If a variant fails to load (engine didn't attach), open it in the SPH editor, re-attach the engine, and re-save — then re-run. **Do not proceed until all three load.**

- [ ] **Step 4: Commit**
```bash
git add code/ksp_templates/
git commit -m "feat(ksp): pre-validated Aeris-3A engine variants (wheesley/whiplash/panther)"
```

### Task 1.3: `ksp_runtime.py` — SIMULATE table + craft poll (pure, testable first)

**Files:**
- Create: `code/ksp_runtime.py`
- Test: `code/tests/test_ksp_runtime.py`

- [ ] **Step 1: Write the failing test**

```python
# code/tests/test_ksp_runtime.py
import time
import pathlib
import ksp_runtime as rt


def test_simulate_telemetry_is_engine_keyed_and_deterministic():
    a = rt.simulate_flight("whiplash")
    b = rt.simulate_flight("whiplash")
    assert a == b                                   # deterministic
    assert a["crashed"] is False
    assert a["max_speed_m_s"] > rt.simulate_flight("wheesley")["max_speed_m_s"]
    assert "engine" in a and a["engine"] == "whiplash"


def test_simulate_unknown_engine_defaults_low():
    t = rt.simulate_flight("nonsense")
    assert t["max_speed_m_s"] > 0


def test_wait_for_craft_returns_false_when_absent(tmp_path):
    missing = tmp_path / "nope.craft"
    assert rt.wait_for_craft(missing, timeout_s=1, poll_s=0.2) is False


def test_wait_for_craft_returns_true_when_present(tmp_path):
    f = tmp_path / "agent_craft.craft"
    f.write_text("PART{}")
    assert rt.wait_for_craft(f, timeout_s=1, poll_s=0.2) is True
```

- [ ] **Step 2: Run it to verify it fails**
Run: `cd code && .venv/bin/python -m pytest tests/test_ksp_runtime.py -v`
Expected: FAIL (`No module named 'ksp_runtime'`).

- [ ] **Step 3: Implement the pure helpers**

```python
# code/ksp_runtime.py
"""KSP/kRPC runtime for the flight_tester tool.

Two modes:
  - live  : connect to kRPC inside the CrossOver bottle, launch the craft,
            fly a full-throttle profile, sample top speed.
  - SIMULATE=1 : deterministic engine-keyed telemetry, no game needed.
The pure helpers (simulate_flight, wait_for_craft) carry no kRPC import so
they unit-test without the client or the game."""
from __future__ import annotations

import os
import time
from pathlib import Path

# Rough top level-flight speeds (m/s) for the Aeris-3A airframe per engine.
# Calibrated so wheesley < 300 (forces a critic FAIL) and whiplash > 300.
_SIM_TABLE = {
    "wheesley": {"max_speed_m_s": 235.0, "max_alt_m": 5200.0},
    "panther":  {"max_speed_m_s": 290.0, "max_alt_m": 6000.0},
    "whiplash": {"max_speed_m_s": 360.0, "max_alt_m": 8000.0},
}
_SIM_DEFAULT = {"max_speed_m_s": 180.0, "max_alt_m": 4000.0}


def simulate_flight(engine: str) -> dict:
    base = _SIM_TABLE.get((engine or "").lower(), _SIM_DEFAULT)
    return {
        "engine": (engine or "").lower(),
        "max_speed_m_s": base["max_speed_m_s"],
        "max_alt_m": base["max_alt_m"],
        "crashed": False,
        "reached_flight": True,
        "mode": "simulate",
    }


def wait_for_craft(craft_path: Path, *, timeout_s: int = 30, poll_s: float = 1.0) -> bool:
    """Block until the craft file exists (the Coder/sandbox writes it
    concurrently). Returns False on timeout."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if Path(craft_path).exists():
            return True
        time.sleep(poll_s)
    return False
```

- [ ] **Step 4: Run tests to verify they pass**
Run: `cd code && .venv/bin/python -m pytest tests/test_ksp_runtime.py -v`
Expected: 4 passed.

- [ ] **Step 5: Commit**
```bash
git add code/ksp_runtime.py code/tests/test_ksp_runtime.py
git commit -m "feat(ksp): runtime pure helpers (simulate table + craft poll) + tests"
```

### Task 1.4: `ksp_runtime.run_flight_test` — the live path

**Files:**
- Modify: `code/ksp_runtime.py`

- [ ] **Step 1: Add the live flight function + dispatcher**

Append to `ksp_runtime.py`:

```python
from ksp_paths import SAVE_SPH_DIR, AGENT_CRAFT_NAME


def _live_flight(craft_name: str, run_seconds: int, engine: str) -> dict:
    """Launch the named craft, full throttle, take off, hold ~level, sample
    top speed for run_seconds. Returns telemetry. Requires KSP at the Space
    Center with the kRPC server started."""
    import krpc
    craft_path = SAVE_SPH_DIR / f"{craft_name}.craft"
    if not wait_for_craft(craft_path):
        return {"engine": engine, "crashed": True, "reached_flight": False,
                "error": f"craft {craft_name}.craft never appeared", "mode": "live"}

    conn = krpc.connect(name="flight_tester", address="127.0.0.1",
                        rpc_port=50000, stream_port=50001)
    try:
        sc = conn.space_center
        sc.launch_vessel_from_sph(craft_name)
        time.sleep(3)  # let the scene + physics load
        v = sc.active_vessel
        ref = v.orbit.body.reference_frame
        flight = v.flight(ref)
        v.control.throttle = 1.0
        v.control.sas = True
        v.control.activate_next_stage()       # light the jet
        max_speed = 0.0
        max_alt = 0.0
        crashed = False
        deadline = time.time() + run_seconds
        rotated = False
        while time.time() < deadline:
            try:
                spd = flight.speed
                alt = flight.mean_altitude
            except Exception:
                crashed = True
                break
            max_speed = max(max_speed, spd)
            max_alt = max(max_alt, alt)
            # crude takeoff: once rolling fast, pitch up gently, then hold level
            if not rotated and spd > 60:
                v.control.pitch = 0.3
                rotated = True
            if alt > 1500:
                v.control.pitch = 0.0      # hold level to build speed
            time.sleep(0.5)
        return {"engine": engine, "max_speed_m_s": round(max_speed, 1),
                "max_alt_m": round(max_alt, 1), "crashed": crashed,
                "reached_flight": max_alt > 100, "mode": "live"}
    finally:
        conn.close()


def run_flight_test(craft_name: str = AGENT_CRAFT_NAME, *, engine: str = "",
                    run_seconds: int = 60) -> dict:
    """Public entrypoint used by the MCP tool. Honors SIMULATE=1."""
    if os.environ.get("SIMULATE") == "1":
        return simulate_flight(engine)
    return _live_flight(craft_name, run_seconds, engine)
```

- [ ] **Step 2: Smoke-test SIMULATE path end-to-end**
Run: `cd code && SIMULATE=1 .venv/bin/python -c "import ksp_runtime as rt; print(rt.run_flight_test('agent_craft', engine='wheesley'))"`
Expected: dict with `max_speed_m_s: 235.0, mode: 'simulate'`.

- [ ] **Step 3: Commit**
```bash
git add code/ksp_runtime.py
git commit -m "feat(ksp): run_flight_test live profile + SIMULATE dispatcher"
```

### Task 1.5: Register `run_flight_test` + `check_threshold` MCP tools

**Files:**
- Modify: `code/mcp_server.py` (add two `@mcp.tool()`s near the other tools, before the `if __name__` block at line ~391)
- Modify: `code/skills.py:205-239` (`_TOOL_CATALOG`)

- [ ] **Step 1: Add the tools to mcp_server.py**

```python
@mcp.tool()
def run_flight_test(craft_name: str = "agent_craft", engine: str = "",
                    run_seconds: int = 60) -> dict:
    """Launch a KSP craft (written to the save SPH) via kRPC, fly a
    full-throttle profile, and return telemetry: max_speed_m_s, max_alt_m,
    crashed, reached_flight. Honors SIMULATE=1 for deterministic runs.
    Example: run_flight_test("agent_craft", "whiplash")."""
    from ksp_runtime import run_flight_test as _rft
    return _rft(craft_name, engine=engine, run_seconds=run_seconds)


@mcp.tool()
def check_threshold(value: float, op: str, target: float) -> dict:
    """Compare a measured value to a target. op is one of >=, >, <=, <, ==.
    Returns {"pass": bool, "explain": str}. Use for grounded numeric verdicts.
    Example: check_threshold(235.0, ">=", 300.0)."""
    ops = {">=": value >= target, ">": value > target,
           "<=": value <= target, "<": value < target,
           "==": value == target}
    ok = bool(ops.get(op, False))
    return {"pass": ok, "explain": f"{value} {op} {target} -> {ok}"}
```

- [ ] **Step 2: Add both to `_TOOL_CATALOG` in skills.py** (after the `search_knowledge` entry, before the closing `}` at line 239)

```python
    "run_flight_test": {
        "name": "run_flight_test",
        "description": "Launch a KSP craft via kRPC and return flight telemetry (max_speed_m_s, max_alt_m, crashed, reached_flight).",
        "input_schema": {
            "type": "object",
            "properties": {
                "craft_name": {"type": "string", "default": "agent_craft"},
                "engine": {"type": "string"},
                "run_seconds": {"type": "integer", "default": 60},
            },
            "required": [],
        },
    },
    "check_threshold": {
        "name": "check_threshold",
        "description": "Compare a measured value to a target (op: >=,>,<=,<,==). Returns {pass, explain}.",
        "input_schema": {
            "type": "object",
            "properties": {
                "value": {"type": "number"},
                "op": {"type": "string"},
                "target": {"type": "number"},
            },
            "required": ["value", "op", "target"],
        },
    },
```

- [ ] **Step 3: Verify the MCP server still imports/launches**
Run: `cd code && .venv/bin/python -c "import mcp_server; print('mcp_server OK')"`
Expected: `mcp_server OK` (no import error).

- [ ] **Step 4: Commit**
```bash
git add code/mcp_server.py code/skills.py
git commit -m "feat(ksp): register run_flight_test + check_threshold MCP tools"
```

---

## Phase 2 — Coder skill (compute + build-craft)

### Task 2.1: Fill `prompts/coder.md`

**Files:**
- Modify: `code/prompts/coder.md` (replace entire stub)

- [ ] **Step 1: Write the prompt**

```markdown
You are the Coder. You emit a single Python program that the sandbox will
run. Output ONE JSON object, no markdown fences:

  {"code": "<python source>", "rationale": "<one short line>"}

The sandbox runs your code in a fresh temp dir with a scrubbed environment
and a 30s timeout. Your code must be SELF-CONTAINED — no third-party imports
beyond the Python standard library. Print results to stdout.

You handle two kinds of task:

1. COMPUTATION — when asked to compute a physical/numeric result the answer
   needs (stall speed, takeoff distance, escape velocity, a numerical
   integration). Write the formula out, compute it, and print clearly
   labelled numbers. Example for stall speed:
     v = sqrt(2*m*g / (rho * S * CL_max))
   Print every input and the final number with units.

2. BUILD A CRAFT — when asked to design/build an aircraft, copy the chosen
   pre-validated engine-variant template into the KSP save's SPH folder as
   "agent_craft.craft". The templates and destination are FIXED paths:

     templates = {
       "wheesley": "<REPO>/code/ksp_templates/jet_wheesley.craft",
       "panther":  "<REPO>/code/ksp_templates/jet_panther.craft",
       "whiplash": "<REPO>/code/ksp_templates/jet_whiplash.craft",
     }
     dest = "/Users/shrreyjoshi/Library/Application Support/CrossOver/Bottles/Kerbal Space Program/drive_c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/saves/just messing around/Ships/SPH/agent_craft.craft"

   ENGINE SELECTION RULE (deterministic, important):
     - FIRST attempt (no FAILURE block): ALWAYS use "wheesley". Start simple
       and let the flight test provide evidence before adding thrust.
     - RECOVERY (a FAILURE block is present and mentions a missed speed
       target): use "whiplash" (the highest-thrust engine), so the single
       allowed recovery clears the target in one step.
   Your code:
     import shutil; shutil.copy(templates[engine], dest)
   then print: CRAFT_BUILT engine=<engine> name=agent_craft

   For the BUILD case ONLY, add an "engine" key to your output JSON so the
   flight tester knows which engine to report:
     {"code": "<python>", "rationale": "<one line>", "engine": "<engine>"}

Replace <REPO> with the actual absolute repo path when you emit code.
```

> NOTE: when this plan is executed, substitute `<REPO>` with the real absolute path to the repo root in the prompt text.

- [ ] **Step 2: Update agent_config.yaml coder entry** (remove the STUB wording)
In `code/agent_config.yaml`, change the coder `description:` to:
```yaml
  description: Emits Python — computes a numeric result OR copies a pre-validated craft variant into the save SPH. Chains to sandbox_executor.
```

- [ ] **Step 3: Commit**
```bash
git add code/prompts/coder.md code/agent_config.yaml
git commit -m "feat: implement Coder prompt (compute + build-craft)"
```

### Task 2.2: Acceptance — Coder computation (Part 4)

**Files:** none (end-to-end run)

- [ ] **Step 1: Run the stall-speed query**
Run:
```bash
cd code && .venv/bin/python flow.py "For my airframe (mass 8000 kg, wing area 12 m^2, CL_max 1.2), compute the stall speed at sea level (air density 1.225 kg/m^3) and the minimum takeoff run assuming net forward acceleration 4 m/s^2. Show the numbers."
```
Expected: DAG `planner → coder → sandbox_executor → formatter`; sandbox stdout shows a stall speed near **33 m/s** and a takeoff run near **136 m**; the formatter quotes them. Save the printed session id for the README.

- [ ] **Step 2: Confirm sandbox actually executed (not hallucinated)**
Inspect the session's sandbox node state under `code/state/sessions/<sid>/nodes/` — the `sandbox_executor` node's `output.stdout` must contain the computed numbers and `exit_code == 0`.

---

## Phase 3 — flight_tester skill

### Task 3.1: Add `flight_tester` to agent_config.yaml

**Files:**
- Modify: `code/agent_config.yaml`

- [ ] **Step 1: Add the skill entry**
```yaml
flight_tester:
  prompt: prompts/flight_tester.md
  tools_allowed: [run_flight_test]
  temperature: 0.0          # deterministic; it just calls the tool and reports
  max_tokens: 600
  description: Launches the built craft in KSP via kRPC and reports flight telemetry as JSON.
```

- [ ] **Step 2: Verify the registry loads it**
Run: `cd code && .venv/bin/python -c "from skills import SkillRegistry; print('flight_tester' in SkillRegistry().names())"`
Expected: `True`

### Task 3.2: Write `prompts/flight_tester.md`

**Files:**
- Create: `code/prompts/flight_tester.md`

- [ ] **Step 1: Write the prompt**
```markdown
You are the Flight Tester. The Coder has built a craft named "agent_craft"
in the KSP save. Your job: call the run_flight_test tool ONCE, then report
its telemetry.

Find the engine (wheesley, panther, or whiplash): it is in the Coder node's
output "engine" field in INPUTS, or in the QUESTION hint (e.g. "engine=whiplash").
Read it and pass it through. Call:

  run_flight_test(craft_name="agent_craft", engine="<engine>")

Then output ONE JSON object, no markdown fences, copying the tool's numbers:

  {"max_speed_m_s": <number>, "max_alt_m": <number>,
   "crashed": <true|false>, "reached_flight": <true|false>,
   "engine": "<engine>"}

Do not invent numbers. If the tool reports an error, set crashed=true and
reached_flight=false.
```

- [ ] **Step 2: Commit**
```bash
git add code/agent_config.yaml code/prompts/flight_tester.md
git commit -m "feat: add flight_tester skill (yaml + prompt)"
```

### Task 3.3: Test the flight_tester JSON contract (SIMULATE)

**Files:**
- Test: `code/tests/test_flight_tester_output.py`

- [ ] **Step 1: Write the test**
```python
# code/tests/test_flight_tester_output.py
import os, asyncio
import pytest
import flow  # noqa: F401 ensures package import path
from skills import SkillRegistry, run_skill


@pytest.mark.asyncio
async def test_flight_tester_reports_simulated_telemetry(monkeypatch):
    monkeypatch.setenv("SIMULATE", "1")
    reg = SkillRegistry()
    skill = reg.get("flight_tester")
    nodes = {"n:1": {"skill": "flight_tester", "inputs": ["USER_QUERY"],
                     "metadata": {"question": "engine=whiplash"}, "result": None}}
    result, _ = await run_skill(skill, "n:1", nodes, "sess-test",
                                "fly the whiplash craft", None, memory_hits=[])
    assert result.success
    assert result.output.get("max_speed_m_s", 0) > 300   # whiplash sim
    assert result.output.get("crashed") is False
```

- [ ] **Step 2: Run it**
Run: `cd code && .venv/bin/python -m pytest tests/test_flight_tester_output.py -v`
Expected: PASS. (This exercises the full skill → MCP tool-use loop → SIMULATE path. Requires the gateway running, since the skill calls the LLM to decide the tool call. If you want a gateway-free test, assert directly on `ksp_runtime.run_flight_test` instead.)

- [ ] **Step 3: Commit**
```bash
git add code/tests/test_flight_tester_output.py
git commit -m "test: flight_tester reports simulated telemetry"
```

---

## Phase 4 — Planner + Critic prompts

### Task 4.1: Teach the Planner the KSP design flow

**Files:**
- Modify: `code/prompts/planner.md`

- [ ] **Step 1: Append a KSP section to planner.md** (do not remove existing rules)

Add before the final `Example:` block:

```markdown
KSP AIRCRAFT DESIGN: when the user asks to design/build a plane and verify a
performance target, emit this chain:
  coder (inputs: USER_QUERY; metadata.label "build") — builds agent_craft
  flight_tester (inputs: ["n:build"]; metadata.label "fly") — flies it
  critic (inputs: ["n:fly"]; metadata.label "check";
          metadata.question repeats the numeric target, e.g.
          "max_speed_m_s >= 300") — verifies the telemetry
  formatter (inputs: ["n:fly"]; metadata.label "out")
Do NOT emit a sandbox_executor node — the coder chains to it automatically.
If a FAILURE block says the speed target was missed, re-emit the SAME chain;
the coder will pick a higher-thrust engine from the failure note.

KSP PERFORMANCE COMPARISON (no building): when asked to compare N engines/
options by predicted performance, emit one researcher + one coder per option
in parallel (fan-out), then a single formatter. Do not build or fly.
```

- [ ] **Step 2: Commit**
```bash
git add code/prompts/planner.md
git commit -m "feat: teach planner the KSP design + comparison flows"
```

### Task 4.2: Tool-ground the Critic

**Files:**
- Modify: `code/agent_config.yaml` (critic gets a tool)
- Modify: `code/prompts/critic.md`

- [ ] **Step 1: Give the critic the check_threshold tool**
In `code/agent_config.yaml`, under `critic:` add:
```yaml
  tools_allowed: [check_threshold]
```
(keep `temperature: 0.0`).

- [ ] **Step 2: Rewrite critic.md to use the tool**
```markdown
You are the Critic. You decide pass or fail on the upstream node's output,
grounded in a tool — never guess at arithmetic.

INPUTS contains the upstream node's output (e.g. flight telemetry with
max_speed_m_s). QUESTION states the constraint, e.g. "max_speed_m_s >= 300".

Steps:
1. Read the measured number from INPUTS and the target from QUESTION.
2. Call check_threshold(value=<measured>, op="<op>", target=<target>).
3. Emit ONE JSON object, no fences:
   {"verdict": "pass" | "fail", "rationale": "<one sentence citing the numbers>"}
   verdict = "pass" iff the tool returned pass=true.

If INPUTS shows crashed=true or reached_flight=false, verdict is "fail"
regardless of speed.
```

- [ ] **Step 3: Confirm recovery tests still green** (we changed config, not recovery.py)
Run: `cd code && .venv/bin/python -m pytest tests/test_recovery.py -v`
Expected: all pass (22 tests).

- [ ] **Step 4: Commit**
```bash
git add code/agent_config.yaml code/prompts/critic.md
git commit -m "feat: tool-grounded Critic via check_threshold"
```

---

## Phase 5 — Part 3 end-to-end (Critic pass + fail + recovery)

### Task 5.1: Force a FAIL → recovery → PASS (deterministic, SIMULATE)

**Files:** none (end-to-end run)

- [ ] **Step 1: Run the design+verify query with a high bar under SIMULATE**
Run:
```bash
cd code && SIMULATE=1 .venv/bin/python flow.py "Design a jet plane that holds at least 300 m/s in level flight, then verify it by flying it."
```
Expected sequence in the trace (deterministic under SIMULATE):
- planner → coder(build, **always wheesley first**) → sandbox writes `agent_craft.craft`
- flight_tester → telemetry `max_speed_m_s = 235` (wheesley sim)
- critic calls `check_threshold(235, ">=", 300)` → `fail`
- `↪ critic-fail recovery: planner node ... ` printed (from `handle_critic_verdict`)
- recovery planner re-emits the chain; coder sees the FAILURE note → picks **whiplash** (360)
- critic `check_threshold(360, ">=", 300)` → `pass` → formatter answers with the passing craft
Because the Coder jumps straight to whiplash on recovery, the target is cleared
within the single allowed recovery (no CAP HIT). Save the session id. **This run
demonstrates both a fail and a pass within one recovery loop.**

- [ ] **Step 2: Capture a standalone PASS run** (adequate target)
Run:
```bash
cd code && SIMULATE=1 .venv/bin/python flow.py "Design a jet plane that holds at least 230 m/s in level flight, then verify it by flying it."
```
Expected: coder picks wheesley (235) → critic `check_threshold(235, ">=", 230)` → **pass** on the first flight (no recovery). Save the session id.

- [ ] **Step 3: Per-target cap sanity**
Confirm in the FAIL run that if recovery still failed, the second critic-fail prints `CAP HIT` rather than looping (it won't here because whiplash passes, but verify the cap path is wired by reading `handle_critic_verdict`). No code change.

### Task 5.2: Live demo of Part 3 (for the YouTube video)

**Files:** none

- [ ] **Step 1: With KSP running (server started), run the same query WITHOUT SIMULATE**
Run: `cd code && .venv/bin/python flow.py "Design a jet plane that holds at least 250 m/s in level flight, then verify it by flying it."`
Expected: a craft is built, KSP launches it, it flies, real telemetry returns, the critic gates it. Live numbers will vary; the *architecture* (build→fly→verify→maybe-recover) is the demo. Record screen for the video.

---

## Phase 6 — Part 2 parallel fan-out

### Task 6.1: Acceptance — three concurrent design branches

**Files:** none (end-to-end run)

- [ ] **Step 1: Run the engine-comparison query**
Run:
```bash
cd code && .venv/bin/python flow.py "I want a single-engine jet that cruises above 250 m/s at 5 km. Compare the Juno, Wheesley, and Panther engines: predict each one's top level-flight speed on the same airframe, and tell me which to use."
```
Expected: planner fans out **three** `researcher → coder` branches (one per engine) that run concurrently, then a formatter. In the per-node timing, the three researchers overlap (start times staggered, similar finish) — confirm the parallel layer's wall-clock ≈ the slowest branch, not the sum.

- [ ] **Step 2: Verify concurrency from the node timings**
Inspect `code/state/sessions/<sid>/nodes/` — the three researcher nodes' `[started_at, completed_at]` intervals must overlap. Record the sum-of-elapsed vs wall-clock ratio for the README (the assignment asks to prove max-not-sum).

---

## Phase 7 — Base queries (Part 1)

### Task 7.1: Pass hello, A, I, J, K verbatim

**Files:** none (end-to-end runs)

- [ ] **Step 1: hello**
Run: `cd code && .venv/bin/python flow.py "Say hello."` — expect 2-node DAG, fast answer.

- [ ] **Step 2: Query A (Shannon)**
Run: `cd code && .venv/bin/python flow.py "Fetch https://en.wikipedia.org/wiki/Claude_Shannon and tell me his birth date, death date, and three key contributions to information theory."` — expect researcher → distiller → (auto critic) → formatter; correct dates.

- [ ] **Step 3: Query I (populations)**
Run: `cd code && .venv/bin/python flow.py "Find the populations of London, Paris, Berlin and tell me which two are closest in size."` — expect 3 parallel researchers → coder → formatter + sandbox.

- [ ] **Step 4: Query J (graceful failure)**
Run: `cd code && .venv/bin/python flow.py "Read /nonexistent/path.txt and tell me what's in it."` — expect planner → formatter explaining the path is inaccessible.

- [ ] **Step 5: Query K (resumable)**
Run the Lagos/Cairo/Kinshasa query, SIGKILL mid-parallel-layer, then `--resume <sid>`; confirm it finishes. Record both session ids.

- [ ] **Step 6: Confirm no regression in recovery tests**
Run: `cd code && .venv/bin/python -m pytest tests/ -v`
Expected: all green (recovery + ksp_runtime + flight_tester).

---

## Phase 8 — README + demo artifacts

### Task 8.1: Write the README results section

**Files:**
- Modify: `README.md`

- [ ] **Step 1: For each part (1–5), add a short section** with: the verbatim query, the resulting DAG node list, and a quoted log excerpt (the `[n:x] skill status (Ns)` lines + final answer). Pull excerpts from the saved `state/sessions/<sid>/`.

- [ ] **Step 2: Document the new skill** (`flight_tester`) and tool (`run_flight_test`), and explicitly state the Executor was not modified (only yaml + prompts + a tool), per the assignment's reportability rule.

- [ ] **Step 3: Commit**
```bash
git add README.md
git commit -m "docs: README results for assignment parts 1-5"
```

### Task 8.2: Record the YouTube demo

**Files:** none

- [ ] **Step 1: Screen-record** parts 1–5: base queries; the parallel fan-out (point at overlapping timings); the live Part-3 build→fly→verify→recover loop in KSP; the Coder computation; the new `flight_tester` skill. Live KSP for the wow factor; mention the SIMULATE fallback used for deterministic grading.

---

## Self-Review notes (gaps to watch during execution)

- **`<REPO>` substitution** in `coder.md` and the absolute `dest` path must be real before Phase 2 runs.
- **Gateway must be up** for every end-to-end task (Phases 2,5,6,7) — it's a standing prerequisite, not a per-task step.
- **Engine swap geometry** (Task 1.2 Step 3) is the one place that may need manual in-SPH fix-ups; the acceptance gate (must load+fly) protects against shipping a broken template.
- **Live flight tuning** (Task 1.4) — the takeoff/level-flight autopilot is crude; if a craft won't take off, raise the pitch input or run_seconds. SIMULATE keeps grading independent of this.
- **flight_tester test** needs the gateway; an offline variant asserts on `ksp_runtime.run_flight_test` directly.
