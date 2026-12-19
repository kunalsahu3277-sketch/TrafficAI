import { useState, useRef, useEffect, useCallback } from 'react';
import { useAppState, DEFAULT_LINE } from '../context/AppContext';
import * as api from '../services/api';
import MlDiagnostics from '../components/MlDiagnostics';
import CountingLineEditor, { LineOverlay, lineOrientation } from '../components/CountingLineEditor';
import { canonicalName, CLASS_COLORS, ALL_CLASSES, vehicleComposition, CONFLICT_TYPE_LABELS } from '../utils/labels';
import { fmt, fmtNum } from '../utils/calculations';

const VIDEO_EXT = ['.mp4', '.mov', '.avi', '.mkv', '.webm', '.mpeg', '.mpg'];
const IMAGE_EXT = ['.jpg', '.jpeg', '.png', '.webp', '.bmp'];
const MAX_VIDEO_MB = 500;
const MAX_IMAGE_MB = 25;
const MAX_QUEUE = 10;

let idSeq = 0;
const newId = prefix => `${prefix}-${Date.now().toString(36)}-${++idSeq}`;
const ext = name => (name.match(/\.[^.]+$/)?.[0] || '').toLowerCase();

const STATUS_BADGE = {
  pending: 'badge-blue', uploading: 'badge-indigo', queued: 'badge-indigo', processing: 'badge-amber',
  completed: 'badge-emerald', failed: 'badge-rose', invalid: 'badge-rose', analyzing: 'badge-amber', done: 'badge-emerald',
};

