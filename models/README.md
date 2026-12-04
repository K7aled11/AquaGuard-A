# Model weights

`aquaguard_behavior_n_video.pt` is the bundled YOLO11n behavior detector (about 5.5 MB). Its classes are `Drowning`, `Person out of water`, and `Swimming`.

Reported detection metrics:

- Roboflow image test, 747 images: precision 81.90%, recall 73.70%, mAP@50 81.30%.
- Held-out video test, 1,190 frames from one source: precision 21.30%, recall 61.90%, mAP@50 18.50%, mAP@50–95 6.91%.
- Held-out Drowning-class recall: 36.1% at the detector's evaluation threshold.

The full pipeline now includes an experimental full-frame mode that emitted alerts on the single explicitly labeled drowning interval. That result does not establish reliable detection; full-frame box metrics are not system-level accuracy. See [the evaluation report](../docs/model-evaluation.md).
