"""
Traffic analytics: conflicts / TTC, volumes, speed statistics, spatial heatmap
and the project's safety indices.

Formulas (project methodology, see generate_report_and_csvs.py / website/app.js)
-------------------------------------------------------------------------------
    PSI = 100 * (w_TTC*TTCn + w_VS*VSn + w_TV*TVn + w_PV*PVn + w_WT*WTn), clamped to [0, 100]
          VSn = v_85 / v_avg              (speed peaking ratio)
          TVn = TV_peak / TV_avg          (vehicle-flow peaking ratio)
          PVn = PV_peak / PV_avg          (pedestrian-flow peaking ratio)
          TTCn, WTn = configured normalised values (not measured from video)
    SRI = v_avg / speed_limit                                [dimensionless, 1 = at limit]
    CRI = (v_avg [km/h] * TV [veh/h]) / TTC_min [s]          [raw, threshold 4000]
    PRI = (PV [ped/h] * WT_ped [s]) / TTC_min [s]            [raw, threshold 1500]
    PEI = PV [ped/h] * TV [veh/h]                            [raw, threshold 100000]

CRI, PRI and PEI are NOT percentages and are not on a 0-100 scale.
If no conflict was observed, TTC_min is undefined (infinite) and CRI = PRI = 0.
"""
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from backend.config import settings
from backend.services.classes import PEDESTRIAN
from backend.services.tracking_service import recent_velocity, track_speed_mps
from backend.services.calibration import as_projector

PSI_WEIGHTS = {"ttc": 0.5028, "vs": 0.2562, "tv": 0.1394, "pv": 0.0670, "wt": 0.0348}
CRI_THRESHOLD = 4000.0
PRI_THRESHOLD = 1500.0
PEI_THRESHOLD = 100000.0
TTC_FLOOR_SEC = 0.1
MAX_RECORDED_TTC = 5.0
MAX_PED_SPEED_MPS = 3.5        # running pedestrian
MAX_VEHICLE_SPEED_MPS = 25.0   # 90 km/h, generous for urban intersections  # candidate observations kept up to the UI's max threshold


# ---------------------------------------------------------------------------
# Conflicts
# ---------------------------------------------------------------------------
def time_to_collision(dp: Tuple[float, float], dv: Tuple[float, float], radius: float) -> Optional[float]:
    """
    Constant-velocity TTC: smallest t > 0 with |dp + dv*t| = radius.
    dp = position of B relative to A (m), dv = velocity of B relative to A (m/s).
    Returns None if objects are not on a collision course or are separating.
    """
    a = dv[0] ** 2 + dv[1] ** 2
    b = 2 * (dp[0] * dv[0] + dp[1] * dv[1])
    c = dp[0] ** 2 + dp[1] ** 2 - radius ** 2
    if a < 1e-9 or b >= 0 or c <= 0:
        return None  # no relative motion, separating, or already overlapping
    disc = b * b - 4 * a * c
    if disc < 0:
        return None  # closest approach is wider than the collision radius
    t = (-b - math.sqrt(disc)) / (2 * a)
    return t if t > 0 else None


def _angle_between(v1, v2) -> Optional[float]:
    n1, n2 = math.hypot(*v1), math.hypot(*v2)
    if n1 < 0.5 or n2 < 0.5:
        return None
    c = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(c))


