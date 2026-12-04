"""Synthetic checks for pool masking, camera motion and temporal cues."""
from __future__ import annotations

from collections import deque
import time

import cv2
import numpy as np

from aquaguard.tracking import (
    _associate_behavior_detections,
    _estimate_camera_translation,
    _is_pool_water,
)
from aquaguard.frame_source import LatestFrameReader
from aquaguard.risk_monitor import Det, MonitorSettings, RiskMonitor, posture_instability


class _FakeCapture:
    def __init__(self, count: int = 5) -> None:
        self.count = count
        self.index = 0

    def read(self):
        time.sleep(0.002)
        if self.index >= self.count:
            return False, None
        frame = np.full((2, 2), self.index, dtype=np.uint8)
        self.index += 1
        return True, frame

    def release(self) -> None:
        pass


class _DelayedCapture:
    def __init__(self) -> None:
        self.reads = 0

    def read(self):
        time.sleep(0.05)
        self.reads += 1
        if self.reads == 1:
            return True, np.full((2, 2), 7, dtype=np.uint8)
        return False, None

    def release(self) -> None:
        pass


def test_frame_behavior_detections_match_the_best_person_box() -> None:
    person_boxes = np.asarray([[0, 0, 20, 20], [24, 0, 44, 20]], dtype=np.float32)
    behavior_boxes = np.asarray([[4, 4, 16, 16], [28, 4, 40, 16]], dtype=np.float32)
    classes = np.asarray([0, 2], dtype=np.int32)
    confidences = np.asarray([0.81, 0.92], dtype=np.float32)

    matched = _associate_behavior_detections(
        person_boxes, behavior_boxes, classes, confidences
    )

    assert matched == [(0, float(confidences[0])), (2, float(confidences[1]))]


def test_frame_behavior_detections_ignore_boxes_far_from_people() -> None:
    person_boxes = np.asarray([[0, 0, 20, 20]], dtype=np.float32)
    behavior_boxes = np.asarray([[100, 100, 120, 120]], dtype=np.float32)

    matched = _associate_behavior_detections(
        person_boxes,
        behavior_boxes,
        np.asarray([0], dtype=np.int32),
        np.asarray([0.99], dtype=np.float32),
    )

    assert matched == [None]


def test_background_flow_recovers_camera_translation() -> None:
    rng = np.random.default_rng(12)
    previous = rng.integers(0, 256, (240, 320), dtype=np.uint8)
    previous = cv2.GaussianBlur(previous, (3, 3), 0.6)
    transform = np.array([[1, 0, 6], [0, 1, -4]], dtype=np.float32)
    current = cv2.warpAffine(previous, transform, (320, 240))
    dx, dy = _estimate_camera_translation(previous, current, np.empty((0, 4), dtype=np.float32))
    assert abs(dx - 6.0) < 1.5, (dx, dy)
    assert abs(dy + 4.0) < 1.5, (dx, dy)


def test_sustained_drowning_classifier_with_vertical_bobbing() -> None:
    posture = deque()
    monitor = RiskMonitor(
        640,
        360,
        MonitorSettings(drowning_confirm_seconds=2.0, drowning_min_confidence=0.72),
    )
    confirmed = False
    for i in range(61):
        t = i / 30.0
        y = 180.0 + (12.0 if i % 2 else -12.0)
        posture.append((t, y, 40.0, 100.0))
        result = monitor.update(
            i,
            t,
            [Det(1, (280.0, y - 50, 320.0, y + 50), 0, 0.90)],
            lambda x, y: True,
        )
        confirmed = confirmed or any(event.kind == "DROWNING" and event.onset for event in result.alerts)
    bobbing, aspect_instability = posture_instability(posture)
    assert confirmed and bobbing and not aspect_instability


def test_pool_water_mask_distinguishes_blue_pool_from_deck() -> None:
    pool = np.zeros((120, 160, 3), dtype=np.uint8)
    pool[:] = (220, 130, 45)  # blue/cyan pool surface in BGR
    deck = np.zeros((120, 160, 3), dtype=np.uint8)
    deck[:] = (80, 170, 205)  # tan tile in BGR
    assert _is_pool_water(pool, 80, 60)
    assert not _is_pool_water(deck, 80, 60)


def test_live_reader_returns_latest_frame_and_stops_cleanly() -> None:
    reader = LatestFrameReader(_FakeCapture(), max_read_failures=1)
    reader.start()
    received = []
    while True:
        ok, frame = reader.read_latest(timeout=0.5)
        if not ok:
            break
        assert frame is not None
        received.append(int(frame[0, 0]))
    reader.stop()
    assert received and received[-1] == 4, received


def test_live_reader_timeout_is_not_a_terminal_failure() -> None:
    reader = LatestFrameReader(_DelayedCapture(), max_read_failures=20)
    reader.start()
    try:
        ok, frame = reader.read_latest(timeout=0.005)
        assert not ok and frame is None
        assert not reader.stopped
        ok, frame = reader.read_latest(timeout=0.5)
        assert ok and frame is not None and int(frame[0, 0]) == 7
    finally:
        reader.stop()


if __name__ == "__main__":
    tests = [
        test_frame_behavior_detections_match_the_best_person_box,
        test_frame_behavior_detections_ignore_boxes_far_from_people,
        test_background_flow_recovers_camera_translation,
        test_sustained_drowning_classifier_with_vertical_bobbing,
        test_pool_water_mask_distinguishes_blue_pool_from_deck,
        test_live_reader_returns_latest_frame_and_stops_cleanly,
        test_live_reader_timeout_is_not_a_terminal_failure,
    ]
    failed = []
    for test in tests:
        try:
            test()
        except Exception as exc:  # report a simple test summary without pytest
            failed.append((test.__name__, exc))
            print(f"FAIL {test.__name__}: {exc}")
        else:
            print(f"PASS {test.__name__}")
    print(f"{len(tests) - len(failed)}/{len(tests)} passed")
    raise SystemExit(bool(failed))
