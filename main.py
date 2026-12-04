"""AquaGuard-AI command-line entry point for files, webcams and RTSP streams."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence, Union

from aquaguard.tracking import run_tracking
from config import (
    BEHAVIOR_INFERENCE_MODE,
    BEHAVIOR_IMAGE_SIZE,
    DEFAULT_SOURCE,
    DEVICE,
    DROWNING_CONFIRM_SECONDS,
    MODEL_NAME,
    PERSON_DETECTOR_MODEL,
    RISK_DROWNING_MIN_CONFIDENCE,
    SAVE_OUTPUT_VIDEO,
    SHOW_WINDOW,
)


def _source_value(value: str) -> Union[int, str, Path]:
    value = value.strip()
    if value.isdigit():
        return int(value)
    return value


def _device_value(value: str) -> Union[int, str]:
    value = value.strip()
    return int(value) if value.isdigit() else value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run AquaGuard-AI on a video or live camera stream.")
    parser.add_argument("--source", default=DEFAULT_SOURCE, help="Video path, webcam index (0), or RTSP URL (default: bundled 5-second pool sample)")
    parser.add_argument("--model", default=MODEL_NAME, help="AquaGuard behavior detector weights")
    parser.add_argument(
        "--person-model",
        default=PERSON_DETECTOR_MODEL,
        help="Person detector weights (default: yolo11s.pt)",
    )
    parser.add_argument("--device", default=str(DEVICE), help="CUDA index (0) or cpu")
    parser.add_argument(
        "--behavior-image-size",
        type=int,
        default=BEHAVIOR_IMAGE_SIZE,
        help=f"Inference image size for behavior detection (default: {BEHAVIOR_IMAGE_SIZE})",
    )
    parser.add_argument(
        "--behavior-mode",
        choices=("crop", "frame"),
        default=BEHAVIOR_INFERENCE_MODE,
        help=f"Behavior inference mode (default: {BEHAVIOR_INFERENCE_MODE})",
    )
    parser.add_argument("--output-video", type=Path, help="Optional annotated video output path")
    parser.add_argument("--max-frames", type=int, help="Optional finite frame limit for a live-camera smoke test")
    parser.add_argument("--sample-fps", type=float, help="Sample recorded video at this FPS; ignored for live sources")
    parser.add_argument(
        "--drowning-min-confidence",
        type=float,
        default=RISK_DROWNING_MIN_CONFIDENCE,
        help=f"Minimum classifier confidence required for a drowning vote (default: {RISK_DROWNING_MIN_CONFIDENCE:.2f})",
    )
    parser.add_argument(
        "--drowning-confirm-seconds",
        type=float,
        default=DROWNING_CONFIRM_SECONDS,
        help=f"Continuous evidence required before a drowning alert (default: {DROWNING_CONFIRM_SECONDS:g} seconds)",
    )
    parser.add_argument("--no-window", action="store_true", help="Run without an OpenCV display window")
    parser.add_argument("--no-save", action="store_true", help="Do not save an annotated video")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    source = _source_value(args.source)
    try:
        output = run_tracking(
            video_path=source,
            model_name=args.model,
            person_model_name=args.person_model,
            behavior_image_size=args.behavior_image_size,
            behavior_mode=args.behavior_mode,
            show_window=SHOW_WINDOW and not args.no_window,
            save_output=SAVE_OUTPUT_VIDEO and not args.no_save,
            output_video_path=args.output_video,
            device=_device_value(args.device),
            max_frames=args.max_frames,
            sample_fps=args.sample_fps,
            drowning_min_confidence=args.drowning_min_confidence,
            drowning_confirm_seconds=args.drowning_confirm_seconds,
        )
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"[AquaGuard error] {exc}")
        return 2
    if output is not None:
        print(f"[AquaGuard output] {output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