class ConflictDetector:
    """
    Records candidate conflict observations at every processed time step and
    merges consecutive observations of the same pair into ONE event.

    Noise controls (bounding-box jitter otherwise creates phantom closing speeds):
      * velocities are averaged over the last `velocity_window_sec` (1 s);
      * relative (closing) speed must be >= `min_rel_speed` (1.5 m/s = 5.4 km/h);
      * an event needs >= `min_observations` (3) qualifying observations, and its TTC is the
        robust minimum (2nd-lowest observation) so a single noisy frame cannot set it;
      * observations of the same pair separated by <= `merge_gap_sec` belong to one event;
      * per-object velocities above a class cap (3.5 m/s pedestrians, 25 m/s vehicles) or
        more than 2.5x(+3 m/s) the track's own median speed are treated as glitches;
      * overlapping objects (already within the collision radius) are skipped: in a single
        camera view this is almost always occlusion/depth overlap, not a collision.
    """

    def __init__(self, projector, frame_w: int, frame_h: int,
                 merge_gap_sec: float = 2.0, min_observations: int = 3, min_rel_speed: float = 1.5,
                 velocity_window_sec: float = 1.0):
        self.proj = as_projector(projector)
        self.w = max(1, frame_w)
        self.h = max(1, frame_h)
        self.merge_gap = merge_gap_sec
        self.min_obs = min_observations
        self.min_rel_speed = min_rel_speed
        self.vel_window = velocity_window_sec
        self.observations: List[Dict] = []

    def _radius(self, width_px: float, y: float) -> float:
        return min(1.5, max(0.25, 0.5 * width_px * self.proj.lateral_scale(y)))

    def update(self, t: float, tracks: List[Any]):
        states = []
        for tr in tracks:
            v = recent_velocity(tr.history, self.proj, window=self.vel_window)
            if v is None:
                continue
            vmag = math.hypot(*v)
            cap = MAX_PED_SPEED_MPS if tr.cls == PEDESTRIAN else MAX_VEHICLE_SPEED_MPS
            if vmag > cap:
                continue  # physically implausible for this class -> tracking/depth glitch
            med = track_speed_mps(tr.history, self.proj)
            if med is not None and vmag > 2.5 * med + 3.0:
                continue  # momentary spike inconsistent with the track's own median speed
            _, ax, ay, w = tr.history[-1]
            g = self.proj.project(ax, ay)
            if g is None:
                continue
            states.append((tr.id, tr.cls, g, v, self._radius(w, ay), (ax, ay)))
        for i in range(len(states)):
            for j in range(i + 1, len(states)):
                ida, ca, pa, va, ra, pxa = states[i]
                idb, cb, pb, vb, rb, pxb = states[j]
                if ca == PEDESTRIAN and cb == PEDESTRIAN:
                    continue  # pedestrian-pedestrian interactions are not traffic conflicts
                dp = (pb[0] - pa[0], pb[1] - pa[1])
                dv = (vb[0] - va[0], vb[1] - va[1])
                if math.hypot(*dv) < self.min_rel_speed:
                    continue
                ttc = time_to_collision(dp, dv, ra + rb)
                if ttc is None or ttc > MAX_RECORDED_TTC:
                    continue
                key = (ida, idb) if ida < idb else (idb, ida)
                self.observations.append({
                    "pair": key, "t": t, "ttc": ttc,
                    "classes": (ca, cb),
                    "location_px": ((pxa[0] + pxb[0]) / 2, (pxa[1] + pxb[1]) / 2),
                    "angle": _angle_between(va, vb),
                    "rel_speed_mps": math.hypot(*dv),
                    "distance_m": math.hypot(*dp),
                })

    def finalize(self, ttc_threshold: float) -> Dict[str, Any]:
        obs = [o for o in self.observations if o["ttc"] <= ttc_threshold]
        obs.sort(key=lambda o: (o["pair"], o["t"]))
        events: List[Dict] = []
        group: List[Dict] = []

        def close(g):
            if len(g) < self.min_obs:
                return
            ranked = sorted(g, key=lambda o: o["ttc"])
            best = ranked[1] if len(ranked) >= 2 else ranked[0]  # robust minimum: discard one-frame spike
            raw_min = ranked[0]["ttc"]
            ca, cb = best["classes"]
            if PEDESTRIAN in (ca, cb):
                ctype = "vehicle_pedestrian"
            else:
                angles = [o["angle"] for o in g if o["angle"] is not None]
                ang = float(np.median(angles)) if angles else None
                if ang is None:
                    ctype = "approach_to_stationary"
                elif ang < 30:
                    ctype = "rear_end"
                elif ang > 150:
                    ctype = "head_on"
                else:
                    ctype = "crossing_turning"
            events.append({
                "track_ids": list(best["pair"]),
                "classes": [ca, cb],
                "type": ctype,
                "start_t": round(g[0]["t"], 2),
                "end_t": round(g[-1]["t"], 2),
                "t_min_ttc": round(best["t"], 2),
                "min_ttc_sec": round(max(TTC_FLOOR_SEC, best["ttc"]), 2),
                "raw_min_ttc_sec": round(max(TTC_FLOOR_SEC, raw_min), 2),
                "rel_speed_kmh": round(best["rel_speed_mps"] * 3.6, 1),
                "distance_m": round(best["distance_m"], 2),
                "location_px": [round(best["location_px"][0], 1), round(best["location_px"][1], 1)],
                "observations": len(g),
            })

        for o in obs:
            if group and (o["pair"] != group[-1]["pair"] or o["t"] - group[-1]["t"] > self.merge_gap):
                close(group)
                group = []
            group.append(o)
        if group:
            close(group)
        events.sort(key=lambda e: e["t_min_ttc"])

        counts = {k: 0 for k in ("vehicle_pedestrian", "rear_end", "head_on", "crossing_turning", "approach_to_stationary")}
        for e in events:
            counts[e["type"]] += 1
        vv = counts["rear_end"] + counts["head_on"] + counts["crossing_turning"] + counts["approach_to_stationary"]
        min_ttc = min((e["min_ttc_sec"] for e in events), default=None)
        heat = conflict_heatmap([e["location_px"] for e in events], self.w, self.h)
        return {
            "total_conflicts": len(events),
            "min_ttc_seconds": min_ttc,
            "ttc_threshold_used": round(float(ttc_threshold), 2),
            "vehicle_pedestrian_conflicts": counts["vehicle_pedestrian"],
            "vehicle_vehicle_conflicts": vv,
            "pedestrian_pedestrian_conflicts": 0,
            "conflict_types": counts,
            "events": events,
            "candidate_observations": len(self.observations),
            **heat,
        }


