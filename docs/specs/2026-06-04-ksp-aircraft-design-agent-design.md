# KSP Aircraft Design & Flight-Test Agent — Design Spec

**Date:** 2026-06-04
**Context:** EAG V3 Session 8 assignment — build a DAG-based multi-agent agent for a problem of your choice and prove the architecture is intact.
**Codebase:** `S8SharedCode/` (Session 8 starting code; gateway V8 on port 8108).

---

## 1. Concept

A multi-agent agent that turns a natural-language flight goal into a **working KSP
aircraft**. You describe what you want ("a single-engine jet that cruises above
250 m/s at 5 km"); the agent designs the aircraft by parametrically editing a
template `.craft` file, **launches and flies it in a live Kerbal Space Program
instance through the kRPC mod**, reads telemetry back, and iterates until the
design meets spec.

The central architectural idea: the session's "trust and verify" diamond
(Coder → Formatter + SandboxExecutor) is upgraded so that **a real flight test —
not arithmetic — grounds the design claim**. The Coder emits a `.craft`; a new
`flight_tester` skill flies it and measures it. This single idea wires together
Parts 3, 4, and 5 of the assignment.

CKAN is the delivery mechanism for the mods (kRPC), not something the agent calls
directly. The agent's live interface to the game is **kRPC** (external Python
remote control).

---

## 2. Architectural constraints (honest, up front)

These shape the DAG and are non-negotiable facts of the environment:

1. **The live game is a singleton resource.** kRPC controls exactly one running
   KSP instance. We cannot fan out three real flight tests concurrently
   (`asyncio.gather` cannot launch three planes in three games). Therefore the
   **parallel fan-out lives in the design/research/compute layer**; the actual
   flight test is a serial verify step that runs on the winning design only.

2. **Generating a valid `.craft` from scratch is brutal** (exact part names,
   attachment-node wiring, positions/rotations, CoM/CoL balance). We do
   **parametric edits to a known-good template `.craft`** — swap engine, resize
   wings, move fuel — never cold generation. Reliable and still loads in-game.

3. **Live KSP is flaky for grading.** The `run_flight_test` tool ships with a
   `SIMULATE=1` physics-sim fallback that returns deterministic telemetry, so the
   whole pipeline is reproducible for the grader. Live KSP is the demo showpiece;
   the sim is the safety net.

### 2.4 Environment (confirmed 2026-06-04)

**The agent targets the CrossOver (Windows-under-Wine) install — the one actually played.** KSP **1.12.5** in both installs.

- **Target install (CrossOver, played):**
  `~/Library/Application Support/CrossOver/Bottles/Kerbal Space Program/drive_c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program`
  Currently **vanilla** (GameData has only `Squad`). Has the saves and stock `Ships/SPH/Aeris 3A.craft`.
- **Native macOS install** (`~/Library/Application Support/Steam/steamapps/common/Kerbal Space Program`): has kRPC 0.5.4 + other mods and is what CKAN currently points at — but it is **not** the played install. Used only as a reference / kRPC source.
- **kRPC gap (phase 0):** kRPC is **not** in the CrossOver install. Plan: **register the CrossOver instance in CKAN** (`ckan instance add`) and **install kRPC through CKAN** there. Matching Python client: `pip install krpc==0.5.4`.
- **kRPC over Wine (must verify):** the kRPC TCP server binds inside the bottle; CrossOver/Wine normally shares host networking, so the macOS Python client should reach `127.0.0.1:50000`. **Verifying this is the first real milestone.**
- **Template craft (chosen):** `Ships/SPH/Aeris 3A.craft` — simplest stock jet, **18 parts, single Wheesley (`JetEngine`)**: `Mark1Cockpit`, `JetEngine`, `MK1IntakeFuselage` (intake + LiquidFuel), `deltaWing`×2, `elevon2/3`, `R8winglet`×4, `SmallGearBay`×3, `radialEngineBody`, `telescopicLadder`.
- **Engine part names** for the Part-2 comparison: Juno `miniJetEngine`, Wheesley `JetEngine`, Panther `turboFanEngine`, Whiplash `turboJet`.
- **Recovery levers (Part 3):** swap to a higher-thrust engine, or enlarge/duplicate `deltaWing` for more lift.
- **Launch target save:** `just messing around`. Generated crafts are written to
  `…/CrossOver/…/Kerbal Space Program/saves/just messing around/Ships/SPH/` for kRPC launch-by-name.

