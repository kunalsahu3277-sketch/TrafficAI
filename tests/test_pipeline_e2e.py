"""Runs the real video pipeline end to end on a tiny synthetic clip, with a fake detector."""
import json

import cv2
import numpy as np
import pytest

from backend.services.traffic_pipeline import TrafficPipeline


@pytest.fixture
def synthetic_video(jobs_dir):
    job_dir = jobs_dir / "job_e2e_synth"
    job_dir.mkdir(parents=True, exist_ok=True)
    path = job_dir / "input.mp4"
    w, h, fps, n = 320, 240, 10.0, 30
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    assert writer.isOpened(), "OpenCV could not open an mp4v writer"
    for i in range(n):
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        cv2.rectangle(frame, (100, 8 * i), (140, 8 * i + 20), (255, 255, 255), -1)
        writer.write(frame)
    writer.release()
    return path


def test_pipeline_produces_results(synthetic_video, fake_model):
    # One car moving straight down 8 px per frame; it crosses the default line.
    def detector(call_idx, image):
        h = image.shape[0]
        y = min(h - 30, 8 * call_idx)
        return [(100, y, 140, y + 20, 0.9, 1)]

    fake_model.detector = detector
    p = TrafficPipeline()
    job_id = "job_e2e_synth"
    p.register_job(job_id, "synthetic.mp4")
    p._run_job_sync(job_id, synthetic_video, conf=0.25, iou=0.45, line_ratio=0.5, ttc_threshold=2.0)

    job = p.get_job_status(job_id)
    assert job["status"] == "completed", job.get("error_message")
    assert job["progress"] == 100.0

    res = p.get_job_results(job_id)
    assert res["video_metadata"]["width"] == 320
    assert res["calibration"] == {"line_ratio": 0.5, "line_y": 120, "ttc_threshold": 2.0}
    assert res["counts"]["total_vehicles"] == 1
    assert res["counts"]["class_counts"] == {"Car": 1}
    assert res["speed_analytics"]["avg_speed_kmh"] > 0
    assert len(res["conflict_analytics"]["heatmap_5x5"]) == 25
    assert {"PSI", "SRI", "CRI", "PRI", "PEI"} <= res["safety_indices"].keys()
    assert res["annotated_video_url"] == f"/api/jobs/{job_id}/video"

    out_dir = synthetic_video.parent
    assert (out_dir / "annotated.mp4").stat().st_size > 0
    assert json.loads((out_dir / "results.json").read_text())["job_id"] == job_id


def test_pipeline_marks_job_failed_without_model(synthetic_video, monkeypatch):
    from backend.services.model_registry import registry

    monkeypatch.setattr(registry, "get_model", lambda *a, **k: None)
    p = TrafficPipeline()
    p.register_job("job_e2e_fail", "x.mp4")
    p._run_job_sync("job_e2e_fail", synthetic_video, conf=0.25, iou=0.45)
    job = p.jobs["job_e2e_fail"]
    assert job["status"] == "failed"
    assert "could not be loaded" in job["error_message"]
