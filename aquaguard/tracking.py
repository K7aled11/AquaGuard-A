from __future__ import annotations

import csv
import json
import re
import socket
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import urlsplit

import cv2
import numpy as np
from ultralytics import YOLO

from aquaguard.frame_source import LatestFrameReader
from risk_engine import Det, MonitorSettings, RiskMonitor
from config import (
    BEHAVIOR_IMAGE_SIZE,
    BEHAVIOR_INFERENCE_MODE,
    CONFIDENCE_THRESHOLD,
    DROWNING_CONFIRM_SECONDS,
    DEVICE,
    DROWNING_CLASS_ID,
    ESP32_BROADCAST,
    ESP32_IP,
    ESP32_PORT,
    IMAGE_SIZE,
    IOU_THRESHOLD,
    MODEL_NAME,
    OUT_OF_WATER_CLASS_ID,
    OUTPUT_DIR,
    PERSON_DETECTOR_MODEL,
    RISK_DROWNING_MIN_CONFIDENCE,
    SAVE_OUTPUT_VIDEO,
    SHOW_WINDOW,
    SWIMMING_CLASS_ID,
    TRACKER_CONFIG,
    VIDEO_PATH,
    WINDOW_NAME,
)

# Active risk policy defaults. Validation is still limited by the available labels.
RISK_WINDOW_SECONDS = 2.0
RISK_CONFIRM_SECONDS = DROWNING_CONFIRM_SECONDS
FRAME_DROWN_CONF_MIN = RISK_DROWNING_MIN_CONFIDENCE
SUBMERSION_CONFIRM_SECONDS = 0.5
SUBMERSION_LATCH_SECONDS = 3.5
ESP32_RESEND_SECONDS = 1.0
CAMERA_FLOW_MIN_POINTS = 8

CLASS_LABELS: Dict[int, str] = {
    DROWNING_CLASS_ID: "Drowning",
    OUT_OF_WATER_CLASS_ID: "Out of Water",
    SWIMMING_CLASS_ID: "Swimming",
}

CLASS_COLORS: Dict[str, Tuple[int, int, int]] = {
    "Drowning": (0, 0, 255),
    "Potential Risk": (0, 180, 255),
    "Out of Water": (0, 215, 255),
    "Swimming": (0, 220, 0),
}


def _source_stem(source: Union[str, int]) -> str:
    """Return a filesystem-safe source label without leaking RTSP credentials."""
    if isinstance(source, int):
        return f"camera_{source}"
    if source.lower().startswith(("rtsp://", "http://", "https://")):
        parsed = urlsplit(source)
        host = parsed.hostname or "stream"
        port = f"_{parsed.port}" if parsed.port else ""
        path_stem = Path(parsed.path).stem
        raw = f"{parsed.scheme}_{host}{port}_{path_stem}" if path_stem else f"{parsed.scheme}_{host}{port}"
    else:
        raw = Path(source.split("?", 1)[0]).stem or "video"
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._-") or "video"


def _extract_person_crops(
    frame: np.ndarray, boxes: np.ndarray, pad_ratio: float = 0.45
) -> List[np.ndarray]:
    """Crop each person with wide water-surface context (45% padding) to preserve posture cues."""
    h, w = frame.shape[:2]
    crops: List[np.ndarray] = []
    for box in boxes:
        x1, y1, x2, y2 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
        px = (x2 - x1) * pad_ratio
        py = (y2 - y1) * pad_ratio

        cx1, cy1 = max(0, int(x1 - px)), max(0, int(y1 - py))
        cx2, cy2 = min(w, int(x2 + px)), min(h, int(y2 + py))

        if cx2 <= cx1 or cy2 <= cy1:
            crops.append(np.zeros((64, 64, 3), dtype=np.uint8))
        else:
            crops.append(frame[cy1:cy2, cx1:cx2])
    return crops


