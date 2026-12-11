'use client';

import { useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { useEconStore } from '../state/econ-store';
import { useEChart, themed } from '../lib/chart-kit';

function micro(text: string) {
  return <div className="text-[10px] uppercase tracking-[0.14em] text-faint">{text}</div>;
}

function fmtUsd(v: number): string {
  return `$${Math.round(v).toLocaleString('en-US')}`;
}

/**
 * COVERAGE VS INVESTMENT — headline chart. Budget grid → POST /api/optimize/sweep
 * → coverage % line/area over budget. Shared by optimize-panel and econ-dock.
 */
export default function SweepCard() {
  const sweep = useEconStore((s) => s.sweep);
  const sweepBudgets = useEconStore((s) => s.sweepBudgets);
  const loading = useEconStore((s) => s.sweepLoading);
  const setSweepBudgets = useEconStore((s) => s.setSweepBudgets);
  const runSweep = useEconStore((s) => s.runSweep);
  const [draft, setDraft] = useState(sweepBudgets.join(', '));
  const [offline, setOffline] = useState(false);

  const parseDraft = () => {
    const v = draft
      .split(/[\s,;]+/)
      .map((x) => Number(x))
      .filter((x) => Number.isFinite(x) && x > 0);
    if (v.length > 0) setSweepBudgets(v.slice(0, 12));
  };

  const run = async () => {
    setOffline(false);
    parseDraft();
    await runSweep();
    if (useEconStore.getState().sweep === null) setOffline(true);
  };

  const best = useMemo(() => {
    if (!sweep || sweep.points.length === 0) return null;
    return sweep.points.reduce((a, b) => (b.coverage_pct > a.coverage_pct ? b : a));
  }, [sweep]);

  const knee = useMemo(() => {
    if (!sweep) return null;
    const kneeBudget = sweep.knee_budget_usd;
    if (kneeBudget != null) {
      const pt = sweep.points.find((p) => p.budget_usd === kneeBudget);
      if (pt) return pt;
    }
    // diminishing-returns knee: biggest per-dollar coverage drop vs previous point
    let bestKnee: { budget_usd: number; coverage_pct: number; drop: number } | null = null;
    for (let i = 1; i < sweep.points.length; i++) {
      const prev = sweep.points[i - 1];
      const cur = sweep.points[i];
      const gain = cur.coverage_pct - prev.coverage_pct;
      const spend = cur.budget_usd - prev.budget_usd;
      const marginal = spend > 0 ? gain / spend : 0;
      if (bestKnee === null || marginal < bestKnee.drop) {
        bestKnee = { budget_usd: cur.budget_usd, coverage_pct: cur.coverage_pct, drop: marginal };
      }
    }
    return bestKnee;
  }, [sweep]);

  const option = useMemo<EChartsOption | null>(() => {
    if (!sweep || sweep.points.length === 0) return null;
    const pts = sweep.points;
    return themed({
      grid: { left: 38, right: 12, top: 12, bottom: 24 },
      tooltip: {
        trigger: 'axis',
        valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(1)}%` : String(v)),
      },
      xAxis: {
        type: 'category',
        data: pts.map((p) => fmtUsd(p.budget_usd)),
        axisLabel: { fontSize: 9 },
      },
      yAxis: {
        type: 'value',
        max: 100,
        axisLabel: { formatter: '{value}%', fontSize: 9 },
      },
      series: [
        {
          type: 'line',
          data: pts.map((p) => Number(p.coverage_pct.toFixed(1))),
          lineStyle: { color: '#10b981', width: 2 },
          itemStyle: { color: '#10b981' },
          areaStyle: { color: 'rgba(16,185,129,0.16)' },
          label: { show: true, fontSize: 9, color: '#a7f3d0', formatter: '{c}%' },
          symbolSize: 6,
        },
      ],
    });
  }, [sweep]);
  const chart = useEChart(option, 150);

  return (
    <div className="space-y-2">
      {micro('Coverage vs investment — coverage per dollar')}
      <div className="flex items-center gap-1.5">
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={parseDraft}
          placeholder="2000, 5000, 8000, 12000, 20000"
          className="num h-7 min-w-0 flex-1 rounded border border-line bg-surface2/80 px-2 text-[11px] text-ink outline-none focus:border-linebright"
        />
        <button
          onClick={run}
          disabled={loading}
          className="h-7 whitespace-nowrap rounded border border-emerald/50 bg-emerald/10 px-2.5 text-[10px] uppercase tracking-[0.14em] text-emerald transition-colors duration-150 hover:bg-emerald/20 disabled:opacity-40"
        >
          {loading ? 'Sweeping…' : 'Run sweep'}
        </button>
      </div>

      {option && (
        <>
          {sweep?.derived && (
            <div className="text-[9px] uppercase tracking-[0.1em] text-faint">
              derived from per-budget optimizer runs (greedy) — sweep endpoint pending
            </div>
          )}
          {chart.div}
          <div className="grid grid-cols-2 gap-1.5">
            <div className="rounded-[8px] border border-line px-2 py-1.5">
              <div className="text-[9px] uppercase tracking-[0.14em] text-faint">Best coverage</div>
              <div className="num text-[12px] text-emerald">
                {best ? `${best.coverage_pct.toFixed(1)}%` : '—'}
                <span className="text-faint">{best ? ` @ ${fmtUsd(best.budget_usd)}` : ''}</span>
              </div>
            </div>
            <div className="rounded-[8px] border border-line px-2 py-1.5">
              <div className="text-[9px] uppercase tracking-[0.14em] text-faint">Cost at knee</div>
              <div className="num text-[12px] text-cyan">
                {knee ? fmtUsd(knee.budget_usd) : '—'}
                <span className="text-faint">{knee ? ` · ${knee.coverage_pct.toFixed(1)}%` : ''}</span>
              </div>
            </div>
          </div>
        </>
      )}

      {offline && (
        <div className="rounded-[8px] border border-line px-2.5 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber">
          Sweep endpoint unavailable · <button onClick={run} className="underline hover:text-ink">retry</button>
        </div>
      )}
    </div>
  );
}
