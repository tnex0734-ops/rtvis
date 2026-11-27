# RTVIS release facts (2026-11-27) — verified, use these exact values

Repository: /home/ubuntu/rtvis (GitHub private repo tnex0734-ops/rtvis). Do NOT run git commands.

## Wording rules (mandatory)
- AI output is advisory; a human must verify. Say "possible weapon-class object", "weapon-class alert".
- Never write "threat", "suspect", "armed person", "attacker". Never link a weapon to a person:
  weapon alerts are object-only events (person_id, sighting_id, tracking_session_id are always NULL).
- DEMO data is synthetic and always labelled DEMO; it is never model output.
- Only state measured numbers listed here. Do not invent figures.

## 1. Weapon-class detection (new)
- Model: YOLOv8s pretrained on Open Images V7 (601 classes), file `backend/models/yolov8s-oiv7.pt`
  (gitignored, ~22 MB), URL https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8s-oiv7.pt,
  sha256 4663086e1b8edbc4202a9ec589b03195ed149ef8aa8beeb4b503e0e35ff1731a (checked on download and by a test).
  Downloaded by `python -m app.cli download-models` (flag `--skip-weapon` to skip). `python -m app.cli check-models` loads and prints status.
- Fallback when the file is missing: the COCO YOLOv8n person/object model, reduced coverage: knife, scissors, baseball bat only.
  Settings > System & models shows which is active ("oiv7" vs "coco-fallback"); weapon stage failure disables only that stage.
- Runs as a separate stage in the camera worker on every Nth analysed frame (`weapon_frame_interval`, default 3), on the same
  camera types: DEMO, uploaded video, RTSP, browser camera. In DEMO mode a scripted drawn prop (knife or handgun on alternate
  48 s cycles, on a bench from 6 s to 15 s, labelled "DEMO PROP") exercises the same alert path; model_source "demo-script", synthetic=true.
- Alert rule (WeaponTracker): a candidate box must be seen in at least `weapon_min_hits` analysed frames (default 2), with at most
  2 missed frames between hits (max_gap=2), candidate expires after 4 s unseen; per camera + weapon family (bladed / firearm / tool / generic)
  cooldown `weapon_alert_cooldown_seconds` (default 30 s); one alert per candidate. Generic "weapon" label merges with a specific label; incompatible families never merge.
- Runtime settings (Settings > Recognition & processing, admin only): weapon_detection_enabled (default true), weapon_confidence (default 0.25,
  0.05–0.95), weapon_classes (default: knife, kitchen knife, dagger, sword, axe, handgun, rifle, shotgun, weapon; opt-in tools: scissors,
  baseball bat, hammer, chainsaw, bow and arrow — off by default because they are common in normal use), weapon_frame_interval (3), weapon_min_hits (2),
  weapon_alert_cooldown_seconds (30). Env: ENABLE_WEAPON_DETECTION, WEAPON_MODEL_PATH, WEAPON_CONFIDENCE, WEAPON_IMGSZ (640).
- Stored as DetectionEvent event_type "weapon_detected", detection_class e.g. "kitchen knife", confidence, bbox, evidence JPEG with the box drawn
  (if store_evidence on), metadata: label, family, model, model_source, hits, seconds_to_confirm, confidence_threshold, advisory text.
- Human review: operator/admin mark each alert "Confirm weapon present" (verified) or "False alarm" (rejected), optional note; viewer read-only. Audited.
- Where it shows: red boxes "Possible <class> · verify" in Live and Analyse; red alert bar under the header (count of unreviewed alerts,
  "Review now"), toast on each new alert (max one per 15 s); Sightings & alerts > "Weapon alerts" tab (`/sightings?tab=weapons`) with class,
  camera, time, source and review filters; Dashboard "Weapon-class alerts" card and chart series; reports (JSON/CSV/PDF) have a weapon-class section
  (total, by class, reviewed / confirmed / false alarm; `include_weapons` option).
