import { create } from 'zustand';
import type {
  BuildingInfo,
  CameraPreset,
  MeshNode,
  MeshNodeType,
} from '../lib/types';
import type { MeasureMode } from '../lib/measure';
import type {
  BlackoutResponse,
  CandidateGraph,
  CoverageResult,
  OptimizeResponse,
  TrafficResponse,
} from '../lib/api';
import { api } from '../lib/api';

export type AppMode =
  | 'explore'
  | 'build'
  | 'link'
  | 'optimize'
  | 'traffic'
  | 'blackout'
  | 'compare'
  | 'export'
  | 'econ';

export interface ModeMeta {
  id: AppMode;
  label: string;
  icon: string;
  description: string;
}

export const MODES: ModeMeta[] = [
  { id: 'explore', label: 'Explore', icon: 'explore', description: 'Inspect terrain and buildings' },
  { id: 'build', label: 'Build', icon: 'build', description: 'Place mesh nodes on the map' },
  { id: 'link', label: 'Link', icon: 'link', description: 'Pick two nodes to analyze a link' },
  { id: 'optimize', label: 'Optimize', icon: 'optimize', description: 'Tune placement and RF parameters' },
  { id: 'traffic', label: 'Traffic', icon: 'traffic', description: 'Simulate network traffic flows' },
  { id: 'blackout', label: 'Blackout', icon: 'blackout', description: 'Test resilience to failures' },
  { id: 'compare', label: 'Compare', icon: 'compare', description: 'Compare design scenarios' },
  { id: 'export', label: 'Export', icon: 'export', description: 'Export designs and reports' },
  { id: 'econ', label: 'Economy & Hardware', icon: 'econ', description: 'Costs, hardware, demand' },
];

export interface LayerState {
  terrain3d: boolean;
  buildings: boolean;
  hillshade: boolean;
  roads: boolean;
  water: boolean;
  boundaries: boolean;
  labels: boolean;
  nodes: boolean;
  coverage: boolean;
}

export const DEFAULT_PARAMS: Record<MeshNodeType, MeshNode['params']> = {
  'rooftop-relay': { frequencyMHz: 5800, txPowerDbm: 23, antennaGainDbi: 19, azimuthDeg: 0, beamwidthDeg: 60, rxSensitivityDbm: -78, channelBandwidthMHz: 40, powerWatts: 15, batteryWh: 0, solarWatts: 0, hardwareFailureProb: 0.02, costUsd: 480 },
  tower: { frequencyMHz: 5800, txPowerDbm: 27, antennaGainDbi: 21, azimuthDeg: 0, beamwidthDeg: 90, rxSensitivityDbm: -80, channelBandwidthMHz: 40, powerWatts: 60, batteryWh: 0, solarWatts: 0, hardwareFailureProb: 0.01, costUsd: 3200 },
  directional: { frequencyMHz: 5800, txPowerDbm: 24, antennaGainDbi: 23, azimuthDeg: 0, beamwidthDeg: 12, rxSensitivityDbm: -82, channelBandwidthMHz: 40, powerWatts: 12, batteryWh: 0, solarWatts: 0, hardwareFailureProb: 0.02, costUsd: 350 },
  omni: { frequencyMHz: 5800, txPowerDbm: 22, antennaGainDbi: 8, azimuthDeg: 0, beamwidthDeg: 360, rxSensitivityDbm: -76, channelBandwidthMHz: 40, powerWatts: 10, batteryWh: 0, solarWatts: 0, hardwareFailureProb: 0.02, costUsd: 220 },
  sector: { frequencyMHz: 5800, txPowerDbm: 25, antennaGainDbi: 17, azimuthDeg: 0, beamwidthDeg: 120, rxSensitivityDbm: -79, channelBandwidthMHz: 40, powerWatts: 18, batteryWh: 0, solarWatts: 0, hardwareFailureProb: 0.02, costUsd: 690 },
  'wifi-ap': { frequencyMHz: 2400, txPowerDbm: 20, antennaGainDbi: 5, azimuthDeg: 0, beamwidthDeg: 360, rxSensitivityDbm: -70, channelBandwidthMHz: 20, powerWatts: 8, batteryWh: 0, solarWatts: 0, hardwareFailureProb: 0.04, costUsd: 140 },
  'lora-gateway': { frequencyMHz: 915, txPowerDbm: 20, antennaGainDbi: 6, azimuthDeg: 0, beamwidthDeg: 360, rxSensitivityDbm: -124, channelBandwidthMHz: 0.125, powerWatts: 5, batteryWh: 200, solarWatts: 30, hardwareFailureProb: 0.03, costUsd: 380 },
  'internet-gateway': { frequencyMHz: 5800, txPowerDbm: 27, antennaGainDbi: 21, azimuthDeg: 0, beamwidthDeg: 90, rxSensitivityDbm: -80, channelBandwidthMHz: 80, powerWatts: 45, batteryWh: 0, solarWatts: 0, hardwareFailureProb: 0.01, costUsd: 2400 },
  'solar-repeater': { frequencyMHz: 5800, txPowerDbm: 24, antennaGainDbi: 19, azimuthDeg: 0, beamwidthDeg: 60, rxSensitivityDbm: -78, channelBandwidthMHz: 40, powerWatts: 12, batteryWh: 600, solarWatts: 200, hardwareFailureProb: 0.03, costUsd: 1200 },
  'battery-router': { frequencyMHz: 5800, txPowerDbm: 22, antennaGainDbi: 8, azimuthDeg: 0, beamwidthDeg: 360, rxSensitivityDbm: -76, channelBandwidthMHz: 20, powerWatts: 6, batteryWh: 400, solarWatts: 50, hardwareFailureProb: 0.04, costUsd: 310 },
};

