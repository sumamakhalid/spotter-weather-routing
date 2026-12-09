import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from planner.services import planner, weather
from planner.services.checkpoints import build_checkpoints, stretches
from planner.services.recommend import recommend, summarize
from planner.services.risk import HIGH, LOW, NO_TRAVEL, SEVERE

from .helpers import calm, series_from, straight_route

DEPART = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


class Checkpoints(unittest.TestCase):
    def test_spacing_and_etas(self):
        route = straight_route(miles=200, mph=50)
        cps = build_checkpoints(route, DEPART, 25)
        miles = [round(c.mile) for c in cps]
        self.assertEqual(miles[:3], [0, 25, 50])
        self.assertAlmostEqual(cps[-1].mile, route.cum_mi[-1], places=6)
        # 25 miles at 50 mph = 30 minutes.
        self.assertAlmostEqual((cps[1].eta - DEPART).total_seconds(), 1800, delta=2)

    def test_last_checkpoint_not_doubled(self):
        route = straight_route(miles=101, mph=50)
        cps = build_checkpoints(route, DEPART, 50)
        # 0, 50, 100 would leave a 1-mile final stretch; 100 is dropped.
        self.assertEqual([round(c.mile) for c in cps], [0, 50, round(route.cum_mi[-1])])

    def test_stretches_cover_route_once(self):
        route = straight_route(miles=137)
        for interval in (10, 25, 50):
            spans = stretches(build_checkpoints(route, DEPART, interval))
            self.assertAlmostEqual(sum(e - s for s, e in spans), route.cum_mi[-1], places=6)


class SeriesSampling(unittest.TestCase):
    def setUp(self):
        start = int(DEPART.timestamp())
        self.s = series_from(lambda h: {"wind_speed_10m": 10.0 * h, "rain": 0.01 * h}, start, 5)
        self.start = start

    def test_wind_interpolates_and_rain_uses_hour_ending_after(self):
        sample = self.s.at(self.start + 5400)  # 1.5 h
        self.assertAlmostEqual(sample.wind_mph, 15.0)
        self.assertAlmostEqual(sample.rain_in_hr, 0.02)  # hour ending at +2 h

    def test_unit_conversion(self):
        raw = {
            "hourly": {"time": [0, 3600], "wind_speed_10m": [100.0, 100.0], "snowfall": [2.54, 0.0]},
            "hourly_units": {"wind_speed_10m": "km/h", "snowfall": "cm"},
        }
        s = weather._parse_location(raw)
        self.assertAlmostEqual(s.values["wind_speed_10m"][0], 62.1371, places=3)
        self.assertAlmostEqual(s.values["snowfall"][0], 1.0, places=6)


class Recommendation(unittest.TestCase):
    def test_priority_order(self):
        # B is slower but has fewer Severe miles -> B wins.
        a = summarize("A", 3600, [(50, LOW), (20, SEVERE)], SEVERE)
        b = summarize("B", 7200, [(60, LOW), (40, HIGH)], HIGH)
        rec = recommend([a, b])
        self.assertEqual(rec.route_id, "B")
        self.assertIn("Severe", rec.reason)

    def test_high_then_average_then_time(self):
        a = summarize("A", 3600, [(90, LOW), (10, HIGH)], HIGH)
        b = summarize("B", 9000, [(100, LOW)], LOW)
        self.assertEqual(recommend([a, b]).route_id, "B")
        c = summarize("C", 3000, [(100, LOW)], LOW)
        self.assertEqual(recommend([a, b, c]).route_id, "C")

    def test_reason_compares_against_fastest_route(self):
        fast = summarize("A", 3600, [(80, LOW), (20, HIGH)], HIGH)
        mid = summarize("B", 4000, [(70, LOW), (30, HIGH)], HIGH)
        safe = summarize("C", 5400, [(100, LOW)], LOW)
        rec = recommend([fast, mid, safe])
        self.assertEqual(rec.route_id, "C")
        self.assertIn("Route A", rec.reason)
        self.assertIn("more driving", rec.reason)

    def test_no_travel_ranks_first_and_warns(self):
        a = summarize("A", 3600, [(95, LOW), (5, NO_TRAVEL)], NO_TRAVEL)
        b = summarize("B", 3600, [(50, LOW), (50, SEVERE)], SEVERE)
        rec = recommend([a, b])
        self.assertEqual(rec.route_id, "B")
        self.assertTrue(rec.warnings)


