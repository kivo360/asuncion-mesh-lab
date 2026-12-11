'use client';

import { useMeshStore, MODES } from '../state/store';
import { useUiStore } from '../state/ui-store';

const HINTS: Record<string, { what: string; start: string }> = {
  explore: { what: 'Browse the 3D city, inspect buildings, search and measure.', start: 'Click any building to see its real data. Press ? for the guide.' },
  build: { what: 'Place hypothetical mesh nodes on rooftops and towers.', start: 'Pick a node type below-left, then click a rooftop on the map.' },
  link: { what: 'Test whether a radio link between two points works.', start: 'Use the Link analysis panel to fill Slot A and Slot B, then Analyze.' },
  optimize: { what: 'Let the optimizer pick the best network for your budget.', start: 'Set a budget and press Run optimization. Or run "Coverage vs investment — coverage per dollar" below.' },
  traffic: { what: 'Simulate traffic flows — normal or with failures.', start: 'Pick a failure kind (or none), press Run traffic sim, then Play on the timeline.' },
  blackout: { what: 'See how long nodes survive on batteries and solar.', start: 'Set outage length, press Run blackout sim, then Play.' },
  compare: { what: 'Compare saved runs and export plans, BOMs and summaries.', start: 'Runs you have executed appear here; download any of them.' },
  export: { what: 'Download project plans, bill of materials and summaries.', start: 'Use the download buttons — files trace inputs, parameters and seeds.' },
  econ: { what: 'Costs, hardware, demand — the money view of the network.', start: 'Start with "Coverage vs investment" (coverage per dollar) or "Plan this area" for one neighborhood.' },
};

/**
 * First-entry hint card per mode. Dismissed modes stay hidden for the session
 * (no persistence — onboarding, not nagging).
 */
export default function ModeHint() {
  const mode = useMeshStore((s) => s.mode);
  const dismissed = useUiStore((s) => s.dismissedModes);
  const dismissHint = useUiStore((s) => s.dismissHint);
  if (dismissed.has(mode)) return null;
  const meta = MODES.find((m) => m.id === mode);
  const hint = HINTS[mode];
  if (!meta || !hint) return null;
  return (
    <div className="panel absolute left-[60px] bottom-[76px] z-30 w-[340px] px-3 py-2.5 shadow-[0_12px_36px_rgba(0,0,0,0.45)]">
      <div className="flex items-start justify-between gap-2">
        <div className="text-[10px] uppercase tracking-[0.14em] text-emerald">{meta.label} mode</div>
        <button
          onClick={() => dismissHint(mode)}
          aria-label="Dismiss hint"
          className="text-[10px] text-faint hover:text-ink"
        >
          ✕
        </button>
      </div>
      <div className="mt-1 text-[11px] leading-snug text-muted">{hint.what}</div>
      <div className="mt-1 text-[11px] leading-snug text-ink">Start here: {hint.start}</div>
    </div>
  );
}
