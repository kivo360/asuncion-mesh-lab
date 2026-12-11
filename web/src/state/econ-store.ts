'use client';

import { create } from 'zustand';
import type {
  AnchorInfo,
  ClusterInfo,
  CompareResponse,
  CompareRow,
  CompletenessNeighborhood,
  CompletenessResponse,
  CostsSummary,
  DemandCurveKind,
  DemandResponse,
  EcoPoi,
  HardwareImportRow,
  NeighborhoodInfo,
  PresetInfo,
  PriorityZone,
  SweepResponse,
  TierInfo,
} from '../lib/api';
import { api, poisFrom } from '../lib/api';
import type { HardwareProfile } from '../lib/api';

export type GeoTierId = 'tier1_priority' | 'tier2_asuncion' | 'tier3_region';

export const GEO_TIERS: { id: GeoTierId; label: string; description: string; bbox: [number, number, number, number] }[] = [
  {
    id: 'tier1_priority',
    label: 'Tier 1 Priority',
    description: 'High-value barrios: full building ingest + anchors',
    bbox: [-57.6608, -25.3238, -57.5905, -25.2598],
  },
  {
    id: 'tier2_asuncion',
    label: 'Tier 2 Asunción',
    description: 'Full city boundary, buildings by demand',
    bbox: [-57.6915, -25.3604, -57.5531, -25.2401],
  },
  {
    id: 'tier3_region',
    label: 'Tier 3 Region',
    description: 'Gran Asunción + regional context',
    bbox: [-57.8606, -25.5656, -57.4231, -25.1167],
  },
];

const TIER3_NOTE =
  'Tier 3 streams regional context only — full building ingest not downloaded by default';

export { TIER3_NOTE };

export const HARDWARE_CATEGORIES = [
  'radio', 'antenna', 'solar', 'battery', 'mount', 'controller', 'enclosure', 'router',
] as const;

export const ECO_CLASSES = [
  { id: 'software', label: 'Software', color: '#22d3ee' },
  { id: 'coworking', label: 'Coworking', color: '#8b5cf6' },
  { id: 'university', label: 'University', color: '#f59e0b' },
  { id: 'mall', label: 'Mall', color: '#ec4899' },
  { id: 'office', label: 'Office', color: '#94a3b8' },
  { id: 'other', label: 'Other', color: '#64748b' },
] as const;

export const DEFAULT_SWEEP_BUDGETS = [2000, 5000, 8000, 12000, 20000];

// ---------------------------------------------------------------------------
// defensive parsers for outside JSON (fail-soft, honest empties)
// ---------------------------------------------------------------------------

function ring(raw: unknown): [number, number][] | null {
  if (!Array.isArray(raw)) return null;
  let pts: unknown[] = raw;
  if (pts.length > 0 && Array.isArray(pts[0]) && Array.isArray((pts[0] as unknown[])[0])) {
    pts = pts[0] as unknown[]; // GeoJSON Polygon coordinates
  }
  const out: [number, number][] = [];
  for (const pt of pts) {
    if (Array.isArray(pt) && typeof pt[0] === 'number' && typeof pt[1] === 'number') {
      out.push([pt[0], pt[1]]);
    }
  }
  return out.length >= 3 ? out : null;
}

function centroidOf(pts: [number, number][]): { lat: number; lon: number } {
  let sx = 0;
  let sy = 0;
  for (const [lon, lat] of pts) {
    sx += lon;
    sy += lat;
  }
  const n = Math.max(1, pts.length);
  return { lat: sy / n, lon: sx / n };
}

function bboxOf(pts: [number, number][]): [number, number, number, number] {
  let w = Infinity;
  let s = Infinity;
  let e = -Infinity;
  let n = -Infinity;
  for (const [lon, lat] of pts) {
    w = Math.min(w, lon);
    s = Math.min(s, lat);
    e = Math.max(e, lon);
    n = Math.max(n, lat);
  }
  return [w, s, e, n];
}