- API: GET /api/events/weapon-summary (unreviewed count, latest, model state); GET /api/events?event_type=weapon_detected; POST /api/events/{id}/review.
- Measured accuracy (Open Images V7 validation photographs; 323 positive images with a human-drawn weapon box, 600 images with no weapon labelled;
  evidence docs/evidence/weapon_model_eval_640.txt|json and _960; CPU):
  * Default settings (confidence 0.25, 640 px), default classes: alert raised on 114/323 positive images (35.3%), localised (IoU>=0.5) 113/323 (35.0%),
    false alerts 0/600 (0/300 with people, 0/300 without), box precision 0.986.
  * Per class at 0.25 (images with an alert): knife 39/59 66.1%, kitchen knife 14/25 56.0%, dagger 26/40 65.0%, sword 4/24 16.7%,
    handgun 13/17 76.5%, rifle 60/86 69.8%, shotgun 24/39 61.5%, generic "weapon" 16/135 11.9%.
  * By object size at 0.25 (ground-truth boxes found): small <1% of frame 0/103, medium 1–10% 17/196 (8.7%), large >10% 194/396 (49.0%).
  * Weapon stage latency per image (CPU): median 114.5 ms, p95 172.1 ms at 640 px; 960 px: median 205.5 ms, no gain (114/323 alerts, 2/600 false alerts).
  * yolov8n-oiv7 at 0.25: only 69/323 (21.4%) — that is why the "s" model is used.
  * These are close-up photos; CCTV footage has smaller, blurrier objects, so expect lower sensitivity. Partly hidden, dark or small objects are often missed;
    kitchen tools, phones or toys can be mistaken for weapons.
- Licences: YOLOv8 code and the Open Images V7 weights are AGPL-3.0 (Ultralytics); a commercial/closed deployment needs an Ultralytics licence.
  Open Images images CC BY 2.0, annotations CC BY 4.0. InsightFace buffalo_l: non-commercial research use only.

## 2. Analyse video / photo (new page `/analyze`)
- Video tab (admin to upload/run; everyone can read results): drag-and-drop or choose a file (mp4/avi/mov/mkv/webm, max 500 MB, MAX_UPLOAD_MB),
  upload progress bar, or "Analyse this sample" on bundled sample videos. Each video becomes an upload camera "VID-xxxx" (location "Uploaded video")
  processed by the same live pipeline (YOLOv8n + ByteTrack people/objects, InsightFace faces, weapon stage), about 9–10 frames/s on CPU
  (15 s sample clip completed at ~9 fps). Page shows the live picture with boxes, progress bar and time, counts (people tracked, recognised,
  unknown faces, objects, weapon-class alerts), weapon alerts with evidence pictures and review status, recognised people, object classes,
  plus "Analyse again", "Stop", "Delete" (admin; recorded events are kept for the audit trail) and next-step links. Past videos table.
- Photo tab (operator or admin): upload a photo or click a sample photo; instant check returns faces (AI match with similarity vs threshold, or not recognised),
  objects and weapon-class objects, drawn as boxes on the photo with the same colours as Live. Nothing is stored for a photo check.
- API: POST /api/analyze/video (multipart file + name, admin, 201), GET /api/analyze/videos, GET /api/analyze/videos/{id}, POST /api/analyze/photo
  (operator+), GET /api/analyze/samples, GET /api/analyze/samples/{key}/file, POST /api/analyze/sample {"key"} (admin, 201; videos only).
- Sample keys: weapon-video (data/samples/video/weapon_photo_sample.mp4, 15 s slow pan over the knife, handgun and car photos: expected 1 knife alert,
  1 handgun alert, nothing for the car), walkthrough-video (synthetic_walkthrough.mp4), pedestrians-video (vtest.avi, OpenCV sample), person-a, person-b,
  person-a-alt, person-c (synthetic faces), knife-photo, handgun-photo, negative-photo (car).
- Verified live (docs/evidence/live_analyze_check.txt, 33 PASS): knife photo -> knife 0.85; car photo -> no weapon; Person C face found, not recognised;
  sample video -> 2 alerts (knife 0.85, handgun 0.94), source_mode live, person_id None, evidence present; COCO also reported cell phone x2, suitcase x1 in the clip.

