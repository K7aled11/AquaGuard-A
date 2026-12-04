"""Check that the ESP32 receiver accepts the default PC alert confidence."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import RISK_DROWNING_MIN_CONFIDENCE  # noqa: E402


def main() -> int:
    source = (ROOT / "esp32_rescue_buoy.ino").read_text(encoding="utf-8")
    match = re.search(
        r"constexpr\s+float\s+MIN_ALERT_CONFIDENCE\s*=\s*([0-9.]+)f\s*;",
        source,
    )
    if match is None:
        raise AssertionError("ESP32 MIN_ALERT_CONFIDENCE constant was not found")
    firmware_threshold = float(match.group(1))
    if abs(firmware_threshold - RISK_DROWNING_MIN_CONFIDENCE) > 1e-6:
        raise AssertionError(
            f"ESP32 threshold {firmware_threshold} does not match PC default "
            f"{RISK_DROWNING_MIN_CONFIDENCE}"
        )
    for confidence in (0.361, 0.319):
        if confidence < firmware_threshold:
            raise AssertionError(
                f"Observed model confidence {confidence} would be rejected by the ESP32"
            )
    for status in ("DROWNING", "SUBMERGED"):
        if f'"{status}"' not in source:
            raise AssertionError(f"ESP32 receiver does not handle {status}")
    if "PACKET_TIMEOUT_MS" not in source or "stopMotors();" not in source:
        raise AssertionError("ESP32 motor stop timeout is missing")
    print(
        "PASS ESP32 accepts the PC default alert threshold "
        f"({firmware_threshold:.2f}) and keeps the packet timeout stop"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
