import os
import io
import sys
import time
import types
from datetime import datetime
from pathlib import Path
from PIL import Image
from typing import Optional, List, Dict, Any

# Prevent Ultralytics from running pip install / C++ compilation in restricted containers
os.environ["ULTRALYTICS_SKIP_REQUIREMENTS_CHECKS"] = "1"
os.environ["YOLO_AUTOINSTALL"] = "0"
os.environ["ULTRALYTICS_AUTOINSTALL"] = "0"

# Mock lap and importlib.metadata so ByteTrack operates smoothly on scipy without compilation
try:
    import importlib.metadata
    _orig_version = importlib.metadata.version
    def _safe_version(name):
        if name in ("lap", "lapx"):
            return "0.5.12"
        return _orig_version(name)
    importlib.metadata.version = _safe_version
except Exception:
    pass

try:
    import lap
    assert hasattr(lap, "lapjv")
except Exception:
    try:
        import numpy as np
        from scipy.optimize import linear_sum_assignment

        mock_lap = types.ModuleType("lap")
        mock_lap.__version__ = "0.5.12"

        def _lapjv(cost_matrix, extend_cost=True, cost_limit=1e6):
            r, c = linear_sum_assignment(cost_matrix)
            x = np.full(cost_matrix.shape[0], -1, dtype=int)
            y = np.full(cost_matrix.shape[1], -1, dtype=int)
            for i, j in zip(r, c):
                if cost_matrix[i, j] <= cost_limit:
                    x[i] = j
                    y[j] = i
            return 0.0, x, y

        mock_lap.lapjv = _lapjv
        sys.modules["lap"] = mock_lap
    except Exception:
        pass

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import settings
from backend.schemas import (
    HealthResponse,
    ModelInfo,
    ImagePredictResponse,
    JobStatusResponse,
    JobResultResponse,
    DetectionItem
)
from backend.services.model_registry import registry
from backend.services.video_service import video_service
from backend.services.traffic_pipeline import pipeline
from backend.services.detections import extract_detections, postprocess
from backend.services.classes import PEDESTRIAN, supported_classes
from backend.services.geometry_service import analyze_intersection_image

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Real-time intelligent traffic video analysis and safety index telemetry pipeline.",
    version="2.0.0"
)

# Robust CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ----------------- Core API Endpoints -----------------

@app.get("/health", response_model=HealthResponse)
def health_check():
    """Returns the operational status of the server and ML models."""
    models_info = registry.get_models_info()
    loaded_models = [m["name"] for m in models_info if m["is_loaded"]]
    classes = []
    if models_info and models_info[0]["classes"]:
        classes = models_info[0]["classes"]

    return HealthResponse(
        status="online",
        engine="YOLOv8",
        device=registry.device,
        models_loaded=loaded_models,
        classes=classes,
        timestamp=datetime.now().isoformat()
    )

@app.get("/api/models", response_model=List[ModelInfo])
def get_models():
    """Returns registered models and their actual loaded state."""
    models = registry.get_models_info()
    return [
        ModelInfo(
            name=m["name"],
            architecture=m["architecture"],
            weights_path=m["weights_path"],
            classes=m["classes"],
            device=m["device"],
            is_loaded=m["is_loaded"]
        ) for m in models
    ]

def _decode_image(content: bytes):
    import numpy as np
    import cv2
    arr = np.frombuffer(content, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        # fall back to PIL for formats OpenCV cannot decode
        try:
            pil = Image.open(io.BytesIO(content)).convert("RGB")
            img = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
        except Exception:
            return None
    return img


async def _read_image_upload(file: UploadFile):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix and suffix not in settings.ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported image format '{suffix}'. Allowed: {', '.join(sorted(settings.ALLOWED_IMAGE_EXTENSIONS))}")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    if len(content) > settings.MAX_IMAGE_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Image exceeds {settings.MAX_IMAGE_SIZE_MB}MB.")
    img = _decode_image(content)
    if img is None:
        raise HTTPException(status_code=400, detail="Invalid or corrupt image file.")
    return img


