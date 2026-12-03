# Models: setup, configuration, calibration and performance

RTVIS runs three real models. No result shown as "live" is simulated.

| Task | Model | Runtime | Where |
| --- | --- | --- | --- |
| Person and object detection | **YOLOv8n** (`yolov8n.pt`, COCO-80, Ultralytics) | PyTorch (CPU or CUDA) | `backend/app/vision/detector.py` |
| Weapon-class detection | **YOLOv8s pretrained on Open Images V7** (601 classes, Ultralytics) | PyTorch (CPU or CUDA) | `backend/app/vision/weapons.py`, `backend/app/services/weapon_stage.py` |
| Multi-object tracking | **ByteTrack** (Ultralytics `bytetrack.yaml`, `persist=True`) | in-process | same |
| Face detection | **SCRFD-10G** (`det_10g.onnx`, InsightFace `buffalo_l`) | ONNX Runtime | `backend/app/vision/face.py` |
| Face embedding | **ArcFace ResNet-50** (`w600k_r50.onnx`, 512-d, trained on WebFace600K) | ONNX Runtime | same |
| Matching | Cosine similarity of L2-normalised embeddings against authorized templates | NumPy | `FaceMatcher` |
| Low-light enhancement | CLAHE on the L channel + gamma correction (OpenCV) | OpenCV | `backend/app/vision/types.py` |

## Download and verify

```bash
cd backend
python -m app.cli download-models            # yolov8n.pt (6.5 MB) + buffalo_l (289 MB zip, 326 MB unpacked)
python -m app.cli download-models            # also downloads yolov8s-oiv7.pt unless --skip-weapon is used
python -m app.cli download-models --skip-weapon
python -m app.cli download-models --prune    # keep only det_10g.onnx + w600k_r50.onnx; models/ shrinks to ~189 MiB
python -m app.cli download-models --skip-face   # detector only
python -m app.cli check-models               # loads the models and prints their status (exit code 1 on failure)
```

- **Sources.** `yolov8n.pt` comes from the official Ultralytics GitHub release assets, and `buffalo_l` from the official InsightFace model zoo (downloaded by `insightface.app.FaceAnalysis`). Files go to `MODEL_DIR` (default `backend/models`): `models/yolov8n.pt` and `models/insightface/models/buffalo_l/*.onnx`.
- **Pruning.** `--prune` loads the analyzer, records which ONNX files were actually used (`model_file` of each loaded model), deletes the rest of the pack (landmark, gender/age models) and the zip, and verifies the result. In the Docker build this freed 418 MB.
- **Offline installs.** Copy the `models/` directory from a machine with internet access, or mount it into the container (`./backend/models:/app/backend/models:ro`) and build with `DOWNLOAD_MODELS=false`.
- **UI check.** **Settings → System & models** shows each model's state, weights presence, runtime/device and the number of loaded templates. **Load models** runs `POST /api/system/models/load`.

Without weights the API and UI still work. Starting a live camera then fails with a clear error, and the System page shows the missing model. DEMO cameras run without models.

## Weapon-class detection model

The weapon stage uses **YOLOv8s pretrained on Open Images V7** (601 classes), stored as `backend/models/yolov8s-oiv7.pt`. The file is gitignored and is about 22 MB. The official download URL is <https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8s-oiv7.pt>; its SHA-256 is `4663086e1b8edbc4202a9ec589b03195ed149ef8aa8beeb4b503e0e35ff1731a`. `download-models` checks this hash while downloading, and `check-models` loads the file and prints its status.

If the Open Images V7 file is missing, RTVIS falls back to the COCO YOLOv8n person/object model. That fallback has reduced weapon coverage: **knife, scissors and baseball bat only**. **Settings → System & models** shows whether the active source is `oiv7` or `coco-fallback`; if the weapon stage fails, only that stage is disabled. Browser cameras, webcams, RTSP feeds and uploads share the weapon stage. DEMO mode uses scripted boxes labelled **DEMO PROP** and records `model_source=demo-script`, `synthetic=true`; it is not model output.

### Alert rule and configuration

On the personal camera, the first match is shown immediately after its inference result reaches the viewer: **Possible knife**, with a dashed box. The system requires at least two analysed frames before it can save a camera alert. A solid box is a repeated model observation, **not** human verification. In contrast, photo analysis reports a single observation and does not store an alert.

