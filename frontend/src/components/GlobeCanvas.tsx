"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl, {
  type GeoJSONSource,
  type Map as MlMap,
  type MapMouseEvent,
  type PaddingOptions,
  type Popup,
} from "maplibre-gl";
import { MACRO_REGIONS } from "@/lib/constants";
import { categoryColor, formatRelative, storyFallsInBucket, storyMatchesLocation } from "@/lib/format";
import { categoryDisplayName, translate } from "@/lib/i18n";
import { buildMapStyle, labelFieldForLocale } from "@/lib/mapStyle";
import type { Story, UiLocale } from "@/lib/types";
import { controller } from "@/store/controller";
import { useAtlas, type AtlasState } from "@/store/useAtlas";

type BBox = [[number, number], [number, number]];
let boundsCache: Record<string, BBox> | null = null;
let boundsPromise: Promise<Record<string, BBox>> | null = null;

type Ring = number[][];
type PolyBBox = { minLng: number; minLat: number; maxLng: number; maxLat: number; cx: number; cy: number };

function polygonBBox(poly: unknown): PolyBBox | null {
  let minLng = 180;
  let minLat = 90;
  let maxLng = -180;
  let maxLat = -90;
  const visit = (c: unknown) => {
    if (!Array.isArray(c)) return;
    if (typeof c[0] === "number" && typeof c[1] === "number") {
      const x = c[0] as number;
      const y = c[1] as number;
      if (x < minLng) minLng = x;
      if (y < minLat) minLat = y;
      if (x > maxLng) maxLng = x;
      if (y > maxLat) maxLat = y;
      return;
    }
    for (const item of c) visit(item);
  };
  visit(poly);
  if (minLng > maxLng) return null;
  return { minLng, minLat, maxLng, maxLat, cx: (minLng + maxLng) / 2, cy: (minLat + maxLat) / 2 };
}

function angularDistance(aLng: number, aLat: number, bLng: number, bLat: number): number {
  let dx = Math.abs(aLng - bLng);
  if (dx > 180) dx = 360 - dx;
  const dy = aLat - bLat;
  return Math.sqrt(dx * dx + dy * dy);
}

/**
 * Compute a framing bounding box per country from Natural Earth polygons, keeping the
 * polygon cluster around the country's registry centroid so overseas territories
 * (French Guiana, Alaska, Réunion, …) do not distort the country view.
 */
function loadCountryBounds(centroids: Record<string, [number, number]>): Promise<Record<string, BBox>> {
  if (boundsCache) return Promise.resolve(boundsCache);
  if (!boundsPromise) {
    boundsPromise = fetch("/geo/world-countries.geo.json")
      .then((r) => r.json())
      .then((geo: { features: Array<{ id?: string; properties?: { id?: string }; geometry: { type?: string; coordinates?: unknown } }> }) => {
        const out: Record<string, BBox> = {};
        for (const f of geo.features || []) {
          const id = String(f.id || f.properties?.id || "");
          if (!id) continue;
          const geom = f.geometry || {};
          const rawPolys: unknown[] = geom.type === "Polygon" ? [geom.coordinates] : geom.type === "MultiPolygon" && Array.isArray(geom.coordinates) ? (geom.coordinates as unknown[]) : [];
          const polys = rawPolys.map(polygonBBox).filter((b): b is PolyBBox => Boolean(b));
          if (!polys.length) continue;
          const centroid = centroids[id];
          let anchor = polys[0];
          if (centroid) {
            let best = Infinity;
            for (const pb of polys) {
              const inside = centroid[0] >= pb.minLng && centroid[0] <= pb.maxLng && centroid[1] >= pb.minLat && centroid[1] <= pb.maxLat;
              const dist = inside ? 0 : angularDistance(centroid[0], centroid[1], pb.cx, pb.cy);
              if (dist < best) {
                best = dist;
                anchor = pb;
              }
            }
          }
          let minLng = 180;
          let minLat = 90;
          let maxLng = -180;
          let maxLat = -90;
          for (const pb of polys) {
            if (angularDistance(pb.cx, pb.cy, anchor.cx, anchor.cy) > 18) continue;
            if (pb.minLng < minLng) minLng = pb.minLng;
            if (pb.minLat < minLat) minLat = pb.minLat;
            if (pb.maxLng > maxLng) maxLng = pb.maxLng;
            if (pb.maxLat > maxLat) maxLat = pb.maxLat;
          }
          if (minLng <= maxLng) out[id] = [[minLng, minLat], [maxLng, maxLat]];
        }
        boundsCache = out;
        return out;
      })
      .catch(() => {
        boundsPromise = null;
        return {};
      });
  }
  return boundsPromise;
}

