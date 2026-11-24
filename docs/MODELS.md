# Models: setup, configuration, calibration and performance

RTVIS runs three real models. No result shown as "live" is simulated.

| Task | Model | Runtime | Where |
| --- | --- | --- | --- |
| Person and object detection | **YOLOv8n** (`yolov8n.pt`, COCO-80, Ultralytics) | PyTorch (CPU or CUDA) | `backend/app/vision/detector.py` |
| Multi-object tracking | **ByteTrack** (Ultralytics `bytetrack.yaml`, `persist=True`) | in-process | same |
| Face detection | **SCRFD-10G** (`det_10g.onnx`, InsightFace `buffalo_l`) | ONNX Runtime | `backend/app/vision/face.py` |
| Face embedding | **ArcFace ResNet-50** (`w600k_r50.onnx`, 512-d, trained on WebFace600K) | ONNX Runtime | same |
| Matching | Cosine similarity of L2-normalised embeddings against authorized templates | NumPy | `FaceMatcher` |
| Low-light enhancement | CLAHE on the L channel + gamma correction (OpenCV) | OpenCV | `backend/app/vision/types.py` |

## Download and verify

```bash
cd backend
python -m app.cli download-models            # yolov8n.pt (6.5 MB) + buffalo_l (289 MB zip, 326 MB unpacked)
python -m app.cli download-models --prune    # keep only det_10g.onnx + w600k_r50.onnx; models/ shrinks to ~189 MiB
python -m app.cli download-models --skip-face   # detector only
python -m app.cli check-models               # loads both models and prints their status (exit code 1 on failure)
```

- **Sources.** `yolov8n.pt` comes from the official Ultralytics GitHub release assets, and `buffalo_l` from the official InsightFace model zoo (downloaded by `insightface.app.FaceAnalysis`). Files go to `MODEL_DIR` (default `backend/models`): `models/yolov8n.pt` and `models/insightface/models/buffalo_l/*.onnx`.
- **Pruning.** `--prune` loads the analyzer, records which ONNX files were actually used (`model_file` of each loaded model), deletes the rest of the pack (landmark, gender/age models) and the zip, and verifies the result. In the Docker build this freed 418 MB.
- **Offline installs.** Copy the `models/` directory from a machine with internet access, or mount it into the container (`./backend/models:/app/backend/models:ro`) and build with `DOWNLOAD_MODELS=false`.
- **UI check.** **Settings → System & models** shows each model's state, weights presence, runtime/device and the number of loaded templates. **Load models** runs `POST /api/system/models/load`.

Without weights the API and UI still work. Starting a live camera then fails with a clear error, and the System page shows the missing model. DEMO cameras run without models.

## Configuration

Process-level (environment, see `.env.example`):

| Variable | Default | Notes |
| --- | --- | --- |
| `YOLO_MODEL_PATH` | `models/yolov8n.pt` | Any Ultralytics detection checkpoint (`yolov8s.pt`, `yolov8m.pt`, `yolo11n.pt`, or an exported `.onnx`). Official names are downloaded on first use. |
| `YOLO_IMGSZ` | `640` | Inference size. 960–1280 helps small/distant objects at roughly 2–4× the cost. |
| `FACE_MODEL_NAME` | `buffalo_l` | InsightFace pack name (`buffalo_s` is faster and less accurate). Templates are tagged with the model name; changing the model requires re-enrolling. |
| `FACE_DET_SIZE` | `640` | SCRFD input size for enrollment images and head crops. |
| `INFERENCE_DEVICE` | `auto` | `auto` uses CUDA when it is actually usable, otherwise CPU; `cpu` forces CPU; `cuda` prefers CUDA and falls back to CPU with a warning. The device in use is shown on the System page. |
| `ENABLE_VISION` / `PRELOAD_MODELS` | `true` / `false` | Disable inference entirely, or load models at startup instead of on the first camera start. |

Runtime (database, **Settings → Recognition & processing**, admin only, audited):

