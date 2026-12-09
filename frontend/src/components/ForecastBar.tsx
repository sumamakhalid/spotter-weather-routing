import { useEffect } from "react";
import { formatTimeTz } from "../lib/format";

interface Props {
  times: string[] | null;
  hour: number;
  onHour: (h: number) => void;
  playing: boolean;
  onPlaying: (p: boolean) => void;
  showHeat: boolean;
  onShowHeat: (v: boolean) => void;
  loading: boolean;
  error: string | null;
}

export default function ForecastBar(p: Props) {
  const { playing, hour, times, onHour } = p;
  const max = (times?.length ?? 49) - 1;

  // Advance one hour per tick while playing; loops back to 0 at the end.
  useEffect(() => {
    if (!playing || !times) return;
    const id = setTimeout(() => onHour(hour >= max ? 0 : hour + 1), 450);
    return () => clearTimeout(id);
  }, [playing, hour, times, max, onHour]);

  const disabled = !p.times || p.loading;
  return (
    <div className="forecast-bar">
      <div className="fb-top">
        <strong>Weather heatmap</strong>
        <span className="fb-time">
          {p.loading
            ? "Loading forecast…"
            : p.error
              ? p.error
              : p.times
                ? `+${p.hour} h · ${formatTimeTz(p.times[p.hour])}`
                : "Plan a trip to load the corridor forecast"}
        </span>
        <label className="toggle">
          <input type="checkbox" checked={p.showHeat} onChange={(e) => p.onShowHeat(e.target.checked)} /> Show
        </label>
      </div>
      <div className="fb-controls">
        <button
          className="play"
          disabled={disabled}
          onClick={() => p.onPlaying(!p.playing)}
          aria-label={p.playing ? "Pause" : "Play"}
        >
          {p.playing ? "❚❚" : "▶"}
        </button>
        <input
          type="range"
          min={0}
          max={max}
          step={1}
          value={p.hour}
          disabled={disabled}
          onChange={(e) => {
            p.onPlaying(false);
            p.onHour(Number(e.target.value));
          }}
        />
        <span className="fb-scale">0–{max} h from departure</span>
      </div>
    </div>
  );
}
