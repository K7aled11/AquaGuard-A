"""Low-latency latest-frame reader for webcams and network streams."""
from __future__ import annotations

import threading
import time
from typing import Optional, Protocol, Tuple

import numpy as np


class CaptureLike(Protocol):
    def read(self) -> Tuple[bool, Optional[np.ndarray]]: ...

    def release(self) -> None: ...


class LatestFrameReader:
    """Read a live source in the background and expose only its newest frame.

    If inference is slower than the camera, stale intermediate frames are
    intentionally skipped so latency stays bounded.
    """

    def __init__(self, capture: CaptureLike, *, max_read_failures: int = 120) -> None:
        if max_read_failures < 1:
            raise ValueError("max_read_failures must be positive")
        self._capture = capture
        self._max_read_failures = max_read_failures
        self._condition = threading.Condition()
        self._stop_event = threading.Event()
        self._frame: Optional[np.ndarray] = None
        self._sequence = 0
        self._consumed_sequence = 0
        self._stopped = False
        self._read_failures = 0
        self._thread = threading.Thread(target=self._pump, name="aquaguard-live-capture", daemon=True)

    def start(self) -> None:
        self._thread.start()

    @property
    def frames_skipped(self) -> int:
        with self._condition:
            return max(0, self._sequence - self._consumed_sequence)

    @property
    def stopped(self) -> bool:
        """Whether the capture thread has ended after shutdown or read failures."""
        with self._condition:
            return self._stopped

    def read_latest(self, timeout: float = 2.0) -> Tuple[bool, Optional[np.ndarray]]:
        deadline = time.monotonic() + max(0.0, timeout)
        with self._condition:
            while self._sequence <= self._consumed_sequence and not self._stopped:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False, None
                self._condition.wait(remaining)
            if self._sequence > self._consumed_sequence and self._frame is not None:
                self._consumed_sequence = self._sequence
                return True, self._frame
            return False, None

    def _pump(self) -> None:
        try:
            while not self._stop_event.is_set():
                success, frame = self._capture.read()
                if not success or frame is None:
                    self._read_failures += 1
                    if self._read_failures >= self._max_read_failures:
                        break
                    self._stop_event.wait(0.05)
                    continue
                self._read_failures = 0
                with self._condition:
                    self._frame = frame
                    self._sequence += 1
                    self._condition.notify_all()
        finally:
            with self._condition:
                self._stopped = True
                self._condition.notify_all()

    def stop(self) -> None:
        self._stop_event.set()
        # Releasing from the caller helps unblock a stalled RTSP/camera read.
        try:
            self._capture.release()
        except Exception:
            pass
        self._thread.join(timeout=2.0)
        with self._condition:
            self._stopped = True
            self._condition.notify_all()
