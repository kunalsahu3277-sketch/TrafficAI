"""
Multi-object tracking, line-crossing counting and per-track kinematics.

Tracker
-------
IoU + centre-distance association solved with the Hungarian algorithm
(scipy.optimize.linear_sum_assignment), a constant-velocity motion model for
predicting where a lost object should be, and class voting (confidence-weighted
majority over the track's life) so per-frame class flicker (Car <-> Truck) does
not create duplicate counts. A track must be matched `min_hits` times before it
is "confirmed"; unconfirmed one-off false positives are never counted.

The tracker is instantiated per video job, so concurrent jobs can never share
or mix track state.

Kinematics
----------
All ground-plane quantities use the bottom-centre of the bounding box (the
point where the object touches the road), projected to metres by a ground
projector (see calibration.py: constant scale or self-calibrated perspective).
Speed of a track = median over sliding windows of ~1 s of
    |ground(t+W) - ground(t)| / W      [m/s]  (x3.6 -> km/h)
which suppresses bounding-box jitter that frame-to-frame differences amplify.
"""
import math
import logging
from typing import Dict, List, Optional, Tuple, Any

import numpy as np
import cv2
from scipy.optimize import linear_sum_assignment

from backend.config import settings
from backend.services.classes import PEDESTRIAN, VEHICLE_CLASSES, canonical_name
from backend.services.counting import CountingLine, LineCrossingCounter
from backend.services.calibration import as_projector, ConstantScale

logger = logging.getLogger("neural_traffic.tracking_service")

SPEED_WINDOW_SEC = 1.0
MIN_SPEED_SPAN_SEC = 0.5
VELOCITY_WINDOW_SEC = 0.6
MAX_VEHICLE_SPEED_KMH = 100.0  # above this a per-vehicle speed is treated as a tracking error (urban scope)
MAX_PED_SPEED_MPS = 3.5
STATIONARY_PED_MPS = 0.3
MOVING_VEHICLE_KMH = 3.0


