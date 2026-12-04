"""Convert downloaded, XML-annotated Lifeguard Rescue snippets to YOLO data.

The source manifest and matching XML files must already be in
datasets/pool_videos/lifeguard_labeled/{metadata,annotations}; source MP4s are
in source_videos/. This script never downloads files and never edits roboflow_data.
"""
from __future__ import annotations

import csv
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import cv2


ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "datasets" / "pool_videos" / "lifeguard_labeled"
MANIFEST = DATA_ROOT / "metadata" / "datalist.csv"
ANNOTATIONS = DATA_ROOT / "annotations"
SOURCES = DATA_ROOT / "source_videos"
OUTPUT = DATA_ROOT / "yolo_dataset"
FPS = 30.0
CLASS_ID = {"drown": 0, "swim": 2}

# Keep every snippet from a source video in the same split to avoid frame leakage.
VALID_SOURCE_IDS = {"PuAfTA2wf7o"}
TEST_SOURCE_IDS = {"9uJazpj9xPw"}
ALLOWED_SOURCE_IDS = {
    "lvS0S6X3_xc", "vm1SOtbe-JE", "9uJazpj9xPw", "PuAfTA2wf7o",
}


def _snippet_stem(row: list[str]) -> str:
    video_id, start, end, x, y, width, _ = row
    parts = [
        video_id,
        start[:-3].replace(":", "-"),
        end[:-3].replace(":", "-"),
        x[:-2].replace(".", "-"),
        y[:-2].replace(".", "-"),
        width[:-2].replace(".", "-"),
    ]
    return f"{parts[0]}_{parts[1]}--{parts[2]}_{parts[3]}--{parts[4]}--{parts[5]}"


def _source_path(video_id: str) -> Path:
    matches = list(SOURCES.glob(f"{video_id}.*"))
    if not matches:
        raise FileNotFoundError(f"Downloaded source video missing: {video_id}")
    return matches[0]


def _normal_box(box: ET.Element, width: int, height: int) -> tuple[int, str] | None:
    label = box.get("label", "").lower()
    if label not in CLASS_ID:
        return None
    x1 = max(0.0, min(float(width), float(box.get("xtl", "0"))))
    y1 = max(0.0, min(float(height), float(box.get("ytl", "0"))))
    x2 = max(0.0, min(float(width), float(box.get("xbr", "0"))))
    y2 = max(0.0, min(float(height), float(box.get("ybr", "0"))))
    if x2 <= x1 or y2 <= y1:
        return None
    xc, yc = (x1 + x2) / (2 * width), (y1 + y2) / (2 * height)
    bw, bh = (x2 - x1) / width, (y2 - y1) / height
    return CLASS_ID[label], f"{xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}"