function parsePresets(raw: unknown): PresetInfo[] {
  // backend: {presets:[{id,name,description,...}], time_profiles:[...]}
  const list = Array.isArray(raw) ? raw : Array.isArray((raw as Record<string, unknown>)?.presets) ? (raw as Record<string, unknown>).presets : [];
  return (list as unknown[])
    .filter((p): p is Record<string, unknown> => p !== null && typeof p === 'object')
    .map((p) => ({
      id: String(p.id ?? ''),
      name: String(p.name ?? p.id ?? ''),
      description: typeof p.description === 'string' ? p.description : undefined,
    }))
    .filter((p) => p.id.length > 0);
}

function parseDemand(raw: unknown): DemandResponse | null {
  if (raw === null || typeof raw !== 'object') return null;
  const d = raw as Record<string, unknown>;
  // backend: {basis, clusters:[{name, demand_mbps_by_hour[24], poi_count, population_weight}], total_by_hour[24], assumptions}
  const total = Array.isArray(d.total_by_hour)
    ? (d.total_by_hour as unknown[]).filter((v): v is number => typeof v === 'number')
    : Array.isArray(d.total_mbps)
      ? (d.total_mbps as unknown[]).filter((v): v is number => typeof v === 'number')
      : Array.isArray(d.total)
        ? (d.total as unknown[]).filter((v): v is number => typeof v === 'number')
        : [];
  if (total.length === 0) return null;
  const hours = total.map((_, i) => i);
  const clustersRaw: unknown = d.clusters ?? d.by_cluster;
  const clusters: DemandResponse['clusters'] = [];
  if (Array.isArray(clustersRaw)) {
    for (const c of clustersRaw) {
      if (c === null || typeof c !== 'object') continue;
      const cc = c as Record<string, unknown>;
      const values = Array.isArray(cc.demand_mbps_by_hour)
        ? (cc.demand_mbps_by_hour as unknown[]).filter((v): v is number => typeof v === 'number')
        : Array.isArray(cc.values ?? cc.total_mbps)
          ? ((cc.values ?? cc.total_mbps) as unknown[]).filter((v): v is number => typeof v === 'number')
          : [];
      if (values.length === 0) continue;
      clusters.push({
        id: String(cc.id ?? cc.cluster_id ?? cc.name ?? ''),
        name: typeof cc.name === 'string' ? cc.name : undefined,
        peak_mbps: typeof cc.peak_mbps === 'number' ? cc.peak_mbps : Math.max(...values),
        values,
      });
    }
  }
  return {
    preset_id: typeof d.preset_id === 'string' ? d.preset_id : undefined,
    curve: typeof d.curve === 'string' ? d.curve : 'business',
    basis: typeof d.basis === 'string' ? d.basis : typeof d.demand_basis === 'string' ? d.demand_basis : undefined,
    hours: hours.length === total.length ? hours : total.map((_, i) => i),
    total_mbps: total,
    clusters: clusters.length > 0 ? clusters : undefined,
  };
}

function parseCompare(raw: unknown): CompareResponse | null {
  if (raw === null || typeof raw !== 'object') return null;
  const d = raw as Record<string, unknown>;
  const rowsRaw: unknown = d.rows ?? d.results;
  if (!Array.isArray(rowsRaw)) return null;
  const rows: CompareRow[] = [];
  for (const r of rowsRaw) {
    if (r === null || typeof r !== 'object') continue;
    const rr = r as Record<string, unknown>;
    // backend shape: {preset_id, label, metrics:{coverage, est_throughput_mbps, resilience_score, deployment_cost_usd, fairness, nodes, edges}}
    const m = (rr.metrics ?? rr) as Record<string, unknown>;
    const num = (k: string, alt?: string): number => {
      const v = m[k] ?? (alt ? m[alt] : undefined);
      return typeof v === 'number' ? v : Number(v) || 0;
    };
    rows.push({
      preset_id: String(rr.preset_id ?? rr.id ?? ''),
      name: String(rr.label ?? rr.name ?? rr.preset_id ?? ''),
      coverage_pct: num('coverage', 'coverage_pct') * 100 <= 100 ? num('coverage', 'coverage_pct') * 100 : num('coverage', 'coverage_pct'),
      throughput_mbps: num('est_throughput_mbps', 'throughput_mbps'),
      resilience_pct: num('resilience_score', 'resilience') * 100,
      fairness: num('fairness'),
      cost_usd: num('deployment_cost_usd', 'cost_usd'),
    });
  }
  return rows.length > 0
    ? { rows, assumptions: Array.isArray(d.assumptions) ? d.assumptions.map(String) : undefined }
    : null;
}

