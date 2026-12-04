"""Run AquaGuard on all raw dataset videos plus the standalone output test clips.

Rendered outputs are inventoried/reviewed but not fed back into the model because
burned-in detections and dashboard text contaminate a second inference pass.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path
import sys
from typing import Any

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aquaguard import tracking
from aquaguard.tracking import FRAME_DROWN_CONF_MIN

VIDEO_SUFFIXES = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
OUTPUT_ONLY_SOURCE_CLIPS = (
    ROOT / "outputs" / "commons_crowd_stress_test.mp4",
    ROOT / "outputs" / "commons_pool_2019_test.mp4",
)
DEFAULT_MODEL = ROOT / "runs" / "detect" / "train-5" / "weights" / "best.pt"


def video_duration(path: Path) -> tuple[float, int, float]:
    capture = cv2.VideoCapture(str(path))
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    capture.release()
    return (frames / fps if fps > 0 else 0.0, frames, fps)


def count_csv(path: Path, field: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    if not path.is_file():
        return counts
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            counts[row.get(field, "")] += 1
    return counts


def run_one(video: Path, model: Path, sample_fps: float, output_dir: Path) -> dict[str, Any]:
    relative = video.relative_to(ROOT).as_posix()
    duration, source_frames, source_fps = video_duration(video)
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / f"aquaguard_{video.stem}_tracked.mp4"
    result: dict[str, Any] = {
        "source": relative,
        "duration_s": round(duration, 3),
        "source_frames": source_frames,
        "source_fps": round(source_fps, 3),
        "sample_fps": sample_fps,
        "drowning_min_confidence": FRAME_DROWN_CONF_MIN,
        "model": model.relative_to(ROOT).as_posix() if model.is_relative_to(ROOT) else str(model),
        "status": "error",
        "error": "",
        "output_video": output.relative_to(ROOT).as_posix(),
        "track_observations": 0,
        "track_ids": 0,
        "processed_frames": 0,
        "potential_risk_observations": 0,
        "drowning_observations": 0,
        "swimming_observations": 0,
        "out_of_water_observations": 0,
        "confirmed_drowning_observations": 0,
        "drowning_packets": 0,
        "submerged_packets": 0,
    }
    try:
        tracking.OUTPUT_DIR = output_dir
        tracking.run_tracking(
            video_path=video,
            model_name=str(model),
            show_window=False,
            save_output=True,
            output_video_path=output,
            sample_fps=sample_fps,
        )
        with (output_dir / f"{video.stem}_tracks.csv").open(
            newline="", encoding="utf-8-sig"
        ) as handle:
            tracks = list(csv.DictReader(handle))
        class_counts = Counter(row.get("class", "") for row in tracks)
        risk_counts = Counter(row.get("risk_status", "") for row in tracks)
        alerts = count_csv(output_dir / f"{video.stem}_alerts.csv", "status")
        output_meta = video_duration(output)
        result.update(
            status="ok",
            track_observations=len(tracks),
            track_ids=len({row.get("id", "") for row in tracks}),
            processed_frames=output_meta[1],
            potential_risk_observations=class_counts.get("Potential Risk", 0),
            drowning_observations=class_counts.get("Drowning", 0),
            swimming_observations=class_counts.get("Swimming", 0),
            out_of_water_observations=class_counts.get("Out of Water", 0),
            confirmed_drowning_observations=risk_counts.get("CONFIRMED_DROWNING", 0),
            drowning_packets=alerts.get("DROWNING", 0),
            submerged_packets=alerts.get("SUBMERGED", 0),
        )
    except Exception as exc:  # preserve failures in the audit and continue through the list
        result["error"] = f"{type(exc).__name__}: {exc}"
        print(f"FAILED {relative}: {result['error']}", flush=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Stress-test all raw workspace pool videos.")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--sample-fps", type=float, default=5.0)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "outputs" / "benchmark_train5",
        help="Directory for per-video MP4/CSV artifacts",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "outputs" / "workspace_video_benchmark_train5.csv",
        help="Summary CSV destination",
    )
    parser.add_argument("--limit", type=int, help="Optional input limit for a quick smoke run")
    args = parser.parse_args()
    model = args.model if args.model.is_absolute() else ROOT / args.model
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    report = args.report if args.report.is_absolute() else ROOT / args.report
    if not model.is_file():
        parser.error(f"model weights not found: {model}")
    if args.sample_fps <= 0:
        parser.error("--sample-fps must be positive")

    videos = sorted(
        (path for path in (ROOT / "datasets").rglob("*") if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES),
        key=lambda path: video_duration(path)[0],
    )
    videos.extend(path for path in OUTPUT_ONLY_SOURCE_CLIPS if path.is_file())
    if args.limit is not None:
        videos = videos[:max(0, args.limit)]

    print(f"Benchmarking {len(videos)} source clips at {args.sample_fps:g} processed FPS.", flush=True)
    rows: list[dict[str, Any]] = []
    for index, video in enumerate(videos, start=1):
        print(f"\n[{index}/{len(videos)}] {video.relative_to(ROOT).as_posix()}", flush=True)
        row = run_one(video, model, args.sample_fps, output_dir)
        rows.append(row)
        print(
            f"status={row['status']} tracks={row['track_observations']} "
            f"risk={row['potential_risk_observations']} confirmed={row['drowning_packets']} "
            f"submerged={row['submerged_packets']}",
            flush=True,
        )

    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else [])
        writer.writeheader()
        writer.writerows(rows)
    failures = sum(row["status"] != "ok" for row in rows)
    print(f"\nWrote {report}; completed={len(rows) - failures}/{len(rows)}; failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