def grid_index(x: float, y: float, w: int, h: int, n: int = 5) -> Tuple[int, int]:
    gx = min(n - 1, max(0, int(x / (w / n))))
    gy = min(n - 1, max(0, int(y / (h / n))))
    return gy, gx


def conflict_heatmap(points: List[Tuple[float, float]], w: int, h: int) -> Dict[str, List]:
    """
    5x5 grid over the camera frame (row-major, top-left first).
      heatmap_counts_5x5 : number of conflict events whose location falls in the cell
      heatmap_share_5x5  : percentage of all conflict events (sums to 100 when events exist)
      heatmap_5x5        : intensity = count / max cell count (0-1), for colouring
    No events -> all zeros (no synthetic baseline).
    """
    grid = np.zeros((5, 5), dtype=np.int64)
    for x, y in points:
        gy, gx = grid_index(x, y, w, h)
        grid[gy, gx] += 1
    total = int(grid.sum())
    mx = int(grid.max())
    intensity = (grid / mx) if mx > 0 else np.zeros((5, 5))
    share = (grid / total * 100) if total > 0 else np.zeros((5, 5))
    return {
        "heatmap_counts_5x5": [int(v) for v in grid.flatten()],
        "heatmap_share_5x5": [round(float(v), 1) for v in share.flatten()],
        "heatmap_5x5": [round(float(v), 3) for v in intensity.flatten()],
    }


def exposure_heatmap(tracks: Dict[int, Any], w: int, h: int) -> List[float]:
    """Road-user activity density (track points per cell, normalised to max). Not conflicts."""
    grid = np.zeros((5, 5))
    for tr in tracks.values():
        for (_, x, y, _) in tr.history:
            gy, gx = grid_index(x, y, w, h)
            grid[gy, gx] += 1
    mx = grid.max()
    return [round(float(v), 3) for v in (grid / mx if mx > 0 else grid).flatten()]


# ---------------------------------------------------------------------------
# Volumes
# ---------------------------------------------------------------------------
def volume_series(event_times: List[float], duration_sec: float, interval_sec: float) -> Dict[str, Any]:
    """
    Converts event timestamps into per-interval counts and hourly flow rates.
      rate_i  = count_i * 3600 / length_i         [per hour]
      average = (total / duration) * 3600         [e.g. TV = vehicles / video seconds * 3600]
      peak    = max_i rate_i
    A trailing remainder shorter than half an interval is merged into the previous
    interval (a 1-2 s stub would give an unstable rate). Every event therefore falls in
    exactly one interval, and because the average is the length-weighted mean of the
    interval rates, peak >= average always holds.
    """
    duration = max(0.0, float(duration_sec))
    if duration <= 0:
        return {"interval_sec": interval_sec, "intervals": [], "total": len(event_times),
                "avg_per_hour": 0.0, "peak_per_hour": 0.0, "peak_interval_count": 0,
                "basis": "no_data", "observed_duration_sec": 0.0}
    interval = max(1.0, min(float(interval_sec), duration))
    edges = []
    start = 0.0
    while start < duration - 1e-9:
        end = min(duration, start + interval)
        edges.append((start, end))
        start = end
    if len(edges) > 1 and (edges[-1][1] - edges[-1][0]) < 0.5 * interval:
        tail = edges.pop()
        edges[-1] = (edges[-1][0], tail[1])
    intervals = []
    for i, (a, b) in enumerate(edges):
        last = i == len(edges) - 1
        cnt = sum(1 for t in event_times if (a <= t < b) or (last and t == b))
        length = b - a
        intervals.append({
            "start_sec": round(a, 2), "end_sec": round(b, 2), "count": cnt,
            "rate_per_hour": round(cnt * 3600.0 / length, 1),
            "length_sec": round(length, 2),
        })
    total = len(event_times)
    avg = total * 3600.0 / duration
    peak_iv = max(intervals, key=lambda iv: iv["rate_per_hour"])
    return {
        "interval_sec": round(interval, 2),
        "intervals": intervals,
        "total": total,
        "avg_per_hour": round(avg, 1),
        "peak_per_hour": round(peak_iv["rate_per_hour"], 1),
        "peak_interval_count": peak_iv["count"],
        "basis": "observed_hourly" if duration >= 3600 else "normalized_hourly_rate",
        "observed_duration_sec": round(duration, 2),
    }


