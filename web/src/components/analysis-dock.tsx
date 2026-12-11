'use client';

import { useMeshStore } from '../state/store';
import OptimizePanel from './optimize-panel';
import TrafficPanel from './traffic-panel';
import BlackoutPanel from './blackout-panel';
import ComparePanel from './compare-panel';
import CostPanel from './cost-panel';

/** Docked analysis panel shown for optimize / traffic / blackout / compare / build modes. */
export default function AnalysisDock() {
  const mode = useMeshStore((s) => s.mode);
  if (mode !== 'optimize' && mode !== 'traffic' && mode !== 'blackout' && mode !== 'compare' && mode !== 'build') {
    return null;
  }
  return (
    <aside className="absolute right-[352px] top-[60px] z-30 max-h-[calc(100vh-140px)] w-80 overflow-y-auto pb-3">
      {mode === 'optimize' && <OptimizePanel />}
      {mode === 'traffic' && <TrafficPanel />}
      {mode === 'blackout' && <BlackoutPanel />}
      {mode === 'compare' && <ComparePanel />}
      {mode === 'build' && <CostPanel />}
    </aside>
  );
}