Browser frames are offered to the weapon detector independently of the face-processing loop. A slow face analysis need not finish before the detector can sample the next camera frame. Each stage reads the latest frame, rather than accumulating a backlog. On existing installations the saved **Weapon analysis interval (frames)** is preserved. To use the new-install sampling cadence, an administrator can select **2** under **Settings → Recognition & processing**; the two-observation confirmation rule is separate.

While a frame is being analysed, the stage can retain one independent capture from the following half-second. If a new candidate appears, that nearby capture gets its **own inference**; only another matching observation can confirm it. Ordinary negative frames do not trigger a second inference. This prevents a fast-moving subject from being replaced by the background before the confirmation check. An alert can arrive after the object left the picture: review the timestamped evidence rather than treating the overlay as proof that an object is still there.

`WeaponTracker` allows at most **2** missed analyses (`max_gap=2`). After **4 s** without a fresh match, even a detection in the same place starts a new candidate. Matching normally requires overlapping boxes. For a single knife whose box changes from long and horizontal to long and vertical (or vice versa), adjacent detections can also match if the boxes intersect and have nearly the same centre and length. This exception cannot bridge a missed analysis, unrelated labels, or competing objects. Alerts have a per-camera, per-family (bladed / firearm / tool / generic) cooldown (default **30 s**). A generic `weapon` label can match a specific label by ordinary overlap; incompatible families never merge.

Process-level environment variables:

| Variable | Default | Effect |
| --- | --- | --- |
| `ENABLE_WEAPON_DETECTION` | `true` | Enable the weapon stage. |
| `WEAPON_MODEL_PATH` | `backend/models/yolov8s-oiv7.pt` | Primary Open Images V7 weights file. |
| `WEAPON_CONFIDENCE` | `0.25` | Primary model confidence threshold. |
| `WEAPON_SUPPLEMENT_PATH` | `models/yolov8s.pt` | Optional COCO model used alongside the primary model for the `knife` class. Not a firearm model. |
| `WEAPON_SUPPLEMENT_MIN_CONFIDENCE` | `0.35` | Floor for supplemental knife predictions; a higher configured detection threshold still applies. |
| `WEAPON_IMGSZ` | `640` | Weapon-model inference size in pixels. |

Admin-only runtime settings in **Settings → Recognition & processing**:

| Setting | Default | Effect |
| --- | --- | --- |
| `weapon_detection_enabled` | `true` | Enable weapon-class detection. |
| `weapon_confidence` | `0.25` | Confidence threshold, range 0.05–0.95. |
| `weapon_classes` | `knife, kitchen knife, dagger, sword, axe, handgun, rifle, shotgun, weapon` | Default classes; opt-in tools are scissors, baseball bat, hammer, chainsaw, and bow and arrow. |
| `weapon_frame_interval` | `2` | Offer every second processed frame when scanning. A new candidate requests a follow-up without waiting for the full interval. Explicitly saved intervals are retained. |
| `weapon_min_hits` | `2` | Confirm after this many actual observations (2–10); a single frame does not save a live alert. |
| `weapon_alert_cooldown_seconds` | `30` | Per-camera, per-family cooldown. |

### December 3: angle coverage with the existing weights

The primary detector still sees the original frame. When the `knife` class and its COCO supplement are available, the supplement sees the image turned 180° instead of repeating the upright view. Its boxes are mapped back to the original image. There is no third model pass, no change to face recognition or confidence thresholds, and no retraining on the evaluation set. Other enabled classes benefit from earlier frame sampling, not a new class-specific model.

On 48 labelled positive photos and 48 negative-control photos, evaluated both as supplied and after a 90° image rotation, the results were:

| Measure | Previous upright supplement | Half-turn supplement |
| --- | ---: | ---: |
| Annotated boxes with a matching location, original photos (IoU ≥ 0.5) | 59/108 | 59/108 |
| Annotated boxes with a matching location, rotated photos | 32/108 | 36/108 |
| Positive photos with a localized box, original / rotated | 31/48 · 15/48 | 30/48 · 16/48 |
| Negative views with a prediction, original / rotated | 0/48 · 2/48 | 0/48 · 0/48 |
| Warm total detector time, CPU median / p95 | 374 / 505 ms | 373 / 523 ms |

The gain is modest. It improved annotation coverage in rotated photos, not the total number of positive photo views with a localization. Each annotation is matched to its best overlapping prediction; this is **not** one-to-one average precision, and paired rotations are not independent photos. The model still missed most rotated targets. These numbers do not measure arbitrary physical viewpoints, edge-on objects, blur, occlusion, or performance on your camera. The latency gains in the live replay come from the camera pipeline, not from a faster neural network. See [aggregate results](evidence/weapon_orientation_2026-12-03.json) and the [angle benchmark](../scripts/weapon_orientation_eval.py). Use its `--cache` option with a cache prepared by `scripts/weapon_eval.py fetch`.

