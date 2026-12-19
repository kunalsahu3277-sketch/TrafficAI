"""
Shared detection post-processing for image and video inference so both paths
use identical class mapping and duplicate handling.

1. Raw YOLO class names are mapped to canonical labels (see classes.py).
2. Cross-class duplicates among vehicle classes (e.g. the same auto-rickshaw
   detected as both 'Car' and 'Truck') are merged: IoU >= 0.70 keeps the higher
   confidence box. Standard YOLO NMS is per-class, so it does not remove these.
3. Riders: a 'Pedestrian' whose feet end on a two-wheeler (see _is_rider) is a
   rider, not a pedestrian, and is dropped. Without this, every two-wheeler
   rider inflates the pedestrian count and creates fake vehicle-pedestrian conflicts.
"""
from typing import Any, Dict, List, Tuple
import numpy as np

from backend.services.classes import canonical_name, PEDESTRIAN, VEHICLE_CLASSES

VEHICLE_DUP_IOU = 0.70
RIDER_IOA = 0.20


def _iou(a, b) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _ioa(a, b) -> float:
    """Intersection over area of a."""
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area = (a[2] - a[0]) * (a[3] - a[1])
    return inter / area if area > 0 else 0.0


def _is_rider(pb, mounts) -> bool:
    pcx = (pb[0] + pb[2]) / 2
    for mb in mounts:
        mh = mb[3] - mb[1]
        if not (mb[0] <= pcx <= mb[2]):
            continue
        if _ioa(pb, mb) < RIDER_IOA:
            continue
        if mb[1] + 0.15 * mh <= pb[3] <= mb[3] - 0.04 * mh:
            return True
    return False


def extract_detections(result: Any, scale_x: float = 1.0, scale_y: float = 1.0) -> List[Dict]:
    """Convert one ultralytics Result into plain dicts in source-image pixels."""
    if result is None or result.boxes is None or len(result.boxes) == 0:
        return []
    boxes = result.boxes.xyxy.cpu().numpy().astype(np.float64).copy()
    confs = result.boxes.conf.cpu().numpy()
    clss = result.boxes.cls.cpu().numpy().astype(int)
    if scale_x != 1.0 or scale_y != 1.0:
        boxes[:, [0, 2]] *= scale_x
        boxes[:, [1, 3]] *= scale_y
    names = result.names
    out = []
    for b, c, k in zip(boxes, confs, clss):
        raw = names.get(int(k), f"Class_{int(k)}") if isinstance(names, dict) else str(k)
        out.append({
            "bbox": [float(b[0]), float(b[1]), float(b[2]), float(b[3])],
            "confidence": float(c),
            "class_name": canonical_name(raw),
            "raw_class": raw,
            "class_id": int(k),
        })
    return out


def postprocess(dets: List[Dict]) -> Tuple[List[Dict], Dict[str, int]]:
    stats = {"vehicle_duplicates_merged": 0, "riders_suppressed": 0}
    if not dets:
        return dets, stats
    dets = [
        {**d, "class_name": canonical_name(d.get("class_name"))}
        for d in dets
    ]

    # 1. cross-class vehicle duplicate merge
    order = sorted(range(len(dets)), key=lambda i: -dets[i]["confidence"])
    keep = []
    for i in order:
        d = dets[i]
        if d["class_name"] in VEHICLE_CLASSES:
            dup = any(
                dets[j]["class_name"] in VEHICLE_CLASSES and _iou(d["bbox"], dets[j]["bbox"]) >= VEHICLE_DUP_IOU
                for j in keep
            )
            if dup:
                stats["vehicle_duplicates_merged"] += 1
                continue
        keep.append(i)
    dets = [dets[i] for i in keep]

    # 2. rider suppression. Candidate "mounts": every Bike box, plus any vehicle box with a
    #    two-wheeler silhouette (taller than wide) because this model sometimes labels
    #    loaded scooters as Truck. A Pedestrian is a rider when its horizontal centre lies
    #    inside the mount, it overlaps the mount (IoA >= 0.2) and its feet (box bottom) end
    #    ABOVE the mount's bottom edge, i.e. on the vehicle, not on the road.
    mounts = [d["bbox"] for d in dets
              if d["class_name"] == "Bike"
              or (d["class_name"] in VEHICLE_CLASSES and (d["bbox"][2] - d["bbox"][0]) < 0.9 * (d["bbox"][3] - d["bbox"][1]))]
    out = []
    for d in dets:
        if d["class_name"] == PEDESTRIAN and mounts and _is_rider(d["bbox"], mounts):
            stats["riders_suppressed"] += 1
            continue
        out.append(d)
    return out, stats