function parseSweep(raw: unknown): SweepResponse | null {
  if (raw === null || typeof raw !== 'object') return null;
  const d = raw as Record<string, unknown>;
  const ptsRaw: unknown = d.points ?? d.rows ?? d.sweep ?? d.results;
  if (!Array.isArray(ptsRaw)) return null;
  const points: SweepResponse['points'] = [];
  for (const p of ptsRaw) {
    if (p === null || typeof p !== 'object') continue;
    const pp = p as Record<string, unknown>;
    const b = typeof pp.budget_usd === 'number' ? pp.budget_usd : typeof pp.budget === 'number' ? pp.budget : NaN;
    const c = typeof pp.coverage_pct === 'number' ? pp.coverage_pct : typeof pp.coverage === 'number' ? pp.coverage : NaN;
    if (Number.isFinite(b) && Number.isFinite(c)) {
      // backend ships coverage as a 0-1 fraction; API docstrings promise percent here
      points.push({ budget_usd: b, coverage_pct: c <= 1 ? c * 100 : c });
    }
  }
  if (points.length === 0) return null;
  points.sort((a, b) => a.budget_usd - b.budget_usd);
  if (typeof d.knee_budget_usd === 'number') {
    return { points, knee_budget_usd: d.knee_budget_usd };
  }
  // smallest budget reaching 90% of best coverage, else the best-coverage budget
  const best = points[points.length - 1].coverage_pct;
  const knee = points.find((p) => p.coverage_pct >= best * 0.9);
  return { points, knee_budget_usd: knee?.budget_usd ?? null };
}

function parseTiers(raw: unknown): TierInfo[] {
  const arr = Array.isArray(raw)
    ? raw
    : raw !== null && typeof raw === 'object' && Array.isArray((raw as Record<string, unknown>).tiers)
      ? ((raw as Record<string, unknown>).tiers as unknown[])
      : [];
  const out: TierInfo[] = [];
  for (const t of arr) {
    if (t === null || typeof t !== 'object') continue;
    const tt = t as Record<string, unknown>;
    const bboxRaw = tt.bbox ?? tt.bounds;
    const bbox = Array.isArray(bboxRaw) && bboxRaw.every((v) => typeof v === 'number')
      ? (bboxRaw as [number, number, number, number])
      : undefined;
    out.push({
      id: String(tt.id ?? ''),
      name: String(tt.name ?? tt.id ?? ''),
      description: typeof tt.description === 'string' ? tt.description : undefined,
      bbox,
    });
  }
  return out;
}

function parseClusters(raw: unknown): ClusterInfo[] {
  const arr = Array.isArray(raw)
    ? raw
    : raw !== null && typeof raw === 'object' && Array.isArray((raw as Record<string, unknown>).clusters)
      ? ((raw as Record<string, unknown>).clusters as unknown[])
      : [];
  const out: ClusterInfo[] = [];
  for (const c of arr) {
    if (c === null || typeof c !== 'object') continue;
    const cc = c as Record<string, unknown>;
    const poly = ring(cc.polygon ?? cc.geometry ?? cc.coordinates);
    if (!poly) continue;
    const centroidRaw = cc.centroid;
    const centroid =
      centroidRaw !== null && typeof centroidRaw === 'object' &&
      typeof (centroidRaw as Record<string, unknown>).lat === 'number' &&
      typeof (centroidRaw as Record<string, unknown>).lon === 'number'
        ? { lat: (centroidRaw as Record<string, unknown>).lat as number, lon: (centroidRaw as Record<string, unknown>).lon as number }
        : centroidOf(poly);
    out.push({
      id: String(cc.id ?? cc.cluster_id ?? ''),
      name: typeof cc.name === 'string' ? cc.name : undefined,
      polygon: poly,
      centroid,
    });
  }
  return out;
}