class FullPlan(unittest.TestCase):
    """End to end with routing and weather mocked."""

    def run_plan(self, routes, series_for, load=35_000):
        def fake_get_series(coords, start, end):
            return {weather.cell_of(c): series_for(weather.cell_of(c)) for c in coords}

        req = planner.TripRequest(routes[0].coords[0], routes[0].coords[-1], DEPART, load, 25)
        with mock.patch.object(planner.routing, "get_routes", return_value=routes), \
                mock.patch.object(planner.weather, "get_series", side_effect=fake_get_series):
            return planner.plan_trip(req)

    def test_windy_route_avoided_for_heavy_load(self):
        fast = straight_route(miles=200, mph=60, summary="fast")
        slow = straight_route(start=(-100.0, 41.0), miles=200, mph=50, summary="slow")
        # Wind of 48 mph near lng -98.5 on the southern route only (lat 40).
        windy_lng = -98.5

        def series_for(cell):
            windy = abs(cell[0] - windy_lng) < 0.3 and abs(cell[1] - 40.0) < 0.2
            start = int(DEPART.timestamp()) - 3600
            return series_from((lambda h: {"wind_speed_10m": 48.0}) if windy else calm, start, 72)

        result = self.run_plan([fast, slow], series_for, load=35_000)
        rec = result["recommendation"]
        self.assertEqual(rec["route_id"], "B")
        a = result["routes"][0]
        self.assertGreater(a["risk"]["miles_by_level"]["No Travel"], 0)
        reasons = [r for cp in a["checkpoints"] for r in cp["risk"]["reasons"]]
        self.assertTrue(any("35,000 lb" in r for r in reasons))
        # Light load: the same wind is only Severe, and both routes still differ on Severe miles.
        light = self.run_plan([fast, slow], series_for, load=20_000)
        self.assertGreater(light["routes"][0]["risk"]["miles_by_level"]["Severe"], 0)
        self.assertEqual(light["routes"][0]["risk"]["miles_by_level"]["No Travel"], 0)

    def test_miles_add_up_and_payload_shape(self):
        route = straight_route(miles=180)
        result = self.run_plan([route], lambda cell: series_from(calm, int(DEPART.timestamp()) - 3600, 72))
        r = result["routes"][0]
        self.assertAlmostEqual(sum(r["risk"]["miles_by_level"].values()), r["distance_mi"], delta=0.5)
        self.assertEqual(r["rank"], 1)
        self.assertTrue(result["corridor"]["points"])
        self.assertTrue(all(cp["geometry"] for cp in r["checkpoints"][:-1]))

    def test_corridor_is_capped(self):
        long_route = straight_route(miles=2500, points=2000)
        pts, spacing = planner.corridor_points([long_route])
        self.assertGreater(spacing, 8)
        self.assertLessEqual(len(pts), planner.MAX_CORRIDOR_POINTS)
        self.assertGreater(len(pts), 60)

    def test_heatmap_shape(self):
        pts = [(-100.0, 40.0), (-99.0, 40.0)]

        def fake_get_series(coords, start, end):
            return {weather.cell_of(c): series_from(calm, int(DEPART.timestamp()) - 3600, 60) for c in coords}

        with mock.patch.object(planner.weather, "get_series", side_effect=fake_get_series):
            out = planner.heatmap(pts, DEPART + timedelta(minutes=20), 30_000)
        self.assertEqual(len(out["times"]), 49)
        self.assertEqual(out["times"][0], "2026-12-10T12:00:00Z")
        self.assertEqual(len(out["scores"]), 2)
        self.assertEqual(len(out["scores"][0]), 49)


if __name__ == "__main__":
    unittest.main()
