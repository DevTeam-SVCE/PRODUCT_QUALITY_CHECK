"""Units of the two-model workflow that need no photo: pattern maths, identification screen + ambiguity,
product models, the engine report contract, the dataset runner's labels and evidence."""
import csv
import json
import math
import os
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from partvision import config, matching, products, report_contract  # noqa: E402
from partvision.drawing_check import pattern  # noqa: E402

FIXTURES = os.path.join(ROOT, "backend", "tests", "fixtures", "qc_reports")


def circle(n=360, r=50.0, c=(0.0, 0.0)):
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.c_[c[0] + r * np.cos(a), c[1] + r * np.sin(a)], np.c_[np.cos(a), np.sin(a)]


class OutlineDatumTest(unittest.TestCase):
    """The outline is measured only along its normals: the datum fit must recover a full shift (a point-to-point
    fit sees half of it on a round outline)."""

    def test_shift_of_a_round_outline_is_recovered_in_full(self):
        p, n = circle()
        shift = np.array([0.9, -0.3])
        offsets = n @ shift  # the edge moved by `shift`: seen along each normal only
        c, t, theta, sigma, rms = pattern.outline_datum(p, n, offsets)
        np.testing.assert_allclose(t, shift, atol=1e-9)
        self.assertAlmostEqual(theta, 0.0, places=9)
        self.assertAlmostEqual(sigma, 0.0, places=9)
        self.assertLess(rms, 1e-9)

    def test_scale_of_the_outline(self):
        p, n = circle(r=40.0)
        c, t, theta, sigma, _ = pattern.outline_datum(p, n, np.full(len(p), 0.4))  # +0.4 mm all round
        self.assertAlmostEqual(sigma, 0.01, places=9)  # 0.4 / 40
        np.testing.assert_allclose(t, [0, 0], atol=1e-9)

    def test_to_datum_inverts_the_datum_motion(self):
        c, t, theta, sigma = np.array([10.0, 5.0]), np.array([0.3, -0.2]), 0.01, 0.002
        p = np.array([[30.0, 5.0], [10.0, 40.0]])
        ct, st = math.cos(theta), math.sin(theta)
        moved = (p - c) @ np.array([[ct, -st], [st, ct]]).T * (1 + sigma) + c + t
        np.testing.assert_allclose(pattern.to_datum(moved, c, t, theta, sigma), p, atol=1e-12)


class SpacingTest(unittest.TestCase):
    def holes(self, moved=0.0):
        pts = [(0, 0), (40, 0), (40, 30), (0, 30)]
        return [dict(id=f"H{i + 1}", nominal=pts[i], measured=(pts[i][0] + (moved if i == 1 else 0.0), pts[i][1]),
                     pos_tol=0.5, pos_tol_source="drawing_spec") for i in range(4)]

    def test_exact_pattern_is_ok(self):
        s = pattern.spacing(self.holes(), u_pos=0.05)
        self.assertEqual((s["status"], s["pairs_checked"], s["counts"]["OK"]), ("OK", 6, 6))

    def test_one_moved_hole_shows_in_its_distances(self):
        s = pattern.spacing(self.holes(moved=1.2), u_pos=0.05)
        self.assertEqual(s["status"], "DEVIATES")
        self.assertIn("H1-H2", [p["pair"] for p in s["flagged"]])
        self.assertAlmostEqual(s["worst"]["deviation_mm"], 1.2, places=3)

    def test_close_to_the_limit_cannot_be_verified(self):
        s = pattern.spacing(self.holes(moved=0.5), u_pos=0.1)
        self.assertEqual(s["status"], "CAN'T VERIFY")

    def test_positioned_holes_skip_missing_recess_and_parallax(self):
        res = [dict(id="H1", kind="hole", status="OK", nominal=dict(x=0, y=0), measured=dict(x=0, y=0), pos_tol_mm=0.5),
               dict(id="H2", kind="hole", status="MISSING", nominal=dict(x=1, y=0), measured={}, pos_tol_mm=0.5),
               dict(id="H3", kind="hole", status="OK", nominal=dict(x=2, y=0), measured=dict(x=2, y=0), pos_tol_mm=0.5),
               dict(id="H4", kind="hole", status="OK", nominal=dict(x=3, y=0), measured=dict(x=3, y=0), pos_tol_mm=0.5,
                    note="parallax: size only")]
        self.assertEqual([h["id"] for h in pattern.positioned_holes(res, recess={"H3"})], ["H1"])