export const NODE_TYPE_LABEL: Record<MeshNodeType, string> = {
  'rooftop-relay': 'Rooftop Relay',
  tower: 'Tower',
  directional: 'Directional',
  omni: 'Omni',
  sector: 'Sector',
  'wifi-ap': 'Wi-Fi AP',
  'lora-gateway': 'LoRa Gateway',
  'internet-gateway': 'Internet Gateway',
  'solar-repeater': 'Solar Repeater',
  'battery-router': 'Battery Router',
};

const DEFAULT_CAMERA: CameraPreset = {
  name: 'Default',
  lon: -57.635,
  lat: -25.284,
  zoom: 13.2,
  pitch: 55,
  bearing: -15,
};

interface MeshState {
  mode: AppMode;
  nodes: MeshNode[];
  selectedNodeId: string | null;
  linkPair: [string | null, string | null];
  buildingUnderCursor: BuildingInfo | null;
  selectedBuilding: BuildingInfo | null;
  layers: LayerState;
  terrainExaggeration: number;
  layerOpacity: Record<string, number>;
  cameraPresets: CameraPreset[];
  buildType: MeshNodeType;
  measureMode: MeasureMode;
  measurePoints: [number, number][];
  flyToPreset: CameraPreset | null;
  requestFlyTo: (p: CameraPreset) => void;
  setMode: (m: AppMode) => void;
  addNode: (n: MeshNode) => void;
  updateNode: (id: string, patch: Partial<Omit<MeshNode, 'id'>>) => void;
  removeNode: (id: string) => void;
  selectNode: (id: string | null) => void;
  setLinkSlot: (id: string) => void;
  setBuilding: (b: BuildingInfo | null) => void;
  setBuildingUnderCursor: (b: BuildingInfo | null) => void;
  toggleLayer: (k: keyof LayerState) => void;
  setExaggeration: (v: number) => void;
  setLayerOpacity: (k: string, v: number) => void;
  saveCameraPreset: (p: CameraPreset) => void;
  setBuildType: (t: MeshNodeType) => void;
  setMeasureMode: (m: MeasureMode) => void;
  addMeasurePoint: (p: [number, number]) => void;
  clearMeasure: () => void;

  // Link analysis slots (kept in sync with linkPair by setLinkSlot)
  linkNodes: { a: MeshNode | null; b: MeshNode | null };
  setLinkNodes: (patch: { a?: MeshNode | null; b?: MeshNode | null }) => void;

  // Coverage
  coverageResult: { nodeId: string; data: CoverageResult } | null;
  coverageLoading: boolean;
  setCoverageResult: (nodeId: string, data: CoverageResult) => void;
  setCoverageLoading: (v: boolean) => void;

  // Candidate relays
  candidateGraph: CandidateGraph | null;
  candidatesLoading: boolean;
  candidatesVisible: boolean;
  candidatesError: boolean;
  setCandidates: (g: CandidateGraph | null) => void;
  setCandidatesLoading: (v: boolean) => void;
  setCandidatesVisible: (v: boolean) => void;
  setCandidatesError: (v: boolean) => void;

