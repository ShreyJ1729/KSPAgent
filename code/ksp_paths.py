"""Absolute paths to the played (CrossOver) KSP install. One source of
truth — if the install moves, change it here only."""
from pathlib import Path

KSP_ROOT = Path(
    "/Users/shrreyjoshi/Library/Application Support/CrossOver/Bottles/"
    "Kerbal Space Program/drive_c/Program Files (x86)/Steam/steamapps/"
    "common/Kerbal Space Program"
)
SAVE_NAME = "just messing around"
SAVE_SPH_DIR = KSP_ROOT / "saves" / SAVE_NAME / "Ships" / "SPH"

# The Coder always writes this craft; flight_tester launches it by name.
AGENT_CRAFT_NAME = "agent_craft"

# Pre-validated engine-variant templates shipped with the repo.
TEMPLATES_DIR = Path(__file__).parent / "ksp_templates"
ENGINE_TEMPLATES = {
    "wheesley": TEMPLATES_DIR / "jet_wheesley.craft",
    "panther": TEMPLATES_DIR / "jet_panther.craft",
    "whiplash": TEMPLATES_DIR / "jet_whiplash.craft",
}