function parseAnchors(raw: unknown): AnchorInfo[] {
  const arr = Array.isArray(raw)
    ? raw
    : raw !== null && typeof raw === 'object' && Array.isArray((raw as Record<string, unknown>).anchors)
      ? ((raw as Record<string, unknown>).anchors as unknown[])
      : [];
  const out: AnchorInfo[] = [];
  for (const a of arr) {
    if (a === null || typeof a !== 'object') continue;
    const aa = a as Record<string, unknown>;
    const lat = typeof aa.lat === 'number' ? aa.lat : null;
    const lon = typeof aa.lon === 'number' ? aa.lon : null;
    if (lat == null || lon == null) continue;
    out.push({
      id: String(aa.id ?? ''),
      name: typeof aa.name === 'string' ? aa.name : undefined,
      lat,
      lon,
    });
  }
  return out;
}

function parseZones(raw: unknown): PriorityZone[] {
  const arr = Array.isArray(raw)
    ? raw
    : raw !== null && typeof raw === 'object' && Array.isArray((raw as Record<string, unknown>).zones)
      ? ((raw as Record<string, unknown>).zones as unknown[])
      : [];
  const out: PriorityZone[] = [];
  for (const z of arr) {
    if (z === null || typeof z !== 'object') continue;
    const zz = z as Record<string, unknown>;
    const poly = ring(zz.polygon ?? zz.geometry ?? zz.coordinates);
    if (!poly) continue;
    out.push({ id: String(zz.id ?? ''), name: typeof zz.name === 'string' ? zz.name : undefined, polygon: poly });
  }
  return out;
}

function parseCompleteness(raw: unknown): CompletenessResponse | null {
  if (raw === null || typeof raw !== 'object') return null;
  const d = raw as Record<string, unknown>;
  const nRaw: unknown = d.neighborhoods ?? d.barrios;
  if (!Array.isArray(nRaw)) return null;
  const neighborhoods: CompletenessNeighborhood[] = [];
  for (const n of nRaw) {
    if (n === null || typeof n !== 'object') continue;
    const nn = n as Record<string, unknown>;
    neighborhoods.push({
      name: String(nn.name ?? nn.barrio ?? ''),
      buildings: typeof nn.buildings === 'number' ? nn.buildings : Number(nn.buildings) || 0,
      measured_pct: typeof nn.measured_pct === 'number'
        ? nn.measured_pct
        : typeof nn.measured === 'number' ? nn.measured : 0,
      places: typeof nn.places === 'number' ? nn.places : Number(nn.places) || 0,
    });
  }
  return {
    neighborhoods,
    unresolved_barrios: Array.isArray(d.unresolved_barrios) ? d.unresolved_barrios.map(String) : [],
    unresolved_anchors: Array.isArray(d.unresolved_anchors) ? d.unresolved_anchors.map(String) : [],
  };
}

