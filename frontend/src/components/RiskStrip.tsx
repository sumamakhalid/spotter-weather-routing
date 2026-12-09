import type { RouteOption } from "../types";
import { levelColor } from "../lib/risk";

/** Horizontal bar: each checkpoint's stretch of road, coloured by risk, to scale. */
export default function RiskStrip({ route }: { route: RouteOption }) {
  const total = route.checkpoints.reduce((s, c) => s + (c.stretch[1] - c.stretch[0]), 0) || 1;
  return (
    <div className="risk-strip" aria-label="Risk along the route">
      {route.checkpoints.map((c) => {
        const w = ((c.stretch[1] - c.stretch[0]) / total) * 100;
        return w > 0 ? (
          <span
            key={c.index}
            style={{ width: `${w}%`, background: levelColor(c.risk.level) }}
            title={`Mile ${Math.round(c.mile)}: ${c.risk.level_name}`}
          />
        ) : null;
      })}
    </div>
  );
}
