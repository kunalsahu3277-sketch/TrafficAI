"""
Intersection geometry extraction against synthetic images with known ground truth.
The YOLO step is replaced by an empty result so the test exercises only the geometry pipeline.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services.geometry_service import analyze_intersection_image  # noqa: E402


def no_detections(img, conf):
    return [SimpleNamespace(boxes=None, names={})]


def four_arm(rotate_deg=0.0):
    """800x800 plan view: two 200 px roads crossing at 90°, centre (400,400), 4 zebra crossings."""
    img = np.full((800, 800, 3), (60, 110, 60), np.uint8)
    cv2.rectangle(img, (300, 0), (500, 800), (70, 70, 70), -1)
    cv2.rectangle(img, (0, 300), (800, 500), (70, 70, 70), -1)
    for t in range(0, 280, 40):
        cv2.line(img, (400, t), (400, t + 22), (255, 255, 255), 4)
        cv2.line(img, (400, 800 - t), (400, 778 - t), (255, 255, 255), 4)
        cv2.line(img, (t, 400), (t + 22, 400), (255, 255, 255), 4)
        cv2.line(img, (800 - t, 400), (778 - t, 400), (255, 255, 255), 4)
    for i in range(7):
        o = 310 + i * 27
        cv2.rectangle(img, (o, 250), (o + 14, 290), (255, 255, 255), -1)
        cv2.rectangle(img, (o, 510), (o + 14, 550), (255, 255, 255), -1)
        cv2.rectangle(img, (250, o), (290, o + 14), (255, 255, 255), -1)
        cv2.rectangle(img, (510, o), (550, o + 14), (255, 255, 255), -1)
    for x in (300, 500):
        cv2.line(img, (x, 0), (x, 300), (255, 255, 255), 3)
        cv2.line(img, (x, 500), (x, 800), (255, 255, 255), 3)
    for y in (300, 500):
        cv2.line(img, (0, y), (300, y), (255, 255, 255), 3)
        cv2.line(img, (500, y), (800, y), (255, 255, 255), 3)
    if rotate_deg:
        m = cv2.getRotationMatrix2D((400, 400), rotate_deg, 1.0)
        img = cv2.warpAffine(img, m, (800, 800), borderValue=(60, 110, 60))
    return img


def test_four_arm_right_angle():
    r = analyze_intersection_image(four_arm(), no_detections)
    assert r["evidence"]["sufficient"]
    assert r["layout"].startswith("4-arm")
    assert r["estimated_arms"] == 4
    assert abs(r["axis_crossing_angle_deg"] - 90) <= 5
    jx, jy = r["junction_point_px"]
    assert abs(jx - 400) < 15 and abs(jy - 400) < 15
    assert len(r["crosswalk_candidates"]) == 4


def test_rotated_intersection_keeps_geometry():
    r = analyze_intersection_image(four_arm(30), no_detections)
    assert r["estimated_arms"] == 4
    assert abs(r["axis_crossing_angle_deg"] - 90) <= 5
    angles = sorted(a["angle_deg"] for a in r["dominant_axes"])
    # axes at 0°/90° rotated by -30° (image y down) -> ~60° and ~150°
    assert any(abs(a - 60) <= 5 for a in angles) and any(abs(a - 150) <= 5 for a in angles)


def test_clutter_is_not_reported_as_layout():
    img = np.full((478, 848, 3), (90, 120, 90), np.uint8)
    for (x1, y1, x2, y2) in [(650, 20, 720, 0), (640, 110, 700, 10), (660, 30, 800, 40), (20, 350, 90, 355)]:
        cv2.line(img, (x1, y1), (x2, y2), (230, 230, 230), 3)
    r = analyze_intersection_image(img, no_detections)
    assert not r["evidence"]["sufficient"]
    assert r["layout"].startswith("Undetermined")
    assert r["estimated_arms"] is None


def test_blank_image():
    r = analyze_intersection_image(np.zeros((300, 300, 3), np.uint8), no_detections)
    assert r["line_segments"] == 0
    assert r["layout"].startswith("Undetermined")