@app.post("/predict", response_model=ImagePredictResponse)
async def predict_image(
    file: UploadFile = File(...),
    conf: float = 0.25,
    iou: float = 0.45
):
    """YOLOv8 inference on one image, with the same class mapping and duplicate handling as video."""
    if registry.get_model() is None:
        raise HTTPException(status_code=503, detail="YOLO model is not loaded or weights are missing.")
    img = await _read_image_upload(file)
    conf = min(0.95, max(0.01, conf))
    start_t = time.time()
    results = registry.predict(img, conf=conf, iou=iou)
    infer_time = round((time.time() - start_t) * 1000, 1)

    dets, stats = postprocess(extract_detections(results[0]))
    class_counts: Dict[str, int] = {}
    veh_count = ped_count = 0
    detections = []
    for d in dets:
        cname = d["class_name"]
        class_counts[cname] = class_counts.get(cname, 0) + 1
        if cname == PEDESTRIAN:
            ped_count += 1
        else:
            veh_count += 1
        detections.append(DetectionItem(bbox=[round(x, 1) for x in d["bbox"]], confidence=round(d["confidence"], 3),
                                        class_name=cname, raw_class=d["raw_class"]))

    return ImagePredictResponse(
        total_detections=len(detections),
        vehicle_count=veh_count,
        pedestrian_count=ped_count,
        class_counts=class_counts,
        detections=detections,
        inference_time_ms=infer_time,
        image_width=int(img.shape[1]),
        image_height=int(img.shape[0]),
        postprocessing=stats,
        class_support=supported_classes(registry.class_names()),
    )


@app.post("/api/video/analyze")
async def analyze_video(
    file: UploadFile = File(...),
    conf: float = Form(0.25),
    iou: float = Form(0.45),
    line_ratio: Optional[float] = Form(None),
    ttc_threshold: Optional[float] = Form(None),
    line_x1: Optional[float] = Form(None),
    line_y1: Optional[float] = Form(None),
    line_x2: Optional[float] = Form(None),
    line_y2: Optional[float] = Form(None),
    line_thickness: Optional[float] = Form(None),
    line_orientation: Optional[str] = Form(None),
    pixel_to_meter: Optional[float] = Form(None),
    speed_limit_kmh: Optional[float] = Form(None),
    volume_interval_sec: Optional[float] = Form(None),
):
    """
    Accepts one video, validates it (format, size, decodability, duration) BEFORE
    queueing, then dispatches a background job and returns its ID immediately.
    Upload several videos by calling this once per file; each gets its own job.
    Counting line: normalised endpoints line_x1..line_y2 (0-1) + line_thickness (source px),
    or legacy line_ratio (horizontal; -1 = auto-detect).
    """
    job_id, job_dir = video_service.create_job()
    try:
        video_path = await video_service.save_uploaded_video(file, job_dir)
        meta = video_service.validate_video(video_path)
    except HTTPException:
        video_service.delete_job_dir(job_dir)
        raise
    except Exception as e:
        video_service.delete_job_dir(job_dir)
        raise HTTPException(status_code=400, detail=f"Could not read uploaded video: {e}")

    job_info = pipeline.register_job(job_id, file.filename or "video.mp4")
    pipeline.submit_job(
        job_id, video_path,
        conf=conf, iou=iou, line_ratio=line_ratio, ttc_threshold=ttc_threshold,
        line_x1=line_x1, line_y1=line_y1, line_x2=line_x2, line_y2=line_y2,
        line_thickness=line_thickness, line_orientation=line_orientation,
        pixel_to_meter=pixel_to_meter, speed_limit_kmh=speed_limit_kmh,
        volume_interval_sec=volume_interval_sec,
    )
    return {
        "job_id": job_id,
        "status": "queued",
        "filename": job_info["filename"],
        "video_metadata": meta,
        "message": "Video accepted. Processing pipeline dispatched.",
        "poll_url": f"/api/jobs/{job_id}",
        "created_at": job_info["created_at"]
    }


@app.get("/api/jobs")
def list_jobs():
    """All jobs known to this server process (status only, no results)."""
    return pipeline.list_jobs()


