// Safety index calculation — must stay identical to backend/services/analytics_service.py
//
//   PSI = 100·(w_TTC·TTCn + w_VS·VSn + w_TV·TVn + w_PV·PVn + w_WT·WTn), clamped to [0, 100]
//         VSn = v_max / v_avg,  TVn = TV_peak / TV_avg,  PVn = PV_peak / PV_avg  (0 when avg = 0)
//   SRI = v / speed_limit                       (v = v_avg, or v_max when basis = 'max')
//   CRI = v [km/h] · TV_avg [veh/h] / TTC_min [s]   — raw index, threshold 4000 (not a %)
//   PRI = PV_avg [ped/h] · WT_ped [s] / TTC_min [s] — raw index, threshold 1500 (not a %)
//   PEI = PV_avg · TV_avg                           — raw index, threshold 100000 (not a %)
// TTC_min = null (no conflict observed) → CRI = PRI = 0. TTC is floored at 0.1 s.

export const TTC_FLOOR = 0.1;

const isNum = v => typeof v === 'number' && Number.isFinite(v);
const ratio = (peak, avg) => (avg > 0 ? peak / avg : 0);

export function calculateIndices(params) {
  const S = params;
  const required = ['spdAvg', 'spdMax', 'limit', 'tvAvg', 'tvMax', 'pvAvg', 'pvMax', 'wtPed'];
  const missing = required.filter(k => !isNum(S[k]));
  if (missing.length) {
    return { ok: false, message: 'No measured inputs yet — analyse a video in YOLO Vision Studio or enter values below.' };
  }
  const issues = [];
  if (S.limit <= 0) issues.push('Speed limit must be > 0');
  if ([S.spdAvg, S.tvAvg, S.pvAvg, S.wtPed].some(v => v < 0)) issues.push('Inputs cannot be negative');
  if (S.spdMax < S.spdAvg || S.tvMax < S.tvAvg || S.pvMax < S.pvAvg) issues.push('Peak/max values cannot be less than averages');
  if (S.ttc != null && !(S.ttc > 0)) issues.push('TTC must be > 0 (leave empty if no conflict was observed)');
  if (issues.length) return { ok: false, message: issues.join('; ') };

  const v = S.basis === 'max' ? S.spdMax : S.spdAvg;
  const ttc = isNum(S.ttc) ? Math.max(TTC_FLOOR, S.ttc) : null;
  const VSn = ratio(S.spdMax, S.spdAvg);
  const TVn = ratio(S.tvMax, S.tvAvg);
  const PVn = ratio(S.pvMax, S.pvAvg);
  const w = S.weights;

  const rawPSI = 100 * (w.ttc * S.ttcN + w.vs * VSn + w.tv * TVn + w.pv * PVn + w.wt * S.wtN);
  const PSI = Math.min(100, Math.max(0, rawPSI));
  const SRI = v / S.limit;
  const CRI = ttc ? (v * S.tvAvg) / ttc : 0;
  const PRI = ttc ? (S.pvAvg * S.wtPed) / ttc : 0;
  const PEI = S.pvAvg * S.tvAvg;

  return { ok: true, VSn, TVn, PVn, rawPSI, PSI, SRI, CRI, PRI, PEI, ttcUsed: ttc };
}

const fmtInt = x => Math.round(x).toLocaleString();

export function classifyIndices(params) {
  const res = calculateIndices(params);
  if (!res.ok) return null;

  const p = Math.round(res.PSI);
  let psiBand = { label: 'Low concern', color: 'emerald', badge: 'badge-emerald', rec: 'Routine monitoring; maintain pedestrian facilities, signs, markings and unobstructed routes.' };
  if (p > 80) psiBand = { label: 'Critical concern', color: 'rose', badge: 'badge-rose', rec: 'Detailed site assessment and applicable IRC warrant checks; stronger measures only where justified.' };
  else if (p > 60) psiBand = { label: 'High concern', color: 'amber', badge: 'badge-amber', rec: 'Prioritise pedestrian safety assessment; investigate speed, conflicts, refuge or controlled crossing options where justified.' };
  else if (p > 30) psiBand = { label: 'Moderate concern', color: 'cyan', badge: 'badge-cyan', rec: 'Inspect crossing location, markings, signs, visibility, vehicle speeds and waiting conditions.' };

  const t = params.thresholds;
  const sriHigh = res.SRI > 1.0;
  const criHigh = res.CRI >= t.cri;
  const priHigh = res.PRI >= t.pri;
  const peiHigh = res.PEI >= t.pei;
  const noTtc = res.ttcUsed == null;

  const cards = [
    { key: 'PSI', name: 'Pedestrian Safety Index', val: `${p} / 100`, unit: 'score 0–100', raw: res.PSI, label: psiBand.label, badge: psiBand.badge, color: psiBand.color, rec: psiBand.rec },
    { key: 'SRI', name: 'Speed Risk Index', val: res.SRI.toFixed(2), unit: 'ratio v / limit', raw: res.SRI, label: sriHigh ? 'Above limit (> 1.0)' : 'Within limit (≤ 1.0)', badge: sriHigh ? 'badge-rose' : 'badge-emerald', color: sriHigh ? 'rose' : 'emerald', rec: sriHigh ? 'Investigate speeding, sight distance and suitable speed management.' : 'Maintain signs/markings; monitor speed distribution.' },
    { key: 'CRI', name: 'Conflict Risk Index', val: fmtInt(res.CRI), unit: `raw index · threshold ${fmtInt(t.cri)}`, raw: res.CRI, label: noTtc ? 'No conflicts observed' : criHigh ? 'High / critical concern' : 'Lower / moderate concern', badge: criHigh ? 'badge-rose' : 'badge-cyan', color: criHigh ? 'rose' : 'cyan', rec: criHigh ? 'Prioritise conflict assessment; investigate speed, turning movements and crossing control.' : 'Maintain traffic controls; review conflict points and TTC observations.' },
    { key: 'PRI', name: 'Pedestrian Risk Index', val: fmtInt(res.PRI), unit: `raw index · threshold ${fmtInt(t.pri)}`, raw: res.PRI, label: noTtc ? 'No conflicts observed' : priHigh ? 'High / critical concern' : 'Lower / moderate concern', badge: priHigh ? 'badge-amber' : 'badge-emerald', color: priHigh ? 'amber' : 'emerald', rec: priHigh ? 'Investigate unsafe crossing attempts, long waits, TTC and signal/crossing arrangements.' : 'Monitor waiting time, crossing opportunities and waiting areas.' },
    { key: 'PEI', name: 'Pedestrian Exposure Index', val: fmtInt(res.PEI), unit: `raw index · threshold ${fmtInt(t.pei)}`, raw: res.PEI, label: peiHigh ? 'High / critical concern' : 'Lower / moderate concern', badge: peiHigh ? 'badge-indigo' : 'badge-cyan', color: peiHigh ? 'indigo' : 'cyan', rec: peiHigh ? 'Assess crossing demand, width, refuge and control using peak-hour flows.' : 'Maintain pedestrian routes; review crossing placement and demand.' },
  ];

  return { indices: res, cards };
}

// Format helpers shared by pages
export const fmt = (v, digits = 1, fallback = '—') => (isNum(v) ? Number(v).toFixed(digits) : fallback);
export const fmtNum = (v, fallback = '—') => (isNum(v) ? Math.round(v).toLocaleString() : fallback);
