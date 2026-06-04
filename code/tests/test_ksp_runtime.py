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