def _associate_behavior_detections(
    person_boxes: np.ndarray,
    behavior_boxes: np.ndarray,
    behavior_classes: np.ndarray,
    behavior_confidences: np.ndarray,
) -> List[Optional[Tuple[int, float]]]:
    """Assign each full-frame behavior detection to its best overlapping person box."""
    assignments: List[List[Tuple[int, float]]] = [[] for _ in range(len(person_boxes))]
    if len(person_boxes) == 0 or len(behavior_boxes) == 0:
        return [None] * len(person_boxes)

    for behavior_box, class_id, confidence in zip(
        behavior_boxes, behavior_classes, behavior_confidences
    ):
        bx1, by1, bx2, by2 = (float(value) for value in behavior_box[:4])
        behavior_area = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
        if behavior_area <= 0:
            continue
        cx, cy = (bx1 + bx2) / 2.0, (by1 + by2) / 2.0
        best_index: Optional[int] = None
        best_score = -1.0
        for index, person_box in enumerate(person_boxes):
            px1, py1, px2, py2 = (float(value) for value in person_box[:4])
            ix1, iy1 = max(bx1, px1), max(by1, py1)
            ix2, iy2 = min(bx2, px2), min(by2, py2)
            intersection = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            person_area = max(0.0, px2 - px1) * max(0.0, py2 - py1)
            union = behavior_area + person_area - intersection
            iou = intersection / union if union > 0 else 0.0
            coverage = intersection / behavior_area
            center_inside = px1 <= cx <= px2 and py1 <= cy <= py2
            if not center_inside and coverage < 0.5 and iou < 0.05:
                continue
            score = coverage + iou + (0.25 if center_inside else 0.0)
            if score > best_score:
                best_index, best_score = index, score
        if best_index is not None:
            assignments[best_index].append((int(class_id), float(confidence)))

    return [max(items, key=lambda item: item[1]) if items else None for items in assignments]


def _is_pool_water(frame: np.ndarray, cx: float, cy: float, radius: int = 28) -> bool:
    """Verify via HSV color space that the coordinates lie inside pool water."""
    h, w = frame.shape[:2]
    x1, y1 = max(0, int(cx - radius)), max(0, int(cy - radius))
    x2, y2 = min(w, int(cx + radius)), min(h, int(cy + radius))
    if x2 <= x1 or y2 <= y1:
        return False

    patch = frame[y1:y2, x1:x2]
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(
        hsv,
        np.array([80, 45, 40], dtype=np.uint8),
        np.array([130, 255, 255], dtype=np.uint8),
    )
    return (float(np.count_nonzero(mask)) / float(mask.size)) >= 0.45


def _estimate_camera_translation(
    prev_gray: np.ndarray,
    gray: np.ndarray,
    person_boxes: np.ndarray,
) -> Tuple[float, float]:
    """Estimate global camera translation from background optical flow.

    Person regions are masked so swimmers do not become the camera-motion estimate.
    The median displacement rejects waves and isolated moving objects.
    """
    mask = np.full(prev_gray.shape, 255, dtype=np.uint8)
    height, width = prev_gray.shape[:2]
    for box in person_boxes:
        x1, y1, x2, y2 = (float(value) for value in box[:4])
        pad_x = (x2 - x1) * 0.20
        pad_y = (y2 - y1) * 0.20
        cv2.rectangle(
            mask,
            (max(0, int(x1 - pad_x)), max(0, int(y1 - pad_y))),
            (min(width - 1, int(x2 + pad_x)), min(height - 1, int(y2 + pad_y))),
            0,
            thickness=-1,
        )

    points = cv2.goodFeaturesToTrack(
        prev_gray,
        maxCorners=220,
        qualityLevel=0.01,
        minDistance=8,
        blockSize=7,
        mask=mask,
    )
    if points is None or len(points) < CAMERA_FLOW_MIN_POINTS:
        return 0.0, 0.0

    next_points, status, _ = cv2.calcOpticalFlowPyrLK(
        prev_gray,
        gray,
        points,
        np.empty_like(points),
        winSize=(21, 21),
        maxLevel=3,
        flags=0,
    )
    if next_points is None or status is None:
        return 0.0, 0.0

    point_array = np.asarray(points, dtype=np.float32).reshape(-1, 2)
    next_array = np.asarray(next_points, dtype=np.float32).reshape(-1, 2)
    valid = np.asarray(status).reshape(-1).astype(bool)
    delta = next_array[valid] - point_array[valid]
    if len(delta) < CAMERA_FLOW_MIN_POINTS:
        return 0.0, 0.0
    magnitude = np.linalg.norm(delta, axis=1)
    keep = (magnitude >= 0.15) & (magnitude <= max(20.0, min(width, height) * 0.20))
    delta = delta[keep]
    if len(delta) < CAMERA_FLOW_MIN_POINTS:
        return 0.0, 0.0

    center = np.median(delta, axis=0)
    residual = np.linalg.norm(delta - center, axis=1)
    mad = float(np.median(residual))
    inliers = delta[residual <= max(1.5, 3.0 * mad)]
    if len(inliers) < CAMERA_FLOW_MIN_POINTS:
        return 0.0, 0.0
    motion = np.median(inliers, axis=0)
    return float(motion[0]), float(motion[1])


