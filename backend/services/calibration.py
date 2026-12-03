"""
Pixel -> ground-plane (metres) projection used for speeds, distances and TTC.

Two models:

ConstantScale (pixel_to_meter)
    X = x * s, Y = y * s. Correct only for overhead / top-down views or when the
    user measured s for the area of interest. Used when the user supplies a scale,
    or as the uncalibrated fallback (flagged in the results).

FlatGroundPerspective (self-calibrated, pinhole camera over a flat road)
    For a camera at height Hc with horizon row y_h and focal length f (px), a ground
    point at image row y lies at depth  Z = f * Hc / (y - y_h)  and lateral offset
    X = (x - cx) * Hc / (y - y_h).
    Calibration: an object of real width Wr at depth Z appears w = f*Wr/Z pixels
    wide, so  w = (Wr / Hc) * (y_bottom - y_h)  -- linear in the bottom row.
    Fitting that line over many Car detections (Wr = 1.75 m, typical passenger
    car) gives the horizon y_h (intercept) and Hc = Wr / slope. The focal length
    is taken from an assumed horizontal field of view (default 65 deg, typical of
    phone/CCTV cameras): f = (W/2) / tan(HFOV/2). Only depth (Z) depends on f.
    Points farther than max_range_m (default 30 m) are treated as far field and
    excluded from speed / conflict analysis: depth error per pixel of box jitter is
    Z^2 / (f*Hc), e.g. ~0.5 m/px at 25 m for a 1.8 m high camera.
"""
import math
from typing import Dict, List, Optional, Tuple

import numpy as np

CAR_WIDTH_M = 1.75


class ConstantScale:
    mode = "constant_scale"

    def __init__(self, pixel_to_meter: float, calibrated: bool):
        self.s = float(pixel_to_meter)
        self.calibrated = calibrated

    def project(self, x: float, y: float) -> Optional[Tuple[float, float]]:
        return x * self.s, y * self.s

    def lateral_scale(self, y: float) -> float:
        return self.s

    def describe(self) -> Dict:
        return {"mode": self.mode, "pixel_to_meter": self.s, "user_calibrated": self.calibrated}


class FlatGroundPerspective:
    mode = "flat_ground_perspective"

    def __init__(self, frame_w: int, frame_h: int, horizon_y: float, camera_height_m: float,
                 hfov_deg: float = 65.0, fit_r2: float = 0.0, samples: int = 0, min_rows_frac: float = 0.06,
                 max_range_m: float = 30.0):
        self.w, self.h = frame_w, frame_h
        self.cx = frame_w / 2.0
        self.yh = float(horizon_y)
        self.hc = float(camera_height_m)
        self.hfov = hfov_deg
        self.f = (frame_w / 2.0) / math.tan(math.radians(hfov_deg) / 2.0)
        # far-field cut: depth error per pixel grows with Z^2/(f*Hc), so only points
        # within max_range_m (and >= min_rows_frac*H below the horizon) are used
        self.min_dy = max(4.0, min_rows_frac * frame_h, self.f * self.hc / max_range_m)
        self.r2 = fit_r2
        self.samples = samples
        self.calibrated = False  # auto-estimated, not user-measured

    def project(self, x: float, y: float) -> Optional[Tuple[float, float]]:
        dy = y - self.yh
        if dy < self.min_dy:
            return None  # far field / above horizon
        return (x - self.cx) * self.hc / dy, self.f * self.hc / dy

    def lateral_scale(self, y: float) -> float:
        dy = max(self.min_dy, y - self.yh)
        return self.hc / dy

    def max_range_m(self) -> float:
        return self.f * self.hc / self.min_dy

    def describe(self) -> Dict:
        return {
            "mode": self.mode, "horizon_y_px": round(self.yh, 1), "camera_height_m": round(self.hc, 2),
            "assumed_hfov_deg": self.hfov, "focal_px": round(self.f, 1), "fit_r2": round(self.r2, 3),
            "fit_samples": self.samples, "reference_width_m": CAR_WIDTH_M,
            "max_range_m": round(self.max_range_m(), 1), "user_calibrated": False,
        }


def fit_perspective(car_boxes: List[List[float]], frame_w: int, frame_h: int,
                    hfov_deg: float = 65.0, max_range_m: float = 30.0) -> Tuple[Optional[FlatGroundPerspective], Dict]:
    """
    Fit w = k*(y_bottom - y_h) on non-truncated Car boxes with a trimmed least-squares
    (drop the worst 20 % residuals once). Returns (model or None, diagnostics).
    """
    diag = {"samples": 0, "accepted": False}
    pts = [(b[3], b[2] - b[0]) for b in car_boxes
           if b[0] > 3 and b[2] < frame_w - 3 and b[3] < frame_h - 3 and (b[2] - b[0]) > 8]
    diag["samples"] = len(pts)
    if len(pts) < 20:
        diag["reason"] = "fewer than 20 fully visible car detections"
        return None, diag
    a = np.array(pts, dtype=float)

    def fit(arr):
        A = np.vstack([arr[:, 0], np.ones(len(arr))]).T
        k, c = np.linalg.lstsq(A, arr[:, 1], rcond=None)[0]
        res = arr[:, 1] - A @ [k, c]
        ss = ((arr[:, 1] - arr[:, 1].mean()) ** 2).sum()
        return k, c, res, (1 - (res ** 2).sum() / ss) if ss > 0 else 0.0

    k, c, res, r2 = fit(a)
    keep = np.abs(res) <= np.percentile(np.abs(res), 80)
    if keep.sum() >= 15:
        k, c, res, r2 = fit(a[keep])
    diag.update({"slope": round(float(k), 4), "r2": round(float(r2), 3)})
    if k <= 0.05:
        diag["reason"] = "car width does not grow towards the camera (no usable perspective)"
        return None, diag
    yh = -c / k
    hc = CAR_WIDTH_M / k
    diag.update({"horizon_y": round(float(yh), 1), "camera_height_m": round(float(hc), 2)})
    if r2 < 0.5:
        diag["reason"] = "poor fit (R^2 < 0.5)"
        return None, diag
    if not (-0.5 * frame_h <= yh <= 0.8 * frame_h) or yh >= np.percentile(a[:, 0], 10):
        diag["reason"] = "implausible horizon position"
        return None, diag
    if not (0.5 <= hc <= 30.0):
        diag["reason"] = "implausible camera height"
        return None, diag
    diag["accepted"] = True
    return FlatGroundPerspective(frame_w, frame_h, yh, hc, hfov_deg, float(r2), len(pts), max_range_m=max_range_m), diag


def as_projector(p):
    """Accept a projector or a bare metres-per-pixel float (used by unit tests)."""
    if hasattr(p, "project"):
        return p
    return ConstantScale(float(p), calibrated=True)
