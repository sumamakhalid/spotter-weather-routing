import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import type { Feature, FeatureCollection } from "geojson";
import type { Checkpoint, HeatmapResponse, LngLat, PlanResponse } from "../types";
import { LEVELS, describeWeather, levelColorExpr } from "../lib/risk";
import { formatDuration, formatMiles, formatTimeTz } from "../lib/format";
import { bounds, labelPoint } from "../lib/geo";

export type Theme = "light" | "dark";

const STYLES: Record<Theme, string> = {
  light: import.meta.env.VITE_MAP_STYLE || "https://tiles.openfreemap.org/styles/positron",
  dark: import.meta.env.VITE_MAP_STYLE_DARK || "https://tiles.openfreemap.org/styles/dark",
};

/** Overlay colours that need to contrast with the basemap. */
const OVERLAY = {
  light: { casing: "#0f172a", alt: "#64748b", text: "#0f172a", halo: "#ffffff", stroke: "#ffffff" },
  dark: { casing: "#f8fafc", alt: "#94a3b8", text: "#f8fafc", halo: "#0f172a", stroke: "#0f172a" },
};
const EMPTY: FeatureCollection = { type: "FeatureCollection", features: [] };

interface Props {
  plan: PlanResponse | null;
  selectedId: string | null;
  onSelect: (id: string) => void;
  heat: HeatmapResponse | null;
  heatSpacingMi: number;
  hour: number;
  showHeat: boolean;
  truck: LngLat | null;
  focus: Checkpoint | null;
  theme: Theme;
}

const line = (coords: LngLat[], properties: Record<string, unknown>): Feature => ({
  type: "Feature",
  properties,
  geometry: { type: "LineString", coordinates: coords },
});

function popupHtml(cp: Checkpoint, routeId: string): string {
  const w = cp.weather;
  const reasons = cp.risk.reasons.length ? `<ul>${cp.risk.reasons.map((r) => `<li>${r}</li>`).join("")}</ul>` : "";
  return `
    <div class="popup">
      <div class="popup-head">
        <span class="pill lvl-${cp.risk.level}">${cp.risk.level_name}</span>
        <span>Route ${routeId} · mile ${Math.round(cp.mile)}</span>
      </div>
      <div class="popup-eta">ETA ${formatTimeTz(cp.eta)}</div>
      <table>
        <tr><td>Wind</td><td>${w.wind_mph.toFixed(0)} mph${w.gust_mph != null ? ` (gusts ${w.gust_mph.toFixed(0)})` : ""}</td></tr>
        <tr><td>Rain</td><td>${w.rain_in_hr.toFixed(2)} in/hr</td></tr>
        <tr><td>Snow</td><td>${w.snow_in_hr.toFixed(2)} in/hr</td></tr>
        <tr><td>Sky</td><td>${describeWeather(w.weather_code)}${w.temp_f != null ? `, ${w.temp_f}°F` : ""}</td></tr>
      </table>
      ${reasons}
    </div>`;
}

/**
 * Weight for one forecast hour. Low still gets a little weight so the corridor
 * reads as a faint green band; each level above it adds clearly more.
 */
const heatWeight = (hour: number): maplibregl.ExpressionSpecification => [
  "interpolate", ["linear"], ["get", `h${hour}`], 0, 0.15, 1, 0.4, 2, 0.6, 3, 0.8, 4, 1,
];

/** Radius that grows with zoom so heat blobs keep overlapping at any scale. */
function heatRadius(spacingMi: number, lat: number): maplibregl.ExpressionSpecification {
  const pxPerMiAtZ3 = (2048 / (40075 * Math.cos((lat * Math.PI) / 180))) * 1.609;
  const r3 = Math.max(3, spacingMi * 2.6 * pxPerMiAtZ3);
  return ["interpolate", ["exponential", 2], ["zoom"], 3, r3, 9, r3 * 64];
}

