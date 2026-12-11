'use client';

import { useState } from 'react';
import { useUiStore } from '../state/ui-store';

interface Scenario {
  n: number;
  goal: string;
  steps: string;
  outcome: string;
}

interface Section {
  title: string;
  scenarios: Scenario[];
}

// Content mirrors docs/USER_GUIDE.md — keep both in sync when scenarios change.
const SECTIONS: Section[] = [
  {
    title: 'A · Explore the city',
    scenarios: [
      { n: 1, goal: 'See Asunción in 3D', steps: 'You start in Explore (E). Drag = pan, right-drag = rotate, scroll = zoom. Right panel → CAMERA for cinematic flights; layer panel → EXAGGERATION for drama.', outcome: 'The real city — buildings colored by height-data confidence (teal measured, green floors-estimated, slate default).' },
      { n: 2, goal: 'Know what a building is', steps: 'E, then click any building.', outcome: 'Name, height + confidence badge, floors, area, data source + date, relay-suitability score — you always know measured vs estimated.' },
      { n: 3, goal: 'Find a place', steps: 'Top bar search box → "Villa Morra" → click a result.', outcome: 'The map flies there.' },
      { n: 4, goal: 'Measure anything', steps: 'Layer panel → MEASURE → DISTANCE (click points, Esc cancels) or AREA (click a ring).', outcome: 'Live geodesic distance / area readouts.' },
      { n: 5, goal: 'Switch region detail', steps: 'Layer panel → REGION TIER → Tier 1 Priority / Tier 2 Asunción / Tier 3 Region.', outcome: 'Map flies to that extent; Tier 3 streams regional context only — bulk building ingest stays lazy.' },
    ],
  },
  {
    title: 'B · Design a network',
    scenarios: [
      { n: 6, goal: 'Put a relay on a roof', steps: 'B → pick "Rooftop relay" in the palette → click a rooftop. Click the node to tune mast, TX power, gain, battery, solar, cost.', outcome: 'A full RF + power node, autosaved into the project.' },
      { n: 7, goal: 'Place other hardware', steps: 'B → palette has 10 types (tower, LoRa gateway, internet gateway, solar repeater…).', outcome: 'Mixed infrastructure — gateways matter for traffic sims.' },
      { n: 8, goal: 'Check a radio link between two roofs', steps: 'L → LINK ANALYSIS → set Slot A and Slot B ("USE NODE" or "USE COORDS") → ANALYZE.', outcome: 'Terrain cross-section with buildings, Fresnel zone, verdict banner (+margin dB or failure reasons), full link budget, suggested mast raises.' },
      { n: 9, goal: 'Coverage of one node', steps: 'Click a node → inspector → "Simulate coverage".', outcome: 'Heatmap disc — emerald strong → red marginal, computed on real terrain.' },
      { n: 10, goal: 'Auto-find relay candidates', steps: 'Layer panel → CANDIDATE RELAYS → FETCH CANDIDATES, then toggle on.', outcome: 'Amber rings = candidate rooftops, emerald lines = viable links. Hypothetical until surveyed — labeled everywhere.' },
      { n: 11, goal: 'Optimize a deployment under a budget', steps: 'O → set BUDGET, strategy, gateways, margin → RUN OPTIMIZATION.', outcome: 'Selected nodes + backbone on the map, baselines for comparison, honest method note.' },
      { n: 12, goal: 'Coverage vs money (the headline graph)', steps: 'O or N → "Coverage vs investment — coverage per dollar" → RUN SWEEP (2k/5k/8k/12k/20k defaults).', outcome: 'The curve of coverage % vs budget, plus the knee — what your money buys.' },
      { n: 13, goal: 'Plan ONE neighborhood/area', steps: 'O or N → "Plan this area": pick a neighborhood (or type a bbox) + budget → Plan area.', outcome: 'Coverage %, nodes/edges, cost, and Parts needed — the BOM in USD + PYG.' },
      { n: 14, goal: 'Compare strategies (presets)', steps: 'N → PRESET COMPARISON → budget → RUN COMPARE.', outcome: '8 presets scored on coverage, throughput, resilience, cost, fairness — table + radar.' },
      { n: 15, goal: 'Demand over a day', steps: 'N → DEMAND BY HOUR → pick preset + curve (business / evening / weekend / tourism).', outcome: 'Hourly demand per economic cluster; the "demand basis" chip says honestly what it was built from.' },
      { n: 16, goal: 'Break the network on purpose', steps: 'T → FAILURE KIND (node, gateway, geo-correlated = neighborhood outage, city power, weather…) → RUN TRAFFIC SIM → Play.', outcome: 'Replay: links colored by utilization, failed nodes red, partitions flagged, latency chips, event log.' },
      { n: 17, goal: 'Blackouts: batteries and solar', steps: 'K → duration, restore hour, cloud cover, battery/solar (or AUTO) → RUN BLACKOUT SIM → Play.', outcome: 'Nodes drain emerald→amber→red, recover with sun/grid; availability chart; computed recommendations.' },
      { n: 18, goal: 'Associate hardware to costs', steps: 'N → HARDWARE LIBRARY (filter by category). Click a placed node → HARDWARE BASIS → "Associate hardware" applies a catalog item.', outcome: 'The explicit hardware↔cost link, in USD and PYG.' },
      { n: 19, goal: 'Import real costs', steps: 'N → HARDWARE LIBRARY → IMPORT COSTS → paste CSV (name,category,cost_usd,power_watts,source_url) → Import.', outcome: '"imported N, rejected M with reasons" — honest about rejections.' },
      { n: 20, goal: 'Economic heatmap + clusters', steps: 'N → toggle Eco POIs, Clusters, Anchors, Priority zones.', outcome: 'Tech POIs (software cyan, coworking violet, universities amber, malls pink), named cluster polygons, priority zones.' },
      { n: 21, goal: 'Data completeness', steps: 'Layer panel or N → COMPLETENESS → Check.', outcome: 'Per-neighborhood buildings, measured share, POIs + amber chips listing unresolved names.' },
      { n: 22, goal: 'Save / export everything', steps: 'Projects autosave. X or per-run download buttons → JSON, GeoJSON, BOM CSV, summary MD.', outcome: 'Files tracing inputs → parameters → seed → results.' },
    ],
  },
];

