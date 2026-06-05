# code/tests/test_dashboard_server.py
"""Dashboard wrapper logic that needs neither the gateway nor the live game:
the stdout pump (sid parsing + FINAL capture) and the node-status snapshot."""
import networkx as nx

import persistence
from dashboard import server
from schemas import NodeState

RULE = "═" * 78


class _FakeProc:
    def __init__(self, lines):
        self.stdout = iter(lines)
        self.returncode = 0

    def wait(self):
        return 0


def _pump_lines(lines):
    h = server.RunHandle("q")
    h.proc = _FakeProc([ln + "\n" for ln in lines])
    server._pump(h)
    return h


def test_pump_parses_sid_and_single_line_final():
    h = _pump_lines([
        "", RULE, "session s8-abcd1234  ─  query: hello", RULE,
        "[n:1] planner            complete (1.2s)",
        "", RULE, "FINAL: Hello there, friend.", RULE, "",
    ])
    assert h.sid == "s8-abcd1234"
    assert h.final == "Hello there, friend."
    assert h.done is True
    assert h.exit_code == 0


def test_pump_captures_multiline_final_block():
    h = _pump_lines([
        "session s8-deadbeef  ─  query: pops", RULE,
        "FINAL: Three cities:",
        "1. London ~9M",
        "2. Paris ~2M",
        RULE,
    ])
    assert h.sid == "s8-deadbeef"
    assert h.final == "Three cities:\n1. London ~9M\n2. Paris ~2M"


def test_node_snapshot_orders_by_graph_and_marks_pending(tmp_path, monkeypatch):
    monkeypatch.setattr(persistence, "SESSIONS_ROOT", tmp_path)
    store = persistence.SessionStore("s8-test")
    g = nx.DiGraph()
    g.add_node("n:1", skill="planner")
    g.add_node("n:2", skill="formatter")
    g.add_edge("n:1", "n:2")
    store.write_graph(g)
    # only n:1 has run so far
    store.write_node(NodeState(node_id="n:1", skill="planner", status="complete",
                               started_at=100.0, completed_at=101.5))

    snap = server._node_snapshot(store)
    assert [n["id"] for n in snap] == ["n:1", "n:2"]
    assert snap[0]["status"] == "complete" and snap[0]["elapsed"] == 1.5
    assert snap[1]["status"] == "pending" and snap[1]["skill"] == "formatter"