/** Sources and layers drawn over the basemap. Re-run after every style change. */
function addOverlay(map: MLMap, theme: Theme) {
  const c = OVERLAY[theme];
  const firstSymbol = map.getStyle().layers?.find((l) => l.type === "symbol")?.id;

  map.addSource("heat", { type: "geojson", data: EMPTY });
  map.addLayer(
    {
      id: "heat",
      type: "heatmap",
      source: "heat",
      paint: {
        "heatmap-weight": heatWeight(0),
        "heatmap-intensity": 0.8,
        "heatmap-radius": 12,
        "heatmap-opacity": 0.85,
        "heatmap-color": [
          "interpolate",
          ["linear"],
          ["heatmap-density"],
          0, "rgba(22,163,74,0)",
          0.05, "rgba(22,163,74,0.12)",
          0.25, "rgba(22,163,74,0.3)",
          0.42, "rgba(202,138,4,0.5)",
          0.6, "rgba(234,88,12,0.6)",
          0.8, "rgba(220,38,38,0.68)",
          1, "rgba(126,34,206,0.78)",
        ],
      },
    },
    firstSymbol,
  );

  const level = levelColorExpr as maplibregl.ExpressionSpecification;
  const isSelected: maplibregl.ExpressionSpecification = ["==", ["get", "selected"], true];
  const notSelected: maplibregl.ExpressionSpecification = ["==", ["get", "selected"], false];

  // Every route is drawn coloured by risk: other options thin, dashed and faded;
  // the selected one bold on a casing.
  map.addSource("routes", { type: "geojson", data: EMPTY });
  map.addSource("stretches", { type: "geojson", data: EMPTY });
  map.addLayer({
    id: "stretches-alt",
    type: "line",
    source: "stretches",
    filter: notSelected,
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": level, "line-width": 3.5, "line-opacity": 0.6, "line-dasharray": [2, 1.4] },
  });
  map.addLayer({
    id: "routes-casing",
    type: "line",
    source: "routes",
    filter: isSelected,
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": c.casing, "line-width": 9, "line-opacity": 0.85 },
  });
  map.addLayer({
    id: "stretches",
    type: "line",
    source: "stretches",
    filter: isSelected,
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": level, "line-width": 5.5 },
  });
  map.addLayer({
    id: "routes-hit",
    type: "line",
    source: "routes",
    paint: { "line-color": "#000", "line-width": 18, "line-opacity": 0 },
  });

  map.addSource("checkpoints", { type: "geojson", data: EMPTY });
  map.addLayer({
    id: "checkpoints-alt",
    type: "circle",
    source: "checkpoints",
    filter: notSelected,
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 3, 2.5, 8, 5],
      "circle-color": level,
      "circle-opacity": 0.7,
      "circle-stroke-color": c.stroke,
      "circle-stroke-width": 1,
      "circle-stroke-opacity": 0.7,
    },
  });
  map.addLayer({
    id: "checkpoints",
    type: "circle",
    source: "checkpoints",
    filter: isSelected,
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 3, 3.5, 8, 7],
      "circle-color": level,
      "circle-stroke-color": c.stroke,
      "circle-stroke-width": 1.5,
    },
  });

  // Route summary labels: letter, time, distance and risk miles, on the route itself.
  map.addSource("route-labels", { type: "geojson", data: EMPTY });
  map.addLayer({
    id: "route-labels",
    type: "symbol",
    source: "route-labels",
    layout: {
      "text-field": [
        "format",
        ["get", "title"], { "text-font": ["literal", ["Noto Sans Bold"]], "font-scale": 1.05 },
        "\n", { "text-font": ["literal", ["Noto Sans Regular"]] },
        ["get", "body"], { "text-font": ["literal", ["Noto Sans Regular"]], "font-scale": 0.9 },
      ],
      "text-size": 12,
      "text-line-height": 1.25,
      "text-max-width": 24,
      "text-allow-overlap": true,
      "text-ignore-placement": true,
      "symbol-sort-key": ["case", isSelected, 1, 0],
      "text-anchor": "center",
    },
    paint: {
      "text-color": c.text,
      "text-halo-color": c.halo,
      "text-halo-width": 2.5,
      "text-opacity": ["case", isSelected, 1, 0.85],
    },
  });
}