## 3. Architectural rules carried over (must not break)

- **Skills are yaml entries + prompt files.** Adding `flight_tester` is a
  `agent_config.yaml` edit + a `prompts/flight_tester.md` file + a new MCP tool.
- **The Executor is never modified** except for genuinely new generic mechanisms.
  Nothing here requires that — see §6.
- **The recovery classifier's unit tests (`tests/test_recovery.py`) stay green.**
- The Critic stays between a producer and its successor; for our strict
  performance constraints the **Planner emits the critic** (the documented
  "strict constraint" path in `planner.md`), so the distiller-only auto-insert
  wiring is untouched.

---

## 4. Skill decomposition

| Skill | Role in this product | New? |
|-------|----------------------|------|
| `researcher` | Pull engine/part stats (web, or a local parts catalog). | stock |
| `coder` | **Filled in.** Emits Python that either (a) *computes* flight performance, or (b) *writes a `.craft`* by parametrically editing a template. Runs through the existing `sandbox_executor` internal successor. | stock (stub → filled) |
| `sandbox_executor` | Runs the Coder's Python (writes the `.craft` to disk / prints computed numbers). | stock |
| `flight_tester` | **NEW.** Calls the new `run_flight_test` MCP tool: launches the saved craft via kRPC, flies a profile, returns telemetry `{max_speed, max_alt, crashed, time_to_alt}`. Generic dispatch — no Executor change. | **new** |
| `critic` | Gates telemetry against the goal threshold. Planner-emitted. | stock |
| `formatter` | Final answer + the `.craft` file path. | stock |

---

## 5. Assignment parts → concrete mapping

### Part 1 — Base queries (hello, A, I, J, K)
Pass verbatim, within the stated iteration/wall-clock bounds. No KSP work; these
prove the DAG mechanics are intact end-to-end (parallel fan-out, distiller→critic
auto-insert, persistence + resume).

### Part 2 — Parallel fan-out (≥3 independent sub-tasks)
**Query:** *"I want a single-engine jet that can cruise above 250 m/s at 5 km.
Compare the Juno, Wheesley, and Panther engines — predict each one's top
level-flight speed on the same airframe — and tell me which to use."*

- Planner fans out **three independent `researcher → coder(predict speed)`
  branches**, one per engine.
- A compare/formatter node selects the best.
- Verify the parallel layer's wall-clock is the **max** of the branches, not the
  sum (the `asyncio.gather` barrier).
- Flight test (if any) runs only on the winning engine — respects constraint §2.1.

### Part 3 — Critic verdict (reproducible pass AND fail; fail splices recovery)
**Query:** *"Design a plane that holds ≥ 300 m/s in level flight, then verify it."*

DAG: `coder(build craft)` → `sandbox(write .craft)` → `flight_tester(fly, measure
top speed)` → **critic** (`check_threshold(measured, ">=", 300)`) → `formatter`.

- **Run 1 — underpowered starting template** → measures ~240 m/s → **FAIL** →
  recovery queues a Planner node with the failure rationale → re-plan with a
  bigger engine / less drag → rebuild → retest → **PASS**.
- **Run 2 — adequate design** → **PASS** on the first flight.

The fail is reliably forced by the underpowered template, so both verdicts are
reproducible. The Critic is grounded in a **real measured property** (telemetry),
not a property the model guesses at — directly addressing the session's
rubber-stamp finding. The graded behavior is the recovery splice firing on fail.

### Part 4 — Coder computation the Formatter cannot fake
**Query:** *"For my airframe (mass 8 t, wing area 12 m², CL_max 1.2), compute the
stall speed at sea level and the minimum runway length to take off."*

Coder emits Python — stall speed `v = √(2mg / (ρ·S·CL_max))`, takeoff distance by
integrating acceleration `(T − D)/m` — sandbox runs it, returns real numbers. The
Formatter cannot reliably produce this arithmetic from text alone. (Stretch: a
climb-profile ODE integration with no closed form.)

### Part 5 — New skill
`flight_tester` (the kRPC pilot), per §4. Exercised by the Part-3 query.
Backed by a new MCP tool `run_flight_test(craft_name, profile)` that:
- connects the Python `krpc` client to the running game,
- launches the named saved craft,
- runs a throttle-up / takeoff / level-flight profile,
- samples telemetry and returns `{max_speed, max_alt, crashed, time_to_alt}`,
- honors `SIMULATE=1` to run a deterministic physics sim instead of the live game.

