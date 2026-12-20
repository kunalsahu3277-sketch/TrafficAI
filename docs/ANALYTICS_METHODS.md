# Traffic AI: analytics methods, validation and limitations

This document describes how every number on the Dashboard, Safety, Heatmap and Reports pages is
produced. It also records how each method was validated and what it cannot do.
Backend code: `backend/services/`. The frontend mirror is `frontend/src/utils/calculations.js`; a parity test keeps the two identical.

## 1. Detection and labels

- **Model:** `model/best.pt` (YOLOv8n, 640 px input). It has four classes:
  `0 Bike, 1 Car, 2 Person, 3 Truck`. Model class IDs are unchanged.
- **Display labels:** raw model labels are mapped to canonical labels everywhere: detection boxes, counts,
  composition, conflicts, heatmap, reports and exports. The mapping lives in `classes.py` and `labels.js`:

  | Canonical | Accepted aliases |
  |---|---|
  | Car | car, cars |
  | Bike | bike, 2w, two-wheeler, motorbike, motorcycle, scooter |
  | Auto | auto, auto-rickshaw, rickshaw |
  | Bus | bus, buses |
  | Truck | truck, heavy truck |
  | Pedestrian | person, pedestrian |

- **Auto and Bus** appear in the composition as "not detectable by model". The current model
  usually reports auto-rickshaws, e-rickshaws and buses as **Truck**, and sometimes reports scooters as Truck too.
  Separating them requires retraining with labelled Auto and Bus data.
- **Post-processing** (`detections.py`):
  - Duplicate vehicle boxes of different classes on the same object (IoU ≥ 0.7) are merged.
  - A person whose feet sit on a two-wheeler box is treated as its rider, not as a pedestrian.

## 2. Tracking and counting line

- **Inference rate:** inference runs at about 10 frames/s, whatever the source fps. Every frame is still written to the annotated video.
- **Tracker** (`tracking_service.py`):
  - IoU plus centre-distance Hungarian matching with constant-velocity prediction.
  - A track is confirmed after 3 hits and kept for 1 s after it is lost.
  - Class is decided by a confidence-weighted vote.
  - A pedestrian ↔ vehicle identity switch needs IoU ≥ 0.3.
- **Counting line** (`counting.py`):
  - The line is a finite segment with a dead band whose width is the line thickness (default 2.5 % of the shorter frame side).
  - A track is counted **once**, when its ground point (bottom-centre of the box) moves from one side of the band to the other within the segment's length.
  - Objects that only touch or ride along the band are not counted.
  - A track that disappears and reappears keeps its "already counted" state.
  - Boxes clipped by the left or right frame edge do not update the counter.
- **Directions:** horizontal-ish lines report inbound = top → bottom. Vertical-ish lines report inbound = left → right.
- **UI** (`CountingLineEditor.jsx`):
  - Shown on the video's first frames before the analysis starts, with a scrub slider.
  - Drag the endpoints or the whole band; Horizontal and Vertical presets; thickness slider; Reset.
  - "Apply to all pending videos" copies the line to the rest of the queue.
  - "⚡ Auto-detect" lets the server place the line from the motion profile.

## 3. Measurements

| Quantity | Definition |
|---|---|
| Vehicles counted | Unique vehicle tracks that crossed the line (once each) |
| Pedestrian count | Unique confirmed pedestrian tracks (riders excluded) |
| Speed of one vehicle | Median of ~1 s windowed ground-plane speeds along its track |
| Average speed (v_avg) | Mean of per-vehicle speeds of moving vehicles (≥ 3 km/h); > 100 km/h discarded as tracking error |
| v_max | 85th percentile of per-vehicle speeds (the observed maximum is reported separately) |
| Volume (TV, PV) | Crossing times (vehicles) or first-seen times (pedestrians) binned into a configurable interval (default 15 s) |
| Average volume | TV = (number of vehicles / video duration in s) × 3600; PV uses the pedestrian count the same way |
| Peak volume | Highest interval rate, count_i × 3600 / length_i |
| Wait time (WT) | Proxy: mean time a pedestrian spends nearly stationary (< 0.3 m/s) |
| Conflict | Pair of road users whose constant-velocity time-to-collision < threshold (default 2.5 s) |
| Min TTC | Robust minimum: the second-lowest observation of the most severe event |

