'use client';

import { create } from 'zustand';

interface UiState {
  guideOpen: boolean;
  setGuideOpen: (v: boolean) => void;
  /** modes whose hint card was dismissed this session */
  dismissedModes: Set<string>;
  dismissHint: (mode: string) => void;
}

export const useUiStore = create<UiState>((set, get) => ({
  guideOpen: false,
  setGuideOpen: (v) => set({ guideOpen: v }),
  dismissedModes: new Set<string>(),
  dismissHint: (mode) => {
    const next = new Set(get().dismissedModes);
    next.add(mode);
    set({ dismissedModes: next });
  },
}));
