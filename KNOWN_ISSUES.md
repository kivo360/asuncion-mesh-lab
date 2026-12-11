# KNOWN_ISSUES.md — Outstanding defects and limitations

## Limitations (scientific honesty, not defects)
- **LI-001 (minor, open)**: No map labels (barrio/street names) — no glyph/font server for symbol layers. Plan (M9): deck.gl TextLayer over barrio boundaries + major streets (system fonts, no glyphs needed) — cheaper than a glyphs PBF pipeline; node labels also via TextLayer. Workaround meanwhile: search + inspector.
- **LI-002 (major, documented)**: Height provenance skew — citywide only 2.8% measured / 2.1% floors-estimated / 95.1% class-default (Centro dense with measured; periphery default). UI encodes this via color families; exports include shares.
- **LI-003 (documented)**: GLO-30 is a DSM — in dense urban blocks ground samples may include structure/canopy bias (ADR-005); RF profiles treat DEM as ground + explicit building heights from footprints, so no double-count within footprints, but intra-block ground bias remains possible.
- **LI-004 (documented)**: RF models are approximations (FSPL + knife-edge + empirical clutter/rain/gaseous fits) — valid for LOS-dominant community mesh planning, NOT a substitute for ITM/P.1812 field-grade prediction or on-site surveys. All outputs labeled modeled.
- **LI-005 (documented)**: Population coverage uses WorldPop 2020 constrained raster (dated) clipped to padded bbox incl. adjacent metro districts — labeled as such wherever used.

## Defects
None open.