Further rules:

- **Short last interval:** a trailing remainder shorter than half an interval is merged into the previous interval. This guarantees peak ≥ average.
- **Basis of volumes:** for clips shorter than 1 h, volumes are normalised hourly rates, not observed hourly counts. The UI and reports state this.
- **Conflict pairs:**
  - Each pair of road users is one event; observations less than 2 s apart are merged.
  - An event needs ≥ 3 observations and a relative speed ≥ 1.5 m/s.
  - Pedestrian–pedestrian pairs are excluded.
- **Conflict types:**
  - vehicle–pedestrian;
  - rear-end (headings < 30° apart);
  - head-on (> 150° apart);
  - crossing/turning (otherwise);
  - approach to a stationary vehicle.
- **Ground scale** (`calibration.py`):
  - If the user enters metres per pixel, that constant scale is used.
  - Otherwise a flat-ground perspective model is self-calibrated from car widths, assuming a car is 1.75 m wide and a 65° horizontal field of view.
  - The fit is accepted only with ≥ 20 cars, R² ≥ 0.5 and a plausible camera height (0.5–30 m).
  - Points beyond 30 m are excluded from speeds and conflicts.
  - If no model is accepted, the default 0.05 m/px is used and the run is flagged "uncalibrated".

## 4. Safety indices

| Index | Formula | Inputs | Units / scale | Threshold |
|---|---|---|---|---|
| PSI | 100·(0.5028·TTCn + 0.2562·VSn + 0.1394·TVn + 0.0670·PVn + 0.0348·WTn), clamped to [0, 100] | VSn = v_max/v_avg, TVn = TV_peak/TV_avg, PVn = PV_peak/PV_avg (0 if average = 0), TTCn = WTn = 0.3 (configured constants) | score 0–100 | bands 30 / 60 / 80 |
| SRI | v_avg / speed limit | | ratio | 1.0 |
| CRI | v_avg [km/h] · TV_avg [veh/h] / TTC_min [s] | | raw index | 4000 |
| PRI | PV_avg [ped/h] · WT [s] / TTC_min [s] | | raw index | 1500 |
| PEI | PV_avg [ped/h] · TV_avg [veh/h] | | raw index | 100000 |

- **No conflict observed:** TTC_min is "none" and CRI = PRI = 0. They are not computed from an invented TTC.
- **TTC floor:** TTC_min is floored at 0.1 s.
- **No rescaling:** CRI, PRI and PEI are **not** forced to 0–100. Their units differ, and the thresholds are the project's provisional values.

**Range of PSI as defined (finding).** VSn, TVn and PVn are peak/average ratios, so each is ≥ 1 whenever there is
traffic, and TTCn and WTn are fixed. The formula therefore has a lower bound of **≈ 62.4** when vehicles and
pedestrians are both present (≈ 55.7 with vehicles only). PSI reaches 100 when VSn ≈ 2.47 with flat flows.
On the five test videos, PSI was 66–81. Any real video will therefore be classed "High" or "Critical".
This is a property of the methodology, not a code bug. The formula was left unchanged because changing it is a
methodology decision for the project owner. Possible directions:

- normalise VSn against the speed limit, for example clip((v85 − limit)/limit, 0, 1);
- normalise TVn and PVn against capacity, or against site-calibrated baselines;
- measure TTCn and WTn instead of using the configured 0.3.

**Corrections made to the implementation** (previously the values were hard-coded or fabricated):

- TVn and PVn are now measured; they used to be fixed at 1.25 and 1.20.
- Volumes no longer have floors (they used to be max(120, …)).
- WT no longer has an 18.4 s fallback.
- TTC used to be the minimum over all pairs, counted per frame. Conflicts are now deduplicated per pair, and the robust minimum is used.
- The dashboard used to start with demo values; it now starts empty.
- Image "sync" used to invent volumes (detections × 18, × 120, × 150). It now updates only the composition.

## 5. Heatmap

