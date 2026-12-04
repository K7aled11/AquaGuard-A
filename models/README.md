# Model weights

## Default behavior detector

`aquaguard_behavior_n_video.pt` is the small YOLO11n behavior detector used by the demo. It is about 5.5 MB and recognizes the project's three classes: Drowning, Person out of water, and Swimming.

Reported metrics for this checkpoint:

- Roboflow image test (747 images): precision 81.90%, recall 73.70%, mAP@50 81.30%.
- Held-out video frames (1,190 frames): precision 21.30%, recall 61.90%, mAP@50 18.50%, mAP@50–95 6.91%.
- The only explicitly labeled drowning event in the current video set did not produce a confirmed system alert (event recall 0/1).

These are object-detection metrics, not an `accuracy` score for the full drowning-alert system. The checkpoint is for a software demonstration and continued evaluation; it is not a validated safety detector. See [the full evaluation](../docs/model-evaluation.md).
