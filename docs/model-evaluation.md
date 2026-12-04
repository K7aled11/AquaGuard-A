# AquaGuard AI — Model and Pipeline Evaluation

Updated: 2026-12-04. The pipeline runs on the laptop; the ESP32 receives UDP motor commands only when explicitly configured.

## Detector checkpoint metrics

Both checkpoints use the same image and held-out video splits. `train-5` is the original baseline; `aquaguard_behavior_n_video.pt` is the bundled YOLO11n video fine-tune.

| Model | Test set | Precision | Recall | mAP@50 | mAP@50–95 |
| --- | --- | ---: | ---: | ---: | ---: |
| train-5 baseline | Roboflow image test, 747 images | 85.99% | 76.33% | 84.03% | 49.31% |
| bundled fine-tune | Roboflow image test, 747 images | 81.90% | 73.70% | 81.30% | 45.00% |
| train-5 baseline | Held-out video frames, 1,190 frames | 15.23% | 61.66% | 5.69% | 1.94% |
| bundled fine-tune | Held-out video frames, 1,190 frames | 21.30% | 61.90% | 18.50% | 6.91% |

On the held-out video, Drowning-class mAP@50 increased from 7.44% to 30.30%; Drowning-class recall was 36.1%. The test set comes from one source video. These are frame-level bounding-box metrics, not full-system event accuracy.

## Why inference mode changed

The previous pipeline ran a behavior detector on enlarged person crops (`crop` mode). On the one labeled source event, that path produced no Drowning rows and no confirmed alert. A probe on 119 held-out image crops found Drowning detections in 26 full-frame inferences but none after person-crop inference. This pointed to a mismatch between the detector's training inputs and its runtime crops.

The current experimental default detects behavior on the full frame at 1280 pixels and associates each behavior box with the best overlapping person track. It uses Drowning confidence 0.30 and requires 0.4 seconds of evidence. The mode, image size, confidence and confirmation duration can be changed from the CLI. These settings were selected to reproduce the one labeled event, not calibrated across pools.

## Full-pipeline runs

All runs below used the bundled fine-tuned model, the same YOLO11s person detector, and a 5 FPS sample rate. `R` is the number of `Potential Risk` track rows; `D` and `S` are UDP packet counts, not unique events.

### Earlier crop-mode benchmark

| Source clip | Processed frames | R / D / S |
| --- | ---: | ---: |
| pool_test.mp4 | 144 | 18 / 0 / 0 |
| drowning_test.mp4 | 225 | 0 / 0 / 0 |
| commons_pool_2019_360p.mov | 252 | 0 / 0 / 0 |
| vm1SOtbe-JE.mp4 | 354 | 0 / 0 / 0 |
| lvS0S6X3_xc.mp4 | 376 | 0 / 0 / 0 |
| wavepool_lifeguard_rescue_3.mp4 | 524 | 0 / 0 / 0 |
| real_drowning_pool_segment.mp4 | 600 | 0 / 0 / 0 |
| PuAfTA2wf7o.mp4 | 644 | 18 / 0 / 0 |
| 9uJazpj9xPw.mp4 | 2,534 | 2 / 0 / 0 |
| real_drowning.mp4 | 1,508 | 1 / 0 / 0 |
| pool_rescue_training.mp4 | 6,022 | 0 / 0 / 0 |

This crop-mode run did not emit any confirmed alert on the only labeled drowning event.

### Current experimental full-frame settings

Settings: `--behavior-mode frame --behavior-image-size 1280 --drowning-min-confidence 0.30 --drowning-confirm-seconds 0.4`.

| Clip | Processed frames | R / D / S | Ground-truth status |
| --- | ---: | ---: | --- |
| Labeled event excerpt, 42.93–82.60 s | 199 | 7 / 4 / 5 | One explicitly labeled drowning interval |
| pool_test.mp4 | 144 | 6 / 0 / 0 | Manually reviewed safe-swimming video |
| commons_pool_2019_360p.mov | 252 | 0 / 0 / 0 | Empty pool in sampled frames; not a swimmer negative test |
| drowning_test.mp4 | 225 | 0 / 0 / 0 | No independent event labels |
| real_drowning_pool_segment.mp4 | 600 | 20 / 13 / 0 | No independent event labels |
| real_drowning.mp4 | 1,508 | 24 / 17 / 1 | No independent event labels |
| wavepool_lifeguard_rescue_3.mp4 | 524 | 169 / 88 / 27 | No independent event labels |

The event excerpt produced its first DROWNING packet 5 seconds after the excerpt started (approximately 47.93 seconds in the source). The safe swimming video produced no DROWNING or SUBMERGED packets, but it did produce six `Potential Risk` observations. The rescue clips produced many packets; without reviewed event timing, those may be correct alerts, false alarms, or both. The filenames are not ground truth.

### Threshold sweep on the same two clips

| Drowning confidence | Continuous confirmation | Labeled event D / S | Safe `pool_test` D / S |
| ---: | ---: | ---: | ---: |
| 0.25 | 0.4 s | 4 / 5 | 0 / 0 |
| **0.30 (default)** | **0.4 s** | **4 / 5** | **0 / 0** |
| 0.35 | 0.4 s | 1 / 0 | 0 / 0 |
| 0.40 | 0.4 s | 0 / 0 | 0 / 0 |
| 0.25 | 0.6 s | 0 / 0 | 0 / 0 |

The default is the highest tested confidence that still kept the event's four DROWNING packets, with the shortest confirmation that produced no confirmed packet in this one safe clip. Because the same single event was used to choose these settings, this is calibration evidence, not an independent validation result.

## Interpretation

The full-frame mode changes the result on the single labeled event from 0/1 confirmed alerts to 1/1, with four repeated DROWNING packets during that event. This is meaningful progress for the software demo, but one positive interval and one manually reviewed safe-swimming clip are far too small to estimate general recall or false-alarm rate. No results here establish safe autonomous motor control. Keep the ESP32 at its default localhost destination unless conducting a supervised bench test.

More independently labeled pool videos are required, especially safe swimming, submersion, rescues, different camera angles, and hard negatives. Preserve source-video separation in train/validation/test splits and review each emitted alert before tuning the time threshold further.
