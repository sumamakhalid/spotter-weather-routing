import unittest

from planner.services import geo
from planner.services.routing import _is_duplicate, _parse_route, remove_backtracks, via_points

from .helpers import straight_route


class Geo(unittest.TestCase):
    def test_haversine_one_degree_latitude(self):
        self.assertAlmostEqual(geo.haversine_mi((0, 0), (0, 1)), 69.09, places=1)

    def test_point_at_and_slice(self):
        coords = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)]
        cum = geo.cumulative_distances(coords)
        mid = geo.point_at(coords, cum, cum[-1] / 2)
        self.assertAlmostEqual(mid[1], 1.0, places=6)
        part = geo.slice_line(coords, cum, cum[1] * 0.5, cum[1] * 1.5)
        self.assertAlmostEqual(part[0][1], 0.5, places=6)
        self.assertAlmostEqual(part[-1][1], 1.5, places=6)
        self.assertIn((0.0, 1.0), part)

    def test_simplify_straight_line_keeps_ends(self):
        coords = [(i * 0.01, 0.0) for i in range(100)]
        self.assertEqual(geo.simplify(coords, 0.01), [coords[0], coords[-1]])

    def test_destination_roundtrip(self):
        p = (-95.0, 39.0)
        q = geo.destination(p, 90, 50)
        self.assertAlmostEqual(geo.haversine_mi(p, q), 50, places=3)


class RouteParsing(unittest.TestCase):
    def raw(self, coords, durations, duration):
        return {
            "geometry": {"coordinates": coords},
            "duration": duration,
            "distance": 0,
            "legs": [{"summary": "I 80", "annotation": {"duration": durations}}],
        }

    def test_truck_speed_cap(self):
        # 1 degree of latitude (~69 mi) in 30 minutes = 138 mph -> capped to 65 mph.
        r = _parse_route(self.raw([[0, 0], [0, 1]], [1800], 1800), "api")
        self.assertAlmostEqual(r.duration_s, 69.09 / 65 * 3600, delta=5)
        self.assertEqual(r.api_duration_s, 1800)
        self.assertEqual(r.summary, "I 80")

    def test_missing_annotations_spread_by_distance(self):
        r = _parse_route(self.raw([[0, 0], [0, 1], [0, 3]], [], 3 * 3600 * 2), "api")
        self.assertAlmostEqual(r.seg_durations[1] / r.seg_durations[0], 2.0, places=3)

    def test_remove_backtracks(self):
        coords = [(0, 0), (1, 0), (1, 1), (1, 2), (1, 1), (1, 0), (2, 0)]
        durs = [10, 20, 30, 30, 20, 10]
        c, d = remove_backtracks(coords, durs)
        self.assertEqual(c, [(0, 0), (1, 0), (2, 0)])
        self.assertEqual(d, [10, 10])


class Alternatives(unittest.TestCase):
    def test_duplicate_detection(self):
        a = straight_route()
        b = straight_route(start=(-100.0, 40.005))  # ~0.3 mi north: same road
        c = straight_route(start=(-100.0, 40.6))  # ~40 mi north: different road
        self.assertTrue(_is_duplicate(b, [a]))
        self.assertFalse(_is_duplicate(c, [a]))

    def test_via_points_are_off_to_both_sides(self):
        a = straight_route()
        vias = via_points(a.coords[0], a.coords[-1], a)
        self.assertEqual(len(vias), 4)
        # Opposite sides of an east-west route.
        self.assertLess((vias[0][1] - 40.0) * (vias[1][1] - 40.0), 0)


if __name__ == "__main__":
    unittest.main()
