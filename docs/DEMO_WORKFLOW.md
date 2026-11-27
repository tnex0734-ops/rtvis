# Demo workflow

This walkthrough exercises the **real** pipeline (YOLOv8 detection, ByteTrack tracking, InsightFace recognition) on the bundled sample video of fictional, AI-generated people. That bundled video shows actual model output; scripted DEMO props and synthetic history are always labelled **DEMO** and are not model output. Allow about 15 minutes.

The screenshots in this guide were captured from this build with [`scripts/capture_screenshots.py`](../scripts/capture_screenshots.py).

## Beginner path

If this is your first visit, follow the task cards in this order:

1. Open **Start here**. It explains the five steps of RTVIS and links to the task cards.
2. Choose **Watch the demo**. The **DEMO** camera shows a scripted prop alert at about **6–15 s** of each **48 s** loop. The prop is synthetic, labelled **DEMO PROP**, and is not model output.
3. Choose **Analyse a sample video**, then run `weapon-video` on the **Analyse video / photo** page. The 15 s sample should show one knife alert and one handgun alert, with nothing for the car.
4. Choose **Check a photo** and try `knife-photo`, `handgun-photo` or `negative-photo`.
5. Choose **Register a face**. In the guided wizard, register sample **Person A** (`SYN-A001`), then test recognition with the different `person-a-alt` photo.
6. Open **Review weapon alerts**. In **Sightings & alerts → Weapon alerts**, review an item as **Confirm weapon present** or **False alarm**; every alert is advisory and object-only.
7. Open **Dashboard** at `/dashboard`, then **Reports** and inspect the weapon-class section.
8. Use **Viewing as** in the top bar to switch between Admin, Operator and Viewer and see the role-specific controls.

![Start here](screenshots/02-start-here.png)

The Start here page groups the beginner tasks and keeps the AI-advisory and DEMO wording visible while you work.

The automated version of this same path is:

```bash
python3 scripts/ux_walkthrough.py
```

It needs a running server on `:3000` and uses the password-free demo access; no password is required.

## Explore without signing in

On the login page, use **Explore the demo without signing in** and choose Admin, Operator or Viewer. The session uses real server-side role enforcement and is marked **DEMO SESSION**. Use **Viewing as** in the navbar to switch roles; the old demo session is revoked on a successful switch. **Exit demo** ends it. Demo roles cannot create, change, delete or reset user accounts/passwords. The explanatory tour appears the first time each role is used and can be reopened with **Tour**. **Guide** in the navigation has page-by-page instructions, role permissions, synthetic-data exercises and test commands.

Demo access defaults on in development/testing and off in production. Operators can explore live camera controls, review and report; viewers are read-only; admins can inspect most product controls. The built-in demo-data action in the Guide creates clearly labelled synthetic records only when `DEMO_MODE=true`. It does not load the computer-vision models or emulate model output.

## 0. Start the server

