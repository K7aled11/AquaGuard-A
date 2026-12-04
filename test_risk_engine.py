import csv
import os
from tools.legacy_csv_risk_engine import load_tracks, analyze

def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["frame", "id", "x", "y"])
        w.writerows(rows)

def scenario_normal(n=200):
    # سباح عادي: حركة مستقيمة ثابتة
    return [(i, 1, 50 + 3 * i, 100 + 0.5 * i) for i in range(n)]

def scenario_still(n=200):
    # سباح بيسبح 40 فريم وبعدين يقف تماماً (مع ضوضاء بسيطة زي الكاميرا الحقيقية)
    rows = []
    for i in range(n):
        x = 50 + 3 * min(i, 40)
        rows.append((i, 1, x + (i % 3 - 1) * 0.05, 100.0))
    return rows

def scenario_zigzag(n=200):
    # سباح بيتخبط: بيتحرك يمين وشمال بسرعة في كل فريم
    return [(i, 1, 200 + 4 * (i % 2), 100.0) for i in range(n)]

def run_case(name, rows, expected_reason):
    path = f"mock_{name}.csv"
    write_csv(path, rows)
    tracks = load_tracks(path)
    events = [ev for pts in tracks.values() for ev in analyze(pts)]
    reasons = [reason for _, reason in events]

    if expected_reason is None:
        ok = len(events) == 0
    else:
        ok = expected_reason in reasons

    status = "PASS" if ok else "FAIL"
    print(f"{status}  {name:<10} events={events}")
    os.remove(path)
    return ok
def scenario_float(n=200):
    # سباح عايم بهدوء: بيتحرك ببطء وبعدين يقف 6 ثواني (ماشي على ضهره)
    rows = []
    for i in range(n):
        if i < 60:
            x = 50 + 2 * i
        else:
            x = 50 + 2 * 60
        rows.append((i, 1, x, 100.0))
    return rows
if __name__ == "__main__":
    results = [
        run_case("normal", scenario_normal(), None),
        run_case("still", scenario_still(), "still"),
        run_case("zigzag", scenario_zigzag(), "erratic"),
                run_case("float", scenario_float(), None),
    ]
    print(f"\n{sum(results)}/{len(results)} passed")