// ─── Safety Formula Results (values exactly as computed by the backend) ──────
function VideoSafetyResults({ results }) {
  const s = results.safety_indices || {};
  const counts = results.counts || {};
  const spd = results.speed_analytics || {};
  const c = results.conflict_analytics || {};
  const ped = results.pedestrian_analytics || {};
  const vol = results.volume_analytics || {};
  const cal = results.calibration || {};
  const p = s.parameters || {};
  const th = s.thresholds || { CRI: 4000, PRI: 1500, PEI: 100000 };
  const w = p.weights || {};

  const psi = s.PSI ?? 0, sri = s.SRI ?? 0, cri = s.CRI ?? 0, pri = s.PRI ?? 0, pei = s.PEI ?? 0;
  const noTtc = p.ttc == null;
  const psiColor = psi > 80 ? '#e11d48' : psi > 60 ? '#d97706' : psi > 30 ? '#0284c7' : '#059669';
  const psiBadge = psi > 80 ? 'badge-rose' : psi > 60 ? 'badge-amber' : psi > 30 ? 'badge-cyan' : 'badge-emerald';
  const basisTxt = vol.vehicles?.basis === 'observed_hourly' ? 'observed over ≥ 1 h' : `normalised from ${fmt(vol.vehicles?.observed_duration_sec, 0)} s of video`;
  const gm = cal.ground_model || {};
  const gmTxt = gm.mode === 'flat_ground_perspective'
    ? `auto perspective model (camera ≈ ${fmt(gm.camera_height_m, 1)} m, R² ${fmt(gm.fit_r2, 2)}, ≤ ${fmt(gm.max_range_m, 0)} m range)`
    : gm.user_calibrated ? `user scale ${gm.pixel_to_meter} m/px` : `default scale ${gm.pixel_to_meter} m/px (uncalibrated)`;

  const metricCard = (label, value, unit, sub, color, badge, badgeText) => (
    <div style={{ background: '#ffffff', border: `1px solid #e2e8f0`, borderLeft: `4px solid ${color}`, borderRadius: 10, padding: '14px 16px' }}>
      <div style={{ fontSize: 11, fontWeight: 700, textTransform: 'uppercase', color: '#64748b', letterSpacing: '0.05em' }}>{label}</div>
      <div style={{ fontFamily: 'var(--font-mono)', fontSize: 28, fontWeight: 800, color: '#0f172a', margin: '4px 0' }}>{value}</div>
      <div style={{ fontSize: 10.5, color: '#94a3b8', marginBottom: 4 }}>{unit}</div>
      <div style={{ fontSize: 12, color: '#475569' }}>{sub}</div>
      {badge && <span className={`badge ${badge}`} style={{ marginTop: 6, fontSize: 10 }}>{badgeText}</span>}
    </div>
  );

  return (
    <div style={{ marginTop: 24 }}>
      <div style={{ background: '#0f2744', borderRadius: '12px 12px 0 0', padding: '16px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={{ color: '#ffffff', fontWeight: 800, fontSize: 16 }}>📊 YOLOv8 Video Analysis — Safety Formula Results · {results.filename}</div>
          <div style={{ color: '#94a3b8', fontSize: 12, marginTop: 2, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <span>{counts.total_vehicles ?? 0} vehicles crossed the line · {counts.total_pedestrians ?? 0} unique pedestrians · {fmt(results.video_metadata?.processed_duration_sec, 1)} s analysed</span>
            <span style={{ background: 'rgba(239,68,68,0.2)', color: '#fca5a5', padding: '1px 8px', borderRadius: 4, fontSize: 11, fontWeight: 700, border: '1px solid rgba(239,68,68,0.4)' }}>
              📏 {cal.line?.orientation || 'horizontal'} line{cal.auto_line ? ' (auto)' : ''}
            </span>
            <span style={{ background: 'rgba(245,158,11,0.2)', color: '#fcd34d', padding: '1px 8px', borderRadius: 4, fontSize: 11, fontWeight: 700, border: '1px solid rgba(245,158,11,0.4)' }}>
              ⏱️ TTC threshold: {fmt(c.ttc_threshold_used ?? cal.ttc_threshold, 1)} s
            </span>
          </div>
        </div>
        <span className={`badge ${psiBadge}`} style={{ fontSize: 13, padding: '6px 14px' }}>{s.psi_band}</span>
      </div>

      <div style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderTop: 'none', borderRadius: '0 0 12px 12px', padding: 20 }}>
        <div style={{ background: `${psiColor}12`, border: `1px solid ${psiColor}40`, borderLeft: `5px solid ${psiColor}`, borderRadius: 8, padding: '14px 18px', marginBottom: 20, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontWeight: 800, fontSize: 18, color: '#0f172a' }}>
              PSI = {psi.toFixed(1)} / 100 &nbsp;—&nbsp;<span style={{ color: psiColor }}>{s.psi_band}</span>
            </div>
            <div style={{ fontSize: 13, color: '#334155', marginTop: 6, lineHeight: 1.5 }}><strong>Recommendation:</strong> {s.psi_recommendation}</div>
            {s.PSI_raw != null && s.PSI_raw > 100 && (
              <div style={{ fontSize: 11.5, color: '#9f1239', marginTop: 4 }}>Unclamped weighted sum = {s.PSI_raw}; PSI is capped at 100 by definition.</div>
            )}
          </div>
          <div style={{ textAlign: 'right', minWidth: 80 }}>
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 40, fontWeight: 900, color: psiColor, lineHeight: 1 }}>{Math.round(psi)}</div>
            <div style={{ fontSize: 10, color: '#64748b', marginTop: 2 }}>out of 100</div>
          </div>
        </div>

        <div className="grid g3" style={{ marginBottom: 20, gap: 12 }}>
          {metricCard('PSI · Pedestrian Safety Index', `${Math.round(psi)} / 100`, 'score 0–100 (weighted, clamped)', s.psi_band, psiColor, psiBadge, s.psi_band)}
          {metricCard('SRI · Speed Risk Index', sri.toFixed(2), 'ratio v_avg / limit — 1.0 = at limit', `${s.sri_condition || ''} — ${s.sri_meaning || ''}`, sri > 1 ? '#e11d48' : '#059669', sri > 1 ? 'badge-rose' : 'badge-emerald', sri > 1 ? 'above limit' : 'within limit')}
          {metricCard('CRI · Conflict Risk Index', fmtNum(cri), `raw index (km/h·veh/h ÷ s) · threshold ${fmtNum(th.CRI)}`, noTtc ? 'No TTC conflict observed — CRI = 0' : s.cri_concern, cri >= th.CRI ? '#e11d48' : '#0284c7', cri >= th.CRI ? 'badge-rose' : 'badge-cyan', cri >= th.CRI ? 'above threshold' : 'below threshold')}
          {metricCard('PRI · Pedestrian Risk Index', fmtNum(pri), `raw index (ped/h·s ÷ s) · threshold ${fmtNum(th.PRI)}`, noTtc ? 'No TTC conflict observed — PRI = 0' : s.pri_concern, pri >= th.PRI ? '#d97706' : '#059669', pri >= th.PRI ? 'badge-amber' : 'badge-emerald', pri >= th.PRI ? 'above threshold' : 'below threshold')}
          {metricCard('PEI · Pedestrian Exposure Index', fmtNum(pei), `raw index (ped/h × veh/h) · threshold ${fmtNum(th.PEI)}`, s.pei_concern, pei >= th.PEI ? '#4f46e5' : '#0284c7', pei >= th.PEI ? 'badge-indigo' : 'badge-cyan', pei >= th.PEI ? 'above threshold' : 'below threshold')}
        </div>

        <div style={{ background: '#ffffff', border: '1px solid #e2e8f0', borderRadius: 10, overflow: 'hidden', marginBottom: 20 }}>
          <div style={{ background: '#0f2744', color: '#ffffff', padding: '10px 16px', fontWeight: 700, fontSize: 13 }}>Formula inputs measured from the video</div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 0 }}>
            {[
              ['Avg vehicle speed (v_avg)', `${fmt(p.spd_avg)} km/h`, `mean of ${spd.speed_sample_size ?? 0} moving vehicles · ${gm.mode === 'flat_ground_perspective' ? 'auto-calibrated' : spd.calibrated ? 'calibrated' : 'uncalibrated'}`],
              ['85th percentile speed (v_max)', `${fmt(p.spd_max)} km/h`, `max observed ${fmt(spd.max_speed_kmh)} km/h · used in VSn`],
              ['Speed limit', `${fmt(p.speed_limit, 0)} km/h`, 'SRI denominator'],
              ['Traffic volume (TV)', `${fmtNum(p.tv_avg)} veh/h`, `peak ${fmtNum(p.tv_peak)} veh/h (${vol.vehicles?.interval_sec ?? '—'} s bins) · ${basisTxt}`],
              ['Pedestrian volume (PV)', `${fmtNum(p.pv_avg)} ped/h`, `peak ${fmtNum(p.pv_peak)} ped/h · from first-seen times of unique pedestrians`],
              ['Min TTC (robust)', noTtc ? 'none' : `${fmt(p.ttc, 2)} s`, noTtc ? 'no conflict below threshold' : `2nd-lowest TTC observation of the most severe event`],
              ['Pedestrian wait (WT)', `${fmt(p.wt_ped)} s`, 'proxy: mean time nearly stationary (< 0.3 m/s)'],
              ['Vehicles crossed line', `${counts.total_vehicles ?? 0}`, `${counts.unique_vehicle_tracks ?? 0} confirmed vehicle tracks seen`],
              ['Unique pedestrians', `${counts.total_pedestrians ?? 0}`, `${counts.pedestrian_line_crossings ?? 0} crossed the counting line`],
              ['Conflict events', `${c.total_conflicts ?? 0}`, `deduplicated per object pair · TTC < ${fmt(c.ttc_threshold_used, 1)} s`],
              ['Vehicle–pedestrian conflicts', `${c.vehicle_pedestrian_conflicts ?? 0}`, 'highest-risk type'],
              ['Speed compliance', spd.speed_compliance_rate == null ? '—' : `${spd.speed_compliance_rate}%`, `${spd.speed_violations_count ?? 0} vehicles above limit`],
            ].map(([label, value, note]) => (
              <div key={label} style={{ padding: '10px 14px', borderBottom: '1px solid #f1f5f9', borderRight: '1px solid #f1f5f9' }}>
                <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>{label}</div>
                <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 800, fontSize: 15, color: '#0f172a', margin: '2px 0' }}>{value}</div>
                <div style={{ fontSize: 10, color: '#94a3b8' }}>{note}</div>
              </div>
            ))}
          </div>
        </div>

        <div style={{ background: '#eff6ff', border: '1px solid #bfdbfe', borderRadius: 10, padding: '14px 18px', marginBottom: 16 }}>
          <div style={{ fontWeight: 700, fontSize: 13, color: '#1e3a8a', marginBottom: 8 }}>PSI formula with this video’s values</div>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 12, color: '#1e40af', lineHeight: 2, overflowX: 'auto' }}>
            PSI = 100 × ({w.ttc} × TTCn + {w.vs} × VSn + {w.tv} × TVn + {w.pv} × PVn + {w.wt} × WTn)<br />
            <span style={{ color: '#374151' }}>
              VSn = v_max/v_avg = {fmt(p.VSn, 3)} · TVn = TV_peak/TV_avg = {fmt(p.TVn, 3)} · PVn = PV_peak/PV_avg = {fmt(p.PVn, 3)} · TTCn = {p.TTCn} · WTn = {p.WTn} (configured)<br />
              = 100 × ({w.ttc}×{p.TTCn} + {w.vs}×{fmt(p.VSn, 3)} + {w.tv}×{fmt(p.TVn, 3)} + {w.pv}×{fmt(p.PVn, 3)} + {w.wt}×{p.WTn}) = <strong style={{ color: '#1e3a8a' }}>{fmt(s.PSI_raw, 2)}</strong>
              {s.PSI_raw > 100 ? ' → clamped to 100' : ''}
            </span>
          </div>
        </div>

        <div className="grid g3" style={{ gap: 12 }}>
          <div style={{ background: '#fff7ed', border: '1px solid #fed7aa', borderRadius: 8, padding: 14 }}>
            <div style={{ fontWeight: 700, fontSize: 12, color: '#9a3412' }}>CRI formula</div>
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: '#7c2d12', marginTop: 6, lineHeight: 1.8 }}>
              CRI = (v_avg × TV) / TTC_min<br />
              {noTtc ? '= 0 (no conflict observed)' : <>= ({fmt(p.spd_avg)} × {fmtNum(p.tv_avg)}) / {fmt(p.ttc, 2)}<br />= <strong>{fmtNum(cri)}</strong></>}
            </div>
            <div style={{ fontSize: 11, color: '#c2410c', marginTop: 6 }}>{s.cri_recommendation}</div>
          </div>
          <div style={{ background: '#fefce8', border: '1px solid #fde68a', borderRadius: 8, padding: 14 }}>
            <div style={{ fontWeight: 700, fontSize: 12, color: '#854d0e' }}>PRI formula</div>
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: '#713f12', marginTop: 6, lineHeight: 1.8 }}>
              PRI = (PV × WT_ped) / TTC_min<br />
              {noTtc ? '= 0 (no conflict observed)' : <>= ({fmtNum(p.pv_avg)} × {fmt(p.wt_ped)}) / {fmt(p.ttc, 2)}<br />= <strong>{fmtNum(pri)}</strong></>}
            </div>
            <div style={{ fontSize: 11, color: '#92400e', marginTop: 6 }}>{s.pri_recommendation}</div>
          </div>
          <div style={{ background: '#f5f3ff', border: '1px solid #ddd6fe', borderRadius: 8, padding: 14 }}>
            <div style={{ fontWeight: 700, fontSize: 12, color: '#4c1d95' }}>PEI formula</div>
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: '#3730a3', marginTop: 6, lineHeight: 1.8 }}>
              PEI = PV × TV<br />= {fmtNum(p.pv_avg)} × {fmtNum(p.tv_avg)}<br />= <strong>{fmtNum(pei)}</strong>
            </div>
            <div style={{ fontSize: 11, color: '#5b21b6', marginTop: 6 }}>{s.pei_recommendation}</div>
          </div>
        </div>

        <div style={{ marginTop: 12, background: sri > 1 ? '#fff1f2' : '#ecfdf5', border: `1px solid ${sri > 1 ? '#fecdd3' : '#a7f3d0'}`, borderRadius: 8, padding: '12px 16px' }}>
          <span style={{ fontWeight: 700, fontSize: 12, color: sri > 1 ? '#9f1239' : '#065f46' }}>SRI classification · </span>
          <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, fontSize: 13, color: sri > 1 ? '#e11d48' : '#059669' }}>
            SRI = v_avg / limit = {fmt(p.spd_avg)} / {fmt(p.speed_limit, 0)} = {sri.toFixed(3)}
          </span>
          <span style={{ fontSize: 12, color: '#475569', marginLeft: 10 }}>→ {s.sri_condition} · {s.sri_meaning}</span>
        </div>

        {c.conflict_types && Object.keys(c.conflict_types).length > 0 && (
          <div style={{ marginTop: 12, fontSize: 12, color: '#334155', display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <b>Conflict types:</b>
            {Object.entries(c.conflict_types).map(([k, v]) => <span key={k} className="badge badge-amber">{CONFLICT_TYPE_LABELS[k] || k}: {v}</span>)}
          </div>
        )}

        {results.data_quality?.length > 0 && (
          <div style={{ marginTop: 14, background: '#fffbeb', border: '1px solid #fde68a', borderRadius: 8, padding: '10px 14px' }}>
            <div style={{ fontWeight: 700, fontSize: 12, color: '#92400e', marginBottom: 4 }}>Data quality & method notes</div>
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 11.5, color: '#78350f', lineHeight: 1.6 }}>
              {results.data_quality.map((q, i) => <li key={i}>{q}</li>)}
              <li>Ground scale: {gmTxt}.</li>
            </ul>
          </div>
        )}

        <div style={{ marginTop: 14, fontSize: 11, color: '#94a3b8', fontStyle: 'italic', textAlign: 'center' }}>
          YOLOv8 (best.pt) detections · IoU/Hungarian tracker at {fmt(results.processing?.inference_fps, 1)} inferences/s · {results.filename} · processing time {fmt(results.processing_time_sec, 1)} s
        </div>
      </div>
    </div>
  );
}

