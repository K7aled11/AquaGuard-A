"""Small UDP receiver used to validate the PC-to-ESP32 message contract."""
from __future__ import annotations

import argparse
import json
import socket
from typing import Any


def main() -> int:
    parser = argparse.ArgumentParser(description="Listen for AquaGuard JSON alert packets.")
    parser.add_argument("port", nargs="?", type=int, default=5005, help="UDP port (default: 5005)")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: all interfaces)")
    parser.add_argument("--once", action="store_true", help="Receive one packet and exit")
    parser.add_argument("--count", type=int, default=0, help="Receive this many packets then exit")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if args.count < 0:
        parser.error("--count cannot be negative")

    required = {"status", "track_id", "confidence", "x_norm", "y_norm", "timestamp"}
    target_count = 1 if args.once else args.count
    received = 0
    all_valid = True
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((args.host, args.port))
        print(f"Listening for AquaGuard alerts on UDP {args.host}:{args.port} (Ctrl+C to stop)...", flush=True)
        try:
            while True:
                data, address = sock.recvfrom(4096)
                try:
                    payload: Any = json.loads(data.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    print(json.dumps({"peer": address[0], "error": str(exc), "raw": data.hex()}), flush=True)
                    if args.once:
                        return 1
                    continue
                if not isinstance(payload, dict):
                    print(json.dumps({"peer": address[0], "error": "JSON packet is not an object"}), flush=True)
                    if args.once:
                        return 1
                    continue
                missing = sorted(required - payload.keys())
                packet = {"peer": address[0], "payload": payload}
                if missing:
                    all_valid = False
                    packet["missing_fields"] = missing
                print(json.dumps(packet, separators=(",", ":"), ensure_ascii=False), flush=True)
                received += 1
                if target_count and received >= target_count:
                    return 0 if all_valid else 1
        except KeyboardInterrupt:
            print("Stopped.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
