# code/tests/test_flight_tester_output.py
"""Gateway-aware tests for the flight_tester skill.

Test A (test_simulate_contract_whiplash_exceeds_300):
    Pure contract test against ksp_runtime.run_flight_test in SIMULATE mode.
    Runs always — no gateway required.

Test B (test_flight_tester_reports_simulated_telemetry):
    Full skill → MCP → SIMULATE loop exercised through run_skill().
    Skipped automatically when the LLM gateway (:8108) is not reachable.
"""
from __future__ import annotations

import os
import socket

import pytest

import ksp_runtime as rt


# ── Test A: gateway-free contract test ───────────────────────────────────────

def test_simulate_contract_whiplash_exceeds_300(monkeypatch):
    monkeypatch.setenv("SIMULATE", "1")
    out = rt.run_flight_test("agent_craft", engine="whiplash")
    assert out["max_speed_m_s"] > 300
    assert out["crashed"] is False
    assert out["engine"] == "whiplash"


# ── Test B: full skill-loop (gateway-guarded) ─────────────────────────────────

def _gateway_up(host: str = "127.0.0.1", port: int = 8108) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


@pytest.mark.skipif(not _gateway_up(), reason="gateway (LLM, :8108) not running")
@pytest.mark.asyncio
async def test_flight_tester_reports_simulated_telemetry(monkeypatch):
    monkeypatch.setenv("SIMULATE", "1")
    from skills import SkillRegistry, run_skill

    reg = SkillRegistry()
    skill = reg.get("flight_tester")

    # graph_nodes dict mirrors the shape run_skill / resolve_inputs expect:
    #   - "inputs": list of input-id strings
    #   - "metadata": opaque dict; "question" is forwarded into the prompt
    #   - "result": None until the node completes (unused by run_skill itself)
    #   - "skill": skill name (informational; orchestrator sets this)
    nodes = {
        "n:1": {
            "skill": "flight_tester",
            "inputs": ["USER_QUERY"],
            "metadata": {"question": "engine=whiplash"},
            "result": None,
        }
    }

    result, _ = await run_skill(
        skill,
        "n:1",
        nodes,
        "sess-test",
        "fly the whiplash craft",
        None,
        memory_hits=[],
    )

    assert result.success
    assert result.output.get("max_speed_m_s", 0) > 300   # whiplash sim
    assert result.output.get("crashed") is False
