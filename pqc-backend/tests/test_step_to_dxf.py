"""STEP projection and cache tests (requires the optional requirements-step.txt)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from partvision import api, batch, config, drawing  # noqa: E402
from partvision.step_to_dxf import StepConversionError, convert_step_to_dxf  # noqa: E402


try:
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
except (ImportError, OSError):
    OCP_AVAILABLE = False
else:
    OCP_AVAILABLE = True


def _write_plate_step(path, length=100.0):
    """Write a real STEP B-rep fixture: rectangular plate with one through-hole."""
    box = BRepPrimAPI_MakeBox(length, 50.0, 10.0).Shape()
    cylinder = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(length * 0.25, 25.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        5.0,
        10.0,
    ).Shape()
    shape = BRepAlgoAPI_Cut(box, cylinder).Shape()
    writer = STEPControl_Writer()
    with contextlib.redirect_stdout(io.StringIO()):
        transfer_status = writer.Transfer(shape, STEPControl_AsIs)
        write_status = writer.Write(path)
    if transfer_status != IFSelect_RetDone or write_status != IFSelect_RetDone:
        raise RuntimeError("Could not write synthetic STEP test fixture.")


def _dxf_extents(path):
    import ezdxf
    from ezdxf import bbox

    ext = bbox.extents(ezdxf.readfile(path).modelspace())
    return ext.extmax.x - ext.extmin.x, ext.extmax.y - ext.extmin.y


@unittest.skipUnless(OCP_AVAILABLE, "install the optional requirements-step.txt")
class TestStepToDxf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.step = os.path.join(self.tmp.name, "plate.step")
        self.cache = os.path.join(self.tmp.name, "cache")
        _write_plate_step(self.step)

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_projection_is_mm_dxf_and_parses_as_partvision_geometry(self):
        result = convert_step_to_dxf(self.step, cache_dir=self.cache)
        self.assertTrue(os.path.isfile(result.dxf_path))
        self.assertEqual(result.source_length_units, ("millimetre",))
        self.assertGreater(result.projected_edge_count, 0)

        import ezdxf

        doc = ezdxf.readfile(result.dxf_path)
        self.assertEqual(doc.header["$INSUNITS"], 4)
        extents = _dxf_extents(result.dxf_path)
        self.assertAlmostEqual(extents[0], 100.0, delta=0.1)
        self.assertAlmostEqual(extents[1], 50.0, delta=0.1)
        self.assertEqual(len([e for e in doc.modelspace() if e.dxftype() == "CIRCLE"]), 1)

    def test_step_and_stp_extensions_use_existing_partvision_parser(self):
        for extension in (".step", ".stp"):
            with self.subTest(extension=extension):
                source_path = os.path.join(self.tmp.name, "source" + extension)
                with open(self.step, "rb") as src, open(source_path, "wb") as dst:
                    dst.write(src.read())
                model, notes, info = drawing.load(source_path)
                extents = model["outline"]["pts"].max(axis=0) - model["outline"]["pts"].min(axis=0)
                self.assertEqual(info["source"], "step")
                self.assertEqual(info["source_path"], source_path)
                self.assertTrue(os.path.isfile(info["generated_dxf"]))
                self.assertEqual(info["source_length_units"], ["millimetre"])
                self.assertAlmostEqual(extents[0], 100.0, delta=0.1)
                self.assertAlmostEqual(extents[1], 50.0, delta=0.1)
                holes = [feature for feature in model["features"] if feature["kind"] == "hole"]
                self.assertEqual(len(holes), 1)
                self.assertAlmostEqual(holes[0]["d"], 10.0, delta=0.15)
                self.assertTrue(any("STEP model projected" in note for note in notes))
                models = batch.load_drawings([source_path], None, log=lambda *_: None)
                self.assertIn(source_path, models)

    def test_configured_projection_is_used_by_drawing_loader(self):
        cfg = config.make(overrides={"step_conversion": {
            "view_direction": [1.0, 0.0, 0.0],
            "view_up": [0.0, 0.0, 1.0],
        }})
        with config.use(cfg):
            model, _, info = drawing.load(self.step)
        extents = model["outline"]["pts"].max(axis=0) - model["outline"]["pts"].min(axis=0)
        self.assertAlmostEqual(extents[0], 50.0, delta=0.1)
        self.assertAlmostEqual(extents[1], 10.0, delta=0.1)
        self.assertEqual(info["step_conversion"]["view_direction"], [1.0, 0.0, 0.0])

    def test_inspection_report_keeps_original_step_path(self):
        source_path = os.path.join(self.tmp.name, "report_source.step")
        with open(self.step, "rb") as src, open(source_path, "wb") as dst:
            dst.write(src.read())
        photo_path = os.path.join(self.tmp.name, "matching_photo.png")
        image = np.full((500, 800), 220, np.uint8)
        cv2.rectangle(image, (100, 100), (700, 400), 80, -1)
        cv2.circle(image, (250, 250), 30, 220, -1)
        self.assertTrue(cv2.imwrite(photo_path, image))

        report = api.inspect(photo_path, drawing=source_path)
        self.assertEqual(report.data["drawing"]["file"], source_path)
        self.assertEqual(report.data["drawing"]["info"]["source_path"], source_path)

    def test_custom_orthographic_view_changes_projected_extents(self):
        result = convert_step_to_dxf(
            self.step,
            view_direction=(1.0, 0.0, 0.0),
            view_up=(0.0, 0.0, 1.0),
            cache_dir=self.cache,
        )
        extents = _dxf_extents(result.dxf_path)
        self.assertAlmostEqual(extents[0], 50.0, delta=0.1)
        self.assertAlmostEqual(extents[1], 10.0, delta=0.1)

    def test_metre_source_units_are_normalized_to_mm(self):
        with open(self.step, encoding="latin1") as f:
            contents = f.read()
        self.assertIn("SI_UNIT(.MILLI.,.METRE.)", contents)
        metre_step = os.path.join(self.tmp.name, "plate_metres.step")
        with open(metre_step, "w", encoding="latin1") as f:
            f.write(contents.replace("SI_UNIT(.MILLI.,.METRE.)", "SI_UNIT($,.METRE.)", 1))

        result = convert_step_to_dxf(metre_step, cache_dir=self.cache)
        self.assertEqual(result.source_length_units, ("metre",))
        extents = _dxf_extents(result.dxf_path)
        self.assertAlmostEqual(extents[0], 100000.0, delta=100.0)
        self.assertAlmostEqual(extents[1], 50000.0, delta=100.0)

    def test_cache_hit_and_projection_settings_invalidation(self):
        first = convert_step_to_dxf(self.step, cache_dir=self.cache)
        repeated = convert_step_to_dxf(self.step, cache_dir=self.cache)
        other_view = convert_step_to_dxf(
            self.step,
            view_direction=(1.0, 0.0, 0.0),
            view_up=(0.0, 0.0, 1.0),
            cache_dir=self.cache,
        )
        self.assertFalse(first.cache_hit)
        self.assertTrue(repeated.cache_hit)
        self.assertEqual(first.cache_key, repeated.cache_key)
        self.assertNotEqual(first.cache_key, other_view.cache_key)

    def test_source_content_invalidates_cache(self):
        first = convert_step_to_dxf(self.step, cache_dir=self.cache)
        _write_plate_step(self.step, length=120.0)
        updated = convert_step_to_dxf(self.step, cache_dir=self.cache)
        self.assertFalse(updated.cache_hit)
        self.assertNotEqual(first.cache_key, updated.cache_key)
        extents = _dxf_extents(updated.dxf_path)
        self.assertAlmostEqual(extents[0], 120.0, delta=0.1)

    def test_interrupted_write_never_publishes_cache_entry(self):
        with mock.patch("partvision.step_to_dxf._write_dxf", side_effect=self._partial_write):
            with self.assertRaisesRegex(StepConversionError, "simulated interrupted conversion"):
                convert_step_to_dxf(self.step, cache_dir=self.cache)
        self.assertEqual(os.listdir(self.cache), [])

    @staticmethod
    def _partial_write(path, visible, ocp, deflection_mm):
        with open(path, "wb") as f:
            f.write(b"partial DXF")
        raise StepConversionError("simulated interrupted conversion")

    def test_invalid_step_and_missing_ocp_have_specific_errors(self):
        invalid = os.path.join(self.tmp.name, "invalid.step")
        with open(invalid, "w", encoding="ascii") as f:
            f.write("not a STEP document")
        with self.assertRaisesRegex(StepConversionError, "Could not read STEP file"):
            convert_step_to_dxf(invalid, cache_dir=self.cache)

        with mock.patch(
            "partvision.step_to_dxf._load_ocp",
            side_effect=StepConversionError("STEP input requires the optional Open CASCADE package."),
        ):
            with self.assertRaisesRegex(StepConversionError, "optional Open CASCADE"):
                convert_step_to_dxf(self.step, cache_dir=os.path.join(self.cache, "missing"))

    def test_invalid_projection_vectors_are_rejected(self):
        with self.assertRaisesRegex(StepConversionError, "must not be parallel"):
            convert_step_to_dxf(
                self.step,
                view_direction=(0, 0, 1),
                view_up=(0, 0, 2),
                cache_dir=self.cache,
            )


class TestExistingDrawingWorkflows(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_existing_dxf_and_json_loaders_remain_available(self):
        import ezdxf

        dxf_path = os.path.join(self.tmp.name, "plate.dxf")
        doc = ezdxf.new("R2010")
        doc.header["$INSUNITS"] = 4
        msp = doc.modelspace()
        corners = [(0, 0), (100, 0), (90, 50), (0, 50)]
        for start, end in zip(corners, corners[1:] + corners[:1]):
            msp.add_line(start, end)
        msp.add_circle((25, 25), 5)
        doc.saveas(dxf_path)
        dxf_model, _, dxf_info = drawing.load(dxf_path)
        self.assertEqual(dxf_info["source"], "dxf")
        self.assertAlmostEqual(np.ptp(dxf_model["outline"]["pts"][:, 0]), 100.0, delta=0.1)
        self.assertEqual(sum(f["kind"] == "hole" for f in dxf_model["features"]), 1)

        json_path = os.path.join(self.tmp.name, "plate.json")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump({"outline": {"type": "rect", "length": 100, "width": 50},
                       "holes": [{"id": "H1", "x": 25, "y": 25, "d": 10}]}, f)
        json_model, _, json_info = drawing.load(json_path)
        self.assertEqual(json_info["source"], "json spec")
        self.assertAlmostEqual(np.ptp(json_model["outline"]["pts"][:, 0]), 100.0)
        self.assertEqual(json_model["features"][0]["id"], "H1")

    def test_batch_discovery_includes_step_dxf_and_json(self):
        for name in ("part.dxf", "part.json", "part.step", "part.stp", "ignore.txt"):
            with open(os.path.join(self.tmp.name, name), "w", encoding="utf-8") as f:
                f.write("")
        extensions = set(config.C["matching"]["drawing_extensions"])
        found = batch._find([self.tmp.name], extensions)
        self.assertEqual({os.path.splitext(path)[1] for path in found},
                         {".dxf", ".json", ".step", ".stp"})

    def test_image_only_inspection_does_not_load_ocp(self):
        photo_path = os.path.join(self.tmp.name, "photo.png")
        image = np.full((300, 400), 220, np.uint8)
        cv2.rectangle(image, (80, 60), (320, 240), 80, -1)
        self.assertTrue(cv2.imwrite(photo_path, image))
        with mock.patch("partvision.step_to_dxf._load_ocp",
                        side_effect=AssertionError("image-only path attempted to load OCP")):
            report = api.inspect(photo_path)
        self.assertNotIn("drawing", report.data)


if __name__ == "__main__":
    unittest.main()
