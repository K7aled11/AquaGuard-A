# Demo clip

`pool_demo.mp4` is a five-second, 5 FPS, 640×360 excerpt from the project's `pool_test.mp4` safe-swimming video. It is included only so a fresh checkout can run the real inference pipeline without downloading the full dataset. It is not an evaluation set, contains no event labels, and should not be expected to produce a drowning alert.

Run it with `python main.py` from the repository root. The script uses the bundled behavior checkpoint and person detector, then writes tracking and alert CSVs under `outputs/`.
