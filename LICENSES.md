# Third-Party Assets & Commercial Licensing

All bundled assets in this project are sourced under permissive, commercial-friendly licenses.

## 1. Flag SVGs (`./flags/*.svg`)
- **Source:** [`flag-icons`](https://github.com/lipis/flag-icons) v7.6.0 by Panayiotis Lipiridis
- **License:** MIT License (full text retained in `./flags/LICENSE`)
- **Commercial use:** Permitted. Retain the MIT copyright & permission notice in `./flags/LICENSE` when distributing.
- **Optimization & proportions:**
  - All 195 sovereign-nation SVGs were optimized with SVGO (`floatPrecision: 1`, `multipass: true`).
  - `ch.svg` (Switzerland) and `va.svg` (Vatican City) use the `1x1` square variants to preserve their official 1:1 square proportions; the remaining 193 flags use the `4x3` variants.

## 2. Country Border Polygons (`./countries.geo.json`)
- **Source:** [Natural Earth](https://www.naturalearthdata.com/) (`ne_110m_admin_0_countries` and `ne_50m_admin_0_countries`)
- **License:** Public Domain
- **Commercial use:** Permitted with no restrictions or required attribution.
- **Optimization:**
  - Filtered to the 195 nations in the study deck and stripped to only `ISO_A2` and `NAME` properties.
  - Uses `1:50m` polygons (3 decimal places) for 79 smaller countries & microstates so island/microstate shapes remain accurate, and `1:110m` polygons (2 decimal places) for the remaining 116 larger countries to keep the file compact (~89 KB gzipped).

## 3. Runtime Libraries & Map Tiles (Referenced in `index.html`)
- **MapLibre GL JS (`v5.6.1`):** BSD-3-Clause License (commercial use permitted).
- **OpenFreeMap (`tiles.openfreemap.org`):** Free for commercial use; keep `attributionControl: true` enabled on the MapLibre map (already set in `index.html`) so OpenStreetMap / OpenMapTiles attribution remains visible.
