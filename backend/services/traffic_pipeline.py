"""
Video job orchestration: decode -> sampled YOLO inference -> per-job tracking,
counting and conflict detection -> analytics -> annotated video + results.json.

Every job owns its own TrafficTracker / ConflictDetector instances, so results
of concurrently processed videos can never mix. Model inference is serialised
through ModelRegistry.predict (thread-safe).
"""
import os
import time
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

os.environ.setdefault("ULTRALYTICS_SKIP_REQUIREMENTS_CHECKS", "1")
os.environ.setdefault("YOLO_AUTOINSTALL", "0")

import cv2

from backend.config import settings
from backend.services.model_registry import registry
from backend.services.classes import vehicle_composition, supported_classes
from backend.services.counting import build_line
from backend.services.calibration import ConstantScale, fit_perspective
from backend.services.detections import extract_detections, postprocess
from backend.services.tracking_service import (
    TrafficTracker,
    auto_detect_counting_line,
    auto_calibrate_ttc_threshold,
)
from backend.services.analytics_service import (
    ConflictDetector,
    calculate_safety_indices,
    exposure_heatmap,
    speed_statistics,
    volume_series,
)
from backend.services.video_service import video_service

logger = logging.getLogger("neural_traffic.pipeline")


class JobOptions(dict):
    """Plain dict of per-job options (kept JSON-serialisable for results.json)."""