function computePadding(state: AtlasState): Required<PaddingOptions> {
  const W = window.innerWidth;
  const H = window.innerHeight;
  const rtl = document.documentElement.dir === "rtl";
  const topbar = document.querySelector(".topbar") as HTMLElement | null;
  const topbarBottom = topbar ? topbar.getBoundingClientRect().bottom : state.health?.demo_mode ? 94 : 70;
  if (W < 1024) {
    const sheet = state.mobileSheet === "peek" ? 118 : state.mobileSheet === "full" ? H * 0.92 : H * 0.52;
    const bottom = Math.min(H * 0.7, sheet + 104);
    return { top: Math.round(topbarBottom + 46), bottom: Math.round(bottom), left: 0, right: 0 };
  }
  const top = Math.round(topbarBottom + 48);
  const bottom = 150;
  const l = state.leftOpen ? 290 : 16;
  const r = state.rightOpen ? 420 : 16;
  return rtl ? { top, bottom, left: r, right: l } : { top, bottom, left: l, right: r };
}

function mercY(lat: number): number {
  const clamped = Math.max(-85, Math.min(85, lat));
  return Math.log(Math.tan(Math.PI / 4 + (clamped * Math.PI) / 360));
}

function countryCamera(bb: BBox, padding: Required<PaddingOptions>, w: number, h: number): { center: [number, number]; zoom: number } {
  const [minLng, minLat] = bb[0];
  const [maxLng, maxLat] = bb[1];
  const dLng = Math.max(0.25, maxLng - minLng);
  const dY = Math.max(0.002, Math.abs(mercY(maxLat) - mercY(minLat)));
  const availW = Math.max(220, w - padding.left - padding.right);
  const availH = Math.max(220, h - padding.top - padding.bottom);
  const safety = 0.78;
  const zW = Math.log2((availW * safety) / (512 * (dLng / 360)));
  const zH = Math.log2((availH * safety) / (512 * (dY / (2 * Math.PI))));
  const zoom = Math.max(1.95, Math.min(6.1, Math.min(zW, zH)));
  return { center: [(minLng + maxLng) / 2, (minLat + maxLat) / 2], zoom };
}

function computeGlobalZoom(padding: Required<PaddingOptions>): number {
  const W = window.innerWidth;
  const H = window.innerHeight;
  const availW = Math.max(240, W - padding.left - padding.right);
  const availH = Math.max(240, H - padding.top - padding.bottom);
  const diameter = 0.99 * Math.min(availW, availH);
  const radius = diameter / 2;
  const lat = 22;
  const z = Math.log2((radius * 2 * Math.PI * Math.cos((lat * Math.PI) / 180)) / 512);
  return Math.min(2.9, Math.max(1.2, z));
}

function applyCountryPaint(map: MlMap, selectedId: string | null, hoverId: string | null) {
  try {
    const sel = selectedId || "__none__";
    const hov = hoverId || "__none__";
    map.setPaintProperty("countries-fill", "fill-color", [
      "case",
      ["==", ["get", "id"], sel],
      "rgba(67, 217, 255, 0.17)",
      ["==", ["get", "id"], hov],
      "rgba(80, 136, 255, 0.11)",
      "rgba(0, 0, 0, 0)",
    ]);
    map.setPaintProperty("countries-line", "line-color", [
      "case",
      ["==", ["get", "id"], sel],
      "#86ecff",
      ["==", ["get", "id"], hov],
      "#9dbcff",
      "rgba(142, 176, 216, 0.46)",
    ]);
    map.setPaintProperty("countries-line", "line-width", [
      "case",
      ["==", ["get", "id"], sel],
      1.9,
      ["==", ["get", "id"], hov],
      1.15,
      0.55,
    ]);
    map.setFilter("countries-glow", ["==", ["get", "id"], sel]);
    map.setPaintProperty("countries-glow", "line-opacity", selectedId ? 0.6 : 0);
  } catch {
    // style not ready
  }
}

