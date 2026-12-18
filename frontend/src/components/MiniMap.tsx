"use client";

import { useEffect, useRef, useState } from "react";
import type { Map as MlMap, GeoJSONSource } from "maplibre-gl";

const ZOOM_BY_PRECISION: Record<string, number> = {
  venue: 11.5,
  district: 10.5,
  city: 8.2,
  region: 5.2,
  country: 3.1,
};

function pinData(lat: number, lon: number) {
  return {
    type: "FeatureCollection" as const,
    features: [
      {
        type: "Feature" as const,
        properties: {},
        geometry: { type: "Point" as const, coordinates: [lon, lat] },
      },
    ],
  };
}

export default function MiniMap({
  latitude,
  longitude,
  precision,
  color = "#43D9FF",
  label,
}: {
  latitude: number;
  longitude: number;
  precision?: string | null;
  color?: string;
  label?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MlMap | null>(null);
  const [failed, setFailed] = useState(false);
  const zoom = ZOOM_BY_PRECISION[precision || "city"] ?? 8.2;
  const colorRef = useRef(color);
  colorRef.current = color;

  useEffect(() => {
    let cancelled = false;
    let map: MlMap | null = null;
    (async () => {
      if (!containerRef.current) return;
      try {
        const maplibregl = (await import("maplibre-gl")).default;
        if (cancelled || !containerRef.current) return;
        map = new maplibregl.Map({
          container: containerRef.current,
          center: [longitude, latitude],
          zoom,
          attributionControl: false,
          dragRotate: false,
          pitchWithRotate: false,
          touchPitch: false,
          maxZoom: 13,
          minZoom: 1,
          fadeDuration: 0,
          style: {
            version: 8,
            sources: {
              countries: { type: "geojson", data: "/geo/world-countries.geo.json" },
              pin: { type: "geojson", data: pinData(latitude, longitude) },
            },
            layers: [
              { id: "bg", type: "background", paint: { "background-color": "#040810" } },
              {
                id: "land",
                type: "fill",
                source: "countries",
                paint: { "fill-color": "#102238", "fill-opacity": 0.95 },
              },
              {
                id: "borders",
                type: "line",
                source: "countries",
                paint: { "line-color": "rgba(120,165,210,0.42)", "line-width": 0.6 },
              },
              {
                id: "pin-glow",
                type: "circle",
                source: "pin",
                paint: { "circle-radius": 20, "circle-color": colorRef.current, "circle-opacity": 0.16 },
              },
              {
                id: "pin-ring",
                type: "circle",
                source: "pin",
                paint: {
                  "circle-radius": 11,
                  "circle-color": "rgba(0,0,0,0)",
                  "circle-stroke-color": colorRef.current,
                  "circle-stroke-width": 1.4,
                  "circle-stroke-opacity": 0.8,
                },
              },
              {
                id: "pin-core",
                type: "circle",
                source: "pin",
                paint: {
                  "circle-radius": 4.5,
                  "circle-color": colorRef.current,
                  "circle-stroke-color": "#041018",
                  "circle-stroke-width": 1.4,
                },
              },
            ],
          },
        });
        mapRef.current = map;
        map.on("load", () => {
          try {
            map?.setProjection({ type: "mercator" });
          } catch {
            // older engine – mercator is the default
          }
        });
        map.on("error", () => {
          // tile/glyph errors are non-fatal for the mini map
        });
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
      try {
        map?.remove();
      } catch {
        // ignore
      }
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Update pin + camera when the story location changes.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    let raf = 0;
    const apply = () => {
      const src = map.getSource("pin") as GeoJSONSource | undefined;
      if (src) src.setData(pinData(latitude, longitude));
      try {
        map.setPaintProperty("pin-glow", "circle-color", color);
        map.setPaintProperty("pin-ring", "circle-stroke-color", color);
        map.setPaintProperty("pin-core", "circle-color", color);
      } catch {
        // style not ready yet
      }
      map.easeTo({ center: [longitude, latitude], zoom, duration: 0 });
    };
    if (map.loaded()) apply();
    else {
      map.once("load", apply);
    }
    return () => cancelAnimationFrame(raf);
  }, [latitude, longitude, zoom, color]);

  // Keep the canvas sized to its container.
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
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

  if (failed) {
    return (
      <div
        className="mini-map-wrap"
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          background: "radial-gradient(circle at 50% 50%, #0d2238, #04070d 70%)",
        }}
        aria-label={label}
      >
        <span className="mono" style={{ fontSize: 10, color: "var(--cyan)" }}>
          {latitude.toFixed(3)}°, {longitude.toFixed(3)}°
        </span>
      </div>
    );
  }

  return <div ref={containerRef} className="mini-map-wrap" aria-label={label} />;
}
