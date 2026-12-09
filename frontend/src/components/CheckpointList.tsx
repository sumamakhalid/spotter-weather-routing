import type { Checkpoint, RouteOption } from "../types";
import { formatTime } from "../lib/format";
import { describeWeather } from "../lib/risk";

interface Props {
  route: RouteOption;
  onFocus: (cp: Checkpoint) => void;
}

export default function CheckpointList({ route, onFocus }: Props) {
  return (
    <section className="checkpoints">
      <h3>
        Route {route.id} checkpoints <small>({route.checkpoints.length})</small>
      </h3>
      <div className="cp-table" role="table">
        <div className="cp-row cp-header" role="row">
          <span>Mile</span>
          <span>ETA</span>
          <span>Wind</span>
          <span>Rain</span>
          <span>Snow</span>
          <span>Risk</span>
        </div>
        {route.checkpoints.map((cp) => (
          <button
            key={cp.index}
            className="cp-row"
            role="row"
            onClick={() => onFocus(cp)}
            title={[describeWeather(cp.weather.weather_code), ...cp.risk.reasons].join(" · ")}
          >
            <span>{Math.round(cp.mile)}</span>
            <span>{formatTime(cp.eta)}</span>
            <span className={cp.risk.factors.wind ? `lvl-text-${cp.risk.factors.wind}` : ""}>
              {cp.weather.wind_mph.toFixed(0)}
              {cp.risk.load_adjusted && <sup title="Raised by load weight">⚖</sup>}
            </span>
            <span className={cp.risk.factors.rain ? `lvl-text-${cp.risk.factors.rain}` : ""}>
              {cp.weather.rain_in_hr.toFixed(2)}
            </span>
            <span className={cp.risk.factors.snow ? `lvl-text-${cp.risk.factors.snow}` : ""}>
              {cp.weather.snow_in_hr.toFixed(2)}
            </span>
            <span>
              <i className={`pill lvl-${cp.risk.level}`}>{cp.risk.level_name}</i>
            </span>
          </button>
        ))}
      </div>
      <p className="units">Wind mph · rain & snow in/hr · times in your local timezone</p>
    </section>
  );
}
