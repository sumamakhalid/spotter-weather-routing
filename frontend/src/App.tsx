import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, fetchHeatmap, planTrip } from "./api";
import type { Checkpoint, HeatmapResponse, PlanResponse, TripForm } from "./types";
import { localTzName, nextHourLocal } from "./lib/format";
import { cumulative, truckPosition } from "./lib/geo";
import { useTheme } from "./lib/theme";
import TripFormPanel from "./components/TripFormPanel";
import RouteCards from "./components/RouteCards";
import CheckpointList from "./components/CheckpointList";
import ForecastBar from "./components/ForecastBar";
import MapView from "./components/MapView";

export default function App() {
  const [theme, toggleTheme] = useTheme();
  const [form, setForm] = useState<TripForm>({
    origin: null,
    destination: null,
    departureLocal: nextHourLocal(),
    loadLb: 35000,
    intervalMi: 25,
  });
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [planning, setPlanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [focus, setFocus] = useState<Checkpoint | null>(null);

  const [heat, setHeat] = useState<HeatmapResponse | null>(null);
  const [heatLoading, setHeatLoading] = useState(false);
  const [heatError, setHeatError] = useState<string | null>(null);
  const [hour, setHour] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [showHeat, setShowHeat] = useState(true);

  const submit = async () => {
    if (!form.origin || !form.destination) return;
    setPlanning(true);
    setError(null);
    setPlaying(false);
    try {
      const result = await planTrip({
        origin: form.origin,
        destination: form.destination,
        departure: new Date(form.departureLocal).toISOString(),
        load_lb: form.loadLb,
        interval_mi: form.intervalMi,
      });
      setPlan(result);
      setSelectedId(result.recommendation.route_id);
      setFocus(null);
      setHour(0);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong.");
    } finally {
      setPlanning(false);
    }
  };

  // The heatmap loads after the routes so the map is useful sooner.
  useEffect(() => {
    if (!plan) return;
    let cancelled = false;
    setHeat(null);
    setHeatError(null);
    setHeatLoading(true);
    fetchHeatmap(plan.corridor.points, plan.request.departure, plan.request.load_lb)
      .then((h) => !cancelled && setHeat(h))
      .catch((e) => !cancelled && setHeatError(e instanceof ApiError ? e.message : "Heatmap failed to load."))
      .finally(() => !cancelled && setHeatLoading(false));
    return () => {
      cancelled = true;
    };
  }, [plan]);

  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null;
  const selectedCum = useMemo(() => (selected ? cumulative(selected.geometry) : null), [selected]);

  // Where the truck on the selected route would be at the slider's hour.
  const truck = useMemo(() => {
    if (!plan || !selected || !selectedCum || !heat) return null;
    const t = new Date(heat.times[hour]).getTime();
    const elapsed = (t - new Date(plan.request.departure).getTime()) / 1000;
    return truckPosition(selected, selectedCum, elapsed);
  }, [plan, selected, selectedCum, heat, hour]);

  const select = useCallback((id: string) => {
    setSelectedId(id);
    setFocus(null);
  }, []);

  return (
    <div className="app">
      <aside className="sidebar">
        <header>
          <div>
            <h1>Weather-Aware Truck Routing</h1>
            <p>Pick the safest of three routes using forecast weather at each checkpoint's arrival time.</p>
          </div>
          <button
            className="theme-toggle"
            onClick={toggleTheme}
            title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          >
            {theme === "dark" ? "☀" : "☾"}
          </button>
        </header>
        <TripFormPanel form={form} onChange={setForm} onSubmit={submit} loading={planning} />
        {error && <div className="error">{error}</div>}
        {plan && <RouteCards plan={plan} selectedId={selectedId} onSelect={select} />}
        {selected && <CheckpointList route={selected} onFocus={setFocus} />}
        <footer>
          Times in {localTzName} · Weather by Open-Meteo · Map © OpenStreetMap contributors
        </footer>
      </aside>
      <main>
        <MapView
          plan={plan}
          selectedId={selectedId}
          onSelect={select}
          heat={heat}
          heatSpacingMi={plan?.corridor.spacing_mi ?? 20}
          hour={hour}
          showHeat={showHeat}
          truck={truck}
          focus={focus}
          theme={theme}
        />
        <ForecastBar
          times={heat?.times ?? null}
          hour={hour}
          onHour={setHour}
          playing={playing}
          onPlaying={setPlaying}
          showHeat={showHeat}
          onShowHeat={setShowHeat}
          loading={heatLoading}
          error={heatError}
        />
      </main>
    </div>
  );
}