def _draw_dashboard(
    frame: np.ndarray,
    frame_number: int,
    counts: Dict[str, int],
    active_alerts: int,
    submerged_alerts: int,
    elapsed: float,
    udp_status: str,
) -> None:
    fps = frame_number / elapsed if elapsed > 0 else 0.0
    total_alerts = active_alerts + submerged_alerts
    review_count = counts["Potential Risk"]
    bg_color = (20, 20, 165) if total_alerts > 0 else (20, 110, 165) if review_count else (20, 20, 20)

    cv2.rectangle(frame, (10, 10), (700, 150), bg_color, thickness=-1)
    cv2.putText(
        frame,
        "AquaGuard-AI | Spatio-Temporal Pool Safety Monitor",
        (22, 36),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.60,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        f"Swim: {counts['Swimming']} | Review: {counts['Potential Risk']} | Confirmed: {counts['Drowning']} | Out: {counts['Out of Water']} | Missing: {submerged_alerts}",
        (22, 64),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.43,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )

    if total_alerts > 0:
        status_text = f"ALERT: {total_alerts} CONFIRMED -> UDP {udp_status}"
        status_color = (0, 255, 255)
    elif review_count > 0:
        status_text = f"REVIEW: {review_count} POTENTIAL RISKS - LIFEGUARD CHECK"
        status_color = (0, 190, 255)
    else:
        status_text = f"No risk flags | FPS: {fps:.1f}"
        status_color = (120, 255, 120)

    cv2.putText(
        frame,
        status_text,
        (22, 94),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.43,
        status_color,
        2 if total_alerts > 0 or review_count > 0 else 1,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        f"UDP {ESP32_IP}:{ESP32_PORT} | {udp_status}",
        (22, 126),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.43,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )


def _send_esp32_alert(
    sock: socket.socket,
    track_id: int,
    confidence: float,
    x_norm: float,
    y_norm: float,
    status: str = "DROWNING",
) -> bool:
    wire_status = {
        "DROWNING": "CONFIRMED_DROWNING",
        "SUBMERGED": "CONFIRMED_SUBMERGED",
    }.get(status, status)
    payload = {
        "status": wire_status,
        "track_id": track_id,
        "confidence": round(confidence, 3),
        "x_norm": round(x_norm, 4),
        "y_norm": round(y_norm, 4),
        "timestamp": round(time.time(), 2),
    }
    try:
        sent = sock.sendto(json.dumps(payload).encode("utf-8"), (ESP32_IP, ESP32_PORT))
    except OSError as exc:
        print(f"[UDP ERROR] {wire_status} -> {ESP32_IP}:{ESP32_PORT}: {exc}")
        return False
    print(f"[UDP SENT {sent} bytes; receiver not acknowledged] {payload}")
    return True


def _poll_esp32_ack(sock: socket.socket) -> Optional[str]:
    latest: Optional[str] = None
    while True:
        try:
            raw, sender = sock.recvfrom(512)
        except BlockingIOError:
            break
        except OSError as exc:
            return f"ACK RECEIVE ERROR: {exc}"
        try:
            reply = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if reply.get("ack") is True:
            latest = f"ACK {sender[0]} {reply.get('status', '')}/{reply.get('command', '')}"
    return latest