function ScenarioRow({ s }: { s: Scenario }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-[8px] border border-line">
      <button
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left hover:bg-surface2/50"
      >
        <span className="min-w-0">
          <span className="num mr-1.5 text-[10px] text-faint">{String(s.n).padStart(2, '0')}</span>
          <span className="text-[12px] text-ink">{s.goal}</span>
        </span>
        <span className="text-[10px] text-faint">{open ? '▾' : '▸'}</span>
      </button>
      {open && (
        <div className="space-y-1.5 border-t border-line/70 px-2.5 py-2 text-[11px]">
          <div>
            <span className="text-[9px] uppercase tracking-[0.12em] text-faint">Steps</span>
            <div className="mt-0.5 text-muted">{s.steps}</div>
          </div>
          <div>
            <span className="text-[9px] uppercase tracking-[0.12em] text-faint">What you get</span>
            <div className="mt-0.5 text-muted">{s.outcome}</div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function GuideDrawer() {
  const open = useUiStore((s) => s.guideOpen);
  const setGuideOpen = useUiStore((s) => s.setGuideOpen);
  if (!open) return null;
  return (
    <aside className="absolute right-3 top-[60px] bottom-[68px] z-40 w-[380px] overflow-hidden">
      <div className="panel flex h-full flex-col p-0 shadow-[0_12px_36px_rgba(0,0,0,0.45)]">
        <div className="flex items-center justify-between border-b border-line px-3 py-2.5">
          <div>
            <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Guide</div>
            <div className="text-[13px] font-medium text-ink">22 scenarios, goal → steps → result</div>
          </div>
          <button
            onClick={() => setGuideOpen(false)}
            aria-label="Close guide"
            className="flex h-7 w-7 items-center justify-center rounded-[8px] border border-line text-muted hover:text-ink"
          >
            ✕
          </button>
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto px-3 py-2.5">
          <div className="rounded-[8px] border border-line px-2.5 py-2 text-[10px] leading-relaxed text-muted">
            Map = center. Left rail = modes. Left panel = layers/region. Right = inspector (what you
            clicked). Bottom = timeline.{' '}
            <span className="num text-ink">E B L O T K C X N</span> switch modes · <span className="num text-ink">?</span> this
            guide · <span className="num text-ink">Esc</span> deselect.
          </div>
          <div className="rounded-[8px] border border-line px-2.5 py-2 text-[10px] leading-relaxed text-muted">
            <span className="mr-1 inline-block h-2 w-2 rounded-full bg-emerald align-middle" /> healthy / selected ·{' '}
            <span className="mr-1 inline-block h-2 w-2 rounded-full bg-cyan align-middle" /> traffic / ok ·{' '}
            <span className="mr-1 inline-block h-2 w-2 rounded-full bg-amber align-middle" /> estimate / degraded ·{' '}
            <span className="mr-1 inline-block h-2 w-2 rounded-full bg-red align-middle" /> failed ·{' '}
            <span className="mr-1 inline-block h-2 w-2 rounded-full bg-slate-500 align-middle" /> offline
          </div>
          {SECTIONS.map((sec) => (
            <div key={sec.title}>
              <div className="mb-1 text-[10px] uppercase tracking-[0.14em] text-emerald">{sec.title}</div>
              <div className="space-y-1">
                {sec.scenarios.map((s) => (
                  <ScenarioRow key={s.n} s={s} />
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
}
