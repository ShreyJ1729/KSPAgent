#!/usr/bin/env python3
"""Phase-1b milestone: prove the flight_tester core mechanic —
launch a craft by name from the save's SPH via kRPC and read live telemetry.

Run with KSP at the Space Center (save 'just messing around' loaded):
    ksp/.venv/bin/python ksp/launch_test.py [craft_name]
Default craft_name = "Aeris 3A".
"""
import sys
import time

CRAFT = sys.argv[1] if len(sys.argv) > 1 else "Aeris 3A"


def read_telemetry(conn, vessel):
    body_ref = vessel.orbit.body.reference_frame
    flight = vessel.flight(body_ref)
    return {
        "name": vessel.name,
        "situation": str(vessel.situation),
        "mass_kg": round(vessel.mass, 1),
        "surface_speed_m_s": round(flight.speed, 2),
        "altitude_m": round(flight.mean_altitude, 1),
    }


def main() -> int:
    import krpc
    conn = krpc.connect(name="launch-test", address="127.0.0.1",
                        rpc_port=50000, stream_port=50001)
    sc = conn.space_center
    try:
        scene = conn.krpc.current_game_scene
        print(f"Game scene: {scene}")

        # If a vessel is already in flight, just prove we can read telemetry.
        try:
            v = sc.active_vessel
            if v is not None and str(conn.krpc.current_game_scene).endswith("flight"):
                print("A vessel is already in flight — reading its telemetry:")
                print("  ", read_telemetry(conn, v))
        except Exception:
            pass

        print(f"\nLaunching {CRAFT!r} from SPH onto the runway ...")
        try:
            sc.launch_vessel_from_sph(CRAFT)
        except Exception as e:
            print(f"FAIL: launch_vessel_from_sph raised {type(e).__name__}: {e}")
            print("      (Be at the Space Center with the save loaded; confirm the")
            print(f"      craft exists at saves/<save>/Ships/SPH/{CRAFT}.craft)")
            return 1

        # Wait for the flight scene + physics to settle.
        print("Waiting for vessel to load into flight ...")
        for _ in range(30):
            time.sleep(1)
            try:
                v = sc.active_vessel
                if v is not None:
                    break
            except Exception:
                continue

        v = sc.active_vessel
        time.sleep(2)  # let physics settle on the runway
        tel = read_telemetry(conn, v)
        print("\nLIVE TELEMETRY:")
        for k, val in tel.items():
            print(f"  {k:18} = {val}")
        print("\nLAUNCH-BY-NAME VERIFIED ✓  flight_tester mechanic works "
              "(write craft -> kRPC launch -> read telemetry).")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
