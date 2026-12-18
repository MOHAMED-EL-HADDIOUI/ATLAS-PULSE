"use client";

import { Grid3x3, LocateFixed, Maximize2, Minimize2, Minus, Orbit, Plus, RotateCcw, Type } from "lucide-react";
import { cx } from "@/lib/format";
import { translate } from "@/lib/i18n";
import { controller } from "@/store/controller";
import { useAtlas } from "@/store/useAtlas";

function zoomBy(dir: 1 | -1) {
  window.dispatchEvent(new CustomEvent("atlas:map-zoom", { detail: { dir } }));
}

export default function MapControls() {
  const locale = useAtlas((s) => s.uiLocale);
  const autoRotate = useAtlas((s) => s.autoRotate);
  const graticule = useAtlas((s) => s.graticule);
  const labels = useAtlas((s) => s.labels);
  const projection = useAtlas((s) => s.projection);
  const leftOpen = useAtlas((s) => s.leftOpen);
  const rightOpen = useAtlas((s) => s.rightOpen);
  const setPanels = useAtlas((s) => s.setPanels);
  const t = (key: string) => translate(locale, key);
  const panelsOpen = leftOpen || rightOpen;

  return (
    <div className="map-controls" role="toolbar" aria-label="Map controls">
      <div className="map-ctrl-group">
        <button type="button" className="map-ctrl" data-tip={t("map.zoomIn")} aria-label={t("map.zoomIn")} onClick={() => zoomBy(1)} data-testid="zoom-in">
          <Plus size={16} />
        </button>
        <button type="button" className="map-ctrl" data-tip={t("map.zoomOut")} aria-label={t("map.zoomOut")} onClick={() => zoomBy(-1)} data-testid="zoom-out">
          <Minus size={16} />
        </button>
        <button type="button" className="map-ctrl" data-tip={t("map.reset")} aria-label={t("map.reset")} onClick={() => controller.resetView()} data-testid="reset-view">
          <LocateFixed size={15} />
        </button>
      </div>

      <div className="map-ctrl-group">
        <button
          type="button"
          className={cx("map-ctrl", autoRotate && "active")}
          data-tip={t("map.rotate")}
          aria-label={t("map.rotate")}
          aria-pressed={autoRotate}
          onClick={() => controller.toggleAutoRotate()}
        >
          <Orbit size={15} />
        </button>
        <button
          type="button"
          className={cx("map-ctrl", projection === "globe" && "active")}
          data-tip={t("map.projection")}
          aria-label={t("map.projection")}
          aria-pressed={projection === "globe"}
          onClick={() => controller.toggleProjection()}
        >
          <RotateCcw size={14} style={projection === "globe" ? undefined : { transform: "rotate(90deg)" }} />
        </button>
        <button
          type="button"
          className={cx("map-ctrl", graticule && "active")}
          data-tip={t("map.graticule")}
          aria-label={t("map.graticule")}
          aria-pressed={graticule}
          onClick={() => controller.toggleGraticule()}
        >
          <Grid3x3 size={15} />
        </button>
        <button
          type="button"
          className={cx("map-ctrl", labels && "active")}
          data-tip={t("map.labels")}
          aria-label={t("map.labels")}
          aria-pressed={labels}
          onClick={() => controller.toggleLabels()}
        >
          <Type size={15} />
        </button>
      </div>

      <div className="map-ctrl-group">
        <button
          type="button"
          className="map-ctrl"
          data-tip={panelsOpen ? t("nav.focus") : t("nav.restorePanels")}
          aria-label={panelsOpen ? t("nav.focus") : t("nav.restorePanels")}
          onClick={() => setPanels(!panelsOpen, !panelsOpen)}
          data-testid="focus-map"
        >
          {panelsOpen ? <Maximize2 size={14} /> : <Minimize2 size={14} />}
        </button>
      </div>
    </div>
  );
}
