import type { PlanResponse } from "../types";
import { formatDuration, formatMiles, formatTimeTz } from "../lib/format";
import RiskStrip from "./RiskStrip";

interface Props {
  plan: PlanResponse;
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export default function RouteCards({ plan, selectedId, onSelect }: Props) {
  const rec = plan.recommendation;
  const ordered = [...plan.routes].sort((a, b) => a.rank - b.rank);
  const fastest = Math.min(...plan.routes.map((r) => r.duration_s));

  return (
    <section className="routes">
      <div className="rec-banner">
        <strong>Recommended: Route {rec.route_id}</strong>
        <p>{rec.reason}</p>
        {rec.warnings.map((w) => (
          <p key={w} className="warn">
            ⚠ {w}
          </p>
        ))}
      </div>

      {plan.routes.length < 3 && (
        <p className="note">Only {plan.routes.length} distinct route(s) exist between these points.</p>
      )}

      {ordered.map((r) => {
        const m = r.risk.miles_by_level;
        const extra = r.duration_s - fastest;
        return (
          <button
            key={r.id}
            className={`route-card ${r.id === selectedId ? "selected" : ""}`}
            onClick={() => onSelect(r.id)}
          >
            <div className="rc-head">
              <span className="route-id">{r.id}</span>
              <span className="rc-summary" title={r.summary}>
                {r.summary}
              </span>
              {r.id === rec.route_id && <span className="badge">Recommended</span>}
            </div>
            <div className="rc-stats">
              <div>
                <b>{formatDuration(r.duration_s)}</b>
                <small>{extra > 60 ? `+${formatDuration(extra)}` : "fastest"}</small>
              </div>
              <div>
                <b>{formatMiles(r.distance_mi)}</b>
                <small>arrive {formatTimeTz(r.arrival)}</small>
              </div>
              <div>
                <b className={`lvl-text-${r.risk.worst_level}`}>{r.risk.worst_level_name}</b>
                <small>worst · avg {r.risk.avg_risk.toFixed(2)}</small>
              </div>
            </div>
            <RiskStrip route={r} />
            <div className="rc-miles">
              {m["No Travel"] > 0 && <span className="lvl-text-4">{Math.round(m["No Travel"])} mi No Travel</span>}
              <span className="lvl-text-3">{Math.round(m.Severe)} mi Severe</span>
              <span className="lvl-text-2">{Math.round(m.High)} mi High</span>
              <span className="lvl-text-1">{Math.round(m.Moderate)} mi Moderate</span>
            </div>
          </button>
        );
      })}
    </section>
  );
}
