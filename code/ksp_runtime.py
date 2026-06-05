# code/ksp_runtime.py
"""KSP/kRPC runtime for the flight_tester tool.

Two modes:
  - live  : connect to kRPC inside the CrossOver bottle, launch the craft,
            fly a full-throttle profile, sample top speed.
  - SIMULATE=1 : deterministic engine-keyed telemetry, no game needed.
The pure helpers (simulate_flight, wait_for_craft) carry no kRPC import so
they unit-test without the client or the game."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ksp_paths import SAVE_SPH_DIR, AGENT_CRAFT_NAME

# Single live telemetry stream the dashboard tails. One JSON object per line:
# {"t": <flight seconds>, "speed": <m/s>, "alt": <m>, "engine": <str>,
#  "mode": "live"|"simulate"}. KSP is a singleton (one flight at a time), so a
# single rolling file is sufficient; it is truncated at the start of each
# flight so each flight's graph starts clean. Telemetry is pure observability —
# every write here is best-effort and must never abort a flight.
TELEMETRY_LIVE = Path(__file__).resolve().parent / "state" / "telemetry" / "live.jsonl"


def _reset_telemetry() -> None:
    try:
        TELEMETRY_LIVE.parent.mkdir(parents=True, exist_ok=True)
        TELEMETRY_LIVE.write_text("")
    except OSError:
        pass


def _emit_telemetry(t: float, speed: float, alt: float, engine: str, mode: str) -> None:
    try:
        row = json.dumps({"t": round(t, 2), "speed": round(speed, 1),
                          "alt": round(alt, 1), "engine": engine, "mode": mode})
        with open(TELEMETRY_LIVE, "a") as f:
            f.write(row + "\n")
    except OSError:
        pass


def _emit_simulated_curve(telemetry: dict, *, pacing_s: float) -> None:
    """The pure `simulate_flight` returns only a peak; synthesize a believable
    ramp up to it so the dashboard graph has a curve to draw without the live
    game. Speed eases out (jets accelerate fast then plateau); altitude climbs
    roughly linearly. When pacing is requested the samples are spread over that
    window so the graph animates AND the per-round LLM calls stay spaced;
    pacing_s == 0 emits the whole curve instantly (preserving prior timing)."""
    vmax = float(telemetry.get("max_speed_m_s", 0.0))
    amax = float(telemetry.get("max_alt_m", 0.0))
    engine = telemetry.get("engine", "")
    steps = 20
    span_s = pacing_s if pacing_s > 0 else 10.0     # nominal x-axis seconds
    sleep_per = (pacing_s / steps) if pacing_s > 0 else 0.0
    for i in range(1, steps + 1):
        frac = i / steps
        speed = vmax * (1.0 - (1.0 - frac) ** 2)
        alt = amax * frac
        _emit_telemetry(frac * span_s, speed, alt, engine, "simulate")
        if sleep_per:
            time.sleep(sleep_per)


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


def _live_flight(craft_name: str, run_seconds: int, engine: str) -> dict:
    """Launch the named craft, full throttle, take off, hold ~level, sample
    top speed for run_seconds. Returns telemetry. Requires KSP at the Space
    Center with the kRPC server started."""
    import krpc
    craft_path = SAVE_SPH_DIR / f"{craft_name}.craft"
    if not wait_for_craft(craft_path):
        return {"engine": engine, "max_speed_m_s": 0.0, "max_alt_m": 0.0,
                "crashed": True, "reached_flight": False,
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
        start = time.time()
        deadline = start + run_seconds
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
            _emit_telemetry(time.time() - start, spd, alt, engine, "live")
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


# The MCP SDK spawns mcp_server.py with a sanitized env that DROPS SIMULATE,
# so an env var set on the parent flow.py never reaches the live tool call
# inside the subprocess. A sentinel file beside this module survives that
# boundary: `touch code/.ksp_simulate` to force deterministic telemetry
# without the live game (used for the fail->recover->pass demo).
_SIMULATE_SENTINEL = Path(__file__).resolve().parent / ".ksp_simulate"


def _simulate_enabled() -> bool:
    return os.environ.get("SIMULATE") == "1" or _SIMULATE_SENTINEL.exists()


def _sim_pacing_s() -> float:
    """Optional throttle (seconds) read from the sentinel file's CONTENTS.
    Instant simulated flights fire the whole DAG back-to-back, which trips
    free-tier provider rate limits during a recovery loop; pacing each
    simulated flight spaces the per-round LLM calls out. Env can't carry it
    (the MCP SDK scrubs the subprocess env), so the file body does. Empty or
    unparseable -> no pacing."""
    try:
        return float((_SIMULATE_SENTINEL.read_text().strip() or "0"))
    except (OSError, ValueError):
        return 0.0


def run_flight_test(craft_name: str = AGENT_CRAFT_NAME, *, engine: str = "",
                    run_seconds: int = 60) -> dict:
    """Public entrypoint used by the MCP tool. Honors SIMULATE=1 (env) or a
    `.ksp_simulate` sentinel file (the env var is scrubbed when the MCP SDK
    spawns the server subprocess, so the file is what makes SIMULATE actually
    reach the live tool call). A number in the sentinel paces simulated runs."""
    _reset_telemetry()      # each flight's dashboard graph starts clean
    if _simulate_enabled():
        telemetry = simulate_flight(engine)
        # Spread the synthesized curve over the pacing window: animates the
        # dashboard graph AND serves as the per-round rate-limit pacing the
        # sentinel body requested (pacing 0 -> instant, as before).
        _emit_simulated_curve(telemetry, pacing_s=_sim_pacing_s())
        return telemetry
    return _live_flight(craft_name, run_seconds, engine)
