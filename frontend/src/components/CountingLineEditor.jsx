import { useEffect, useRef, useState } from 'react';
import { DEFAULT_LINE } from '../context/AppContext';

// Interactive counting-line editor drawn over the first frames of a video, shown *before*
// detection starts. Coordinates are normalised (0-1) so they map 1:1 onto the backend's
// line_x1..line_y2 form fields; thickness is in source-video pixels (the backend's dead band).
//
// Backend crossing rule (backend/services/counting.py): an object is counted once per track,
// when its bottom-centre anchor moves from one side of the band to the other within the
// segment's extent. Objects that only touch or ride along the band are not counted.

const clamp01 = v => Math.min(1, Math.max(0, v));

export function defaultThickness(w, h) {
  if (!w || !h) return 12;
  return Math.max(6, Math.round(Math.min(w, h) * 0.025));
}

export function lineOrientation(l) {
  return Math.abs(l.x2 - l.x1) >= Math.abs(l.y2 - l.y1) ? 'horizontal' : 'vertical';
}

export function directionLabels(l) {
  return lineOrientation(l) === 'horizontal'
    ? ['top → bottom', 'bottom → top']
    : ['left → right', 'right → left'];
}

// Static overlay (no interaction) — used on the raw-video view after submission
export function LineOverlay({ line, size }) {
  if (!size?.w) return null;
  const { w, h } = size;
  const th = line.thickness || line.thickness_px || defaultThickness(w, h);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none"
      style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none' }}>
      <line x1={line.x1 * w} y1={line.y1 * h} x2={line.x2 * w} y2={line.y2 * h} stroke="rgba(239,68,68,0.25)" strokeWidth={th} />
      <line x1={line.x1 * w} y1={line.y1 * h} x2={line.x2 * w} y2={line.y2 * h} stroke="#ef4444" strokeWidth={Math.max(2, w / 400)} strokeDasharray={`${w / 80} ${w / 160}`} />
    </svg>
  );
}