// ─── Image canvas with detections ───────────────────────────────────────────
function DetectionCanvas({ item, showHeatmap }) {
  const canvasRef = useRef(null);
  const render = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || !item?.img) return;
    const img = item.img;
    canvas.width = img.naturalWidth || img.width;
    canvas.height = img.naturalHeight || img.height;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(img, 0, 0);
    const dets = item.detections || [];
    const scale = Math.max(1, canvas.width / 900);
    ctx.lineWidth = Math.max(2, 3 * scale);
    ctx.font = `700 ${Math.round(14 * scale)}px 'JetBrains Mono', monospace`;

    if (showHeatmap) {
      dets.forEach(det => {
        const [x1, y1, x2, y2] = det.bbox;
        const cx = (x1 + x2) / 2, cy = (y1 + y2) / 2;
        const rad = Math.max(45 * scale, Math.min(x2 - x1, y2 - y1) * 0.9);
        const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, rad);
        grad.addColorStop(0, 'rgba(239, 68, 68, 0.75)');
        grad.addColorStop(0.35, 'rgba(245, 158, 11, 0.55)');
        grad.addColorStop(0.7, 'rgba(37, 99, 235, 0.35)');
        grad.addColorStop(1, 'rgba(37, 99, 235, 0)');
        ctx.fillStyle = grad;
        ctx.beginPath(); ctx.arc(cx, cy, rad, 0, Math.PI * 2); ctx.fill();
      });
    }

    dets.forEach(det => {
      const [x1, y1, x2, y2] = det.bbox;
      const w = x2 - x1, h = y2 - y1;
      const name = canonicalName(det.class_name || det.class);
      const color = CLASS_COLORS[name] || '#2563eb';
      ctx.lineWidth = Math.max(2, 3 * scale);
      ctx.shadowColor = color; ctx.shadowBlur = 8 * scale;
      ctx.strokeStyle = color; ctx.strokeRect(x1, y1, w, h);
      ctx.shadowBlur = 0;
      const corner = Math.min(18 * scale, w / 4, h / 4);
      ctx.lineWidth = Math.max(3, 4.5 * scale);
      ctx.beginPath();
      ctx.moveTo(x1, y1 + corner); ctx.lineTo(x1, y1); ctx.lineTo(x1 + corner, y1);
      ctx.moveTo(x2 - corner, y1); ctx.lineTo(x2, y1); ctx.lineTo(x2, y1 + corner);
      ctx.moveTo(x2, y2 - corner); ctx.lineTo(x2, y2); ctx.lineTo(x2 - corner, y2);
      ctx.moveTo(x1 + corner, y2); ctx.lineTo(x1, y2); ctx.lineTo(x1, y2 - corner);
      ctx.stroke();
      const label = `${name.toUpperCase()} ${Math.round(det.confidence * 100)}%`;
      const tm = ctx.measureText(label);
      const bW = tm.width + 16 * scale, bH = 22 * scale;
      const bY = Math.max(0, y1 - bH - 4);
      ctx.fillStyle = color; ctx.fillRect(x1, bY, bW, bH);
      ctx.fillStyle = '#ffffff'; ctx.fillText(label, x1 + 8 * scale, bY + bH - 6 * scale);
    });
  }, [item, showHeatmap]);

  useEffect(() => { render(); }, [render]);
  return <canvas ref={canvasRef} style={{ display: item?.img ? 'block' : 'none', maxWidth: '100%', maxHeight: 520 }} />;
}

