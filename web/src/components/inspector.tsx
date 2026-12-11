'use client';

import { useMeshStore, NODE_TYPE_LABEL, MODES, DEFAULT_PARAMS, nextNodeId } from '../state/store';
import type { BuildingInfo, MeshNode, MeshNodeType } from '../lib/types';
import { haversineDistanceM, formatDistance } from '../lib/types';
import { fetchCoverageCached } from '../lib/api';
import { useEconStore } from '../state/econ-store';
import type { HardwareProfile } from '../lib/api';
import LinkPanel from './link-panel';
import { useEffect, useState } from 'react';

function specNum(h: HardwareProfile, key: string): number | null {
  const v = h.specs?.[key];
  return typeof v === 'number' ? v : typeof v === 'string' && Number.isFinite(Number(v)) ? Number(v) : null;
}

/** Hardware↔cost association: BOM lines + quick-assign from the catalog. */
function HardwareBasis({ node }: { node: MeshNode }) {
  const updateNode = useMeshStore((s) => s.updateNode);
  const projectId = useMeshStore((s) => s.projectId);
  const summary = useEconStore((s) => s.bomSummary);
  const loadCosts = useEconStore((s) => s.loadCosts);
  const catalog = useEconStore((s) => s.hardwareCatalog);
  const loadHardware = useEconStore((s) => s.loadHardware);
  const [assignOpen, setAssignOpen] = useState(false);

  useEffect(() => {
    if (catalog.length === 0) void loadHardware();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (projectId && summary === null) void loadCosts(projectId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const nodeBom = summary?.bom_lines.filter(
    (b) => typeof b.description === 'string' && b.description.length > 0,
  );
  const perNode = summary?.per_node.find((p) => p.node_id === node.id);

  const assign = (h: HardwareProfile) => {
    const patch: Partial<MeshNode['params']> = {};
    if (h.cost_usd != null) patch.costUsd = h.cost_usd;
    const power = specNum(h, 'power_watts');
    const gain = specNum(h, 'antenna_gain_dbi');
    const beam = specNum(h, 'beamwidth_deg');
    if (power != null) patch.powerWatts = power;
    if (gain != null) patch.antennaGainDbi = gain;
    if (beam != null && beam > 0) patch.beamwidthDeg = Math.min(360, beam);
    updateNode(node.id, { params: { ...node.params, ...patch } });
    setAssignOpen(false);
  };

  return (
    <div className="panel !bg-panel/60 px-3 py-2">
      <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Hardware basis</div>
      {perNode && (
        <div className="mt-1 flex items-center justify-between text-[11px]">
          <span className="text-muted">First year</span>
          <span className="num text-ink">
            ${perNode.total_first_year_usd.toLocaleString('en-US', { maximumFractionDigits: 0 })}
            <span className="text-faint"> · ₲{perNode.total_pyg.toLocaleString('en-US', { maximumFractionDigits: 0 })}</span>
          </span>
        </div>
      )}
      {nodeBom && nodeBom.length > 0 ? (
        <>
          <div className="mt-1 text-[9px] uppercase tracking-[0.1em] text-faint">project BOM — all nodes</div>
          <table className="mt-0.5 w-full">
          <tbody>
            {nodeBom.slice(0, 10).map((b, i) => (
              <tr key={i} className="border-t border-line/50 text-[10px]">
                <td className="py-0.5 pr-2 text-muted">{b.description ?? b.kind}</td>
                <td className="num py-0.5 pr-2 text-right text-faint">×{b.qty ?? 1}</td>
                <td className="num py-0.5 text-right text-ink">
                  ${typeof b.total_usd === 'number' ? b.total_usd.toFixed(0) : '—'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </>
      ) : (
        <div className="mt-1 text-[10px] text-faint">
          BOM pending — load Deployment costs in Economy &amp; Hardware (N) once nodes are saved
        </div>
      )}

      <button
        onClick={() => setAssignOpen(!assignOpen)}
        className="mt-1.5 w-full rounded-[8px] border border-line px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:border-linebright hover:text-ink"
      >
        {assignOpen ? 'Close catalog' : 'Associate hardware'}
      </button>
      {assignOpen && (
        <div className="mt-1.5 max-h-44 overflow-y-auto rounded-[8px] border border-line">
          {catalog.length === 0 && (
            <div className="px-2 py-1.5 text-[10px] text-faint">catalog offline — retry from Economy mode</div>
          )}
          {catalog.slice(0, 60).map((h) => (
            <button
              key={h.id}
              onClick={() => assign(h)}
              className="flex w-full items-center justify-between gap-2 px-2 py-1 text-left hover:bg-surface2/50"
            >
              <span className="min-w-0 truncate text-[10px] text-muted">{h.name}</span>
              <span className="num shrink-0 text-[10px] text-cyan">
                {h.cost_usd != null ? `$${h.cost_usd.toFixed(0)}` : '—'}
                {specNum(h, 'antenna_gain_dbi') != null ? ` · ${specNum(h, 'antenna_gain_dbi')}dBi` : ''}
              </span>
            </button>
          ))}
          <div className="border-t border-line/60 px-2 py-1 text-[9px] leading-snug text-faint">
            applying sets node cost / power / gain from the catalog entry
          </div>
        </div>
      )}
    </div>
  );
}

const HEIGHT_METHOD_LABEL: Record<NonNullable<BuildingInfo['heightMethod']>, string> = {
  measured: 'Measured',
  floors: 'Floor est.',
  default: 'Default',
};

const HEIGHT_METHOD_STYLE: Record<NonNullable<BuildingInfo['heightMethod']>, string> = {
  measured: 'text-emerald border-emerald/40',
  floors: 'text-amber border-amber/40',
  default: 'text-muted border-line',
};

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between py-1">
      <span className="text-[10px] uppercase tracking-[0.14em] text-muted">{label}</span>
      <span className="num text-[12px] text-ink">{value}</span>
    </div>
  );
}

function BuildingPanel({ b }: { b: BuildingInfo }) {
  const nodes = useMeshStore((s) => s.nodes);
  const addNode = useMeshStore((s) => s.addNode);
  const selectNode = useMeshStore((s) => s.selectNode);
  const setBuilding = useMeshStore((s) => s.setBuilding);

  const placeRelay = () => {
    if (!b.centroid) return;
    const node: MeshNode = {
      id: nextNodeId('rooftop-relay'),
      name: `Relay on ${b.name ?? b.id}`,
      type: 'rooftop-relay',
      lat: b.centroid[1],
      lon: b.centroid[0],
      elevationM: b.groundElevM ?? 40,
      mastHeightM: 3,
      params: { ...DEFAULT_PARAMS['rooftop-relay'] },
      hypothetical: true,
    };
    addNode(node);
    selectNode(node.id);
    setBuilding(null);
  };

  return (
    <div className="space-y-3">
      <div>
        <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Building</div>
        <div className="mt-0.5 text-[14px] font-medium text-ink">{b.name ?? b.id}</div>
        {b.class && <div className="text-[11px] text-muted">{b.class}</div>}
      </div>

      <div className="panel !bg-panel/60 px-3 py-2">
        <Row
          label="Height"
          value={b.height != null ? `${b.height.toFixed(1)} m` : '—'}
        />
        {b.heightMethod && (
          <div className="mt-1 flex items-center gap-2">
            <span className={`rounded border px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] ${HEIGHT_METHOD_STYLE[b.heightMethod]}`}>
              {HEIGHT_METHOD_LABEL[b.heightMethod]}
            </span>
            {b.heightConfidence != null && (
              <span className="num text-[10px] text-muted">{(b.heightConfidence * 100).toFixed(0)}% conf</span>
            )}
          </div>
        )}
        {b.heightMethod === 'default' && (
          <div className="mt-1 text-[10px] text-faint">No survey data — height is an assumption; verify before RF planning.</div>
        )}
        {b.numFloors != null && <Row label="Floors" value={String(b.numFloors)} />}
        {b.areaM2 != null && <Row label="Area" value={`${b.areaM2.toFixed(0)} m²`} />}
        {b.groundElevM != null && <Row label="Ground elev." value={`${b.groundElevM.toFixed(1)} m`} />}
        {(b.source || b.sourceDate) && (
          <Row label="Source" value={[b.source, b.sourceDate].filter(Boolean).join(' · ')} />
        )}
      </div>

      {b.relaySuitability && (
        <div className="panel !bg-panel/60 px-3 py-2">
          <div className="flex items-center justify-between">
            <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Relay suitability</span>
            <span className="num text-[12px] text-emerald">{(b.relaySuitability.score * 100).toFixed(0)}</span>
          </div>
          <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-line">
            <div className="h-full rounded-full bg-emerald transition-all duration-200" style={{ width: `${Math.min(100, b.relaySuitability.score * 100)}%` }} />
          </div>
          <ul className="mt-2 space-y-0.5">
            {b.relaySuitability.reasons.map((r) => (
              <li key={r} className="text-[11px] text-muted">· {r}</li>
            ))}
          </ul>
        </div>
      )}

      <button
        onClick={placeRelay}
        disabled={!b.centroid}
        className="w-full rounded-[8px] border border-emerald/50 bg-emerald/10 px-3 py-2 text-[11px] font-medium uppercase tracking-[0.14em] text-emerald transition-colors duration-150 hover:bg-emerald/20 disabled:opacity-40"
      >
        Place relay on roof
      </button>
      <button
        onClick={() => setBuilding(null)}
        className="w-full rounded-[8px] border border-line px-3 py-1.5 text-[10px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:text-ink"
      >
        Deselect
      </button>
    </div>
  );
}

function NodePanel({ node }: { node: MeshNode }) {
  const updateNode = useMeshStore((s) => s.updateNode);
  const removeNode = useMeshStore((s) => s.removeNode);
  const selectNode = useMeshStore((s) => s.selectNode);
  const setLinkSlot = useMeshStore((s) => s.setLinkSlot);
  const setMode = useMeshStore((s) => s.setMode);

  const p = node.params;
  const set = (key: keyof MeshNode['params'], v: number) =>
    updateNode(node.id, { params: { ...p, [key]: v } });

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Node</div>
          <div className="num text-[12px] text-muted">{node.id}</div>
        </div>
        <span className="rounded border border-emerald/40 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] text-emerald">
          {NODE_TYPE_LABEL[node.type]}
        </span>
      </div>

      <label className="block">
        <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Name</span>
        <input
          value={node.name}
          onChange={(e) => updateNode(node.id, { name: e.target.value })}
          className="mt-1 h-8 w-full rounded-[8px] border border-line bg-surface2/80 px-2.5 text-[12px] text-ink outline-none transition-colors duration-150 focus:border-linebright"
        />
      </label>

      <label className="block">
        <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Type</span>
        <select
          value={node.type}
          onChange={(e) => updateNode(node.id, { type: e.target.value as MeshNodeType })}
          className="mt-1 h-8 w-full rounded-[8px] border border-line bg-surface2/80 px-2 text-[12px] text-ink outline-none"
        >
          {(Object.keys(NODE_TYPE_LABEL) as MeshNodeType[]).map((t) => (
            <option key={t} value={t}>{NODE_TYPE_LABEL[t]}</option>
          ))}
        </select>
      </label>

      <div className="panel !bg-panel/60 px-3 py-2">
        <Row label="Ground elev." value={`${node.elevationM.toFixed(1)} m`} />
        <SliderRow label="Mast height" unit="m" min={0} max={30} step={0.5} value={node.mastHeightM} onChange={(v) => updateNode(node.id, { mastHeightM: v })} />
        <SliderRow label="Frequency" unit="MHz" min={100} max={6500} step={25} value={p.frequencyMHz} onChange={(v) => set('frequencyMHz', v)} />
        <SliderRow label="TX power" unit="dBm" min={0} max={40} step={1} value={p.txPowerDbm} onChange={(v) => set('txPowerDbm', v)} />
        <SliderRow label="Antenna gain" unit="dBi" min={0} max={30} step={1} value={p.antennaGainDbi} onChange={(v) => set('antennaGainDbi', v)} />
        <SliderRow label="RX sensitivity" unit="dBm" min={-130} max={-50} step={1} value={p.rxSensitivityDbm} onChange={(v) => set('rxSensitivityDbm', v)} />
        <SliderRow label="Azimuth" unit="°" min={0} max={360} step={5} value={p.azimuthDeg} onChange={(v) => set('azimuthDeg', v)} />
        <SliderRow label="Beamwidth" unit="°" min={5} max={360} step={5} value={p.beamwidthDeg} onChange={(v) => set('beamwidthDeg', v)} />
        <SliderRow label="Channel BW" unit="MHz" min={0.125} max={80} step={0.125} value={p.channelBandwidthMHz} onChange={(v) => set('channelBandwidthMHz', v)} />
        <SliderRow label="Power draw" unit="W" min={0} max={120} step={1} value={p.powerWatts} onChange={(v) => set('powerWatts', v)} />
        <SliderRow label="Battery" unit="Wh" min={0} max={2000} step={50} value={p.batteryWh} onChange={(v) => set('batteryWh', v)} />
        <SliderRow label="Solar" unit="W" min={0} max={500} step={10} value={p.solarWatts} onChange={(v) => set('solarWatts', v)} />
        <SliderRow label="Failure prob" unit="" min={0} max={0.2} step={0.005} value={p.hardwareFailureProb} onChange={(v) => set('hardwareFailureProb', v)} decimals={3} />
        <SliderRow label="Cost" unit="USD" min={0} max={10000} step={10} value={p.costUsd} onChange={(v) => set('costUsd', v)} />
      </div>

      <HardwareBasis node={node} />

      <div className="grid grid-cols-2 gap-2">
        <button
          onClick={() => removeNode(node.id)}
          className="rounded-[8px] border border-red/40 bg-red/10 px-2 py-1.5 text-[10px] uppercase tracking-[0.14em] text-red transition-colors duration-150 hover:bg-red/20"
        >
          Delete
        </button>
        <button
          onClick={() => {
            const s = useMeshStore.getState();
            const copy: MeshNode = {
              ...node,
              id: `${node.id}-copy`,
              name: `${node.name} (copy)`,
              lat: node.lat + 0.0004,
              lon: node.lon + 0.0004,
              params: { ...node.params },
              hypothetical: true,
            };
            s.addNode(copy);
            selectNode(copy.id);
          }}
          className="rounded-[8px] border border-line px-2 py-1.5 text-[10px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:text-ink"
        >
          Duplicate
        </button>
      </div>
      <button
        onClick={() => {
          setMode('link');
          setLinkSlot(node.id);
        }}
        className="w-full rounded-[8px] border border-cyan/50 bg-cyan/10 px-3 py-2 text-[11px] font-medium uppercase tracking-[0.14em] text-cyan transition-colors duration-150 hover:bg-cyan/20"
      >
        Analyze link
      </button>
      <CoverageButton node={node} />
    </div>
  );
}

function CoverageButton({ node }: { node: MeshNode }) {
  const [err, setErr] = useState(false);
  const setCoverageResult = useMeshStore((s) => s.setCoverageResult);
  const loading = useMeshStore((s) => s.coverageLoading);
  const setLoading = useMeshStore((s) => s.setCoverageLoading);
  const layers = useMeshStore((s) => s.layers);
  const toggleLayer = useMeshStore((s) => s.toggleLayer);
  const active = useMeshStore((s) => s.coverageResult?.nodeId === node.id);

  const run = async () => {
    setLoading(true);
    setErr(false);
    const res = await fetchCoverageCached(node);
    setLoading(false);
    if (res) {
      setCoverageResult(node.id, res);
      if (!layers.coverage) toggleLayer('coverage');
    } else {
      setErr(true);
    }
  };

  return (
    <div className="space-y-1.5">
      <button
        onClick={run}
        disabled={loading}
        className="w-full rounded-[8px] border border-amber/50 bg-amber/10 px-3 py-2 text-[11px] font-medium uppercase tracking-[0.14em] text-amber transition-colors duration-150 hover:bg-amber/20 disabled:opacity-40"
      >
        {loading ? 'Simulating coverage…' : active ? 'Simulate coverage (refresh)' : 'Simulate coverage'}
      </button>
      {err && (
        <div className="rounded-[8px] border border-line px-2.5 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber">
          Analytics offline — endpoints pending ·{' '}
          <button onClick={run} className="underline hover:text-ink">retry</button>
        </div>
      )}
    </div>
  );
}

function SliderRow({ label, unit, min, max, step, value, onChange, decimals = 0 }: {
  label: string; unit: string; min: number; max: number; step: number;
  value: number; onChange: (v: number) => void; decimals?: number;
}) {
  return (
    <div className="py-1">
      <div className="flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-[0.14em] text-muted">{label}</span>
        <span className="num text-[12px] text-ink">
          {value.toFixed(decimals)}{unit && <span className="text-faint"> {unit}</span>}
        </span>
      </div>
      <div className="mt-0.5 flex items-center gap-2">
        <input
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(e) => onChange(Number(e.target.value))}
          className="mesh-range flex-1"
        />
        <input
          type="number"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(e) => onChange(Number(e.target.value))}
          className="num h-6 w-16 rounded border border-line bg-surface2/80 px-1 text-right text-[11px] text-ink outline-none focus:border-linebright"
        />
      </div>
    </div>
  );
}

function EmptyPanel() {
  const mode = useMeshStore((s) => s.mode);
  const meta = MODES.find((m) => m.id === mode);
  return (
    <div className="space-y-3">
      <div className="panel !bg-panel/60 px-3 py-3">
        <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Mode</div>
        <div className="mt-0.5 text-[14px] font-medium text-ink">{meta?.label ?? mode}</div>
        <div className="mt-1 text-[11px] text-muted">{meta?.description}</div>
      </div>
      <div className="rounded-[8px] border border-line px-3 py-2">
        <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Shortcuts</div>
        <ul className="mt-1.5 space-y-1 text-[11px] text-muted">
          <li className="flex justify-between"><span>Explore</span><kbd className="num rounded border border-line px-1.5 text-[10px] text-ink">E</kbd></li>
          <li className="flex justify-between"><span>Build</span><kbd className="num rounded border border-line px-1.5 text-[10px] text-ink">B</kbd></li>
          <li className="flex justify-between"><span>Link</span><kbd className="num rounded border border-line px-1.5 text-[10px] text-ink">L</kbd></li>
          <li className="flex justify-between"><span>Deselect</span><kbd className="num rounded border border-line px-1.5 text-[10px] text-ink">Esc</kbd></li>
        </ul>
      </div>
    </div>
  );
}

export default function Inspector() {
  const mode = useMeshStore((s) => s.mode);
  const selectedBuilding = useMeshStore((s) => s.selectedBuilding);
  const selectedNodeId = useMeshStore((s) => s.selectedNodeId);
  const linkPair = useMeshStore((s) => s.linkPair);
  const nodes = useMeshStore((s) => s.nodes);
  const selectedNode = nodes.find((n) => n.id === selectedNodeId) ?? null;
  const linkActive = mode === 'link' || (linkPair[0] !== null || linkPair[1] !== null);

  let body: React.ReactNode;
  if (mode === 'link') body = <LinkPanel />;
  else if (selectedNode && !linkActive) body = <NodePanel node={selectedNode} />;
  else if (selectedBuilding) body = <BuildingPanel b={selectedBuilding} />;
  else if (linkActive && (linkPair[0] !== null || linkPair[1] !== null)) body = <LinkPanel />;
  else if (selectedNode) body = <NodePanel node={selectedNode} />;
  else body = <EmptyPanel />;

  return (
    <aside className="absolute right-3 top-[60px] bottom-[68px] z-30 w-80 overflow-y-auto pb-3">
      <div className="space-y-3">{body}</div>
    </aside>
  );
}
