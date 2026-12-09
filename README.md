# Weather-Aware Truck Routing

**Live app:** https://spotter-weather-routing-alpha.vercel.app

A React + Django app that helps a truck driver choose the safest of three routes. It weighs forecast weather at each checkpoint, the load weight, and travel time.

- **Backend:** Django (stateless JSON API, no database). The core logic is plain Python in `backend/planner/services/` and has unit tests.
- **Frontend:** React + TypeScript + Vite, with MapLibre GL for the map and the GPU heatmap.
- **Third-party services (no keys needed by default):**
  - Routing: [OSRM](https://project-osrm.org/), or Mapbox Directions if `MAPBOX_TOKEN` is set
  - Weather: [Open-Meteo](https://open-meteo.com/) hourly forecast
  - Place search: the [Open-Meteo geocoder](https://open-meteo.com/en/docs/geocoding-api), called directly from the browser (fast, city names), with results cached. It falls back to the backend's `/api/geocode` ([Photon](https://photon.komoot.io/), or Mapbox if a token is set) for addresses the geocoder doesn't know
  - Map tiles: [OpenFreeMap](https://openfreemap.org/)

## How it works

```
POST /api/plan
  1. routing      3 route options (API alternatives, plus generated detours if the API returns fewer than 3)
  2. checkpoints  every 10 / 25 / 50 mi along each route, plus the destination, each with the truck's ETA
  3. weather      Open-Meteo hourly forecast at each checkpoint, read at that checkpoint's ETA
  4. risk         wind / rain / snow thresholds + load rules → level per checkpoint
  5. recommend    rank routes: No Travel mi → Severe mi → High mi → avg risk → travel time
POST /api/heatmap
  6. corridor     points along and either side of all routes; risk score for each of hours 0–48
```

### Routes

- The routing API is asked for alternatives. Long trips often return only one or two, so the app also requests routes forced through a "via" point offset to each side of the trip (18% and 32% of the straight-line distance).
- A candidate is kept only if it is **different**: less than 85% of it lies within 1.5 mi of a route already kept. It must also be **reasonable**: no more than 1.6× the fastest route's time.
- Out-and-back spurs created by a via point that snaps onto a side road are removed.
- **Truck travel time:** the routing APIs return car times. No road segment is assumed faster than 65 mph (`TRUCK_MAX_MPH`), so ETAs fit a truck.

### Checkpoints and ETAs

- Checkpoints go at mile 0, every *N* miles, and at the destination. A regular checkpoint within ¼ interval of the destination is skipped.
- ETAs come from the routing API's per-segment durations (truck-adjusted), interpolated inside each segment. This makes slow city stretches and fast interstates both count correctly.
- **Weather at the ETA:**
  - Wind is interpolated between the two surrounding forecast hours.
  - Rain (`rain` + `showers`) and snowfall are Open-Meteo totals for the preceding hour. The app uses the hour that contains the ETA, which gives a direct in/hr rate.

### Risk rules

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind (mph) | <25 | 25–34 | 35–44 | 45–54 | ≥55 |
| Rain (in/hr) | <0.10 | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | >1.00 |
| Snow (in/hr) | <0.5 | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | >3.0 |

- The brief's bands overlap at their edges, for example rain 0.25 sits in both "0.10–0.25" and "0.25–0.50". Each band is treated as **lower-inclusive**, so a value exactly on an edge gets the worse level.
- The No Travel rain/snow bands are written as strict `>`, so exactly 1.00 in/hr rain stays Severe.
- **Load rules** (applied to the wind level):
  - ≥55 mph → No Travel for any load.
  - 45–54 mph with >30,000 lb → No Travel.
  - 35–44 mph with >40,000 lb → Severe.
- A checkpoint's level is the worst of the three factors. The UI marks wind levels raised by the load (⚖) and lists the reason, for example *"Wind 47 mph with 35,000 lb load → No Travel (would be Severe unloaded)"*.

### Miles at each level and the recommendation

- Each checkpoint covers the road halfway to its neighbours. Together these stretches cover the route exactly once, so the miles at each level add up to the route length. With 25-mile spacing, one bad checkpoint counts for 25 miles.
- **Ranking:**
  1. No Travel miles
  2. Severe miles
  3. High miles
  4. Average risk (distance-weighted level, 0–4)
  5. Travel time

  No Travel miles come first because a route through No Travel conditions should never be preferred. The other four criteria follow the brief's order.
- Miles are compared to 0.1 mi and average risk to 0.01, so rounding noise can't decide the result.
- The UI explains the choice in one sentence, for example *"Route B has 0 mi of Severe weather vs 42 mi on Route A, for 35 min more driving."* It shows a warning when even the best route has Severe or No Travel conditions.

### Map

- **All three routes** are drawn coloured by risk. The selected route is bold and the others are dashed and faded; clicking a route selects it.
- **Checkpoints of every route** appear as dots coloured by risk level. Clicking one opens its ETA, wind, rain, snow, risk level and the reason for that level.
- **Route summary labels** sit on each route, placed where it is farthest from the others: travel time, distance, Severe/High miles, and which route is recommended.

### Heatmap

- Corridor points run along and to either side of every route, de-duplicated on a grid and capped at 260.
- Each point gets a continuous risk score (0–4.99) for every hour from departure to +48 h. The integer part is the risk level and the fraction is the position inside the band, so colours shift smoothly.
- **Performance:**
  - All 49 hours are loaded once, as properties `h0…h48` on each GeoJSON point.
  - Moving the slider only changes the heatmap layer's `heatmap-weight` expression. No data is re-uploaded, so scrubbing and playback stay smooth.
- A truck marker shows where the selected route's truck would be at the slider's hour.
- **Weather fetching:** forecasts are fetched per 0.25° grid cell (~17 mi), 50 locations per request in parallel, and cached in memory for 30 minutes. Each fetch covers at least 50 hours, so the heatmap reuses the series fetched for the route plan.
- **Why that grid size:** Open-Meteo's free tier counts each location as a call (600/min, 10,000/day). With this grid, a plan plus its heatmap costs a few hundred calls. Checkpoints closer together than one cell share its forecast, but each is still read at its own ETA.

## Running locally

Requires Python 3.10+ and Node 18+.

```bash
# Backend (http://127.0.0.1:8000)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # optional settings
python manage.py test         # unit tests
python manage.py runserver

# Frontend (http://localhost:5173) — new terminal
cd frontend
npm install
npm run dev
```

In development, Vite proxies `/api` to Django, so CORS isn't involved.

## Deployment

The app is deployed on **Vercel as one project**: the React build is served as static files, and Django runs as a Python serverless function. The frontend and API share one origin, so no CORS setup is needed.

- `vercel.json` builds `frontend/` and rewrites `/api/*` to `api/index.py`, which loads the Django WSGI app from `backend/`.
- `requirements.txt` at the repo root holds the function's Python dependencies.
- **Vercel settings:** import the repo with the root directory left as the repo root, and set one environment variable, `DJANGO_SECRET_KEY`.
- **Caching on Vercel:** the weather cache is per serverless instance, so it helps repeated requests to a warm instance and resets on a cold start.

`render.yaml` is kept as an alternative for a long-running server (gunicorn on Render).

## Environment variables

| Variable | Where | Purpose |
|---|---|---|
| `MAPBOX_TOKEN` | backend | Use Mapbox for routing + geocoding instead of OSRM + Photon |
| `TRUCK_MAX_MPH` | backend | Truck speed cap for ETAs (default 65) |
| `WEATHER_CACHE_SECONDS` | backend | Forecast cache lifetime (default 1800) |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS` | backend | Standard deployment settings |
| `VITE_API_URL` | frontend | Backend URL, only if the API is hosted separately (empty on Vercel) |
| `VITE_MAP_STYLE` | frontend | Alternative MapLibre style URL |

## Limitations and next steps

- **Car-profile routing:** neither OSRM nor Mapbox respects truck restrictions (low bridges, weight limits, hazmat). The design keeps routing behind one module, so a truck router (HERE, PC*MILER) could be swapped in.
- **No rest breaks in ETAs:** hours-of-service rules (30-min break after 8 h, 10 h off after 11 h driving) aren't modelled yet. They would be a natural addition for multi-day trips.
- **Sustained wind:** the rules use sustained wind; gusts are shown for context but don't change the level.
- **Free public servers:** the public OSRM and Photon servers are rate-limited. Production should use Mapbox, a self-hosted OSRM, or another paid provider.
