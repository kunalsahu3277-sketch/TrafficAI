"""
Unit tests for counting, tracking, speed, volume, conflict, heatmap and safety-index
math. Expected values are computed by hand in the comments, independently of the code.

Run:  python -m pytest tests/test_analytics.py -q
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("YOLO_VERBOSE", "False")

import pytest
import cv2
import numpy as np

from backend.services.counting import CountingLine, LineCrossingCounter, build_line
from backend.services.tracking_service import TrafficTracker, Track, track_speed_mps, stationary_time
from backend.services.analytics_service import (
    ConflictDetector, calculate_safety_indices, conflict_heatmap, time_to_collision,
    volume_series, speed_statistics,
)
from backend.services.classes import canonical_name, vehicle_composition
from backend.services.detections import postprocess
from backend.services.video_service import video_service


# ----------------------------------------------------------------- counting line
def run_path(counter, tid, pts, dt=0.1):
    events = []
    for i, p in enumerate(pts):
        e = counter.update(tid, p, i * dt)
        if e:
            events.append(e)
    return events


def test_horizontal_crossing_down_counts_once_inbound():
    c = LineCrossingCounter(CountingLine((0, 100), (200, 100), thickness_px=4))
    ev = run_path(c, 1, [(50, y) for y in range(80, 130, 5)])
    assert len(ev) == 1 and ev[0]["direction"] == "inbound"


def test_horizontal_crossing_up_is_outbound():
    c = LineCrossingCounter(CountingLine((0, 100), (200, 100), thickness_px=4))
    ev = run_path(c, 1, [(50, y) for y in range(130, 70, -5)])
    assert len(ev) == 1 and ev[0]["direction"] == "outbound"


def test_vertical_line_both_directions():
    c = LineCrossingCounter(CountingLine((100, 0), (100, 200), thickness_px=4))
    assert run_path(c, 1, [(x, 50) for x in range(60, 150, 10)])[0]["direction"] == "inbound"   # left->right
    assert run_path(c, 2, [(x, 60) for x in range(150, 60, -10)])[0]["direction"] == "outbound"  # right->left


def test_touching_or_hovering_on_line_is_not_counted():
    c = LineCrossingCounter(CountingLine((0, 100), (200, 100), thickness_px=10))
    # approaches, sits inside the +/-5 px band, wobbles, goes back: never confirmed on the other side
    pts = [(50, 80), (50, 90), (50, 97), (50, 103), (50, 99), (50, 104), (50, 96), (50, 85)]
    assert run_path(c, 1, pts) == []


def test_jitter_across_line_counts_only_once():
    c = LineCrossingCounter(CountingLine((0, 100), (200, 100), thickness_px=4))
    pts = [(50, 90), (50, 110), (50, 90), (50, 110), (50, 90)]
    assert len(run_path(c, 1, pts)) == 1


def test_crossing_outside_segment_extent_not_counted():
    c = LineCrossingCounter(CountingLine((0, 100), (100, 100), thickness_px=4))
    assert run_path(c, 1, [(150, y) for y in range(80, 130, 5)]) == []


def test_reappearing_object_with_new_id_on_far_side_not_recounted():
    c = LineCrossingCounter(CountingLine((0, 100), (200, 100), thickness_px=4))
    assert len(run_path(c, 1, [(50, 80), (50, 95), (50, 110)])) == 1
    # tracker lost it and gave a new id after the line: still only on far side -> no count
    assert run_path(c, 2, [(52, 115), (53, 125), (55, 140)]) == []


def test_diagonal_line():
    c = LineCrossingCounter(CountingLine((0, 0), (200, 200), thickness_px=4))
    assert len(run_path(c, 1, [(150, 50), (125, 75), (100, 100.5), (75, 125), (50, 150)])) == 1


def test_build_line_normalised_and_legacy():
    l = build_line(1000, 500, 0.5, 0.0, 0.5, 1.0, thickness_px=6)
    assert l.orientation == "vertical" and l.p1 == (500.0, 0.0) and l.p2 == (500.0, 500.0)
    l2 = build_line(1000, 500, line_ratio=0.4)
    assert l2.orientation == "horizontal" and l2.p1[1] == pytest.approx(200.0)


# -------------------------------------------------------------- tracker + speed
def box(cx, bottom, w=40, h=30):
    return [cx - w / 2, bottom - h, cx + w / 2, bottom]


def test_tracker_counts_two_vehicles_and_speed():
    # 10 inferences/s; vehicle A moves down 10 px per step -> 100 px/s * 0.05 m/px = 5 m/s = 18 km/h
    line = CountingLine((0, 200), (640, 200), thickness_px=4)
    tt = TrafficTracker(640, 480, 30, line, pixel_to_meter=0.05, min_hits=3)
    for k in range(40):
        t = k * 0.1
        dets = [
            {"bbox": box(150, 100 + 10 * k), "confidence": 0.9, "class_name": "Car" if k % 5 else "Truck"},
            {"bbox": box(450, 350 - 5 * k), "confidence": 0.8, "class_name": "Bike"},
        ]
        tt.process(t, dets)
    s = tt.get_summary()
    assert s["vehicle_count"] == 2                      # each crosses once
    assert s["class_counts"] == {"Car": 1, "Bike": 1}   # class flicker resolved by voting
    assert s["direction_counts"] == {"inbound": 1, "outbound": 1}
    speeds = sorted(p["speed_kmh"] for p in s["per_vehicle_speeds"])
    assert speeds[0] == pytest.approx(9.0, abs=0.01)    # 5 px/step -> 50 px/s -> 2.5 m/s = 9 km/h
    assert speeds[1] == pytest.approx(18.0, abs=0.01)


def test_one_off_false_positive_not_counted():
    line = CountingLine((0, 200), (640, 200), thickness_px=4)
    tt = TrafficTracker(640, 480, 30, line, pixel_to_meter=0.05, min_hits=3)
    tt.process(0.0, [{"bbox": box(300, 190), "confidence": 0.3, "class_name": "Truck"}])
    tt.process(0.1, [{"bbox": box(300, 215), "confidence": 0.3, "class_name": "Truck"}])
    for k in range(2, 20):
        tt.process(k * 0.1, [])
    s = tt.get_summary()
    assert s["vehicle_count"] == 0 and s["unique_vehicle_tracks"] == 0


def test_pedestrian_count_is_unique_people_not_detections():
    line = CountingLine((0, 200), (640, 200), thickness_px=4)
    tt = TrafficTracker(640, 480, 30, line, pixel_to_meter=0.05, min_hits=3)
    for k in range(50):  # 2 people visible for 5 s = 100 detections
        tt.process(k * 0.1, [
            {"bbox": box(100 + k, 300, 20, 50), "confidence": 0.8, "class_name": "Pedestrian"},
            {"bbox": box(500, 350, 20, 50), "confidence": 0.8, "class_name": "Pedestrian"},  # standing still
        ])
    s = tt.get_summary()
    assert s["pedestrian_count"] == 2
    # stationary person: 49 steps x 0.1 s = 4.9 s still; walker 1 px/0.1s*0.05 = 0.5 m/s > 0.3 -> 0
    assert sorted(round(w, 2) for w in s["ped_wait_times_sec"]) == [0.0, 4.9]


def test_track_speed_window():
    hist = [(i * 0.1, 0.0, i * 4.0, 10) for i in range(21)]  # 40 px/s
    assert track_speed_mps(hist, 0.05) == pytest.approx(2.0)  # 40*0.05
    assert track_speed_mps(hist[:3], 0.05) is None             # only 0.2 s observed


# -------------------------------------------------------------------- volumes
def test_volume_series_hourly_conversion():
    # 30 s clip, 10 s intervals; events: 3 in [0,10), 1 in [10,20), 5 in [20,30]
    times = [1, 2, 3, 12, 21, 22, 23, 24, 30]
    v = volume_series(times, 30.0, 10.0)
    assert [iv["count"] for iv in v["intervals"]] == [3, 1, 5]
    assert v["avg_per_hour"] == pytest.approx(9 * 3600 / 30)   # 1080 veh/h
    assert v["peak_per_hour"] == pytest.approx(5 * 3600 / 10)  # 1800 veh/h
    assert v["basis"] == "normalized_hourly_rate"


def test_volume_series_short_tail_merged():
    # 25 s, 10 s intervals -> [0,10) [10,20) [20,25]; tail is 5 s (= 50 %) so it stays separate
    v = volume_series([21, 22], 25.0, 10.0)
    assert len(v["intervals"]) == 3
    assert v["peak_per_hour"] == pytest.approx(2 * 3600 / 5)
    # 24 s -> tail 4 s (< 50 %) merged into [10,24]: 2 events / 14 s
    v = volume_series([21, 22], 24.0, 10.0)
    assert [(iv["start_sec"], iv["end_sec"], iv["count"]) for iv in v["intervals"]] == [(0, 10, 0), (10, 24, 2)]
    assert v["peak_per_hour"] == pytest.approx(2 * 3600 / 14, abs=0.1)   # 514.3
    assert v["avg_per_hour"] == pytest.approx(2 * 3600 / 24)              # 300


def test_volume_peak_never_below_average():
    import random
    rng = random.Random(7)
    for _ in range(500):
        dur = rng.uniform(1, 400)
        times = sorted(rng.uniform(0, dur) for _ in range(rng.randint(0, 60)))
        v = volume_series(times, dur, rng.choice([5, 10, 15, 30, 60]))
        assert v["peak_per_hour"] >= v["avg_per_hour"] - 0.1
        assert sum(iv["count"] for iv in v["intervals"]) == len(times)


# ------------------------------------------------------------------ conflicts
def test_ttc_head_on():
    # B 10 m ahead of A, closing at 5 m/s, radius 1 m -> (10-1)/5 = 1.8 s
    assert time_to_collision((10, 0), (-5, 0), 1.0) == pytest.approx(1.8)
    assert time_to_collision((10, 0), (5, 0), 1.0) is None     # separating
    assert time_to_collision((10, 5), (-5, 0), 1.0) is None    # passes 5 m wide


class FakeTrack:
    def __init__(self, tid, cls):
        self.id, self.cls, self.history = tid, cls, []


def test_conflict_dedup_one_event_per_interaction():
    # Car: 10 px per 0.1 s = 100 px/s * 0.05 m/px = 5 m/s towards a static pedestrian 230 px (11.5 m) ahead.
    # Radii: car 0.5*40*0.05 = 1.0 m, pedestrian max(0.25, 0.5*12*0.05) = 0.3 m -> R = 1.3 m
    # Velocity needs >= 0.2 s of history; with TTC <= 2.5 s from 1.84 s onwards
    # -> the conflict persists over ~20 steps but must be ONE event.
    cd = ConflictDetector(0.05, frame_w=1000, frame_h=500)
    car = FakeTrack(1, "Car"); car.history = [(k * 0.1, 100 + 10 * k, 300, 40) for k in range(30)]
    ped = FakeTrack(2, "Pedestrian"); ped.history = [(k * 0.1, 330, 300, 12) for k in range(30)]
    for k in range(30):
        cd.update(k * 0.1, [_snap(car, k), _snap(ped, k)])
    res = cd.finalize(2.5)
    assert res["total_conflicts"] == 1
    assert res["vehicle_pedestrian_conflicts"] == 1
    assert sum(res["heatmap_counts_5x5"]) == res["total_conflicts"]
    # Last steps before overlap: car at 300 px (1.5 m gap) -> TTC (1.5-1.3)/5 = 0.04 s (raw min, floored 0.1);
    # car at 290 px (2.0 m gap) -> (2.0-1.3)/5 = 0.14 s = robust (2nd-lowest) event TTC
    assert res["events"][0]["raw_min_ttc_sec"] == pytest.approx(0.1)
    assert res["min_ttc_seconds"] == pytest.approx(0.14)
    # with a strict 0.05 s threshold only the single 0.04 s observation qualifies -> below min_observations
    assert cd.finalize(0.05)["total_conflicts"] == 0


def _snap(tr, k):
    s = FakeTrack(tr.id, tr.cls)
    s.history = tr.history[: k + 1]
    return s


def test_no_conflicts_gives_none_ttc_and_zero_heatmap():
    cd = ConflictDetector(0.05, 640, 480)
    res = cd.finalize(2.5)
    assert res["total_conflicts"] == 0 and res["min_ttc_seconds"] is None
    assert res["heatmap_5x5"] == [0.0] * 25


def test_heatmap_cells_and_shares():
    pts = [(10, 10), (20, 20), (630, 470), (320, 240)]
    h = conflict_heatmap(pts, 640, 480)
    assert h["heatmap_counts_5x5"][0] == 2 and h["heatmap_counts_5x5"][24] == 1 and h["heatmap_counts_5x5"][12] == 1
    assert sum(h["heatmap_share_5x5"]) == pytest.approx(100.0)
    assert h["heatmap_5x5"][0] == 1.0 and h["heatmap_5x5"][24] == 0.5


# -------------------------------------------------------------- safety indices
def test_safety_indices_hand_computed():
    r = calculate_safety_indices(spd_avg=30, spd_max=36, speed_limit=30, tv_avg=600, tv_peak=900,
                                 pv_avg=120, pv_peak=180, ttc_min=2.0, wt_ped=10, ttc_n=0.3, wt_n=0.3)
    # VSn=1.2, TVn=1.5, PVn=1.5
    # PSI = 100*(0.5028*0.3 + 0.2562*1.2 + 0.1394*1.5 + 0.0670*1.5 + 0.0348*0.3)
    #     = 100*(0.15084 + 0.30744 + 0.2091 + 0.1005 + 0.01044) = 77.832
    assert r["PSI_raw"] == pytest.approx(77.83, abs=0.01)
    assert r["PSI"] == pytest.approx(77.8)
    assert r["SRI"] == pytest.approx(1.0)
    assert r["CRI"] == pytest.approx(30 * 600 / 2.0)     # 9000
    assert r["PRI"] == pytest.approx(120 * 10 / 2.0)     # 600
    assert r["PEI"] == pytest.approx(120 * 600)          # 72000


def test_safety_indices_no_conflict_no_pedestrians():
    r = calculate_safety_indices(25, 30, 30, 500, 500, 0, 0, None, 0)
    assert r["CRI"] == 0 and r["PRI"] == 0 and r["PEI"] == 0
    assert r["parameters"]["ttc"] is None
    assert 0 <= r["PSI"] <= 100


def test_psi_is_clamped():
    r = calculate_safety_indices(10, 40, 30, 100, 400, 10, 40, 1.0, 5)
    assert r["PSI_raw"] > 100 and r["PSI"] == 100.0


def test_speed_statistics():
    s = speed_statistics([10, 20, 30, 40], 30)
    assert s["avg_speed_kmh"] == 25.0 and s["speed_violations_count"] == 1 and s["speed_compliance_rate"] == 75.0


# ------------------------------------------------------------------- classes
def test_canonical_labels():
    assert canonical_name("Person") == "Pedestrian"
    assert canonical_name("2W") == "Bike"
    assert canonical_name("Heavy Truck") == "Auto"
    assert canonical_name("Buses") == "Bus"
    assert canonical_name("auto-rickshaw") == "Auto"


def test_track_maps_truck_to_auto():
    track = Track(1, [10, 10, 40, 40], "Truck", 0.9, 0.0)
    track.update([12, 12, 42, 42], "Truck", 0.8, 0.1)
    assert track.cls == "Auto"


def test_annotated_video_displays_truck_detections_as_auto(monkeypatch):
    labels = []
    real_put_text = cv2.putText

    def capture_put_text(image, text, *args, **kwargs):
        labels.append(text)
        return real_put_text(image, text, *args, **kwargs)

    monkeypatch.setattr(cv2, "putText", capture_put_text)
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    line = build_line(320, 240, 0, 0.5, 1, 0.5)
    detections = [{"bbox": [100, 100, 180, 180], "track_id": 7,
                   "class_name": "Truck", "confidence": 0.9, "counted": False}]

    video_service.annotate_frame(frame, detections, line, 1, 0)

    assert any("Auto #7" in label for label in labels)
    assert not any("Truck" in label for label in labels)


def test_composition_flags_unsupported_classes():
    comp = vehicle_composition({"Car": 3, "Truck": 1}, ["Bike", "Car", "Person", "Truck"])
    by = {c["name"]: c for c in comp}
    assert by["Car"]["percent"] == 75.0 and by["Auto"]["percent"] == 25.0 and by["Bike"]["percent"] == 0.0
    assert by["Auto"]["supported"] is True and by["Auto"]["count"] == 1
    assert by["Bus"]["supported"] is False


def test_postprocess_rider_and_duplicate():
    dets = [
        {"bbox": [100, 100, 160, 200], "confidence": 0.9, "class_name": "Bike"},
        {"bbox": [110, 90, 150, 160], "confidence": 0.7, "class_name": "Pedestrian"},   # rider
        {"bbox": [400, 100, 460, 200], "confidence": 0.8, "class_name": "Pedestrian"},  # real pedestrian
        {"bbox": [600, 100, 700, 200], "confidence": 0.9, "class_name": "Truck"},
        {"bbox": [602, 102, 702, 198], "confidence": 0.6, "class_name": "Car"},         # same object
    ]
    out, st = postprocess(dets)
    assert [d["class_name"] for d in out].count("Pedestrian") == 1
    assert st["riders_suppressed"] == 1 and st["vehicle_duplicates_merged"] == 1


# ------------------------------------------------------------ perspective model
def test_perspective_fit_recovers_known_camera():
    import math as _m
    from backend.services.calibration import fit_perspective
    W, H, yh, hc = 848, 478, 160.0, 1.6
    # cars of width 1.75 m placed at bottom rows 200..470: pixel width = (1.75/1.6)*(y - yh)
    boxes = []
    for i, yb in enumerate(range(200, 471, 10)):
        wpx = 1.75 / hc * (yb - yh)
        cx = 200 + (i * 37) % 400
        boxes.append([cx - wpx / 2, yb - wpx * 0.8, cx + wpx / 2, yb])
    model, diag = fit_perspective(boxes, W, H, hfov_deg=65)
    assert diag["accepted"]
    assert model.yh == pytest.approx(yh, abs=0.5) and model.hc == pytest.approx(hc, abs=0.01)
    # lateral: 100 px right of centre at row 360 (dy=200) -> X = 100*1.6/200 = 0.8 m
    X, Z = model.project(W / 2 + 100, 360)
    assert X == pytest.approx(0.8, abs=0.01)
    f = (W / 2) / _m.tan(_m.radians(32.5))
    assert Z == pytest.approx(f * hc / 200, rel=1e-3)
    assert model.project(400, yh + 5) is None   # far field rejected


def test_perspective_speed_of_receding_car():
    from backend.services.calibration import FlatGroundPerspective
    m = FlatGroundPerspective(848, 478, horizon_y=160, camera_height_m=1.6, hfov_deg=65)
    # car driving away at 10 m/s from Z=8 m: row y = yh + f*hc/Z, sampled at 10 Hz for 2 s
    hist = []
    for k in range(21):
        Z = 8 + 10 * k * 0.1
        hist.append((k * 0.1, 424.0, 160 + m.f * 1.6 / Z, 50))
    assert track_speed_mps(hist, m) == pytest.approx(10.0, rel=1e-6)


def test_no_id_switch_between_pedestrian_and_vehicle():
    from backend.services.tracking_service import IoUTracker
    tr = IoUTracker(max_age_sec=1.0)
    for k in range(5):
        tr.update(k * 0.1, [{"bbox": [100 + 2 * k, 200, 160 + 2 * k, 260], "confidence": 0.9, "class_name": "Bike"}])
    # bike missed; a pedestrian appears nearby with little overlap -> must be a new track
    m = tr.update(0.6, [{"bbox": [150, 150, 190, 250], "confidence": 0.8, "class_name": "Pedestrian"}])
    assert m[0][0].id != 1


def test_truncated_box_does_not_trigger_crossing():
    line = CountingLine((0, 300), (848, 300), thickness_px=4)
    tt = TrafficTracker(848, 478, 30, line, pixel_to_meter=0.05)
    # object clipped by the right edge: visible box bottom grows from 250 to 320 as it exits
    for k, bottom in enumerate([250, 260, 270, 290, 310, 320]):
        tt.process(k * 0.1, [{"bbox": [770, 140, 848, bottom], "confidence": 0.9, "class_name": "Car"}])
    assert tt.get_summary()["vehicle_count"] == 0