class IdentificationTest(unittest.TestCase):
    def setUp(self):
        config.load()

    def test_shape_screen_prunes_only_after_a_clear_match(self):
        # distances measured on the repository photos (square photo5 / circular photo1): far apart
        self.assertEqual(matching.prune({"box_front": 0.014, "box_rear": 0.024, "circ_top": 3.229, "circ_rear": 3.23}),
                         {"circ_top", "circ_rear"})
        # photo8: a poor silhouette matches nothing clearly -> nothing is ruled out
        self.assertEqual(matching.prune({"a": 1.611, "b": 1.612, "c": 1.624, "d": 1.628}), set())
        # front and rear faces of one part share the outline: never pruned against each other
        self.assertEqual(matching.prune({"front": 0.366, "rear": 0.375}), set())

    def cand(self, name, score, ok=True):
        parts = dict(detected=1.0 if ok else 0.2, hole_coverage=0.9 if ok else 0.1, explained_by_drawing=5,
                     photo_holes_on_part=5)
        return matching.Candidate(name, score, parts, None, False)

    def test_close_acceptable_runner_up_is_ambiguous(self):
        m = matching.Match("p", candidates=[self.cand("a.dxf", 0.90), self.cand("b.dxf", 0.88)])
        m.winner, m.best = m.candidates[0], m.candidates[0]
        self.assertTrue(m.ambiguous)
        self.assertEqual(m.status, "ambiguous")

    def test_clear_margin_or_unacceptable_runner_up_is_identified(self):
        m = matching.Match("p", candidates=[self.cand("a.dxf", 0.90), self.cand("b.dxf", 0.70)])
        m.winner = m.candidates[0]
        self.assertEqual(m.status, "identified")
        m = matching.Match("p", candidates=[self.cand("a.dxf", 0.90), self.cand("b.dxf", 0.89, ok=False)])
        m.winner = m.candidates[0]
        self.assertEqual(m.status, "identified")  # the runner-up fails the acceptance rule: not a contender

    def test_no_winner_is_not_identified(self):
        self.assertEqual(matching.Match("p").status, "not_identified")


class ProductModelsTest(unittest.TestCase):
    def test_every_library_drawing_belongs_to_one_of_the_two_models(self):
        names = sorted(f for f in os.listdir(os.path.join(ROOT, "dxf_files")) if f.endswith(".dxf"))
        self.assertEqual(names, ["box_front.dxf", "box_rear.dxf", "circular_rear.dxf", "circular_top.dxf"])
        got = {n: products.product_of(n)["model"] for n in names}
        self.assertEqual(got, {"box_front.dxf": "square", "box_rear.dxf": "square",
                               "circular_rear.dxf": "circular", "circular_top.dxf": "circular"})
        self.assertIsNone(products.product_of("other.dxf"))
        self.assertEqual(products.product_of("/any/path/BOX_FRONT.dxf")["label"], "Square model")

    def test_a_drawing_under_two_models_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "m.json")
            json.dump({"schema": products.SCHEMA, "models": {"a": {"drawings": {"x.dxf": "f"}},
                                                             "b": {"drawings": {"X.dxf": "g"}}}}, open(p, "w"))
            with self.assertRaises(products.ProductModelsError):
                products.load(p)


