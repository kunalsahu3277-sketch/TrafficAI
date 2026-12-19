"""
Intersection geometry analysis from a single uploaded photograph.

What it measures (all from the image itself, nothing is assumed):
  1. Road-marking extraction: white and yellow paint masks (HLS thresholds) ->
     edges -> probabilistic Hough line segments.
  2. Dominant road axes: length-weighted histogram of segment orientations
     (0-180 deg, 5 deg bins, circular smoothing). Peaks >= 25 % of the maximum
     and >= 25 deg apart are reported as axes.
  3. Axis crossing angle and an estimated junction point (least-squares
     intersection of the two strongest axes' representative lines).
  4. Estimated number of arms: for each axis, marking length on each side of
     the junction point along that axis; a side holding >= 15 % of the axis'
     marking length counts as one arm.
  5. Zebra-crossing candidates: groups of >= 4 parallel, similarly sized,
     elongated white blobs (stripes) close to each other.
  6. Road users: YOLO detections with the shared canonical class mapping.

Limits: pixel geometry in the camera's perspective; widths/lengths are only
converted to metres if the caller provides a metres-per-pixel scale. Results are
heuristic estimates and are labelled as such in the response.
"""
import base64
import math
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from backend.services.detections import extract_detections, postprocess
from backend.services.classes import canonical_name

AXIS_COLORS = [(0, 200, 255), (255, 120, 0), (0, 255, 120), (200, 0, 255)]


def _marking_mask(img: np.ndarray) -> np.ndarray:
    hls = cv2.cvtColor(img, cv2.COLOR_BGR2HLS)
    l, s = hls[:, :, 1], hls[:, :, 2]
    # adaptive white threshold: bright relative to the image, low saturation
    l_thr = max(170, int(np.percentile(l, 92)))
    white = ((l >= l_thr) & (s < 90)).astype(np.uint8) * 255
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    yellow = cv2.inRange(hsv, (15, 80, 120), (35, 255, 255))
    mask = cv2.bitwise_or(white, yellow)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return mask, white


MIN_AXIS_SEGMENTS = 6
MIN_MARKING_LENGTH_DIAG = 2.5


def _segments(mask: np.ndarray, diag: float) -> List[Tuple[float, float, float, float]]:
    edges = cv2.Canny(mask, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=40,
                            minLineLength=int(diag * 0.035), maxLineGap=int(diag * 0.01) + 3)
    if lines is None:
        return []
    # OpenCV 4 returns (N,1,4), OpenCV 5 returns (N,4)
    return [tuple(map(float, l)) for l in np.asarray(lines).reshape(-1, 4)]