function parseNeighborhoods(raw: unknown): NeighborhoodInfo[] {
  // backend: GeoJSON FeatureCollection (Polygon features, name in properties)
  const d = (raw ?? {}) as Record<string, unknown>;
  const list: unknown[] = Array.isArray(raw)
    ? (raw as unknown[])
    : Array.isArray(d.features)
      ? (d.features as unknown[])
      : Array.isArray(d.items)
        ? (d.items as unknown[])
        : [];
  const out: NeighborhoodInfo[] = [];
  for (const n of list) {
    if (n === null || typeof n !== 'object') continue;
    const nn = n as Record<string, unknown>;
    const props = (nn.properties ?? nn) as Record<string, unknown>;
    const bboxRaw = nn.bbox ?? props.bbox ?? nn.bounds;
    let bbox: [number, number, number, number] | undefined = Array.isArray(bboxRaw) &&
      bboxRaw.length === 4 &&
      bboxRaw.every((v) => typeof v === 'number')
      ? (bboxRaw as [number, number, number, number])
      : undefined;
    if (!bbox) {
      // derive bbox from the polygon ring coordinates
      const geom = nn.geometry as Record<string, unknown> | undefined;
      const coords = geom && (geom.coordinates as number[][][] | number[][][][]);
      if (Array.isArray(coords)) {
        let minX = 180, minY = 90, maxX = -180, maxY = -90;
        const walk = (c: unknown): void => {
          if (Array.isArray(c) && typeof c[0] === 'number') {
            minX = Math.min(minX, c[0] as number); maxX = Math.max(maxX, c[0] as number);
            minY = Math.min(minY, c[1] as number); maxY = Math.max(maxY, c[1] as number);
          } else if (Array.isArray(c)) c.forEach(walk);
        };
        walk(coords);
        if (maxX > minX) bbox = [minX, minY, maxX, maxY];
      }
    }
    out.push({
      id: String(props.id ?? props.name ?? ''),
      name: String(props.name ?? props.id ?? ''),
      bbox,
    });
  }
  return out;
}

// ---------------------------------------------------------------------------

interface EconState {
  // presets + demand
  presets: PresetInfo[];
  activePresetId: string | null;
  demand: DemandResponse | null;
  demandCurve: DemandCurveKind;
  demandLoading: boolean;

  // preset comparison
  compareResult: CompareResponse | null;
  compareBudget: number;
  compareLoading: boolean;

  // budget sweep (coverage vs investment)
  sweep: SweepResponse | null;
  sweepBudgets: number[];
  sweepLoading: boolean;

  // hardware catalog
  hardwareCatalog: HardwareProfile[];
  hardwareCategory: string | null;
  hardwareLoading: boolean;

  // deployment costs (selected project)
  bomSummary: CostsSummary | null;
  costsLoading: boolean;
  currency: 'usd' | 'pyg';

  // area planner
  neighborhoods: NeighborhoodInfo[];
  areaNeighborhoodId: string | null;
  areaBudget: number;
  areaResult: AreaPlanResult | null;
  areaLoading: boolean;

  // geo tiers + overlays
  geoTiers: TierInfo[];
  activeTier: GeoTierId;
  eco: EcoPoi[];
  ecoOverlayOn: boolean;
  ecoClassFilter: string | null;
  clusters: ClusterInfo[];
  clustersOverlayOn: boolean;
  anchors: AnchorInfo[];
  anchorsOverlayOn: boolean;
  priorityZones: PriorityZone[];
  priorityZonesOverlayOn: boolean;
  completeness: CompletenessResponse | null;
  completenessLoading: boolean;

  // camera
  flyToBounds: [number, number, number, number] | null;

  // actions
  requestFlyToBounds: (bbox: [number, number, number, number]) => void;
  loadPresets: () => Promise<void>;
  setActivePreset: (id: string) => void;
  setDemandCurve: (c: DemandCurveKind) => void;
  loadDemand: () => Promise<void>;
  setCompareBudget: (v: number) => void;
  runCompare: () => Promise<void>;
  setSweepBudgets: (v: number[]) => void;
  runSweep: () => Promise<void>;
  setHardwareCategory: (c: string | null) => void;
  loadHardware: () => Promise<void>;
  importHardware: (rows: HardwareImportRow[]) => Promise<{ imported: number; rejected: { name?: string; reason: string }[] }>;
  loadCosts: (projectId: string) => Promise<void>;
  setCurrency: (c: 'usd' | 'pyg') => void;
  loadNeighborhoods: () => Promise<void>;
  setAreaNeighborhood: (id: string | null) => void;
  setAreaBudget: (v: number) => void;
  runAreaPlan: (bbox: [number, number, number, number]) => Promise<void>;
  setActiveTier: (id: GeoTierId) => void;
  setEcoOverlay: (on: boolean) => void;
  setEcoClassFilter: (c: string | null) => void;
  loadEco: () => Promise<void>;
  setClustersOverlay: (on: boolean) => void;
  loadClusters: () => Promise<void>;
  setAnchorsOverlay: (on: boolean) => void;
  loadAnchors: () => Promise<void>;
  setPriorityZonesOverlay: (on: boolean) => void;
  loadPriorityZones: () => Promise<void>;
  loadCompleteness: () => Promise<void>;
}

