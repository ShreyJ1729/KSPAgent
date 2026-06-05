# code/tests/test_ksp_runtime.py
import json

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


# ── telemetry tap (dashboard live stream) ───────────────────────────────────

def test_reset_telemetry_truncates(tmp_path, monkeypatch):
    tele = tmp_path / "live.jsonl"
    tele.write_text("stale row from a previous flight\n")
    monkeypatch.setattr(rt, "TELEMETRY_LIVE", tele)
    rt._reset_telemetry()
    assert tele.read_text() == ""


def test_run_flight_test_simulate_emits_telemetry_curve(tmp_path, monkeypatch):
    tele = tmp_path / "live.jsonl"
    monkeypatch.setattr(rt, "TELEMETRY_LIVE", tele)
    monkeypatch.setenv("SIMULATE", "1")          # force the simulate path
    result = rt.run_flight_test(engine="whiplash")
    assert result["mode"] == "simulate"

    rows = [json.loads(ln) for ln in tele.read_text().splitlines() if ln.strip()]
    assert len(rows) >= 10
    # JSONL contract: every row carries exactly the agreed keys
    for r in rows:
        assert set(r) == {"t", "speed", "alt", "engine", "mode"}
        assert r["engine"] == "whiplash"
        assert r["mode"] == "simulate"
    # the curve ramps to the engine's peak and the x-axis is increasing seconds
    speeds = [r["speed"] for r in rows]
    assert speeds[0] < speeds[-1]
    assert abs(speeds[-1] - result["max_speed_m_s"]) < 1.0
    assert [r["t"] for r in rows] == sorted(r["t"] for r in rows)
