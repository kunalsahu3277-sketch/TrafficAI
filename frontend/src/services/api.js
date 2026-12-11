// API Service — Connects to hosted Render backend (or VITE_API_URL)
const HOSTED_BACKEND_URL = 'https://trafficai-backends.onrender.com';
export const API_BASE = (import.meta.env.VITE_API_URL || HOSTED_BACKEND_URL).replace(/\/$/, '');

async function errorFrom(res) {
  const err = await res.json().catch(() => ({}));
  const detail = Array.isArray(err.detail) ? err.detail.map(d => d.msg).join('; ') : err.detail;
  const e = new Error(detail || `Server error ${res.status}`);
  e.status = res.status;
  return e;
}

export async function checkHealth() {
  const start = performance.now();
  // 60s timeout: Render free tier cold-starts can take 30-50 s
  const res = await fetch(`${API_BASE}/health`, { signal: AbortSignal.timeout(60000) });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  return { ...data, latencyMs: Math.round(performance.now() - start), host: API_BASE };
}

export async function predictImage(file, conf = 0.25) {
  const formData = new FormData();
  formData.append('file', file);
  const res = await fetch(`${API_BASE}/predict?conf=${conf}`, {
    method: 'POST',
    body: formData,
    signal: AbortSignal.timeout(120000)
  });
  if (!res.ok) throw await errorFrom(res);
  return res.json();
}

/**
 * Upload one video for analysis. `opts.line` = {x1,y1,x2,y2} normalised 0-1, thickness (source px),
 * orientation. Upload several videos by calling this once per file.
 */
export async function analyzeVideo(file, opts = {}) {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('conf', opts.conf ?? 0.25);
  fd.append('iou', opts.iou ?? 0.45);
  const line = opts.line;
  if (line) {
    fd.append('line_x1', line.x1); fd.append('line_y1', line.y1);
    fd.append('line_x2', line.x2); fd.append('line_y2', line.y2);
    if (line.thickness) fd.append('line_thickness', line.thickness);
    if (line.orientation) fd.append('line_orientation', line.orientation);
  }
  if (opts.autoLine) fd.append('line_ratio', -1);
  if (opts.ttcThreshold != null) fd.append('ttc_threshold', opts.ttcThreshold);
  if (opts.pixelToMeter) fd.append('pixel_to_meter', opts.pixelToMeter);
  if (opts.speedLimit) fd.append('speed_limit_kmh', opts.speedLimit);
  if (opts.volumeInterval) fd.append('volume_interval_sec', opts.volumeInterval);
  const res = await fetch(`${API_BASE}/api/video/analyze`, {
    method: 'POST',
    body: fd,
    signal: AbortSignal.timeout(600000)
  });
  if (!res.ok) throw await errorFrom(res);
  return res.json();
}

export async function getJobStatus(jobId) {
  const res = await fetch(`${API_BASE}/api/jobs/${jobId}`, { signal: AbortSignal.timeout(30000) });
  if (!res.ok) throw await errorFrom(res);
  return res.json();
}

export async function getJobResults(jobId) {
  const res = await fetch(`${API_BASE}/api/jobs/${jobId}/results`, { signal: AbortSignal.timeout(30000) });
  if (!res.ok) throw await errorFrom(res);
  return res.json();
}

export async function listJobs() {
  const res = await fetch(`${API_BASE}/api/jobs`, { signal: AbortSignal.timeout(15000) });
  if (!res.ok) throw await errorFrom(res);
  return res.json();
}

export function getJobVideoUrl(jobId) {
  return `${API_BASE}/api/jobs/${jobId}/video?t=${Date.now()}`;
}

export async function analyzeGeometry(file, pixelToMeter = null) {
  const fd = new FormData();
  fd.append('file', file);
  if (pixelToMeter) fd.append('pixel_to_meter', pixelToMeter);
  const res = await fetch(`${API_BASE}/api/geometry/analyze`, { method: 'POST', body: fd, signal: AbortSignal.timeout(120000) });
  if (!res.ok) throw await errorFrom(res);
  return res.json();
}

export async function fetchSampleImage() {
  const res = await fetch(`${API_BASE}/sample-image`, { signal: AbortSignal.timeout(40000) });
  if (!res.ok) throw new Error('Sample image not available');
  const blob = await res.blob();
  return new File([blob], 'traffic_sample.jpg', { type: 'image/jpeg' });
}

export async function fetchSampleVideo() {
  const res = await fetch(`${API_BASE}/sample-video`, { signal: AbortSignal.timeout(60000) });
  if (!res.ok) throw new Error('Sample video not available');
  const blob = await res.blob();
  return new File([blob], 'traffic_sample.mp4', { type: 'video/mp4' });
}

export async function getModels() {
  const res = await fetch(`${API_BASE}/api/models`, { signal: AbortSignal.timeout(15000) });
  if (!res.ok) throw new Error('Failed to get models');
  return res.json();
}
