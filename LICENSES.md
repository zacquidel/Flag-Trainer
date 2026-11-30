# Third-Party Assets & Commercial Licensing

All bundled and runtime assets used by **Flag Trainer** are sourced under permissive, commercial-friendly licenses.

## 1. Country Border Polygons (`./countries.geo.json`)
- **Source:** [Natural Earth](https://www.naturalearthdata.com/) (`ne_50m_admin_0_countries.geojson`, 1:50m scale)
- **License:** Public Domain
- **Commercial use:** Permitted with no restrictions or required attribution.
- **Optimization:**
  - Filtered to the 195 sovereign nations in Flag Trainer's study deck (`RAW_FLAG_NATIONS`) and stripped to `ISO_A2` and `NAME` properties only.
  - Coordinates rounded to 3 decimal places (~111 m precision), preserving 100% of Natural Earth 1:50m coastline vertices while cutting transfer size by ~50% (~500 KB gzipped vs. ~999 KB).
  - Authoritative microstate/island overrides (`"va"` Vatican City, `"cy"` full-island Cyprus) remain embedded in `COUNTRY_BORDER_OVERRIDES` inside `index.html`.

## 2. Flag SVGs (Loaded via `flagcdn.com`)
- **Source:** Official national flag SVGs served from [`flagcdn.com`](https://flagpedia.net/download/api) (true official flag proportions across all 195 nations, including non-rectangular and square flags such as Nepal, Switzerland, Vatican City, Qatar, and Belgium).
- **License:** National flag designs are in the public domain; verify downstream hosting terms if self-hosting a local `flags/` bundle in the future.

## 3. Runtime Libraries & Map Tiles (Dynamically Loaded on Demand)
- **MapLibre GL JS (`v5.6.1`):** BSD-3-Clause License (commercial use permitted).
- **OpenFreeMap (`tiles.openfreemap.org`):** Free for commercial use with OpenStreetMap / OpenMapTiles attribution preserved via MapLibre's `AttributionControl`.
- **CARTO Basemaps (automatic fallback styles):** Free for non-commercial / personal use; review CARTO terms before commercial redistribution if fallback styles are relied upon.
