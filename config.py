"""Runtime configuration for AquaGuard-AI.

Every setting can be overridden with an ``AQUAGUARD_*`` environment variable.
Recorded video remains the default; use ``main.py --source 0`` for a webcam.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Union

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_VIDEO_PATH = PROJECT_ROOT / "datasets" / "pool_videos" / "normal" / "pool_test.mp4"
VIDEO_PATH = Path(os.getenv("AQUAGUARD_VIDEO_PATH", str(DEFAULT_VIDEO_PATH)))
DEFAULT_DEMO_VIDEO = PROJECT_ROOT / "samples" / "pool_demo.mp4"
DEFAULT_SOURCE = os.getenv(
    "AQUAGUARD_VIDEO_PATH",
    str(DEFAULT_DEMO_VIDEO if DEFAULT_DEMO_VIDEO.is_file() else DEFAULT_VIDEO_PATH),
)

DEFAULT_MODEL_PATH = PROJECT_ROOT / "models" / "aquaguard_behavior_n_video.pt"
if not DEFAULT_MODEL_PATH.is_file():
    DEFAULT_MODEL_PATH = PROJECT_ROOT / "runs" / "detect" / "train-5" / "weights" / "best.pt"
MODEL_NAME = os.getenv("AQUAGUARD_MODEL", str(DEFAULT_MODEL_PATH))
PERSON_DETECTOR_MODEL = os.getenv("AQUAGUARD_PERSON_MODEL", "yolo11s.pt")
BEHAVIOR_INFERENCE_MODE = os.getenv("AQUAGUARD_BEHAVIOR_MODE", "frame").strip().lower()
if BEHAVIOR_INFERENCE_MODE not in {"crop", "frame"}:
    raise ValueError("AQUAGUARD_BEHAVIOR_MODE must be 'crop' or 'frame'")

DROWNING_CLASS_ID = 0
OUT_OF_WATER_CLASS_ID = 1
SWIMMING_CLASS_ID = 2
TARGET_CLASS_IDS = [DROWNING_CLASS_ID, OUT_OF_WATER_CLASS_ID, SWIMMING_CLASS_ID]
PERSON_CLASS_ID = DROWNING_CLASS_ID  # compatibility for the archived demo modules


def _env_float(name: str, default: float, *, low: float, high: float) -> float:
    value = float(os.getenv(name, str(default)))
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}; got {value}")
    return value


def _env_int(name: str, default: int, *, low: int, high: int) -> int:
    value = int(os.getenv(name, str(default)))
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}; got {value}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean (true/false); got {value!r}")


CONFIDENCE_THRESHOLD = _env_float("AQUAGUARD_PERSON_CONF", 0.15, low=0.01, high=1.0)
IOU_THRESHOLD = _env_float("AQUAGUARD_IOU", 0.50, low=0.01, high=1.0)
IMAGE_SIZE = _env_int("AQUAGUARD_IMAGE_SIZE", 960, low=160, high=4096)
BEHAVIOR_IMAGE_SIZE = _env_int("AQUAGUARD_BEHAVIOR_IMAGE_SIZE", 1280, low=96, high=1280)
RISK_DROWNING_MIN_CONFIDENCE = _env_float(
    "AQUAGUARD_DROWNING_MIN_CONFIDENCE", 0.30, low=0.01, high=1.0
)
DROWNING_CONFIRM_SECONDS = _env_float(
    "AQUAGUARD_DROWNING_CONFIRM_SECONDS", 0.4, low=0.1, high=10.0
)

TRACKER_CONFIG = os.getenv("AQUAGUARD_TRACKER", "botsort.yaml")
DEVICE: Union[int, str]
_device_env = os.getenv("AQUAGUARD_DEVICE")
if _device_env is None:
    try:
        import torch

        DEVICE = 0 if torch.cuda.is_available() else "cpu"
    except ImportError:
        DEVICE = "cpu"
else:
    _device_env = _device_env.strip()
    DEVICE = int(_device_env) if _device_env.isdigit() else _device_env

# UDP broadcast reaches ESP32 boards on the same Wi-Fi/hotspot without a fixed IP.
# Set AQUAGUARD_ESP32_IP to an explicit address only when broadcast is unavailable.
ESP32_IP = os.getenv("AQUAGUARD_ESP32_IP", "255.255.255.255")
ESP32_PORT = _env_int("AQUAGUARD_ESP32_PORT", 5005, low=1, high=65535)
ESP32_BROADCAST = ESP32_IP == "255.255.255.255" or ESP32_IP.endswith(".255")

SHOW_WINDOW = _env_bool("AQUAGUARD_SHOW_WINDOW", True)
SAVE_OUTPUT_VIDEO = _env_bool("AQUAGUARD_SAVE_VIDEO", True)
OUTPUT_DIR = Path(os.getenv("AQUAGUARD_OUTPUT_DIR", str(PROJECT_ROOT / "outputs")))
WINDOW_NAME = "AquaGuard-AI | Drowning Detection and Tracking"
