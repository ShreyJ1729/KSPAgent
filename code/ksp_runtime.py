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
