# AquaGuard AI — Model and Video Evaluation

Updated: 2026-12-04. Detailed pre-hardware status: **docs/software-milestone-pre-hardware.md**.

## Detector checkpoint comparison

Weights were evaluated with the same data splits. The default remains train-5 because the fine-tuned checkpoint loses performance on the existing image test.

| Model | Test set | Precision | Recall | mAP@50 | mAP@50–95 |
| --- | --- | ---: | ---: | ---: | ---: |
| train-5 (default) | Roboflow image test, 747 images | 85.99% | 76.33% | 84.03% | 49.31% |
| Lifeguard fine-tune, 20 epochs | Roboflow image test, 747 images | 81.90% | 73.70% | 81.30% | 45.00% |
| train-5 (default) | held-out video frames, 1,190 frames | 15.23% | 61.66% | 5.69% | 1.94% |
| Lifeguard fine-tune, 20 epochs | held-out video frames, 1,190 frames | 21.30% | 61.90% | 18.50% | 6.91% |

For the held-out video, Drowning-class mAP@50 increased from 7.44% to 30.30% with the fine-tuned model; its Drowning-class recall was 36.1%. The held-out set comes from one source video. These bounding-box scores do not measure the temporal alert system.

## Full pipeline benchmark

Both models were run through the same current tracker and risk logic on the same 13 source clips at 5 processed FPS. All 13 clips completed for each weight. The 13,572 processed frames and 52,512 track observations are identical because person detection and tracking use the same YOLO person detector. Candidate = Lifeguard fine-tune; train-5 = current default. R counts Potential Risk rows; D/S count emitted DROWNING/SUBMERGED UDP packets.

| Source clip | Frames | Candidate R/D/S | train-5 R/D/S |
| --- | ---: | ---: | ---: |
| pool_test.mp4 | 144 | 18 / 0 / 0 | 190 / 0 / 0 |
| drowning_test.mp4 | 225 | 0 / 0 / 0 | 0 / 0 / 0 |
| commons_pool_2019_360p.mov | 252 | 0 / 0 / 0 | 0 / 0 / 0 |
| vm1SOtbe-JE.mp4 | 354 | 0 / 0 / 0 | 67 / 0 / 0 |
| lvS0S6X3_xc.mp4 | 376 | 0 / 0 / 0 | 25 / 2 / 0 |
| wavepool_lifeguard_rescue_3.mp4 | 524 | 0 / 0 / 0 | 94 / 0 / 0 |
| real_drowning_pool_segment.mp4 | 600 | 0 / 0 / 0 | 11 / 0 / 0 |
| PuAfTA2wf7o.mp4 | 644 | 18 / 0 / 0 | 276 / 2 / 0 |
| real_drowning.mp4 | 1,508 | 1 / 0 / 0 | 17 / 0 / 0 |
| 9uJazpj9xPw.mp4 | 2,534 | 2 / 0 / 0 | 651 / 30 / 10 |
| pool_rescue_training.mp4 | 6,022 | 0 / 0 / 0 | 19 / 0 / 0 |
| commons_crowd_stress_test.mp4 | 137 | 0 / 0 / 0 | 0 / 0 / 0 |
| commons_pool_2019_test.mp4 | 252 | 0 / 0 / 0 | 0 / 0 / 0 |

The fine-tuned model emitted no confirmed alerts on this benchmark. The default model emitted 34 DROWNING and 10 SUBMERGED UDP packets across three clips. These are repeated packets during sustained alerts, not 44 unique events. There are insufficient event labels to decide whether every alert was a true or false alarm.

## Labeled event and threshold check

The available CVAT XML marks a drowning segment in 9uJazpj9xPw.mp4 from 42.93s to 82.60s. Neither weight produced a confirmed alert within that labeled event: measured event recall is 0/1 for both models on the only explicit video event available. The default model's 40 alert packets in that source occur at later times, including 124s, 205s and 355–500s; those periods lack independent event labels.

The manually reviewed safe pool_test.mp4 produced zero confirmed alerts at the default confidence threshold 0.72 for both models. A calibration trial with the fine-tuned model at confidence 0.30 produced zero confirmed alerts on the labeled positive segment, while safe pool_test.mp4 produced 20 confirmed observations and four DROWNING UDP packets. Lowering the confidence threshold therefore did not recover the labeled event and introduced clear false alarms on the safe clip.

Two train-5 alerts in lvS0S6X3_xc.mp4 occurred at 33.2s and 34.2s, outside its annotated drowning interval ending at 25s. The reviewed frame shows a crowded wave pool with people on floats and no visible emergency. These are likely false alerts, but events outside the annotated interval have not been fully adjudicated. The review montage is outputs/benchmark_train5_alert_review.jpg.

## Conclusion

The fine-tuned model improves the held-out video detection metric but remains unsuitable for confirmed drowning alerts; the default model emits alerts without catching the sole explicitly labeled event. Neither checkpoint has validated drowning recall or false-alarm rate across pool conditions. The system remains a software prototype that requires a larger, independently labeled event set and human review before any safety use.

CSV outputs:

- outputs/workspace_video_benchmark.csv — fine-tuned candidate
- outputs/workspace_video_benchmark_train5.csv — default train-5 checkpoint
- Per-video tracks and alerts: outputs/ and outputs/benchmark_train5/
