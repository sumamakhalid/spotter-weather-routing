import type { FormEvent } from "react";
import type { Place, TripForm } from "../types";
import PlaceInput from "./PlaceInput";

const SAMPLES: Array<{ name: string; origin: Place; destination: Place }> = [
  {
    name: "Denver → Chicago",
    origin: { label: "Denver, Colorado, United States", lng: -104.9903, lat: 39.7392 },
    destination: { label: "Chicago, Illinois, United States", lng: -87.6298, lat: 41.8781 },
  },
  {
    name: "Dallas → Atlanta",
    origin: { label: "Dallas, Texas, United States", lng: -96.797, lat: 32.7767 },
    destination: { label: "Atlanta, Georgia, United States", lng: -84.388, lat: 33.749 },
  },
  {
    name: "Salt Lake City → Seattle",
    origin: { label: "Salt Lake City, Utah, United States", lng: -111.891, lat: 40.7608 },
    destination: { label: "Seattle, Washington, United States", lng: -122.3321, lat: 47.6062 },
  },
];

interface Props {
  form: TripForm;
  onChange: (f: TripForm) => void;
  onSubmit: () => void;
  loading: boolean;
}

export default function TripFormPanel({ form, onChange, onSubmit, loading }: Props) {
  const set = <K extends keyof TripForm>(k: K, v: TripForm[K]) => onChange({ ...form, [k]: v });
  const canSubmit = !!form.origin && !!form.destination && !!form.departureLocal && !loading;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (canSubmit) onSubmit();
  };

  return (
    <form className="trip-form" onSubmit={submit}>
      <PlaceInput label="Origin" value={form.origin} onChange={(p) => set("origin", p)} placeholder="City or address" />
      <button
        type="button"
        className="swap"
        title="Swap origin and destination"
        onClick={() => onChange({ ...form, origin: form.destination, destination: form.origin })}
      >
        ⇅
      </button>
      <PlaceInput
        label="Destination"
        value={form.destination}
        onChange={(p) => set("destination", p)}
        placeholder="City or address"
      />

      <div className="row">
        <label className="field">
          <span>Departure</span>
          <input
            type="datetime-local"
            value={form.departureLocal}
            onChange={(e) => set("departureLocal", e.target.value)}
          />
        </label>
        <label className="field">
          <span>Load weight (lb)</span>
          <input
            type="number"
            min={0}
            max={120000}
            step={1000}
            value={form.loadLb}
            onChange={(e) => set("loadLb", Math.max(0, Number(e.target.value)))}
          />
        </label>
      </div>

      <div className="field">
        <span>Weather checkpoint every</span>
        <div className="segmented">
          {([10, 25, 50] as const).map((n) => (
            <button
              type="button"
              key={n}
              className={form.intervalMi === n ? "on" : ""}
              onClick={() => set("intervalMi", n)}
            >
              {n} mi
            </button>
          ))}
        </div>
      </div>

      <button className="primary" type="submit" disabled={!canSubmit}>
        {loading ? (
          <>
            <i className="spinner" /> Planning…
          </>
        ) : (
          "Find safest route"
        )}
      </button>

      <div className="samples">
        Try:
        {SAMPLES.map((s) => (
          <button
            type="button"
            key={s.name}
            onClick={() => onChange({ ...form, origin: s.origin, destination: s.destination })}
          >
            {s.name}
          </button>
        ))}
      </div>
    </form>
  );
}
