import io
import json

import pytest
from PIL import Image

from backend.services.traffic_pipeline import pipeline


def _png_bytes(size=(64, 48)):
    buf = io.BytesIO()
    Image.new("RGB", size, (128, 128, 128)).save(buf, format="PNG")
    return buf.getvalue()


def test_health_reports_loaded_model(client):
    body = client.get("/health").json()
    assert body["status"] == "online"
    assert body["device"] == "cpu"
    assert body["models_loaded"] == ["Traffic AI YOLOv8"]
    assert body["classes"] == ["Bike", "Car", "Pedestrian", "Auto"]


def test_models_endpoint(client):
    models = client.get("/api/models").json()
    assert len(models) == 1
    assert models[0]["is_loaded"] is True
    assert models[0]["architecture"] == "YOLOv8"


class TestPredict:
    def test_counts_vehicles_and_pedestrians(self, client, fake_model):
        r = client.post("/predict?conf=0.1", files={"file": ("x.png", _png_bytes(), "image/png")})
        assert r.status_code == 200
        body = r.json()
        assert body["total_detections"] == 2
        assert body["vehicle_count"] == 1
        assert body["pedestrian_count"] == 1
        assert body["class_counts"] == {"Car": 1, "Pedestrian": 1}
        assert body["detections"][0]["bbox"] == [10.0, 20.0, 110.0, 220.0]
        assert body["detections"][0]["confidence"] == 0.91
        assert fake_model.calls == 1

    def test_rejects_non_image(self, client):
        r = client.post("/predict", files={"file": ("x.png", b"not an image", "image/png")})
        assert r.status_code == 400

    def test_503_when_model_missing(self, client, monkeypatch):
        from backend.services.model_registry import registry

        monkeypatch.setattr(registry, "get_model", lambda *a, **k: None)
        r = client.post("/predict", files={"file": ("x.png", _png_bytes(), "image/png")})
        assert r.status_code == 503


class TestVideoUpload:
    def test_accepts_video_and_dispatches_job(self, client, monkeypatch, jobs_dir, tiny_video_bytes):
        calls = []
        monkeypatch.setattr(pipeline, "submit_job", lambda *a, **k: calls.append((a, k)))
        r = client.post(
            "/api/video/analyze",
            files={"file": ("clip.mp4", tiny_video_bytes, "video/mp4")},
            data={"conf": "0.4", "line_ratio": "0.6", "ttc_threshold": "2.0"},
        )
        assert r.status_code == 200
        body = r.json()
        job_id = body["job_id"]
        assert body["status"] == "queued"
        assert body["poll_url"] == f"/api/jobs/{job_id}"
        assert (jobs_dir / job_id / "input.mp4").stat().st_size == len(tiny_video_bytes)

        (args, kwargs), = calls
        assert args[0] == job_id
        assert {k: kwargs[k] for k in ("conf", "iou", "line_ratio", "ttc_threshold")} == {
            "conf": 0.4, "iou": 0.45, "line_ratio": 0.6, "ttc_threshold": 2.0}

        status = client.get(f"/api/jobs/{job_id}").json()
        assert status["status"] == "queued" and status["progress"] == 0.0

        pending = client.get(f"/api/jobs/{job_id}/results")
        assert pending.status_code == 202

    @pytest.mark.parametrize(
        "name,content,code",
        [("clip.txt", b"abc", 400), ("clip.mp4", b"", 400), ("clip.mp4", b"\x00" * 1024, 400)],
    )
    def test_rejects_bad_uploads(self, client, monkeypatch, name, content, code):
        monkeypatch.setattr(pipeline, "submit_job", lambda *a, **k: pytest.fail("should not dispatch"))
        r = client.post("/api/video/analyze", files={"file": (name, content, "video/mp4")})
        assert r.status_code == code


class TestJobs:
    def test_unknown_job_404(self, client):
        assert client.get("/api/jobs/job_nope").status_code == 404
        assert client.get("/api/jobs/job_nope/results").status_code == 404
        assert client.get("/api/jobs/job_nope/video").status_code == 404

    def test_completed_job_is_loaded_from_disk(self, client, jobs_dir):
        job_id = "job_fromdisk01"
        (jobs_dir / job_id).mkdir(parents=True, exist_ok=True)
        results = {
            "job_id": job_id,
            "video_metadata": {"total_frames": 120, "fps": 30.0},
            "processing_time_sec": 4.2,
            "counts": {"total_vehicles": 3},
        }
        (jobs_dir / job_id / "results.json").write_text(json.dumps(results))

        status = client.get(f"/api/jobs/{job_id}").json()
        assert status["status"] == "completed"
        assert status["total_frames"] == 120 and status["progress"] == 100.0
        assert client.get(f"/api/jobs/{job_id}/results").json()["counts"] == {"total_vehicles": 3}


class TestVideoStreaming:
    @pytest.fixture
    def job_with_video(self, jobs_dir):
        job_id = "job_streamtest"
        d = jobs_dir / job_id
        d.mkdir(parents=True, exist_ok=True)
        data = bytes(range(256)) * 8  # 2048 bytes
        (d / "annotated.mp4").write_bytes(data)
        return job_id, data

    def test_full_download(self, client, job_with_video):
        job_id, data = job_with_video
        r = client.get(f"/api/jobs/{job_id}/video")
        assert r.status_code == 200
        assert r.content == data

    def test_range_request_returns_206(self, client, job_with_video):
        job_id, data = job_with_video
        r = client.get(f"/api/jobs/{job_id}/video", headers={"Range": "bytes=100-199"})
        assert r.status_code == 206
        assert r.headers["content-range"] == f"bytes 100-199/{len(data)}"
        assert r.content == data[100:200]

    def test_open_ended_range(self, client, job_with_video):
        job_id, data = job_with_video
        r = client.get(f"/api/jobs/{job_id}/video", headers={"Range": "bytes=2000-"})
        assert r.status_code == 206
        assert r.content == data[2000:]

    def test_head(self, client, job_with_video):
        job_id, data = job_with_video
        r = client.head(f"/api/jobs/{job_id}/video")
        assert r.status_code == 200
        assert r.headers["content-length"] == str(len(data))
        assert r.headers["accept-ranges"] == "bytes"
