import asyncio
import json
from pathlib import Path
import tempfile
import time
import threading
import unittest
from unittest import mock

from PIL import Image, ImageDraw

from backend.partvision_backend.processing_service import (
    ProcessingFailure,
    ProcessingFailureCode,
    ProcessingSuccess,
    _process_spawned,
    clean_report,
    engine_child_entry,
    process_inspection,
    terminate_and_reap_process,
)
from partvision.step_to_dxf import StepConversionError


def _write_artifacts(output_dir, report):
    root = Path(output_dir)
    (root / "inspection_report.json").write_text(json.dumps(report), encoding="utf-8")
    (root / "inspection_measurements.csv").write_text("feature,status\nH1,OK\n", encoding="utf-8")
    return ["inspection_report.json", "inspection_measurements.csv"]


def _fake_success_child(image_path, drawing_path, options, output_dir, connection):
    report = {
        "profile": options.get("profile", "inspect"),
        "result_status": "ENGINE_RESULT",
        "summary": {"OK": 1},
        "warnings": [],
        "drawing": {
            "file": drawing_path,
            "status_counts": {"OK": 1},
            "results": [{
                "id": "H1",
                "kind": "hole",
                "status": "OK",
                "nominal": {"x": 1.0, "y": 2.0, "d": 3.0},
                "measured": {"x": 1.1, "y": 2.1, "size": 2.9},
                "source_path": "C:\\private\\drawing.dxf",
            }],
        },
        "paths": {"source_path": image_path},
    }
    names = _write_artifacts(output_dir, report)
    connection.send({"ok": True, "artifacts": names})
    connection.close()


def _malformed_child(_image_path, _drawing_path, _options, _output_dir, connection):
    connection.send({"ok": True, "artifacts": ["../outside.json"]})
    connection.close()


def _bad_artifact_child(_image_path, _drawing_path, _options, output_dir, connection):
    root = Path(output_dir)
    (root / "inspection_report.json").write_text("{}", encoding="utf-8")
    connection.send({"ok": True, "artifacts": ["inspection_report.json"]})
    connection.close()


def _slow_child(_image_path, _drawing_path, _options, _output_dir, connection):
    try:
        time.sleep(30)
    finally:
        connection.close()


