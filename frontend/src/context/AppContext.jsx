import { createContext, useContext, useEffect, useReducer, useRef } from 'react';
import * as api from '../services/api';

// No analytical value is pre-filled: every number shown on the dashboard comes either from a
// processed video (source 'video'), image detections (composition only, source 'image'), or
// values the user typed on the Safety page (source 'manual').
const EMPTY_GRID = Array(25).fill(0);

export const DEFAULT_LINE = { x1: 0, y1: 0.58, x2: 1, y2: 0.58, thickness: null, orientation: 'horizontal' };

const defaultState = {
  serverStatus: 'checking',
  serverLatency: null,
  serverClasses: ['Bike', 'Car', 'Person', 'Truck'],

  ai: {
    kind: 'image',
    confidence: 25,
    error: '',
    // image mode
    images: [],          // {id, file, url, img, status, detections, error, inferenceMs, width, height}
    activeImageId: null,
    // video mode
    videos: [],          // {id, file, url, status, progress, jobId, error, line, videoSize, results, statusInfo}
    activeVideoId: null,
    videoViewMode: 'annotated',
    // shared video settings
    ttcThreshold: 2.5,
    autoTtc: false,
    pixelToMeter: '',     // empty = auto (perspective self-calibration) / default
    speedLimit: 30,
    volumeInterval: 15,
  },

  params: {
    limit: 30, basis: 'avg',
    spdAvg: null, spdMax: null,
    tvAvg: null, tvMax: null,
    pvAvg: null, pvMax: null,
    ttc: null, wtPed: null,
    ttcN: 0.3, wtN: 0.3,
    pedCount: null, vehCount: null, conflicts: null,
    weights: { ttc: 0.5028, vs: 0.2562, tv: 0.1394, pv: 0.0670, wt: 0.0348 },
    thresholds: { cri: 4000, pri: 1500, pei: 100000, ttc: 3.0 }
  },

  // Where the dashboard numbers come from
  analysis: { source: 'none', label: '', jobId: null, results: null },

  composition: [],
  heatmap: EMPTY_GRID,
  heatmapCounts: EMPTY_GRID,
  heatmapShares: EMPTY_GRID,
  conflictTypes: null,

  deficiencies: [
    { title: "Faded or missing pavement markings", desc: "Inspect and renew stop lines, lane separators, and zebra crossings." },
    { title: "Missing or obscured regulatory signs", desc: "Verify speed limit signs, stop signs, and pedestrian warning signs." },
    { title: "Obstructed pedestrian desire line", desc: "Remove barriers, utility posts, or informal parking on walkways." },
    { title: "Deficient sight distance at approach", desc: "Check vegetation, parked heavy vehicles, and sight triangles." },
    { title: "Excessive vehicular approach speeds", desc: "Speeds consistently 25%+ above posted intersection limit." },
    { title: "Inadequate crossing facility / refuge", desc: "Roadway width > 12m without pedestrian refuge island." },
    { title: "Excessive pedestrian delay (> 30s)", desc: "Long cycle times causing unsafe mid-block crossing attempts." },
    { title: "High turning conflict density", desc: "Free-left turns conflicting with green pedestrian phase." }
  ],

  observed: {}
};

// Map backend video results onto the dashboard/safety inputs. The safety parameters the
// backend used are taken verbatim, so frontend and backend indices are identical.
export function videoResultsToState(results) {
  const s = results.safety_indices || {};
  const p = s.parameters || {};
  const c = results.conflict_analytics || {};
  return {
    params: {
      limit: p.speed_limit ?? 30,
      spdAvg: p.spd_avg ?? 0, spdMax: p.spd_max ?? 0,
      tvAvg: p.tv_avg ?? 0, tvMax: p.tv_peak ?? 0,
      pvAvg: p.pv_avg ?? 0, pvMax: p.pv_peak ?? 0,
      ttc: p.ttc ?? null, wtPed: p.wt_ped ?? 0,
      ttcN: p.TTCn ?? 0.3, wtN: p.WTn ?? 0.3,
      pedCount: results.counts?.total_pedestrians ?? 0,
      vehCount: results.counts?.total_vehicles ?? 0,
      conflicts: c.total_conflicts ?? 0,
    },
    composition: results.composition || [],
    heatmap: c.heatmap_5x5 || EMPTY_GRID,
    heatmapCounts: c.heatmap_counts_5x5 || EMPTY_GRID,
    heatmapShares: c.heatmap_share_5x5 || EMPTY_GRID,
    conflictTypes: c.conflict_types || null,
    analysis: { source: 'video', label: results.filename, jobId: results.job_id, results },
  };
}

function updateItem(list, id, patch) {
  return list.map(it => (it.id === id ? { ...it, ...(typeof patch === 'function' ? patch(it) : patch) } : it));
}