- **Conflict grid:** a 5 × 5 grid over the camera frame (row-major, top-left first).
  - Cell value = share of conflict events located in that cell; cells sum to 100 %.
  - Each cell also shows its event count. Colour = count relative to the busiest cell.
  - The same events drive the dashboard conflict count and the category breakdown.
  - With no events, every cell is 0. No synthetic baseline is added.
- **Activity grid:** the "Activity" view shows where tracked road users were (density of track positions). It is not a conflict measure.

## 6. Intersection geometry (`geometry_service.py`)

- **Method:**
  - Extract white and yellow road markings, then find line segments with Canny edges and the Hough transform.
  - Cluster segment orientations to find the road axes, and estimate the junction point by least squares.
  - Count arms from marking support on each side of the junction.
  - Group ≥ 4 parallel stripes into zebra-crossing candidates.
  - Detect road users with YOLO.
- **Evidence gate:** an axis needs ≥ 6 supporting segments, and the total marking length must be ≥ 2.5 × the image diagonal. Otherwise the layout is reported as "Undetermined".
- **Intended input:** overhead or high-angle images. Street-level dash-cam frames are correctly reported as "Undetermined" instead of being given an invented layout.
- **Units:** pixels; metres only when the user supplies a scale.
- The static attribute table on the page is a reference design and is labelled as not measured.

## 7. Validation performed

- **Unit tests** (`tests/`, 38 tests incl. `test_pipeline.py`, which needs the running server): counting geometry (horizontal, vertical, diagonal, dead band, jitter, reappearance); tracker; speeds; volumes, including a 500-case property test that peak ≥ average; TTC; conflict deduplication; hand-computed safety indices; labels; post-processing; perspective fit; geometry on synthetic intersections; and frontend/backend parity.
  The parity test runs the real `calculations.js` under Node.js.
- **Counting ground truth**, checked by stepping through frames manually:
  - **Street B (v1), 0–10 s, horizontal line at 62 %:** 11 true crossings, 10 counted, all correct (precision 100 %, recall 91 %). The miss was a bike at the left frame edge.
  - **Same clip, previous implementation:** 6 counted, ≤ 4 correct.
  - **Street C (v2), 0–8 s, vertical line at x = 50 %:** 6 counted, all verified as real crossings.
- **Concurrent API test** (`tests/test_multi_video_api.py`): 5 videos are submitted at once. The test checks:
  - every job completes;
  - results are not mixed between jobs;
  - a corrupt file and a .txt upload are rejected with HTTP 400;
  - heatmap counts = conflicts = events;
  - class counts = composition = vehicle count;
  - CRI matches its formula;
  - peak ≥ average;
  - interval counts sum to totals.
- **Not validated:**
  - speed accuracy against a radar or GPS reference;
  - conflict detection against manually annotated conflicts;
  - classification accuracy on a held-out labelled set (the repository contains no validation run).

## 8. Known limitations

- **Classification:** the model has no Auto or Bus class. Autos, e-rickshaws and some scooters are labelled Truck. A banner or an orange sign can be detected as a Truck.
- **Speeds:** auto-calibration is an approximation that assumes flat ground, a 1.75 m car width and a 65° field of view. Enter a measured m/px scale for engineering use.
- **Conflicts:** in dense mixed traffic (many two-wheelers side by side), TTC conflicts are frequent and min TTC can reach the 0.1 s floor. Conflict counts are indicative until they are validated against manual annotation.
- **Short clips:** hourly volumes extrapolated from short clips are rates, not counts. PV and PEI are very sensitive to this.
- **Wait time:** a stationary-time proxy, not a measured crossing delay.
- **Rotated videos:** YOLO is not rotation-invariant, so rotated videos detect poorly.
- **Confusion matrix page:** shows the small sample shipped with the project (`confusion_matrix.png`, N = 19). It is not a benchmark.

## 9. Running

```bash
# backend (from the repository root)
pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# frontend (frontend/.env.local: VITE_API_URL=http://localhost:8000)
cd frontend
npm install
npm run dev        # if the path contains "&", use: node node_modules/vite/bin/vite.js

# tests
python -m pytest tests -q --ignore=tests/test_multi_video_api.py
python tests/test_multi_video_api.py <folder with v*.mp4> [corrupt.mp4]   # needs the server running
```