| Setting | Default | Range | Effect |
| --- | --- | --- | --- |
| `recognition_threshold` | 0.45 | 0.10–0.95 | Minimum cosine similarity for an AI match; anything lower is *Unknown* |
| `detection_confidence` | 0.35 | 0.05–0.95 | YOLO confidence cut-off |
| `object_classes` | person, backpack, handbag, suitcase, laptop, cell phone, book, bottle | COCO names | Classes detected and tracked |
| `frame_skip` | 3 | 1–60 | Face analysis every N frames per track |
| `max_processing_fps` | 10 | 1–30 | Upper bound on processed frames per second per camera |
| `min_track_frames` | 3 | 1–60 | Frames before a track counts as entered |
| `track_ttl_seconds` | 5 | 0.5–120 | Grace period before a lost track exits |
| `identity_cache_seconds` | 20 | 1–600 | How long a confident identity is reused before re-checking |
| `sighting_dedupe_seconds` | 10 | 0–600 | Suppress repeated `face_recognized` events for the same person |
| `face_min_size` | 36 | 16–400 px | Ignore smaller faces in video (too unreliable) |
| `low_light_enhancement` / `low_light_brightness_threshold` | on / 80 | 5–200 | Enhance crops darker than the threshold before face detection |
| `store_evidence` | on | | Save encrypted face/person crops for review |

## Recognition threshold: why 0.45 and not 0.75

The build pack's sample uses `FACE_RECOGNITION_THRESHOLD=0.75` and asks for the value to be configurable and calibrated rather than treated as universal. RTVIS keeps it configurable but ships **0.45**, based on measured ArcFace (`buffalo_l`) cosine similarities. The raw cosine similarity of `w600k_r50` embeddings is lower for genuine pairs in video than many people expect, and 0.75 would reject a large share of correct matches.

**Still photos** (`tests/test_vision_integration.py`, `scripts/calibrate_threshold.py --samples`; [evidence](evidence/threshold_calibration_samples.txt)):

| Pair | Cosine similarity |
| --- | --- |
| Person A enrolled photo vs. a different photo of A | **0.912** |
| Person B enrolled photo vs. a different photo of B | **0.819** |
| A's photo darkened to mean brightness 23 (CLAHE + gamma applied) vs. A | **0.817** |
| Different people (8 impostor pairs: A–B, A–C, B–C) | 0.092–**0.197** |

**Real video frames** (3,461 face comparisons stored by the live pipeline on `synthetic_walkthrough.mp4`; [evidence](evidence/live_similarity_distribution.txt)):

| Outcome | n | min | 5th pct | median | max |
| --- | --- | --- | --- | --- | --- |
| Matched SYN-A001 (242 of them low-light enhanced) | 486 | **0.753** | 0.757 | 0.903 | 0.913 |
| Matched SYN-B001 | 244 | 0.803 | 0.817 | 0.821 | 0.828 |
| Unknown (non-enrolled person C, partial faces) | 2,731 | 0.167 | 0.177 | 0.194 | **0.219** |

With 0.75, the weakest genuine video matches (0.753) sit right on the threshold. Any real camera with more pose, blur or compression would push correct matches to *Unknown*. With 0.45, there is a margin of about 0.23 above the strongest measured impostor (0.219) and about 0.30 below the weakest genuine match. If the report's 0.75 was on a rescaled score such as `(1 + cos) / 2`, it corresponds to a cosine of 0.5, close to this default.

**These are fictional, AI-generated faces in a controlled video. They are not an accuracy claim.** Calibrate on your own authorized validation set before relying on recognition:

```bash
backend/.venv/bin/python scripts/calibrate_threshold.py --dataset /path/to/validation   # one folder per person
```

The script applies the enrollment quality checks and prints genuine/impostor statistics, FMR/FNMR per threshold, the weakest genuine and strongest impostor pairs, and the separation gap. Include frames captured by your own cameras, because they score lower than ID photos. Raise the threshold if false matches are costlier than misses, then re-check FNMR.

Whatever the threshold, the UI labels every result *AI match* with its similarity, and the policy is human verification before any action ([PRIVACY_SECURITY.md](PRIVACY_SECURITY.md)).

