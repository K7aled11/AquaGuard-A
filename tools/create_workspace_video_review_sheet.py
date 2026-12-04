"""Build a visual index of every video under datasets/ and outputs/."""
from __future__ import annotations

import csv
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "outputs" / "workspace_video_inventory.csv"
OUTPUT = ROOT / "outputs" / "workspace_video_review_sheet.jpg"
CELL_W = 340
IMAGE_H = 180
LABEL_H = 54
COLUMNS = 4


def thumbnail(path: Path) -> np.ndarray:
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        return np.zeros((IMAGE_H, CELL_W, 3), dtype=np.uint8)
    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if frame_count > 0:
        capture.set(cv2.CAP_PROP_POS_FRAMES, frame_count // 2)
    ok, frame = capture.read()
    capture.release()
    if not ok or frame is None:
        return np.zeros((IMAGE_H, CELL_W, 3), dtype=np.uint8)
    return cv2.resize(frame, (CELL_W, IMAGE_H), interpolation=cv2.INTER_AREA)


def main() -> int:
    if not INVENTORY.is_file():
        raise FileNotFoundError(f"Run audit_workspace_videos.py first: {INVENTORY}")
    with INVENTORY.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise RuntimeError("Video inventory is empty")

    cell_h = IMAGE_H + LABEL_H
    row_count = (len(rows) + COLUMNS - 1) // COLUMNS
    sheet = np.full((row_count * cell_h, COLUMNS * CELL_W, 3), 28, dtype=np.uint8)

    for index, row in enumerate(rows):
        path = ROOT / Path(row["path"])
        col, line = index % COLUMNS, index // COLUMNS
        x, y = col * CELL_W, line * cell_h
        image = thumbnail(path)
        sheet[y : y + IMAGE_H, x : x + CELL_W] = image
        label = f"{index + 1:02d} {path.name}"
        relative = row["path"]
        if len(relative) > 45:
            relative = "..." + relative[-42:]
        cv2.putText(sheet, label[:47], (x + 6, y + IMAGE_H + 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.43, (235, 235, 235), 1, cv2.LINE_AA)
        cv2.putText(sheet, relative, (x + 6, y + IMAGE_H + 43),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.36, (170, 210, 230), 1, cv2.LINE_AA)
        if row.get("readable", "True").lower() != "true":
            cv2.putText(sheet, "UNREADABLE", (x + 8, y + 24),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2, cv2.LINE_AA)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(OUTPUT), sheet):
        raise RuntimeError(f"Could not write review sheet: {OUTPUT}")
    print(f"videos={len(rows)} sheet={OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
