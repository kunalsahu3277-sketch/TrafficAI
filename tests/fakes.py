"""Test doubles that mimic the small slice of the Ultralytics API the backend uses."""
from typing import Callable, Dict, List, Optional, Sequence

import numpy as np

DEFAULT_NAMES: Dict[int, str] = {0: "Bike", 1: "Car", 2: "Person", 3: "Truck"}


class _Tensor:
    """Stands in for a torch tensor: supports `.cpu().numpy()`."""

    def __init__(self, data):
        self._data = np.asarray(data, dtype=np.float32)

    def cpu(self):
        return self

    def numpy(self):
        return self._data.copy()


class FakeBoxes:
    def __init__(self, detections: Sequence[Sequence[float]], with_ids: bool = False):
        # Each detection: (x1, y1, x2, y2, conf, cls[, track_id])
        rows = [list(d) for d in detections]
        self.xyxy = _Tensor([r[:4] for r in rows] or np.zeros((0, 4)))
        self.conf = _Tensor([r[4] for r in rows])
        self.cls = _Tensor([r[5] for r in rows])
        self.id = _Tensor([r[6] for r in rows]) if with_ids else None
        self._n = len(rows)

    def __len__(self):
        return self._n


class FakeResult:
    def __init__(self, detections, names=None, with_ids=False):
        self.boxes = FakeBoxes(detections, with_ids=with_ids)
        self.names = names or DEFAULT_NAMES


def make_results(detections, names=None, with_ids=False) -> List[FakeResult]:
    return [FakeResult(detections, names=names, with_ids=with_ids)]


class FakeYOLO:
    """Deterministic replacement for `ultralytics.YOLO`.

    `detector(call_index, image)` returns the detection rows for each predict call.
    By default every call returns one Car and one Person.
    """

    def __init__(self, weights: str = "fake.pt", detector: Optional[Callable] = None):
        self.weights = weights
        self.names = dict(DEFAULT_NAMES)
        self.calls = 0
        self.detector = detector or (
            lambda i, img: [(10, 20, 110, 220, 0.91, 1), (300, 40, 340, 140, 0.55, 2)]
        )

    def predict(self, image, conf=0.25, iou=0.45, verbose=False, **kwargs):
        dets = self.detector(self.calls, image)
        self.calls += 1
        return make_results(dets, names=self.names)