  // Optimization
  optimizeResult: OptimizeResponse | null;
  optimizeLoading: boolean;
  optimizeSelection: { edges: { a: string; b: string; capacityMbps: number | null }[]; baseline: boolean } | null;
  setOptimizeResult: (r: OptimizeResponse | null) => void;
  setOptimizeLoading: (v: boolean) => void;
  setOptimizeSelection: (sel: { edges: { a: string; b: string; capacityMbps: number | null }[]; baseline: boolean } | null) => void;

  // Traffic simulation playback
  simResult: TrafficResponse | null;
  simTimeIndex: number;
  simPlaying: boolean;
  simSpeed: number;
  setSimResult: (r: TrafficResponse | null) => void;
  setSimTimeIndex: (i: number) => void;
  setSimPlaying: (v: boolean) => void;
  setSimSpeed: (v: number) => void;

  // Blackout simulation playback
  blackoutResult: BlackoutResponse | null;
  blackIndex: number;
  setBlackoutResult: (r: BlackoutResponse | null) => void;
  setBlackIndex: (i: number) => void;

  // Which result timeline.tsx plays back
  playbackKind: 'traffic' | 'blackout' | null;

  // Traffic geo-failure epicenter picking
  geoPickMode: boolean;
  simEpicenter: { lat: number; lon: number } | null;
  setGeoPickMode: (v: boolean) => void;
  setSimEpicenter: (p: { lat: number; lon: number } | null) => void;

  // Project store
  projectId: string | null;
  projectName: string;
  projectDirty: boolean;
  projectSaving: boolean;
  setProjectName: (n: string) => void;
  saveProject: () => Promise<void>;
  scheduleAutosave: () => void;
}

let nodeCounter = 0;

let autosaveTimer: ReturnType<typeof setTimeout> | undefined = undefined;

