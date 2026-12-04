"""Legacy offline CSV analyzer.

The live application uses ``aquaguard.tracking`` and ``RiskMonitor``. This small
module remains only for old CSV files and examples; it is not a second runtime
alert path.
"""
from __future__ import annotations

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path
from typing import DefaultDict, Iterable, List, Sequence, Tuple

FPS = 25.0
STILL_SPEED_PX_PER_SEC = 15.0
STILL_SECONDS = 6.0
WINDOW = 12
REVERSAL_MIN = 5
MIN_MOVE_PX = 0.3
TrackPoint = Tuple[int, float, float]
TrackEvent = Tuple[int, str]


def load_tracks(path: str | Path) -> dict[int, list[TrackPoint]]:
    """Read legacy CSV rows with ``frame,id,x,y`` columns; skip malformed rows."""
    tracks: DefaultDict[int, list[TrackPoint]] = defaultdict(list)
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            try:
                tracks[int(row["id"])].append(
                    (int(row["frame"]), float(row["x"]), float(row["y"]))
                )
            except (KeyError, TypeError, ValueError):
                continue
    for points in tracks.values():
        points.sort(key=lambda point: point[0])
    return dict(tracks)


def smooth(points: Sequence[TrackPoint], k: int = 5) -> list[TrackPoint]:
    """Apply a centered moving average to x/y while preserving frame indexes."""
    if k < 1:
        raise ValueError("k must be positive")
    output: list[TrackPoint] = []
    radius = k // 2
    for index, (frame, _, _) in enumerate(points):
        segment = points[max(0, index - radius):min(len(points), index + radius + 1)]
        mean_x = sum(point[1] for point in segment) / len(segment)
        mean_y = sum(point[2] for point in segment) / len(segment)
        output.append((frame, mean_x, mean_y))
    return output


def analyze(
    points: Sequence[TrackPoint],
    *,
    fps: float = FPS,
    still_speed_px_per_sec: float = STILL_SPEED_PX_PER_SEC,
    still_seconds: float = STILL_SECONDS,
    window: int = WINDOW,
    reversal_min: int = REVERSAL_MIN,
    min_move_px: float = MIN_MOVE_PX,
) -> list[TrackEvent]:
    """Emit legacy ``still``/``erratic`` events from pixel-coordinate tracks."""
    if fps <= 0 or window < 2:
        raise ValueError("fps must be positive and window must be at least 2")
    filtered = smooth(points)
    events: list[TrackEvent] = []
    vectors: list[tuple[float, float, float]] = []
    still_start: int | None = None
    alerted = False

    for previous, current in zip(filtered, filtered[1:]):
        frame_1, x_1, y_1 = previous
        frame_2, x_2, y_2 = current
        dt = (frame_2 - frame_1) / fps
        if dt <= 0:
            continue
        dx, dy = x_2 - x_1, y_2 - y_1
        speed = math.hypot(dx, dy) / dt
        vectors.append((dx, dy, speed))

        if speed < still_speed_px_per_sec:
            if still_start is None:
                still_start = frame_1
            if not alerted and (frame_2 - still_start) / fps >= still_seconds:
                events.append((frame_2, "still"))
                alerted = True
        else:
            still_start = None

        recent = vectors[-window:]
        if len(recent) == window and not alerted:
            reversals = sum(
                1
                for first, second in zip(recent, recent[1:])
                if math.hypot(first[0], first[1]) > min_move_px
                and math.hypot(second[0], second[1]) > min_move_px
                and first[0] * second[0] + first[1] * second[1] < 0
            )
            average_speed = sum(vector[2] for vector in recent) / len(recent)
            if reversals >= reversal_min and average_speed > still_speed_px_per_sec:
                events.append((frame_2, "erratic"))
                alerted = True
    return events


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze a legacy frame,id,x,y track CSV.")
    parser.add_argument("csv_path", nargs="?", default="tracks.csv")
    parser.add_argument("--fps", type=float, default=FPS, help="Source video FPS")
    args = parser.parse_args()
    for track_id, points in load_tracks(args.csv_path).items():
        for frame, reason in analyze(points, fps=args.fps):
            print(f"ALERT id={track_id} frame={frame} time={frame / args.fps:.2f}s reason={reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
