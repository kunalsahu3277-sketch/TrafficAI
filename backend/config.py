import os
from pathlib import Path
from pydantic_settings import BaseSettings

PROJECT_ROOT = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    PROJECT_NAME: str = "NeuralTraffic AI"
    PROJECT_ROOT: Path = PROJECT_ROOT
    MODEL_DIR: Path = PROJECT_ROOT / "model"
    WEBSITE_DIR: Path = PROJECT_ROOT / "website"
    MODEL_PATH: Path = MODEL_DIR / "best.pt"
    
    # Storage
    STORAGE_DIR: Path = PROJECT_ROOT / "storage"
    JOBS_DIR: Path = STORAGE_DIR / "jobs"
    
    # Video constraints
    MAX_VIDEO_SIZE_MB: int = 500
    MAX_VIDEO_DURATION_SEC: int = 600
    ALLOWED_VIDEO_EXTENSIONS: set = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".mpeg", ".mpg"}
    
    # Video inference & tracking calibration
    DEFAULT_CONFIDENCE: float = 0.25
    DEFAULT_IOU: float = 0.45
    # Scene scale (metres per source-video pixel). One value for ALL road users:
    # scale is a property of the camera/ground plane, not of the object class.
    # The default is NOT a calibration; supply pixel_to_meter per video for real speeds.
    PIXEL_TO_METER: float = 0.05
    PED_PIXEL_TO_METER: float = 0.03  # deprecated, no longer used
    DEFAULT_SPEED_LIMIT_KMH: float = 30.0
    LINE_POSITION_RATIO: float = 0.58
    TTC_CONFLICT_THRESHOLD_SEC: float = 2.5

    # Processing
    INFERENCE_FPS: float = 10.0          # detections per second of video (frame stride = fps / this)
    MAX_INFER_WIDTH: int = 640           # frames wider than this are downscaled for inference (model runs at 640)
    MAX_ANALYSIS_SECONDS: float = 30.0   # only the first N seconds of each video are analysed (0 = whole video)
    CALIBRATION_SAMPLES: int = 24        # frames sampled for perspective auto-calibration
    FRAME_YIELD_SEC: float = 0.005       # pause after each inference so the API can answer status polls
    TRACK_MIN_HITS: int = 3              # detections before a track counts
    TRACK_MAX_AGE_SEC: float = 1.0       # how long a lost track is kept for re-association
    VOLUME_INTERVAL_SEC: float = 15.0    # interval for peak-volume computation
    ASSUMED_HFOV_DEG: float = 65.0       # camera horizontal field of view for perspective auto-calibration
    MAX_GROUND_RANGE_M: float = 30.0     # far-field cut-off for speed/conflict analysis (perspective mode)

    # PSI normalised inputs that are not measurable from video (project defaults)
    PSI_TTC_N: float = 0.3
    PSI_WT_N: float = 0.3

    # Uploads
    MAX_IMAGE_SIZE_MB: int = 25
    ALLOWED_IMAGE_EXTENSIONS: set = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    
    # Concurrency and device
    # One job at a time keeps a small (512 MB) host from running out of memory and restarting,
    # which loses every in-progress job. Raise via the MAX_CONCURRENT_JOBS env var on bigger machines.
    MAX_CONCURRENT_JOBS: int = 1  # further jobs wait in the queue (status "queued")
    DEVICE: str = "cpu"  # Auto-detected if cuda available
    
    # Host settings
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    CORS_ORIGINS: list = ["*"]
    
    class Config:
        env_file = ".env"
        extra = "allow"

settings = Settings()

# Ensure directories exist
settings.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
settings.JOBS_DIR.mkdir(parents=True, exist_ok=True)
