import { useState } from 'react';
import { useAppState } from '../context/AppContext';
import { CONFLICT_TYPE_LABELS } from '../utils/labels';

// 5×5 grid over the camera frame (row-major, top-left first). Every number here comes from
// the conflict events of the analysed video (backend conflict_heatmap): count per cell,
// share of all events (sums to 100 %), and intensity = count / busiest cell (colour only).
const TYPE_COLORS = {
  vehicle_pedestrian: 'var(--rose)',
  crossing_turning: 'var(--amber)',
  rear_end: 'var(--cyan)',
  head_on: 'var(--indigo, #4f46e5)',
  approach_to_stationary: 'var(--emerald)',
};

export default function Heatmap() {
  const { state } = useAppState();
  const [mode, setMode] = useState('conflicts');
  const results = state.analysis.results;
  const counts = state.heatmapCounts || [];
  const shares = state.heatmapShares || [];
  const total = counts.reduce((a, b) => a + b, 0);
  const exposure = results?.conflict_analytics?.exposure_heatmap_5x5 || null;
  const types = state.conflictTypes || {};
  const typeTotal = Object.values(types).reduce((a, b) => a + b, 0);
  const hasVideo = !!results;
  const grid = mode === 'exposure' && exposure ? exposure : state.heatmap;

  return (
    <>
      <div className="page-header">
        <div className="page-title-group">
          <h1>Spatial Conflict Heatmap</h1>
          <div className="page-subtitle">5×5 Spatial grid density of vehicular and pedestrian conflict interactions{hasVideo ? ` · ${results.filename}` : ''}</div>
        </div>
      </div>

      <div className="grid g2" style={{ marginBottom: 24 }}>
        <div className="card" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
          <div className="card-title" style={{ width: '100%' }}>
            <span>5×5 {mode === 'exposure' ? 'Road-User Activity' : 'Conflict Density'} Grid</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <button className={`btn btn-sm ${mode === 'conflicts' ? 'btn-primary' : 'btn-secondary'}`} style={{ padding: '2px 8px', fontSize: 11 }} onClick={() => setMode('conflicts')}>Conflicts</button>
              <button className={`btn btn-sm ${mode === 'exposure' ? 'btn-primary' : 'btn-secondary'}`} style={{ padding: '2px 8px', fontSize: 11 }} disabled={!exposure} onClick={() => setMode('exposure')}>Activity</button>
            </div>
          </div>
          {!hasVideo ? (
            <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: '40px 0', textAlign: 'center' }}>
              No video analysed yet. The grid is filled from real conflict events once a video has been processed in YOLO Vision Studio.
            </p>
          ) : (
            <>
              <div className="heatmap-container" style={{ marginTop: 16 }}>
                {grid.map((val, idx) => {
                  const label = mode === 'exposure' ? `${Math.round(val * 100)}%` : `${shares[idx] ?? 0}%`;
                  const title = mode === 'exposure'
                    ? `Row ${Math.floor(idx / 5) + 1}, col ${idx % 5 + 1}: activity ${Math.round(val * 100)}% of the busiest cell`
                    : `Row ${Math.floor(idx / 5) + 1}, col ${idx % 5 + 1}: ${counts[idx] ?? 0} conflict event(s) = ${shares[idx] ?? 0}% of ${total}`;
                  return (
                    <div key={idx} className="heatmap-cell" title={title}
                      style={{ background: mode === 'exposure' ? `rgba(37, 99, 235, ${val})` : `rgba(244, 63, 94, ${val})`, color: val > 0.5 ? '#fff' : 'var(--text-muted)', flexDirection: 'column', lineHeight: 1.1 }}>
                      <span>{label}</span>
                      {mode === 'conflicts' && counts[idx] > 0 && <span style={{ fontSize: 9.5, opacity: 0.85 }}>n={counts[idx]}</span>}
                    </div>
                  );
                })}
              </div>
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 16, textAlign: 'center', lineHeight: 1.6 }}>
                {mode === 'exposure'
                  ? 'Share of tracked road-user positions per cell relative to the busiest cell (where traffic is, not where conflicts are).'
                  : total > 0
                    ? `Cell value = share of the ${total} conflict event(s) located in that part of the camera frame (cells sum to 100%). Colour = count relative to the busiest cell.`
                    : 'No conflict events below the TTC threshold were detected in this video, so every cell is 0%.'}
              </div>
            </>
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <span>Conflict Distribution by Category</span>
            <span className="badge badge-cyan">{state.params.conflicts ?? 0} Events Recorded</span>
          </div>
          {typeTotal === 0 ? (
            <p style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 20 }}>
              {hasVideo ? 'No conflict events were recorded, so there is no category breakdown.' : 'No data yet.'}
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 18, marginTop: 20 }}>
              {Object.entries(types).sort((a, b) => b[1] - a[1]).map(([k, n]) => {
                const pct = Math.round((n / typeTotal) * 1000) / 10;
                const color = TYPE_COLORS[k] || 'var(--blue)';
                return (
                  <div key={k}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 6 }}>
                      <span>{CONFLICT_TYPE_LABELS[k] || k}</span>
                      <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, color }}>{pct}% ({n})</span>
                    </div>
                    <div className="bar-track"><div className="bar-fill" style={{ width: `${pct}%`, background: color }}></div></div>
                  </div>
                );
              })}
              <div style={{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.5 }}>
                Each event is one pair of road users whose constant-velocity time-to-collision fell below {results?.conflict_analytics?.ttc_threshold_used ?? '—'} s.
                Categories come from the pair’s classes and relative heading. Percentages use the same events as the grid and the dashboard count.
              </div>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
