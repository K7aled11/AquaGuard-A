# Lifeguard video fine-tuning results

## What was trained

- Fine-tuned the current YOLO11n checkpoint for 20 epochs with the annotated Lifeguard video frames and the existing Roboflow training split.
- Kept video sources separated by split. The held-out video test contains 1,190 frames and 2,517 labeled boxes from one source video.
- Candidate checkpoint: `runs/detect/runs/detect/aquaguard_lifeguard_video_finetune20/weights/best.pt` (best validation epoch: 14).

## Test results

| Test set / model | Precision | Recall | mAP50 | mAP50-95 |
|---|---:|---:|---:|---:|
| Held-out lifeguard video, current model before fine-tuning | 0.1523 | 0.6166 | 0.0569 | 0.0194 |
| Held-out lifeguard video, fine-tuned candidate | 0.2130 | 0.6190 | 0.1850 | 0.0691 |
| Existing Roboflow image test, current model before fine-tuning | 0.8599 | 0.7633 | 0.8403 | 0.4931 |
| Existing Roboflow image test, fine-tuned candidate | 0.8190 | 0.7370 | 0.8130 | 0.4500 |

On the held-out video, drowning-class mAP50 increased from 0.0744 to 0.3030; its recall is 0.361. Swimming-class mAP50 is 0.0670 with recall 0.876, so swimming/drowning discrimination remains weak on this video set.

## Decision and limitations

The fine-tuned checkpoint improves detection on the held-out pool video, while it loses some performance on the existing image test. Keep the current production checkpoint unchanged for now; treat this as a video-specialized candidate until more independent pool videos are tested and false-alert/missed-drowning behavior is reviewed. The video test is frame-rich but comes from one held-out source video, so these metrics do not establish general performance across pools or camera angles.

Evaluation outputs are under `runs/detect/runs/detect/runs/video_eval/finetuned_9u_holdout` and `runs/detect/runs/detect/runs/video_eval/finetuned_roboflow_test`.

## Runtime alert follow-up (2026-12-04)

The earlier crop-based tracker/risk pipeline was benchmarked at 5 processed FPS on 13 workspace source clips. It produced no confirmed packet during the single explicitly annotated drowning segment in `9uJazpj9xPw.mp4` (42.93–82.60 seconds), despite the fine-tuned detector's higher frame-level mAP.

An experimental full-frame inference path now associates behavior boxes with person tracks. With image size 1280, confidence 0.30, and 0.4-second confirmation, it emitted four DROWNING packets and five SUBMERGED packets on the labeled excerpt. On the manually reviewed safe-swimming `pool_test.mp4`, it emitted no confirmed packets and recorded six `Potential Risk` observations. It also emitted many packets on rescue clips without independent frame/event labels, so these cannot be counted as correct detections. The runtime remains an experimental software demo, not a validated safety detector. See `docs/model-evaluation.md` for the clip-by-clip results and limitations.
