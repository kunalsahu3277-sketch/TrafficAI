"""Runs the real video pipeline end to end on a tiny synthetic clip, with a fake detector."""
import json

import pytest

from backend.services.traffic_pipeline import JobOptions, TrafficPipeline
from conftest import write_test_video


@pytest.fixture
def synthetic_video(jobs_dir):
    job_dir = jobs_dir / "job_e2e_synth"
    job_dir.mkdir(parents=True, exist_ok=True)
    return write_test_video(job_dir / "input.mp4")


def _moving_car(call_idx, image):
    """Report the white box drawn in the frame as a Car (it moves straight down)."""
    import numpy as np

    ys, xs = np.nonzero(image[..., 0] > 128)
    if len(ys) == 0:
        return []
    return [(xs.min(), ys.min(), xs.max(), ys.max(), 0.9, 1)]


def run(p, job_id, video, **opts):
    p.register_job(job_id, video.name)
    p._run_job_safe(job_id, video, JobOptions(opts))
    return p.jobs[job_id]


def test_pipeline_produces_results(synthetic_video, fake_model):
    fake_model.detector = _moving_car
    p = TrafficPipeline()
    job = run(p, "job_e2e_synth", synthetic_video, conf=0.25, iou=0.45,
              line_x1=0, line_y1=0.5, line_x2=1, line_y2=0.5, line_orientation="horizontal",
              ttc_threshold=2.0)
    assert job["status"] == "completed", job.get("error_message")
    assert job["progress"] == 100.0

    res = p.get_job_results("job_e2e_synth")
    assert res["video_metadata"]["width"] == 320
    assert res["counts"]["total_vehicles"] == 1
    assert res["counts"]["total_pedestrians"] == 0
    # Hourly flow rate = (number of vehicles / video duration in s) x 3600, not pedestrians.
    dur = res["video_metadata"]["processed_duration_sec"]
    params = res["safety_indices"]["parameters"]
    assert params["tv_avg"] == pytest.approx(res["counts"]["total_vehicles"] / dur * 3600, abs=0.1)
    assert params["tv_avg"] > 0
    assert params["pv_avg"] == 0
    assert len(res["conflict_analytics"]["heatmap_5x5"]) == 25
    assert {"PSI", "SRI", "CRI", "PRI", "PEI"} <= res["safety_indices"].keys()
    assert res["annotated_video_url"] == "/api/jobs/job_e2e_synth/video"

    out_dir = synthetic_video.parent
    assert (out_dir / "annotated.mp4").stat().st_size > 0
    assert json.loads((out_dir / "results.json").read_text())["job_id"] == "job_e2e_synth"


def test_auto_calibration_updates_job_progress(synthetic_video, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "FRAME_YIELD_SEC", 0)
    p = TrafficPipeline()
    job = {"progress": 0.0}
    observed_progress = []

    def infer(_frame):
        observed_progress.append(job["progress"])
        return [], {}

    p._auto_calibrate(synthetic_video, 30, infer, 320, 240, samples=3, job=job)

    assert observed_progress == [3.3, 6.7, 10.0]
    assert job["calibration_progress"] == 100.0


def test_vertical_line_does_not_count_car_moving_parallel(synthetic_video, fake_model):
    # The car moves straight down at x=120, so a vertical line at x=0.62*320=198 is never crossed.
    fake_model.detector = _moving_car
    p = TrafficPipeline()
    job = run(p, "job_e2e_vertical", synthetic_video,
              line_x1=0.62, line_y1=0, line_x2=0.62, line_y2=1, line_orientation="vertical")
    assert job["status"] == "completed", job.get("error_message")
    assert p.get_job_results("job_e2e_vertical")["counts"]["total_vehicles"] == 0


def test_pipeline_marks_job_failed_without_model(synthetic_video, monkeypatch):
    from backend.services.model_registry import registry

    monkeypatch.setattr(registry, "get_model", lambda *a, **k: None)
    p = TrafficPipeline()
    job = run(p, "job_e2e_fail", synthetic_video, conf=0.25, iou=0.45)
    assert job["status"] == "failed"
    assert "could not be loaded" in job["error_message"]


def test_long_videos_are_capped_to_max_analysis_seconds(synthetic_video, fake_model, monkeypatch):
    from backend.config import settings

    # The 30-frame test clip runs at 10 fps (3 s); cap analysis at 1 s.
    monkeypatch.setattr(settings, "MAX_ANALYSIS_SECONDS", 1.0)
    fake_model.detector = _moving_car
    p = TrafficPipeline()
    job = run(p, "job_e2e_capped", synthetic_video, pixel_to_meter=0.05)
    assert job["status"] == "completed", job.get("error_message")
    assert job["total_frames"] == 10 and job["current_frame"] == 10
    notes = p.get_job_results("job_e2e_capped")["data_quality"]
    assert any("first 1s" in n for n in notes)


def test_only_one_video_is_processed_at_a_time_by_default():
    from backend.config import settings

    assert settings.MAX_CONCURRENT_JOBS == 1
    assert TrafficPipeline().executor._max_workers == 1
