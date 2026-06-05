# code/dashboard/ — realtime Mission-Control dashboard for the KSP agent.
# Additive only: reads the state flow.py already persists (graph.json +
# nodes/*.json) and the telemetry stream ksp_runtime writes. The orchestration
# engine (flow.py / recovery.py / sandbox.py / persistence.py) is not modified.
