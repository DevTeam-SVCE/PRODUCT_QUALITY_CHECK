"""Chamfer / counterbore circles drawn around a hole: linked to the hole, used as its size range, judged with it."""
import unittest
from pathlib import Path

from partvision import drawing as dwg
from partvision.drawing_check.features import _chamfered

DXF = Path(__file__).resolve().parents[1] / "dxf_files"


def load(name):
    m = dwg.load(str(DXF / f"{name}.dxf"))[0]
    return {f["id"]: f for f in m["features"]}


class TestHoleRings(unittest.TestCase):
    def test_box_front_holes_get_their_drawn_chamfer_circles(self):
        f = load("box_front")
        self.assertEqual(f["H2"]["ring_ids"], ["RING3", "RING4"])
        self.assertAlmostEqual(f["H2"]["drawing_chamfer_mm"], (6.1 - 3.19) / 2, places=2)
        self.assertEqual(f["H1"]["ring_ids"], ["RING5"])
        self.assertEqual({f[r]["of_hole"] for r in ("RING1", "RING2")}, {"H3"})

    def test_hole_rings_of_circular_rear_and_flange_steps(self):
        f = load("circular_rear")
        self.assertEqual(f["H5"]["ring_ids"], ["RING1"])  # 6.5 mm circle around the 4.0 mm hole
        self.assertNotIn("ring_ids", f["H1"])             # 54-60 mm rings are flange steps, not the bore's chamfer
        self.assertTrue(all("of_hole" not in f[r] for r in ("RING2", "RING3", "RING4", "RING5")))

    def test_circular_top_has_no_drawn_hole_chamfers(self):
        f = load("circular_top")
        self.assertFalse(any("drawing_chamfer_mm" in g for g in f.values()))

    def test_oversize_within_the_drawn_circle_is_no_deviation(self):
        hole = {"id": "H2", "d": 3.19, "drawing_chamfer_mm": 1.455, "ring_ids": ["RING3", "RING4"]}
        self.assertEqual(_chamfered(0.83, hole, {})[0], 0.0)
        self.assertAlmostEqual(_chamfered(3.5, hole, {})[0], 3.5 - 2.91, places=3)  # beyond the circle: deviates
        self.assertEqual(_chamfered(-0.3, hole, {})[0], -0.3)  # undersize is never excused
        # a chamfer declared in the part metadata wins over the drawn circle
        self.assertAlmostEqual(_chamfered(0.83, hole, {"hole_chamfer_mm": 0.2})[0], 0.43, places=3)


if __name__ == "__main__":
    unittest.main()
