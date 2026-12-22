"""partvision.validation: confusion matrices, per-defect TP/FP/FN and the verdict safety table, on hand-made
dataset results (the counts are checked by hand, nothing comes from the engine)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from partvision import validation as V  # noqa: E402


def r(file, *, sha, model, face, defects, verdict, drawing, pmodel, evidence, source="real_photo",
      expected_verdict="", ident="identified"):
    return {"file": file, "sha256": sha, "verdict": verdict, "drawing": drawing, "identification": ident,
            "product_model": {"model": pmodel} if pmodel else None, "evidence": evidence,
            "labels": {"model": model, "face": face, "source": source, "expected_defects": defects,
                       "expected_verdict": expected_verdict}}


RESULTS = [
    r("good1", sha="a", model="circular", face="top.dxf", defects="none", verdict="NEEDS_REVIEW",
      drawing="top.dxf", pmodel="circular", evidence=[]),
    r("good1_copy", sha="a", model="circular", face="top.dxf", defects="none", verdict="NEEDS_REVIEW",
      drawing="top.dxf", pmodel="circular", evidence=[]),
    r("good2", sha="b", model="square", face="front.dxf", defects="none", verdict="REJECT",
      drawing="rear.dxf", pmodel="square", evidence=["missing_hole"]),
    r("bore", sha="c", model="circular", face="top.dxf", defects="wrong_size_hole", verdict="REJECT",
      drawing="top.dxf", pmodel="circular", evidence=["wrong_size_hole"], expected_verdict="REJECT"),
    r("window", sha="d", model="square", face="rear.dxf", defects="wrong_size_opening", verdict="NEEDS_REVIEW",
      drawing="rear.dxf", pmodel="square", evidence=[]),
    r("unnamed", sha="e", model="square", face="front.dxf", defects="", verdict="PASS",
      drawing="front.dxf", pmodel="square", evidence=[], expected_verdict="REJECT"),
    r("other", sha="f", model="unknown", face="", defects="", verdict="NEEDS_REVIEW",
      drawing=None, pmodel=None, evidence=["wrong_part"], ident="not_identified"),
    r("ai", sha="g", model="", face="", defects="", verdict="REJECT", drawing="top.dxf", pmodel="circular",
      evidence=[], source="ai_generated"),
]


def test_prf_handles_empty_denominators():
    assert V.prf(0, 0, 0) == {"tp": 0, "fp": 0, "fn": 0, "precision": None, "recall": None, "f1": None}
    assert V.prf(2, 2, 0)["precision"] == 0.5 and V.prf(2, 2, 0)["recall"] == 1.0
    assert V.prf(2, 2, 0)["f1"] == round(2 * 0.5 * 1.0 / 1.5, 4)


def test_duplicates_are_counted_once():
    uniq, dups = V.unique_images(RESULTS)
    assert [d["file"] for d in dups] == ["good1_copy"] and dups[0]["same_as"] == "good1"
    assert len(uniq) == len(RESULTS) - 1


def test_identification_confusion_matrix():
    m = V.compute({"results": RESULTS})["groups"]["unique_images"]["real"]
    c = m["identification_drawing"]
    # good1 ok, good2 front->rear wrong, bore ok, window ok, unnamed ok, other: not a library part -> not identified ok
    assert (c["correct"], c["total"]) == (5, 6)
    assert c["matrix"]["front.dxf"] == {"rear.dxf": 1, "front.dxf": 1}
    assert c["matrix"][V.NOT_A_LIBRARY_PART] == {V.NOT_IDENTIFIED: 1}
    assert m["identification_model"]["correct"] == 6  # the unknown part counts as correct (model 'unknown')


def test_defect_metrics_count_tp_fp_fn_per_defect():
    d = V.compute({"results": RESULTS})["groups"]["unique_images"]["real"]["defects"]
    assert d["images"] == 4  # good1, good2, bore, window (unnamed and other have no defect label)
    assert d["per_defect"]["wrong_size_hole"] == V.prf(1, 0, 0)
    assert d["per_defect"]["wrong_size_opening"] == V.prf(0, 0, 1)
    assert d["per_defect"]["missing_hole"] == V.prf(0, 1, 0)
    assert d["micro"] == V.prf(1, 1, 1)
    assert d["excluded_defective_without_named_defect"] == ["unnamed"]
    assert d["false_findings"] == [{"file": "good2", "found": ["missing_hole"]}]


def test_verdict_table_flags_false_pass_and_false_reject():
    v = V.compute({"results": RESULTS})["groups"]["unique_images"]["real"]["verdicts"]
    assert v["false_pass"] == ["unnamed"]  # a defective part that passed: the critical failure
    assert v["false_reject"] == ["good2"]
    assert v["defective_rejected"] == ["bore"] and v["defective_escalated_to_review"] == ["window"]
    assert v["table"]["good"] == {"NEEDS_REVIEW": 1, "REJECT": 1}
    assert v["false_pass_rate"] == round(1 / 3, 4)


def test_synthetic_sources_are_kept_apart_and_leakage_is_stated():
    m = V.compute({"results": RESULTS})
    assert set(m["groups"]["all_images"]) == {"real", "synthetic"}
    assert m["groups"]["all_images"]["synthetic"]["images"] == 1
    assert "no held-out set" in m["leakage"]
    assert "Held-out" in V.compute({"results": RESULTS}, held_out=True)["leakage"]
    assert "false PASS" in V.markdown(m)
