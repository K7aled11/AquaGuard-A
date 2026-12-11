"""End-to-end test of the production UDP sender and the project's listener."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
PORT = 5005
EXPECTED = {"status", "track_id", "confidence", "x_norm", "y_norm", "timestamp"}


def main() -> int:
    os.environ["AQUAGUARD_ESP32_IP"] = "127.0.0.1"
    os.environ["AQUAGUARD_ESP32_PORT"] = str(PORT)
    listener = subprocess.Popen(
        [sys.executable, "-u", str(PROJECT_ROOT / "udp_listener.py"), str(PORT), "--host", "127.0.0.1", "--count", "2"],
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        time.sleep(0.25)
        if listener.poll() is not None:
            output, _ = listener.communicate()
            raise RuntimeError(f"UDP listener failed to start:\n{output}")

        # Import after the test host/port are set so the emitter uses localhost.
        from aquaguard.tracking import _send_esp32_alert

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            _send_esp32_alert(sender, 907, 0.361, 0.2576, 0.3461)
            _send_esp32_alert(sender, 907, 0.319, 0.2576, 0.3461, status="SUBMERGED")
        output, _ = listener.communicate(timeout=4)
        packets = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
        if len(packets) != 2:
            raise AssertionError(f"Listener printed no JSON record:\n{output}")
        for record, expected_status in zip(
            packets, ("CONFIRMED_DROWNING", "CONFIRMED_SUBMERGED")
        ):
            payload = record.get("payload")
            if not isinstance(payload, dict) or set(payload) != EXPECTED:
                raise AssertionError(f"Unexpected JSON schema: {payload!r}")
            if payload["status"] != expected_status or payload["track_id"] != 907:
                raise AssertionError(f"Unexpected alert identity: {payload!r}")
            if not all(isinstance(payload[key], (int, float)) for key in EXPECTED - {"status"}):
                raise AssertionError(f"Numeric fields have wrong types: {payload!r}")
            if not 0.0 <= payload["confidence"] <= 1.0 or not 0.0 <= payload["x_norm"] <= 1.0 or not 0.0 <= payload["y_norm"] <= 1.0:
                raise AssertionError(f"Normalized values are outside [0, 1]: {payload!r}")
        print("PASS PC UDP emitter -> udp_listener.py (confirmed drowning + submerged)")
        print("\n".join(json.dumps(record, indent=2) for record in packets))
        return 0
    finally:
        if listener.poll() is None:
            listener.terminate()
            listener.wait(timeout=3)


if __name__ == "__main__":
    raise SystemExit(main())
