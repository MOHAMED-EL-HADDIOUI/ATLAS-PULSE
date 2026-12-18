import type { StyleSpecification } from "maplibre-gl";

export const FONT_STACK = ["NotoSansRegular"];

export function labelFieldForLocale(locale: string): unknown {
  if (locale === "ar") return ["coalesce", ["get", "name_ar"], ["get", "name"]];
  if (locale === "fr") return ["coalesce", ["get", "name_fr"], ["get", "name"]];
  return ["get", "name"];
}

export function buildMapStyle(origin: string): StyleSpecification {
  const glyphs = `${origin}/fonts/{fontstack}/{range}.pbf`;
  const style = {
    version: 8,
    name: "atlas-pulse-earth",
    glyphs,
    projection: { type: "globe" },
    sky: {
      "sky-color": "#06142a",
      "sky-horizon-blend": 0.55,
      "horizon-color": "#1a4876",
      "horizon-fog-blend": 0.55,
      "fog-color": "#050a13",
      "fog-ground-blend": 0.08,
      "atmosphere-blend": 0.85,
    },
    light: {
      anchor: "map",
      color: "#d7e8ff",
      intensity: 0.14,
      position: [1.4, 205, 45],
    },
    sources: {
      earth: {
        type: "image",
        url: `${origin}/geo/earth-observation.webp`,
        coordinates: [
          [-180, 85.051129],
          [180, 85.051129],
          [180, -85.051129],
          [-180, -85.051129],
        ],
      },
      countries: {
        type: "geojson",
        data: `${origin}/geo/world-countries.geo.json`,
        promoteId: "id",
      },
      graticule: {
        type: "geojson",
        data: `${origin}/geo/graticule.geo.json`,
      },
      stories: {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
        cluster: true,
        clusterRadius: 44,
        clusterMaxZoom: 4,
        clusterProperties: {},
      },
      "selected-loc": {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      },
    },
    layers: [
      {
        id: "background",
        type: "background",
        paint: { "background-color": "#04070d" },
      },
      {
        id: "earth",
        type: "raster",
        source: "earth",
        paint: {
          "raster-opacity": 1,
          "raster-fade-duration": 0,
          "raster-resampling": "linear",
          "raster-saturation": 0.04,
          "raster-contrast": 0.05,
          "raster-brightness-min": 0.0,
          "raster-brightness-max": 0.96,
        },
      },
      {
        id: "graticule",
        type: "line",
        source: "graticule",
        paint: {
          "line-color": "rgba(140, 190, 235, 0.13)",
          "line-width": 0.5,
          "line-opacity": 0.8,
        },
      },
      {
        id: "countries-fill",
        type: "fill",
        source: "countries",
        paint: {
          "fill-color": "rgba(0, 0, 0, 0)",
          "fill-opacity": 0.9,
        },
      },
      {
        id: "countries-glow",
        type: "line",
        source: "countries",
        filter: ["==", ["get", "id"], "__none__"],
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": "#43d9ff",
          "line-width": 6,
          "line-blur": 5,
          "line-opacity": 0,
        },
      },
      {
        id: "countries-line",
        type: "line",
        source: "countries",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": "rgba(142, 176, 216, 0.46)",
          "line-width": 0.55,
        },
      },
      {
        id: "country-labels",
        type: "symbol",
        source: "countries",
        layout: {
          "text-field": ["get", "name"],
          "text-font": FONT_STACK,
          "text-size": ["interpolate", ["linear"], ["zoom"], 1, 8, 3, 9.4, 5.5, 11.4, 8, 13],
          "text-max-width": 7.5,
          "text-letter-spacing": 0.05,
          "text-transform": "uppercase",
          "text-padding": 6,
          "symbol-placement": "point",
          "symbol-sort-key": ["-", ["get", "_area"]],
        },
        paint: {
          "text-color": "rgba(206, 224, 243, 0.78)",
          "text-halo-color": "rgba(3, 8, 15, 0.92)",
          "text-halo-width": 1.3,
          "text-halo-blur": 0.4,
          "text-opacity": ["interpolate", ["linear"], ["zoom"], 1, 0.85, 6, 0.72],
        },
      },
      // ── Story clusters ────────────────────────────────────────────────
      {
        id: "story-cluster-glow",
        type: "circle",
        source: "stories",
        filter: ["has", "point_count"],
        paint: {
          "circle-color": "#43d9ff",
          "circle-opacity": 0.16,
          "circle-blur": 0.7,
          "circle-radius": ["step", ["get", "point_count"], 22, 5, 28, 12, 36, 30, 46],
        },
      },
      {
        id: "story-clusters",
        type: "circle",
        source: "stories",
        filter: ["has", "point_count"],
        paint: {
          "circle-color": [
            "step",
            ["get", "point_count"],
            "#43d9ff",
            6,
            "#5aa7ff",
            14,
            "#8792ff",
          ],
          "circle-opacity": 0.94,
          "circle-stroke-color": "rgba(4, 12, 22, 0.9)",
          "circle-stroke-width": 2,
          "circle-radius": ["step", ["get", "point_count"], 13, 2, 16, 5, 20, 12, 26, 25, 32],
        },
      },
      {
        id: "story-cluster-count",
        type: "symbol",
        source: "stories",
        filter: ["has", "point_count"],
        layout: {
          "text-field": ["get", "point_count_abbreviated"],
          "text-font": FONT_STACK,
          "text-size": 11,
          "text-allow-overlap": true,
          "text-ignore-placement": true,
        },
        paint: {
          "text-color": "#03131f",
        },
      },
      // ── Individual location markers ───────────────────────────────────
      {
        id: "stories-pulse",
        type: "circle",
        source: "stories",
        filter: ["!", ["has", "point_count"]],
        paint: {
          "circle-color": ["get", "color"],
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, 8, 4, 12, 8, 18],
          "circle-opacity": 0.3,
          "circle-pitch-alignment": "viewport",
        },
      },
      {
        id: "stories-ring",
        type: "circle",
        source: "stories",
        filter: ["!", ["has", "point_count"]],
        paint: {
          "circle-color": "rgba(0,0,0,0)",
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 1.5, ["*", ["get", "size"], 1.4], 5, ["*", ["get", "size"], 1.75], 9, ["*", ["get", "size"], 2.1]],
          "circle-stroke-color": ["get", "color"],
          "circle-stroke-width": 1,
          "circle-stroke-opacity": 0.4,
          "circle-pitch-alignment": "viewport",
        },
      },
      {
        id: "stories-point",
        type: "circle",
        source: "stories",
        filter: ["!", ["has", "point_count"]],
        paint: {
          "circle-color": ["get", "color"],
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 1.5, ["*", ["get", "size"], 0.92], 5, ["*", ["get", "size"], 1.08], 9, ["*", ["get", "size"], 1.22]],
          "circle-stroke-color": "rgba(4, 10, 18, 0.92)",
          "circle-stroke-width": 1.5,
          "circle-opacity": 1,
          "circle-pitch-alignment": "viewport",
        },
      },
      // ── Selected location highlight ───────────────────────────────────
      {
        id: "selected-halo",
        type: "circle",
        source: "selected-loc",
        paint: {
          "circle-radius": 24,
          "circle-color": ["get", "color"],
          "circle-opacity": 0.16,
          "circle-blur": 0.6,
        },
      },
      {
        id: "selected-pulse",
        type: "circle",
        source: "selected-loc",
        paint: {
          "circle-radius": 14,
          "circle-color": "rgba(0,0,0,0)",
          "circle-stroke-color": ["get", "color"],
          "circle-stroke-width": 1.6,
          "circle-stroke-opacity": 0.6,
        },
      },
      {
        id: "selected-ring",
        type: "circle",
        source: "selected-loc",
        paint: {
          "circle-radius": 13,
          "circle-color": "rgba(0,0,0,0)",
          "circle-stroke-color": "#d9f7ff",
          "circle-stroke-width": 1.8,
          "circle-stroke-opacity": 0.95,
        },
      },
      {
        id: "selected-core",
        type: "circle",
        source: "selected-loc",
        paint: {
          "circle-radius": 5.2,
          "circle-color": "#ffffff",
          "circle-stroke-color": ["get", "color"],
          "circle-stroke-width": 2.2,
        },
      },
    ],
  };
  return style as unknown as StyleSpecification;
}
