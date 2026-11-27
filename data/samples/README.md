# data/samples

These are the sample inputs for the RTVIS demo workflow and the integration tests. Provenance, the
sample-video timeline and how to use your own data are covered in [docs/SAMPLE_DATA.md](../../docs/SAMPLE_DATA.md).

```
people_template.csv          CSV columns used by the demo seeder (full_name, roll_number, department, authorization_status)
synthetic/                   AI-generated images of FICTIONAL people (no real biometric data)
  synthetic_person_a.jpg     enrolled as SYN-A001 by scripts/setup_sample_env.py
  synthetic_person_a_alt.jpg different photo of A (never enrolled; used for recognition tests)
  synthetic_person_b.jpg     enrolled as SYN-B001
  synthetic_person_b_alt.jpg different photo of B
  synthetic_person_c.jpg     deliberately NOT enrolled, so the pipeline must say "Unknown"
  synthetic_corridor.jpg     corridor scene with backpack / laptop / phone
weapons/                     three resized Open Images V7 photos, CC BY 2.0
  openimages_knife_4b00a3af.jpg       James Case
  openimages_handgun_c7c3b5fc.jpg     rico ang
  openimages_negative_car_00d9efcc.jpg Micheal Evans (negative car)
  ATTRIBUTION.csv             titles, authors, sources and licence details
video/
  synthetic_walkthrough.mp4  built by scripts/make_sample_video.py (727 frames, 15 fps, 1280x720)
  vtest.avi                  OpenCV pedestrian sample (Apache-2.0)
  weapon_photo_sample.mp4    15 s; 1 knife alert, 1 handgun alert, no alert for the car
```

The weapon photos are resized copies and are attributed in [`weapons/ATTRIBUTION.csv`](weapons/ATTRIBUTION.csv). The 15 s clip was built from them by [`scripts/make_weapon_sample_video.py`](../../scripts/make_weapon_sample_video.py); it contains the expected alert text and photo credits.

The Analyse video / photo page uses the keys `weapon-video`, `knife-photo`, `handgun-photo`, `negative-photo`, `walkthrough-video` and `pedestrians-video`. Guided face registration uses `person-a` and `person-b`; `person-a-alt` is a different Person A photo for testing recognition, and `person-c` is a synthetic unknown face. The guided wizard suggests `SYN-A001` and `SYN-B001` for the two sample people.

Regenerate the walkthrough video:

```bash
backend/.venv/bin/python scripts/make_sample_video.py
```

If `vtest.avi` is missing, download it again:

```bash
curl -L -o data/samples/video/vtest.avi \
  https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/vtest.avi
```

Load everything into a running server (registers A and B, creates the SAMPLE-WALK, SAMPLE-PEDS and BROWSER-01 cameras):

```bash
RTVIS_ADMIN_PASSWORD='<admin password>' backend/.venv/bin/python scripts/setup_sample_env.py --base http://127.0.0.1:3000
```
