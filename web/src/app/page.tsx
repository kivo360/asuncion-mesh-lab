'use client';

import { useEffect } from 'react';
import MapView from '../components/map-view';
import ModeRail from '../components/mode-rail';
import Topbar from '../components/topbar';
import LayerPanel from '../components/layer-panel';
import Inspector from '../components/inspector';
import Timeline from '../components/timeline';
import BuildTool from '../components/build-tool';
import EconDock from '../components/econ-dock';
import AnalysisDock from '../components/analysis-dock';
import { useMeshStore, type AppMode } from '../state/store';
import { useUiStore } from '../state/ui-store';
import GuideDrawer from '../components/guide-drawer';
import ModeHint from '../components/mode-hint';

const KEY_MODES: Record<string, AppMode> = {
  e: 'explore', b: 'build', l: 'link', o: 'optimize',
  t: 'traffic', k: 'blackout', c: 'compare', x: 'export', n: 'econ',
};

export default function Page() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'SELECT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) {
        return;
      }
      const s = useMeshStore.getState();
      if (e.key === 'Escape') {
        if (s.measureMode) s.setMeasureMode(null);
        else {
          s.selectNode(null);
          s.setBuilding(null);
          s.setMeasureMode(null);
          s.clearMeasure();
        }
        return;
      }
      if (e.key === '?' && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        useUiStore.getState().setGuideOpen(!useUiStore.getState().guideOpen);
        return;
      }
      const next = KEY_MODES[e.key.toLowerCase()];
      if (next && !e.metaKey && !e.ctrlKey && !e.altKey) s.setMode(next);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  return (
    <div className="relative h-screen w-screen overflow-hidden bg-base text-ink">
      <MapView />
      <ModeRail />
      <Topbar />
      <LayerPanel />
      <Inspector />
      <AnalysisDock />
      <EconDock />
      <BuildTool />
      <Timeline />
      <GuideDrawer />
      <ModeHint />
    </div>
  );
}