@app.post("/api/geometry/analyze")
async def analyze_geometry(
    file: UploadFile = File(...),
    pixel_to_meter: Optional[float] = Form(None),
    conf: float = Form(0.25),
):
    """Intersection geometry extraction from an uploaded intersection photograph."""
    img = await _read_image_upload(file)
    try:
        result = analyze_intersection_image(
            img, lambda im, c: registry.predict(im, conf=c),
            pixel_to_meter=pixel_to_meter if pixel_to_meter and pixel_to_meter > 0 else None, conf=conf,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    result["filename"] = file.filename
    return result


@app.get("/api/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(job_id: str):
    """Polls real-time progress and status of a video processing job."""
    job = pipeline.get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    return JobStatusResponse(
        job_id=job["job_id"],
        status=job["status"],
        progress=job["progress"],
        current_frame=job.get("current_frame", 0),
        total_frames=job.get("total_frames", 0),
        fps=job.get("fps", 0.0),
        elapsed_seconds=job.get("elapsed_seconds", 0.0),
        eta_seconds=job.get("eta_seconds"),
        error_message=job.get("error_message"),
        filename=job.get("filename"),
        stage=job.get("stage"),
        calibration_progress=job.get("calibration_progress"),
        created_at=job.get("created_at", ""),
        completed_at=job.get("completed_at")
    )

@app.get("/api/jobs/{job_id}/results")
def get_job_results(job_id: str):
    """Retrieves computed traffic analytics for a completed job."""
    res = pipeline.get_job_results(job_id)
    if not res:
        status_info = pipeline.get_job_status(job_id)
        if status_info and status_info.get("status") in ["queued", "processing"]:
            return JSONResponse(
                status_code=202,
                content={"job_id": job_id, "status": status_info["status"], "progress": status_info["progress"], "message": "Job is still processing."}
            )
        raise HTTPException(status_code=404, detail=f"Results for job '{job_id}' not found or failed.")
    return res

@app.api_route("/api/jobs/{job_id}/video", methods=["GET", "HEAD"])
def get_job_video(job_id: str, request: Request):
    """
    Streams the annotated MP4 video with HTTP 206 Partial Content support
    allowing smooth seeking and HTML5 video playback.
    """
    video_path = video_service.get_job_video_path(job_id)
    if not video_path or not video_path.exists():
        raise HTTPException(status_code=404, detail="Annotated video not available for this job.")

    file_size = video_path.stat().st_size

    if request.method == "HEAD":
        return Response(
            status_code=200,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Length": str(file_size),
                "Content-Type": "video/mp4"
            }
        )

    range_header = request.headers.get("range")

    if not range_header:
        return FileResponse(video_path, media_type="video/mp4", filename=f"annotated_{job_id}.mp4")

    # Handle Range Header
    try:
        byte_range = range_header.replace("bytes=", "").split("-")
        start = int(byte_range[0])
        end = int(byte_range[1]) if byte_range[1] else file_size - 1
    except ValueError:
        return FileResponse(video_path, media_type="video/mp4")

    chunk_size = (end - start) + 1

    def iterfile():
        with open(video_path, "rb") as f:
            f.seek(start)
            bytes_left = chunk_size
            while bytes_left > 0:
                read_size = min(bytes_left, 1024 * 1024)
                data = f.read(read_size)
                if not data:
                    break
                bytes_left -= len(data)
                yield data

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(chunk_size),
        "Content-Type": "video/mp4"
    }

    return StreamingResponse(iterfile(), status_code=status.HTTP_206_PARTIAL_CONTENT, headers=headers)

@app.get("/sample-image")
def get_sample_image():
    """Serves local traffic sample image for immediate one-click testing."""
    # A real street frame (model/labels.jpg is a training-statistics chart, not a traffic photo)
    for sample_path in (settings.PROJECT_ROOT / "samples" / "sample_traffic.jpg", settings.MODEL_DIR / "labels.jpg"):
        if sample_path.exists():
            return FileResponse(sample_path, media_type="image/jpeg", filename="sample_traffic.jpg")
    raise HTTPException(status_code=404, detail="Sample image not found on server.")

@app.get("/sample-video")
def get_sample_video():
    """Serves local traffic sample video for immediate one-click testing."""
    for sample_path in (settings.PROJECT_ROOT / "samples" / "sample_traffic.mp4", settings.PROJECT_ROOT / "test_traffic.mp4"):
        if not sample_path.exists():
            continue
        return FileResponse(sample_path, media_type="video/mp4", filename="sample_traffic.mp4")
    raise HTTPException(status_code=404, detail="Sample video not found on server.")

# ----------------- Website & Static Asset Serving -----------------

@app.get("/")
def serve_home():
    html_file = settings.WEBSITE_DIR / "trafficcalc.html"
    if html_file.exists():
        return FileResponse(html_file)
    return {"message": "NeuralTraffic AI API is running."}

@app.get("/{file_name}")
def serve_static_root_file(file_name: str):
    target = settings.WEBSITE_DIR / file_name
    if target.is_file():
        media_types = {
            ".css": "text/css",
            ".js": "application/javascript",
            ".html": "text/html",
            ".json": "application/json",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".svg": "image/svg+xml"
        }
        return FileResponse(target, media_type=media_types.get(target.suffix.lower()))
    raise HTTPException(status_code=404, detail="Asset not found")

if __name__ == "__main__":
    import uvicorn
    print(f"Starting {settings.PROJECT_NAME} on http://{settings.HOST}:{settings.PORT}...")
    uvicorn.run("backend.main:app", host=settings.HOST, port=settings.PORT, reload=True)
