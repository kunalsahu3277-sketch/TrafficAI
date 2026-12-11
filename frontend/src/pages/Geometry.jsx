import { useRef, useState } from 'react';
import * as api from '../services/api';

const IMAGE_EXT = ['.jpg', '.jpeg', '.png', '.webp', '.bmp'];
const MAX_MB = 25;

export default function Geometry() {
  const inputRef = useRef(null);
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState('');
  const [scale, setScale] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);
  const [showAnnotated, setShowAnnotated] = useState(true);

  function choose(f) {
    if (!f) return;
    const ext = (f.name.match(/\.[^.]+$/)?.[0] || '').toLowerCase();
    if (!IMAGE_EXT.includes(ext)) { setError(`Unsupported file type ${ext || '(none)'} — use ${IMAGE_EXT.join(', ')}.`); return; }
    if (f.size > MAX_MB * 1024 * 1024) { setError(`Image is larger than ${MAX_MB} MB.`); return; }
    const url = URL.createObjectURL(f);
    const img = new Image();
    img.onload = () => {
      if (preview) URL.revokeObjectURL(preview);
      setFile(f); setPreview(url); setResult(null); setError('');
    };
    img.onerror = () => { URL.revokeObjectURL(url); setError('The file could not be decoded as an image (corrupt or unsupported).'); };
    img.src = url;
  }

  function remove() {
    if (preview) URL.revokeObjectURL(preview);
    setFile(null); setPreview(''); setResult(null); setError('');
  }

  async function analyze() {
    if (!file) return;
    setBusy(true); setError('');
    try {
      const p2m = parseFloat(scale);
      const r = await api.analyzeGeometry(file, Number.isFinite(p2m) && p2m > 0 ? p2m : null);
      setResult(r); setShowAnnotated(true);
    } catch (e) {
      setError(`Analysis failed: ${e.message}`);
    } finally {
      setBusy(false);
    }
  }

  const axisLabel = i => ['Axis A (blue)', 'Axis B (green)', 'Axis C (red)', 'Axis D (cyan)'][i] || `Axis ${i + 1}`;

  return (
    <>
      <div className="page-header">
        <div className="page-title-group">
          <h1>Intersection Geometry</h1>
          <div className="page-subtitle">Schematic layout, approach lane allocation, and turning movement topology</div>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <input ref={inputRef} type="file" hidden accept={IMAGE_EXT.join(',')} onChange={e => { choose(e.target.files?.[0]); e.target.value = ''; }} />
          <button className="btn btn-secondary btn-sm" onClick={() => inputRef.current?.click()} disabled={busy}>{file ? 'Replace Image' : 'Upload Intersection Image'}</button>
          {file && <button className="btn btn-secondary btn-sm" onClick={remove} disabled={busy}>Remove</button>}
          <button className="btn btn-primary btn-sm" onClick={analyze} disabled={!file || busy}>{busy ? 'Analyzing…' : 'Analyze Intersection'}</button>
        </div>
      </div>

      {(file || error) && (
        <div className="grid g2" style={{ marginBottom: 24 }}>
          <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div className="card-title">
              <span>{result && showAnnotated ? 'Detected markings, axes & road users' : 'Uploaded intersection image'}</span>
              {result?.annotated_image && (
                <button className="btn btn-sm btn-secondary" style={{ padding: '2px 8px', fontSize: 11 }} onClick={() => setShowAnnotated(!showAnnotated)}>
                  {showAnnotated ? 'Show original' : 'Show analysis overlay'}
                </button>
              )}
            </div>
            {preview && <img alt="intersection" src={result && showAnnotated && result.annotated_image ? result.annotated_image : preview}
              style={{ width: '100%', maxHeight: 420, objectFit: 'contain', borderRadius: 'var(--radius-md)', background: '#030712' }} />}
            {file && <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{file.name} · {(file.size / 1024).toFixed(0)} KB</div>}
            <label className="input-label" style={{ margin: 0 }}>
              <span>Ground scale (m per pixel) — optional, for marking lengths in metres</span>
              <input className="input-field" type="number" min="0" step="0.001" value={scale} placeholder="leave blank to report pixels only" onChange={e => setScale(e.target.value)} />
            </label>
            {error && <div style={{ fontSize: 12, color: 'var(--rose)', padding: 10, background: 'var(--rose-subtle)', border: '1px solid var(--rose-border)', borderRadius: 'var(--radius-sm)' }}>{error}</div>}
          </div>

          <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="card-title">
              <span>Measured from image</span>
              {result && <span className="badge badge-cyan">{result.layout}</span>}
            </div>
            {!result ? (
              <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                {busy ? 'Running marking extraction and YOLOv8 detection…' : 'Press “Analyze Intersection” to extract road-marking axes, arms, crosswalk candidates and road users from this image.'}
              </p>
            ) : (
              <>
                <table className="data-table">
                  <tbody>
                    {result.evidence && !result.evidence.sufficient && (
                      <tr><td colSpan={2} style={{ color: 'var(--amber)' }}>Not enough road-marking evidence for a layout estimate (marking length {result.evidence.marking_length_over_diagonal}× image diagonal, needs ≥ {result.evidence.required_length_over_diagonal}×). Use an overhead or high-angle view of the junction.</td></tr>
                    )}
                    <tr><td>Image size</td><td>{result.image_size.width} × {result.image_size.height} px</td></tr>
                    <tr><td>Marking line segments</td><td>{result.line_segments} ({result.marking_pixels_pct}% of pixels are marking-coloured)</td></tr>
                    <tr><td>Total marking length</td><td>{Math.round(result.total_marking_length_px).toLocaleString()} px{result.total_marking_length_m != null ? ` ≈ ${result.total_marking_length_m} m` : ''}</td></tr>
                    <tr><td>Dominant road axes</td><td>{result.dominant_axes.length ? result.dominant_axes.map((a, i) => `${axisLabel(i)}: ${a.angle_deg}° (${Math.round(a.share * 100)}%)`).join(' · ') : 'none found'}</td></tr>
                    <tr><td>Axis crossing angle</td><td>{result.axis_crossing_angle_deg != null ? `${result.axis_crossing_angle_deg}°` : '—'}</td></tr>
                    <tr><td>Estimated arms</td><td>{result.estimated_arms ?? 'not determined'}{result.arms?.length ? ` (${result.arms.map(a => `${axisLabel(a.axis).split(' (')[0]} ${a.side}`).join(', ')})` : ''}</td></tr>
                    <tr><td>Junction point</td><td>{result.junction_point_px ? `(${result.junction_point_px[0]}, ${result.junction_point_px[1]}) px` : 'not determined'}</td></tr>
                    <tr><td>Crosswalk candidates</td><td>{result.crosswalk_candidates.length ? result.crosswalk_candidates.map(c => `${c.stripes} stripes`).join(', ') : 'none detected'}</td></tr>
                    <tr><td>Road users (YOLOv8)</td><td>{result.road_user_total ? Object.entries(result.road_users).map(([k, v]) => `${k}: ${v}`).join(' · ') : 'none detected'}</td></tr>
                  </tbody>
                </table>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.5 }}>
                  <b>Method:</b> {result.method}
                  <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{result.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
                </div>
              </>
            )}
          </div>
        </div>
      )}

      <div className="grid g2" style={{ marginBottom: 24 }}>
        <div className="card" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: 380, background: '#030712' }}>
          <svg viewBox="0 0 400 400" style={{ width: '100%', maxWidth: 380, height: 'auto' }}>
            <rect x="150" y="0" width="100" height="400" fill="#1e293b"/>
            <rect x="0" y="150" width="400" height="100" fill="#1e293b"/>
            <rect x="150" y="150" width="100" height="100" fill="#0f172a"/>
            <line x1="200" y1="0" x2="200" y2="150" stroke="#f8fafc" strokeWidth="2" strokeDasharray="8 8"/>
            <line x1="200" y1="250" x2="200" y2="400" stroke="#f8fafc" strokeWidth="2" strokeDasharray="8 8"/>
            <line x1="0" y1="200" x2="150" y2="200" stroke="#f8fafc" strokeWidth="2" strokeDasharray="8 8"/>
            <line x1="250" y1="200" x2="400" y2="200" stroke="#f8fafc" strokeWidth="2" strokeDasharray="8 8"/>
            <line x1="150" y1="140" x2="250" y2="140" stroke="#ffffff" strokeWidth="6" strokeDasharray="6 6"/>
            <line x1="150" y1="260" x2="250" y2="260" stroke="#ffffff" strokeWidth="6" strokeDasharray="6 6"/>
            <line x1="140" y1="150" x2="140" y2="250" stroke="#ffffff" strokeWidth="6" strokeDasharray="6 6"/>
            <line x1="260" y1="150" x2="260" y2="250" stroke="#ffffff" strokeWidth="6" strokeDasharray="6 6"/>
            <text x="200" y="30" fill="#94a3b8" fontSize="12" fontWeight="700" textAnchor="middle">NORTH ARM</text>
            <text x="200" y="380" fill="#94a3b8" fontSize="12" fontWeight="700" textAnchor="middle">SOUTH ARM</text>
            <text x="40" y="205" fill="#94a3b8" fontSize="12" fontWeight="700" textAnchor="middle">WEST</text>
            <text x="360" y="205" fill="#94a3b8" fontSize="12" fontWeight="700" textAnchor="middle">EAST</text>
          </svg>
        </div>

        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="card-title">
            <span>Geometric Attributes</span>
            <span className="badge badge-cyan">4-Arm Signalized</span>
          </div>
          <table className="data-table">
            <thead>
              <tr><th>Approach</th><th>Carriageway</th><th>Lanes</th><th>Ped Phase</th></tr>
            </thead>
            <tbody>
              <tr><td>North (Primary)</td><td>7.30 m</td><td>2 (Divided)</td><td><span className="badge badge-emerald">Yes (18s)</span></td></tr>
              <tr><td>South (Primary)</td><td>7.30 m</td><td>2 (Divided)</td><td><span className="badge badge-emerald">Yes (18s)</span></td></tr>
              <tr><td>East (Cross)</td><td>6.50 m</td><td>2 (Undivided)</td><td><span className="badge badge-emerald">Yes (14s)</span></td></tr>
              <tr><td>West (Cross)</td><td>6.50 m</td><td>2 (Undivided)</td><td><span className="badge badge-emerald">Yes (14s)</span></td></tr>
            </tbody>
          </table>
          <p style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 'auto' }}>
            Design Speed: <b>30 km/h</b> · Cycle Time: <b>90s</b> · Median Refuge Width: <b>1.2m</b>
            <br /><i>Reference design schematic (survey/design values entered for the study site) — not measured from video or images.</i>
          </p>
        </div>
      </div>
    </>
  );
}
