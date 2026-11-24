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
video/
  synthetic_walkthrough.mp4  built by scripts/make_sample_video.py (727 frames, 15 fps, 1280x720)
  vtest.avi                  OpenCV pedestrian sample (Apache-2.0)
```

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