## 3. Guided face registration (new)
- People & faces page: "Register a face (guided)" (admin) opens a 3-step wizard; "Add record only" keeps the old form. Link `/people?register=1`.
- Step 1 details + consent (roll number, name, consent confirmation; "Use sample Person A/B" prefill SYN-A001 / SYN-B001). Creates an authorized person.
  If the roll number exists (409) it offers "Add photos to this person".
- Step 2 choose 1+ photos (or the sample photos); each is checked: one clear face, at least 80 px wide, not already enrolled ("This image is already enrolled."),
  not someone else's face.
- Step 3 per-photo result (accepted / reason), and whether the person is now recognisable; next steps: test with a different photo (Analyse > Photo),
  analyse the walkthrough video, add more photos, open profile, register someone else.
- Verified: a different photo of Person A gave "AI match: Synthetic Person A (SYN-A001), similarity 0.91 vs threshold 0.45".

## 4. Easier interface (new)
- "Start here" page at `/` (Dashboard moved to `/dashboard`): 5-step "How RTVIS works" explanation and six task cards: Watch the demo, Analyse a video,
  Check a photo, Register a face, Review alerts, Search & trace.
- Sidebar groups: Start (Start here, Dashboard) · Watch & analyse (Live monitoring, Analyse video / photo) · Review & records (Sightings & alerts, Search & trace, Reports)
  · Set up (People & faces, Cameras, Settings) · Help (Guide & demo steps).
- "How this page works" panel on every main page (closable, remembered per browser). Welcome tour rewritten in plain language (six steps, shows once per role; Tour button reopens).
- Guide page `/guide`: page list, what each role can do, step-by-step tasks, weapon-class limits card.
- Box colours everywhere: lime = registered person (AI match), white = person not recognised, grey = pending, cyan = object, red = possible weapon (verify); dashed = not yet confirmed.
- Password-free demo: login page "Explore without signing in" as Admin / Operator / Viewer; "Viewing as" switch in the top bar; "Exit demo". DEMO camera DEMO-CAM-01.

## 5. Fixes in this release
- Demo generator: the same DEMO identity could appear on two simultaneous tracks; now one identity is never on screen twice (falls back to Unknown). Test tests/test_demo_scene.py.
- Camera status: a finished video was announced as {"state":"completed","running":true} (thread still alive), so the UI showed Stop; terminal states now always report running=false. Test in test_analyze.py (fails without the fix).
- Undefined Tailwind colour tokens (signal-200/700/900/950, fault-200) added; new scripts/check_color_tokens.py guards it.

## 6. New scripts
- scripts/live_analyze_check.py — API check of photos, sample video, alerts against a running server (no password; demo admin).
- scripts/ux_walkthrough.py — Playwright walkthrough of tour, Start here, demo, photo check, guided registration, recognition, sample video, review, dashboard, viewer role; screenshots docs/screenshots/ux-01..15.
- scripts/check_color_tokens.py — fails if a Tailwind colour class is not defined in the theme.
- scripts/weapon_eval.py — reproducible weapon-model evaluation on Open Images V7 (writes report txt/json; evidence docs/evidence/weapon_model_eval_640/960.*). scripts/make_weapon_sample_video.py — builds data/samples/video/weapon_photo_sample.mp4 from the three attributed photos.

## 7. Test results this release
- Backend pytest: 133 passed, 0 failed, 0 skipped in 176.6 s (docs/evidence/pytest_full_2026-11-27.txt), 15 test files incl. new test_weapons.py (14), test_analyze.py (10), test_demo_scene.py (3).
- UX walkthrough 10/10 PASS, 0 console errors (docs/evidence/ux_walkthrough.txt); demo smoke 5/5 PASS; UI smoke 18 routes + tablet, no console/page/server errors;
  axe audit 18 pages, 0 violations (docs/evidence/a11y_audit_2026-11-27.txt); live analyse check 33 PASS; frontend typecheck + build PASS.