class TestRequestProcessingService(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.processing_root = self.root / "processing"
        self.processing_root.mkdir()
        self.image_path = self.root / "part.png"
        image = Image.new("RGB", (800, 600), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((100, 100, 700, 500), fill="gray")
        draw.ellipse((250, 250, 310, 310), fill="white")
        image.save(self.image_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    @staticmethod
    def run_spawned(target, root, image, drawing=None, options=None, timeout=5, max_artifact_bytes=1024 * 1024):
        return _process_spawned(
            image,
            drawing,
            options or {"profile": "inspect"},
            root,
            timeout,
            max_artifact_bytes,
            image.name,
            drawing.name if drawing else None,
            threading.Event(),
            child_target=target,
            terminate_grace=0.1,
            kill_grace=1,
        )

    def test_spawned_service_returns_report_measurements_and_artifact_metadata(self):
        drawing_path = self.root / "part.json"
        drawing_path.write_text('{"outline":{"type":"rect","length":20,"width":10}}', encoding="utf-8")
        outcome = self.run_spawned(
            _fake_success_child,
            self.processing_root,
            self.image_path,
            drawing_path,
            {"profile": "drawing"},
        )
        self.assertIsInstance(outcome, ProcessingSuccess)
        self.assertEqual(outcome.profile, "drawing")
        # an engine-provided result_status is never trusted: the API computes the verdict (qc.py)
        self.assertIsNone(outcome.result_status)
        self.assertEqual(outcome.summary, {"OK": 1})
        self.assertEqual(outcome.measurements[0]["feature_id"], "H1")
        self.assertEqual(outcome.measurements[0]["measured_size"], 2.9)
        self.assertNotIn("source_path", outcome.report)
        self.assertEqual(outcome.report["source_files"]["image"], "part.png")
        self.assertEqual(outcome.report["source_files"]["drawing"], "part.json")
        self.assertEqual(outcome.report["drawing"]["file"], "part.json")
        self.assertNotIn("source_path", outcome.report["drawing"]["results"][0])
        self.assertEqual({artifact.name for artifact in outcome.artifacts}, {
            "inspection_report.json", "inspection_measurements.csv",
        })
        self.assertTrue(all(artifact.size_bytes > 0 and len(artifact.sha256) == 64 for artifact in outcome.artifacts))
        outcome.staging_dir.rename(self.root / "successful-staging")

    def test_report_sanitization_redacts_windows_unc_and_posix_paths_without_touching_values(self):
        report = clean_report({
            "message": r"Source C:\private\parts\part.step and \\server\share\part.dxf failed.",
            "detail": "Temporary file was /var/tmp/partvision/cache.dxf",
            "measured": 12.75,
        })
        self.assertNotIn("C:\\private", report["message"])
        self.assertNotIn("\\\\server\\share", report["message"])
        self.assertNotIn("/var/tmp", report["detail"])
        self.assertEqual(report["measured"], 12.75)

    def test_verified_capture_calibration_reaches_the_engine_and_is_removed(self):
        seen = {}

        def spawned(image, drawing, options, root, *_args, **_kwargs):
            seen["options"] = dict(options)
            path = Path(options["calib"])
            seen["exists"] = path.is_file()
            seen["content"] = json.loads(path.read_text(encoding="utf-8"))
            seen["inside_root"] = path.parent == Path(root)
            return ProcessingFailure(ProcessingFailureCode.ENGINE_FAILURE, "stop here")

        calibration = {"mm_per_px": 0.22, "camera": {"model": "assumed", "camera_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]}}
        with mock.patch("backend.partvision_backend.processing_service._process_spawned", side_effect=spawned):
            asyncio.run(process_inspection(self.image_path, None, {"profile": "inspect"}, self.processing_root,
                                           timeout_seconds=5, capture_calibration=calibration))
        self.assertTrue(seen["exists"])
        self.assertTrue(seen["inside_root"])
        self.assertEqual(seen["content"], calibration)
        self.assertEqual(list(self.processing_root.iterdir()), [])  # the temporary sidecar is removed

    def test_clients_cannot_pass_a_calibration_file(self):
        outcome = asyncio.run(process_inspection(self.image_path, None, {"profile": "inspect", "calib": "/etc/x"},
                                                 self.processing_root, timeout_seconds=5))
        self.assertIsInstance(outcome, ProcessingFailure)
        self.assertEqual(outcome.code, ProcessingFailureCode.INVALID_INPUT)

    def test_async_service_runs_real_image_only_engine_in_spawned_child(self):
        outcome = asyncio.run(process_inspection(
            self.image_path,
            None,
            {"profile": "inspect"},
            self.processing_root,
            timeout_seconds=30,
        ))
        self.assertIsInstance(outcome, ProcessingSuccess, getattr(outcome, "diagnostic", None))
        self.assertTrue(outcome.result_status is None or isinstance(outcome.result_status, str))
        self.assertIn("warnings_count", outcome.summary)
        self.assertTrue(any(artifact.name == "inspection_report.json" for artifact in outcome.artifacts))
        outcome.staging_dir.rename(self.root / "real-engine-staging")

    def test_dxf_json_and_step_paths_are_forwarded_unchanged(self):
        for extension in (".dxf", ".json", ".step", ".stp"):
            with self.subTest(extension=extension):
                drawing_path = self.root / f"drawing{extension}"
                drawing_path.write_text("test drawing payload", encoding="utf-8")
                outcome = self.run_spawned(
                    _fake_success_child,
                    self.processing_root,
                    self.image_path,
                    drawing_path,
                    {"profile": "drawing"},
                )
                self.assertIsInstance(outcome, ProcessingSuccess)
                self.assertEqual(outcome.report["source_files"]["drawing"], drawing_path.name)
                outcome.staging_dir.rename(self.root / f"staging-{extension[1:]}")

    def test_drawing_profile_without_drawing_returns_typed_input_failure(self):
        outcome = asyncio.run(process_inspection(
            self.image_path,
            None,
            {"profile": "drawing"},
            self.processing_root,
            timeout_seconds=1,
        ))
        self.assertIsInstance(outcome, ProcessingFailure)
        self.assertEqual(outcome.code, ProcessingFailureCode.INVALID_INPUT)
        self.assertEqual(list(self.processing_root.iterdir()), [])

    def test_wellformed_dxf_without_a_closed_outline_is_rejected_with_the_engine_reason(self):
        drawing = self.root / "no_outline.dxf"
        drawing.write_text("0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n10\n0\n20\n0\n11\n10\n21\n0\n0\nENDSEC\n"
                           "0\nEOF\n")
        outcome = asyncio.run(process_inspection(
            self.image_path,
            drawing,
            {"profile": "drawing"},
            self.processing_root,
            timeout_seconds=60,
        ))
        self.assertIsInstance(outcome, ProcessingFailure)
        self.assertEqual(outcome.code, ProcessingFailureCode.ENGINE_REJECTED_INPUT)
        self.assertIn("No closed outline", outcome.diagnostic)

    def test_bad_options_are_rejected_before_child_is_started(self):
        outcome = asyncio.run(process_inspection(
            self.image_path,
            None,
            {"config": "C:\\private\\config.json"},
            self.processing_root,
            timeout_seconds=1,
        ))
        self.assertIsInstance(outcome, ProcessingFailure)
        self.assertEqual(outcome.code, ProcessingFailureCode.INVALID_INPUT)
        self.assertEqual(list(self.processing_root.iterdir()), [])

    def test_timeout_terminates_and_reaps_spawned_child(self):
        outcome = self.run_spawned(
            _slow_child, self.processing_root, self.image_path, timeout=0.2
        )
        self.assertIsInstance(outcome, ProcessingFailure)
        self.assertEqual(outcome.code, ProcessingFailureCode.PROCESSING_TIMEOUT)
        self.assertEqual(list(self.processing_root.iterdir()), [])

    def test_cancellation_event_terminates_child_and_cleans_staging(self):
        cancel_event = threading.Event()
        async def run_and_cancel():
            task = asyncio.create_task(asyncio.to_thread(
                _process_spawned,
                self.image_path,
                None,
                {"profile": "inspect"},
                self.processing_root,
                10,
                1024 * 1024,
                self.image_path.name,
                None,
                cancel_event,
                child_target=_slow_child,
                terminate_grace=0.1,
                kill_grace=1,
            ))
            await asyncio.sleep(0.3)
            cancel_event.set()
            return await task

        outcome = asyncio.run(run_and_cancel())
        self.assertIsInstance(outcome, ProcessingFailure)
        self.assertEqual(outcome.code, ProcessingFailureCode.PROCESS_CANCELLED)
        self.assertEqual(list(self.processing_root.iterdir()), [])

    def test_request_cancellation_after_child_success_cleans_unclaimed_staging(self):
        staging_dir = self.processing_root / "completed-child"

        def completed_child(*_args):
            staging_dir.mkdir()
            (staging_dir / "inspection_report.json").write_text("{}", encoding="utf-8")
            time.sleep(0.2)
            return ProcessingSuccess({}, "inspect", None, {}, [], (), staging_dir)

        async def cancel_request():
            with mock.patch(
                "backend.partvision_backend.processing_service._process_spawned",
                side_effect=completed_child,
            ):
                task = asyncio.create_task(process_inspection(
                    self.image_path,
                    None,
                    {"profile": "inspect"},
                    self.processing_root,
                    timeout_seconds=5,
                ))
                await asyncio.sleep(0.05)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

        asyncio.run(cancel_request())
        self.assertFalse(staging_dir.exists())
        self.assertEqual(list(self.processing_root.iterdir()), [])

    def test_malformed_child_result_is_rejected(self):
        outcome = self.run_spawned(
            _malformed_child, self.processing_root, self.image_path
        )
        self.assertIsInstance(outcome, ProcessingFailure)
        self.assertEqual(outcome.code, ProcessingFailureCode.MALFORMED_CHILD_RESULT)
        self.assertEqual(list(self.processing_root.iterdir()), [])

    def test_missing_or_oversized_artifact_is_rejected_and_cleaned(self):
        outcome = self.run_spawned(
            _bad_artifact_child,
            self.processing_root,
            self.image_path,
            max_artifact_bytes=1,
        )
        self.assertIsInstance(outcome, ProcessingFailure)
        self.assertEqual(outcome.code, ProcessingFailureCode.INVALID_ARTIFACT)
        self.assertEqual(list(self.processing_root.iterdir()), [])

    def test_step_dependency_and_conversion_errors_are_classified_explicitly(self):
        class CaptureConnection:
            def __init__(self):
                self.value = None

            def send(self, value):
                self.value = value

            def close(self):
                pass

        dependency = StepConversionError("optional dependency unavailable")
        dependency.__cause__ = ImportError("OCP unavailable")
        with mock.patch("partvision.api.inspect", side_effect=dependency):
            connection = CaptureConnection()
            engine_child_entry("part.png", "part.step", {}, ".", connection)
        self.assertEqual(connection.value["code"], ProcessingFailureCode.DEPENDENCY_MISSING.value)

        conversion = StepConversionError("invalid STEP geometry")
        with mock.patch("partvision.api.inspect", side_effect=conversion):
            connection = CaptureConnection()
            engine_child_entry("part.png", "part.step", {}, ".", connection)
        self.assertEqual(connection.value["code"], ProcessingFailureCode.STEP_CONVERSION_FAILED.value)

    def test_engine_input_and_unexpected_failures_have_typed_codes(self):
        class CaptureConnection:
            def __init__(self):
                self.value = None

            def send(self, value):
                self.value = value

            def close(self):
                pass

        for error, expected in (
            (ValueError("bad input"), ProcessingFailureCode.INVALID_INPUT),
            (RuntimeError("engine crash"), ProcessingFailureCode.ENGINE_FAILURE),
            (SystemExit("engine rejected input"), ProcessingFailureCode.ENGINE_REJECTED_INPUT),
        ):
            with self.subTest(expected=expected):
                connection = CaptureConnection()
                with mock.patch("partvision.api.inspect", side_effect=error):
                    engine_child_entry("part.png", None, {}, ".", connection)
                self.assertEqual(connection.value["code"], expected.value)

    def test_termination_helper_confirms_exit_and_escalates(self):
        class Process:
            def __init__(self):
                self.alive = True
                self.did_terminate = False
                self.did_kill = False

            def is_alive(self):
                return self.alive

            def terminate(self):
                self.did_terminate = True

            def kill(self):
                self.did_kill = True
                self.alive = False

            def join(self, timeout=None):
                pass

        process = Process()
        self.assertTrue(terminate_and_reap_process(process, 0, 0))
        self.assertTrue(process.did_terminate)
        self.assertTrue(process.did_kill)
        self.assertFalse(process.is_alive())


if __name__ == "__main__":
    unittest.main()


class TestRealEngineChild(unittest.TestCase):
    """The real engine through the child entry point: the stored report carries the alignment assessment."""

    def test_report_file_contains_alignment_assessment(self):
        import json as _json
        import tempfile as _tempfile

        from backend.partvision_backend.processing_service import engine_child_entry

        root = Path(__file__).resolve().parents[2]

        class Conn:
            sent = None

            def send_bytes(self, data):
                Conn.sent = data

            def send(self, obj):
                Conn.sent = obj

            def close(self):
                pass

        with _tempfile.TemporaryDirectory() as out:
            engine_child_entry(str(root / "photo1.jpeg"), str(root / "dxf_files" / "circular_top.dxf"),
                               {"profile": "drawing"}, out, Conn())
            report = _json.loads((Path(out) / "inspection_report.json").read_text())
        assessment = report["alignment_assessment"]
        self.assertTrue(assessment["evaluated"])
        self.assertTrue(assessment["reliable"], assessment)
        self.assertIn("tol_source", report["drawing"]["results"][0])