## Detector choice: YOLOv8n instead of YOLOv8s

The build pack's sample config uses `yolov8s.pt`. RTVIS defaults to `yolov8n.pt` because the reference deployment is CPU-only: the nano model keeps the full pipeline (detection + tracking + face analysis) at about 7–10 processed frames/s per camera. Switching is a one-line change and needs no code change:

```bash
YOLO_MODEL_PATH=models/yolov8s.pt     # downloaded automatically on first use
docker build --build-arg YOLO_WEIGHTS=yolov8s.pt -t rtvis .
```

`yolov8s` improves recall on small objects (phones, books) and distant people. It needs about 3.3× the compute of `yolov8n` (28.6 vs 8.7 GFLOPs at 640 px, per Ultralytics' published model table), so expect a proportionally lower frame rate on CPU.

## Measured performance (CPU)

Reference machine: 6 vCPU cloud container, no GPU, Python 3.12, ONNX Runtime CPU provider, PyTorch CPU.

| Measurement | Result | Source |
| --- | --- | --- |
| Full pipeline on the 1280×720 sample video (container, SQLite) | 6.9–9.8 processed fps, 83–128 ms per frame, 1–2 active tracks | [container_smoke_sqlite.txt](evidence/container_smoke_sqlite.txt) |
| Same with PostgreSQL 16 | comparable; 20 live events, A recognized at 0.912 and 0.763 | [container_smoke_postgres.txt](evidence/container_smoke_postgres.txt) |
| Same while a second process competed for the CPU | ~1.9 fps, ~500 ms | observed during development |
| YOLOv8n + ByteTrack on OpenCV `vtest.avi` (768×576), 40 frames | up to 5 people per frame, 6 track IDs, 3 IDs persistent over 20 consecutive frames | [vision_integration_measured.txt](evidence/vision_integration_measured.txt) |
| End-to-end sample video (727 frames) | 16–18 events per run: 6–7 entries/exits, 3 recognitions (A and B), 1 *Unknown* (C), 1 low-light enhancement | same |

The first frame after loading includes model warm-up, which can take about 2.4 s. Event counts vary slightly between runs because the FPS cap and frame timing depend on CPU load.

## GPU

1. Install a CUDA build of PyTorch (`pip install torch --index-url https://download.pytorch.org/whl/cu124`) and `onnxruntime-gpu` instead of `onnxruntime` (uninstall the CPU package first; both provide the same module).
2. Keep `INFERENCE_DEVICE=auto` (or set `cuda`). YOLO then runs on `cuda:0`, and InsightFace uses `CUDAExecutionProvider` with CPU fallback.
3. In Docker, use an NVIDIA CUDA runtime base image, drop the CPU-only PyTorch index in the Dockerfile, and run with `--gpus all`.
4. Confirm on **Settings → System & models**: the detector device should read `cuda:0` and the face runtime `ONNX Runtime (CUDAExecutionProvider, CPUExecutionProvider)`.

GPU execution is implemented and unit-tested for provider selection, but it was **not run on real GPU hardware** during validation ([TEST_RESULTS.md](TEST_RESULTS.md)).

## Licences

| Component | Licence | Implication |
| --- | --- | --- |
| Ultralytics YOLOv8 (code and weights) | AGPL-3.0 | Network use of a modified version requires releasing the source under AGPL; commercial closed-source use needs an Ultralytics Enterprise licence. |
| InsightFace pretrained models (`buffalo_l`) | Non-commercial research use only | Commercial deployments must license the models from InsightFace or substitute a commercially licensed face model. |
| InsightFace library | MIT | |
| ONNX Runtime, OpenCV, PyTorch | MIT / Apache-2.0 / BSD | |

To substitute models, implement the same small interfaces: `YoloTracker.track()` returning `Detection` objects, and `FaceAnalyzer.faces()` / `analyze_crop()` / `enrollment_quality()` returning 512-d (or any fixed-size) normalised embeddings. Then re-enroll, since templates are tied to `model_name`.
