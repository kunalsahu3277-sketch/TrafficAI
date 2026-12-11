// Canonical road-user labels — mirrors backend/services/classes.py.
// Raw model labels are only mapped for display; model class IDs are never changed.

export const VEHICLE_CLASSES = ['Car', 'Bike', 'Auto', 'Bus', 'Truck'];
export const PEDESTRIAN = 'Pedestrian';
export const ALL_CLASSES = [...VEHICLE_CLASSES, PEDESTRIAN];

export const CLASS_COLORS = {
  Car: '#3b82f6',
  Bike: '#06b6d4',
  Auto: '#eab308',
  Bus: '#f59e0b',
  Truck: '#8b5cf6',
  Pedestrian: '#10b981',
};

const ALIASES = {
  car: 'Car', cars: 'Car',
  bike: 'Bike', bikes: 'Bike', '2w': 'Bike', 'two-wheeler': 'Bike', motorbike: 'Bike', motorcycle: 'Bike', scooter: 'Bike',
  auto: 'Auto', autos: 'Auto', 'auto-rickshaw': 'Auto', autorickshaw: 'Auto', rickshaw: 'Auto',
  bus: 'Bus', buses: 'Bus',
  truck: 'Truck', trucks: 'Truck', 'heavy truck': 'Truck',
  person: 'Pedestrian', pedestrian: 'Pedestrian', pedestrians: 'Pedestrian',
};

export function canonicalName(raw) {
  if (!raw) return 'Unknown';
  return ALIASES[String(raw).trim().toLowerCase()] || String(raw).trim();
}

export function supportedClasses(modelClassNames = []) {
  const produced = new Set(modelClassNames.map(canonicalName));
  return Object.fromEntries(ALL_CLASSES.map(c => [c, produced.has(c)]));
}

// Same structure as the backend's vehicle_composition()
export function vehicleComposition(classCounts, modelClassNames) {
  const support = supportedClasses(modelClassNames);
  const counts = {};
  Object.entries(classCounts || {}).forEach(([k, v]) => {
    const c = canonicalName(k);
    counts[c] = (counts[c] || 0) + v;
  });
  const total = VEHICLE_CLASSES.reduce((s, c) => s + (counts[c] || 0), 0);
  return VEHICLE_CLASSES.map(c => {
    if (!support[c]) return { name: c, color: CLASS_COLORS[c], count: null, percent: null, supported: false };
    const count = counts[c] || 0;
    return { name: c, color: CLASS_COLORS[c], count, percent: total ? Math.round((count / total) * 1000) / 10 : 0, supported: true };
  });
}

export const CONFLICT_TYPE_LABELS = {
  vehicle_pedestrian: 'Vehicle – Pedestrian',
  crossing_turning: 'Vehicle – Vehicle (crossing / turning)',
  rear_end: 'Vehicle – Vehicle (rear-end / same direction)',
  head_on: 'Vehicle – Vehicle (head-on / opposing)',
  approach_to_stationary: 'Vehicle approaching stationary vehicle',
};