def run_tracking(
    video_path: Union[Path, str, int] = VIDEO_PATH,
    model_name: str = MODEL_NAME,
    person_model_name: str = PERSON_DETECTOR_MODEL,
    behavior_image_size: int = BEHAVIOR_IMAGE_SIZE,
    behavior_mode: str = BEHAVIOR_INFERENCE_MODE,
    show_window: bool = SHOW_WINDOW,
    save_output: bool = SAVE_OUTPUT_VIDEO,
    output_video_path: Optional[Union[Path, str]] = None,
    device: Union[str, int] = DEVICE,
    max_frames: Optional[int] = None,
    sample_fps: Optional[float] = None,
    drowning_min_confidence: float = FRAME_DROWN_CONF_MIN,
    drowning_confirm_seconds: float = RISK_CONFIRM_SECONDS,
) -> Optional[Path]:
    if max_frames is not None and max_frames < 1:
        raise ValueError("max_frames must be positive when provided")
    if sample_fps is not None and sample_fps <= 0:
        raise ValueError("sample_fps must be positive when provided")
    if not 0.0 < drowning_min_confidence <= 1.0:
        raise ValueError("drowning_min_confidence must be in (0, 1]")
    if not 0.1 <= drowning_confirm_seconds <= 10.0:
        raise ValueError("drowning_confirm_seconds must be between 0.1 and 10")
    if not 96 <= behavior_image_size <= 1280:
        raise ValueError("behavior_image_size must be between 96 and 1280")
    if behavior_mode not in {"crop", "frame"}:
        raise ValueError("behavior_mode must be 'crop' or 'frame'")
    if isinstance(video_path, int):
        capture_source: Union[str, int] = video_path
    else:
        source_str = str(video_path).strip()
        if source_str.isdigit():
            capture_source = int(source_str)
        elif source_str.startswith(("http://", "https://", "rtsp://")):
            capture_source = source_str
        else:
            resolved = Path(source_str).resolve()
            if not resolved.is_file():
                raise FileNotFoundError(f"Video file was not found: {resolved}")
            capture_source = str(resolved)

    print("[1/4] Loading Hybrid Models (YOLO11s + AquaGuard Classifier)...")
    person_model = YOLO(person_model_name)
    behavior_model = YOLO(model_name)

    print("[2/4] Opening video stream...")
    capture = cv2.VideoCapture(capture_source)
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(f"Could not open video source: {capture_source}")

    if isinstance(capture_source, int) or (
        isinstance(capture_source, str)
        and capture_source.lower().startswith(("rtsp://", "http://", "https://"))
    ):
        # Keep live input near real time instead of allowing OpenCV's queue to grow.
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    fps = float(capture.get(cv2.CAP_PROP_FPS))
    if fps <= 0 or fps > 240:
        fps = 25.0

    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if width <= 0 or height <= 0:
        capture.release()
        raise RuntimeError("Video source reported invalid frame dimensions")
    is_live_source = (
        isinstance(capture_source, int)
        or (isinstance(capture_source, str)
            and capture_source.lower().startswith(("rtsp://", "http://", "https://")))
    )
    sample_interval = (
        max(1, round(fps / sample_fps))
        if sample_fps is not None and not is_live_source
        else 1
    )
    output_fps = fps / sample_interval

    writer: Optional[cv2.VideoWriter] = None
    tracks_file = None
    alerts_file = None
    output_path: Optional[Path] = None
    live_reader: Optional[LatestFrameReader] = None
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    if ESP32_BROADCAST:
        udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    udp_sock.bind(("0.0.0.0", 0))
    udp_sock.setblocking(False)
    udp_status = "READY (broadcast; receiver delivery unverified)" if ESP32_BROADCAST else "READY (unicast; receiver delivery unverified)"
    udp_ack_deadline: Optional[float] = None
    risk_monitor = RiskMonitor(
        width,
        height,
        MonitorSettings(
            drowning_confirm_seconds=drowning_confirm_seconds,
            drowning_min_confidence=drowning_min_confidence,
            submersion_confirm_seconds=SUBMERSION_CONFIRM_SECONDS,
            submersion_latch_seconds=SUBMERSION_LATCH_SECONDS,
            submersion_memory_seconds=6.0,
            min_water_seconds=RISK_WINDOW_SECONDS,
            resend_seconds=ESP32_RESEND_SECONDS,
            history_seconds=RISK_WINDOW_SECONDS,
        ),
    )

    # تعويض حركة الكاميرا من تدفق الخلفية لا من حركة السباحين.
    prev_gray: Optional[np.ndarray] = None
    cam_offset_x = 0.0
    cam_offset_y = 0.0

    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        if is_live_source:
            live_reader = LatestFrameReader(capture)
            live_reader.start()
        source_name = _source_stem(capture_source)
        tracks_file = open(OUTPUT_DIR / f"{source_name}_tracks.csv", "w", newline="", encoding="utf-8")
        tracks_writer = csv.writer(tracks_file)
        tracks_writer.writerow(
            ["frame", "id", "class", "confidence", "speed_norm_frame_width_s", "x_norm", "y_norm", "risk_status"]
        )
        alerts_file = open(OUTPUT_DIR / f"{source_name}_alerts.csv", "w", newline="", encoding="utf-8")
        alerts_writer = csv.writer(alerts_file)
        alerts_writer.writerow(["frame", "media_time_s", "track_id", "status", "confidence", "x_norm", "y_norm"])

        if save_output:
            output_path = (
                Path(output_video_path)
                if output_video_path is not None
                else OUTPUT_DIR / f"{source_name}_tracked.mp4"
            )
            output_path.parent.mkdir(parents=True, exist_ok=True)
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")  # type: ignore[attr-defined]
            writer = cv2.VideoWriter(str(output_path), fourcc, output_fps, (width, height))
            if not writer.isOpened():
                writer.release()
                writer = None
                raise RuntimeError(f"Could not open video writer for output: {output_path}")

        if show_window:
            cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)

        print("[3/4] Running Spatio-Temporal Detection...")
        target_mode = "broadcast discovery" if ESP32_BROADCAST else "configured unicast"
        print(f"Streaming ESP32 JSON packets to {ESP32_IP}:{ESP32_PORT} ({target_mode}; ACK enabled)")

        frame_number = 0
        source_frame_number = 0
        start_time = time.perf_counter()

        while True:
            if live_reader is not None:
                success, frame = live_reader.read_latest(timeout=2.0)
            else:
                success, frame = capture.read()
            if not success:
                if live_reader is not None and not live_reader.stopped:
                    print("[WARN] No live frame received within 2 seconds; waiting for the stream...")
                    continue
                break
            if frame is None:
                continue
            water_frame = np.asarray(frame)

            current_source_frame = source_frame_number
            source_frame_number += 1
            if sample_interval > 1 and current_source_frame % sample_interval != 0:
                continue

            # Use media time for files so alert thresholds do not depend on GPU speed.
            # Use elapsed monotonic time for cameras and network streams.
            now = (
                time.perf_counter() - start_time
                if is_live_source
                else current_source_frame / fps
            )
            det_results = list(person_model.track(
                source=frame,
                persist=True,
                tracker=TRACKER_CONFIG,
                classes=[0],
                conf=CONFIDENCE_THRESHOLD,
                iou=IOU_THRESHOLD,
                imgsz=IMAGE_SIZE,
                device=device,
                verbose=False,
            ))

            # Ultralytics returns dynamic Results objects; keep that untyped API boundary local.
            det_result: Any = det_results[0] if det_results else None
            annotated = frame.copy()
            counts = {"Drowning": 0, "Potential Risk": 0, "Swimming": 0, "Out of Water": 0}
            active_alerts = 0
            submerged_alerts = 0

            det_boxes = det_result.boxes if det_result is not None else None
            boxes = np.empty((0, 4), dtype=np.float32)
            person_confs: List[float] = []
            ids: List[int] = []
            if det_boxes is not None and len(det_boxes) > 0:
                boxes = np.asarray(det_boxes.xyxy.cpu())  # type: ignore[union-attr]
                person_confs = np.asarray(det_boxes.conf.cpu()).tolist()  # type: ignore[union-attr]
                ids = (
                    np.asarray(det_boxes.id.int().cpu()).tolist()  # type: ignore[union-attr]
                    if det_boxes.id is not None
                    else [-1] * len(boxes)
                )

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            if prev_gray is not None:
                camera_dx, camera_dy = _estimate_camera_translation(prev_gray, gray, boxes)
                cam_offset_x += camera_dx
                cam_offset_y += camera_dy
            prev_gray = gray

            detections: List[Det] = []
            render_data: List[Tuple[np.ndarray, int, float, float]] = []
            crop_results: List[Any] = []
            frame_assignments: List[Optional[Tuple[int, float]]] = []
            if len(boxes) > 0 and behavior_mode == "crop":
                crops = _extract_person_crops(frame, boxes, pad_ratio=0.45)
                crop_results = list(behavior_model.predict(
                    source=crops,
                    imgsz=behavior_image_size,
                    conf=0.25,
                    device=device,
                    verbose=False,
                ))
            elif len(boxes) > 0:
                frame_results = list(behavior_model.predict(
                    source=frame,
                    imgsz=behavior_image_size,
                    conf=0.25,
                    device=device,
                    verbose=False,
                ))
                behavior_boxes = np.empty((0, 4), dtype=np.float32)
                behavior_classes = np.empty((0,), dtype=np.int32)
                behavior_confidences = np.empty((0,), dtype=np.float32)
                if frame_results and frame_results[0].boxes is not None and len(frame_results[0].boxes):
                    behavior_boxes = np.asarray(frame_results[0].boxes.xyxy.cpu())
                    behavior_classes = np.asarray(frame_results[0].boxes.cls.cpu()).astype(np.int32)
                    behavior_confidences = np.asarray(frame_results[0].boxes.conf.cpu())
                frame_assignments = _associate_behavior_detections(
                    boxes, behavior_boxes, behavior_classes, behavior_confidences
                )

            if len(boxes) > 0:
                for person_index, (box, p_conf, raw_tid) in enumerate(zip(boxes, person_confs, ids)):
                    tid = int(raw_tid)
                    x1, y1, x2, y2 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
                    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                    x_norm, y_norm = cx / float(width), cy / float(height)

                    # إحداثيات معوّضة لحركة الكاميرا
                    comp_cx = cx - cam_offset_x
                    comp_cy = cy - cam_offset_y

                    raw_cls_id = SWIMMING_CLASS_ID
                    raw_conf = float(p_conf)
                    if behavior_mode == "crop":
                        beh_boxes = crop_results[person_index].boxes
                        if beh_boxes is not None and len(beh_boxes) > 0:
                            confs_arr = np.asarray(beh_boxes.conf.cpu())  # type: ignore[union-attr]
                            cls_arr = np.asarray(beh_boxes.cls.cpu())    # type: ignore[union-attr]
                            best_idx = int(np.argmax(confs_arr))
                            raw_cls_id = int(cls_arr[best_idx])
                            raw_conf = float(confs_arr[best_idx])
                    else:
                        assignment = frame_assignments[person_index]
                        if assignment is not None:
                            raw_cls_id, raw_conf = assignment

                    in_water = _is_pool_water(frame, cx, cy)
                    if raw_cls_id == DROWNING_CLASS_ID and not in_water:
                        # Do not raise review/drowning states for deck-side people.
                        raw_cls_id = OUT_OF_WATER_CLASS_ID

                    detections.append(
                        Det(
                            tid=tid,
                            box=(x1, y1, x2, y2),
                            cls_id=raw_cls_id,
                            conf=raw_conf,
                            motion_center=(comp_cx, comp_cy),
                        )
                    )
                    render_data.append((box, tid, x_norm, y_norm))

            risk_result = risk_monitor.update(
                current_source_frame + 1,
                now,
                detections,
                in_water=lambda x, y: _is_pool_water(water_frame, x, y),
            )
            for event in risk_result.alerts:
                if event.kind == "DROWNING":
                    active_alerts += 1
                else:
                    submerged_alerts += 1
                    point = (int(event.x_norm * width), int(event.y_norm * height))
                    cv2.circle(annotated, point, 32, (0, 0, 255), 3)
                    cv2.circle(annotated, point, 6, (0, 255, 255), -1)
                    cv2.putText(
                        annotated,
                        f"SUBMERGED (ID:{event.tid})",
                        (max(10, point[0] - 105), max(28, point[1] - 38)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (0, 0, 255),
                        2,
                        cv2.LINE_AA,
                    )
                if event.send:
                    sent = _send_esp32_alert(
                        udp_sock,
                        event.tid,
                        event.confidence,
                        event.x_norm,
                        event.y_norm,
                        status=event.kind,
                    )
                    udp_status = f"WAITING ACK {event.kind}" if sent else f"SEND ERROR {event.kind}"
                    udp_ack_deadline = time.monotonic() + 1.0 if sent else None
                    alerts_writer.writerow(
                        [current_source_frame + 1, round(now, 3), event.tid, event.kind,
                         round(event.confidence, 3), round(event.x_norm, 4), round(event.y_norm, 4)]
                    )

            ack_status = _poll_esp32_ack(udp_sock)
            if ack_status:
                udp_status = ack_status
                udp_ack_deadline = None
            elif udp_ack_deadline is not None and time.monotonic() >= udp_ack_deadline:
                udp_status = "ACK TIMEOUT (check hotspot/firewall/ESP32)"
                udp_ack_deadline = None

            for (box, tid, x_norm, y_norm), status in zip(
                render_data, risk_result.statuses
            ):
                x1, y1, x2, y2 = (float(value) for value in box[:4])
                is_confirmed = status.risk_status == "CONFIRMED_DROWNING"
                eval_conf = status.confidence
                body_speed = status.speed_norm
                if status.cls_id == OUT_OF_WATER_CLASS_ID:
                    label = "Out of Water"
                elif is_confirmed:
                    label = "Drowning"
                elif status.cls_id == DROWNING_CLASS_ID:
                    label = "Potential Risk"
                else:
                    label = "Swimming"

                counts[label] += 1
                box_color = CLASS_COLORS[label]
                risk_status = status.risk_status

                trail = risk_monitor.trail(tid)
                if len(trail) >= 2:
                    points = np.asarray(
                        [[int(px + cam_offset_x), int(py + cam_offset_y)] for px, py in trail],
                        dtype=np.int32,
                    )
                    cv2.polylines(
                        annotated,
                        [points],
                        isClosed=False,
                        color=(0, 0, 255) if is_confirmed else (255, 220, 0),
                        thickness=2,
                    )

                cv2.rectangle(
                    annotated,
                    (int(x1), int(y1)),
                    (int(x2), int(y2)),
                    box_color,
                    4 if is_confirmed else 2,
                )

                tag = (
                    f"!!! DROWNING ALERT (ID:{tid}) !!!"
                    if is_confirmed
                    else f"CHECK (ID:{tid}) {label} ({eval_conf:.2f})"
                    if label == "Potential Risk"
                    else f"id:{tid} {label} ({eval_conf:.2f})"
                )
                cv2.putText(
                    annotated,
                    tag,
                    (int(x1), max(22, int(y1) - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.52,
                    box_color,
                    2,
                    cv2.LINE_AA,
                )

                tracks_writer.writerow(
                    [current_source_frame + 1, tid, label, round(eval_conf, 3), round(body_speed, 4),
                     round(x_norm, 4), round(y_norm, 4), risk_status]
                )

            frame_number += 1
            elapsed = time.perf_counter() - start_time
            _draw_dashboard(annotated, frame_number, counts, active_alerts, submerged_alerts, elapsed, udp_status)

            if writer is not None:
                writer.write(annotated)

            if show_window:
                cv2.imshow(WINDOW_NAME, annotated)
                if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27):
                    print("[INFO] Stopped by user.")
                    break

            if frame_number % 100 == 0:
                print(f"Processed {frame_number} frames...")
            if max_frames is not None and frame_number >= max_frames:
                print(f"[INFO] Stopped after requested {max_frames} frames.")
                break

        effective_fps = (frame_number / (source_frame_number / fps)) if source_frame_number else 0.0
        print(
            f"[4/4] Finished. Processed {frame_number}/{source_frame_number} source frames "
            f"({effective_fps:.1f} processed FPS)."
        )
        return output_path

    finally:
        udp_sock.close()
        if live_reader is not None:
            live_reader.stop()
        capture.release()
        if writer is not None:
            writer.release()
        if tracks_file is not None:
            tracks_file.close()
        if alerts_file is not None:
            alerts_file.close()
        if show_window:
            cv2.destroyAllWindows()