interface GroupedLocation {
  primary: Story;
  bestScore: number;
  ids: string[];
}

function buildStoryFeatures(stories: Story[]) {
  const groups = new Map<string, GroupedLocation>();
  for (const s of stories) {
    const loc = s.location;
    if (!loc || typeof loc.latitude !== "number" || typeof loc.longitude !== "number") continue;
    if (!Number.isFinite(loc.latitude) || !Number.isFinite(loc.longitude)) continue;
    const key = loc.id || `${loc.name}-${loc.latitude.toFixed(3)}-${loc.longitude.toFixed(3)}`;
    const existing = groups.get(key);
    if (!existing) {
      groups.set(key, { primary: s, bestScore: s.importance_score, ids: [s.id] });
    } else {
      existing.ids.push(s.id);
      if (s.importance_score > existing.bestScore) {
        existing.primary = s;
        existing.bestScore = s.importance_score;
      }
    }
  }
  const features = [];
  for (const [key, g] of groups) {
    const s = g.primary;
    const loc = s.location!;
    features.push({
      type: "Feature" as const,
      properties: {
        loc_id: key,
        primary_id: s.id,
        title: s.title,
        source: s.source_name,
        color: categoryColor(s.category),
        category: s.category,
        category_name: s.category_name || s.category,
        published_at: s.published_at,
        count: g.ids.length,
        importance: g.bestScore,
        size: Math.round((5.2 + (g.bestScore / 100) * 3.4) * 10) / 10,
        story_ids: g.ids,
        loc_name: loc.name,
        precision: loc.precision,
        country_code: loc.country_code || s.country_code || "",
      },
      geometry: { type: "Point" as const, coordinates: [loc.longitude, loc.latitude] },
    });
  }
  return { type: "FeatureCollection" as const, features };
}

function locateStory(locateId: string | null, stories: Story[]): Story | null {
  if (!locateId) return null;
  return stories.find((s) => s.id === locateId) || null;
}

function buildStoryPopup(props: Record<string, unknown>, locale: UiLocale): HTMLDivElement {
  const el = document.createElement("div");
  el.className = "map-popup";
  el.style.pointerEvents = "none";

  const top = document.createElement("div");
  top.className = "mp-top";
  const dot = document.createElement("span");
  dot.className = "chip-dot";
  dot.style.background = String(props.color || "#43d9ff");
  top.appendChild(dot);
  const cat = document.createElement("span");
  cat.textContent = categoryDisplayName(String(props.category || "general"), String(props.category_name || props.category || ""), locale);
  top.appendChild(cat);
  const time = document.createElement("span");
  time.className = "mp-time";
  time.textContent = formatRelative(String(props.published_at || ""), Date.now(), locale);
  top.appendChild(time);

  const title = document.createElement("div");
  title.className = "mp-title";
  title.setAttribute("dir", "auto");
  title.textContent = String(props.title || "");

  const meta = document.createElement("div");
  meta.className = "mp-meta";
  const src = document.createElement("span");
  src.textContent = String(props.source || "");
  meta.appendChild(src);
  const loc = document.createElement("span");
  const count = Number(props.count || 1);
  loc.textContent = `· ${String(props.loc_name || "")}${count > 1 ? ` · ${count}` : ""}`;
  meta.appendChild(loc);
  const cta = document.createElement("span");
  cta.className = "mp-cta";
  cta.textContent = "↗";
  meta.appendChild(cta);

  el.append(top, title, meta);
  return el;
}

function buildClusterPopup(count: number, locale: UiLocale): HTMLDivElement {
  const el = document.createElement("div");
  el.className = "map-popup";
  el.style.pointerEvents = "none";
  el.style.width = "190px";
  const top = document.createElement("div");
  top.className = "mp-top";
  top.textContent = `${count} ${count === 1 ? translate(locale, "common.story") : translate(locale, "common.stories")}`;
  const title = document.createElement("div");
  title.className = "mp-title";
  title.style.marginBottom = "0";
  title.textContent = translate(locale, "map.clusterHint", { count });
  el.append(top, title);
  return el;
}