export default function MapView({ plan, selectedId, onSelect, heat, heatSpacingMi, hour, showHeat, truck, focus, theme }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const popupRef = useRef<maplibregl.Popup | null>(null);
  const truckRef = useRef<maplibregl.Marker | null>(null);
  const endsRef = useRef<maplibregl.Marker[]>([]);
  const selectRef = useRef(onSelect);
  const themeRef = useRef(theme);
  const fittedPlan = useRef<PlanResponse | null>(null);
  const focusedRef = useRef<Checkpoint | null>(null);
  // Increments each time the style (re)loads, so data effects re-apply their data.
  const [ready, setReady] = useState(0);
  selectRef.current = onSelect;

  const selected = useMemo(() => plan?.routes.find((r) => r.id === selectedId) ?? null, [plan, selectedId]);

  // --- Create the map once -------------------------------------------------
  useEffect(() => {
    const map = new maplibregl.Map({
      container: container.current!,
      style: STYLES[themeRef.current],
      center: [-96, 38.5],
      zoom: 3.6,
      attributionControl: { compact: true },
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

    map.on("style.load", () => {
      addOverlay(map, themeRef.current);
      setReady((n) => n + 1);
    });
    map.on("click", "routes-hit", (e) => {
      // A click on a checkpoint opens its popup instead of switching routes.
      if (map.queryRenderedFeatures(e.point, { layers: ["checkpoints", "checkpoints-alt"] }).length) return;
      const id = e.features?.[0]?.properties?.id;
      if (id) selectRef.current(String(id));
    });
    for (const layer of ["checkpoints", "checkpoints-alt"]) {
      map.on("click", layer, (e) => {
        const props = e.features?.[0]?.properties;
        if (!props) return;
        const cp = JSON.parse(props.cp as string) as Checkpoint;
        openPopup(map, cp, String(props.route));
      });
    }
    for (const layer of ["checkpoints", "checkpoints-alt", "routes-hit"]) {
      map.on("mouseenter", layer, () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", layer, () => (map.getCanvas().style.cursor = ""));
    }

    return () => {
      map.remove();
      mapRef.current = null;
      setReady(0);
    };
  }, []);

  // --- Theme: swap the basemap; the style.load handler re-adds our layers ---
  useEffect(() => {
    if (themeRef.current === theme) return;
    themeRef.current = theme;
    popupRef.current?.remove();
    mapRef.current?.setStyle(STYLES[theme], { diff: false });
  }, [theme]);

  function openPopup(map: MLMap, cp: Checkpoint, routeId: string) {
    popupRef.current?.remove();
    popupRef.current = new maplibregl.Popup({ maxWidth: "280px", offset: 10 })
      .setLngLat([cp.lng, cp.lat])
      .setHTML(popupHtml(cp, routeId))
      .addTo(map);
  }

  // --- Routes: all options, plus the selected one coloured by risk -----------
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const routes = plan?.routes ?? [];
    (map.getSource("routes") as GeoJSONSource).setData({
      type: "FeatureCollection",
      // Selected route last so it draws on top.
      features: [...routes]
        .sort((a, b) => Number(a.id === selectedId) - Number(b.id === selectedId))
        .map((r) => line(r.geometry, { id: r.id, selected: r.id === selectedId })),
    });
    const recommended = plan?.recommendation.route_id;
    (map.getSource("route-labels") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: routes.map((r) => {
        const m = r.risk.miles_by_level;
        const risk =
          m["No Travel"] > 0
            ? `${Math.round(m["No Travel"])} mi No Travel`
            : `${Math.round(m.Severe)} mi Severe · ${Math.round(m.High)} mi High`;
        return {
          type: "Feature",
          properties: {
            selected: r.id === selectedId,
            title: `Route ${r.id}${r.id === recommended ? " ★ Recommended" : ""}`,
            body: `${formatDuration(r.duration_s)} · ${formatMiles(r.distance_mi)}\n${risk}`,
          },
          geometry: { type: "Point", coordinates: labelPoint(r, routes) },
        };
      }),
    });
    (map.getSource("stretches") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: routes.flatMap((r) =>
        r.checkpoints
          .filter((cp) => cp.geometry.length > 1)
          .map((cp) => line(cp.geometry, { level: cp.risk.level, selected: r.id === selectedId })),
      ),
    });
    (map.getSource("checkpoints") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: routes.flatMap((r) =>
        r.checkpoints.map((cp) => ({
          type: "Feature" as const,
          properties: { level: cp.risk.level, route: r.id, selected: r.id === selectedId, cp: JSON.stringify(cp) },
          geometry: { type: "Point" as const, coordinates: [cp.lng, cp.lat] },
        })),
      ),
    });
    popupRef.current?.remove();
  }, [ready, plan, selectedId, selected]);

  // --- Origin/destination markers and framing on a new plan -----------------
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    endsRef.current.forEach((m) => m.remove());
    endsRef.current = [];
    if (!plan) return;
    const mk = (cls: string, at: LngLat) => {
      const el = document.createElement("div");
      el.className = `end-marker ${cls}`;
      return new maplibregl.Marker({ element: el }).setLngLat(at).addTo(map);
    };
    endsRef.current = [mk("origin", plan.request.origin), mk("dest", plan.request.destination)];
    // Frame each new plan once (not again when only the theme changes).
    if (fittedPlan.current === plan) return;
    fittedPlan.current = plan;
    const [sw, ne] = bounds(plan.routes.map((r) => r.geometry));
    map.fitBounds([sw, ne], { padding: { top: 60, bottom: 140, left: 60, right: 60 }, duration: 900 });
  }, [ready, plan]);

  // --- Heatmap data: one feature per point, one property per forecast hour ---
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const features: Feature[] = (heat?.points ?? []).map((p, i) => {
      const props: Record<string, number> = {};
      heat!.scores[i].forEach((s, h) => (props[`h${h}`] = s));
      return { type: "Feature", properties: props, geometry: { type: "Point", coordinates: p } };
    });
    (map.getSource("heat") as GeoJSONSource).setData({ type: "FeatureCollection", features });
    if (heat?.points.length) {
      const lat = heat.points.reduce((s, p) => s + p[1], 0) / heat.points.length;
      map.setPaintProperty("heat", "heatmap-radius", heatRadius(heatSpacingMi, lat));
    }
  }, [ready, heat, heatSpacingMi]);

  // --- Slider: only the weight expression changes, so scrubbing is cheap ----
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.setPaintProperty("heat", "heatmap-weight", heatWeight(hour));
  }, [ready, hour]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.setLayoutProperty("heat", "visibility", showHeat ? "visible" : "none");
  }, [ready, showHeat]);

  // --- Truck marker -------------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    if (!truck) {
      truckRef.current?.remove();
      truckRef.current = null;
      return;
    }
    if (!truckRef.current) {
      const el = document.createElement("div");
      el.className = "truck-marker";
      el.title = "Truck position at the selected forecast hour";
      truckRef.current = new maplibregl.Marker({ element: el }).setLngLat(truck).addTo(map);
    } else {
      truckRef.current.setLngLat(truck);
    }
  }, [ready, truck]);

  // --- Focus a checkpoint chosen in the sidebar ---------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !focus || !selected || focusedRef.current === focus) return;
    focusedRef.current = focus;
    map.easeTo({ center: [focus.lng, focus.lat], zoom: Math.max(map.getZoom(), 7), duration: 600 });
    openPopup(map, focus, selected.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, focus]);

  return (
    <div className="map-wrap">
      <div ref={container} className="map" />
      <div className="legend">
        {LEVELS.map((name, i) => (
          <span key={name}>
            <i className={`dot lvl-${i}`} />
            {name}
          </span>
        ))}
      </div>
    </div>
  );
}
