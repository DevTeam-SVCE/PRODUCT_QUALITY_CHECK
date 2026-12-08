"""Adding a new part to the parts library from its STEP model (POST /api/v1/library/parts)."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.partvision_backend import drawing_library
from backend.partvision_backend.main import app
from backend.partvision_backend.settings import Settings, get_settings

try:
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
except (ImportError, OSError):
    OCP_AVAILABLE = False
else:
    OCP_AVAILABLE = True

REPO = Path(__file__).resolve().parents[2]


def write_countersunk_plate(path, holes=((25.0, 25.0),)):
    """80 x 50 x 10 plate, 5 mm through-holes with a 1 mm x 45 deg countersink on the +Z face."""
    shape = BRepPrimAPI_MakeBox(80.0, 50.0, 10.0).Shape()
    for x, y in holes:
        shape = BRepAlgoAPI_Cut(shape, BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(x, y, 0.0), gp_Dir(0.0, 0.0, 1.0)), 2.5, 10.0).Shape()).Shape()
        shape = BRepAlgoAPI_Cut(shape, BRepPrimAPI_MakeCone(
            gp_Ax2(gp_Pnt(x, y, 9.0), gp_Dir(0.0, 0.0, 1.0)), 2.5, 3.5, 1.0).Shape()).Shape()
    writer = STEPControl_Writer()
    with contextlib.redirect_stdout(io.StringIO()):
        ok = writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone and writer.Write(str(path)) == IFSelect_RetDone
    if not ok:
        raise RuntimeError("could not write the STEP fixture")


class LibraryApiCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.builtin = self.root / "builtin"
        self.builtin.mkdir()
        self.user = self.root / "user"
        self.settings = Settings(_env_file=None, drawing_library_dir=self.builtin, parts_library_dir=self.user)
        app.dependency_overrides[get_settings] = lambda: self.settings
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.temp.cleanup()

    def add(self, name, content=None, filename="part.step"):
        if content is None:
            content = (self.root / "plate.step").read_bytes()
        return self.client.post("/api/v1/library/parts", data={"name": name},
                                files={"step": (filename, content, "model/step")})


class TestAddPartValidation(LibraryApiCase):
    def test_rejects_bad_names_types_and_content(self):
        self.assertEqual(self.add("../evil", b"ISO-10303-21;").json()["error_code"], "INVALID_PART_NAME")
        self.assertEqual(self.add("a__b", b"ISO-10303-21;").json()["error_code"], "INVALID_PART_NAME")
        r = self.add("plate", b"ISO-10303-21;", filename="plate.dxf")
        self.assertEqual((r.status_code, r.json()["error_code"]), (415, "UNSUPPORTED_FILE_TYPE"))
        r = self.add("plate", b"not a step file")
        self.assertEqual((r.status_code, r.json()["error_code"]), (422, "INVALID_FILE_CONTENT"))
        self.assertFalse(self.user.exists())  # nothing written

    def test_name_of_an_existing_drawing_is_refused(self):
        (self.builtin / "plate.dxf").write_bytes((REPO / "dxf_files" / "box_rear.dxf").read_bytes())
        r = self.add("Plate", b"ISO-10303-21;")
        self.assertEqual((r.status_code, r.json()["error_code"]), (409, "PART_EXISTS"))

    def test_choose_views_keeps_new_inspectable_distinct_faces(self):
        sig = [[50.0, 80.0], [5.0], []]
        views = [
            {"view": "pz", "holes": 1, "openings": 0, "same_as": None, "signature": sig},
            {"view": "mz", "holes": 1, "openings": 0, "same_as": None, "signature": [[50.05, 80.0], [5.04], []]},
            {"view": "px", "holes": 0, "openings": 0, "same_as": None, "signature": [[10.0, 50.0], [], []]},
            {"view": "py", "holes": 2, "openings": 0, "same_as": "old.dxf", "signature": [[10.0, 80.0], [3.0, 3.0], []]},
            {"view": "my", "error": "no closed outline"},
        ]
        added, skipped = drawing_library.choose_views(views)
        self.assertEqual([v["view"] for v in added], ["pz"])
        reasons = {s["view"]: s["reason"] for s in skipped}
        self.assertIn("same geometry", reasons["mz"])
        self.assertIn("no holes or openings", reasons["px"])
        self.assertIn("already in the library as old.dxf", reasons["py"])
        self.assertIn("not an inspectable drawing", reasons["my"])
        self.assertFalse(drawing_library.same_geometry(sig, [[50.0, 80.0], [5.0, 5.0], []]))


@unittest.skipUnless(OCP_AVAILABLE, "install the optional requirements-step.txt")
class TestAddPartFromStep(LibraryApiCase):
    def setUp(self):
        super().setUp()
        write_countersunk_plate(self.root / "plate.step")

    def test_new_part_is_added_matched_later_and_not_added_twice(self):
        r = self.add("plate-a")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        faces = {v["view"]: v for v in body["added"]}
        self.assertIn("pz", faces)  # the countersunk face
        self.assertEqual(faces["pz"]["holes"], 1)
        # the countersink is a ring around the hole, not two half-moon openings cut by the cone's seam line
        self.assertEqual(faces["pz"]["openings"], 0)
        self.assertTrue((self.user / "plate-a.step").is_file())
        self.assertTrue((self.user / "plate-a__pz.dxf").is_file())
        self.assertTrue((self.user / "plate-a__pz.part.json").is_file())

        from partvision import drawing as dwg
        model = dwg.load(str(self.user / "plate-a__pz.dxf"))[0]
        hole = next(f for f in model["features"] if f["kind"] == "hole")
        self.assertAlmostEqual(hole["d"], 5.0, places=1)
        self.assertAlmostEqual(hole["drawing_chamfer_mm"], 1.0, places=1)  # countersink 5 -> 7 mm

        listed = self.client.get("/api/v1/library/parts").json()["drawings"]
        self.assertTrue(any(d["file"] == "plate-a__pz.dxf" and d["source"] == "added" and d["has_step_model"]
                            for d in listed))
        # the identification library now includes the new drawing
        self.assertIn((self.user / "plate-a__pz.dxf").resolve(),
                      drawing_library.list_drawings(self.settings.library_dirs()))

        again = self.add("plate-b")
        self.assertEqual((again.status_code, again.json()["error_code"]), (409, "ALREADY_IN_LIBRARY"))
        self.assertFalse(any(p.name.startswith("plate-b") for p in self.user.iterdir()))


if __name__ == "__main__":
    unittest.main()
