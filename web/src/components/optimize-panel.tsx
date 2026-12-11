'use client';

import { useState } from 'react';
import { useMeshStore, DEFAULT_PARAMS, nextNodeId } from '../state/store';
import type { MeshNode, MeshNodeType } from '../lib/types';
import { api } from '../lib/api';
import type { OptimizeResponse, OptimizeStrategy } from '../lib/api';
import { useRunsStore } from '../state/runs';
import SweepCard from './sweep-card';

function micro(text: string) {
  return <div className="text-[10px] uppercase tracking-[0.14em] text-faint">{text}</div>;
}

function Slider({ label, min, max, step, value, onChange, suffix = '' }: {
  label: string; min: number; max: number; step: number; value: number;
  onChange: (v: number) => void; suffix?: string;
}) {
  return (
    <div className="py-1">
      <div className="flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-[0.14em] text-muted">{label}</span>
        <span className="num text-[12px] text-ink">{value.toLocaleString()}{suffix}</span>
      </div>
      <input
        type="range" min={min} max={max} step={step} value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="mesh-range mt-0.5 w-full"
      />
    </div>
  );
}

const STRATEGIES: { id: OptimizeStrategy; label: string }[] = [
  { id: 'greedy', label: 'Greedy' },
  { id: 'mst', label: 'MST' },
  { id: 'set_cover', label: 'Set cover' },
  { id: 'mip', label: 'MIP (exact)' },
];

