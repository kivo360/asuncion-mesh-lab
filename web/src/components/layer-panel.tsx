'use client';

import { useMeshStore, type LayerState } from '../state/store';
import { api } from '../lib/api';
import { sphericalAreaM2, pathDistanceM, formatDistance, formatArea } from '../lib/measure';

const LAYER_GROUPS: { key: keyof LayerState; label: string }[] = [
  { key: 'terrain3d', label: 'Terrain 3D' },
  { key: 'hillshade', label: 'Hillshade' },
  { key: 'buildings', label: 'Buildings' },
  { key: 'roads', label: 'Roads' },
  { key: 'water', label: 'Water' },
  { key: 'boundaries', label: 'Boundaries' },
  { key: 'labels', label: 'Labels' },
  { key: 'nodes', label: 'Mesh nodes' },
  { key: 'coverage', label: 'Coverage' },
];

function Switch({ on, onClick }: { on: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className={`mesh-switch ${on ? 'mesh-switch-on' : ''}`}
      role="switch"
      aria-checked={on}
    >
      <span className="mesh-switch-knob" />
    </button>
  );
}

function CandidateRelays() {
  const graph = useMeshStore((s) => s.candidateGraph);
  const visible = useMeshStore((s) => s.candidatesVisible);
  const loading = useMeshStore((s) => s.candidatesLoading);
  const error = useMeshStore((s) => s.candidatesError);
  const setGraph = useMeshStore((s) => s.setCandidates);
  const setLoading = useMeshStore((s) => s.setCandidatesLoading);
  const setVisible = useMeshStore((s) => s.setCandidatesVisible);
  const setError = useMeshStore((s) => s.setCandidatesError);

  const fetch = async () => {
    setLoading(true);
    setError(false);
    const res = await api.candidates();
    setLoading(false);
    if (!res) {
      setError(true);
      setGraph(null);
      return;
    }
    setGraph(res);
    setVisible(true);
  };

  const viable = graph?.edges.filter((e) => e.passes).length ?? 0;
  const fetched = graph !== null;

  return (
    <div>
      <div className="flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-[0.14em] text-faint">Candidate relays</span>
        {fetched && (
          <span className="num rounded border border-line px-1.5 py-0.5 text-[10px] text-muted">
            {graph?.candidates.length ?? 0}
          </span>
        )}
      </div>
      <div className="mt-1.5 flex items-center gap-2">
        {!fetched ? (
          <button
            onClick={fetch}
            disabled={loading}
            className="flex-1 rounded-[8px] border border-amber/50 bg-amber/10 px-2 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber transition-colors duration-150 hover:bg-amber/20 disabled:opacity-40"
          >
            {loading ? 'Fetching…' : 'Fetch candidates'}
          </button>
        ) : (
          <button
            onClick={() => setVisible(!visible)}
            className={`flex-1 rounded-[8px] border px-2 py-1.5 text-[10px] uppercase tracking-[0.14em] transition-colors duration-150 ${
              visible ? 'border-emerald/50 bg-emerald/10 text-emerald' : 'border-line text-muted hover:text-ink'
            }`}
          >
            {visible ? 'Hide on map' : 'Show on map'}
          </button>
        )}
        {fetched && (
          <button
            onClick={fetch}
            disabled={loading}
            className="rounded-[8px] border border-line px-2 py-1.5 text-[10px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:text-ink disabled:opacity-40"
            title="Refetch"
          >
            ↻
          </button>
        )}
      </div>
      {fetched && (
        <div className="num mt-1.5 text-[11px] text-muted">
          {graph?.candidates.length ?? 0} candidates · {graph?.edges.length ?? 0} links ·{' '}
          <span className="text-emerald">{viable} viable</span>
        </div>
      )}
      {error && (
        <div className="mt-1.5 rounded-[8px] border border-line px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-amber">
          Analytics offline — endpoints pending ·{' '}
          <button onClick={fetch} className="underline hover:text-ink">retry</button>
        </div>
      )}
      <div className="mt-1 text-[9px] uppercase tracking-[0.14em] text-faint">
        Hypothetical until surveyed — not deployments
      </div>
    </div>
  );
}

