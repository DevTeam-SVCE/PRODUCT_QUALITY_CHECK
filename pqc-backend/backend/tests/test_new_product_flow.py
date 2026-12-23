"""Flow B end to end: a NEW product's STEP model -> parts library (POST /api/v1/library/parts: projected DXF views)
-> a photo of that product is identified among ALL library drawings (the Square and Circular models too) by the
backend's identification path -> features detected and compared -> positional result.

The photos are SYNTHETIC renders of the generated DXF (tests/synth.py: ideal edges, 0.25 mm/px); they show the
workflow is connected, not real-world accuracy. Needs the optional Open CASCADE package (requirements-step.txt).
"""
import asyncio
import copy
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from backend.partvision_backend import drawing_library
from backend.tests.test_parts_library import OCP_AVAILABLE, LibraryApiCase

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests"))

HOLES = ((15.0, 12.0), (65.0, 12.0), (15.0, 38.0), (55.0, 38.0), (40.0, 25.0))  # asymmetric: one orientation fits


def write_plate(path, holes=HOLES, d=6.0):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    import contextlib
    import io

    shape = BRepPrimAPI_MakeBox(80.0, 50.0, 8.0).Shape()
    for x, y in holes:
        shape = BRepAlgoAPI_Cut(shape, BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(x, y, 0.0), gp_Dir(0.0, 0.0, 1.0)), d / 2, 8.0).Shape()).Shape()
    writer = STEPControl_Writer()
    with contextlib.redirect_stdout(io.StringIO()):
        ok = writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone and writer.Write(str(path)) == IFSelect_RetDone
    if not ok:
        raise RuntimeError("could not write the STEP fixture")


@unittest.skipUnless(OCP_AVAILABLE, "install the optional requirements-step.txt")
class NewProductFlow(LibraryApiCase):
    def setUp(self):
        super().setUp()
        for f in ("box_front.dxf", "box_rear.dxf", "circular_rear.dxf", "circular_top.dxf"):
            shutil.copy(REPO / "dxf_files" / f, self.builtin / f)  # the existing products compete
        write_plate(self.root / "plate.step")
        self.photos = Path(tempfile.mkdtemp(prefix="pqc-newprod-"))
        self.addCleanup(shutil.rmtree, self.photos, True)

    def inspect(self, photo, drawing):
        from partvision import api, qc
        rep = api.inspect(str(photo), str(drawing)).data
        rep = dict(rep, alignment_assessment={"evaluated": True, "reliable": True, "failed_criteria": []})
        return qc.evaluate(rep, has_drawing=True, scale={"source": "drawing_fit"})["position_check"]

    def test_step_registration_identification_and_positional_check(self):
        import synth
        from partvision import config
        from partvision import drawing as dwg

        config.load()
        r = self.add("bracket-7")
        self.assertEqual(r.status_code, 200, r.text)
        faces = {v["view"]: v for v in r.json()["added"]}
        self.assertIn("pz", faces)
        self.assertEqual(faces["pz"]["holes"], len(HOLES))
        # the opposite face is the mirror image of +Z: not registered twice
        self.assertNotIn("mz", faces)
        dxf = self.user / "bracket-7__pz.dxf"

        # geometry preserved: hole diameters and every centre-to-centre distance of the STEP model
        model = dwg.load(str(dxf))[0]
        holes = [f for f in model["features"] if f["kind"] == "hole"]
        self.assertEqual(len(holes), len(HOLES))
        for h in holes:
            self.assertAlmostEqual(h["d"], 6.0, delta=0.01)
        want = sorted(math.dist(a, b) for i, a in enumerate(HOLES) for b in HOLES[i + 1:])
        got = sorted(math.dist((a["cx"], a["cy"]), (b["cx"], b["cy"])) for i, a in enumerate(holes)
                     for b in holes[i + 1:])
        for w, g in zip(want, got):
            self.assertAlmostEqual(w, g, delta=0.01)
        ext = model["outline"]["pts"].max(0) - model["outline"]["pts"].min(0)
        self.assertEqual(sorted(round(float(v), 2) for v in ext), [50.0, 80.0])

        # a photo of the new product is identified among all library drawings (backend identification path)
        library = drawing_library.list_drawings(self.settings.library_dirs())
        self.assertEqual(len(library), 5)
        photo = self.photos / "bracket_good.png"
        synth.render_part_photo(model, str(photo), rot=23.0)
        ident = asyncio.run(drawing_library.identify_drawing(photo, library, timeout_seconds=300))
        self.assertEqual(ident["status"], "identified", ident)
        self.assertEqual(Path(ident["drawing"]).name, "bracket-7__pz.dxf")

        good = self.inspect(photo, dxf)
        self.assertEqual(good["result"], "PERFECT", good["reasons"])
        self.assertEqual((good["totals"]["expected"], good["totals"]["correct"]), (len(HOLES), len(HOLES)))

        # the same product with one hole drilled 2 mm off: identified, and the moved hole is named
        moved = copy.deepcopy(model)
        target = min(holes, key=lambda h: math.dist((h["cx"], h["cy"]), (model["outline"]["pts"][:, 0].mean(),
                                                                         model["outline"]["pts"][:, 1].mean())))
        next(f for f in moved["features"] if f["id"] == target["id"])["cx"] += 2.0
        photo_bad = self.photos / "bracket_moved.png"
        synth.render_part_photo(moved, str(photo_bad), rot=-11.0)
        ident = asyncio.run(drawing_library.identify_drawing(photo_bad, library, timeout_seconds=300))
        self.assertEqual(Path(ident["drawing"]).name, "bracket-7__pz.dxf")
        bad = self.inspect(photo_bad, dxf)
        self.assertEqual(bad["result"], "MISMATCH")
        self.assertEqual([d["feature_id"] for d in bad["defects"] if d["problem"] == "misplaced"], [target["id"]])


if __name__ == "__main__":
    unittest.main()