export interface AreaPlanResult {
  coverage_pct: number | null;
  cost_usd: number | null;
  nodes: number;
  edges: number;
  bom: { item: string; qty: number; unit_usd: number; subtotal_usd: number; category?: string }[];
  bom_total_usd: number | null;
  /** true only when the response echoes the requested bbox/scope — else numbers may be city-wide */
  scopeConfirmed: boolean;
}

// ---------------------------------------------------------------------------
// client-side sweep derivation (honest fallback while /api/optimize/sweep
// is pending): one greedy optimizer run per budget, coverage read from
// objective_values (population preferred, building fallback; fraction → %).
// ---------------------------------------------------------------------------

function coveragePctFrom(v: unknown): number | null {
  if (typeof v !== 'number' || !Number.isFinite(v)) return null;
  return v <= 1 ? v * 100 : v;
}

async function deriveSweep(budgets: number[]): Promise<SweepResponse | null> {
  const points: SweepResponse['points'] = [];
  for (const budget of budgets) {
    const res = await api.optimize({
      strategy: 'greedy',
      budget_usd: budget,
      gateway_count: 2,
      min_link_margin_db: 10,
      max_relays: 60,
      required_redundancy: 1,
      seed: 42,
    });
    const obj: unknown = res?.result.objective_values;
    if (obj === null || typeof obj !== 'object') continue;
    const o = obj as Record<string, unknown>;
    const cov =
      coveragePctFrom(o.max_population_coverage) ??
      coveragePctFrom(o.max_building_coverage) ??
      coveragePctFrom(o.coverage_pct);
    if (cov === null) continue;
    points.push({ budget_usd: budget, coverage_pct: cov });
  }
  if (points.length === 0) return null;
  points.sort((a, b) => a.budget_usd - b.budget_usd);
  return { points, knee_budget_usd: null, derived: true };
}