Pick one option from the [README quick start](../README.md#quick-start):

```bash
docker build -t rtvis . && docker run -d --name rtvis -p 3000:3000 -v rtvis-data:/app/backend/data rtvis
docker logs rtvis 2>&1 | grep -A4 "first start"        # copy the one-time admin password
```

Natively, run `python -m app.cli bootstrap-admin` and then `uvicorn app.main:app --port 3000` from `backend/`.

## 1. Sign in

Open <http://localhost:3000>. To explore the interface without credentials, select an entry under **Explore the demo without signing in**. For the complete sample-video workflow and persistent setup, sign in as `admin` with the printed password. Change it under **System settings → My account**. The initial-password file is deleted automatically when you do.

![Login](screenshots/01-login.png)

Wrong passwords show a clear error. After 5 failures within 15 minutes the server answers 429 with a retry time, and the attempt is audited.

## 2. Load the sample environment

```bash
RTVIS_ADMIN_PASSWORD='<admin password>' python scripts/setup_sample_env.py --base http://127.0.0.1:3000
```

This step requires a **real administrator account**: the sample setup adds authorized fictional people and enrolls their faces, which the sign-in-free demo admin cannot do. The script uses only the public API, the same calls the UI makes. It:

1. Registers **Synthetic Person A** (`SYN-A001`) and **Synthetic Person B** (`SYN-B001`), records notice and consent references, and sets them to *authorized*.
2. Enrolls `synthetic_person_a.jpg` and `synthetic_person_b.jpg` through `POST /api/people/{id}/enroll`. These photos pass the quality checks, and their templates are stored encrypted.
3. Creates the cameras **SAMPLE-WALK** (uploaded `synthetic_walkthrough.mp4`, looped), **SAMPLE-PEDS** (OpenCV `vtest.avi`) and **BROWSER-01** (browser camera).

Person C is deliberately **not** registered.

**To do the same by hand in the UI:** go to **People & faces → Register a face (guided)**, fill in the name, roll number and department, confirm notice and consent, and follow the three steps. **Add record only** keeps the old form. Every image gets an individual quality verdict (face size, sharpness, brightness, single face, duplicate and identity-clash checks).

| People & faces | Individual profile |
| --- | --- |
| ![People & faces](screenshots/07-people-and-faces.png) | ![Individual profile](screenshots/08-individual-profile.png) |

Try registering a second person with the same roll number. It is refused with a 409 error. Try enrolling a person still marked *pending*. Enrollment is blocked, and the attempt is audited as `enrollment.blocked`.

## 3. Watch live processing

Open **Live monitoring**, select **SAMPLE-WALK** and press **Start**. Within a few seconds the annotated stream shows:

- Bounding boxes labelled with a **track number**, the class and the detection confidence (`#3 Person 0.87`). The track number persists while the person stays in view.
- A second line, `AI match: Synthetic Person A (SYN-A001) 0.91`, for A and B. This is the cosine similarity, compared against the threshold (0.45 by default). Person C shows as **Unknown**. Before a face is analysed, the line reads *identifying…*, or *face not visible* when no face is found.
- A live event feed (`track_entered`, `face_recognized`, `face_unknown`, `object_detected`, `track_exited`) and the processing FPS and latency.

![Live monitoring](screenshots/04-live-monitoring.png)

What to expect on the 48-second loop (measured on a 6-vCPU CPU host): A's alternate photo matches at about **0.91**, B's at about **0.82**, and C's best similarity stays at or below about **0.22**, so it is reported **Unknown**. In the low-light segment (frame brightness about 23/255), enhancement triggers and A is still recognized at about **0.82**. Measured runs produced 16–20 events per pass (3 recognitions and 1 Unknown each time). The exact track counts vary with CPU timing, because frames are skipped under load.

To check multi-person tracking on real footage, start **SAMPLE-PEDS**: up to 5 pedestrians per frame are detected and tracked with persistent IDs. Faces are not resolvable in that video, so no recognition occurs.

## 4. Dashboard

**Dashboard** is at `/dashboard` and shows registered individuals, active cameras, detections and sightings in the window, recognition outcomes, per-camera activity, recent sightings, weapon-class alerts and the live event stream. The header badge reads **LIVE**, or **DEMO** when demo records are present, alongside the pipeline FPS and latency.

![Dashboard](screenshots/03-dashboard.png)

The layout adapts to tablets:

![Dashboard on a tablet](screenshots/14-dashboard-tablet.png)

## 5. Review sightings (human in the loop)

Open **Sightings & alerts**. Each row is one continuous track of an identified person on one camera, with its first and last seen times, duration, best similarity, tracking ID and an evidence thumbnail. Filter by camera, event type, class, known/unknown, review status and source (live/demo). The **Weapon alerts** tab contains object-only weapon-class alerts; review each one as **Confirm weapon present** or **False alarm**.

![Sightings & alerts](screenshots/09-sightings.png)

![Weapon alerts](screenshots/10-weapon-alerts.png)

Click a row to open the drawer with the evidence crop. Add a note, then choose **Mark human verified** or **Reject AI match**. The decision is saved and written to the audit log, and the badge changes from **Needs review** to **Human verified**.

## 6. Search and trace by roll number

Open **Search & trace** and enter `SYN-A001` (or a name, or a tracking ID) with an optional date range and camera filter. Results are chronological, paginated and include thumbnails. **Export CSV** downloads the filtered result, audited as `export.trace_csv`.

![Search and trace](screenshots/11-search-trace.png)

Open the person from a result to see the **Movement history** on their profile: sightings per day and per camera, and a **camera sequence** (for example `SAMPLE-WALK → …`). The sequence is the ordered list of cameras where this enrolled person was recognized. It is not GPS, and it is not re-identification of unknown people across cameras.

## 7. Generate a report

Open **Reports**, pick a date range, an optional person and camera, and the source mode, then press **Generate report**. The summary shows totals per person, per camera, per object class and the weapon-class section (total, by class, reviewed, confirmed and false alarm). **PDF** and **CSV** download the stored files.

![Reports](screenshots/12-reports.png)

The PDF lists the filter criteria and generation time, includes the human-verification notice, and carries a **DEMO DATA** banner if any synthetic rows are included. Windows longer than 366 days, or an end time that is not after the start, are rejected with a clear message.

## 8. Manage cameras

**Cameras** lists every source with its status (running, reconnecting, error, offline), FPS and last error. Admins can add a webcam, an RTSP/IP camera, an uploaded video, a browser camera or the demo generator. RTSP URLs are shown masked (`rtsp://user:***@…`). Operators can **Start**, **Stop**, **Reconnect** and **Test connection**.

![Camera management](screenshots/13-camera-management.png)

**Stop all processing** in the top bar is the global kill switch. It stops every worker and blocks new starts until processing is resumed. Both actions are audited.

**Browser camera:** on **Live monitoring**, select **BROWSER-01** and start relaying from your own device's camera. The browser asks for permission, and this works only over HTTPS or on `localhost`. Press **Share this device's camera**. The badge shows *sent* (frames captured by the page), *received* (accepted by the server) and *analysed* (frames the pipeline actually ran on; it keeps only the latest frame, so this is lower when the CPU is busy). **Stop relaying** ends sharing and stops the camera. If the camera is stopped any other way (its **Stop** button, the kill switch or another operator), the page stops sharing too.

![Browser camera relaying on Live monitoring](screenshots/15-live-browser-camera.png)

## 9. Settings

| Recognition & processing | System & models |
| --- | --- |
| ![Processing settings](screenshots/14-settings-processing.png) | ![System and models](screenshots/15-settings-system.png) |
| **Audit log** | **Administrators** |
| ![Audit log](screenshots/16-settings-audit.png) | ![Administrators](screenshots/17-settings-admins.png) |

- **Recognition & processing:** recognition threshold, detection confidence, frame skip, maximum FPS, tracking TTL, minimum track frames, sighting de-duplication, low-light enhancement, object classes and weapon-class settings. Changes apply to running cameras and are audited as `settings.updated`.
- **Data retention:** retention days and evidence storage, plus **Run retention now → Run purge**.
- **System & models:** model status, inference device, ONNX runtime providers, camera workers, *Load & validate*, and demo data controls.
- **Administrators** (admin only): create viewer, operator and admin accounts, change roles, set new passwords and deactivate accounts. You cannot demote or deactivate yourself.
- **Audit log** (operator and admin): every security-relevant action, filterable by action (or area), actor, free text and date range.
- Navigation groups are **Start here**, **Watch & analyse**, **Review & records** (including **Sightings & alerts**), **Set up** (including **People & faces**) and **Help** (**Guide & demo steps**).
- **Server logs** (admin only): recent records with credentials redacted.

## 10. Optional: synthetic demo history

With `DEMO_MODE=true`, open **Guide → Load labelled synthetic history** (or **System settings → System & models → Load demo data**). This adds `DEMO0001`–`DEMO0008` people (no faces or templates), three `DEMO-CAM-0x` cameras and a few days of synthetic events, so charts and reports have history. Every such row is badged **DEMO**, and filters can restrict views to *Live pipeline only*. **Remove demo data** deletes exactly those rows.

## 11. Clean up

- Stop cameras, or use **Stop all processing**.
- Delete the sample people. Choosing to also delete their history removes their sightings, events and evidence.
- To remove everything, delete the data volume (`docker rm -f rtvis && docker volume rm rtvis-data`) or the `backend/data/` directory.

## Automated version

The full beginner path runs headlessly against a running instance with the password-free demo session:

```bash
python3 scripts/ux_walkthrough.py
```

The server must be listening on `:3000`; no password is required. It covers the tour, Start here, DEMO camera, photo check, guided registration, recognition, sample video, weapon-alert review, Dashboard, Reports and Viewer role.

The lower-level smoke flow still runs against any running instance once step 2 has been done:

```bash
export RTVIS_ADMIN_PASSWORD='<admin password>'
python scripts/setup_sample_env.py --base http://127.0.0.1:3000
python scripts/container_smoke.py --base http://127.0.0.1:3000      # --camera SAMPLE-WALK --seconds 45
```

The smoke script checks health and SPA routing, then the 401 for unauthenticated calls and login. It loads the models, then starts SAMPLE-WALK, lets it process, and stops it. It asserts that real events were stored with `source_mode=live` and that a SYN-A001 sighting exists. It then generates a report, downloads the PDF and CSV, and checks that the token is rejected after logout. It prints the measured FPS, latency, event counts and similarity scores rather than asserting fixed constants. Results from the SQLite and PostgreSQL containers are in [`docs/evidence/`](evidence/) and summarised in [TEST_RESULTS.md](TEST_RESULTS.md).
