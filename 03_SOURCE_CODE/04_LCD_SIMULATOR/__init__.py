"""Sony ILCE-7C Offline 640x480 LCD Interactive Simulator (Phase 20 / Dec 29 Candidate).

GOVERNANCE INVARIANTS (HARD):
- COLOR DESIGN FREEZE: ACTIVE
- FIRMWARE ENGINEERING: FROZEN
- REAL CAMERA DEPLOYMENT: NO-GO
- isp_sync_gate = 0

Offline PC simulation ONLY. Zero camera USB/MTP, zero firmware writers,
zero sidecar writes to source photo directories.
"""
from __future__ import annotations

from pathlib import Path

SIMULATOR_NAME = "Sony ILCE-7C Offline LCD Simulator"
SIMULATOR_VERSION = "20.2.0-dec29-rc2-offline"

# Mandatory Governance Constants
COLOR_DESIGN_FREEZE = "ACTIVE"
FIRMWARE_ENGINEERING = "FROZEN"
REAL_CAMERA_DEPLOYMENT = "NO-GO"
ISP_SYNC_GATE = 0

# Simulator capability declaration (offline PC simulator only; NOT camera body NVRAM)
SIMULATOR_CAPABILITIES: tuple[str, ...] = (
    "lut_import",
    "two_phase_import",
    "rollback",
    "snapshot",
    "processing_jobs",
    "render_liveview_jpeg",
    "resource_stats",
    "state_recovery",
)
STATE_RECOVERY_BOUNDARY_NOTE = (
    "OFFLINE_APP_STATE_RECOVERY_ONLY_NOT_REAL_ILCE_7C_BODY_NVRAM_RECOVERY"
)

# Clean-room FW profile metadata schema concept (AlphaPrism-dev/devices MIT @ 18854585 - identity only, NO USB deployer)
TARGET_DEVICE_PROFILE: dict[str, object] = {
    "model": "ILCE-7C",
    "fw_version": "2.03",
    "internal_build": "8.2.7.6 (reference record only)",
    "evidence_status": "OFFLINE_SIMULATOR_ONLY",
    "deploy_gate": "NO-GO",
    "isp_sync_gate": ISP_SYNC_GATE,
    "lcd_spec": "3.0-type 4:3 (921,600 RGB dots = 640x480 px)",
}

# Physical ILCE-7C LCD pixel geometry (exact 4:3 canvas + centered 3:2 viewport)
LCD_W = 640
LCD_H = 480
LV_W = 640
LV_H = 426  # exact floor of 640 / (3/2) = 426.67 -> aspect 1.5023 (0.15% delta)
TOP_BAR_H = (LCD_H - LV_H) // 2  # 27 px
BOT_BAR_H = LCD_H - LV_H - TOP_BAR_H  # 27 px
LV_Y0 = TOP_BAR_H
LV_Y1 = TOP_BAR_H + LV_H

# Exact frozen defaults (NO double attenuation: Lightroom CLEAR v5.1 @ 100% == JPEG Engine 75%)
FROZEN_DEFAULT_STRENGTH_PCT: dict[str, int] = {
    "stock": 0,
    "clear_v5": 75,
    "fl_v5": 100,
}

LOOK_ORDER: tuple[str, ...] = ("stock", "clear_v5", "fl_v5")

# Clean 7-bit English ASCII descriptions for 640x480 LCD font compatibility
LOOK_DISPLAY_META: dict[str, dict[str, str]] = {
    "stock": {
        "short": "STOCK",
        "title": "ORIGINAL (STOCK)",
        "badge": "ORIGINAL (STOCK)",
        "desc": "Camera stock | 0% transform",
    },
    "clear_v5": {
        "short": "CLEAR v5.1",
        "title": "HOANG CLEAR v5.1",
        "badge": "HOANG CLEAR 75%",
        "desc": "Commercial | JPEG 75% (=LR 100%)",
    },
    "fl_v5": {
        "short": "FL Soft Film",
        "title": "HOANG FL Soft Film",
        "badge": "HOANG FL 100%",
        "desc": "Soft film | 100% (JPEG-only)",
    },
}

# Exact 9 approved screens (matching 02_LCD_MOCKUPS/MOCKUP_MANIFEST.json)
SCREEN_IDS: tuple[str, ...] = ("01", "01b", "02", "03", "04", "05", "06", "07", "08")

SIM_DIR = Path(__file__).resolve().parent
REPO_ROOT = SIM_DIR.parents[0]
DEFAULT_SESSION_OUTPUT_DIR = SIM_DIR / "session_output"
DEFAULT_SAMPLE_DIR = (
    REPO_ROOT.parent.parent / "work" / "PHASE17B_RAW_ACCEPTANCE" / "ooc_jpegs"
)
