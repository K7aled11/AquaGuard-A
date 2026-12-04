from __future__ import annotations
import csv, hashlib
from collections import Counter
from pathlib import Path
import cv2

ROOT = Path(__file__).resolve().parents[1]
SCAN_ROOTS = (ROOT / 'datasets', ROOT / 'outputs')
VIDEO_SUFFIXES = {'.mp4', '.avi', '.mov', '.mkv', '.webm'}
rows = []
for base in SCAN_ROOTS:
    if not base.exists():
        continue
    for path in sorted(p for p in base.rglob('*') if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES):
        cap = cv2.VideoCapture(str(path))
        opened = cap.isOpened()
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) if opened else 0.0
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) if opened else 0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0) if opened else 0
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0) if opened else 0
        cap.release()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append({
            'path': path.relative_to(ROOT).as_posix(),
            'area': base.name,
            'bytes': path.stat().st_size,
            'duration_s': round(frames / fps, 3) if fps > 0 else 0.0,
            'fps': round(fps, 3), 'frames': frames, 'width': width, 'height': height,
            'readable': opened and frames > 0, 'sha256': digest,
            'role': 'source' if base.name == 'datasets' else 'existing_output_or_demo',
        })
counts = Counter(row['sha256'] for row in rows)
for row in rows:
    row['identical_file_count'] = counts[row['sha256']]
out = ROOT / 'outputs' / 'workspace_video_inventory.csv'
out.parent.mkdir(parents=True, exist_ok=True)
with out.open('w', newline='', encoding='utf-8-sig') as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else [])
    writer.writeheader()
    writer.writerows(rows)
print(f'videos={len(rows)} sources={sum(r["area"] == "datasets" for r in rows)} outputs={sum(r["area"] == "outputs" for r in rows)} unreadable={sum(not r["readable"] for r in rows)} exact_duplicates={sum(r["identical_file_count"] > 1 for r in rows)} manifest={out}')
for row in rows:
    print(f'{row["path"]}\t{row["duration_s"]:.1f}s\t{row["frames"]}fr\treadable={row["readable"]}\t{row["identical_file_count"]}x')