# ---------------------------------------------------------------------------
# Speeds
# ---------------------------------------------------------------------------
def speed_statistics(speeds_kmh: List[float], limit_kmh: float) -> Dict[str, Any]:
    n = len(speeds_kmh)
    buckets = {"< 20 km/h": 0, "20-30 km/h": 0, "30-40 km/h": 0, "40-50 km/h": 0, "> 50 km/h": 0}
    for s in speeds_kmh:
        if s < 20: buckets["< 20 km/h"] += 1
        elif s <= 30: buckets["20-30 km/h"] += 1
        elif s <= 40: buckets["30-40 km/h"] += 1
        elif s <= 50: buckets["40-50 km/h"] += 1
        else: buckets["> 50 km/h"] += 1
    if n == 0:
        return {"avg_speed_kmh": 0.0, "max_speed_kmh": 0.0, "p85_speed_kmh": 0.0, "speed_limit_kmh": limit_kmh,
                "speed_compliance_rate": None, "speed_distribution": buckets, "speed_violations_count": 0,
                "speed_sample_size": 0}
    arr = np.array(speeds_kmh, dtype=float)
    viol = int((arr > limit_kmh).sum())
    return {
        "avg_speed_kmh": round(float(arr.mean()), 1),
        "max_speed_kmh": round(float(arr.max()), 1),
        "p85_speed_kmh": round(float(np.percentile(arr, 85)), 1),
        "speed_limit_kmh": limit_kmh,
        "speed_compliance_rate": round((n - viol) / n * 100, 1),
        "speed_distribution": buckets,
        "speed_violations_count": viol,
        "speed_sample_size": n,
    }


# ---------------------------------------------------------------------------
# Safety indices
# ---------------------------------------------------------------------------
def _ratio(peak: float, avg: float) -> float:
    return float(peak) / float(avg) if avg and avg > 0 else 0.0