# ---------------------------------------------------------------------------
# Calibration helpers (kept from the original API)
# ---------------------------------------------------------------------------
def auto_detect_counting_line(video_path: str, sample_frames: int = 40, orientation: str = "horizontal") -> float:
    """
    Motion-density based placement. For a horizontal line returns the row ratio
    (y / H) with the most frame-difference energy inside the central 30-70 %
    band; for a vertical line the column ratio (x / W).
    Falls back to settings.LINE_POSITION_RATIO.
    """
    try:
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return settings.LINE_POSITION_RATIO
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        step = max(1, total // sample_frames)
        acc = None
        prev = None
        for fi in range(0, max(1, min(total - 1, sample_frames * step)), step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ret, frame = cap.read()
            if not ret:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            if prev is not None and prev.shape == gray.shape:
                diff = cv2.absdiff(gray, prev).astype(np.float64)
                prof = diff.sum(axis=1) if orientation == "horizontal" else diff.sum(axis=0)
                acc = prof if acc is None else acc + prof
            prev = gray
        cap.release()
        if acc is None or acc.max() == 0:
            return settings.LINE_POSITION_RATIO
        n = len(acc)
        lo, hi = int(n * 0.30), int(n * 0.70)
        best = lo + int(np.argmax(acc[lo:hi]))
        ratio = round(best / n, 3)
        logger.info(f"[AutoLine] {orientation} line at {best}/{n} -> ratio {ratio}")
        return ratio
    except Exception as exc:
        logger.warning(f"[AutoLine] Failed ({exc}); using default {settings.LINE_POSITION_RATIO}")
        return settings.LINE_POSITION_RATIO


def auto_calibrate_ttc_threshold(speed_samples: List[float]) -> float:
    """
    Speed-dependent TTC threshold (seconds) from the mean observed vehicle speed:
    >60 km/h -> 1.2 s, >40 -> 1.8 s, 20-40 -> 2.5 s, <20 -> 3.5 s.
    """
    if not speed_samples:
        return settings.TTC_CONFLICT_THRESHOLD_SEC
    avg_speed = float(np.mean(speed_samples))
    if avg_speed > 60:
        threshold = 1.2
    elif avg_speed > 40:
        threshold = 1.8
    elif avg_speed >= 20:
        threshold = 2.5
    else:
        threshold = 3.5
    logger.info(f"[AutoTTC] avg_speed={avg_speed:.1f} km/h -> TTC threshold={threshold}s")
    return threshold


# ---------------------------------------------------------------------------
# Tracker
# ---------------------------------------------------------------------------
def _iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    ix1 = np.maximum(a[:, None, 0], b[None, :, 0])
    iy1 = np.maximum(a[:, None, 1], b[None, :, 1])
    ix2 = np.minimum(a[:, None, 2], b[None, :, 2])
    iy2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    aa = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    bb = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = aa[:, None] + bb[None, :] - inter
    return np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0)


class Track:
    __slots__ = ("id", "bbox", "vx", "vy", "last_t", "first_t", "hits", "votes", "history", "matched_now", "last_conf")

    def __init__(self, tid: int, bbox, cls: str, conf: float, t: float):
        cls = canonical_name(cls)
        self.id = tid
        self.bbox = np.array(bbox, dtype=np.float64)
        self.vx = 0.0
        self.vy = 0.0
        self.last_t = t
        self.first_t = t
        self.hits = 1
        self.votes: Dict[str, float] = {cls: conf}
        self.history: List[Tuple[float, float, float, float]] = []  # (t, anchor_x, anchor_y, width)
        self.matched_now = True
        self.last_conf = conf
        self._record(t)

    def _record(self, t: float):
        x1, y1, x2, y2 = self.bbox
        self.history.append((t, (x1 + x2) / 2.0, y2, x2 - x1))

    @property
    def cls(self) -> str:
        return max(self.votes.items(), key=lambda kv: kv[1])[0]

    def predicted(self, t: float) -> np.ndarray:
        dt = t - self.last_t
        return self.bbox + np.array([self.vx * dt, self.vy * dt, self.vx * dt, self.vy * dt])

    def update(self, bbox, cls: str, conf: float, t: float):
        cls = canonical_name(cls)
        bbox = np.array(bbox, dtype=np.float64)
        dt = t - self.last_t
        if dt > 0:
            cx_old, cy_old = (self.bbox[0] + self.bbox[2]) / 2, (self.bbox[1] + self.bbox[3]) / 2
            cx_new, cy_new = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
            a = 0.5
            self.vx = a * (cx_new - cx_old) / dt + (1 - a) * self.vx
            self.vy = a * (cy_new - cy_old) / dt + (1 - a) * self.vy
        self.bbox = bbox
        self.last_t = t
        self.hits += 1
        self.votes[cls] = self.votes.get(cls, 0.0) + conf
        self.last_conf = conf
        self.matched_now = True
        self._record(t)


class IoUTracker:
    def __init__(self, max_age_sec: float = 1.0, min_hits: int = 3):
        self.max_age = max_age_sec
        self.min_hits = min_hits
        self.tracks: Dict[int, Track] = {}
        self.finished: Dict[int, Track] = {}
        self._next_id = 1

    def update(self, t: float, dets: List[Dict]) -> List[Tuple[Track, Dict]]:
        for tr in self.tracks.values():
            tr.matched_now = False
        track_list = list(self.tracks.values())
        matches: List[Tuple[Track, Dict]] = []
        unmatched_dets = list(range(len(dets)))

        if track_list and dets:
            P = np.array([tr.predicted(t) for tr in track_list])
            D = np.array([d["bbox"] for d in dets], dtype=np.float64)
            iou = _iou_matrix(P, D)
            pc = np.stack([(P[:, 0] + P[:, 2]) / 2, (P[:, 1] + P[:, 3]) / 2], 1)
            dc = np.stack([(D[:, 0] + D[:, 2]) / 2, (D[:, 1] + D[:, 3]) / 2], 1)
            dist = np.linalg.norm(pc[:, None, :] - dc[None, :, :], axis=2)
            pdiag = np.hypot(P[:, 2] - P[:, 0], P[:, 3] - P[:, 1])
            ddiag = np.hypot(D[:, 2] - D[:, 0], D[:, 3] - D[:, 1])
            scale = np.maximum(np.maximum(pdiag[:, None], ddiag[None, :]), 1.0)
            ndist = dist / scale
            size_ratio = np.maximum(pdiag[:, None], ddiag[None, :]) / np.maximum(np.minimum(pdiag[:, None], ddiag[None, :]), 1.0)
            # Distance gate (after constant-velocity prediction) grows with the time the track
            # has been unseen: 0.3 box-diagonals + 1.5 diagonals per second of gap (max 1.0).
            gap = np.array([max(0.0, t - tr.last_t) for tr in track_list])
            ndist_max = np.minimum(1.0, 0.3 + 1.5 * gap)[:, None]
            valid = ((iou >= 0.1) | (ndist < ndist_max)) & (size_ratio < 2.5)
            # Pedestrian <-> vehicle class changes are almost always a different object
            # (e.g. a rider whose scooter was missed in this frame): allow only with strong overlap.
            tr_ped = np.array([tr.cls == PEDESTRIAN for tr in track_list])
            det_ped = np.array([d["class_name"] == PEDESTRIAN for d in dets])
            group_change = tr_ped[:, None] != det_ped[None, :]
            valid &= ~group_change | (iou >= 0.3)
            cost = (1.0 - iou) + 0.5 * np.minimum(ndist, 1.0) + 0.3 * group_change
            cost = np.where(valid, cost, 1e6)
            rows, cols = linear_sum_assignment(cost)
            used = set()
            for r, c in zip(rows, cols):
                if cost[r, c] >= 1e5:
                    continue
                tr = track_list[r]
                d = dets[c]
                tr.update(d["bbox"], d["class_name"], d["confidence"], t)
                matches.append((tr, d))
                used.add(c)
            unmatched_dets = [i for i in range(len(dets)) if i not in used]

        for i in unmatched_dets:
            d = dets[i]
            tr = Track(self._next_id, d["bbox"], d["class_name"], d["confidence"], t)
            self._next_id += 1
            self.tracks[tr.id] = tr
            matches.append((tr, d))

        for tid in list(self.tracks.keys()):
            tr = self.tracks[tid]
            if not tr.matched_now and (t - tr.last_t) > self.max_age:
                self.finished[tid] = self.tracks.pop(tid)
        return matches

    def all_tracks(self) -> Dict[int, Track]:
        out = dict(self.finished)
        out.update(self.tracks)
        return out


# ---------------------------------------------------------------------------
# Kinematics
# ---------------------------------------------------------------------------
def _ground(history, proj) -> List[Tuple[float, float, float]]:
    """(t, X_m, Y_m) for history points that project onto the usable ground plane."""
    out = []
    for h in history:
        g = proj.project(h[1], h[2])
        if g is not None:
            out.append((h[0], g[0], g[1]))
    return out


def track_speed_mps(history, proj, window: float = SPEED_WINDOW_SEC,
                    min_span: float = MIN_SPEED_SPAN_SEC) -> Optional[float]:
    """Median windowed ground speed (m/s); None if observed on the ground plane < min_span s."""
    g = _ground(history, as_projector(proj))
    if len(g) < 2:
        return None
    span = g[-1][0] - g[0][0]
    if span < min_span:
        return None
    w = min(window, span)
    speeds = []
    j = 0
    n = len(g)
    for i in range(n):
        ti = g[i][0]
        j = max(j, i)
        while j < n and g[j][0] - ti < w - 1e-9:
            j += 1
        if j >= n:
            break
        dt = g[j][0] - ti
        speeds.append(math.hypot(g[j][1] - g[i][1], g[j][2] - g[i][2]) / dt)
    return float(np.median(speeds)) if speeds else None


def recent_velocity(history, proj, window: float = VELOCITY_WINDOW_SEC) -> Optional[Tuple[float, float]]:
    """Ground velocity (m/s) over the last `window` seconds of the track."""
    proj = as_projector(proj)
    if len(history) < 2:
        return None
    t_now = history[-1][0]
    k = len(history) - 1
    while k > 0 and t_now - history[k - 1][0] <= window + 1e-9:
        k -= 1
    dt = t_now - history[k][0]
    if dt < 0.2:
        return None
    a = proj.project(history[k][1], history[k][2])
    b = proj.project(history[-1][1], history[-1][2])
    if a is None or b is None:
        return None
    return ((b[0] - a[0]) / dt, (b[1] - a[1]) / dt)


def stationary_time(history, proj, threshold_mps: float = STATIONARY_PED_MPS) -> float:
    """Total seconds during which the object moved slower than threshold (0.5 s steps)."""
    g = _ground(history, as_projector(proj))
    total = 0.0
    i = 0
    while i < len(g) - 1:
        j = i + 1
        while j < len(g) - 1 and g[j][0] - g[i][0] < 0.5:
            j += 1
        dt = g[j][0] - g[i][0]
        if 0 < dt <= 1.5:
            v = math.hypot(g[j][1] - g[i][1], g[j][2] - g[i][2]) / dt
            if v < threshold_mps:
                total += dt
        i = j
    return total


# ---------------------------------------------------------------------------
# Per-job traffic tracker
# ---------------------------------------------------------------------------
class TrafficTracker:
    def __init__(self, frame_width: int, frame_height: int, fps: float, line: CountingLine,
                 pixel_to_meter: float = None, speed_limit_kmh: float = None,
                 min_hits: int = 3, max_age_sec: float = 1.0, projector=None):
        self.w = frame_width
        self.h = frame_height
        self.fps = max(1.0, float(fps))
        self.proj = projector or ConstantScale(float(pixel_to_meter or settings.PIXEL_TO_METER), calibrated=pixel_to_meter is not None)
        self.speed_limit = float(speed_limit_kmh or settings.DEFAULT_SPEED_LIMIT_KMH)
        self.line = line
        self.counter = LineCrossingCounter(line)
        self.tracker = IoUTracker(max_age_sec=max_age_sec, min_hits=min_hits)
        self.min_hits = min_hits
        self.active_vehicles_per_step: List[int] = []
        self.steps = 0

    def process(self, t: float, dets: List[Dict]) -> Dict[str, Any]:
        matches = self.tracker.update(t, dets)
        out = []
        active_veh = 0
        for tr, d in matches:
            hist = tr.history[-1]
            if len(tr.history) >= 2:
                prev = tr.history[-2]
                jump = math.hypot(hist[1] - prev[1], hist[2] - prev[2])
                bw, bh = tr.bbox[2] - tr.bbox[0], tr.bbox[3] - tr.bbox[1]
                if jump > math.hypot(bw, bh):
                    # anchor jumped more than one box diagonal in one step: an identity switch,
                    # not motion. Forget the side memory so the jump cannot register as a crossing.
                    self.counter.forget(tr.id)
            if not self._truncated(tr.bbox):
                # a box clipped by the frame edge does not show the real ground-contact point,
                # so it must not decide which side of the line the object is on
                self.counter.update(tr.id, (hist[1], hist[2]), t)
            confirmed = tr.hits >= self.min_hits
            cls = tr.cls
            if confirmed and cls != PEDESTRIAN:
                active_veh += 1
            v = recent_velocity(tr.history, self.proj)
            spd = math.hypot(*v) * 3.6 if v else 0.0
            out.append({
                "track_id": tr.id,
                "bbox": [int(round(x)) for x in tr.bbox],
                "class_name": cls,
                "confidence": round(d["confidence"], 3),
                "speed_kmh": round(spd, 1) if confirmed else 0.0,
                "confirmed": confirmed,
                "counted": tr.id in self.counter.crossed and confirmed,
                "is_pedestrian": cls == PEDESTRIAN,
            })
        self.active_vehicles_per_step.append(active_veh)
        self.steps += 1
        return {"timestamp": round(t, 3), "detections": out}

    def _truncated(self, bbox, margin: float = 3.0) -> bool:
        """
        Left/right clipping shifts the visible box centre, so the anchor's x is unknown.
        Bottom clipping is harmless: the true ground point lies at or below the frame edge,
        i.e. on the same side as the clipped anchor for any line drawn inside the frame.
        """
        return bbox[0] <= margin or bbox[2] >= self.w - margin

    def confirmed_tracks(self) -> Dict[int, Track]:
        return {k: v for k, v in self.tracker.all_tracks().items() if v.hits >= self.min_hits}

    def live_counts(self) -> Tuple[int, int]:
        tracks = self.tracker.all_tracks()
        veh = sum(1 for tid in self.counter.crossed if tid in tracks and tracks[tid].hits >= self.min_hits and tracks[tid].cls != PEDESTRIAN)
        ped = sum(1 for tr in tracks.values() if tr.hits >= self.min_hits and tr.cls == PEDESTRIAN)
        return veh, ped

    def get_summary(self) -> Dict[str, Any]:
        tracks = self.confirmed_tracks()
        veh_tracks = {k: t for k, t in tracks.items() if t.cls != PEDESTRIAN}
        ped_tracks = {k: t for k, t in tracks.items() if t.cls == PEDESTRIAN}

        # --- line-crossing counts (vehicles and pedestrians separately) ---
        crossings = []
        for tid, ev in self.counter.crossed.items():
            tr = tracks.get(tid)
            if tr is None:
                continue
            crossings.append({"track_id": tid, "t": round(ev["t"], 3), "direction": ev["direction"], "class_name": tr.cls})
        crossings.sort(key=lambda e: e["t"])
        veh_cross = [c for c in crossings if c["class_name"] != PEDESTRIAN]
        ped_cross = [c for c in crossings if c["class_name"] == PEDESTRIAN]

        class_counts: Dict[str, int] = {}
        for c in veh_cross:
            class_counts[c["class_name"]] = class_counts.get(c["class_name"], 0) + 1
        direction_counts = {"inbound": 0, "outbound": 0}
        for c in veh_cross:
            direction_counts[c["direction"]] += 1

        observed_class_counts: Dict[str, int] = {}
        for t in tracks.values():
            observed_class_counts[t.cls] = observed_class_counts.get(t.cls, 0) + 1

        # --- vehicle speeds: one value per confirmed vehicle track ---
        per_vehicle = []
        stationary_vehicles = 0
        for tid, t in veh_tracks.items():
            v = track_speed_mps(t.history, self.proj)
            if v is None:
                continue
            kmh = v * 3.6
            if kmh > MAX_VEHICLE_SPEED_KMH:
                continue  # physically implausible -> tracking error, excluded
            if kmh < MOVING_VEHICLE_KMH:
                stationary_vehicles += 1
                continue
            per_vehicle.append({"track_id": tid, "class_name": t.cls, "speed_kmh": round(kmh, 2),
                                "crossed_line": tid in self.counter.crossed})
        speeds = [p["speed_kmh"] for p in per_vehicle]

        # --- pedestrians: unique confirmed tracks ---
        walk_speeds = []
        wait_times = []
        ped_first_seen = []
        for tid, t in ped_tracks.items():
            ped_first_seen.append(t.first_t)
            v = track_speed_mps(t.history, self.proj)
            if v is not None and 0.2 <= v <= MAX_PED_SPEED_MPS:
                walk_speeds.append(v)
            wait_times.append(stationary_time(t.history, self.proj))

        return {
            "vehicle_count": len(veh_cross),
            "pedestrian_count": len(ped_tracks),
            "pedestrian_line_crossings": len(ped_cross),
            "unique_vehicle_tracks": len(veh_tracks),
            "class_counts": class_counts,
            "observed_class_counts": observed_class_counts,
            "direction_counts": direction_counts,
            "vehicle_crossing_times": [c["t"] for c in veh_cross],
            "pedestrian_first_seen_times": sorted(ped_first_seen),
            "crossings": crossings,
            "vehicle_speeds_kmh": speeds,
            "per_vehicle_speeds": per_vehicle,
            "stationary_vehicles": stationary_vehicles,
            "walk_speeds_mps": walk_speeds,
            "ped_wait_times_sec": wait_times,
        }