### Historical primary-model baseline: why 640 px

YOLOv8s-oiv7 is used instead of the nano Open Images V7 model because at confidence **0.25** the nano model raised alerts on only **69/323 (21.4%)** positive images, while the `s` model is the measured release choice. The default **640 px** input is the speed/coverage choice for the CPU pipeline: weapon-stage latency is a median **114.5 ms** and p95 **172.1 ms** per image at 640 px. At 960 px the median is **205.5 ms** with no gain in the measured set, so the larger input costs more without improving this evaluation.

### Historical primary-model performance at the default threshold

The evaluation used Open Images V7 validation photographs: **323** positive images with a human-drawn weapon box and **600** images not annotated as containing a weapon. These are photo results for the **primary model alone**: the percentages below are not end-to-end camera accuracy, and the latency excludes the supplemental model, camera capture, and display. All rows use confidence **0.25** and 640 px unless noted. Full reports: [640 px text](evidence/weapon_model_eval_640.txt), [640 px JSON](evidence/weapon_model_eval_640.json), and [960 px comparison](evidence/weapon_model_eval_960.txt).

| View | Result |
| --- | --- |
| Overall alert sensitivity | **114/323 (35.3%)** positive images raised an alert; **113/323 (35.0%)** had a localised box (IoU ≥ 0.5); box precision **0.986**. |
| Per class (images with an alert) | Knife **39/59 (66.1%)**; kitchen knife **14/25 (56.0%)**; dagger **26/40 (65.0%)**; sword **4/24 (16.7%)**; handgun **13/17 (76.5%)**; rifle **60/86 (69.8%)**; shotgun **24/39 (61.5%)**; generic weapon **16/135 (11.9%)**. |
| By object size (ground-truth boxes found) | Small <1% of frame **0/103**; medium 1–10% **17/196 (8.7%)**; large >10% **194/396 (49.0%)**. |
| False alerts | **0/600** overall: **0/300** with people and **0/300** without people. |
| Weapon-stage latency (CPU) | 640 px: median **114.5 ms**, p95 **172.1 ms**; 960 px: median **205.5 ms**, no gain (**114/323** alerts, **2/600** false alerts). |

### Reproduce the evaluation

`scripts/weapon_eval.py` fetches the held-out Open Images V7 annotations and images, then evaluates one or more weight files. The cache is safe to re-use:

```bash
backend/.venv/bin/python scripts/weapon_eval.py fetch --cache data/runtime/weapon_eval
backend/.venv/bin/python scripts/weapon_eval.py run --cache data/runtime/weapon_eval \
  --weights backend/models/yolov8n-oiv7.pt backend/models/yolov8n.pt \
  --out docs/evidence/weapon_model_eval.txt
```

The script reports sensitivity, IoU ≥ 0.5 localisation, false alerts and CPU latency. Its negatives are not annotated as containing a weapon, which is weaker than verified weapon-free.

### Limitations

The measurements are close-up photos; CCTV footage generally has smaller, blurrier objects and should have lower sensitivity. In the evaluation, small objects covering <1% of the frame were found **0/103** times. Partly hidden, dark or small objects are often missed. Kitchen tools, phones and toys can look like weapon-class objects, so every alert needs human review. A photo check is a single observation; live alerts use multi-frame confirmation and should not be treated as equivalent evidence.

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
| Open Images V7 images | CC BY 2.0 | Attribute the source images when redistributing evaluation or sample images. |
| Open Images V7 annotations | CC BY 4.0 | Attribute the annotations when redistributing derived evaluation material. |
| InsightFace pretrained models (`buffalo_l`) | Non-commercial research use only | Commercial deployments must license the models from InsightFace or substitute a commercially licensed face model. |
| InsightFace library | MIT | |
| ONNX Runtime, OpenCV, PyTorch | MIT / Apache-2.0 / BSD | |

To substitute models, implement the same small interfaces: `YoloTracker.track()` returning `Detection` objects, and `FaceAnalyzer.faces()` / `analyze_crop()` / `enrollment_quality()` returning 512-d (or any fixed-size) normalised embeddings. Then re-enroll, since templates are tied to `model_name`.
