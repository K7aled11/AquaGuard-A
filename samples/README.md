# Demo videos

- `pool_demo.mp4` is a five-second, 5 FPS, 640×360 excerpt from the project's safe-swimming `pool_test.mp4`. It checks that a fresh checkout can run the real vision pipeline; no drowning alert is expected.
- `labeled_drowning_event.mp4` is a 39.7-second excerpt from the CVAT-labeled segment of `9uJazpj9xPw` (42.93–82.60 seconds). On the development laptop, the current experimental settings emitted 4 DROWNING and 5 SUBMERGED UDP packets. One labeled event is not enough to estimate general recall or the false-alarm rate.

The second clip comes from the source video `https://www.youtube.com/watch?v=9uJazpj9xPw` and is included only to reproduce the local software evaluation. Neither clip is a deployment or lifeguard validation set.

Run from the repository root:

```powershell
python main.py --source samples\pool_demo.mp4
python main.py --source samples\labeled_drowning_event.mp4
```
