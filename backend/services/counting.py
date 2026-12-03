"""
Line-crossing counter for arbitrary (horizontal, vertical or slanted) counting lines.

Crossing rule
-------------
* The line is a finite segment P1-P2 with a thickness (in source-video pixels).
  The thickness defines a dead band of +/- thickness/2 around the line.
* For every track we remember the last *confirmed side* of the line, i.e. the
  side the anchor point was on while it was outside the dead band.
* A crossing is registered only when the anchor point is confirmed on the
  opposite side, AND the straight path between the two confirmed positions
  intersects the line *within the segment extent*.
* Each track is counted at most once (the first valid crossing). Objects that
  touch the line, sit inside the band, or wobble around it are never counted.
* Direction is reported relative to the line normal, which is oriented to point
  "down" for mostly-horizontal lines and "right" for mostly-vertical lines.
  inbound  = moved into the positive side (downwards / rightwards)
  outbound = moved into the negative side (upwards / leftwards)
"""
import math
from typing import Dict, Optional, Tuple

Point = Tuple[float, float]


class CountingLine:
    def __init__(self, p1: Point, p2: Point, thickness_px: float = 4.0, extent_tolerance: float = 0.02):
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 1e-6:
            raise ValueError("Counting line endpoints must be distinct.")
        self.p1 = (float(p1[0]), float(p1[1]))
        self.p2 = (float(p2[0]), float(p2[1]))
        self.thickness = max(1.0, float(thickness_px))
        self.half_band = self.thickness / 2.0
        self.extent_tolerance = extent_tolerance

        dx, dy = self.p2[0] - self.p1[0], self.p2[1] - self.p1[1]
        self.length = math.hypot(dx, dy)
        self.ux, self.uy = dx / self.length, dy / self.length  # unit direction
        nx, ny = -self.uy, self.ux                            # unit normal
        # Orient normal: down for horizontal-ish lines, right for vertical-ish lines
        if abs(ny) >= abs(nx):
            if ny < 0:
                nx, ny = -nx, -ny
        elif nx < 0:
            nx, ny = -nx, -ny
        self.nx, self.ny = nx, ny
        self.orientation = "horizontal" if abs(self.ny) >= abs(self.nx) else "vertical"

    # -- geometry helpers -------------------------------------------------
    def signed_distance(self, pt: Point) -> float:
        return (pt[0] - self.p1[0]) * self.nx + (pt[1] - self.p1[1]) * self.ny

    def side(self, pt: Point) -> int:
        d = self.signed_distance(pt)
        if d > self.half_band:
            return 1
        if d < -self.half_band:
            return -1
        return 0

    def _along(self, pt: Point) -> float:
        """Normalised projection of pt onto the segment (0 at P1, 1 at P2)."""
        return ((pt[0] - self.p1[0]) * self.ux + (pt[1] - self.p1[1]) * self.uy) / self.length

    def path_crosses_segment(self, a: Point, b: Point) -> bool:
        da, db = self.signed_distance(a), self.signed_distance(b)
        if da == db or (da > 0) == (db > 0):
            return False
        t = da / (da - db)
        cross = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        s = self._along(cross)
        return -self.extent_tolerance <= s <= 1.0 + self.extent_tolerance

    def direction_labels(self) -> Dict[str, str]:
        if self.orientation == "horizontal":
            return {"inbound": "top → bottom", "outbound": "bottom → top"}
        return {"inbound": "left → right", "outbound": "right → left"}

    def to_dict(self, frame_w: int, frame_h: int) -> Dict:
        return {
            "x1": round(self.p1[0] / max(1, frame_w), 4),
            "y1": round(self.p1[1] / max(1, frame_h), 4),
            "x2": round(self.p2[0] / max(1, frame_w), 4),
            "y2": round(self.p2[1] / max(1, frame_h), 4),
            "p1_px": [round(self.p1[0], 1), round(self.p1[1], 1)],
            "p2_px": [round(self.p2[0], 1), round(self.p2[1], 1)],
            "thickness_px": self.thickness,
            "orientation": self.orientation,
            "direction_labels": self.direction_labels(),
        }


class LineCrossingCounter:
    """Keeps per-track side state and emits at most one crossing per track."""

    def __init__(self, line: CountingLine):
        self.line = line
        self._last_side: Dict[int, int] = {}
        self._last_side_pt: Dict[int, Point] = {}
        self.crossed: Dict[int, Dict] = {}  # track_id -> {"t": sec, "direction": ...}

    def update(self, track_id: int, pt: Point, t_sec: float) -> Optional[Dict]:
        s = self.line.side(pt)
        if s == 0:
            return None  # inside dead band: never decides anything
        prev = self._last_side.get(track_id)
        prev_pt = self._last_side_pt.get(track_id)
        self._last_side[track_id] = s
        self._last_side_pt[track_id] = pt
        if prev is None or prev == s or track_id in self.crossed:
            return None
        if not self.line.path_crosses_segment(prev_pt, pt):
            return None  # crossed the infinite line outside the drawn segment
        event = {"t": float(t_sec), "direction": "inbound" if s > 0 else "outbound"}
        self.crossed[track_id] = event
        return event

    def forget(self, track_id: int):
        self._last_side.pop(track_id, None)
        self._last_side_pt.pop(track_id, None)


def build_line(
    frame_w: int,
    frame_h: int,
    x1: Optional[float] = None,
    y1: Optional[float] = None,
    x2: Optional[float] = None,
    y2: Optional[float] = None,
    line_ratio: Optional[float] = None,
    thickness_px: Optional[float] = None,
    default_ratio: float = 0.58,
) -> CountingLine:
    """
    Build a counting line from normalised endpoints (0-1). Falls back to a full-width
    horizontal line at `line_ratio` (legacy API) or `default_ratio`.
    """
    # default dead band: 2.5 % of the shorter frame side (12 px at 478p). Thinner bands let
    # objects whose box bottom hovers at the line (parked vehicles, motion along the line) flip sides.
    thickness = float(thickness_px) if thickness_px and thickness_px > 0 else max(6.0, round(min(frame_w, frame_h) * 0.025))
    coords = [x1, y1, x2, y2]
    if all(c is not None for c in coords):
        cx = [min(1.0, max(0.0, float(c))) for c in coords]
        p1 = (cx[0] * frame_w, cx[1] * frame_h)
        p2 = (cx[2] * frame_w, cx[3] * frame_h)
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) >= 5:
            return CountingLine(p1, p2, thickness)
    ratio = line_ratio if (line_ratio is not None and 0.02 <= line_ratio <= 0.98) else default_ratio
    y = ratio * frame_h
    return CountingLine((0.0, y), (float(frame_w), y), thickness)