export default function CountingLineEditor({ videoUrl, line, onChange, onVideoSize, disabled = false, onApplyAll, queueSize = 1, autoLine = false, onToggleAuto }) {
  const videoRef = useRef(null);
  const svgRef = useRef(null);
  const dragRef = useRef(null);
  const [size, setSize] = useState(null);
  const [duration, setDuration] = useState(0);
  const [time, setTime] = useState(0);
  const [loadError, setLoadError] = useState('');

  useEffect(() => { setSize(null); setLoadError(''); setTime(0); }, [videoUrl]);

  function onMeta(e) {
    const v = e.currentTarget;
    const s = { w: v.videoWidth, h: v.videoHeight };
    setSize(s);
    setDuration(v.duration || 0);
    // first decodable frame rather than a black frame at t=0
    try { v.currentTime = Math.min(0.1, (v.duration || 1) / 2); } catch { /* ignore */ }
    onVideoSize?.(s);
  }

  function seek(t) {
    setTime(t);
    if (videoRef.current) videoRef.current.currentTime = t;
  }

  const w = size?.w || 1280, h = size?.h || 720;
  const th = line.thickness || defaultThickness(w, h);
  const update = patch => {
    const next = { ...line, ...patch };
    next.orientation = lineOrientation(next);
    onChange(next);
  };

  function toNorm(evt) {
    const r = svgRef.current.getBoundingClientRect();
    return { x: clamp01((evt.clientX - r.left) / r.width), y: clamp01((evt.clientY - r.top) / r.height) };
  }

  function startDrag(kind, evt) {
    if (disabled) return;
    evt.preventDefault();
    evt.stopPropagation();
    svgRef.current.setPointerCapture?.(evt.pointerId);
    dragRef.current = { kind, start: toNorm(evt), line: { ...line } };
  }

  function onMove(evt) {
    const d = dragRef.current;
    if (!d) return;
    const p = toNorm(evt);
    if (d.kind === 'p1') update({ x1: p.x, y1: p.y });
    else if (d.kind === 'p2') update({ x2: p.x, y2: p.y });
    else {
      // translate whole line, keeping both endpoints inside the frame
      let dx = p.x - d.start.x, dy = p.y - d.start.y;
      const L = d.line;
      dx = Math.min(1 - Math.max(L.x1, L.x2), Math.max(-Math.min(L.x1, L.x2), dx));
      dy = Math.min(1 - Math.max(L.y1, L.y2), Math.max(-Math.min(L.y1, L.y2), dy));
      update({ x1: L.x1 + dx, y1: L.y1 + dy, x2: L.x2 + dx, y2: L.y2 + dy });
    }
  }

  function endDrag() { dragRef.current = null; }

  const preset = o => {
    if (o === 'horizontal') update({ x1: 0, x2: 1, y1: 0.58, y2: 0.58 });
    else update({ x1: 0.5, x2: 0.5, y1: 0, y2: 1 });
  };

  const P1 = { x: line.x1 * w, y: line.y1 * h }, P2 = { x: line.x2 * w, y: line.y2 * h };
  const handleR = Math.max(8, w / 90);
  const [dirA, dirB] = directionLabels(line);
  const lenPx = Math.hypot(P2.x - P1.x, P2.y - P1.y);

  return (
    <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ position: 'relative', width: '100%', borderRadius: 'var(--radius-md)', overflow: 'hidden', background: '#000', touchAction: 'none' }}>
        <video ref={videoRef} src={videoUrl} muted playsInline preload="auto"
          onLoadedMetadata={onMeta}
          onError={() => setLoadError('This browser cannot decode the video for preview. The server may still be able to process it; the line can be set with the presets.')}
          style={{ width: '100%', display: 'block', maxHeight: 480, objectFit: 'contain' }} />
        {size && (
          <svg ref={svgRef} viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none"
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', cursor: disabled ? 'default' : 'crosshair' }}
            onPointerMove={onMove} onPointerUp={endDrag} onPointerLeave={endDrag}>
            {/* dead band (thickness): crossing is only registered once the anchor leaves it on the other side */}
            <line x1={P1.x} y1={P1.y} x2={P2.x} y2={P2.y} stroke="rgba(239,68,68,0.28)" strokeWidth={th} strokeLinecap="butt"
              style={{ cursor: disabled ? 'default' : 'move' }} onPointerDown={e => startDrag('move', e)} />
            <line x1={P1.x} y1={P1.y} x2={P2.x} y2={P2.y} stroke="#ef4444" strokeWidth={Math.max(2, w / 400)}
              strokeDasharray={`${w / 80} ${w / 160}`} pointerEvents="none" />
            {!disabled && [['p1', P1], ['p2', P2]].map(([k, P]) => (
              <circle key={k} cx={P.x} cy={P.y} r={handleR} fill="#ffffff" stroke="#ef4444" strokeWidth={handleR / 3}
                style={{ cursor: 'grab' }} onPointerDown={e => startDrag(k, e)} />
            ))}
            <text x={(P1.x + P2.x) / 2} y={(P1.y + P2.y) / 2 - th - 6} fill="#ffffff" fontSize={Math.max(12, w / 70)} fontWeight="800"
              textAnchor="middle" style={{ paintOrder: 'stroke', stroke: '#000', strokeWidth: 3 }} pointerEvents="none">
              {autoLine ? 'AUTO — server will place the line' : 'COUNTING LINE'}
            </text>
          </svg>
        )}
      </div>

      <div style={{ background: '#ffffff', color: 'var(--text-main)', borderRadius: 'var(--radius-md)', padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 10 }}>
      {loadError && <div style={{ fontSize: 11.5, color: 'var(--amber)' }}>{loadError}</div>}

      {size && duration > 0 && (
        <div className="input-label" style={{ margin: 0 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span>Preview frame</span>
            <span style={{ fontFamily: 'var(--font-mono)' }}>{time.toFixed(1)} / {duration.toFixed(1)} s</span>
          </div>
          <input type="range" min={0} max={duration} step={0.1} value={time} onChange={e => seek(Number(e.target.value))} />
        </div>
      )}

      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        <button type="button" disabled={disabled} className={`btn btn-sm ${lineOrientation(line) === 'horizontal' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => preset('horizontal')}>Horizontal</button>
        <button type="button" disabled={disabled} className={`btn btn-sm ${lineOrientation(line) === 'vertical' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => preset('vertical')}>Vertical</button>
        <button type="button" disabled={disabled} className="btn btn-sm btn-secondary" onClick={() => onChange({ ...DEFAULT_LINE })}>Reset</button>
        {onToggleAuto && (
          <button type="button" disabled={disabled} className={`btn btn-sm ${autoLine ? 'btn-indigo' : 'btn-secondary'}`} onClick={onToggleAuto}
            title="Let the server place a full-width line where motion is densest (uses the selected orientation)">
            ⚡ {autoLine ? 'Auto-detect ON' : 'Auto-detect'}
          </button>
        )}
        {onApplyAll && queueSize > 1 && (
          <button type="button" disabled={disabled} className="btn btn-sm btn-secondary" onClick={onApplyAll}>Apply line to all pending videos</button>
        )}
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginLeft: 'auto', fontSize: 12 }}>
          <span>Thickness</span>
          <input type="range" min={2} max={Math.max(40, Math.round(Math.min(w, h) * 0.08))} value={th} disabled={disabled}
            onChange={e => update({ thickness: Number(e.target.value) })} style={{ width: 110 }} />
          <span style={{ fontFamily: 'var(--font-mono)', minWidth: 42 }}>{th}px{!line.thickness ? ' (auto)' : ''}</span>
        </div>
      </div>

      <div style={{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.5 }}>
        {autoLine && <><b>Auto-detect is on:</b> a full-width {lineOrientation(line)} line will be placed by the server at the row/column with the most motion; the position shown here is ignored. </>}
        Drag the white handles to move the endpoints, or drag the shaded band to move the whole line.
        Start ({line.x1.toFixed(2)}, {line.y1.toFixed(2)}) → end ({line.x2.toFixed(2)}, {line.y2.toFixed(2)}) · {Math.round(lenPx)} px long
        {size ? ` on a ${w}×${h} frame` : ''}. Each tracked object is counted <b>once</b>, when its ground point (bottom-centre of the box)
        passes fully through the shaded band within the line’s length. Directions reported: <b>{dirA}</b> (inbound) and <b>{dirB}</b> (outbound).
      </div>
      </div>
    </div>
  );
}
