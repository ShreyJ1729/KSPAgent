#!/usr/bin/env python3
"""Phase-1 milestone: prove the macOS Python krpc client can reach the kRPC
server running inside the CrossOver (Wine) KSP bottle.

Run AFTER: (1) kRPC installed into the CrossOver install via CKAN, (2) KSP
launched under CrossOver, (3) the in-game kRPC window's "Start server" clicked.

Usage:
    ksp/.venv/bin/python ksp/verify_bridge.py
"""
import sys

HOST = "127.0.0.1"
RPC_PORT = 50000
STREAM_PORT = 50001


def main() -> int:
    try:
        import krpc
    except Exception as e:  # pragma: no cover
        print(f"FAIL: could not import krpc client: {type(e).__name__}: {e}")
        return 2

    print(f"Connecting to kRPC at {HOST}:{RPC_PORT} (stream {STREAM_PORT}) ...")
    try:
        conn = krpc.connect(
            name="bridge-test",
            address=HOST,
            rpc_port=RPC_PORT,
            stream_port=STREAM_PORT,
        )
    except ConnectionRefusedError:
        print("FAIL: connection refused. Is KSP running AND the kRPC server started")
        print("      (in-game kRPC window -> 'Start server')? Wine should expose")
        print(f"      the server on host {HOST}; if not, check the kRPC bind address.")
        return 1
    except Exception as e:
        print(f"FAIL: {type(e).__name__}: {e}")
        print("      If this is a protobuf error, pin 'protobuf<3.21' in the venv.")
        return 1

    try:
        status = conn.krpc.get_status()
        print(f"OK: connected. kRPC server version = {status.version}")
        sc = conn.space_center
        try:
            v = sc.active_vessel
            print(f"OK: active vessel = {v.name!r}; situation = {v.situation}")
        except Exception:
            print("OK: connected at a scene with no active vessel "
                  "(main menu / KSC) — launch a craft to read flight telemetry.")
        print(f"OK: universal time = {sc.ut:.1f}")
        print("\nBRIDGE VERIFIED ✓  The Wine localhost bridge works.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
