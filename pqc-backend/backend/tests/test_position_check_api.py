"""Positional verification and product selection through the HTTP API.

position_check (partvision/positional.py) is computed by the backend with the verdict, stored in verdict_details
and returned on read. options.library_drawing compares the photo with a parts-library drawing the user selected,
without automatic identification (also how an ambiguous identification is settled).
"""
import uuid
from pathlib import Path
from unittest import mock

from backend.partvision_backend import drawing_library
from backend.partvision_backend.api.v1 import API_V1_PREFIX
from backend.partvision_backend.db.models import Inspection
from backend.partvision_backend.settings import Settings
from backend.tests.test_inspection_submission import DXF_BYTES, JPEG_BYTES
from backend.tests import test_qc_api  # the harness (not imported by name: pytest would collect it twice)


class PositionCheckApi(test_qc_api.TestQcApi):
    def setUp(self):
        super().setUp()
        self.library = self.root / "library"
        self.library.mkdir()
        (self.library / "box_rear.dxf").write_bytes(DXF_BYTES)
        (self.library / "circular_top.dxf").write_bytes(DXF_BYTES + b"\n999\nsecond\n")
        self.settings = Settings(_env_file=None, max_image_upload_bytes=4096, max_drawing_upload_bytes=4096,
                                 max_image_pixels=40, supported_image_extensions=".jpg,.jpeg,.png",
                                 supported_drawing_extensions=".dxf,.json", drawing_library_dir=str(self.library),
                                 data_dir=str(self.root / "data"))
        self.drawings_seen = []
        original = self.fake_engine

        async def recording_engine(image_path, drawing_path, options, staging_root, **kw):
            self.drawings_seen.append(Path(drawing_path) if drawing_path else None)
            return await original(image_path, drawing_path, options, staging_root, **kw)

        patcher = mock.patch("backend.partvision_backend.api.v1.inspections.process_inspection", new=recording_engine)
        patcher.start()
        self.addCleanup(patcher.stop)

    def choose(self, data):
        files = {"image": ("part.jpg", JPEG_BYTES, "image/jpeg")}
        return self.request("POST", f"{API_V1_PREFIX}/inspections", files=files, data=data)

    def test_position_check_is_returned_stored_and_read_back(self):
        response = self.submit()
        self.assertEqual(response.status_code, 200, response.text)
        pc = response.json()["verdict"]["position_check"]
        # photo1 fixture: H17 not found where the drawing places it, on a reliable alignment
        self.assertEqual(pc["result"], "MISMATCH")
        self.assertIn("H17", [d["feature_id"] for d in pc["defects"] if d["problem"] == "missing"])
        self.assertEqual(pc["totals"]["expected"], pc["by_kind"]["hole"]["expected"] + sum(
            v["expected"] for k, v in pc["by_kind"].items() if k != "hole"))
        self.assertEqual(pc["totals"]["missing"], 1)
        inspection_id = response.json()["inspection_id"]
        status = self.request("GET", f"{API_V1_PREFIX}/inspections/{inspection_id}").json()
        self.assertEqual(status["verdict"]["position_check"], pc)
        with self.factory() as session:
            stored = session.get(Inspection, uuid.UUID(inspection_id)).verdict_details["verdict"]["position_check"]
        self.assertEqual(stored["result"], "MISMATCH")

    def test_history_list_shows_the_same_positional_result(self):
        response = self.submit()
        pc = response.json()["verdict"]["position_check"]
        listed = self.request("GET", f"{API_V1_PREFIX}/inspections").json()["inspections"]
        item = next(i for i in listed if i["inspection_id"] == response.json()["inspection_id"])
        self.assertEqual(item["position"]["result"], pc["result"])
        self.assertEqual(item["position"]["position_pct"], pc["totals"]["position_pct"])
        for k in ("expected", "correct", "misplaced", "missing", "extra", "uncertain", "not_checked"):
            self.assertEqual(item["position"][k], pc["totals"][k], k)

    def test_result_words_of_the_older_rule_are_mapped_on_read_and_not_rewritten(self):
        response = self.submit()
        inspection_id = response.json()["inspection_id"]
        for old, new in (("PERFECT", "MATCHED"), ("INCONCLUSIVE", "NEEDS_REVIEW")):
            with self.subTest(old=old):
                with self.factory() as session:
                    item = session.get(Inspection, uuid.UUID(inspection_id))
                    details = dict(item.verdict_details)
                    verdict = dict(details["verdict"])
                    verdict["position_check"] = {**verdict["position_check"], "result": old,
                                                 "rule_version": "position-check-2026-12-23.2"}
                    item.verdict_details = {**details, "verdict": verdict}
                    session.commit()
                status = self.request("GET", f"{API_V1_PREFIX}/inspections/{inspection_id}").json()
                pc = status["verdict"]["position_check"]
                self.assertEqual((pc["result"], pc["legacy_result"]), (new, old))
                listed = self.request("GET", f"{API_V1_PREFIX}/inspections").json()["inspections"]
                self.assertEqual(next(i for i in listed if i["inspection_id"] == inspection_id)["position"]["result"],
                                 new)
                with self.factory() as session:  # the stored record is unchanged
                    stored = session.get(Inspection, uuid.UUID(inspection_id)).verdict_details
                    self.assertEqual(stored["verdict"]["position_check"]["result"], old)

    def test_legacy_inspections_have_no_position_check(self):
        legacy_id = self.add_legacy_inspection()
        status = self.request("GET", f"{API_V1_PREFIX}/inspections/{legacy_id}").json()
        self.assertIsNone(status["verdict"])
        listed = self.request("GET", f"{API_V1_PREFIX}/inspections").json()["inspections"]
        self.assertIsNone(next(i for i in listed if i["inspection_id"] == str(legacy_id))["position"])

    def test_selected_library_drawing_is_used_without_identification(self):
        with mock.patch.object(drawing_library, "identify_drawing",
                               side_effect=AssertionError("must not identify")) as ident:
            response = self.choose({"options": '{"library_drawing": "circular_top.dxf"}'})
        self.assertEqual(response.status_code, 200, response.text)
        ident.assert_not_called()
        self.assertEqual(self.drawings_seen[-1].name, "circular_top.dxf")
        self.assertNotIn("library_drawing", self.engine_options[-1])  # selects the drawing; not an engine option
        identification = response.json()["verdict"]["identification"]
        self.assertEqual((identification["status"], identification["name"]), ("selected", "circular_top.dxf"))
        self.assertIn("position_check", response.json()["verdict"])

    def test_library_drawing_errors_are_explicit(self):
        cases = [
            ({"options": '{"library_drawing": "nothing.dxf"}'}, None, 422, "LIBRARY_DRAWING_NOT_FOUND"),
            ({"options": '{"library_drawing": "box_rear.dxf", "profile": "inspect"}'}, None, 422, "INVALID_OPTIONS"),
            ({"options": '{"library_drawing": "../etc/passwd.dxf"}'}, None, 422, "INVALID_OPTIONS"),
            ({"options": '{"library_drawing": "box_rear.dxf"}'}, ("part.dxf", DXF_BYTES, "application/dxf"), 422,
             "INVALID_OPTIONS"),
        ]
        for data, drawing, code, error in cases:
            with self.subTest(data=data, drawing=bool(drawing)):
                files = {"image": ("part.jpg", JPEG_BYTES, "image/jpeg")}
                if drawing:
                    files["drawing"] = drawing
                r = self.request("POST", f"{API_V1_PREFIX}/inspections", files=files, data=data)
                self.assertEqual(r.status_code, code, r.text)
                self.assertEqual(r.json()["error_code"], error)
        self.assertEqual(self.drawings_seen, [])  # nothing was inspected


# the parent's test methods run once there; this class only adds its own
for _name in [n for n in dir(test_qc_api.TestQcApi) if n.startswith("test_")]:
    setattr(PositionCheckApi, _name, None)