class TrafficPipeline:
    def __init__(self):
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self._jobs_lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=settings.MAX_CONCURRENT_JOBS)

    # ------------------------------------------------------------------ jobs
    def register_job(self, job_id: str, filename: str) -> Dict[str, Any]:
        info = {
            "job_id": job_id, "filename": filename, "status": "queued", "progress": 0.0,
            "current_frame": 0, "total_frames": 0, "fps": 0.0, "elapsed_seconds": 0.0,
            "eta_seconds": None, "error_message": None,
            "created_at": datetime.now().isoformat(), "completed_at": None, "results": None,
        }
        with self._jobs_lock:
            self.jobs[job_id] = info
        return info

    def submit_job(self, job_id: str, video_path: Path, **options):
        self.executor.submit(self._run_job_safe, job_id, video_path, JobOptions(options))

    def list_jobs(self):
        with self._jobs_lock:
            return [{k: v for k, v in j.items() if k != "results"} for j in self.jobs.values()]

    # ------------------------------------------------------------- execution
    def _run_job_safe(self, job_id: str, video_path: Path, opts: JobOptions):
        job = self.jobs.get(job_id)
        if not job:
            return
        try:
            self._run_job(job, video_path, opts)
        except Exception as e:
            logger.exception(f"Error processing job {job_id}: {e}")
            job["status"] = "failed"
            job["error_message"] = getattr(e, "detail", None) or str(e)
            job["completed_at"] = datetime.now().isoformat()

    def _run_job(self, job: Dict[str, Any], video_path: Path, opts: JobOptions):
        start_time = time.time()
        job_id = job["job_id"]
        job["status"] = "processing"
        job_dir = video_path.parent
        output_video_path = job_dir / "annotated.mp4"

        conf = float(opts.get("conf") or settings.DEFAULT_CONFIDENCE)
        iou = float(opts.get("iou") or settings.DEFAULT_IOU)
        p2m_in = opts.get("pixel_to_meter")
        user_scale = bool(p2m_in and float(p2m_in) > 0)
        p2m = float(p2m_in) if user_scale else settings.PIXEL_TO_METER
        speed_limit = float(opts.get("speed_limit_kmh") or settings.DEFAULT_SPEED_LIMIT_KMH)
        interval = float(opts.get("volume_interval_sec") or settings.VOLUME_INTERVAL_SEC)
        orientation = (opts.get("line_orientation") or "horizontal").lower()

        meta = video_service.inspect_video(video_path)
        fps, w, h = meta["fps"], meta["width"], meta["height"]
        source_frames = meta["total_frames"]
        cap_sec = float(settings.MAX_ANALYSIS_SECONDS or 0)
        total_frames = min(source_frames, int(round(cap_sec * fps))) if cap_sec > 0 else source_frames
        total_frames = max(1, total_frames)
        truncated = total_frames < source_frames
        job["total_frames"] = total_frames
        job["fps"] = fps

        # ---- counting line ----
        line_ratio = opts.get("line_ratio")
        auto_line = line_ratio is not None and float(line_ratio) <= 0
        if auto_line:
            r = auto_detect_counting_line(str(video_path), orientation=orientation)
            if orientation == "vertical":
                line = build_line(w, h, r, 0.0, r, 1.0, thickness_px=opts.get("line_thickness"))
            else:
                line = build_line(w, h, 0.0, r, 1.0, r, thickness_px=opts.get("line_thickness"))
        else:
            line = build_line(
                w, h, opts.get("line_x1"), opts.get("line_y1"), opts.get("line_x2"), opts.get("line_y2"),
                line_ratio=float(line_ratio) if line_ratio is not None else None,
                thickness_px=opts.get("line_thickness"), default_ratio=settings.LINE_POSITION_RATIO,
            )

        # ---- sampling: fixed effective inference rate (no total-frame cap) ----
        stride = max(1, int(round(fps / settings.INFERENCE_FPS)))
        infer_w = min(w, settings.MAX_INFER_WIDTH)
        infer_h = int(round(h * infer_w / w))
        sx, sy = w / infer_w, h / infer_h
        imgsz = 640  # training resolution of best.pt (model/args.yaml)

        def infer(frame):
            small = cv2.resize(frame, (infer_w, infer_h)) if infer_w < w else frame
            res = registry.predict(small, conf=conf, iou=iou, imgsz=imgsz)
            return postprocess(extract_detections(res[0], sx, sy))

        # ---- ground-plane calibration ----
        calib_diag = None
        if user_scale:
            projector = ConstantScale(p2m, calibrated=True)
        else:
            job["stage"] = "calibrating"
            job["calibration_progress"] = 0.0
            projector, calib_diag = self._auto_calibrate(video_path, total_frames, infer, w, h,
                                                         samples=settings.CALIBRATION_SAMPLES, job=job)
            if projector is None:
                projector = ConstantScale(p2m, calibrated=False)
        job["stage"] = "tracking"
        tracking_progress_start = 0.0 if user_scale else 10.0

        tracker = TrafficTracker(w, h, fps, line, speed_limit_kmh=speed_limit, projector=projector,
                                 min_hits=settings.TRACK_MIN_HITS, max_age_sec=settings.TRACK_MAX_AGE_SEC)
        conflicts = ConflictDetector(projector, w, h)
        post_stats = {"vehicle_duplicates_merged": 0, "riders_suppressed": 0}

        out_w = min(w, 854); out_h = int(h * out_w / w)
        out_w -= out_w % 2; out_h -= out_h % 2
        writer = video_service.get_video_writer(output_video_path, out_w, out_h, fps)

        cap = cv2.VideoCapture(str(video_path))
        frame_idx = 0
        decoded = 0
        last_dets = []
        try:
            while True:
                ret, frame = cap.read()
                if not ret or frame_idx >= total_frames:
                    break
                decoded += 1
                t = frame_idx / fps
                if frame_idx % stride == 0:
                    dets, st = infer(frame)
                    for k in post_stats:
                        post_stats[k] += st[k]
                    frame_out = tracker.process(t, dets)
                    last_dets = frame_out["detections"]
                    matched_now = [tr for tr in tracker.tracker.tracks.values()
                                   if tr.matched_now and tr.hits >= tracker.min_hits]
                    conflicts.update(t, matched_now)
                    if settings.FRAME_YIELD_SEC > 0:
                        time.sleep(settings.FRAME_YIELD_SEC)  # let status polls through on a 1-CPU host

                if writer is not None:
                    vc, pc = tracker.live_counts()
                    ann = video_service.annotate_frame(frame, last_dets, line, vc, pc)
                    if ann.shape[1] != out_w or ann.shape[0] != out_h:
                        ann = cv2.resize(ann, (out_w, out_h))
                    writer.write(ann)

                frame_idx += 1
                job["current_frame"] = frame_idx
                job["progress"] = min(
                    99.0,
                    round(tracking_progress_start + frame_idx / max(1, total_frames) *
                          (99.0 - tracking_progress_start), 1),
                )
                elapsed = time.time() - start_time
                job["elapsed_seconds"] = round(elapsed, 1)
                if frame_idx > 5 and elapsed > 0:
                    job["eta_seconds"] = round(max(0, total_frames - frame_idx) / (frame_idx / elapsed), 1)
        finally:
            cap.release()
            if writer is not None:
                writer.release()

        if decoded == 0:
            raise RuntimeError("No frames could be decoded from the video (corrupt or unsupported codec).")
        job["progress"] = 99.0
        video_service.transcode_to_h264(output_video_path)

        # ---------------------------------------------------------- analytics
        duration = frame_idx / fps
        summary = tracker.get_summary()
        spd = speed_statistics(summary["vehicle_speeds_kmh"], speed_limit)

        ttc_in = opts.get("ttc_threshold")
        if ttc_in is not None and float(ttc_in) <= 0:
            ttc_thr = auto_calibrate_ttc_threshold(summary["vehicle_speeds_kmh"])
        elif ttc_in is not None:
            ttc_thr = min(5.0, float(ttc_in))
        else:
            ttc_thr = settings.TTC_CONFLICT_THRESHOLD_SEC
        conf_res = conflicts.finalize(ttc_thr)
        conf_res["exposure_heatmap_5x5"] = exposure_heatmap(tracker.confirmed_tracks(), w, h)

        tv = volume_series(summary["vehicle_crossing_times"], duration, interval)
        pv = volume_series(summary["pedestrian_first_seen_times"], duration, interval)

        walk = summary["walk_speeds_mps"]
        waits = summary["ped_wait_times_sec"]
        avg_wait = round(sum(waits) / len(waits), 2) if waits else 0.0

        safety = calculate_safety_indices(
            spd_avg=spd["avg_speed_kmh"], spd_max=spd["p85_speed_kmh"], speed_limit=speed_limit,
            tv_avg=tv["avg_per_hour"], tv_peak=tv["peak_per_hour"],
            pv_avg=pv["avg_per_hour"], pv_peak=pv["peak_per_hour"],
            ttc_min=conf_res["min_ttc_seconds"], wt_ped=avg_wait,
        )

        model_names = registry.class_names()
        calibrated = user_scale
        quality = []
        if projector.mode == "flat_ground_perspective":
            d = projector.describe()
            quality.append(
                f"Speeds/distances use a self-calibrated flat-ground perspective model (horizon y={d['horizon_y_px']}px, "
                f"camera height {d['camera_height_m']} m from car widths, R2={d['fit_r2']}, assumed {d['assumed_hfov_deg']} deg FOV). "
                f"Objects beyond ~{d['max_range_m']} m are excluded from speed/conflict analysis. Provide a measured m/px scale for overhead cameras.")
        elif not calibrated:
            why = (calib_diag or {}).get("reason", "")
            quality.append(f"Speeds use the default scale {settings.PIXEL_TO_METER} m/px (not calibrated for this camera"
                           f"{'; auto-calibration failed: ' + why if why else ''}); treat km/h values as rough estimates.")
        if truncated:
            quality.append(f"Only the first {duration:.0f}s of this {source_frames / fps:.0f}s video were analysed "
                           f"(server limit MAX_ANALYSIS_SECONDS={cap_sec:.0f}).")
        if tv["basis"] != "observed_hourly":
            quality.append(f"Hourly volumes are normalised rates extrapolated from {duration:.1f}s of video.")
        missing = [c for c, ok in supported_classes(model_names).items() if not ok]
        if missing:
            quality.append(f"The loaded model cannot detect: {', '.join(missing)}. These are not counted.")
        quality.append("Pedestrian wait time is measured as time spent nearly stationary (<0.3 m/s) in view; it is a proxy for crossing delay.")
        quality.extend(safety["notes"])

        processed_inferences = tracker.steps
        full_results = {
            "job_id": job_id,
            "status": "completed",
            "filename": job["filename"],
            "video_metadata": {**meta, "processed_frames": frame_idx, "processed_duration_sec": round(duration, 2)},
            "processing": {
                "inference_stride_frames": stride,
                "inference_fps": round(fps / stride, 2),
                "inferences": processed_inferences,
                "inference_width": infer_w,
                "confidence": conf, "iou": iou,
                "track_min_hits": settings.TRACK_MIN_HITS,
                **post_stats,
            },
            "counts": {
                "total_vehicles": summary["vehicle_count"],
                "total_pedestrians": summary["pedestrian_count"],
                "pedestrian_line_crossings": summary["pedestrian_line_crossings"],
                "unique_vehicle_tracks": summary["unique_vehicle_tracks"],
                "class_counts": summary["class_counts"],
                "observed_class_counts": summary["observed_class_counts"],
                "direction_counts": summary["direction_counts"],
                "direction_labels": line.direction_labels(),
                "crossings": summary["crossings"],
            },
            "composition": vehicle_composition(summary["class_counts"], model_names),
            "class_support": supported_classes(model_names),
            "speed_analytics": {**spd, "per_vehicle": summary["per_vehicle_speeds"],
                                "stationary_vehicles_excluded": summary["stationary_vehicles"],
                                "aggregation": "mean of per-vehicle median windowed speeds (moving vehicles only)",
                                "calibrated": calibrated},
            "volume_analytics": {"vehicles": tv, "pedestrians": pv},
            "pedestrian_analytics": {
                "total_pedestrians": summary["pedestrian_count"],
                "line_crossings": summary["pedestrian_line_crossings"],
                "avg_walk_speed_mps": round(sum(walk) / len(walk), 2) if walk else None,
                "max_walk_speed_mps": round(max(walk), 2) if walk else None,
                "avg_wait_time_sec": avg_wait,
                "wait_time_method": "stationary_time_proxy",
            },
            "traffic_density": {
                "avg_vehicles_per_frame": round(sum(tracker.active_vehicles_per_step) / max(1, len(tracker.active_vehicles_per_step)), 2),
                "peak_vehicles_per_frame": max(tracker.active_vehicles_per_step, default=0),
                "density_level": _density_level(tracker.active_vehicles_per_step),
            },
            "calibration": {
                "line": line.to_dict(w, h),
                "line_ratio": round(line.p1[1] / h, 3) if line.orientation == "horizontal" else None,
                "line_y": int(round(line.p1[1])) if line.orientation == "horizontal" else None,
                "auto_line": auto_line,
                "ttc_threshold": ttc_thr,
                "pixel_to_meter": p2m if projector.mode == "constant_scale" else None,
                "pixel_to_meter_calibrated": calibrated,
                "ground_model": projector.describe(),
                "auto_calibration": calib_diag,
                "volume_interval_sec": interval,
            },
            "conflict_analytics": conf_res,
            "safety_indices": safety,
            "data_quality": quality,
            "annotated_video_url": f"/api/jobs/{job_id}/video",
            "processing_time_sec": round(time.time() - start_time, 2),
        }

        with open(job_dir / "results.json", "w", encoding="utf-8") as f:
            json.dump(full_results, f, indent=2)

        job["status"] = "completed"
        job["progress"] = 100.0
        job["completed_at"] = datetime.now().isoformat()
        job["results"] = full_results
        logger.info(f"Job {job_id} completed in {full_results['processing_time_sec']}s")

    def _auto_calibrate(self, video_path, total_frames, infer, w, h, samples: int = 24, job=None):
        """Pre-pass: detect cars on evenly spaced frames and fit the perspective model."""
        cap = cv2.VideoCapture(str(video_path))
        boxes = []
        try:
            step = max(1, total_frames // max(1, samples))
            frames = list(range(0, total_frames, step))
            for n, fi in enumerate(frames):
                if job is not None:
                    job["calibration_progress"] = round(100.0 * (n + 1) / max(1, len(frames)), 1)
                    job["progress"] = round(10.0 * (n + 1) / max(1, len(frames)), 1)
                cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
                ok, frame = cap.read()
                if not ok:
                    break
                dets, _ = infer(frame)
                boxes.extend(d["bbox"] for d in dets if d["class_name"] == "Car")
                if settings.FRAME_YIELD_SEC > 0:
                    time.sleep(settings.FRAME_YIELD_SEC)
        finally:
            cap.release()
        model, diag = fit_perspective(boxes, w, h, settings.ASSUMED_HFOV_DEG, settings.MAX_GROUND_RANGE_M)
        logger.info(f"[AutoCalib] {diag}")
        return model, diag

    # --------------------------------------------------------------- queries
    def get_job_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        if job_id in self.jobs:
            return self.jobs[job_id]
        results_file = settings.JOBS_DIR / job_id / "results.json"
        if results_file.exists():
            try:
                with open(results_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                vm = data.get("video_metadata", {})
                return {
                    "job_id": job_id, "filename": data.get("filename", ""), "status": "completed", "progress": 100.0,
                    "current_frame": vm.get("total_frames", 0), "total_frames": vm.get("total_frames", 0),
                    "fps": vm.get("fps", 0.0), "elapsed_seconds": data.get("processing_time_sec", 0.0),
                    "eta_seconds": 0.0, "created_at": "", "completed_at": "", "results": data,
                }
            except Exception:
                pass
        return None

    def get_job_results(self, job_id: str) -> Optional[Dict[str, Any]]:
        job = self.get_job_status(job_id)
        if job and job.get("results"):
            return job["results"]
        return None


def _density_level(active_per_step) -> str:
    if not active_per_step:
        return "Low"
    avg = sum(active_per_step) / len(active_per_step)
    if avg < 5:
        return "Low"
    if avg < 12:
        return "Moderate"
    if avg < 20:
        return "High"
    return "Congested"


pipeline = TrafficPipeline()