class ReportContractTest(unittest.TestCase):
    def test_stored_engine_reports_satisfy_the_contract(self):
        for name in sorted(os.listdir(FIXTURES)):
            rep = json.load(open(os.path.join(FIXTURES, name)))
            rep.setdefault("profile", "drawing")  # the fixtures keep only what the QC rules read
            self.assertEqual(report_contract.check(rep), [], name)

    def test_problems_are_named(self):
        bad = {"profile": "drawing", "drawing": {"registration": {"px_per_mm": 3.0, "mirror": "no"},
                                                 "results": [{"id": "H1", "status": "FINE", "tol_source": "guess"}]}}
        problems = " | ".join(report_contract.check(bad))
        for text in ("mirror is not a boolean", "status 'FINE' unknown", "tol_source 'guess' unknown"):
            self.assertIn(text, problems)
        self.assertEqual(report_contract.check({"profile": "inspect"}), [])


class DatasetLabelsTest(unittest.TestCase):
    def test_labels_from_folder_names(self):
        from partvision import dataset
        g = dataset.guess_labels(os.path.join("WhatsApp", "circular", "missing_hole_extra", "IMG-1.jpg"))
        self.assertEqual((g["model"], g["source"]), ("circular", "whatsapp"))
        self.assertEqual(g["expected_defects"], "missing_hole;extra_hole")
        g = dataset.guess_labels(os.path.join("gemini", "square_good.png"))
        self.assertEqual((g["model"], g["source"], g["expected_defects"]), ("square", "ai_generated", "none"))

    def test_manifest_is_validated(self):
        from partvision import dataset
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "manifest.csv"), "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(dataset.MANIFEST_COLUMNS)
                w.writerow(["a.jpg", "square", "", "real_photo", "PASS", "missing_hole", ""])
                w.writerow(["b.jpg", "hexagon", "", "camera", "GOOD", "dent", ""])
            entries, problems = dataset.load_manifest(tmp)
        self.assertEqual(entries["a.jpg"]["model"], "square")
        joined = " | ".join(problems)
        for text in ("model 'hexagon'", "source 'camera'", "expected_verdict 'GOOD'", "expected defect 'dent'"):
            self.assertIn(text, joined)

    def test_evidence_and_comparison(self):
        from partvision import dataset
        rep = {"drawing": {"registration": {"mirror": False}, "results": [
            dict(id="H1", kind="hole", status="MISSING", dimension_check="MISSING"),
            dict(id="H2", kind="hole", status="DETECTED", dimension_check="DEVIATES", position_dev_mm=0.1,
                 diameter_dev_mm=1.1, tol_mm=0.5, pos_tol_mm=0.5),
            dict(id="U1", kind="unknown", status="UNKNOWN", dimension_check="UNKNOWN")]}}
        found = dataset.evidence(rep, {"status": "identified"})
        self.assertEqual(found, {"missing_hole", "wrong_size_hole", "extra_hole"})
        out = {"evidence": sorted(found), "product_model": {"model": "circular"}, "identification": "identified",
               "verdict": "REJECT", "drawing": "circular_top.dxf"}
        c = dataset.compare({"model": "circular", "face": "circular_top.dxf", "expected_verdict": "REJECT",
                             "expected_defects": "missing_hole;misplaced_hole"}, out)
        self.assertEqual((c["model_correct"], c["face_correct"], c["verdict_correct"]), (True, True, True))
        self.assertEqual(c["defects"], {"missing_hole": True, "misplaced_hole": False})
        self.assertEqual(c["unexpected_findings"], ["extra_hole", "wrong_size_hole"])

    def test_missing_input_folder_is_not_an_error_and_output_inside_input_is_refused(self):
        from partvision import dataset
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(dataset.run(os.path.join(tmp, "Input Images"), os.path.join(tmp, "out"),
                                          log=lambda *a: None))
            os.makedirs(os.path.join(tmp, "in"))
            with self.assertRaises(SystemExit):
                dataset.run(os.path.join(tmp, "in"), os.path.join(tmp, "in", "out"), log=lambda *a: None)


if __name__ == "__main__":
    unittest.main()