export default function OptimizePanel() {
  const graph = useMeshStore((s) => s.candidateGraph);
  const result = useMeshStore((s) => s.optimizeResult);
  const setResult = useMeshStore((s) => s.setOptimizeResult);
  const loading = useMeshStore((s) => s.optimizeLoading);
  const setLoading = useMeshStore((s) => s.setOptimizeLoading);
  const selection = useMeshStore((s) => s.optimizeSelection);
  const setSelection = useMeshStore((s) => s.setOptimizeSelection);
  const addNode = useMeshStore((s) => s.addNode);
  const removeNode = useMeshStore((s) => s.removeNode);

  const [strategy, setStrategy] = useState<OptimizeStrategy>('greedy');
  const [budget, setBudget] = useState(5000);
  const [gateways, setGateways] = useState(2);
  const [minMargin, setMinMargin] = useState(10);
  const [maxRelays, setMaxRelays] = useState(12);
  const [redundancy, setRedundancy] = useState(1);
  const [seed, setSeed] = useState(42);
  const [offline, setOffline] = useState(false);

  const run = async () => {
    setLoading(true);
    setOffline(false);
    const res = await api.optimize({
      strategy,
      budget_usd: budget,
      gateway_count: gateways,
      min_link_margin_db: minMargin,
      max_relays: maxRelays,
      required_redundancy: redundancy,
      seed,
    });
    setLoading(false);
    if (!res) {
      setOffline(true);
      setResult(null);
      return;
    }
    setResult(res);
    setSelection(null);
    useRunsStore.getState().addRun({
      id: `opt-${Date.now()}`,
      name: `Optimize · ${strategy}`,
      kind: 'optimize',
      createdAt: Date.now(),
      seed,
      runtimeS: res.result.runtime_s ?? null,
      metricLabel: 'cost_usd',
      metricValue:
        typeof res.result.objective_values.cost_usd === 'number'
          ? res.result.objective_values.cost_usd
          : null,
      result: res.result,
    });
  };

  const apply = () => {
    if (!result || !graph) return;
    const byId = new Map(graph.candidates.map((c) => [c.id, c]));
    const selected = result.result.selected_nodes;
    for (const n of useMeshStore.getState().nodes) removeNode(n.id);
    for (const id of selected) {
      const c = byId.get(id);
      if (!c) continue;
      const node: MeshNode = {
        id: nextNodeId('rooftop-relay'),
        name: `relay ${id}`,
        type: 'rooftop-relay' as MeshNodeType,
        lat: c.lat,
        lon: c.lon,
        elevationM: c.ground_elev_m,
        mastHeightM: c.antenna_h_m,
        params: { ...DEFAULT_PARAMS['rooftop-relay'] },
        hypothetical: true,
      };
      addNode(node);
    }
    const capById = new Map<string, number>();
    for (const e of graph.edges) {
      capById.set(`${e.a}|${e.b}`, e.capacity_mbps);
      capById.set(`${e.b}|${e.a}`, e.capacity_mbps);
    }
    setSelection({
      edges: result.result.selected_edges.map((e) => ({
        ...e,
        capacityMbps: capById.get(`${e.a}|${e.b}`) ?? null,
      })),
      baseline: false,
    });
  };

  const r = result?.result;
  const isExact = r ? /exact|mip/i.test(r.method) : false;

  return (
    <div className="space-y-3">
      {micro('Network optimization')}
      <div className="panel px-3 py-2.5">
        <SweepCard />
      </div>

      <div className="panel !bg-panel/60 px-3 py-2">
        <label className="block py-1">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Strategy</span>
          <select
            value={strategy}
            onChange={(e) => setStrategy(e.target.value as OptimizeStrategy)}
            className="mt-1 h-8 w-full rounded-[8px] border border-line bg-surface2/80 px-2 text-[12px] text-ink outline-none"
          >
            {STRATEGIES.map((s) => (
              <option key={s.id} value={s.id}>{s.label}</option>
            ))}
          </select>
        </label>
        <Slider label="Budget" min={500} max={50000} step={500} value={budget} onChange={setBudget} suffix=" USD" />
        <Slider label="Gateways" min={1} max={6} step={1} value={gateways} onChange={setGateways} />
        <Slider label="Min link margin" min={0} max={30} step={1} value={minMargin} onChange={setMinMargin} suffix=" dB" />
        <Slider label="Max relays" min={2} max={40} step={1} value={maxRelays} onChange={setMaxRelays} />
        <div className="flex items-center justify-between py-1">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Redundancy</span>
          <select
            value={redundancy}
            onChange={(e) => setRedundancy(Number(e.target.value))}
            className="h-7 rounded border border-line bg-surface2/80 px-1.5 text-[11px] text-ink outline-none"
          >
            <option value={0}>None</option>
            <option value={1}>1× (single)</option>
            <option value={2}>2× (dual-path)</option>
          </select>
        </div>
        <label className="flex items-center justify-between py-1">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Seed</span>
          <input
            type="number" value={seed}
            onChange={(e) => setSeed(Number(e.target.value) || 0)}
            className="num h-6 w-20 rounded border border-line bg-surface2/80 px-1 text-right text-[11px] text-ink outline-none"
          />
        </label>
        <button
          onClick={run}
          disabled={loading}
          className="mt-1.5 w-full rounded-[8px] border border-emerald/50 bg-emerald/10 px-3 py-2 text-[11px] font-medium uppercase tracking-[0.14em] text-emerald transition-colors duration-150 hover:bg-emerald/20 disabled:opacity-40"
        >
          {loading ? 'Optimizing…' : 'Run optimization'}
        </button>
      </div>

      {offline && (
        <div className="rounded-[8px] border border-line px-3 py-2">
          <div className="text-[10px] uppercase tracking-[0.14em] text-amber">Analytics offline — endpoints pending</div>
          <button onClick={run} className="mt-1.5 rounded border border-line px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-muted hover:text-ink">
            Retry
          </button>
        </div>
      )}

      {r && (
        <div className="panel !bg-panel/60 px-3 py-2">
          <div className="flex items-center justify-between">
            <span className="rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] text-muted">
              {r.method}
            </span>
            <span className="num text-[11px] text-faint">{(r.runtime_s ?? 0).toFixed(2)}s</span>
          </div>
          {!isExact && (
            <div className="mt-1 text-[10px] uppercase tracking-[0.14em] text-amber">
              Heuristic — not proven optimal
            </div>
          )}

          <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-0.5">
            {Object.entries(r.objective_values).map(([k, v]) => (
              <div key={k} className="flex items-center justify-between">
                <span className="text-[10px] uppercase tracking-[0.14em] text-muted">{k.replace(/_/g, ' ')}</span>
                <span className="num text-[12px] text-ink">
                  {typeof v === 'number' ? v.toFixed(2) : String(v)}
                </span>
              </div>
            ))}
          </div>
          <div className="mt-1.5 flex items-center gap-2">
            <span className="num text-[12px] text-emerald">{r.selected_nodes.length} nodes</span>
            <span className="num text-[12px] text-emerald">{r.selected_edges.length} links</span>
            <span className="rounded border border-amber/40 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] text-amber">
              Hypothetical
            </span>
          </div>

          {r.baseline_comparison.length > 0 && (
            <div className="mt-2">
              {micro('Baseline comparison')}
              <table className="mt-1 w-full text-[11px]">
                <thead>
                  <tr className="text-[9px] uppercase tracking-[0.14em] text-faint">
                    <th className="text-left font-normal">Name</th>
                    <th className="text-right font-normal">Cost</th>
                    <th className="text-right font-normal">Coverage</th>
                  </tr>
                </thead>
                <tbody>
                  {r.baseline_comparison.map((b) => {
                    const chosen = b.name.toLowerCase().includes(r.method.toLowerCase());
                    return (
                      <tr key={b.name} className={`border-t border-line ${chosen ? 'bg-emerald/10' : ''}`}>
                        <td className={`py-0.5 ${chosen ? 'text-emerald' : 'text-muted'}`}>
                          {b.name}{chosen && <span className="ml-1 text-[9px] uppercase tracking-[0.14em]">chosen</span>}
                        </td>
                        <td className="num py-0.5 text-right text-ink">${b.cost_usd.toLocaleString()}</td>
                        <td className="num py-0.5 text-right text-ink">
                          {b.objective_values.coverage != null
                            ? `${(b.objective_values.coverage * 100).toFixed(0)}%`
                            : '—'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {r.notes.length > 0 && (
            <ul className="mt-2 space-y-0.5">
              {r.notes.map((n) => (
                <li key={n} className="text-[11px] text-muted">· {n}</li>
              ))}
            </ul>
          )}

          <div className="mt-2 grid grid-cols-2 gap-2">
            <button
              onClick={apply}
              className="rounded-[8px] border border-emerald/50 bg-emerald/10 px-2 py-1.5 text-[10px] uppercase tracking-[0.14em] text-emerald hover:bg-emerald/20"
            >
              Apply to map
            </button>
          </div>
          <div className="mt-2 rounded-[8px] border border-line px-2 py-1.5 text-[10px] text-faint">
            Baseline overlay not available — the optimizer returns baseline scores without edge geometry; see table above.
          </div>
        </div>
      )}

      {!r && !offline && (
        <div className="rounded-[8px] border border-line px-3 py-2 text-[11px] text-muted">
          Configure the run above. Optimization needs the candidate graph — fetch candidate relays in the layer panel first.
        </div>
      )}
    </div>
  );
}
