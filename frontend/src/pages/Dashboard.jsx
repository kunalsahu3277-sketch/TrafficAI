import { useAppState } from '../context/AppContext';
import { classifyIndices, fmt, fmtNum } from '../utils/calculations';

const SOURCE_TEXT = {
  none: 'No analysis loaded yet',
  video: 'Measured from video',
  image: 'Composition from still images only',
  manual: 'Manually entered / edited values',
};

export default function Dashboard({ onNavigate }) {
  const { state } = useAppState();
  const P = state.params;
  const res = classifyIndices(P);
  const psiVal = res ? Math.round(res.indices.PSI) : null;
  const r = state.analysis.source === 'video' || state.analysis.results ? state.analysis.results : null;
  const spd = r?.speed_analytics;
  const tvInfo = r?.volume_analytics?.vehicles;
  const gm = r?.calibration?.ground_model;
  const noData = P.spdAvg == null && P.vehCount == null && P.conflicts == null;
  const pct = v => `${Math.round(v * 1000) / 10}%`;
  const basisText = tvInfo
    ? (tvInfo.basis === 'observed_hourly'
      ? `observed over ${fmt(tvInfo.observed_duration_sec / 60, 0)} min`
      : `normalised to vehicles/hour from ${fmt(tvInfo.observed_duration_sec, 0)} s of video, ${tvInfo.interval_sec} s intervals`)
    : state.analysis.source === 'manual' ? 'entered manually' : '';
  const composition = state.composition || [];
  const unsupported = composition.filter(c => !c.supported).map(c => c.name);

  return (
    <>
      <div className="page-header">
        <div className="page-title-group">
          <h1>Intersection Overview</h1>
          <div className="page-subtitle">
            Real-time computer vision telemetry & multi-factor risk assessment
            {state.analysis.source !== 'none' && <> · <b>{SOURCE_TEXT[state.analysis.source]}</b>{state.analysis.label ? `: ${state.analysis.label}` : ''}</>}
          </div>
        </div>
        <div style={{ display: 'flex', gap: 10 }}>
          <button className="btn btn-primary btn-sm" onClick={() => onNavigate('ai')}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/>
            </svg>
            Run YOLO Vision
          </button>
          <button className="btn btn-secondary btn-sm" onClick={() => onNavigate('reports')}>Export Report</button>
        </div>
      </div>

      {noData && (
        <div className="card" style={{ marginBottom: 24, background: '#f8fafc' }}>
          <div style={{ fontSize: 13.5, color: 'var(--text-secondary)', lineHeight: 1.6 }}>
            <b>No measured data yet.</b> Analyse a traffic video in <a href="#" onClick={e => { e.preventDefault(); onNavigate('ai'); }}>YOLO Vision Studio</a> to fill this dashboard
            with measured speeds, volumes, pedestrian counts and conflicts, or enter survey values on the Safety page. Nothing on this page is pre-filled.
          </div>
        </div>
      )}

      {/* Stat Cards */}
      <div className="grid g4" style={{ marginBottom: 24 }}>
        <div className="stat-card accent-cyan">
          <div className="stat-header">
            <span className="stat-label">Average Speed</span>
            <div className="stat-icon">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/></svg>
            </div>
          </div>
          <div className="stat-value">{fmt(P.spdAvg)} <span style={{ fontSize: 16, color: 'var(--text-secondary)' }}>km/h</span></div>
          <div className="stat-sub">
            Limit: {fmt(P.limit, 0)} km/h · 85th pct: {fmt(P.spdMax)} km/h
            {spd && <><br />{spd.speed_sample_size} moving vehicles · {gm?.mode === 'flat_ground_perspective' ? 'auto perspective scale' : gm?.user_calibrated ? 'user-calibrated scale' : 'uncalibrated default scale'}</>}
          </div>
        </div>

        <div className="stat-card accent-amber">
          <div className="stat-header">
            <span className="stat-label">Peak Traffic Volume (Vehicles/Hour)</span>
            <div className="stat-icon">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M19 17h2c.6 0 1-.4 1-1v-3c0-.9-.7-1.7-1.5-1.9C18.7 10.6 16 10 16 10s-1.3-1.4-2.2-2.3c-.5-.4-1.1-.7-1.8-.7H5c-.6 0-1.1.4-1.4.9l-1.4 2.9A3.7 3.7 0 0 0 2 12v4c0 .6.4 1 1 1h2"/><circle cx="7" cy="17" r="2"/><circle cx="17" cy="17" r="2"/></svg>
            </div>
          </div>
          <div className="stat-value">{fmtNum(P.tvMax)} <span style={{ fontSize: 16, color: 'var(--text-secondary)' }}>veh/h</span></div>
          <div className="stat-sub">
            Average: {fmtNum(P.tvAvg)} veh/h{P.vehCount != null ? ` · ${P.vehCount} vehicles crossed` : ''}
            {basisText && <><br />{basisText}</>}
          </div>
        </div>

        <div className="stat-card accent-emerald">
          <div className="stat-header">
            <span className="stat-label">Pedestrian Count</span>
            <div className="stat-icon">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="5" r="2"/><path d="m9 20 3-6 3 6"/><path d="m6 8 6 2 6-2"/><path d="M12 10v4"/></svg>
            </div>
          </div>
          <div className="stat-value">{fmtNum(P.pedCount)}</div>
          <div className="stat-sub">
            Unique tracked pedestrians · Avg wait (proxy): {fmt(P.wtPed)} s
            {P.pvAvg != null && <><br />Volume: {fmtNum(P.pvAvg)} ped/h (peak {fmtNum(P.pvMax)})</>}
          </div>
        </div>

        <div className="stat-card accent-rose">
          <div className="stat-header">
            <span className="stat-label">Conflict Events</span>
            <div className="stat-icon">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polygon points="12 2 22 22 2 22 12 2"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>
            </div>
          </div>
          <div className="stat-value">{fmtNum(P.conflicts)}</div>
          <div className="stat-sub">
            Minimum TTC: {P.ttc != null ? `${fmt(P.ttc, 2)} s` : P.conflicts === 0 ? 'none (no conflict observed)' : '—'}
            {r?.conflict_analytics && <><br />TTC &lt; {fmt(r.conflict_analytics.ttc_threshold_used, 1)} s · one event per road-user pair</>}
          </div>
        </div>
      </div>

      {/* PSI Gauge + Composition */}
      <div className="grid g2" style={{ marginBottom: 24 }}>
        <div className="card">
          <div className="card-title">
            <span>Pedestrian Safety Index (PSI)</span>
            {res && <span className={`badge ${res.cards[0].badge}`}>{res.cards[0].label.toUpperCase()}</span>}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 32, margin: '20px 0' }}>
            <div style={{ position: 'relative', width: 120, height: 120, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <svg viewBox="0 0 100 100" style={{ width: '100%', height: '100%', transform: 'rotate(-90deg)' }}>
                <circle cx="50" cy="50" r="42" fill="none" stroke="#e2e8f0" strokeWidth="10"/>
                <circle cx="50" cy="50" r="42" fill="none"
                  stroke={psiVal > 80 ? 'var(--rose)' : psiVal > 60 ? 'var(--amber)' : psiVal > 30 ? 'var(--cyan)' : 'var(--emerald)'}
                  strokeWidth="10" strokeLinecap="round"
                  strokeDasharray="264"
                  strokeDashoffset={264 - (264 * (psiVal || 0)) / 100}
                  style={{ transition: 'stroke-dashoffset 0.8s ease' }}/>
              </svg>
              <div style={{ position: 'absolute', textAlign: 'center' }}>
                <div style={{ fontFamily: 'var(--font-mono)', fontSize: 26, fontWeight: 800, color: 'var(--text-main)' }}>{psiVal ?? '—'}</div>
                <div style={{ fontSize: 10, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Score / 100</div>
              </div>
            </div>
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: 13, lineHeight: 1.6, color: 'var(--text-secondary)' }}>
                {res ? res.cards[0].rec : 'PSI needs speed, volume and wait-time inputs — analyse a video or enter values on the Safety page.'}
              </div>
              <div style={{ marginTop: 14, display: 'flex', gap: 12, fontSize: 11.5, color: 'var(--text-muted)', flexWrap: 'wrap' }}>
                <span>TTC weight: <b>{pct(P.weights.ttc)}</b></span>
                <span>Speed weight: <b>{pct(P.weights.vs)}</b></span>
                <span>Traffic volume weight: <b>{pct(P.weights.tv)}</b></span>
              </div>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-title">
            <span>Vehicle Classification Distribution</span>
            <span className="badge badge-indigo">{state.analysis.source === 'image' ? 'Detections in images' : 'Vehicles crossing the line'}</span>
          </div>
          {composition.length === 0 ? (
            <p style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 16 }}>No classification data yet.</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 16 }}>
              {composition.map(c => (
                <div key={c.name}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12.5, marginBottom: 6 }}>
                    <span style={{ display: 'flex', alignItems: 'center', gap: 8, opacity: c.supported ? 1 : 0.55 }}>
                      <span style={{ width: 10, height: 10, borderRadius: 2, background: c.color }}></span>
                      {c.name}
                    </span>
                    <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 600, color: c.supported ? undefined : 'var(--text-muted)' }}>
                      {c.supported ? `${c.percent}% (${c.count})` : 'not detectable by model'}
                    </span>
                  </div>
                  <div className="bar-track">
                    <div className="bar-fill" style={{ width: `${c.supported ? c.percent : 0}%`, background: c.color }}></div>
                  </div>
                </div>
              ))}
              {unsupported.length > 0 && (
                <div style={{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.5 }}>
                  The current model (best.pt) has 4 classes: Bike, Car, Pedestrian (Person), Truck. {unsupported.join(' and ')} are not separate model
                  classes — auto-rickshaws and buses are usually reported as Truck. Retraining with labelled Auto/Bus data is required to separate them.
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Active Risk Indices Summary */}
      <div className="card">
        <div className="card-title">
          <span>Active Risk Indices Summary</span>
          <span className="badge badge-blue">Automated Safety Bands</span>
        </div>
        <div className="grid g4" style={{ marginTop: 12 }}>
          {res ? res.cards.slice(1).map(c => (
            <div key={c.key} style={{ padding: 16, background: 'var(--bg-base)', borderRadius: 'var(--radius-md)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>{c.name}</div>
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: 22, fontWeight: 800, margin: '6px 0', color: 'var(--text-main)' }}>{c.val}</div>
              <div style={{ fontSize: 10.5, color: 'var(--text-muted)', marginBottom: 6 }}>{c.unit}</div>
              <span className={`badge ${c.badge}`}>{c.label}</span>
              <p style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 8 }}>{c.rec}</p>
            </div>
          )) : <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>No indices yet — they are computed once measured inputs are available.</p>}
        </div>
      </div>
    </>
  );
}
