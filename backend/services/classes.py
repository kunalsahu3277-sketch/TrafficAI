"""
Canonical road-user class vocabulary shared by image inference, video tracking,
analytics, the dashboard and exports.

The YOLO weights decide which classes can actually be detected. `model/best.pt`
ships with {0: 'Bike', 1: 'Car', 2: 'Person', 3: 'Truck'}; it has NO 'Auto'
(auto-rickshaw) or 'Bus' class. Those categories are kept in the vocabulary so
that the UI can show them as "not supported by the loaded model" instead of
silently folding them into another class or inventing counts.

Raw model class IDs are never changed here; only the display name is mapped.
"""
from typing import Dict, Iterable, List

PEDESTRIAN = "Pedestrian"

# Display order used everywhere (dashboard, charts, exports)
VEHICLE_CLASSES: List[str] = ["Car", "Bike", "Auto", "Bus", "Truck"]
ALL_CLASSES: List[str] = VEHICLE_CLASSES + [PEDESTRIAN]

CLASS_COLORS: Dict[str, str] = {
    "Car": "#3b82f6",
    "Bike": "#06b6d4",
    "Auto": "#eab308",
    "Bus": "#f59e0b",
    "Truck": "#8b5cf6",
    "Pedestrian": "#10b981",
}

# raw (lower-case) model label -> canonical display label
_ALIASES: Dict[str, str] = {
    "car": "Car",
    "cars": "Car",
    "bike": "Bike",
    "bikes": "Bike",
    "2w": "Bike",
    "two-wheeler": "Bike",
    "two_wheeler": "Bike",
    "motorbike": "Bike",
    "motorcycle": "Bike",
    "scooter": "Bike",
    "auto": "Auto",
    "autos": "Auto",
    "auto-rickshaw": "Auto",
    "autorickshaw": "Auto",
    "auto_rickshaw": "Auto",
    "rickshaw": "Auto",
    "bus": "Bus",
    "buses": "Bus",
    "truck": "Truck",
    "trucks": "Truck",
    "heavy truck": "Truck",
    "person": "Pedestrian",
    "pedestrian": "Pedestrian",
    "pedestrians": "Pedestrian",
}


def canonical_name(raw: str) -> str:
    """Map a raw model label to the canonical display label (unknown labels pass through)."""
    if raw is None:
        return "Unknown"
    key = str(raw).strip().lower()
    return _ALIASES.get(key, str(raw).strip())


def is_pedestrian(name: str) -> bool:
    return canonical_name(name) == PEDESTRIAN


def supported_classes(model_names: Iterable[str]) -> Dict[str, bool]:
    """Which canonical classes the loaded weights can actually produce."""
    produced = {canonical_name(n) for n in model_names}
    return {c: (c in produced) for c in ALL_CLASSES}


def vehicle_composition(class_counts: Dict[str, int], model_names: Iterable[str]) -> List[Dict]:
    """
    Vehicle classification distribution (pedestrians excluded).
    Every canonical vehicle class is listed; classes the model cannot detect are
    flagged `supported: False` with count None, so they are never shown as 0 % of
    real traffic by accident.
    """
    support = supported_classes(model_names)
    counts = {canonical_name(k): 0 for k in class_counts}
    for k, v in class_counts.items():
        counts[canonical_name(k)] = counts.get(canonical_name(k), 0) + int(v)
    total = sum(v for k, v in counts.items() if k in VEHICLE_CLASSES)

    out = []
    for c in VEHICLE_CLASSES:
        if not support.get(c, False):
            out.append({"name": c, "color": CLASS_COLORS[c], "count": None, "percent": None, "supported": False})
            continue
        cnt = counts.get(c, 0)
        pct = round(cnt / total * 100, 1) if total > 0 else 0.0
        out.append({"name": c, "color": CLASS_COLORS[c], "count": cnt, "percent": pct, "supported": True})
    return out
