"""AquaGuard-AI risk logic (pure Python, standard library only).

Takes per-frame detections (track id, box, behavior class, confidence) and decides
when to raise a drowning alert. It knows nothing about cameras or models, so it can
be unit-tested without video (see test_risk_monitor.py).

Two alert kinds:
  DROWNING  - the behavior classifier says "Drowning" with enough confidence for long
              enough (a time-weighted score, so one noisy frame cannot trigger it).
  SUBMERGED - a swimmer who struggled in the water disappears from a spot inside the
              frame, over water, with nobody else nearby, for long enough.

All times are in seconds on whatever clock the caller passes as `t`.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional, Sequence, Tuple

Box = Tuple[float, float, float, float]  # x1, y1, x2, y2 in pixels


@dataclass
class MonitorSettings:
    drowning_class_id: int = 0
    out_of_water_class_id: int = 1
    swimming_class_id: int = 2
    # DROWNING alert
    drowning_confirm_seconds: float = 2.5   # score needed to confirm
    drowning_min_confidence: float = 0.60   # below this, a "Drowning" label is ignored
    stationary_speed: float = 0.02          # frame widths / second; below = "no progress"
    score_decay_rate: float = 2.5           # score lost per second of non-drowning labels
    # SUBMERGED alert
    submersion_confirm_seconds: float = 0.5   # tolerate a brief detector/track gap
    submersion_latch_seconds: float = 3.5     # hold alert at last water position
    submersion_memory_seconds: float = 6.0
    min_water_seconds: float = 2.0          # time in water before a disappearance counts
    inner_frame_margin: float = 0.08        # ignore disappearances near the frame edge
    nearby_radius_frac: float = 0.10        # nearby swimmer can explain a lost ID in a crowd
    # misc
    resend_seconds: float = 1.0             # re-send active alerts at this interval
    history_seconds: float = 2.5            # window used for speed / trails


@dataclass
class Det:
    tid: int            # tracker id, -1 if the tracker has not assigned one
    box: Box
    cls_id: int         # behavior class id
    conf: float
    motion_center: Optional[Tuple[float, float]] = None  # camera-motion compensated center


@dataclass
class DetStatus:
    tid: int
    cls_id: int         # class after the confidence rule was applied
    risk_status: str    # "SAFE" or "CONFIRMED_DROWNING"
    confidence: float   # classifier confidence for the reported class
    speed_norm: float   # net displacement over the history window, frame widths / s


@dataclass
class AlertEvent:
    kind: str           # "DROWNING" or "SUBMERGED"
    tid: int
    t: float
    frame: int
    confidence: float
    x_norm: float
    y_norm: float
    onset: bool         # True only on the first frame of the alert
    send: bool          # True when it is time to (re)send this alert to the hardware


@dataclass
class UpdateResult:
    statuses: List[DetStatus]   # same order as the input detections
    alerts: List[AlertEvent]    # every alert that is active in this frame


@dataclass
class _Track:
    hist: Deque[Tuple[float, float, float]] = field(default_factory=deque)
    posture_hist: Deque[Tuple[float, float, float, float]] = field(default_factory=deque)
    score: float = 0.0
    confirmed: bool = False
    had_struggle: bool = False
    water_seconds: float = 0.0
    last_seen: float = 0.0
    cx: float = 0.0
    cy: float = 0.0
    last_conf: float = 0.0
    submerged: bool = False
    submerged_since: float = 0.0
    last_sent: float = -1e9


def normalized_speed(
    hist: Sequence[Tuple[float, float, float]], frame_width: float
) -> Optional[float]:
    """Net displacement / time over the history window, in frame widths per second.

    Returns None when the window is too short to tell. Net displacement means a person
    thrashing in place (no progress) reads as slow, which is what we want here.
    """
    if len(hist) < 2 or frame_width <= 0:
        return None
    t0, x0, y0 = hist[0]
    t1, x1, y1 = hist[-1]
    dt = t1 - t0
    if dt < 0.35:
        return None
    return math.hypot(x1 - x0, y1 - y0) / frame_width / dt


def posture_instability(
    history: Sequence[Tuple[float, float, float, float]],
    *,
    bob_amplitude_ratio: float = 0.08,
    aspect_ratio_cv_threshold: float = 0.22,
) -> Tuple[bool, bool]:
    """Return vertical-bobbing and aspect-ratio instability cues.

    Entries are (time, compensated center-y, width, height). These are supporting
    cues only; the classifier's persistent drowning vote remains mandatory.
    """
    if len(history) < 5:
        return False, False
    values = list(history)
    signs: list[int] = []
    for previous, current in zip(values, values[1:]):
        mean_height = max(1.0, (previous[3] + current[3]) / 2.0)
        delta_ratio = (current[1] - previous[1]) / mean_height
        if abs(delta_ratio) >= bob_amplitude_ratio:
            signs.append(1 if delta_ratio > 0 else -1)
    reversals = sum(first != second for first, second in zip(signs, signs[1:]))
    bobbing = reversals >= 2

    aspects = [width / height for _, _, width, height in values if height > 1.0]
    mean_aspect = sum(aspects) / len(aspects) if aspects else 0.0
    if mean_aspect <= 0.0:
        return bobbing, False
    variance = sum((aspect - mean_aspect) ** 2 for aspect in aspects) / len(aspects)
    aspect_instability = math.sqrt(variance) / mean_aspect >= aspect_ratio_cv_threshold
    return bobbing, aspect_instability


class RiskMonitor:
    def __init__(self, frame_width: int, frame_height: int,
                 settings: Optional[MonitorSettings] = None):
        self.w = float(frame_width)
        self.h = float(frame_height)
        self.s = settings or MonitorSettings()
        self.tracks: Dict[int, _Track] = {}
        self._prev_t: Optional[float] = None

    def trail(self, tid: int) -> List[Tuple[float, float]]:
        st = self.tracks.get(tid)
        return [(x, y) for _, x, y in st.hist] if st else []

    def _alert(self, kind: str, tid: int, st: _Track, t: float, frame: int, onset: bool) -> AlertEvent:
        send = onset or (t - st.last_sent) >= self.s.resend_seconds
        if send:
            st.last_sent = t
        return AlertEvent(kind, tid, t, frame, float(st.last_conf),
                          st.cx / self.w, st.cy / self.h, onset, send)

    def update(self, frame_idx: int, t: float, dets: Sequence[Det],
               in_water: Callable[[float, float], bool]) -> UpdateResult:
        s = self.s
        dt = 0.0 if self._prev_t is None else max(0.0, min(t - self._prev_t, 1.0))
        self._prev_t = t

        statuses: List[DetStatus] = []
        alerts: List[AlertEvent] = []
        present = set()
        centers: List[Tuple[float, float]] = []

        for d in dets:
            x1, y1, x2, y2 = d.box
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            centers.append((cx, cy))
            motion_x, motion_y = d.motion_center or (cx, cy)

            cls = d.cls_id
            if cls == s.drowning_class_id and d.conf < s.drowning_min_confidence:
                cls = s.swimming_class_id          # weak "Drowning" label: ignore

            if d.tid < 0:
                statuses.append(DetStatus(d.tid, cls, "SAFE", d.conf, 0.0))
                continue

            present.add(d.tid)
            st = self.tracks.setdefault(d.tid, _Track())
            st.last_seen, st.cx, st.cy = t, cx, cy
            st.hist.append((t, motion_x, motion_y))
            st.posture_hist.append((t, motion_y, x2 - x1, y2 - y1))
            while st.hist and t - st.hist[0][0] > s.history_seconds:
                st.hist.popleft()
            while st.posture_hist and t - st.posture_hist[0][0] > s.history_seconds:
                st.posture_hist.popleft()
            speed = normalized_speed(st.hist, self.w)
            bobbing, aspect_instability = posture_instability(st.posture_hist)

            if cls in (s.swimming_class_id, s.drowning_class_id):
                if in_water(cx, cy):
                    st.water_seconds += dt
                    if cls == s.drowning_class_id:
                        st.had_struggle = True
                        st.last_conf = d.conf
            elif cls == s.out_of_water_class_id:
                st.water_seconds = 0.0
                st.had_struggle = False

            if cls == s.drowning_class_id:
                has_motion_support = (
                    speed is None
                    or speed < s.stationary_speed
                    or bobbing
                    or aspect_instability
                )
                st.score += dt * (1.0 if has_motion_support else 0.65)
            else:
                st.score = max(0.0, st.score - dt * s.score_decay_rate)

            onset = False
            if not st.confirmed and st.score >= s.drowning_confirm_seconds:
                st.confirmed, onset = True, True
            elif st.confirmed and st.score < 0.5 * s.drowning_confirm_seconds:
                st.confirmed = False

            statuses.append(
                DetStatus(
                    d.tid,
                    cls,
                    "CONFIRMED_DROWNING" if st.confirmed else "SAFE",
                    d.conf,
                    speed if speed is not None else 0.0,
                )
            )
            if st.confirmed:
                alerts.append(self._alert("DROWNING", d.tid, st, t, frame_idx, onset))

        # Tracks that vanished: possible sudden submersion.
        radius = s.nearby_radius_frac * self.w
        m = s.inner_frame_margin
        for tid in list(self.tracks):
            if tid in present:
                self.tracks[tid].submerged = False
                self.tracks[tid].submerged_since = 0.0
                continue
            st = self.tracks[tid]
            missing = t - st.last_seen
            if missing > s.submersion_memory_seconds:
                del self.tracks[tid]
                continue
            xn, yn = st.cx / self.w, st.cy / self.h
            eligible = (
                st.confirmed
                and st.had_struggle
                and st.water_seconds >= s.min_water_seconds
                and m <= xn <= 1 - m and m <= yn <= 1 - m
                and missing >= s.submersion_confirm_seconds
                and not any(math.hypot(st.cx - ax, st.cy - ay) < radius for ax, ay in centers)
                and in_water(st.cx, st.cy)
            )
            if eligible:
                onset = not st.submerged
                if onset:
                    st.submerged_since = t
                st.submerged = (t - st.submerged_since) <= s.submersion_latch_seconds
                if st.submerged:
                    alerts.append(self._alert("SUBMERGED", tid, st, t, frame_idx, onset))
            else:
                st.submerged = False
                st.submerged_since = 0.0

        return UpdateResult(statuses, alerts)
