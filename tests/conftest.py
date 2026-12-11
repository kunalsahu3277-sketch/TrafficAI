"""Shared pytest setup.

The backend imports torch and ultralytics at module import time and loads a real
YOLO checkpoint. Neither is needed to test the analytics and HTTP layers, so we
install lightweight stub modules into `sys.modules` *before* anything from
`backend` is imported, and point storage at a temporary directory.
"""
import os
import sys
import tempfile
import types
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="trafficai-tests-"))
_WEIGHTS = _TMP / "fake_best.pt"
_WEIGHTS.write_bytes(b"not a real checkpoint")

os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["JOBS_DIR"] = str(_TMP / "storage" / "jobs")
os.environ["MODEL_PATH"] = str(_WEIGHTS)
os.environ["WEBSITE_DIR"] = str(_TMP / "website")

from fakes import FakeYOLO  # noqa: E402

if "torch" not in sys.modules:
    torch_stub = types.ModuleType("torch")
    torch_stub.cuda = types.SimpleNamespace(is_available=lambda: False)
    sys.modules["torch"] = torch_stub

ultralytics_stub = types.ModuleType("ultralytics")
ultralytics_stub.YOLO = FakeYOLO
sys.modules["ultralytics"] = ultralytics_stub

import pytest  # noqa: E402


@pytest.fixture
def fake_model(monkeypatch):
    """Install a fresh FakeYOLO as the registry's primary model and return it."""
    from backend.services.model_registry import registry

    model = FakeYOLO(str(_WEIGHTS))
    entry = dict(registry._models.get("yolov8_primary", {}))
    entry.update(instance=model, loaded=True, classes=list(model.names.values()))
    monkeypatch.setitem(registry._models, "yolov8_primary", entry)
    return model


@pytest.fixture
def client(fake_model):
    from fastapi.testclient import TestClient
    from backend.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def jobs_dir():
    from backend.config import settings

    return Path(settings.JOBS_DIR)


def write_test_video(path, w=320, h=240, fps=10.0, n=30):
    """Write a tiny mp4 with a white box moving down 8 px per frame."""
    import cv2
    import numpy as np

    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    assert writer.isOpened(), "OpenCV could not open an mp4v writer"
    for i in range(n):
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        cv2.rectangle(frame, (100, 8 * i), (140, 8 * i + 20), (255, 255, 255), -1)
        writer.write(frame)
    writer.release()
    return path


@pytest.fixture
def tiny_video_bytes(tmp_path):
    return write_test_video(tmp_path / "tiny.mp4").read_bytes()