def _dominant_axes(segs) -> List[Dict]:
    if not segs:
        return []
    hist = np.zeros(36)
    for x1, y1, x2, y2 in segs:
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180
        hist[int(ang // 5) % 36] += math.hypot(x2 - x1, y2 - y1)
    smooth = np.array([hist[(i - 1) % 36] * 0.5 + hist[i] + hist[(i + 1) % 36] * 0.5 for i in range(36)])
    mx = smooth.max()
    peaks = []
    for i in np.argsort(-smooth):
        if smooth[i] < 0.25 * mx:
            break
        ang = i * 5 + 2.5
        if all(min(abs(ang - p), 180 - abs(ang - p)) >= 25 for p in [q["angle_deg"] for q in peaks]):
            if smooth[i] >= smooth[(i - 1) % 36] and smooth[i] >= smooth[(i + 1) % 36]:
                peaks.append({"angle_deg": ang, "weight": float(smooth[i])})
        if len(peaks) == 4:
            break
    total = sum(p["weight"] for p in peaks) or 1.0
    for p in peaks:
        p["share"] = round(p["weight"] / total, 3)
    return peaks


def _assign(segs, axes):
    groups = {i: [] for i in range(len(axes))}
    for s in segs:
        x1, y1, x2, y2 = s
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180
        best, bd = None, 15.0
        for i, a in enumerate(axes):
            d = min(abs(ang - a["angle_deg"]), 180 - abs(ang - a["angle_deg"]))
            if d <= bd:
                best, bd = i, d
        if best is not None:
            groups[best].append(s)
    return groups


def _junction(groups, axes) -> Optional[Tuple[float, float]]:
    if len(axes) < 2:
        return None
    # representative line for each of the two strongest axes: through the length-weighted centroid
    reps = []
    for i in range(2):
        g = groups.get(i) or []
        if not g:
            return None
        L = np.array([math.hypot(s[2] - s[0], s[3] - s[1]) for s in g])
        mid = np.array([((s[0] + s[2]) / 2, (s[1] + s[3]) / 2) for s in g])
        c = (mid * L[:, None]).sum(0) / L.sum()
        th = math.radians(axes[i]["angle_deg"])
        reps.append((c, np.array([math.cos(th), math.sin(th)])))
    (c1, d1), (c2, d2) = reps
    A = np.array([d1, -d2]).T
    if abs(np.linalg.det(A)) < 1e-6:
        return None
    t = np.linalg.solve(A, c2 - c1)
    p = c1 + d1 * t[0]
    return float(p[0]), float(p[1])


def _arms(groups, axes, junction, w, h) -> Tuple[int, List[Dict]]:
    if junction is None:
        return (2 if axes else 0), []
    jx, jy = junction
    arms = []
    for i, a in enumerate(axes[:2]):
        th = math.radians(a["angle_deg"])
        d = (math.cos(th), math.sin(th))
        neg = pos = 0.0
        for s in groups.get(i, []):
            L = math.hypot(s[2] - s[0], s[3] - s[1])
            mx, my = (s[0] + s[2]) / 2 - jx, (s[1] + s[3]) / 2 - jy
            if mx * d[0] + my * d[1] >= 0:
                pos += L
            else:
                neg += L
        tot = pos + neg or 1.0
        for side, val in (("+", pos), ("-", neg)):
            if val / tot >= 0.15:
                arms.append({"axis": i, "side": side, "marking_share": round(val / tot, 2)})
    return len(arms), arms


def _crosswalks(white: np.ndarray, diag: float) -> List[Dict]:
    cnts, _ = cv2.findContours(white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    stripes = []
    min_area = (diag * 0.004) ** 2
    max_area = (diag * 0.08) ** 2
    for c in cnts:
        area = cv2.contourArea(c)
        if not (min_area <= area <= max_area):
            continue
        (cx, cy), (rw, rh), ang = cv2.minAreaRect(c)
        long_, short = max(rw, rh), min(rw, rh)
        if short < 2 or long_ / short < 2.0:
            continue
        if area / (rw * rh + 1e-6) < 0.6:  # must be rectangle-like
            continue
        orient = ang if rw >= rh else ang + 90
        stripes.append({"c": (cx, cy), "long": long_, "short": short, "angle": orient % 180})
    used = set()
    groups = []
    for i, s in enumerate(stripes):
        if i in used:
            continue
        grp = [i]
        used.add(i)
        changed = True
        while changed:
            changed = False
            for j, t in enumerate(stripes):
                if j in used:
                    continue
                for k in grp:
                    u = stripes[k]
                    da = min(abs(u["angle"] - t["angle"]), 180 - abs(u["angle"] - t["angle"]))
                    dist = math.hypot(u["c"][0] - t["c"][0], u["c"][1] - t["c"][1])
                    if da < 15 and 0.5 < t["long"] / u["long"] < 2.0 and dist < 4 * max(u["short"], t["short"]) + 0.6 * u["long"]:
                        grp.append(j); used.add(j); changed = True
                        break
        if len(grp) >= 4:
            pts = np.array([stripes[k]["c"] for k in grp])
            x1, y1 = pts.min(0); x2, y2 = pts.max(0)
            pad = np.mean([stripes[k]["long"] for k in grp]) / 2
            groups.append({"stripes": len(grp),
                           "bbox": [int(x1 - pad), int(y1 - pad), int(x2 + pad), int(y2 + pad)],
                           "stripe_angle_deg": round(float(np.median([stripes[k]["angle"] for k in grp])), 1)})
    return groups


def classify_layout(n_axes: int, crossing_angle: Optional[float], n_arms: int) -> str:
    if n_axes == 0:
        return "Undetermined (no road markings detected)"
    if n_axes == 1 or crossing_angle is None:
        return "Single road corridor (no crossing axis detected)"
    if n_arms >= 4:
        kind = "4-arm intersection"
    elif n_arms == 3:
        kind = "3-arm (T / Y) junction"
    else:
        kind = "Crossing axes detected (arm count unclear)"
    skew = "" if crossing_angle >= 70 else " (skewed)"
    return kind + skew


def analyze_intersection_image(img: np.ndarray, predict_fn, pixel_to_meter: Optional[float] = None,
                               conf: float = 0.25) -> Dict[str, Any]:
    h0, w0 = img.shape[:2]
    scale = min(1.0, 1280 / max(w0, h0))
    work = cv2.resize(img, (int(w0 * scale), int(h0 * scale))) if scale < 1 else img.copy()
    h, w = work.shape[:2]
    diag = math.hypot(w, h)

    mask, white = _marking_mask(work)
    segs = _segments(mask, diag)
    axes = _dominant_axes(segs)
    groups = _assign(segs, axes)
    # Evidence gate: an axis needs >= MIN_AXIS_SEGMENTS supporting segments, and the image must
    # contain enough marking length overall; otherwise clutter (trees, buildings, shadows in a
    # street-level view) would be reported as a road layout.
    keep = [i for i in range(len(axes)) if len(groups.get(i, [])) >= MIN_AXIS_SEGMENTS]
    axes = [axes[i] for i in keep]
    groups = _assign(segs, axes)
    seg_len = sum(math.hypot(q[2] - q[0], q[3] - q[1]) for q in segs)
    evidence_ok = bool(axes) and seg_len >= MIN_MARKING_LENGTH_DIAG * diag
    junction = _junction(groups, axes)
    if junction and not (-0.25 * w <= junction[0] <= 1.25 * w and -0.25 * h <= junction[1] <= 1.25 * h):
        junction = None
    crossing = None
    if len(axes) >= 2:
        d = abs(axes[0]["angle_deg"] - axes[1]["angle_deg"])
        crossing = round(min(d, 180 - d), 1)
    n_arms, arm_list = _arms(groups, axes, junction, w, h)
    layout = classify_layout(len(axes), crossing, n_arms)
    if not evidence_ok:
        layout = "Undetermined (insufficient road-marking evidence)"
        n_arms, arm_list, junction, crossing = None, [], None, None
    crosswalks = _crosswalks(white, diag)

    res = predict_fn(work, conf)
    dets, _ = postprocess(extract_detections(res[0]))
    users: Dict[str, int] = {}
    for d in dets:
        users[d["class_name"]] = users.get(d["class_name"], 0) + 1

    # ---- annotation ----
    vis = work.copy()
    tint = np.zeros_like(vis); tint[mask > 0] = (255, 255, 255)
    vis = cv2.addWeighted(vis, 0.85, tint, 0.15, 0)
    for i, g in groups.items():
        for x1, y1, x2, y2 in g:
            cv2.line(vis, (int(x1), int(y1)), (int(x2), int(y2)), AXIS_COLORS[i % 4], 2)
    for cw in crosswalks:
        x1, y1, x2, y2 = cw["bbox"]
        cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 0, 255), 2)
        cv2.putText(vis, f"crosswalk? ({cw['stripes']} stripes)", (x1, max(12, y1 - 6)), 0, 0.5, (0, 0, 255), 2)
    for d in dets:
        x1, y1, x2, y2 = map(int, d["bbox"])
        cv2.rectangle(vis, (x1, y1), (x2, y2), (40, 220, 40), 1)
        cv2.putText(vis, canonical_name(d["class_name"]), (x1, max(10, y1 - 3)), 0, 0.4, (40, 220, 40), 1)
    if junction:
        cv2.drawMarker(vis, (int(junction[0]), int(junction[1])), (0, 0, 255), cv2.MARKER_TILTED_CROSS, 28, 3)
    ok, buf = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 85])
    annotated = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode() if ok else None

    total_len_px = sum(math.hypot(s[2] - s[0], s[3] - s[1]) for s in segs) / scale
    out = {
        "image_size": {"width": w0, "height": h0},
        "analysis_scale": round(scale, 4),
        "marking_pixels_pct": round(float((mask > 0).mean() * 100), 2),
        "line_segments": len(segs),
        "total_marking_length_px": round(total_len_px, 1),
        "total_marking_length_m": round(total_len_px * pixel_to_meter, 1) if pixel_to_meter else None,
        "dominant_axes": [{"angle_deg": a["angle_deg"], "share": a["share"],
                           "segments": len(groups.get(i, []))} for i, a in enumerate(axes)],
        "axis_crossing_angle_deg": crossing,
        "junction_point_px": [round(junction[0] / scale, 1), round(junction[1] / scale, 1)] if junction else None,
        "estimated_arms": n_arms,
        "arms": arm_list,
        "layout": layout,
        "evidence": {"sufficient": evidence_ok, "marking_length_over_diagonal": round(seg_len / diag, 2),
                     "required_length_over_diagonal": MIN_MARKING_LENGTH_DIAG,
                     "min_segments_per_axis": MIN_AXIS_SEGMENTS},
        "crosswalk_candidates": [{**c, "bbox": [int(v / scale) for v in c["bbox"]]} for c in crosswalks],
        "road_users": users,
        "road_user_total": len(dets),
        "annotated_image": annotated,
        "method": "Hough line segments on white/yellow marking masks; orientation clustering; stripe grouping for zebra crossings; YOLO road users.",
        "limitations": [
            "Geometry is measured in image pixels under camera perspective; it is an estimate, not a survey.",
            "Lane widths and arm lengths in metres require a calibrated metres-per-pixel scale (and an overhead view for accuracy).",
            "Worn, occluded or absent markings reduce the number of detected axes/arms.",
            "Designed for overhead / high-angle views of the junction; street-level dash-cam views usually give 'Undetermined'.",
        ],
    }
    return out
