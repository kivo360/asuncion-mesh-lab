'use client';

import { useEffect } from 'react';
import MapView from '../components/map-view';
import ModeRail from '../components/mode-rail';
import Topbar from '../components/topbar';
import LayerPanel from '../components/layer-panel';
import Inspector from '../components/inspector';
import Timeline from '../components/timeline';
import BuildTool from '../components/build-tool';
import AnalysisDock from '../components/analysis-dock';
import { useMeshStore, type AppMode } from '../state/store';

const KEY_MODES: Record<string, AppMode> = {
  e: 'explore', b: 'build', l: 'link', o: 'optimize',
  t: 'traffic', k: 'blackout', c: 'compare', x: 'export',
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
      <BuildTool />
      <Timeline />
    </div>
  );
}