function appReducer(state, action) {
  switch (action.type) {
    case 'SET_SERVER_STATUS':
      return { ...state, serverStatus: action.payload.status, serverLatency: action.payload.latency, serverClasses: action.payload.classes || state.serverClasses };
    case 'SET_AI':
      return { ...state, ai: { ...state.ai, ...action.payload } };
    case 'ADD_IMAGES':
      return { ...state, ai: { ...state.ai, images: [...state.ai.images, ...action.items], activeImageId: state.ai.activeImageId || action.items[0]?.id || null } };
    case 'UPDATE_IMAGE':
      return { ...state, ai: { ...state.ai, images: updateItem(state.ai.images, action.id, action.patch) } };
    case 'REMOVE_IMAGE': {
      const images = state.ai.images.filter(i => i.id !== action.id);
      const activeImageId = state.ai.activeImageId === action.id ? (images[0]?.id || null) : state.ai.activeImageId;
      return { ...state, ai: { ...state.ai, images, activeImageId } };
    }
    case 'REPLACE_IMAGE':
      return { ...state, ai: { ...state.ai, images: state.ai.images.map(i => (i.id === action.id ? action.item : i)), activeImageId: action.item.id } };
    case 'REPLACE_VIDEO':
      return { ...state, ai: { ...state.ai, videos: state.ai.videos.map(v => (v.id === action.id ? action.item : v)), activeVideoId: action.item.id } };
    case 'ADD_VIDEOS':
      return { ...state, ai: { ...state.ai, videos: [...state.ai.videos, ...action.items], activeVideoId: state.ai.activeVideoId || action.items[0]?.id || null } };
    case 'UPDATE_VIDEO':
      return { ...state, ai: { ...state.ai, videos: updateItem(state.ai.videos, action.id, action.patch) } };
    case 'REMOVE_VIDEO': {
      const videos = state.ai.videos.filter(v => v.id !== action.id);
      const activeVideoId = state.ai.activeVideoId === action.id ? (videos[0]?.id || null) : state.ai.activeVideoId;
      return { ...state, ai: { ...state.ai, videos, activeVideoId } };
    }
    case 'APPLY_VIDEO_RESULTS': {
      const m = videoResultsToState(action.results);
      return { ...state, ...m, params: { ...state.params, ...m.params } };
    }
    case 'APPLY_IMAGE_COMPOSITION':
      return { ...state, composition: action.composition, analysis: state.analysis.source === 'video' ? state.analysis : { source: 'image', label: action.label, jobId: null, results: null } };
    case 'SET_PARAM':
      return { ...state, params: { ...state.params, [action.key]: action.value }, analysis: { ...state.analysis, source: 'manual', label: state.analysis.label ? `${state.analysis.label} (edited)` : 'Manual input' } };
    case 'SET_PARAMS':
      return { ...state, params: { ...state.params, ...action.payload } };
    case 'TOGGLE_OBSERVED':
      return { ...state, observed: { ...state.observed, [action.idx]: !state.observed[action.idx] } };
    default:
      return state;
  }
}

const AppContext = createContext();

const MAX_POLL_ERRORS = 90; // 90 polls x 2 s = 3 minutes of failed polls before giving up

// Polls every queued/processing video job independently. Lives in the provider so jobs keep
// progressing while the user is on other pages.
function useJobPoller(state, dispatch) {
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => {
    let busy = false;
    const timer = setInterval(async () => {
      if (busy) return;
      busy = true;
      try {
        const active = stateRef.current.ai.videos.filter(v => v.jobId && (v.status === 'queued' || v.status === 'processing'));
        await Promise.all(active.map(async v => {
          try {
            const st = await api.getJobStatus(v.jobId);
            if (st.status === 'completed') {
              const results = await api.getJobResults(v.jobId);
              dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: { status: 'completed', progress: 100, results, statusInfo: st, annotatedUrl: api.getJobVideoUrl(v.jobId), pollErrors: 0 } });
              const s = stateRef.current;
              // feed the dashboard if this is the selected video or nothing measured is shown yet
              // (never silently overwrite another video's results or manually entered values)
              if (s.ai.activeVideoId === v.id || s.analysis.source === 'none' || s.analysis.source === 'image') {
                dispatch({ type: 'APPLY_VIDEO_RESULTS', results });
              }
            } else if (st.status === 'failed') {
              dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: { status: 'failed', error: st.error_message || 'Processing failed on server.', statusInfo: st } });
            } else {
              dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: { status: st.status, progress: st.progress, statusInfo: st, pollErrors: 0 } });
            }
          } catch (err) {
            if (err.status === 404) {
              // The server no longer knows this job: it restarted (e.g. out of memory) and in-progress jobs were lost.
              dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: { status: 'failed', pollErrors: 0,
                error: 'The server restarted and lost this job. Press retry to upload it again.' } });
              return;
            }
            // Network errors: the server may be busy or restarting. Keep trying for ~3 minutes.
            const n = (v.pollErrors || 0) + 1;
            dispatch({ type: 'UPDATE_VIDEO', id: v.id, patch: n >= MAX_POLL_ERRORS
              ? { status: 'failed', error: `Lost contact with the server for over 3 minutes (${err.message}). Press retry to upload again.`, pollErrors: n }
              : { pollErrors: n } });
          }
        }));
      } finally {
        busy = false;
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [dispatch]);
}

export function AppProvider({ children }) {
  const [state, dispatch] = useReducer(appReducer, defaultState);
  useJobPoller(state, dispatch);
  return (
    <AppContext.Provider value={{ state, dispatch }}>
      {children}
    </AppContext.Provider>
  );
}

export function useAppState() {
  return useContext(AppContext);
}
