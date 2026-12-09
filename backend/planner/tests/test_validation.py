import unittest
from datetime import datetime, timezone

from planner.validation import ValidationError, heatmap_request, trip_request

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
GOOD = {
    "origin": {"lng": -104.99, "lat": 39.74},
    "destination": {"lng": -87.63, "lat": 41.88},
    "departure": "2026-12-09T14:00:00-05:00",
    "load_lb": 35000,
    "interval_mi": 25,
}


class TripValidation(unittest.TestCase):
    def test_valid_request_converts_to_utc(self):
        req = trip_request(GOOD, now=NOW)
        self.assertEqual(req.departure, datetime(2026, 12, 9, 19, 0, tzinfo=timezone.utc))
        self.assertEqual(req.origin, (-104.99, 39.74))

    def test_rejects_bad_input(self):
        bad = [
            {**GOOD, "interval_mi": 30},
            {**GOOD, "load_lb": -1},
            {**GOOD, "load_lb": "heavy"},
            {**GOOD, "origin": {"lng": 500, "lat": 0}},
            {**GOOD, "departure": "2026-12-09T14:00:00"},  # no timezone
            {**GOOD, "departure": "2027-01-30T14:00:00Z"},  # beyond forecast
            {**GOOD, "departure": "2026-12-01T14:00:00Z"},  # too old
            [],
        ]
        for body in bad:
            with self.subTest(body=body):
                with self.assertRaises(ValidationError):
                    trip_request(body, now=NOW)


class HeatmapValidation(unittest.TestCase):
    def test_valid(self):
        pts, start, load = heatmap_request(
            {"points": [[-100, 40]], "start": "2026-12-09T12:00:00Z", "load_lb": 1000}, now=NOW
        )
        self.assertEqual(pts, [(-100.0, 40.0)])
        self.assertEqual(load, 1000)

    def test_too_many_points(self):
        with self.assertRaises(ValidationError):
            heatmap_request({"points": [[0, 0]] * 1000, "start": "2026-12-09T12:00:00Z", "load_lb": 0}, now=NOW)


if __name__ == "__main__":
    unittest.main()