export default function GlobeCanvas() {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MlMap | null>(null);
  const storyPopupRef = useRef<Popup | null>(null);
  const countryPopupRef = useRef<Popup | null>(null);
  const hoverCountryRef = useRef<string | null>(null);
  const storiesRef = useRef<Story[]>([]);
  const hasMarkersRef = useRef(false);
  const lastInteractRef = useRef(0);
  const [glFailed, setGlFailed] = useState(false);
  const [loading, setLoading] = useState(true);

  // Reactive inputs
  const uiLocale = useAtlas((s) => s.uiLocale);
  const result = useAtlas((s) => s.result);
  const partialStories = useAtlas((s) => s.partialStories);
  const selectedCountry = useAtlas((s) => s.selectedCountry);
  const selectedLocationId = useAtlas((s) => s.selectedLocationId);
  const selectedLocationName = useAtlas((s) => s.selectedLocationName);
  const selectedStory = useAtlas((s) => s.selectedStory);
  const selectedStoryId = useAtlas((s) => s.selectedStoryId);
  const parsedQuery = useAtlas((s) => s.parsedQuery);
  const timelineFilter = useAtlas((s) => s.timelineFilter);
  const graticule = useAtlas((s) => s.graticule);
  const labels = useAtlas((s) => s.labels);
  const projection = useAtlas((s) => s.projection);
  const flyTarget = useAtlas((s) => s.flyTarget);
  const mapReady = useAtlas((s) => s.mapReady);
  const leftOpen = useAtlas((s) => s.leftOpen);
  const rightOpen = useAtlas((s) => s.rightOpen);
  const mobileSheet = useAtlas((s) => s.mobileSheet);
  const setMapReady = useAtlas((s) => s.setMapReady);

  // Stories currently displayed on the map (respecting location + timeline filters).
  const visibleStories = useMemo(() => {
    let list: Story[] = result ? result.stories : partialStories || [];
    if (selectedLocationId) list = list.filter((s) => storyMatchesLocation(s, selectedLocationId, selectedLocationName));
    if (timelineFilter && result?.timeline?.points?.length) {
      const pts = result.timeline.points;
      const pt = pts[Math.min(Math.max(timelineFilter.index, 0), pts.length - 1)];
      if (pt) list = list.filter((s) => storyFallsInBucket(s, pt, timelineFilter.mode === "upto"));
    }
    return list;
  }, [result, partialStories, selectedLocationId, selectedLocationName, timelineFilter]);

  // ── Map initialisation (once) ──────────────────────────────────────────────
  useEffect(() => {
    if (!containerRef.current) return;
    let map: MlMap;
    try {
      map = new maplibregl.Map({
        container: containerRef.current,
        style: buildMapStyle(window.location.origin),
        center: [8, 22],
        zoom: 2.0,
        minZoom: 0.5,
        maxZoom: 12.5,
        attributionControl: false,
        dragRotate: false,
        pitchWithRotate: false,
        touchPitch: false,
        fadeDuration: 0,
        maxPitch: 0,
        renderWorldCopies: false,
        canvasContextAttributes: { antialias: true },
      });
    } catch {
      setGlFailed(true);
      setLoading(false);
      return;
    }
    mapRef.current = map;
    try {
      (window as unknown as { __atlasMap?: MlMap }).__atlasMap = map;
    } catch {
      // ignore
    }

    map.on("error", (e) => {
      // Ignore benign resource errors (e.g. missing optional resources).
      const msg = String((e as { error?: Error })?.error?.message || "");
      if (/webgl|context/i.test(msg)) {
        setGlFailed(true);
        setLoading(false);
      }
    });

    map.on("load", () => {
      try {
        const st = useAtlas.getState();
        map.setProjection({ type: st.projection });
        applyCountryPaint(map, st.selectedCountry, null);

        // Starfield pattern behind the globe.
        map
          .loadImage("/geo/stars-tile.png")
          .then((img) => {
            try {
              if (!map.hasImage("atlas-stars")) map.addImage("atlas-stars", img.data);
              map.setPaintProperty("background", "background-pattern", "atlas-stars");
              map.setPaintProperty("background", "background-opacity", 0.92);
            } catch {
              // pattern is optional
            }
          })
          .catch(() => undefined);

        map.setLayoutProperty("country-labels", "text-field", labelFieldForLocale(st.uiLocale) as never);
      } catch {
        // ignore style races
      }
      setLoading(false);
      setMapReady(true);
      requestAnimationFrame(() => {
        try {
          map.resize();
        } catch {
          // ignore
        }
      });
    });

    const markInteraction = () => {
      lastInteractRef.current = performance.now();
      storyPopupRef.current?.remove();
      storyPopupRef.current = null;
    };
    map.on("dragstart", markInteraction);
    map.on("zoomstart", markInteraction);
    map.on("rotatestart", markInteraction);
    map.on("wheel", () => {
      lastInteractRef.current = performance.now();
    });
    map.on("touchstart", () => {
      lastInteractRef.current = performance.now();
    });

    // ── Story marker hover / click ──
    map.on("mousemove", "stories-point", (e) => {
      const f = e.features?.[0];
      if (!f) return;
      const st = useAtlas.getState();
      map.getCanvas().style.cursor = "pointer";
      countryPopupRef.current?.remove();
      countryPopupRef.current = null;
      const el = buildStoryPopup((f.properties || {}) as Record<string, unknown>, st.uiLocale);
      storyPopupRef.current?.remove();
      const coords = ((f.geometry as unknown as { coordinates?: [number, number] })?.coordinates || [0, 0]) as [number, number];
      storyPopupRef.current = new maplibregl.Popup({
        closeButton: false,
        closeOnClick: false,
        offset: 15,
        maxWidth: "260px",
        className: "atlas-popup",
        focusAfterOpen: false,
      })
        .setLngLat(coords)
        .setDOMContent(el)
        .addTo(map);
    });
    map.on("mouseleave", "stories-point", () => {
      storyPopupRef.current?.remove();
      storyPopupRef.current = null;
      if (!hoverCountryRef.current) map.getCanvas().style.cursor = "";
    });
    map.on("click", "stories-point", (e) => {
      const f = e.features?.[0];
      const id = String(f?.properties?.primary_id || "");
      storyPopupRef.current?.remove();
      storyPopupRef.current = null;
      if (id) void controller.openStory(id);
    });

    // ── Cluster hover / click ──
    map.on("mousemove", "story-clusters", (e) => {
      const f = e.features?.[0];
      if (!f) return;
      const st = useAtlas.getState();
      map.getCanvas().style.cursor = "pointer";
      storyPopupRef.current?.remove();
      const count = Number(f.properties?.point_count || 0);
      const coords = ((f.geometry as unknown as { coordinates?: [number, number] })?.coordinates || [0, 0]) as [number, number];
      storyPopupRef.current = new maplibregl.Popup({
        closeButton: false,
        closeOnClick: false,
        offset: 16,
        className: "atlas-popup",
        focusAfterOpen: false,
      })
        .setLngLat(coords)
        .setDOMContent(buildClusterPopup(count, st.uiLocale))
        .addTo(map);
    });
    map.on("mouseleave", "story-clusters", () => {
      storyPopupRef.current?.remove();
      storyPopupRef.current = null;
      if (!hoverCountryRef.current) map.getCanvas().style.cursor = "";
    });
    map.on("click", "story-clusters", (e: MapMouseEvent & { features?: maplibregl.MapGeoJSONFeature[] }) => {
      const f = e.features?.[0];
      if (!f) return;
      const clusterId = Number(f.properties?.cluster_id);
      const coords = ((f.geometry as unknown as { coordinates?: [number, number] })?.coordinates || [0, 0]) as [number, number];
      const src = map.getSource("stories") as GeoJSONSource;
      src
        .getClusterExpansionZoom(clusterId)
        .then((z) => {
          map.easeTo({ center: coords, zoom: Math.min(z + 0.4, 8), duration: 780, essential: true });
        })
        .catch(() => undefined);
    });

    // ── Country hover / click ──
    map.on("mousemove", "countries-fill", (e) => {
      const f = e.features?.[0];
      if (!f) return;
      const hit = map.queryRenderedFeatures(e.point, { layers: ["stories-point", "story-clusters"] });
      if (hit.length) return;
      const id = String(f.properties?.id || f.id || "");
      if (!id) return;
      const st = useAtlas.getState();
      const name = st.uiLocale === "ar" ? String(f.properties?.name_ar || f.properties?.name || id) : st.uiLocale === "fr" ? String(f.properties?.name_fr || f.properties?.name || id) : String(f.properties?.name || id);
      const count = storiesRef.current.filter((s) => (s.location?.country_code || s.country_code) === id).length;
      if (hoverCountryRef.current !== id) {
        hoverCountryRef.current = id;
        applyCountryPaint(map, useAtlas.getState().selectedCountry, id);
        const el = document.createElement("div");
        el.className = "map-country-popup";
        const nm = document.createElement("div");
        nm.className = "mcp-name";
        nm.textContent = name;
        const hint = document.createElement("span");
        hint.className = "mcp-hint";
        const hintFull = translate(st.uiLocale, count > 0 ? "map.countryHint" : "map.countryNone", { name: "__NAME__", count });
        hint.textContent = hintFull.replace("__NAME__ · ", "").replace("__NAME__ — ", "").replace("__NAME__", "").trim();
        el.append(nm, hint);
        countryPopupRef.current?.remove();
        countryPopupRef.current = new maplibregl.Popup({
          closeButton: false,
          closeOnClick: false,
          offset: 14,
          className: "atlas-country-popup",
          focusAfterOpen: false,
        })
          .setLngLat(e.lngLat)
          .setDOMContent(el)
          .addTo(map);
      } else {
        countryPopupRef.current?.setLngLat(e.lngLat);
      }
      map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", "countries-fill", () => {
      hoverCountryRef.current = null;
      countryPopupRef.current?.remove();
      countryPopupRef.current = null;
      applyCountryPaint(map, useAtlas.getState().selectedCountry, null);
      if (!storyPopupRef.current) map.getCanvas().style.cursor = "";
    });
    map.on("click", "countries-fill", (e) => {
      const hit = map.queryRenderedFeatures(e.point, { layers: ["stories-point", "story-clusters"] });
      if (hit.length) return;
      const f = e.features?.[0];
      const id = String(f?.properties?.id || f?.id || "");
      if (!id) return;
      const st = useAtlas.getState();
      if (st.countries.some((c) => c.code === id)) void controller.selectCountry(id);
    });

    const onZoomBtn = (ev: Event) => {
      const dir = Number((ev as CustomEvent).detail?.dir || 0);
      if (!dir) return;
      lastInteractRef.current = performance.now();
      try {
        const next = Math.min(12.5, Math.max(0.5, map.getZoom() + dir * 0.85));
        map.zoomTo(next, { duration: 320, essential: true });
      } catch {
        // ignore
      }
    };
    window.addEventListener("atlas:map-zoom", onZoomBtn as EventListener);

    return () => {
      window.removeEventListener("atlas:map-zoom", onZoomBtn as EventListener);
      storyPopupRef.current?.remove();
      countryPopupRef.current?.remove();
      storyPopupRef.current = null;
      countryPopupRef.current = null;
      setMapReady(false);
      try {
        map.remove();
      } catch {
        // ignore
      }
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ── Story markers data ─────────────────────────────────────────────────────
  useEffect(() => {
    storiesRef.current = visibleStories;
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const fc = buildStoryFeatures(visibleStories);
    hasMarkersRef.current = fc.features.length > 0;
    try {
      const src = map.getSource("stories") as GeoJSONSource | undefined;
      src?.setData(fc as never);
    } catch {
      // ignore
    }
  }, [visibleStories, mapReady]);

  // ── Selected location highlight ────────────────────────────────────────────
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    interface SelPoint {
      latitude: number;
      longitude: number;
      color: string;
    }
    let point: SelPoint | null = null;
    if (selectedStoryId) {
      const story = selectedStory || locateStory(selectedStoryId, visibleStories);
      if (story?.location) {
        point = { latitude: story.location.latitude, longitude: story.location.longitude, color: categoryColor(story.category) };
      }
    } else if (selectedLocationId) {
      let lat: number | null = null;
      let lon: number | null = null;
      const cl = parsedQuery?.city_location;
      if (cl && cl.id === selectedLocationId) {
        lat = cl.latitude;
        lon = cl.longitude;
      }
      if ((lat === null || lon === null) && result) {
        const fromStory = result.stories.find((s) => s.location?.id === selectedLocationId)?.location;
        if (fromStory) {
          lat = fromStory.latitude;
          lon = fromStory.longitude;
        }
      }
      if ((lat === null || lon === null) && result) {
        const fromStats = result.statistics.top_locations.find((l) => l.location_id === selectedLocationId);
        if (fromStats && typeof fromStats.latitude === "number" && typeof fromStats.longitude === "number") {
          lat = fromStats.latitude;
          lon = fromStats.longitude;
        }
      }
      if (lat !== null && lon !== null) point = { latitude: lat, longitude: lon, color: "#43d9ff" };
    }
    const fc = point
      ? {
          type: "FeatureCollection",
          features: [
            {
              type: "Feature",
              properties: { color: point.color },
              geometry: { type: "Point", coordinates: [point.longitude, point.latitude] },
            },
          ],
        }
      : { type: "FeatureCollection", features: [] };
    try {
      const src = map.getSource("selected-loc") as GeoJSONSource | undefined;
      src?.setData(fc as never);
    } catch {
      // ignore
    }
  }, [selectedStoryId, selectedStory, selectedLocationId, parsedQuery, result, visibleStories, mapReady]);

  // ── Country highlight ──────────────────────────────────────────────────────
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    applyCountryPaint(map, selectedCountry, hoverCountryRef.current);
  }, [selectedCountry, mapReady]);

  // ── Layers: graticule, labels, label language ──────────────────────────────
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    try {
      map.setLayoutProperty("graticule", "visibility", graticule ? "visible" : "none");
      map.setLayoutProperty("country-labels", "visibility", labels ? "visible" : "none");
    } catch {
      // ignore
    }
  }, [graticule, labels, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    try {
      map.setLayoutProperty("country-labels", "text-field", labelFieldForLocale(uiLocale) as never);
    } catch {
      // ignore
    }
  }, [uiLocale, mapReady]);

  // ── Projection ─────────────────────────────────────────────────────────────
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    try {
      map.setProjection({ type: projection });
    } catch {
      // ignore
    }
  }, [projection, mapReady]);

  // ── Camera fly-to ──────────────────────────────────────────────────────────
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !flyTarget) return;
    const st = useAtlas.getState();
    const padding = computePadding(st);
    const reduce = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const instant = Boolean(flyTarget.instant) || reduce;
    const duration = instant ? 0 : 1950;
    const mobile = window.innerWidth < 1024;
    const opts = { padding, duration, essential: true, curve: 1.32 };
    storyPopupRef.current?.remove();
    storyPopupRef.current = null;
    countryPopupRef.current?.remove();
    countryPopupRef.current = null;

    switch (flyTarget.type) {
      case "global": {
        const zoom = st.projection === "mercator" ? (mobile ? 0.9 : 1.35) : computeGlobalZoom(padding);
        map.flyTo({ center: [8, 22], zoom, bearing: 0, pitch: 0, ...opts });
        break;
      }
      case "region": {
        const reg = st.regions.find((r) => r.key === flyTarget.key) || MACRO_REGIONS.find((r) => r.key === flyTarget.key);
        if (!reg) break;
        const zoom = mobile ? Math.max(1.2, reg.zoom - 0.5) : reg.zoom;
        map.flyTo({ center: reg.center, zoom, bearing: 0, pitch: 0, ...opts });
        break;
      }
      case "country": {
        const code = flyTarget.code;
        const country = st.countries.find((c) => c.code === code);
        if (!country) break;
        const center = (country.centroid || country.latlng) as [number, number];
        const centroids: Record<string, [number, number]> = {};
        for (const c of st.countries) centroids[c.code] = c.centroid || c.latlng;
        loadCountryBounds(centroids).then((bounds) => {
          const m = mapRef.current;
          if (!m) return;
          const bb = bounds[code];
          const spanOk = bb && bb[1][0] - bb[0][0] < 170 && bb[1][1] - bb[0][1] < 140;
          if (spanOk) {
            const cam = countryCamera(bb, padding, window.innerWidth, window.innerHeight);
            map.flyTo({ center: cam.center, zoom: mobile ? Math.max(1.9, cam.zoom - 0.25) : cam.zoom, bearing: 0, pitch: 0, ...opts });
          } else {
            const area = country.area || 500000;
            const z = area > 1e7 ? 2.2 : area > 5e6 ? 3.0 : 4.4;
            map.flyTo({ center, zoom: mobile ? z - 0.3 : z, bearing: 0, pitch: 0, ...opts });
          }
        });
        break;
      }
      case "city": {
        const loc = flyTarget.location;
        const base = flyTarget.zoom ?? (loc.precision === "region" ? 5.4 : loc.precision === "country" ? 3.6 : 6.3);
        map.flyTo({ center: [loc.longitude, loc.latitude], zoom: mobile ? Math.max(2.2, base - 0.35) : base, bearing: 0, pitch: 0, ...opts });
        break;
      }
      case "story": {
        const loc = flyTarget.story?.location;
        if (!loc) break;
        const base =
          loc.precision === "venue" || loc.precision === "district"
            ? 8.1
            : loc.precision === "region"
              ? 5.6
              : loc.precision === "country"
                ? 3.8
                : 6.3;
        map.flyTo({ center: [loc.longitude, loc.latitude], zoom: mobile ? Math.max(2.2, base - 0.5) : base, bearing: 0, pitch: 0, ...opts });
        break;
      }
      case "coords": {
        map.flyTo({ center: [flyTarget.longitude, flyTarget.latitude], zoom: flyTarget.zoom, bearing: 0, pitch: 0, ...opts });
        break;
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flyTarget?.nonce, mapReady]);

  // ── Keep the globe centred when panels or the mobile sheet resize ──────────
  const firstPaddingRef = useRef(true);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    if (firstPaddingRef.current) {
      firstPaddingRef.current = false;
      return;
    }
    const st = useAtlas.getState();
    try {
      map.easeTo({ padding: computePadding(st), duration: 480, essential: true });
    } catch {
      // ignore
    }
  }, [leftOpen, rightOpen, mobileSheet, mapReady]);

  // ── Resize observer ────────────────────────────────────────────────────────
  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => {
      try {
        mapRef.current?.resize();
      } catch {
        // ignore
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // ── Pulse animation + slow auto-rotation ───────────────────────────────────
  useEffect(() => {
    let raf = 0;
    let lastPulse = 0;
    let lastFrame = performance.now();
    const reduceMotion = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const frame = (t: number) => {
      raf = requestAnimationFrame(frame);
      const map = mapRef.current;
      if (!map) return;
      const dt = Math.min(120, Math.max(0, t - lastFrame));
      lastFrame = t;

      if (t - lastPulse > 90) {
        lastPulse = t;
        try {
          if (map.getLayer("stories-pulse")) {
            const p = reduceMotion ? 0.32 : (t % 2400) / 2400;
            map.setPaintProperty("stories-pulse", "circle-radius", [
              "interpolate",
              ["linear"],
              ["zoom"],
              1,
              6 + 9 * p,
              4,
              9 + 13 * p,
              8,
              12 + 17 * p,
            ]);
            map.setPaintProperty("stories-pulse", "circle-opacity", 0.26 * (1 - p));
            map.setPaintProperty("selected-pulse", "circle-radius", 12 + 18 * p);
            map.setPaintProperty("selected-pulse", "circle-stroke-opacity", 0.85 * (1 - p));
          }
        } catch {
          // style busy
        }
      }

      const st = useAtlas.getState();
      if (
        st.autoRotate &&
        !reduceMotion &&
        st.projection === "globe" &&
        !st.selectedStoryId &&
        !st.timelinePlaying &&
        !storyPopupRef.current &&
        map.isStyleLoaded() &&
        t > lastInteractRef.current + 3500
      ) {
        try {
          const c = map.getCenter();
          const lng = (((c.lng + 0.00055 * dt + 180) % 360) + 360) % 360 - 180;
          map.setCenter([lng, c.lat]);
        } catch {
          // ignore
        }
      }
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, []);

  if (glFailed) {
    return (
      <div className="map-layer" data-testid="globe-fallback">
        <div className="map-fallback">
          <p>{translate(uiLocale, "map.glError")}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="map-layer" data-testid="globe-canvas">
      <div ref={containerRef} style={{ position: "absolute", inset: 0 }} />
      {loading && (
        <div
          className="map-fallback"
          style={{ background: "radial-gradient(ellipse at 50% 48%, #0a1c30 0%, #04070d 62%, #04070d 100%)", pointerEvents: "none" }}
        >
          <span className="spinner" aria-hidden="true" />
          <span>{translate(uiLocale, "map.loading")}</span>
        </div>
      )}
    </div>
  );
}
