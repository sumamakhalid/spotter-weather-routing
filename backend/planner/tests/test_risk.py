import unittest

from planner.services.risk import (
    HIGH,
    LOW,
    MODERATE,
    NO_TRAVEL,
    SEVERE,
    assess,
    rain_level,
    snow_level,
    wind_level,
    wind_level_with_load,
)


class WindThresholds(unittest.TestCase):
    def test_bands(self):
        cases = [(0, LOW), (24.9, LOW), (25, MODERATE), (34.9, MODERATE), (35, HIGH), (44.9, HIGH),
                 (45, SEVERE), (54.9, SEVERE), (55, NO_TRAVEL), (80, NO_TRAVEL)]
        for mph, level in cases:
            with self.subTest(mph=mph):
                self.assertEqual(wind_level(mph), level)


class RainThresholds(unittest.TestCase):
    def test_bands(self):
        cases = [(0, LOW), (0.099, LOW), (0.10, MODERATE), (0.249, MODERATE), (0.25, HIGH), (0.49, HIGH),
                 (0.50, SEVERE), (1.00, SEVERE), (1.01, NO_TRAVEL)]
        for value, level in cases:
            with self.subTest(value=value):
                self.assertEqual(rain_level(value), level)


class SnowThresholds(unittest.TestCase):
    def test_bands(self):
        cases = [(0, LOW), (0.49, LOW), (0.5, MODERATE), (0.99, MODERATE), (1.0, HIGH), (1.99, HIGH),
                 (2.0, SEVERE), (3.0, SEVERE), (3.01, NO_TRAVEL)]
        for value, level in cases:
            with self.subTest(value=value):
                self.assertEqual(snow_level(value), level)


class LoadRules(unittest.TestCase):
    def test_55_mph_is_no_travel_for_any_load(self):
        self.assertEqual(wind_level_with_load(55, 0), NO_TRAVEL)
        self.assertEqual(wind_level_with_load(60, 1000), NO_TRAVEL)

    def test_severe_wind_heavy_load_is_no_travel(self):
        self.assertEqual(wind_level_with_load(45, 30_001), NO_TRAVEL)
        self.assertEqual(wind_level_with_load(54, 45_000), NO_TRAVEL)
        # Boundary: exactly 30,000 lb is not "> 30,000".
        self.assertEqual(wind_level_with_load(50, 30_000), SEVERE)

    def test_high_wind_heavy_load_is_severe(self):
        self.assertEqual(wind_level_with_load(35, 40_001), SEVERE)
        self.assertEqual(wind_level_with_load(44, 40_000), HIGH)
        # 35-44 mph with 30-40k lb is unaffected.
        self.assertEqual(wind_level_with_load(40, 35_000), HIGH)

    def test_load_does_not_change_lower_winds(self):
        self.assertEqual(wind_level_with_load(30, 80_000), MODERATE)


class Assess(unittest.TestCase):
    def test_worst_factor_wins(self):
        a = assess(wind_mph=10, rain_in_hr=0.3, snow_in_hr=0.6, load_lb=10_000)
        self.assertEqual(a.level, HIGH)
        self.assertEqual((a.wind_level, a.rain_level, a.snow_level), (LOW, HIGH, MODERATE))

    def test_load_adjusted_flag_and_reason(self):
        a = assess(wind_mph=47, rain_in_hr=0, snow_in_hr=0, load_lb=35_000)
        self.assertEqual(a.level, NO_TRAVEL)
        self.assertTrue(a.load_adjusted)
        self.assertIn("35,000 lb", a.reasons[0])

    def test_missing_values_are_calm(self):
        a = assess(None, None, None, 20_000)
        self.assertEqual(a.level, LOW)
        self.assertEqual(a.reasons, [])

    def test_score_stays_inside_level(self):
        for wind in range(0, 80, 3):
            for rain in (0, 0.05, 0.1, 0.3, 0.7, 1.0, 1.5):
                for load in (10_000, 35_000, 45_000):
                    a = assess(wind, rain, 0, load, explain=False)
                    self.assertEqual(int(a.score), a.level, (wind, rain, load, a.score))


if __name__ == "__main__":
    unittest.main()
