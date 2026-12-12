import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.main import TrackSumApp


class FreePointBoardingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data_path = Path(__file__).resolve().parents[1] / "data" / "bandung_routes.json"
        cls.data = json.loads(data_path.read_text(encoding="utf-8"))
        cls.app = TrackSumApp.__new__(TrackSumApp)
        cls.app.route_data = cls.data
        cls.app.stops = cls.data["stops"]

    def test_screenshot_point_snaps_to_nearer_route_within_one_km(self):
        place = SimpleNamespace(
            name="Titik peta",
            lat=-6.89407,
            lon=107.62963,
        )
        point = {"lat": place.lat, "lon": place.lon}
        nearest_stop_distance = min(
            self.app._distance_km(point, stop) for stop in self.app.stops
        )

        candidates = self.app._boarding_candidates(place)

        self.assertTrue(candidates)
        self.assertLessEqual(candidates[0]["distance_km"], 1.0)
        self.assertLess(candidates[0]["distance_km"], nearest_stop_distance)
        self.assertEqual(candidates[0]["access_walk_minutes"], 7)

    def test_distant_point_does_not_snap_to_route(self):
        place = SimpleNamespace(name="Lokasi jauh", lat=-7.0, lon=108.0)

        self.assertEqual(self.app._boarding_candidates(place), [])


if __name__ == "__main__":
    unittest.main()
