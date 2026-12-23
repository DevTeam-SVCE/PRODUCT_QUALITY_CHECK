"""DXF parsing: a rectangular border frame around a drawing is ignored, but a plain rectangular plate with a few
holes (mostly empty inside, like a frame) is the part outline. Regression: STEP-generated library drawings of
simple plates lost their outline and all but one hole (the plate was erased as a 'frame')."""
import os
import sys
import tempfile
import unittest

import ezdxf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from partvision import config  # noqa: E402
from partvision import drawing as dwg  # noqa: E402

HOLES = ((15.0, 12.0), (65.0, 12.0), (15.0, 38.0), (55.0, 38.0), (40.0, 25.0))


def write(path, holes=HOLES, frame=False):
    doc = ezdxf.new()
    doc.units = ezdxf.units.MM
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (80, 0), (80, 50), (0, 50)], close=True)
    for x, y in holes:
        msp.add_circle((x, y), 3.0)
    if frame:  # an A4 border around the view, as on a drawing sheet
        msp.add_lwpolyline([(-100, -80), (197, -80), (197, 130), (-100, 130)], close=True)
    doc.saveas(path)


class DrawingFrame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def load(self, name, **kw):
        path = os.path.join(self.tmp.name, name)
        write(path, **kw)
        model, notes, _ = dwg.load(path)
        ext = model["outline"]["pts"].max(0) - model["outline"]["pts"].min(0)
        return sorted(round(float(v), 1) for v in ext), [f for f in model["features"] if f["kind"] == "hole"], notes

    def test_plain_plate_keeps_its_outline_and_every_hole(self):
        for holes in (HOLES, HOLES[:1], HOLES[:2]):
            with self.subTest(n=len(holes)):
                ext, holes_found, notes = self.load(f"plate{len(holes)}.dxf", holes=holes)
                self.assertEqual(ext, [50.0, 80.0])
                self.assertEqual(len(holes_found), len(holes))
                self.assertFalse([n for n in notes if "frame" in n])

    def test_border_frame_around_the_part_is_still_ignored(self):
        ext, holes_found, notes = self.load("framed.dxf", frame=True)
        self.assertEqual(ext, [50.0, 80.0])
        self.assertEqual(len(holes_found), len(HOLES))
        self.assertTrue([n for n in notes if "frame" in n])


if __name__ == "__main__":
    unittest.main()
