"""Overall QC verdict, tolerance sources and scale sources (partvision_backend/qc.py).

Uses real engine reports (backend/tests/fixtures/qc_reports: the benchmark photos with their drawings, the same
photo with a wrong drawing, and a stored report from before tolerance tagging). Where a rule needs a case the
real photos do not contain (every feature OK, approved tolerances), the real report is modified explicitly and
the test says so.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from backend.partvision_backend import qc

FIXTURES = Path(__file__).parent / "fixtures" / "qc_reports"
ROOT = Path(__file__).resolve().parents[2]


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


VALIDATED_CAPTURE = {"mm_per_px": 0.33, "lens_calibrated": True, "lens": "calibrated", "part_height_mm": 0.0,
                     "manual": False, "failing_checks_at_capture": [], "session_id": "s", "capture_id": "c"}


def scale(source, report, **capture):
    """The scale dict the API builds for this source."""
    options, cap = {}, None
    if source == qc.SCALE_CAPTURE:
        cap = {**VALIDATED_CAPTURE, **capture}
    elif source == qc.SCALE_MANUAL:
        options = {"mm_per_px": 0.33}
    _, info = qc.resolve_scale(options, has_drawing=source != qc.SCALE_NONE, capture=cap, capture_reference=None)
    return qc.finish_scale(info, report)


def all_ok(report, tol_source="drawing_spec"):
    """Explicit modification of a real report: every feature measured OK, tolerances with tol_source."""
    rep = copy.deepcopy(report)
    for r in rep["drawing"]["results"]:
        r.update(status="OK", dimension_check="OK", tol_source=tol_source, pos_tol_source=tol_source)
    return rep


class TestVerdictOnRealReports(unittest.TestCase):
    def evaluate(self, report, source=qc.SCALE_CAPTURE, has_drawing=True, **capture):
        return qc.evaluate(report, has_drawing=has_drawing, scale=scale(source, report, **capture))

    def test_real_benchmark_photos_never_pass(self):
        # unmodified photos with their drawings: DXF drawings carry no tolerances (default_experimental) and
        # several features are only DETECTED -> never PASS, even with a validated capture scale
        for name in ("photo1", "photo2", "photo3", "photo4", "photo5", "photo6", "photo7", "photo8"):
            with self.subTest(photo=name):
                rep = load(name)
                self.assertTrue(rep["alignment_assessment"]["reliable"])
                v = self.evaluate(rep)
                self.assertIn(v["verdict"], (qc.NEEDS_REVIEW, qc.REJECT))
                self.assertNotEqual(v["verdict"], qc.PASS)
                self.assertEqual(v["rule_version"], qc.RULE_VERSION)
                self.assertTrue(v["reasons"])

    def test_confirmed_missing_feature_rejects(self):
        v = self.evaluate(load("photo1"))  # H17: MISSING, dimension_check MISSING, alignment reliable
        self.assertEqual(v["verdict"], qc.REJECT)
        defects = [f for f in v["features"] if f["qc_status"] == qc.F_CONFIRMED_DEFECT]
        self.assertEqual([f["feature_id"] for f in defects], ["H17"])
        self.assertTrue(any(r.startswith("H17:") for r in v["reasons"]))

    def test_wrong_drawing_with_many_missing_features_is_not_rejected(self):
        # the same photo checked against a drawing of a different part: 15 MISSING + 3 DEVIATES, but the
        # engine's own match acceptance rule says the alignment is unreliable -> NEEDS_REVIEW, not REJECT
        rep = load("photo3_wrong_drawing")
        self.assertFalse(rep["alignment_assessment"]["reliable"])
        self.assertGreaterEqual(rep["drawing"]["status_counts"]["MISSING"], 10)
        v = self.evaluate(rep)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertNotIn(qc.F_CONFIRMED_DEFECT, v["feature_counts"])
        self.assertTrue(any("alignment not reliable" in r for r in v["reasons"]))

    def test_detected_alone_never_passes(self):
        rep = all_ok(load("photo8"))
        for r in rep["drawing"]["results"]:
            r.update(status="DETECTED", dimension_check="CAN'T VERIFY")
        v = self.evaluate(rep)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertEqual(set(v["feature_counts"]), {qc.F_NEEDS_REVIEW})

    def test_one_detected_feature_blocks_pass(self):
        rep = all_ok(load("photo8"))
        rep["drawing"]["results"][3].update(status="DETECTED", dimension_check="UNCERTAIN")
        self.assertEqual(self.evaluate(rep)["verdict"], qc.NEEDS_REVIEW)

    def test_positive_control_everything_verified_passes(self):
        # PASS must stay reachable: all features OK within tolerances stated in the drawing, reliable alignment,
        # validated capture calibration
        v = self.evaluate(all_ok(load("photo8")))
        self.assertEqual(v["verdict"], qc.PASS, v["reasons"])
        self.assertEqual(set(v["feature_counts"]), {qc.F_VERIFIED})

    def test_default_tolerance_never_passes(self):
        v = self.evaluate(all_ok(load("photo8"), tol_source="default"))
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertEqual(set(v["feature_counts"]), {qc.F_NOT_CONFIGURED})
        self.assertTrue(all(f["tolerance_source"] == qc.TOL_DEFAULT for f in v["features"]))

    def test_engineer_override_is_identified_and_not_approved(self):
        v = self.evaluate(all_ok(load("photo8"), tol_source="request"))
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertTrue(all(f["tolerance_source"] == qc.TOL_ENGINEER_OVERRIDE for f in v["features"]))

    def test_legacy_report_without_tolerance_sources_never_passes(self):
        rep = all_ok(load("legacy_stored_report"))
        for r in rep["drawing"]["results"]:
            r.pop("tol_source", None)
            r.pop("pos_tol_source", None)
        v = self.evaluate(rep)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)  # no tolerance source and no alignment assessment
        self.assertFalse(v["alignment"]["reliable"])

    def test_manual_scale_never_passes(self):
        rep = all_ok(load("photo8"))
        v = self.evaluate(rep, source=qc.SCALE_MANUAL)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertTrue(any("manual_entry" in r for r in v["reasons"]))

    def test_drawing_fitted_scale_never_passes(self):
        rep = all_ok(load("photo8"))
        v = self.evaluate(rep, source=qc.SCALE_DRAWING_FIT)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertTrue(any("drawing_fit" in r for r in v["reasons"]))

    def test_unvalidated_capture_never_passes(self):
        rep = all_ok(load("photo8"))
        for capture in ({"lens_calibrated": False}, {"manual": True}, {"failing_checks_at_capture": ["tilt"]}):
            with self.subTest(**capture):
                self.assertEqual(self.evaluate(rep, **capture)["verdict"], qc.NEEDS_REVIEW)

    def test_photo_only_is_detection_only(self):
        v = qc.evaluate({"holes": [], "dims_px": {"outer_d": 300}}, has_drawing=False,
                        scale=scale(qc.SCALE_NONE, {}))
        self.assertEqual(v["verdict"], qc.DETECTION_ONLY)
        # even with a scale, a photo without a drawing is detection only
        v = qc.evaluate({"mm_per_px": 0.3}, has_drawing=False, scale=scale(qc.SCALE_MANUAL, {"mm_per_px": 0.3}))
        self.assertEqual(v["verdict"], qc.DETECTION_ONLY)

    def test_confirmed_deviation_rejects_only_with_approved_tolerance_and_scale(self):
        rep = all_ok(load("photo8"))
        hole = next(r for r in rep["drawing"]["results"] if r.get("kind") == "hole")
        hole.update(status="DETECTED", dimension_check="DEVIATES")  # present but outside the dimensional tolerance
        self.assertEqual(self.evaluate(rep)["verdict"], qc.REJECT)
        self.assertEqual(self.evaluate(rep, source=qc.SCALE_MANUAL)["verdict"], qc.NEEDS_REVIEW)
        hole.update(tol_source="default")
        v = self.evaluate(rep)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)  # deviation against a tolerance nobody approved

    def test_unvalidated_capture_cannot_confirm_a_dimensional_defect(self):
        rep = all_ok(load("photo8"))
        hole = next(r for r in rep["drawing"]["results"] if r.get("kind") == "hole")
        hole.update(status="DETECTED", dimension_check="DEVIATES")

        for capture in ({"lens_calibrated": False}, {"manual": True}, {"failing_checks_at_capture": ["tilt"]}):
            with self.subTest(**capture):
                verdict = self.evaluate(rep, **capture)
                self.assertEqual(verdict["verdict"], qc.NEEDS_REVIEW)
                self.assertNotIn(qc.F_CONFIRMED_DEFECT, verdict["feature_counts"])
                self.assertEqual(sum(verdict["feature_counts"].values()), len(verdict["features"]))

    def test_uncertain_evidence_needs_review(self):
        rep = all_ok(load("photo8"))
        rep["drawing"]["results"][0].update(status="DEVIATES", dimension_check="UNCERTAIN")
        rep["drawing"]["results"][1].update(status="MISSING", dimension_check="UNCERTAIN")
        v = self.evaluate(rep)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertNotIn(qc.F_CONFIRMED_DEFECT, v["feature_counts"])

    def test_weak_alignment_blocks_reject_and_pass(self):
        rep = load("photo1")
        rep["alignment_assessment"] = dict(rep["alignment_assessment"], reliable=False,
                                           failed_criteria=["score 0.50 < 0.65"])
        self.assertEqual(self.evaluate(rep)["verdict"], qc.NEEDS_REVIEW)
        ok = all_ok(load("photo8"))
        ok.pop("alignment_assessment")
        self.assertEqual(self.evaluate(ok)["verdict"], qc.NEEDS_REVIEW)

    def test_unexpected_features_need_review(self):
        rep = all_ok(load("photo8"))
        rep["drawing"]["results"].append({"id": "U1", "status": "UNKNOWN"})
        v = self.evaluate(rep)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertEqual(v["feature_counts"][qc.F_UNEXPECTED], 1)


class TestScaleSources(unittest.TestCase):
    def test_capture_scale_used_when_verified(self):
        mm, info = qc.resolve_scale({}, True, dict(VALIDATED_CAPTURE), None)
        self.assertEqual((mm, info["source"], info["validated"]), (0.33, qc.SCALE_CAPTURE, True))
        mm, info = qc.resolve_scale({"mm_per_px": 0.33}, True, dict(VALIDATED_CAPTURE), None)
        self.assertEqual(info["source"], qc.SCALE_CAPTURE)

    def test_edited_capture_scale_is_manual_entry(self):
        mm, info = qc.resolve_scale({"mm_per_px": 0.34}, True, dict(VALIDATED_CAPTURE), None)
        self.assertEqual((mm, info["source"], info["validated"]), (0.34, qc.SCALE_MANUAL, False))
        self.assertTrue(any("differs from the capture" in i for i in info["issues"]))

    def test_unverified_capture_reference_is_not_capture_calibration(self):
        ref = {"session_id": "s", "capture_id": "c", "reason": "the uploaded image is not that capture's image"}
        mm, info = qc.resolve_scale({"mm_per_px": 0.33}, True, None, ref)
        self.assertEqual(info["source"], qc.SCALE_MANUAL)
        self.assertFalse(info["capture"]["verified"])

    def test_other_sources(self):
        self.assertEqual(qc.resolve_scale({"known_mm": ["outer_d=100"]}, False, None, None)[1]["source"], qc.SCALE_MANUAL)
        self.assertEqual(qc.resolve_scale({}, True, None, None)[1]["source"], qc.SCALE_DRAWING_FIT)
        self.assertEqual(qc.resolve_scale({}, False, None, None)[1]["source"], qc.SCALE_NONE)

    def test_drawing_fit_reports_the_fitted_scale_and_units(self):
        rep = load("photo8")
        s = qc.finish_scale(qc.resolve_scale({}, True, None, None)[1], rep)
        self.assertAlmostEqual(s["mm_per_px"], 1 / rep["drawing"]["registration"]["px_per_mm"])
        self.assertEqual(s["units"]["feature_results"], "mm (drawing coordinates)")
        none = qc.finish_scale(qc.resolve_scale({}, False, None, None)[1], {"dims_px": {"a": 1}})
        self.assertFalse(none["units"]["image_dims_mm_available"])
        self.assertIsNone(none["mm_per_px"])


class TestEngineToleranceSources(unittest.TestCase):
    """The engine tags where each feature's tolerance came from (partvision/drawing.py)."""

    def test_dxf_without_tolerances_is_default(self):
        from partvision import drawing as dwg

        model = dwg.load(ROOT / "dxf_files" / "circular_top.dxf")[0]
        self.assertEqual({f["tol_source"] for f in model["features"]}, {"default"})
        self.assertEqual(model["outline"]["tol_source"], "default")
        model = dwg.load(ROOT / "dxf_files" / "circular_top.dxf", 0.2)[0]
        self.assertEqual({(f["tol"], f["tol_source"]) for f in model["features"]}, {(0.2, "request")})

    def test_json_spec_tolerances_are_drawing_spec(self):
        from partvision import drawing as dwg

        spec = {"outline": {"type": "rect", "length": 90, "width": 56},
                "holes": [{"id": "H1", "x": 10, "y": 10, "d": 5, "tol": 0.1, "pos_tol": 0.15},
                          {"id": "H2", "x": 30, "y": 10, "d": 5}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.json"
            path.write_text(json.dumps(spec))
            model = dwg.load(path)[0]
            by_id = {f["id"]: f for f in model["features"]}
            self.assertEqual((by_id["H1"]["tol_source"], by_id["H1"]["pos_tol_source"]), ("drawing_spec", "drawing_spec"))
            self.assertEqual(by_id["H2"]["tol_source"], "default")
            path.write_text(json.dumps({**spec, "tolerance": 0.25}))
            model = dwg.load(path, 0.5)[0]
            by_id = {f["id"]: f for f in model["features"]}
            self.assertEqual((by_id["H2"]["tol"], by_id["H2"]["tol_source"]), (0.25, "drawing_spec"))
            self.assertEqual(model["outline"]["tol_source"], "drawing_spec")

    def test_tolerance_source_mapping(self):
        self.assertEqual(qc.tolerance_source("drawing_spec"), qc.TOL_DRAWING_SPEC)
        self.assertEqual(qc.tolerance_source("request"), qc.TOL_ENGINEER_OVERRIDE)
        self.assertEqual(qc.tolerance_source("default"), qc.TOL_DEFAULT)
        self.assertEqual(qc.tolerance_source(None), qc.TOL_DEFAULT)
        self.assertEqual(qc.feature_tolerance_source({"tol_source": "drawing_spec", "pos_tol_source": "default"}),
                         qc.TOL_DEFAULT)


if __name__ == "__main__":
    unittest.main()
