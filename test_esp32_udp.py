#!/usr/bin/env python3
"""Brief, confirmed pump-controller check over UDP broadcast (port 5005)."""
from __future__ import annotations

import argparse
import json
import socket
import sys
import time

COMMANDS = ("RIGHT", "LEFT", "FORWARD", "STOP")


def packet(command: str) -> bytes:
    return json.dumps({
        "status": "TEST",
        "command": command,
        "track_id": -1,
        "confidence": 1.0,
        "x_norm": 0.5,
        "y_norm": 0.5,
        "timestamp": time.time(),
    }).encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default="255.255.255.255", help="Broadcast IP; normally leave unchanged")
    parser.add_argument("--port", type=int, default=5005)
    parser.add_argument("--activate", action="store_true", help="Send short real pump commands; without this, only preview")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be in 1..65535")

    print(f"Target: UDP {args.target}:{args.port}")
    print("The ESP32 must be on the same 2.4 GHz hotspot and running the AquaGuard receiver.")
    print("Each test output is limited to 0.9 seconds in firmware; UDP commands require an ESP32 ACK.")
    if not args.activate:
        print("DRY RUN only. To activate the pumps, rerun with --activate and type RUN at the prompt.")
        print("Sequence:", " -> ".join(COMMANDS))
        return 0
    if input("Confirm the buoy is secured for a brief pump test. Type RUN: ").strip() != "RUN":
        print("Cancelled; no UDP packet sent.")
        return 1

    sent_count = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("0.0.0.0", 0))
        sock.settimeout(0.35)
        print(f"Laptop reply port: {sock.getsockname()[1]}")
        try:
            for command in COMMANDS:
                sock.sendto(packet(command), (args.target, args.port))
                sent_count += 1
                print(f"Sent TEST/{command}; waiting for ESP32 ACK...")
                raw, sender = sock.recvfrom(512)
                ack = json.loads(raw.decode("utf-8"))
                if ack.get("ack") is not True or ack.get("command") != command:
                    raise RuntimeError(f"Unexpected reply from {sender}: {ack!r}")
                print(f"ACK from {ack.get('device_ip', sender[0])}: {ack.get('status')}/{ack.get('command')}")
                time.sleep(0.40)
            print("PASS: ESP32 acknowledged RIGHT, LEFT, FORWARD and STOP.")
            return 0
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"FAIL: no valid acknowledgement or send error: {exc}", file=sys.stderr)
            return 2
        finally:
            if sent_count:
                try:
                    sock.sendto(packet("STOP"), (args.target, args.port))
                    print("Emergency STOP packet sent (delivery requires ESP32 ACK above).")
                except OSError as exc:
                    print(f"Could not send final STOP: {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
