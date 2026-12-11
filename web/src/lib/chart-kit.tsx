'use client';

import { useEffect, useRef } from 'react';
import * as echarts from 'echarts';

export const CHART_COLORS = ['#10b981', '#22d3ee', '#f59e0b', '#ef4444', '#8b5cf6'];

const AXIS_LINE = '#223040';
const TEXT_MUTED = '#8b98a5';

/** Merge shared dark theme defaults into a chart option. Caller's values win. */
export function themed(option: echarts.EChartsOption): echarts.EChartsOption {
  const base: echarts.EChartsOption = {
    color: CHART_COLORS,
    backgroundColor: 'transparent',
    textStyle: { fontFamily: 'var(--font-jetbrains, "JetBrains Mono", monospace)', color: TEXT_MUTED },
    grid: { left: 44, right: 14, top: 14, bottom: 26 },
    tooltip: {
      backgroundColor: '#101a26',
      borderColor: AXIS_LINE,
      textStyle: { color: '#e6edf3', fontSize: 11, fontFamily: 'JetBrains Mono, monospace' },
    },
    xAxis: {
      axisLine: { lineStyle: { color: AXIS_LINE } },
      axisTick: { lineStyle: { color: AXIS_LINE } },
      axisLabel: { color: TEXT_MUTED, fontSize: 10 },
      splitLine: { lineStyle: { color: AXIS_LINE, opacity: 0.35 } },
    },
    yAxis: {
      axisLine: { lineStyle: { color: AXIS_LINE } },
      axisLabel: { color: TEXT_MUTED, fontSize: 10 },
      splitLine: { lineStyle: { color: AXIS_LINE, opacity: 0.35 } },
    },
    legend: { textStyle: { color: TEXT_MUTED, fontSize: 10 }, icon: 'roundRect', itemWidth: 10, itemHeight: 4 },
  };
  return deepMerge(base, option) as echarts.EChartsOption;
}

function isPlainObject(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v);
}

function deepMerge(base: unknown, over: unknown): unknown {
  if (isPlainObject(base) && isPlainObject(over)) {
    const out: Record<string, unknown> = { ...base };
    for (const k of Object.keys(over)) {
      out[k] = k in base ? deepMerge(base[k], over[k]) : over[k];
    }
    return out;
  }
  return over ?? base;
}

/**
 * Mount an ECharts instance on a ref'd div, sized to its container, disposed
 * on unmount. `option` re-applied via setOption (notMerge) whenever it changes.
 */
export function useEChart(option: echarts.EChartsOption | null, height = 220) {
  const ref = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);

  const hasOption = option != null;

  useEffect(() => {
    // div renders conditionally on `option`; (re)init when it first mounts with data
    if (!ref.current || !hasOption) return;
    const chart = echarts.init(ref.current);
    chart.setOption(option!, true);
    chartRef.current = chart;
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, [hasOption]);

  useEffect(() => {
    if (!chartRef.current || !option) return;
    chartRef.current.setOption(option, true);
  }, [option]);

  return {
    ref,
    chart: chartRef,
    div: (
      <div ref={ref} style={{ width: '100%', height }} className="w-full" />
    ),
  };
}