export const useEconStore = create<EconState>((set, get) => ({
  presets: [],
  activePresetId: null,
  demand: null,
  demandCurve: 'business',
  demandLoading: false,

  compareResult: null,
  compareBudget: 5000,
  compareLoading: false,

  sweep: null,
  sweepBudgets: DEFAULT_SWEEP_BUDGETS,
  sweepLoading: false,

  hardwareCatalog: [],
  hardwareCategory: null,
  hardwareLoading: false,

  bomSummary: null,
  costsLoading: false,
  currency: 'usd',

  neighborhoods: [],
  areaNeighborhoodId: null,
  areaBudget: 5000,
  areaResult: null,
  areaLoading: false,

  geoTiers: [],
  activeTier: 'tier1_priority',
  eco: [],
  ecoOverlayOn: false,
  ecoClassFilter: null,
  clusters: [],
  clustersOverlayOn: false,
  anchors: [],
  anchorsOverlayOn: false,
  priorityZones: [],
  priorityZonesOverlayOn: false,
  completeness: null,
  completenessLoading: false,

  flyToBounds: null,
  requestFlyToBounds: (bbox) => set({ flyToBounds: [...bbox] as [number, number, number, number] }),

  loadPresets: async () => {
    if (get().presets.length > 0) return;
    const raw = await api.presets();
    if (!raw) return;
    const presets = parsePresets(raw);
    set({ presets });
    if (presets.length > 0 && get().activePresetId === null) {
      set({ activePresetId: presets[0].id });
    }
  },

  setActivePreset: (id) => set({ activePresetId: id, demand: null }),

  setDemandCurve: (c) => set({ demandCurve: c, demand: null }),

  loadDemand: async () => {
    const { activePresetId, demandCurve } = get();
    if (!activePresetId) return;
    set({ demandLoading: true });
    const raw = await api.presetDemand(activePresetId, demandCurve);
    set({ demandLoading: false, demand: parseDemand(raw) });
  },

  setCompareBudget: (v) => set({ compareBudget: v }),

  runCompare: async () => {
    set({ compareLoading: true });
    const raw = await api.optimizeCompare(get().compareBudget);
    set({ compareLoading: false, compareResult: parseCompare(raw) });
  },

  setSweepBudgets: (v) =>
    set({ sweepBudgets: [...new Set(v.filter((b) => Number.isFinite(b) && b > 0))].sort((a, b) => a - b) }),

  runSweep: async () => {
    const budgets = get().sweepBudgets;
    if (budgets.length === 0) return;
    set({ sweepLoading: true });
    const raw = await api.optimizeSweep(budgets);
    let sweep = parseSweep(raw);
    if (sweep === null) {
      // sweep route missing → derive honestly from per-budget optimizer runs
      sweep = await deriveSweep(budgets);
    }
    set({ sweepLoading: false, sweep });
  },

  setHardwareCategory: (c) => set({ hardwareCategory: c }),

  loadHardware: async () => {
    set({ hardwareLoading: true });
    const list = await api.listHardware();
    set({
      hardwareLoading: false,
      hardwareCatalog: Array.isArray(list) ? list : [],
    });
  },

  importHardware: async (rows) => {
    const res = await api.hardwareImport(rows);
    if (res) {
      await get().loadHardware();
      return { imported: res.imported ?? 0, rejected: Array.isArray(res.rejected) ? res.rejected : [] };
    }
    return { imported: 0, rejected: [{ reason: 'import endpoint unavailable' }] };
  },

  loadCosts: async (projectId) => {
    set({ costsLoading: true });
    const res = await api.costsSummary(projectId);
    set({ costsLoading: false, bomSummary: res });
  },

  setCurrency: (c) => set({ currency: c }),

  loadNeighborhoods: async () => {
    if (get().neighborhoods.length > 0) return;
    const raw = await api.geoNeighborhoods();
    if (!raw) return;
    set({ neighborhoods: parseNeighborhoods(raw) });
  },

  setAreaNeighborhood: (id) => set({ areaNeighborhoodId: id, areaResult: null }),
  setAreaBudget: (v) => set({ areaBudget: v }),

  runAreaPlan: async (bbox) => {
    set({ areaLoading: true });
    const budget = get().areaBudget;
    const raw = await api.optimizeArea({
      strategy: 'greedy',
      budget_usd: budget,
      gateway_count: 2,
      min_link_margin_db: 10,
      max_relays: 60,
      required_redundancy: 1,
      seed: 42,
      bbox,
    });
    set({ areaLoading: false });
    const r = raw?.result;
    if (!r) {
      set({ areaResult: null });
      return;
    }
    // scope echo: the API must confirm it optimized OUR bbox; silent-ignore
    // (e.g. unknown-field Pydantic drop) would present city-wide numbers as
    // the area plan, so gate every number below on this flag.
    const sameBbox = (v: unknown): boolean =>
      Array.isArray(v) && v.length === 4 && v.every((x, i) => typeof x === 'number' && Math.abs(x - bbox[i]) < 1e-9);
    const topRaw: Record<string, unknown> =
      raw !== null && typeof raw === 'object' ? (raw as unknown as Record<string, unknown>) : {};
    const scopeRaw: unknown = topRaw.area_filter ?? r.area_filter ?? topRaw.scope ?? r.scope;
    const scopeObj: Record<string, unknown> | null =
      scopeRaw !== null && typeof scopeRaw === 'object' ? (scopeRaw as Record<string, unknown>) : null;
    const scopeConfirmed =
      r.area_scoped === true ||
      sameBbox(topRaw.bbox) ||
      sameBbox(r.bbox) ||
      (scopeObj !== null && (sameBbox(scopeObj.bbox) || scopeObj.area_scoped === true));
    const bomRaw: unknown = topRaw.bom_summary ?? r.bom_summary;
    const bomList: unknown[] = Array.isArray(bomRaw)
      ? (bomRaw as unknown[])
      : bomRaw !== null && typeof bomRaw === 'object' && Array.isArray((bomRaw as Record<string, unknown>).bom)
        ? ((bomRaw as Record<string, unknown>).bom as unknown[])
        : [];
    const objectives = (r.objective_values ?? {}) as Record<string, unknown>;
    const coverageFrac = typeof objectives.max_population_coverage === 'number' ? objectives.max_population_coverage : undefined;
    const bom = bomList
      .filter((b): b is Record<string, unknown> => b !== null && typeof b === 'object')
      .map((b) => ({
        item: String(b.item ?? b.description ?? b.kind ?? ''),
        qty: typeof b.qty === 'number' ? b.qty : Number(b.qty) || 0,
        unit_usd: typeof b.unit_usd === 'number' ? b.unit_usd : typeof b.unit_cost_usd === 'number' ? b.unit_cost_usd : 0,
        subtotal_usd: typeof b.subtotal_usd === 'number'
          ? b.subtotal_usd
          : typeof b.total_usd === 'number' ? b.total_usd : 0,
        category: typeof b.category === 'string' ? b.category : undefined,
      }));
    const bomTotal = typeof (bomRaw as Record<string, unknown> | null)?.total_usd === 'number'
      ? (bomRaw as Record<string, unknown>).total_usd as number
      : bom.reduce((s, b) => s + b.subtotal_usd, 0);
    set({
      areaResult: {
        coverage_pct: typeof r.coverage_pct === 'number'
          ? r.coverage_pct
          : coverageFrac !== undefined
            ? coverageFrac * 100
            : null,
        cost_usd: typeof r.cost_usd === 'number'
          ? r.cost_usd
          : typeof objectives.min_cost === 'number' ? objectives.min_cost : null,
        nodes: Array.isArray(r.selected_nodes) ? r.selected_nodes.length : 0,
        edges: Array.isArray(r.selected_edges) ? r.selected_edges.length : 0,
        bom,
        bom_total_usd:
          typeof r.bom_total_usd === 'number'
            ? r.bom_total_usd
            : bomTotal > 0
              ? bomTotal
              : null,
        scopeConfirmed,
      },
    });
  },

  setActiveTier: (id) => {
    set({ activeTier: id });
    const tier = GEO_TIERS.find((t) => t.id === id);
    if (tier) get().requestFlyToBounds(tier.bbox);
  },

  setEcoOverlay: (on) => {
    set({ ecoOverlayOn: on });
    if (on && get().eco.length === 0) void get().loadEco();
  },
  setEcoClassFilter: (c) => {
    set({ ecoClassFilter: c });
    void get().loadEco();
  },
  loadEco: async () => {
    const cls = get().ecoClassFilter;
    const raw = await api.geoEco(cls ?? undefined);
    if (!raw) {
      set({ eco: get().eco });
      return;
    }
    set({ eco: poisFrom(raw, 'other') });
  },

  setClustersOverlay: (on) => {
    set({ clustersOverlayOn: on });
    if (on && get().clusters.length === 0) void get().loadClusters();
  },
  loadClusters: async () => {
    const raw = await api.geoClusters();
    if (!raw) return;
    set({ clusters: parseClusters(raw) });
  },

  setAnchorsOverlay: (on) => {
    set({ anchorsOverlayOn: on });
    if (on && get().anchors.length === 0) void get().loadAnchors();
  },
  loadAnchors: async () => {
    const raw = await api.geoAnchors();
    if (!raw) return;
    set({ anchors: parseAnchors(raw) });
  },

  setPriorityZonesOverlay: (on) => {
    set({ priorityZonesOverlayOn: on });
    if (on && get().priorityZones.length === 0) void get().loadPriorityZones();
  },
  loadPriorityZones: async () => {
    const raw = await api.geoPriorityZones();
    if (!raw) return;
    set({ priorityZones: parseZones(raw) });
  },

  loadCompleteness: async () => {
    set({ completenessLoading: true });
    const raw = await api.geoCompleteness();
    set({ completenessLoading: false, completeness: parseCompleteness(raw) });
  },
}));
