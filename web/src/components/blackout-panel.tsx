'use client';

import { useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { useMeshStore } from '../state/store';
import { api } from '../lib/api';
import type { BlackoutRequest, BlackoutResponse } from '../lib/api';
import { useEChart, themed } from '../lib/chart-kit';
import { useRunsStore } from '../state/runs';

function micro(text: string) {
  return <div className="text-[10px] uppercase tracking-[0.14em] text-faint">{text}</div>;
}

const CLOUDS = ['clear', 'overcast', 'storm'] as const;

export default function BlackoutPanel() {
  const nodes = useMeshStore((s) => s.nodes);
  const result = useMeshStore((s) => s.blackoutResult);
  const setResult = useMeshStore((s) => s.setBlackoutResult);
  const blackIndex = useMeshStore((s) => s.blackIndex);

  const [offline, setOffline] = useState(false);
  const [running, setRunning] = useState(false);
  const [hours, setHours] = useState(72);
  const [restoreHour, setRestoreHour] = useState(24);
  const [cloud, setCloud] = useState<(typeof CLOUDS)[number]>('overcast');
  const [seed, setSeed] = useState(3);
  const [useAuto, setUseAuto] = useState(true);
  // per-node editor values (only for placed nodes)
  const [nodeCfg, setNodeCfg] = useState<Record<string, { power: number; battery: number; solar: number }>>({});

  const run = async () => {
    setRunning(true);
    setOffline(false);
    const req: BlackoutRequest = {
      hours,
      grid_restore_hour: restoreHour,
      cloud,
      seed,
      nodes: useAuto
        ? 'auto'
        : nodes.map((n) => {
            const cfg = nodeCfg[n.id];
            return {
              id: n.id,
              power_watts: cfg?.power ?? n.params.powerWatts,
              battery_wh: cfg?.battery ?? n.params.batteryWh,
              solar_watts: cfg?.solar ?? n.params.solarWatts,
            };
          }),
    };
    const res = await api.blackout(req);
    setRunning(false);
    if (!res) {
      setOffline(true);
      setResult(null);
      return;
    }
    setResult(res);
    const hoursAvail = res.availability;
    const last = hoursAvail[hoursAvail.length - 1];
    const minAvail = hoursAvail.reduce((m, h) => Math.min(m, h.availability_frac), 1);
    useRunsStore.getState().addRun({
      id: `blackout-${Date.now()}`,
      name: `Blackout · ${cloud} · s${seed}`,
      kind: 'blackout',
      createdAt: Date.now(),
      seed,
      runtimeS: null,
      metricLabel: 'min availability',
      metricValue: Number(minAvail.toFixed(3)),
      result: { availability: res.availability, recommendations: res.recommendations },
    });
    void last;
  };

  const availabilityOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    const av = result.availability;
    return themed({
      grid: { left: 40, right: 10, top: 20, bottom: 22 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: av.map((a) => a.hour) },
      yAxis: { type: 'value', max: 1, name: 'avail', nameTextStyle: { color: '#8b98a5' } },
      series: [
        {
          name: 'Availability',
          type: 'line',
          areaStyle: { color: 'rgba(16,185,129,0.15)' },
          lineStyle: { color: '#10b981', width: 1.5 },
          data: av.map((a) => Number(a.availability_frac.toFixed(3))),
          symbol: 'none',
        },
      ],
    });
  }, [result]);
  const availChart = useEChart(availabilityOption, 140);

  const socOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    const ids = Object.keys(result.node_timelines).slice(0, 12);
    if (ids.length === 0) return null;
    return themed({
      grid: { left: 40, right: 10, top: 30, bottom: 22 },
      legend: { data: ids, top: 0, type: 'scroll' },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: result.node_timelines[ids[0]].map((h) => h.hour) },
      yAxis: { type: 'value', max: 1, name: 'SoC', nameTextStyle: { color: '#8b98a5' } },
      series: ids.map((id) => ({
        name: id,
        type: 'line' as const,
        data: result.node_timelines[id].map((h) => Number(h.soc_fraction.toFixed(3))),
        symbol: 'none',
        lineStyle: { width: 1 },
      })),
    });
  }, [result]);
  const socChart = useEChart(socOption, 160);

  const hour = result?.availability[Math.min(blackIndex, (result?.availability.length ?? 1) - 1)] ?? null;

  const summaryChips = useMemo(() => {
    if (!result) return null;
    const ids = Object.keys(result.node_timelines);
    const horizon = result.availability[result.availability.length - 1]?.hour ?? hours;
    const survivors = ids.filter((id) => {
      const tl = result.node_timelines[id];
      const last = tl[tl.length - 1];
      return last && !('shutdown_hour' in last && last.shutdown_hour != null && last.recovered_hour == null);
    }).length;
    const av = result.availability;
    const first = av[0]?.availability_frac ?? 0;
    const min = av.reduce((m, h) => Math.min(m, h.availability_frac), 1);
    return { survivors, total: ids.length, horizon, first, min, restoreHour };
  }, [result, hours, restoreHour]);

  return (
    <div className="space-y-3">
      {micro('Blackout / energy resilience')}

      <div className="panel !bg-panel/60 px-3 py-2">
        <div className="flex items-center justify-between">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Outage duration</span>
          <span className="num text-[12px] text-ink">{hours} h</span>
        </div>
        <input type="range" min={24} max={168} step={12} value={hours} onChange={(e) => setHours(Number(e.target.value))} className="mesh-range mt-0.5 w-full" />

        <div className="mt-1 flex items-center justify-between">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Grid restore hour</span>
          <span className="num text-[12px] text-ink">H+{restoreHour}</span>
        </div>
        <input type="range" min={1} max={hours} step={1} value={restoreHour} onChange={(e) => setRestoreHour(Number(e.target.value))} className="mesh-range mt-0.5 w-full" />

        <div className="mt-1 flex items-center justify-between py-1">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Cloud cover</span>
          <select
            value={cloud}
            onChange={(e) => setCloud(e.target.value as typeof cloud)}
            className="h-7 rounded border border-line bg-surface2/80 px-1.5 text-[11px] text-ink outline-none"
          >
            {CLOUDS.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>

        <div className="flex items-center justify-between py-1">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Node power profiles</span>
          <button
            onClick={() => setUseAuto(!useAuto)}
            className="rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] text-muted hover:text-ink"
          >
            {useAuto ? 'auto' : 'manual'}
          </button>
        </div>

        {!useAuto && nodes.length > 0 && (
          <div className="mt-1 max-h-40 space-y-1 overflow-y-auto">
            {nodes.map((n) => {
              const cfg = nodeCfg[n.id] ?? { power: n.params.powerWatts, battery: n.params.batteryWh, solar: n.params.solarWatts };
              const upd = (patch: Partial<typeof cfg>) =>
                setNodeCfg((c) => ({ ...c, [n.id]: { ...cfg, ...patch } }));
              return (
                <div key={n.id} className="rounded border border-line px-2 py-1">
                  <div className="num text-[10px] text-muted">{n.name}</div>
                  <div className="num mt-0.5 grid grid-cols-3 gap-1 text-[10px] text-ink">
                    <label className="flex items-center gap-1">
                      W<input type="number" className="h-5 w-10 rounded border border-line bg-surface2/80 px-1 text-right outline-none" value={cfg.power} onChange={(e) => upd({ power: Number(e.target.value) || 0 })} />
                    </label>
                    <label className="flex items-center gap-1">
                      Wh<input type="number" className="h-5 w-10 rounded border border-line bg-surface2/80 px-1 text-right outline-none" value={cfg.battery} onChange={(e) => upd({ battery: Number(e.target.value) || 0 })} />
                    </label>
                    <label className="flex items-center gap-1">
                      Wp<input type="number" className="h-5 w-10 rounded border border-line bg-surface2/80 px-1 text-right outline-none" value={cfg.solar} onChange={(e) => upd({ solar: Number(e.target.value) || 0 })} />
                    </label>
                  </div>
                </div>
              );
            })}
          </div>
        )}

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
          disabled={running}
          className="mt-1.5 w-full rounded-[8px] border border-amber/50 bg-amber/10 px-3 py-2 text-[11px] font-medium uppercase tracking-[0.14em] text-amber transition-colors duration-150 hover:bg-amber/20 disabled:opacity-40"
        >
          {running ? 'Simulating…' : 'Run blackout sim'}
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

      {hour && summaryChips && (
        <div className="panel !bg-panel/60 px-3 py-2">
          {micro('Summary')}
          <div className="num mt-1 space-y-0.5 text-[12px]">
            <div className="text-ink">
              <span className="text-emerald">{summaryChips.survivors}/{summaryChips.total}</span> nodes survive {summaryChips.horizon}h {cloud}
            </div>
            <div className="text-ink">
              grid outage availability {(summaryChips.first * 100).toFixed(0)}% → <span className="text-amber">{(summaryChips.min * 100).toFixed(0)}%</span> · recovering after H+{summaryChips.restoreHour ?? 24}
            </div>
            <div className="text-faint">at H+{hour.hour}: {(hour.availability_frac * 100).toFixed(0)}% up · coverage {hour.coverage_pct.toFixed(0)}%</div>
          </div>
        </div>
      )}

      {availabilityOption && availChart.div}
      {socOption && socChart.div}

      {result && result.recommendations.length > 0 && (
        <div className="panel !bg-panel/60 px-3 py-2">
          {micro('Recommendations')}
          <ul className="mt-1 space-y-1">
            {result.recommendations.map((rec, i) => (
              <li key={i} className="flex gap-1.5 text-[11px] text-muted">
                <span className="mt-[3px] h-1.5 w-1.5 shrink-0 rounded-full bg-amber" />
                {rec}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
