'use client';

import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export type RunKind = 'traffic' | 'blackout' | 'optimize' | 'compare';

export interface RunRecord {
  id: string;
  name: string;
  kind: RunKind;
  createdAt: number;
  seed: number | null;
  runtimeS: number | null;
  metricLabel: string;
  metricValue: number | null;
  /** Full result payload for detail drawer; kept small-ish by callers. */
  result: unknown;
}

interface RunsState {
  runs: RunRecord[];
  addRun: (r: RunRecord) => void;
  removeRun: (id: string) => void;
  clearRuns: () => void;
}

const MAX_RUNS = 8;

export const useRunsStore = create<RunsState>()(
  persist(
    (set) => ({
      runs: [],
      addRun: (r) => set((s) => ({ runs: [r, ...s.runs.filter((x) => x.id !== r.id)].slice(0, MAX_RUNS) })),
      removeRun: (id) => set((s) => ({ runs: s.runs.filter((r) => r.id !== id) })),
      clearRuns: () => set({ runs: [] }),
    }),
    { name: 'asuncion-mesh-runs' },
  ),
);