export default function LayerPanel() {
  const layers = useMeshStore((s) => s.layers);
  const toggleLayer = useMeshStore((s) => s.toggleLayer);
  const exaggeration = useMeshStore((s) => s.terrainExaggeration);
  const layerOpacity = useMeshStore((s) => s.layerOpacity);
  const setLayerOpacity = useMeshStore((s) => s.setLayerOpacity);
  const setExaggeration = useMeshStore((s) => s.setExaggeration);
  const cameraPresets = useMeshStore((s) => s.cameraPresets);
  const requestFlyTo = useMeshStore((s) => s.requestFlyTo);
  const measureMode = useMeshStore((s) => s.measureMode);
  const setMeasureMode = useMeshStore((s) => s.setMeasureMode);
  const measurePoints = useMeshStore((s) => s.measurePoints);
  const clearMeasure = useMeshStore((s) => s.clearMeasure);

  const readout =
    measureMode === 'distance' && measurePoints.length >= 2
      ? formatDistance(pathDistanceM(measurePoints))
      : measureMode === 'area' && measurePoints.length >= 3
        ? formatArea(sphericalAreaM2(measurePoints))
        : null;

  return (
    <div className="panel absolute left-[60px] top-[60px] z-30 max-h-[calc(100vh-96px)] w-64 overflow-y-auto p-3 shadow-[0_8px_24px_rgba(0,0,0,0.35)]">
      <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Layers</div>
      <div className="mt-2 space-y-1.5">
        {LAYER_GROUPS.map(({ key, label }) => (
          <div key={key} className="flex items-center justify-between">
            <span className="text-[11px] text-muted">{label}</span>
            <Switch on={layers[key]} onClick={() => toggleLayer(key)} />
          </div>
        ))}
      </div>

      <div className="mt-3 border-t border-line pt-3">
        <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Opacity</div>
        {(['buildings', 'roads', 'water', 'boundaries'] as const).map((k) => (
          <div key={k} className="mt-1 flex items-center gap-2">
            <span className="w-20 text-[10px] uppercase tracking-[0.14em] text-muted">{k}</span>
            <input
              type="range"
              min={0.1}
              max={1}
              step={0.05}
              value={layerOpacity[k] ?? 1}
              onChange={(e) => setLayerOpacity(k, Number(e.target.value))}
              className="mesh-range flex-1"
            />
            <span className="num w-8 text-right text-[11px] text-ink">{(layerOpacity[k] ?? 1).toFixed(2)}</span>
          </div>
        ))}
      </div>

      <div className="mt-3 border-t border-line pt-3">
        <div className="flex items-center justify-between">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Exaggeration</span>
          <span className="num text-[12px] text-ink">{exaggeration.toFixed(1)}×</span>
        </div>
        <input
          type="range"
          min={0}
          max={3}
          step={0.1}
          value={exaggeration}
          onChange={(e) => setExaggeration(Number(e.target.value))}
          className="mesh-range mt-1.5 w-full"
        />
      </div>

      <div className="mt-3 border-t border-line pt-3">
        <CandidateRelays />
      </div>

      <div className="mt-3 border-t border-line pt-3">
        <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Camera</div>
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {cameraPresets.map((p) => (
            <button
              key={p.name}
              onClick={() => requestFlyTo(p)}
              className="rounded-[8px] border border-line px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:border-linebright hover:text-ink"
            >
              {p.name}
            </button>
          ))}
          <button
            onClick={() => requestFlyTo({ name: 'here', lon: -57.635, lat: -25.284, zoom: 15, pitch: 65, bearing: 0 })}
            className="rounded-[8px] border border-emerald/40 px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-emerald transition-colors duration-150 hover:bg-emerald/10"
          >
            Fly here
          </button>
        </div>
      </div>

      <div className="mt-3 border-t border-line pt-3">
        <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Measure</div>
        <div className="mt-1.5 flex gap-1.5">
          <button
            onClick={() => setMeasureMode(measureMode === 'distance' ? null : 'distance')}
            className={`flex-1 rounded-[8px] border px-2 py-1 text-[10px] uppercase tracking-[0.14em] transition-colors duration-150 ${
              measureMode === 'distance'
                ? 'border-emerald/50 bg-emerald/10 text-emerald'
                : 'border-line text-muted hover:text-ink'
            }`}
          >
            Distance
          </button>
          <button
            onClick={() => setMeasureMode(measureMode === 'area' ? null : 'area')}
            className={`flex-1 rounded-[8px] border px-2 py-1 text-[10px] uppercase tracking-[0.14em] transition-colors duration-150 ${
              measureMode === 'area'
                ? 'border-amber/50 bg-amber/10 text-amber'
                : 'border-line text-muted hover:text-ink'
            }`}
          >
            Area
          </button>
          {measurePoints.length > 0 && (
            <button
              onClick={() => clearMeasure()}
              className="rounded-[8px] border border-line px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:text-ink"
            >
              Clear
            </button>
          )}
        </div>
        {measureMode && (
          <div className="mt-2 flex items-center justify-between rounded-[8px] border border-line bg-surface2/60 px-2.5 py-1.5">
            <span className="text-[10px] uppercase tracking-[0.14em] text-faint">
              {measureMode === 'area' ? 'Area' : 'Dist.'}
            </span>
            <span className="num text-[12px] text-ink">{readout ?? 'click points…'}</span>
          </div>
        )}
      </div>
    </div>
  );
}