export const useMeshStore = create<MeshState>((set, get) => ({
  mode: 'explore',
  nodes: [],
  selectedNodeId: null,
  linkPair: [null, null],
  buildingUnderCursor: null,
  selectedBuilding: null,
  layers: {
    terrain3d: true,
    buildings: true,
    hillshade: true,
    roads: true,
    water: true,
    boundaries: true,
    labels: true,
    nodes: true,
    coverage: false,
  },
  terrainExaggeration: 1.4,
  layerOpacity: { buildings: 0.92, roads: 0.8, water: 1, boundaries: 0.7 },
  cameraPresets: [
    DEFAULT_CAMERA,
    { name: 'Centro', lon: -57.6306, lat: -25.2849, zoom: 15.5, pitch: 65, bearing: -20 },
    { name: 'Puerto', lon: -57.6167, lat: -25.279, zoom: 14.2, pitch: 60, bearing: 35 },
  ],
  buildType: 'rooftop-relay',
  measureMode: null,
  measurePoints: [],
  flyToPreset: null,
  requestFlyTo: (p) => set({ flyToPreset: { ...p } }),
  setMode: (mode) => set({ mode, selectedNodeId: null }),
  addNode: (n) => {
    set((s) => ({ nodes: [...s.nodes, n] }));
    get().scheduleAutosave();
  },
  updateNode: (id, patch) => {
    set((s) => ({
      nodes: s.nodes.map((n) => (n.id === id ? { ...n, ...patch } : n)),
    }));
    get().scheduleAutosave();
  },
  removeNode: (id) => {
    set((s) => ({
      nodes: s.nodes.filter((n) => n.id !== id),
      selectedNodeId: s.selectedNodeId === id ? null : s.selectedNodeId,
      linkPair: [
        s.linkPair[0] === id ? null : s.linkPair[0],
        s.linkPair[1] === id ? null : s.linkPair[1],
      ],
      linkNodes: {
        a: s.linkNodes.a?.id === id ? null : s.linkNodes.a,
        b: s.linkNodes.b?.id === id ? null : s.linkNodes.b,
      },
    }));
    get().scheduleAutosave();
  },
  selectNode: (id) => set({ selectedNodeId: id, selectedBuilding: null }),
  setLinkSlot: (id) =>
    set((s) => {
      const [a, b] = s.linkPair;
      const node = s.nodes.find((n) => n.id === id) ?? null;
      let linkNodes = s.linkNodes;
      if (a === null) {
        linkNodes = { a: node, b: s.linkNodes.b };
        return { linkPair: [id, null], linkNodes };
      }
      if (b === null) {
        if (a === id) return { linkPair: [a, null], linkNodes: { a: node, b: null } };
        linkNodes = { a: s.linkNodes.a, b: node };
        return { linkPair: [a, id], linkNodes };
      }
      linkNodes = { a: s.linkNodes.b, b: node };
      return { linkPair: [b, id], linkNodes };
    }),
  setBuilding: (b) => set({ selectedBuilding: b, selectedNodeId: null }),
  setBuildingUnderCursor: (b) => set({ buildingUnderCursor: b }),
  toggleLayer: (k) => set((s) => ({ layers: { ...s.layers, [k]: !s.layers[k] } })),
  setExaggeration: (v) => set({ terrainExaggeration: v }),
  setLayerOpacity: (k, v) =>
    set((s) => ({ layerOpacity: { ...s.layerOpacity, [k]: v } })),
  saveCameraPreset: (p) =>
    set((s) => ({
      cameraPresets: [...s.cameraPresets.filter((c) => c.name !== p.name), p],
    })),
  setBuildType: (t) => set({ buildType: t }),
  setMeasureMode: (m) =>
    set({ measureMode: m, measurePoints: m === null ? [] : [] }),
  addMeasurePoint: (p) =>
    set((s) => ({ measurePoints: [...s.measurePoints, p] })),
  clearMeasure: () => set({ measurePoints: [] }),

  linkNodes: { a: null, b: null },
  setLinkNodes: (patch) => set((s) => ({ linkNodes: { ...s.linkNodes, ...patch } })),

  coverageResult: null,
  coverageLoading: false,
  setCoverageResult: (nodeId, data) => set({ coverageResult: { nodeId, data } }),
  setCoverageLoading: (v) => set({ coverageLoading: v }),

  candidateGraph: null,
  candidatesLoading: false,
  candidatesVisible: false,
  candidatesError: false,
  setCandidates: (g) => set({ candidateGraph: g }),
  setCandidatesLoading: (v) => set({ candidatesLoading: v }),
  setCandidatesVisible: (v) => set({ candidatesVisible: v }),
  setCandidatesError: (v) => set({ candidatesError: v }),

  optimizeResult: null,
  optimizeLoading: false,
  optimizeSelection: null,
  setOptimizeResult: (r) => set({ optimizeResult: r }),
  setOptimizeLoading: (v) => set({ optimizeLoading: v }),
  setOptimizeSelection: (sel) => set({ optimizeSelection: sel }),

  simResult: null,
  simTimeIndex: 0,
  simPlaying: false,
  simSpeed: 1,
  setSimResult: (r) =>
    set({ simResult: r, simTimeIndex: 0, playbackKind: r ? 'traffic' : get().blackoutResult ? 'blackout' : null }),
  setSimTimeIndex: (i) => set({ simTimeIndex: i }),
  setSimPlaying: (v) => set({ simPlaying: v }),
  setSimSpeed: (v) => set({ simSpeed: v }),

  blackoutResult: null,
  blackIndex: 0,
  setBlackoutResult: (r) =>
    set({ blackoutResult: r, blackIndex: 0, playbackKind: r ? 'blackout' : get().simResult ? 'traffic' : null }),
  setBlackIndex: (i) => set({ blackIndex: i }),

  playbackKind: null,

  geoPickMode: false,
  simEpicenter: null,
  setGeoPickMode: (v) => set({ geoPickMode: v }),
  setSimEpicenter: (p) => set({ simEpicenter: p }),

  projectId: null,
  projectName: 'Asunción mesh',
  projectDirty: false,
  projectSaving: false,
  setProjectName: (n) => set({ projectName: n, projectDirty: true }),
  saveProject: async () => {
    const s = get();
    if (s.projectSaving) return;
    set({ projectSaving: true });
    try {
      let id = s.projectId;
      if (!id) {
        const created = await api.createProject(s.projectName);
        if (!created) {
          set({ projectSaving: false, projectDirty: true });
          return;
        }
        id = created.id;
      }
      // fire-and-forget per-node store; failures flip dirty back on
      const results = await api.saveProjectNodes(id, s.nodes);
      const ok = results.every((r) => r != null);
      set({ projectId: id, projectSaving: false, projectDirty: ok ? false : true });
    } catch {
      set({ projectSaving: false, projectDirty: true });
    }
  },
  scheduleAutosave: () => {
    set({ projectDirty: true });
    clearTimeout(autosaveTimer);
    autosaveTimer = setTimeout(() => {
      autosaveTimer = undefined;
      void get().saveProject();
    }, 3000);
  },
}));

export { DEFAULT_CAMERA };
export function nextNodeId(type: MeshNodeType): string {
  nodeCounter += 1;
  return `n${nodeCounter.toString().padStart(3, '0')}-${type.split('-')[0]}`;
}
