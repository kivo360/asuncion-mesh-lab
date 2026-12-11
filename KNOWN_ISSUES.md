# KNOWN_ISSUES.md — Outstanding defects and limitations

## Limitations (scientific honesty, not defects)
- **LI-001 (minor, open)**: No map labels (barrio/street names) — no glyph/font server for symbol layers. Plan (M9): deck.gl TextLayer over barrio boundaries + major streets (system fonts, no glyphs needed) — cheaper than a glyphs PBF pipeline; node labels also via TextLayer. Workaround meanwhile: search + inspector.
- **LI-002 (major, documented)**: Height provenance skew — citywide only 2.8% measured / 2.1% floors-estimated / 95.1% class-default (Centro dense with measured; periphery default). UI encodes this via color families; exports include shares.
- **LI-003 (documented)**: GLO-30 is a DSM — in dense urban blocks ground samples may include structure/canopy bias (ADR-005); RF profiles treat DEM as ground + explicit building heights from footprints, so no double-count within footprints, but intra-block ground bias remains possible.
- **LI-004 (documented)**: RF models are approximations (FSPL + knife-edge + empirical clutter/rain/gaseous fits) — valid for LOS-dominant community mesh planning, NOT a substitute for ITM/P.1812 field-grade prediction or on-site surveys. All outputs labeled modeled.
- **LI-005 (documented)**: Population coverage uses WorldPop 2020 constrained raster (dated) clipped to padded bbox incl. adjacent metro districts — labeled as such wherever used.
- **LI-006 (minor, open)**: Terrain cross-section chart constrained to the 320 px inspector column — cramped for long paths. Enhancement (not defect): dock the chart as a bottom sheet over the map.
- **LI-007 (minor, open)**: Terrain tiles cover the city bbox only; context layers (water/roads) extend slightly beyond it — at far edges the map renders flat (MapLibre degrades gracefully, no errors). Extend tile AOI when adding Greater Asunción.
- **LI-008 (minor, open)**: No frontend unit tests (vitest) — web verification is typecheck + production build + scripted browser flows. Add vitest store/measure tests when budget allows.

## Defects
None open.
- **LI-009 (minor, open)**: ECharts y-axis labels on some charts render with excess decimals ("0.000"-style formatting) — cosmetic; values and curves are correct.
- **LI-010 (minor, open)**: Node selection via synthetic/automated clicks on deck.gl layers couldn't be exercised by the test harness (deck's event manager needs real pointer input); verified instead via API + render evidence. Real-mouse node clicks use the native path.