def calculate_safety_indices(
    spd_avg: float, spd_max: float, speed_limit: float,
    tv_avg: float, tv_peak: float, pv_avg: float, pv_peak: float,
    ttc_min: Optional[float], wt_ped: float,
    ttc_n: float = None, wt_n: float = None,
) -> Dict[str, Any]:
    ttc_n = settings.PSI_TTC_N if ttc_n is None else ttc_n
    wt_n = settings.PSI_WT_N if wt_n is None else wt_n
    w = PSI_WEIGHTS
    spd_avg = max(0.0, float(spd_avg or 0))
    spd_max = max(spd_avg, float(spd_max or 0))
    limit = float(speed_limit) if speed_limit and speed_limit > 0 else settings.DEFAULT_SPEED_LIMIT_KMH
    tv_avg, tv_peak = max(0.0, float(tv_avg or 0)), max(0.0, float(tv_peak or 0))
    pv_avg, pv_peak = max(0.0, float(pv_avg or 0)), max(0.0, float(pv_peak or 0))
    wt_ped = max(0.0, float(wt_ped or 0))
    ttc = max(TTC_FLOOR_SEC, float(ttc_min)) if ttc_min is not None else None

    vsn = _ratio(spd_max, spd_avg)
    tvn = _ratio(tv_peak, tv_avg)
    pvn = _ratio(pv_peak, pv_avg)
    raw_psi = 100 * (w["ttc"] * ttc_n + w["vs"] * vsn + w["tv"] * tvn + w["pv"] * pvn + w["wt"] * wt_n)
    psi = round(min(100.0, max(0.0, raw_psi)), 1)
    sri = round(spd_avg / limit, 3)
    cri = round(spd_avg * tv_avg / ttc, 1) if ttc else 0.0
    pri = round(pv_avg * wt_ped / ttc, 1) if ttc else 0.0
    pei = round(pv_avg * tv_avg, 1)

    if psi > 80:
        psi_band, psi_rec = "Critical concern", "Detailed site assessment and applicable IRC warrant checks; stronger measures only where justified."
    elif psi > 60:
        psi_band, psi_rec = "High concern", "Prioritise pedestrian safety assessment; investigate speed, conflicts, refuge or controlled crossing options where justified."
    elif psi > 30:
        psi_band, psi_rec = "Moderate concern", "Inspect crossing location, markings, signs, visibility, vehicle speeds and waiting conditions."
    else:
        psi_band, psi_rec = "Low concern", "Routine monitoring; maintain pedestrian facilities, signs, markings and unobstructed routes."

    if sri < 0.99:
        sri_condition, sri_meaning, sri_rec = "SRI < 1", "Speed in numerator is below the applicable limit.", "Maintain signs/markings; monitor speed distribution and visibility."
    elif sri <= 1.01:
        sri_condition, sri_meaning, sri_rec = "SRI = 1", "Speed in numerator equals the applicable limit.", "Check full speed distribution and intersection conditions."
    else:
        sri_condition, sri_meaning, sri_rec = "SRI > 1", "Speed in numerator exceeds the applicable limit.", "Investigate speeding, sight distance and suitable speed management; assess traffic calming only if appropriate."

    def band(val, thr, hi_rec, lo_rec):
        hi = val >= thr
        return ("High / critical concern" if hi else "Lower / moderate concern"), (hi_rec if hi else lo_rec)

    cri_concern, cri_rec = band(cri, CRI_THRESHOLD,
        "Prioritise conflict assessment; investigate speed, turning movements and crossing control; major treatments require site review.",
        "Maintain traffic controls; review conflict points, turning movements and TTC observations.")
    pri_concern, pri_rec = band(pri, PRI_THRESHOLD,
        "Investigate unsafe crossing attempts, long waits, TTC and signal/crossing arrangements.",
        "Monitor waiting time, crossing opportunities and pedestrian waiting areas.")
    pei_concern, pei_rec = band(pei, PEI_THRESHOLD,
        "Assess crossing demand, width, refuge and control using peak-hour flows and applicable criteria.",
        "Maintain pedestrian routes; review crossing placement and demand.")

    notes = []
    if ttc is None:
        notes.append("No conflict observed below the TTC threshold: TTC_min is undefined, so CRI and PRI are 0.")
    if spd_avg == 0:
        notes.append("No valid vehicle speed observations: SRI, VSn and CRI use 0.")
    if pv_avg == 0:
        notes.append("No pedestrians observed: PV = 0, so PRI and PEI are 0.")

    return {
        "PSI": psi, "PSI_raw": round(raw_psi, 2), "SRI": sri, "CRI": cri, "PRI": pri, "PEI": pei,
        "psi_band": psi_band, "psi_recommendation": psi_rec,
        "sri_condition": sri_condition, "sri_meaning": sri_meaning, "sri_recommendation": sri_rec,
        "cri_concern": cri_concern, "cri_recommendation": cri_rec,
        "pri_concern": pri_concern, "pri_recommendation": pri_rec,
        "pei_concern": pei_concern, "pei_recommendation": pei_rec,
        "thresholds": {"CRI": CRI_THRESHOLD, "PRI": PRI_THRESHOLD, "PEI": PEI_THRESHOLD},
        "units": {"PSI": "score 0-100", "SRI": "ratio (v_avg / limit)", "CRI": "km/h x veh/h / s",
                  "PRI": "ped/h x s / s", "PEI": "ped/h x veh/h"},
        "notes": notes,
        "parameters": {
            "spd_avg": round(spd_avg, 2), "spd_max": round(spd_max, 2), "speed_limit": limit,
            "tv_avg": round(tv_avg, 1), "tv_peak": round(tv_peak, 1),
            "pv_avg": round(pv_avg, 1), "pv_peak": round(pv_peak, 1),
            "ttc": round(ttc, 2) if ttc else None, "wt_ped": round(wt_ped, 2),
            "VSn": round(vsn, 4), "TVn": round(tvn, 4), "PVn": round(pvn, 4),
            "TTCn": ttc_n, "WTn": wt_n, "weights": w,
        },
    }