The orchestrator needs **no modification** to support it (generic dispatch via the
tool-use channel, exactly like `researcher` calling `web_search`). If any Executor
change turns out to be required, that is reportable per the assignment.

---

## 6. New / changed files

- `prompts/coder.md` — replace the stub with a prompt that emits
  `{"code": "<python>", "rationale": "<one line>"}` for either computation or
  parametric `.craft` generation.
- `prompts/flight_tester.md` — new skill prompt.
- `agent_config.yaml` — add the `flight_tester` entry (`tools_allowed:
  [run_flight_test]`).
- `mcp_server.py` — add the `run_flight_test` tool (+ `SIMULATE` sim fallback).
- `prompts/planner.md` — teach it the KSP domain: treat a numeric performance
  constraint ("≥ 300 m/s") as a strict constraint warranting a `critic` node
  between `flight_tester` and `formatter`. (Prompt edit only — allowed.)
- `templates/` — one known-good template `.craft` to parametrically edit.
- Assets for the demo: recorded session logs under `state/sessions/` for the
  README write-up.

**Untouched:** `flow.py` (Executor), `recovery.py` + its tests, `persistence.py`,
and every byte-identical Session 7 module.

---

## 7. Build phases

0. **Install kRPC into CrossOver via CKAN** — `ckan instance add` the CrossOver
   instance, then install the kRPC mod through CKAN. (Current gap: CrossOver
   install is vanilla.)
1. **kRPC bridge** — launch KSP under CrossOver, start the kRPC server, and confirm
   the macOS Python `krpc` client connects to `127.0.0.1:50000` through the Wine
   bottle and reads telemetry. This is the make-or-break milestone.
2. **`run_flight_test` tool** — live path + `SIMULATE=1` deterministic fallback.
3. **Template `.craft` + parametric Coder** — fill `coder.md`, verify the emitted
   Python edits the template and the result loads in-game.
4. **`flight_tester` skill + planner-emitted critic + recovery demo** — Part 3
   end-to-end, both verdicts.
5. **Base queries + logs** — pass hello/A/I/J/K within bounds; capture all logs for
   the README and the YouTube demo (parts 1–5).

---

## 8. Open questions / risks

- **kRPC editor access is limited** — kRPC flies vessels well but cannot build them
  in the editor. The `.craft` must be written to `Ships/SPH/` and launched by name;
  confirm the launch-by-name path early in phase 1.
- **Flight-test duration vs. timeout** — a real level-flight measurement may take
  longer than the sandbox's 30 s cap, which is why the flight test is a dedicated
  MCP tool (own timeout), not sandboxed student code.
- **Telemetry determinism for grading** — handled by the `SIMULATE` fallback; the
  live game is demo-only.
- ~~Template `.craft`~~ — **resolved:** `Aeris 3A` (see §2.4).
- ~~Which save~~ — **resolved:** `just messing around` (CrossOver install).
- ~~Which install~~ — **resolved:** CrossOver, with kRPC added via CKAN (see §2.4, phase 0).
- ~~Wine network bridge~~ — **RESOLVED 2026-06-04 (phase 0–1 done).** kRPC installed
  into CrossOver via CKAN; with a server bound to **`Any` (0.0.0.0)**, the macOS
  Python `krpc==0.5.4` client reaches `127.0.0.1:50000` (wineserver holds the
  listener). `ksp/verify_bridge.py` prints `BRIDGE VERIFIED`. protobuf 7.35 works
  at runtime — no pin needed. **kRPC config note:** the server list starts empty;
  a server must be added once in-game (Protobuf/TCP, Address `Any`, 50000/50001)
  with auto-start + auto-accept ticked, which then persists in
  `GameData/kRPC/PluginData/settings.cfg`.
- ~~Launch-by-name~~ — **RESOLVED 2026-06-04.** `space_center.launch_vessel_from_sph("Aeris 3A")`
  spawned the craft (copied into `saves/just messing around/Ships/SPH/`) on the runway;
  `ksp/launch_test.py` read live telemetry (situation `pre_launch`, mass 5555 kg,
  altitude 70.5 m). The full write→launch→telemetry loop is proven. **Note:** vessel
  `name` returns the localization token `#autoLOC_501174` for stock craft — resolve/override
  display names in the formatter.