function countByClass(dets) {
  const out = {};
  (dets || []).forEach(d => { const c = canonicalName(d.class_name || d.class); out[c] = (out[c] || 0) + 1; });
  return out;
}

// Load an image file in the browser; rejects corrupt / undecodable files
function decodeImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => resolve({ url, img });
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('File is not a readable image (corrupt or unsupported format).')); };
    img.src = url;
  });
}

export default function YoloStudio() {
  const { state, dispatch } = useAppState();
  const { ai, serverStatus } = state;
  const fileInputRef = useRef(null);
  const replaceInputRef = useRef(null);
  const replaceTargetRef = useRef(null);
  const [dragover, setDragover] = useState(false);
  const [showOverlayHeatmap, setShowOverlayHeatmap] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  const isVideo = ai.kind === 'video';
  const activeImage = ai.images.find(i => i.id === ai.activeImageId) || null;
  const activeVideo = ai.videos.find(v => v.id === ai.activeVideoId) || null;
  const setAi = payload => dispatch({ type: 'SET_AI', payload });

  // ── adding files ─────────────────────────────────────────────────────────
  async function addImageFiles(files, { dispatchAdd = true } = {}) {
    const room = dispatchAdd ? MAX_QUEUE - ai.images.length : files.length;
    const list = files.slice(0, Math.max(0, room));
    if (files.length > list.length) setNotice(`Only ${MAX_QUEUE} images can be queued at once; ${files.length - list.length} ignored.`);
    const items = await Promise.all(list.map(async file => {
      const base = { id: newId('img'), file, name: file.name, status: 'pending', detections: [], error: '' };
      if (!IMAGE_EXT.includes(ext(file.name))) return { ...base, status: 'invalid', error: `Unsupported type ${ext(file.name) || '(none)'} — use ${IMAGE_EXT.join(', ')}` };
      if (file.size > MAX_IMAGE_MB * 1024 * 1024) return { ...base, status: 'invalid', error: `Larger than ${MAX_IMAGE_MB} MB` };
      try {
        const { url, img } = await decodeImage(file);
        return { ...base, url, img, width: img.naturalWidth, height: img.naturalHeight };
      } catch (e) {
        return { ...base, status: 'invalid', error: e.message };
      }
    }));
    if (items.length && dispatchAdd) dispatch({ type: 'ADD_IMAGES', items });
    return items;
  }

  function addVideoFiles(files, { dispatchAdd = true } = {}) {
    const room = dispatchAdd ? MAX_QUEUE - ai.videos.length : files.length;
    const list = files.slice(0, Math.max(0, room));
    if (files.length > list.length) setNotice(`Only ${MAX_QUEUE} videos can be queued at once; ${files.length - list.length} ignored.`);
    const items = list.map(file => {
      const base = { id: newId('vid'), file, name: file.name, status: 'pending', progress: 0, jobId: null, error: '', line: { ...DEFAULT_LINE }, results: null };
      if (!VIDEO_EXT.includes(ext(file.name))) return { ...base, status: 'invalid', error: `Unsupported type ${ext(file.name) || '(none)'} — use ${VIDEO_EXT.join(', ')}` };
      if (file.size > MAX_VIDEO_MB * 1024 * 1024) return { ...base, status: 'invalid', error: `Larger than ${MAX_VIDEO_MB} MB` };
      if (file.size < 1024) return { ...base, status: 'invalid', error: 'File is empty or truncated' };
      return { ...base, url: URL.createObjectURL(file) };
    });
    if (items.length && dispatchAdd) dispatch({ type: 'ADD_VIDEOS', items });
    return items;
  }

  function handleFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    setNotice('');
    if (isVideo) addVideoFiles(files); else addImageFiles(files);
  }

  // ── replace / remove ─────────────────────────────────────────────────────
  function startReplace(id) {
    replaceTargetRef.current = id;
    replaceInputRef.current?.click();
  }

  async function onReplaceChosen(e) {
    const file = e.target.files?.[0];
    e.target.value = '';
    const id = replaceTargetRef.current;
    if (!file || !id) return;
    if (isVideo) {
      const old = ai.videos.find(v => v.id === id);
      if (!old || ['uploading', 'queued', 'processing'].includes(old.status)) return;
      // replace in place, keeping the counting line drawn for the old file
      const [item] = addVideoFiles([file], { dispatchAdd: false });
      if (item) {
        if (old.url) URL.revokeObjectURL(old.url);
        dispatch({ type: 'REPLACE_VIDEO', id, item: { ...item, line: old.line, autoLine: old.autoLine } });
      }
    } else {
      const old = ai.images.find(i => i.id === id);
      if (!old || old.status === 'analyzing') return;
      const [item] = await addImageFiles([file], { dispatchAdd: false });
      if (item) {
        if (old.url) URL.revokeObjectURL(old.url);
        dispatch({ type: 'REPLACE_IMAGE', id, item });
      }
    }
  }

  function removeImage(id) {
    const it = ai.images.find(i => i.id === id);
    if (it?.url) URL.revokeObjectURL(it.url);
    dispatch({ type: 'REMOVE_IMAGE', id });
  }

  function removeVideo(id) {
    const it = ai.videos.find(v => v.id === id);
    if (it?.url) URL.revokeObjectURL(it.url);
    dispatch({ type: 'REMOVE_VIDEO', id });
  }

  // ── analysis ─────────────────────────────────────────────────────────────
  async function analyzeImages(items) {
    const conf = (ai.confidence || 25) / 100;
    for (const it of items) {
      dispatch({ type: 'UPDATE_IMAGE', id: it.id, patch: { status: 'analyzing', error: '' } });
      const t0 = performance.now();
      try {
        const data = await api.predictImage(it.file, conf);
        dispatch({ type: 'UPDATE_IMAGE', id: it.id, patch: {
          status: 'done', detections: data.detections || [], inferenceMs: data.inference_time_ms ?? Math.round(performance.now() - t0),
          roundTripMs: Math.round(performance.now() - t0), postprocessing: data.postprocessing || null,
        } });
      } catch (err) {
        dispatch({ type: 'UPDATE_IMAGE', id: it.id, patch: { status: 'failed', error: err.message } });
      }
    }
  }

  async function submitVideos(items) {
    const conf = (ai.confidence || 25) / 100;
    const p2m = parseFloat(ai.pixelToMeter);
    for (const v of items) {
      const len = Math.hypot(v.line.x2 - v.line.x1, v.line.y2 - v.line.y1);
      if (len < 0.03) {
        dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: { status: 'failed', error: 'Counting line is too short — drag the endpoints apart or press Reset.' } });
        continue;
      }
      dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: { status: 'uploading', progress: 0, error: '', results: null, annotatedUrl: '' } });
      try {
        const res = await api.analyzeVideo(v.file, {
          conf, iou: 0.45, line: { ...v.line, orientation: lineOrientation(v.line) }, autoLine: !!v.autoLine,
          ttcThreshold: ai.autoTtc ? -1 : ai.ttcThreshold,
          pixelToMeter: Number.isFinite(p2m) && p2m > 0 ? p2m : null,
          speedLimit: ai.speedLimit, volumeInterval: ai.volumeInterval,
        });
        dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: { status: res.status || 'queued', jobId: res.job_id } });
      } catch (err) {
        dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: { status: 'failed', error: err.message } });
      }
    }
  }

  async function runAnalysis() {
    setBusy(true);
    setNotice('');
    try {
      if (isVideo) {
        let todo = ai.videos.filter(v => v.status === 'pending' || v.status === 'failed');
        if (!todo.length && activeVideo && activeVideo.status === 'completed') todo = [activeVideo];
        await submitVideos(todo);
      } else {
        let todo = ai.images.filter(i => i.status === 'pending' || i.status === 'failed');
        if (!todo.length && activeImage && activeImage.status === 'done') todo = [activeImage];
        await analyzeImages(todo);
      }
    } finally {
      setBusy(false);
    }
  }

  async function loadSampleImage() {
    setAi({ kind: 'image' });
    setBusy(true);
    try {
      const file = await api.fetchSampleImage();
      const items = await addImageFiles([file]);
      const ok = items.filter(i => i.status === 'pending');
      if (ok[0]) { setAi({ activeImageId: ok[0].id }); await analyzeImages(ok); }
    } catch (err) {
      setNotice(`Could not load sample image — the server may be waking up. Try again in 30 s. (${err.message})`);
    } finally {
      setBusy(false);
    }
  }

  async function loadSampleVideo() {
    setAi({ kind: 'video' });
    try {
      const file = await api.fetchSampleVideo();
      const [item] = addVideoFiles([file]);
      if (item) setAi({ activeVideoId: item.id });
      setNotice('Sample video loaded — position the counting line on the preview, then press “Start video analysis”.');
    } catch (err) {
      setNotice(`Could not load sample video — the server may be waking up. Try again in 30 s. (${err.message})`);
    }
  }

  // ── dashboard sync (no fabricated values) ────────────────────────────────
  function applyToDashboard() {
    if (isVideo) {
      if (activeVideo?.results) {
        dispatch({ type: 'APPLY_VIDEO_RESULTS', results: activeVideo.results });
        setNotice(`Dashboard, Safety, Heatmap and Reports now use the measured results of “${activeVideo.name}”.`);
      }
      return;
    }
    const done = ai.images.filter(i => i.status === 'done');
    const counts = {};
    done.forEach(i => Object.entries(countByClass(i.detections)).forEach(([k, v]) => { counts[k] = (counts[k] || 0) + v; }));
    const composition = vehicleComposition(counts, state.serverClasses || []);
    dispatch({ type: 'APPLY_IMAGE_COMPOSITION', composition, label: `${done.length} image(s)` });
    setNotice(state.analysis.source === 'video'
      ? 'Vehicle composition updated from the analysed images. Speeds, volumes and conflicts still come from the selected video — still images cannot measure them.'
      : 'Vehicle composition updated from the analysed images. Speeds, volumes, TTC and wait times need a video (still images cannot measure motion), so those dashboard values stay empty.');
  }

  function updateActiveLine(line) {
    if (activeVideo) dispatch({ type: 'UPDATE_VIDEO', id: activeVideo.id, patch: { line } });
  }

  function applyLineToAll() {
    if (!activeVideo) return;
    ai.videos.filter(v => v.status === 'pending' || v.status === 'failed' || v.status === 'invalid')
      .forEach(v => dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: { line: { ...activeVideo.line }, autoLine: !!activeVideo.autoLine } }));
  }

  const queue = isVideo ? ai.videos : ai.images;
  const pendingCount = queue.filter(i => i.status === 'pending' || i.status === 'failed').length;
  const inFlight = ai.videos.filter(v => ['uploading', 'queued', 'processing'].includes(v.status)).length;
  const acceptTypes = isVideo ? VIDEO_EXT.join(',') : IMAGE_EXT.join(',');
  const canApply = isVideo ? !!activeVideo?.results : ai.images.some(i => i.status === 'done');
  const runLabel = isVideo
    ? (pendingCount ? `Start video analysis (${pendingCount})` : activeVideo?.status === 'completed' ? 'Re-analyse selected video' : 'Start video analysis')
    : (pendingCount ? `Analyze ${pendingCount} image${pendingCount > 1 ? 's' : ''} with YOLOv8` : activeImage?.status === 'done' ? 'Re-analyse selected image' : 'Analyze with YOLOv8');
  const canRun = !busy && (pendingCount > 0 || (isVideo ? activeVideo?.status === 'completed' : activeImage?.status === 'done'));

  return (
    <>
      <div className="page-header">
        <div className="page-title-group">
          <h1>YOLOv8 Vision Detection Studio</h1>
          <div className="page-subtitle">Upload traffic intersection photography or video streams for real-time computer vision analysis & ML diagnostics</div>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button className="btn btn-emerald btn-sm" onClick={loadSampleImage} disabled={busy}>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/></svg>
            1-Click Sample Image
          </button>
          <button className="btn btn-secondary btn-sm" onClick={loadSampleVideo} disabled={busy}>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polygon points="5 3 19 12 5 21 5 3"/></svg>
            1-Click Sample Video
          </button>
          <button className="btn btn-primary btn-sm" onClick={applyToDashboard} disabled={!canApply}>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="20 6 9 17 4 12"/></svg>
            {isVideo ? 'Use Selected Video for Dashboard' : 'Sync Composition with Dashboard'}
          </button>
        </div>
      </div>

      <div className="grid g3">
        {/* Controls & Upload */}
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="card-title">
            <span>Source Media</span>
            <span className={`badge ${serverStatus === 'online' ? 'badge-emerald' : 'badge-rose'}`}>{serverStatus === 'online' ? 'Backend Ready' : 'Backend Offline'}</span>
          </div>

          <div style={{ display: 'flex', gap: 8, background: '#f1f5f9', padding: 4, borderRadius: 'var(--radius-md)', border: '1px solid var(--border-subtle)' }}>
            <button className={`btn btn-sm ${!isVideo ? 'btn-primary' : 'btn-secondary'}`} style={{ flex: 1 }} onClick={() => setAi({ kind: 'image' })}>Image Mode</button>
            <button className={`btn btn-sm ${isVideo ? 'btn-primary' : 'btn-secondary'}`} style={{ flex: 1 }} onClick={() => setAi({ kind: 'video' })}>Video Mode</button>
          </div>

          <div className={`dropzone ${dragover ? 'dragover' : ''}`}
            onClick={() => fileInputRef.current?.click()}
            onDragOver={e => { e.preventDefault(); setDragover(true); }}
            onDragLeave={() => setDragover(false)}
            onDrop={e => { e.preventDefault(); setDragover(false); handleFiles(e.dataTransfer.files); }}>
            <input ref={fileInputRef} type="file" hidden multiple accept={acceptTypes} onChange={e => { handleFiles(e.target.files); e.target.value = ''; }} />
            <input ref={replaceInputRef} type="file" hidden accept={acceptTypes} onChange={onReplaceChosen} />
            <div className="dropzone-icon">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
            </div>
            <div>
              <div style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-main)' }}>Click or drag & drop {isVideo ? 'videos' : 'images'} (several at once)</div>
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 4 }}>
                {isVideo ? `MP4, MOV, AVI, MKV, WebM · up to ${MAX_VIDEO_MB} MB / 10 min each` : `JPG, PNG, WebP, BMP · up to ${MAX_IMAGE_MB} MB each`}
              </div>
            </div>
          </div>

          {/* Queue */}
          {queue.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 280, overflowY: 'auto' }}>
              {queue.map(item => {
                const active = item.id === (isVideo ? ai.activeVideoId : ai.activeImageId);
                const locked = ['uploading', 'queued', 'processing', 'analyzing'].includes(item.status);
                return (
                  <div key={item.id} onClick={() => setAi(isVideo ? { activeVideoId: item.id } : { activeImageId: item.id })}
                    style={{ display: 'flex', gap: 8, alignItems: 'center', padding: 6, borderRadius: 8, cursor: 'pointer',
                      border: `1px solid ${active ? 'var(--blue)' : 'var(--border-subtle)'}`, background: active ? 'var(--blue-subtle, #eff6ff)' : '#fff' }}>
                    {!isVideo && item.url
                      ? <img src={item.url} alt="" style={{ width: 44, height: 32, objectFit: 'cover', borderRadius: 4 }} />
                      : <div style={{ width: 44, height: 32, borderRadius: 4, background: '#0f172a', color: '#fff', fontSize: 10, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{isVideo ? '▶' : '?'}</div>}
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: 11.5, fontWeight: 700, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={item.name}>{item.name}</div>
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 2 }}>
                        <span className={`badge ${STATUS_BADGE[item.status] || 'badge-blue'}`} style={{ fontSize: 9.5, padding: '1px 6px' }}>
                          {item.statusInfo?.stage === 'calibrating' ? 'calibrating' : item.status}
                        </span>
                        {isVideo && ['queued', 'processing'].includes(item.status) && <span style={{ fontSize: 10.5, fontFamily: 'var(--font-mono)' }}>{fmt(item.progress, 0)}%</span>}
                        {!isVideo && item.status === 'done' && <span style={{ fontSize: 10.5 }}>{item.detections.length} objects</span>}
                        {isVideo && item.status === 'completed' && <span style={{ fontSize: 10.5 }}>{item.results?.counts?.total_vehicles ?? 0} veh · {item.results?.counts?.total_pedestrians ?? 0} ped</span>}
                      </div>
                      {isVideo && ['queued', 'processing'].includes(item.status) && (
                        <div style={{ height: 4, background: '#e2e8f0', borderRadius: 3, overflow: 'hidden', marginTop: 3 }}>
                          <div style={{ height: '100%', width: `${item.progress || 0}%`, background: 'linear-gradient(90deg,var(--blue),var(--indigo))', transition: 'width 0.4s ease' }} />
                        </div>
                      )}
                      {item.error && <div style={{ fontSize: 10.5, color: 'var(--rose)', marginTop: 2 }}>{item.error}</div>}
                    </div>
                    <button className="btn btn-sm btn-secondary" title="Replace file" disabled={locked} style={{ padding: '2px 6px', fontSize: 11 }}
                      onClick={e => { e.stopPropagation(); startReplace(item.id); }}>↻</button>
                    <button className="btn btn-sm btn-secondary" title={locked ? 'Cannot remove while processing' : 'Remove'} disabled={locked} style={{ padding: '2px 6px', fontSize: 11 }}
                      onClick={e => { e.stopPropagation(); isVideo ? removeVideo(item.id) : removeImage(item.id); }}>✕</button>
                  </div>
                );
              })}
            </div>
          )}

          <div className="input-label">
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>Confidence Threshold</span>
              <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--blue)', fontWeight: 700 }}>{ai.confidence}%</span>
            </div>
            <input type="range" min="10" max="90" value={ai.confidence} onChange={e => setAi({ confidence: Number(e.target.value) })} />
          </div>

          {isVideo && (
            <div style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 'var(--radius-md)', padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                  <span style={{ fontSize: 12, fontWeight: 700, display: 'flex', alignItems: 'center', gap: 5 }}>
                    <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#f59e0b', display: 'inline-block' }}></span>TTC Conflict Threshold
                  </span>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 12, fontWeight: 700, color: ai.autoTtc ? '#8b5cf6' : '#d97706' }}>
                    {ai.autoTtc ? '⚡ Auto-Calibrate' : `${ai.ttcThreshold.toFixed(1)}s`}
                  </span>
                </div>
                <input type="range" min="0.5" max="5.0" step="0.1" value={ai.ttcThreshold} disabled={ai.autoTtc}
                  onChange={e => setAi({ ttcThreshold: Number(e.target.value) })} style={{ opacity: ai.autoTtc ? 0.45 : 1, width: '100%' }} />
                <div style={{ display: 'flex', gap: 4, marginTop: 6, flexWrap: 'wrap' }}>
                  {[['Near-miss', 1.5], ['Standard', 2.5], ['Cautious', 3.5]].map(([n, v]) => (
                    <button key={v} type="button" className={`btn btn-sm ${!ai.autoTtc && ai.ttcThreshold === v ? 'btn-primary' : 'btn-secondary'}`} style={{ padding: '2px 7px', fontSize: 10.5 }}
                      onClick={() => setAi({ autoTtc: false, ttcThreshold: v })}>{n} ({v}s)</button>
                  ))}
                  <button type="button" className={`btn btn-sm ${ai.autoTtc ? 'btn-indigo' : 'btn-secondary'}`} style={{ padding: '2px 7px', fontSize: 10.5, marginLeft: 'auto' }}
                    onClick={() => setAi({ autoTtc: !ai.autoTtc })}>⚡ {ai.autoTtc ? 'Using Auto' : 'Auto-Calibrate'}</button>
                </div>
                <div style={{ fontSize: 10.5, color: '#64748b', marginTop: 4 }}>A conflict is a pair of road users on a collision course whose time-to-collision drops below this threshold. Each pair is counted once.</div>
              </div>

              <div style={{ borderTop: '1px dashed #cbd5e1', paddingTop: 10, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <label className="input-label" style={{ gridColumn: 'span 2', margin: 0 }}>
                  <span>Ground scale (m per pixel) — optional</span>
                  <input className="input-field" type="number" min="0" step="0.001" placeholder="blank = auto perspective calibration"
                    value={ai.pixelToMeter} onChange={e => setAi({ pixelToMeter: e.target.value })} />
                </label>
                <label className="input-label" style={{ margin: 0 }}>
                  <span>Speed limit (km/h)</span>
                  <input className="input-field" type="number" min="5" max="150" value={ai.speedLimit} onChange={e => setAi({ speedLimit: Number(e.target.value) || 30 })} />
                </label>
                <label className="input-label" style={{ margin: 0 }}>
                  <span>Volume interval (s)</span>
                  <select className="input-field" value={ai.volumeInterval} onChange={e => setAi({ volumeInterval: Number(e.target.value) })}>
                    {[5, 10, 15, 30, 60, 300, 900].map(v => <option key={v} value={v}>{v >= 60 ? `${v / 60} min` : `${v} s`}</option>)}
                  </select>
                </label>
                <div style={{ gridColumn: 'span 2', fontSize: 10.5, color: '#64748b' }}>
                  Without a measured scale, speeds use a perspective model self-calibrated from car widths (≈1.75 m); measure a known distance on the road for best accuracy.
                  These settings apply to videos when they are submitted.
                </div>
              </div>
            </div>
          )}

          <button className="btn btn-primary" onClick={runAnalysis} disabled={!canRun}>
            {busy ? (
              <><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ animation: 'spin 1s linear infinite' }}><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>{isVideo ? 'Uploading…' : 'Processing Inference...'}</>
            ) : (
              <><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><polygon points="10 8 16 12 10 16 10 8"/></svg>{runLabel}</>
            )}
          </button>
          {isVideo && inFlight > 0 && <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{inFlight} video(s) processing on the server — progress keeps updating if you switch pages.</div>}

          {(notice || ai.error) && (
            <div style={{ fontSize: 12, color: ai.error ? 'var(--rose)' : 'var(--text-main)', padding: 10, background: ai.error ? 'var(--rose-subtle)' : '#f1f5f9', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-sm)' }}>{ai.error || notice}</div>
          )}
        </div>

        {/* Visual Detection Viewport */}
        <div className="card" style={{ gridColumn: 'span 2', display: 'flex', flexDirection: 'column' }}>
          <div className="card-title">
            <span>Visual Detection Viewport{isVideo && activeVideo ? ` · ${activeVideo.name}` : !isVideo && activeImage ? ` · ${activeImage.name}` : ''}</span>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              {!isVideo && activeImage?.detections?.length > 0 && (
                <button className={`btn btn-sm ${showOverlayHeatmap ? 'btn-rose' : 'btn-secondary'}`} style={{ padding: '4px 10px', fontSize: 11 }} onClick={() => setShowOverlayHeatmap(!showOverlayHeatmap)}>
                  {showOverlayHeatmap ? '🔥 Hide Camera Heatmap' : '🔥 Show Camera Heatmap'}
                </button>
              )}
              {!isVideo && activeImage?.inferenceMs != null && <span className="badge badge-indigo">Model: {fmt(activeImage.inferenceMs, 0)} ms</span>}
              {!isVideo && activeImage?.status === 'done' && <span className="badge badge-emerald">Inference Complete</span>}
              {isVideo && activeVideo && <span className={`badge ${STATUS_BADGE[activeVideo.status]}`}>{activeVideo.status}</span>}
            </div>
          </div>

          <div className="preview-stage" style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: 360 }}>
            {isVideo ? (
              !activeVideo ? (
                <div style={{ textAlign: 'center', color: '#94a3b8', padding: 40 }}>
                  <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" style={{ marginBottom: 12, opacity: 0.6 }}><rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><polyline points="10 9 15 12 10 15 10 9"/></svg>
                  <p style={{ fontSize: 14 }}>Upload one or more traffic videos (or click <b>“1-Click Sample Video”</b>), place the counting line, then start the analysis.</p>
                </div>
              ) : activeVideo.status === 'invalid' ? (
                <div style={{ color: 'var(--rose)', padding: 30, textAlign: 'center' }}>This file was rejected: {activeVideo.error}</div>
              ) : activeVideo.status === 'completed' && activeVideo.annotatedUrl && ai.videoViewMode === 'annotated' ? (
                <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: 'rgba(15,23,42,0.7)', padding: '8px 12px', borderRadius: 'var(--radius-sm)', border: '1px solid rgba(16,185,129,0.3)', flexWrap: 'wrap', gap: 8 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span className="status-dot online"></span>
                      <span style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--emerald)' }}>YOLOv8 Detection & Tracking Stream</span>
                      <span className="badge badge-emerald" style={{ fontSize: 10.5 }}>Boxes + IDs + Speeds</span>
                    </div>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button className="btn btn-sm btn-primary" onClick={() => setAi({ videoViewMode: 'annotated' })}>Annotated Stream</button>
                      <button className="btn btn-sm btn-secondary" onClick={() => setAi({ videoViewMode: 'original' })}>Raw Video</button>
                      <a href={activeVideo.annotatedUrl} download={`annotated_${activeVideo.name}`} className="btn btn-sm btn-secondary" style={{ textDecoration: 'none' }}>Download MP4</a>
                    </div>
                  </div>
                  <video key={activeVideo.annotatedUrl} src={activeVideo.annotatedUrl} controls autoPlay loop muted playsInline
                    style={{ maxHeight: 480, width: '100%', borderRadius: 'var(--radius-md)', boxShadow: '0 10px 30px rgba(0,0,0,0.5)', border: '1px solid rgba(255,255,255,0.08)' }} />
                </div>
              ) : activeVideo.status === 'completed' ? (
                <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: 'rgba(15,23,42,0.7)', padding: '8px 12px', borderRadius: 'var(--radius-sm)' }}>
                    <span style={{ fontSize: 12.5, color: '#ffffff' }}>Raw source video with the counting line used</span>
                    <button className="btn btn-sm btn-primary" onClick={() => setAi({ videoViewMode: 'annotated' })}>Switch to Annotated Stream</button>
                  </div>
                  <div style={{ position: 'relative', width: '100%' }}>
                    <video src={activeVideo.url} controls style={{ maxHeight: 480, width: '100%', display: 'block' }}
                      onLoadedMetadata={e => dispatch({ type: 'UPDATE_VIDEO', id: activeVideo.id, patch: { videoSize: { w: e.currentTarget.videoWidth, h: e.currentTarget.videoHeight } } })} />
                    <LineOverlay line={activeVideo.results?.calibration?.line || activeVideo.line} size={activeVideo.videoSize} />
                  </div>
                </div>
              ) : (
                <>
                  <CountingLineEditor
                    videoUrl={activeVideo.url}
                    line={activeVideo.line}
                    onChange={updateActiveLine}
                    onVideoSize={s => dispatch({ type: 'UPDATE_VIDEO', id: activeVideo.id, patch: { videoSize: s } })}
                    disabled={['uploading', 'queued', 'processing'].includes(activeVideo.status)}
                    onApplyAll={applyLineToAll}
                    autoLine={!!activeVideo.autoLine}
                    onToggleAuto={() => dispatch({ type: 'UPDATE_VIDEO', id: activeVideo.id, patch: { autoLine: !activeVideo.autoLine } })}
                    queueSize={ai.videos.length}
                  />
                  {['uploading', 'queued', 'processing'].includes(activeVideo.status) && (
                    <div style={{ width: '100%', marginTop: 10 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--text-muted)', marginBottom: 5 }}>
                        <span>{activeVideo.pollErrors > 2 ? 'Server busy, reconnecting…'
                          : activeVideo.status === 'uploading' ? 'Uploading…'
                          : activeVideo.status === 'queued' ? 'Waiting for the previous video to finish…'
                          : activeVideo.statusInfo?.stage === 'calibrating' ? `Calibrating camera… ${fmt(activeVideo.statusInfo?.calibration_progress || 0, 0)}%`
                          : `Frame ${activeVideo.statusInfo?.current_frame || 0} / ${activeVideo.statusInfo?.total_frames || '?'}`}</span>
                        <span>{fmt(activeVideo.progress, 1)}%{activeVideo.statusInfo?.eta_seconds != null ? ` · ETA ${Math.round(activeVideo.statusInfo.eta_seconds)} s` : ''}</span>
                      </div>
                      <div style={{ height: 6, background: '#e2e8f0', borderRadius: 4, overflow: 'hidden' }}>
                        <div style={{ height: '100%', width: `${activeVideo.progress || 0}%`, background: 'linear-gradient(90deg,var(--blue),var(--indigo))', borderRadius: 4, transition: 'width 0.4s ease' }}></div>
                      </div>
                    </div>
                  )}
                </>
              )
            ) : activeImage ? (
              activeImage.status === 'invalid'
                ? <div style={{ color: 'var(--rose)', padding: 30, textAlign: 'center' }}>This file was rejected: {activeImage.error}</div>
                : <DetectionCanvas item={activeImage} showHeatmap={showOverlayHeatmap} />
            ) : (
              <div style={{ textAlign: 'center', color: '#94a3b8', padding: 40 }}>
                <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" style={{ marginBottom: 12, opacity: 0.6 }}><rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/></svg>
                <p style={{ fontSize: 14 }}>Upload one or more frames or click <b>“1-Click Sample Image”</b> to preview YOLO bounding boxes</p>
              </div>
            )}
          </div>

          {/* Result badges */}
          {isVideo && activeVideo?.status === 'completed' && activeVideo.results && (() => {
            const r = activeVideo.results;
            const cnt = r.counts || {};
            const dl = cnt.direction_labels || {};
            return (
              <div style={{ marginTop: 16, display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
                <span className="badge badge-emerald">Vehicles crossed: <b>{cnt.total_vehicles}</b></span>
                <span className="badge badge-blue">Unique pedestrians: <b>{cnt.total_pedestrians}</b></span>
                <span className="badge badge-indigo">Duration: <b>{fmt(r.video_metadata?.duration_seconds, 1)} s</b></span>
                <span className="badge badge-amber">Processed in: <b>{fmt(r.processing_time_sec, 1)} s</b></span>
                {Object.entries(cnt.class_counts || {}).map(([k, v]) => <span key={k} className="badge badge-rose">{canonicalName(k)}: <b>{v}</b></span>)}
                {Object.entries(cnt.direction_counts || {}).map(([k, v]) => <span key={k} className="badge badge-cyan">{k} ({dl[k] || ''}): <b>{v}</b></span>)}
              </div>
            );
          })()}
          {!isVideo && activeImage?.status === 'done' && (
            <div style={{ marginTop: 16, display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
              <span className="badge badge-blue">Detections in this image: <b>{activeImage.detections.length}</b></span>
              {ALL_CLASSES.map(cls => {
                const n = countByClass(activeImage.detections)[cls];
                return n ? <span key={cls} className="badge badge-indigo">{cls}: <b>{n}</b></span> : null;
              })}
              {activeImage.postprocessing?.riders_suppressed > 0 && <span className="badge badge-amber">Riders merged into their bike: {activeImage.postprocessing.riders_suppressed}</span>}
            </div>
          )}

          {/* Multi-video summary */}
          {isVideo && ai.videos.filter(v => v.status === 'completed').length > 1 && (
            <div style={{ marginTop: 16, overflowX: 'auto' }}>
              <table className="data-table" style={{ width: '100%', fontSize: 12 }}>
                <thead><tr><th>Video</th><th>Line</th><th>Vehicles crossed</th><th>Unique ped.</th><th>Avg speed</th><th>Conflicts</th><th>PSI</th><th></th></tr></thead>
                <tbody>
                  {ai.videos.filter(v => v.status === 'completed').map(v => {
                    const r = v.results;
                    return (
                      <tr key={v.id} style={{ fontWeight: r.job_id === state.analysis.jobId ? 700 : 400 }}>
                        <td>{v.name}</td>
                        <td>{r.calibration?.line?.orientation}</td>
                        <td>{r.counts.total_vehicles}</td>
                        <td>{r.counts.total_pedestrians}</td>
                        <td>{fmt(r.speed_analytics.avg_speed_kmh)} km/h</td>
                        <td>{r.conflict_analytics.total_conflicts}</td>
                        <td>{fmt(r.safety_indices.PSI, 1)}</td>
                        <td>{r.job_id === state.analysis.jobId
                          ? <span className="badge badge-emerald">on dashboard</span>
                          : <button className="btn btn-sm btn-secondary" onClick={() => { setAi({ activeVideoId: v.id }); dispatch({ type: 'APPLY_VIDEO_RESULTS', results: r }); }}>Use</button>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <MlDiagnostics
        detections={!isVideo && activeImage ? activeImage.detections : []}
        imageSize={!isVideo && activeImage ? { width: activeImage.width, height: activeImage.height } : null}
        onToggleOverlayHeatmap={() => setShowOverlayHeatmap(prev => !prev)}
        overlayActive={showOverlayHeatmap}
      />

      {isVideo && activeVideo?.status === 'completed' && activeVideo.results?.safety_indices && (
        <VideoSafetyResults results={activeVideo.results} />
      )}
    </>
  );
}