def convert_snippet(row: list[str]) -> tuple[str, Counter[str], int]:
    video_id, start_s, end_s, x, y, rel_width, keep = row
    if keep.lower() != "y" or video_id not in ALLOWED_SOURCE_IDS:
        return "skipped", Counter(), 0

    stem = _snippet_stem(row)
    xml_path = ANNOTATIONS / f"{stem}.xml"
    if not xml_path.is_file():
        raise FileNotFoundError(f"Annotation file missing: {xml_path}")
    xml_root = ET.parse(xml_path).getroot()
    images = xml_root.findall("image")
    if not images:
        raise ValueError(f"No frame annotations in {xml_path}")

    source_path = _source_path(video_id)
    capture = cv2.VideoCapture(str(source_path))
    if not capture.isOpened():
        raise RuntimeError(f"Could not open source: {source_path}")
    source_w = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    source_h = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    source_fps = capture.get(cv2.CAP_PROP_FPS) or FPS

    crop_size = min(int(float(rel_width) * source_h), source_w, source_h)
    left = min(max(0, int(float(x) * source_w)), source_w - crop_size)
    top = min(max(0, int(float(y) * source_h)), source_h - crop_size)
    def seconds(value: str) -> float:
        hh, mm, ss = value.split(":")
        return int(hh) * 3600 + int(mm) * 60 + float(ss)

    start_time, end_time = seconds(start_s), seconds(end_s)
    capture.set(cv2.CAP_PROP_POS_MSEC, start_time * 1000)

    split = "test" if video_id in TEST_SOURCE_IDS else "valid" if video_id in VALID_SOURCE_IDS else "train"
    # Remove only files previously generated for this exact snippet, so reruns
    # can move a source between splits without leaving a duplicate behind.
    for previous_split in ("train", "valid", "test"):
        for kind, suffix in (("images", ".jpg"), ("labels", ".txt")):
            previous_dir = OUTPUT / kind / previous_split
            if previous_dir.exists():
                for previous_file in previous_dir.glob(f"{stem}_*{suffix}"):
                    previous_file.unlink()
    image_dir = OUTPUT / "images" / split
    label_dir = OUTPUT / "labels" / split
    image_dir.mkdir(parents=True, exist_ok=True)
    label_dir.mkdir(parents=True, exist_ok=True)

    class_counts: Counter[str] = Counter()
    frames_written = 0
    image_index = 0
    while image_index < len(images):
        ok, frame = capture.read()
        if not ok:
            break
        media_time = start_time + image_index / FPS
        if media_time > end_time:
            break
        crop = frame[top : top + crop_size, left : left + crop_size]
        if crop.size == 0:
            break
        crop = cv2.resize(crop, (224, 224), interpolation=cv2.INTER_AREA)
        image = images[image_index]
        frame_stem = f"{stem}_{image_index:06d}"
        cv2.imwrite(str(image_dir / f"{frame_stem}.jpg"), crop, [cv2.IMWRITE_JPEG_QUALITY, 95])

        lines = []
        for box in image.findall("box"):
            normalized = _normal_box(box, 224, 224)
            if normalized is None:
                continue
            class_id, coords = normalized
            lines.append(f"{class_id} {coords}")
            class_counts[box.get("label", "?").lower()] += 1
        (label_dir / f"{frame_stem}.txt").write_text("\n".join(lines), encoding="utf-8")
        frames_written += 1
        image_index += 1

    capture.release()
    return split, class_counts, frames_written


def main() -> None:
    if not MANIFEST.is_file():
        raise FileNotFoundError(f"Manifest not found: {MANIFEST}")
    all_rows = list(csv.reader(MANIFEST.open(encoding="utf-8", newline="")))
    totals: Counter[str] = Counter()
    written = 0
    selected = 0
    for row in all_rows:
        if len(row) != 7 or row[0] not in ALLOWED_SOURCE_IDS or row[-1].lower() != "y":
            continue
        split, counts, count = convert_snippet(row)
        selected += 1
        totals.update(counts)
        written += count
        print(f"{split}: {_snippet_stem(row)} frames={count} labels={dict(counts)}")

    video_yaml = (
        f"path: {OUTPUT.as_posix()}\n"
        "train: images/train\n"
        "val: images/valid\n"
        "test: images/test\n"
        "nc: 3\n"
        "names: ['Drowning', 'Person out of water', 'Swimming']\n"
    )
    (OUTPUT / "data.yaml").write_text(video_yaml, encoding="utf-8")
    combined_yaml = (
        f"path: {ROOT.as_posix()}\n"
        "train:\n"
        "  - roboflow_data/train/images\n"
        "  - datasets/pool_videos/lifeguard_labeled/yolo_dataset/images/train\n"
        "val:\n"
        "  - roboflow_data/valid/images\n"
        "  - datasets/pool_videos/lifeguard_labeled/yolo_dataset/images/valid\n"
        "test:\n"
        "  - roboflow_data/test/images\n"
        "  - datasets/pool_videos/lifeguard_labeled/yolo_dataset/images/test\n"
        "nc: 3\n"
        "names: ['Drowning', 'Person out of water', 'Swimming']\n"
    )
    (DATA_ROOT / "combined_data.yaml").write_text(combined_yaml, encoding="utf-8")
    print(f"selected_snippets={selected} frames={written} boxes={dict(totals)}")
    print(f"dataset_yaml={OUTPUT / 'data.yaml'}")
    print(f"combined_dataset_yaml={DATA_ROOT / 'combined_data.yaml'}")


if __name__ == "__main__":
    main()
