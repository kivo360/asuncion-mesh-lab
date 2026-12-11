'use client';

import { useMeshStore, type LayerState } from '../state/store';
import { useEconStore, GEO_TIERS, TIER3_NOTE, type GeoTierId } from '../state/econ-store';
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

function CompletenessMini() {
  const completeness = useEconStore((s) => s.completeness);
  const loading = useEconStore((s) => s.completenessLoading);
  const loadCompleteness = useEconStore((s) => s.loadCompleteness);
  const c = completeness;
  const unresolved = (c?.unresolved_barrios?.length ?? 0) + (c?.unresolved_anchors?.length ?? 0);
  return (
    <div className="mt-3 border-t border-line pt-3">
      <div className="flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-[0.14em] text-faint">Completeness</span>
        <button
          onClick={() => void loadCompleteness()}
          disabled={loading}
          className="rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] text-muted hover:text-ink disabled:opacity-40"
        >
          {loading ? '…' : 'Check'}
        </button>
      </div>
      {c ? (
        <>
          <div className="num mt-1.5 text-[11px] text-muted">
            {c.neighborhoods.length} barrios ·{' '}
            <span className="text-amber">{unresolved} unresolved</span>
          </div>
          {unresolved > 0 && (
            <div className="mt-1 flex flex-wrap gap-1">
              {[...(c.unresolved_barrios ?? []), ...(c.unresolved_anchors ?? [])].slice(0, 6).map((u) => (
                <span key={u} className="rounded border border-amber/40 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.1em] text-amber">
                  {u}
                </span>
              ))}
              {unresolved > 6 && <span className="num text-[9px] text-faint">+{unresolved - 6} more</span>}
            </div>
          )}
        </>
      ) : (
        !loading && <div className="mt-1 text-[10px] text-faint">ingest pending — check to load</div>
      )}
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
  const activeTier = useEconStore((s) => s.activeTier);
  const setTier = useEconStore((s) => s.setActiveTier);
  const ecoOn = useEconStore((s) => s.ecoOverlayOn);
  const clustersOn = useEconStore((s) => s.clustersOverlayOn);
  const anchorsOn = useEconStore((s) => s.anchorsOverlayOn);
  const zonesOn = useEconStore((s) => s.priorityZonesOverlayOn);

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
        <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Region tier</div>
        <div className="mt-1.5 grid grid-cols-3 gap-1.5">
          {GEO_TIERS.map((t) => (
            <button
              key={t.id}
              onClick={() => setTier(t.id as GeoTierId)}
              title={t.description}
              aria-pressed={activeTier === t.id}
              className={`rounded-[8px] border px-1.5 py-1.5 text-center text-[10px] uppercase tracking-[0.1em] transition-colors duration-150 ${
                activeTier === t.id ? 'border-emerald/60 bg-emerald/10 text-emerald' : 'border-line text-muted hover:text-ink'
              }`}
            >
              {t.label.replace('Tier ', 'T')}
            </button>
          ))}
        </div>
        {activeTier === 'tier3_region' && (
          <div className="mt-1.5 text-[10px] leading-snug text-amber">{TIER3_NOTE}</div>
        )}
      </div>

      {(ecoOn || clustersOn || anchorsOn || zonesOn) && (
        <div className="mt-3 border-t border-line pt-3">
          <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Site legend</div>
          <div className="mt-1.5 flex items-center gap-3 text-[10px] text-muted">
            <span className="flex items-center gap-1.5">
              <span className="inline-block h-2 w-2 rounded-full border border-emerald/70" /> install sites
            </span>
            <span className="flex items-center gap-1.5">
              <span className="inline-block h-2 w-2 rounded-full bg-cyan/50" /> demand locations
            </span>
          </div>
        </div>
      )}

      <CompletenessMini />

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
