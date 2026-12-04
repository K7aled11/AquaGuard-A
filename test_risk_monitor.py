"""Unit tests for aquaguard.risk_monitor (no video, no models needed).

Run from the project root:   python test_risk_monitor.py
"""
import math
from aquaguard.risk_monitor import Det, MonitorSettings, RiskMonitor

FPS, W, H = 25, 1920, 1080
DROWN, OUT, SWIM = 0, 1, 2


def box(cx, cy, w=60, h=120):
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def run(frames_fn, seconds, settings=None):
    m = RiskMonitor(W, H, settings)
    alerts = []
    for i in range(int(seconds * FPS)):
        t = i / FPS
        alerts.extend(m.update(i, t, frames_fn(i, t), lambda x, y: True).alerts)
    return alerts


def swimmer(tid, t, y):
    return Det(tid, box(100 + 90 * t + 40 * tid, y), SWIM, 0.9)


def case(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name:<34} {detail}")
    return ok


def t_normal():
    a = run(lambda i, t: [swimmer(k, t, 200 + 120 * k) for k in range(5)], 20)
    return case("normal swimmers", len(a) == 0, f"alerts={len(a)}")


def t_drowning():
    a = run(lambda i, t: [Det(1, box(960, 540), DROWN, 0.9)], 6)
    onsets = [x for x in a if x.onset and x.kind == "DROWNING"]
    ok = len(onsets) == 1 and 2.4 <= onsets[0].t <= 3.0
    return case("confirmed drowning", ok, f"onset at {onsets[0].t:.2f}s" if onsets else "no alert")


def t_low_conf():
    a = run(lambda i, t: [Det(1, box(960, 540), DROWN, 0.5)], 10)
    return case("low-confidence drowning ignored", len(a) == 0, f"alerts={len(a)}")


def t_brief():
    f = lambda i, t: [Det(1, box(960, 540), DROWN if t < 1.0 else SWIM, 0.9)]
    a = run(f, 8)
    return case("1s struggle then swimming", len(a) == 0, f"alerts={len(a)}")


def t_flicker():
    f = lambda i, t: [Det(1, box(960, 540), DROWN if i % 10 < 3 else SWIM, 0.9)]
    a = run(f, 20)
    return case("flickering label (30% of frames)", len(a) == 0, f"alerts={len(a)}")


def t_float():
    a = run(lambda i, t: [Det(1, box(960, 540), SWIM, 0.9)], 20)
    return case("floating calmly (classified swim)", len(a) == 0, f"alerts={len(a)}")


def t_throttle():
    a = run(lambda i, t: [Det(1, box(960, 540), DROWN, 0.9)], 7)
    onsets = sum(1 for x in a if x.onset)
    sends = sum(1 for x in a if x.send)
    return case("UDP throttle (~1/s)", onsets == 1 and 3 <= sends <= 6, f"onsets={onsets} sends={sends}")


def _vanish(struggle_s, pos, then=None, extra=None, total=10.0):
    def f(i, t):
        if t < struggle_s:
            return [Det(1, box(*pos), DROWN if then is None else then, 0.9)]
        if extra and t > struggle_s + 0.2:
            return [extra(t)]
        return []
    return run(f, total)


def t_submerged():
    a = _vanish(3.3, (960, 540))
    kinds = {(x.kind, x.onset) for x in a}
    ok = ("DROWNING", True) in kinds and ("SUBMERGED", True) in kinds
    return case("struggle then vanish -> SUBMERGED", ok, f"{sorted(kinds)}")


def t_submerged_nearby():
    a = _vanish(2.4, (960, 540), extra=lambda t: Det(2, box(980, 545), SWIM, 0.9))
    return case("vanish but ID re-appears nearby", not any(x.kind == "SUBMERGED" for x in a))


def t_submerged_edge():
    a = _vanish(2.4, (30, 540))
    return case("vanish at frame edge", not any(x.kind == "SUBMERGED" for x in a))


def t_submerged_no_struggle():
    a = _vanish(3.0, (960, 540), then=SWIM)
    return case("normal swimmer vanishes", not any(x.kind == "SUBMERGED" for x in a))


def t_out_of_water():
    a = run(lambda i, t: [Det(1, box(960, 540), OUT, 0.9)], 20)
    return case("person out of water, still", len(a) == 0, f"alerts={len(a)}")


if __name__ == "__main__":
    tests = [t_normal, t_drowning, t_low_conf, t_brief, t_flicker, t_float, t_throttle,
             t_submerged, t_submerged_nearby, t_submerged_edge, t_submerged_no_struggle, t_out_of_water]
    res = [t() for t in tests]
    print(f"\n{sum(res)}/{len(res)} passed")
    raise SystemExit(0 if all(res) else 1)
