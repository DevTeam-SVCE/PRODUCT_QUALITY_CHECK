"""QC rules added in qc-verdict-2026-12-09.1 (partvision/qc.py, shared by the API and the CLI):

- the comparison itself in doubt (mirror image, two alignments almost equal, ambiguous identification) blocks every
  confirmation and PASS: features become NEEDS_REVIEW, never CONFIRMED_DEFECT or VERIFIED;
- pattern-level results (SPACING / PATTERN) are judged like features; not measurable -> NEEDS_REVIEW;
- every verdict lists where its tolerances came from.

Real engine reports (fixtures/qc_reports), explicitly modified where a case is needed, as in test_qc_verdict."""
import copy
import unittest

from backend.partvision_backend import qc
from backend.tests.test_qc_verdict import all_ok, load, scale


def with_registration(report, **reg):
    rep = copy.deepcopy(report)
    rep["drawing"]["registration"].update(reg)
    return rep


def add_pattern(report, fid, status, tol_source="drawing_spec", note="pattern note"):
    rep = copy.deepcopy(report)
    rep["drawing"]["results"].append(dict(id=fid, kind="pattern", status=status, dimension_check=status,
                                          note=note, tol_mm=0.5, pos_tol_mm=0.5, tol_source=tol_source,
                                          pos_tol_source=tol_source))
    return rep


class TestComparisonDoubts(unittest.TestCase):
    def evaluate(self, report, identification=None):
        return qc.evaluate(report, has_drawing=True, scale=scale(qc.SCALE_CAPTURE, report),
                           identification=identification)

    def test_positive_control_still_passes(self):
        v = self.evaluate(all_ok(load("photo1")))
        self.assertEqual(v["verdict"], qc.PASS)
        self.assertEqual(v["comparison_doubts"], [])
        self.assertEqual(v["tolerances"]["not_approved"], [])

    def test_mirror_image_blocks_pass(self):
        v = self.evaluate(with_registration(all_ok(load("photo1")), mirror=True))
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertTrue(any("MIRROR" in r for r in v["reasons"]))
        self.assertFalse(any(f["qc_status"] == qc.F_VERIFIED for f in v["features"]))

    def test_mirror_image_blocks_a_confirmed_missing_feature(self):
        real = load("photo1")  # H17 MISSING with reliable alignment: REJECT on its own
        self.assertEqual(self.evaluate(real)["verdict"], qc.REJECT)
        v = self.evaluate(with_registration(real, mirror=True))
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        h17 = next(f for f in v["features"] if f["feature_id"] == "H17")
        self.assertEqual(h17["qc_status"], qc.F_NEEDS_REVIEW)
        self.assertIn("MIRROR", h17["reason"])

    def test_ambiguous_alignment_blocks_confirmation(self):
        v = self.evaluate(with_registration(load("photo1"), alignment_ambiguous=True))
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertTrue(any("almost equally well" in d for d in v["comparison_doubts"]))

    def test_ambiguous_identification_blocks_confirmation_and_pass(self):
        ident = {"status": "ambiguous", "name": "circular_top.dxf", "margin": 0.01,
                 "runner_up": {"drawing": "circular_rear.dxf", "score": 0.9}}
        self.assertEqual(self.evaluate(load("photo1"), ident)["verdict"], qc.NEEDS_REVIEW)
        v = self.evaluate(all_ok(load("photo1")), ident)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertEqual(v["identification"]["status"], "ambiguous")
        self.assertEqual(self.evaluate(all_ok(load("photo1")), dict(ident, status="identified"))["verdict"], qc.PASS)


class TestPatternResults(unittest.TestCase):
    def evaluate(self, report):
        return qc.evaluate(report, has_drawing=True, scale=scale(qc.SCALE_CAPTURE, report))

    def test_spacing_out_of_an_approved_tolerance_rejects(self):
        v = self.evaluate(add_pattern(all_ok(load("photo1")), "SPACING", "DEVIATES"))
        self.assertEqual(v["verdict"], qc.REJECT)
        self.assertTrue(any(r.startswith("SPACING:") for r in v["reasons"]))

    def test_spacing_out_of_a_default_tolerance_is_not_confirmed(self):
        v = self.evaluate(add_pattern(all_ok(load("photo1")), "SPACING", "DEVIATES", tol_source="default"))
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        spacing = next(f for f in v["features"] if f["feature_id"] == "SPACING")
        self.assertEqual(spacing["qc_status"], qc.F_NOT_CONFIGURED)
        self.assertEqual(v["tolerances"]["not_approved"], ["SPACING"])

    def test_pattern_not_measurable_needs_review_with_its_reason(self):
        v = self.evaluate(add_pattern(all_ok(load("photo1")), "PATTERN", "NOT MEASURED",
                                      note="hole pattern vs outline not checked: needs at least 3 holes"))
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        pat = next(f for f in v["features"] if f["feature_id"] == "PATTERN")
        self.assertEqual(pat["qc_status"], qc.F_NEEDS_REVIEW)
        self.assertIn("needs at least 3 holes", pat["reason"])

    def test_pattern_close_to_the_limit_needs_review(self):
        v = self.evaluate(add_pattern(all_ok(load("photo1")), "PATTERN", "CAN'T VERIFY"))
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)


class TestToleranceSummary(unittest.TestCase):
    def test_sources_are_counted_and_unknown_features_ignored(self):
        rep = load("photo1")
        s = qc.tolerance_summary(rep["drawing"]["results"])
        judged = [r for r in rep["drawing"]["results"] if r.get("status") != "UNKNOWN"
                  and not (r.get("status") == "NOT MEASURED" and "tol_source" not in r)]  # rings: judged with their hole
        self.assertEqual(sum(s["by_source"].values()), len(judged))
        self.assertEqual(set(s["by_source"]), {qc.TOL_DEFAULT})
        self.assertIn("NAME.part.json", s["note"])
        self.assertIsNone(qc.tolerance_summary(all_ok(rep)["drawing"]["results"])["note"])

    def test_rule_version_and_required_features_text(self):
        v = qc.evaluate(load("photo1"), has_drawing=True, scale=scale(qc.SCALE_DRAWING_FIT, load("photo1")))
        self.assertEqual(v["rule_version"], "qc-verdict-2026-12-09.1")
        self.assertNotIn("no parts library", v["required_features"])
        self.assertTrue(set(qc.PUBLIC_VERDICT_KEYS) >= {"verdict", "comparison_doubts", "tolerances"})


if __name__ == "__main__":
    unittest.main()
