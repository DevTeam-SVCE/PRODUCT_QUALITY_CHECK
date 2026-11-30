import os
import stat
import tempfile
import unittest
import uuid
from pathlib import Path

from backend.partvision_backend.storage import FileStorage, StorageError


class TestStorageHardening(unittest.TestCase):
    def test_created_directories_and_upload_files_are_restricted_on_posix(self):
        if os.name != "posix":
            self.skipTest("POSIX permission modes are not equivalent to Windows ACLs.")
        with tempfile.TemporaryDirectory() as temporary:
            storage = FileStorage(Path(temporary) / "data")
            inspection_id = uuid.uuid4()
            path = storage.upload_path(inspection_id, "unsafe.png")
            with storage.open_upload(inspection_id, path) as output:
                output.write(b"content")
            self.assertEqual(stat.S_IMODE(storage.root.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_cleanup_refuses_files_outside_inspection_upload_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            storage = FileStorage(Path(temporary) / "data")
            inspection_id = uuid.uuid4()
            outside = Path(temporary) / "outside.png"
            outside.write_bytes(b"keep")
            with self.assertRaises(StorageError):
                storage.delete_file(inspection_id, outside)
            self.assertEqual(outside.read_bytes(), b"keep")

    def test_artifact_staging_cleanup_is_scoped_to_one_token(self):
        with tempfile.TemporaryDirectory() as temporary:
            storage = FileStorage(Path(temporary) / "data")
            inspection_id = uuid.uuid4()
            token = uuid.uuid4()
            other_token = uuid.uuid4()
            target = storage.artifact_staging_dir(inspection_id, token) / "inspection_report.json"
            target.write_text("report", encoding="utf-8")
            preserved = storage.artifact_staging_dir(inspection_id, other_token) / "inspection_report.json"
            preserved.write_text("keep", encoding="utf-8")

            storage.remove_artifact_staging(inspection_id, token)

            self.assertFalse(target.parent.exists())
            self.assertEqual(preserved.read_text(encoding="utf-8"), "keep")

    def test_symlinked_storage_root_is_rejected_when_supported(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "target"
            target.mkdir()
            link = Path(temporary) / "link"
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError:
                self.skipTest("Creating directory symlinks is not permitted on this platform.")
            with self.assertRaises(StorageError):
                FileStorage(link)

    def test_symlinked_inspection_directory_is_rejected_when_supported(self):
        with tempfile.TemporaryDirectory() as temporary:
            storage = FileStorage(Path(temporary) / "data")
            target = Path(temporary) / "outside"
            target.mkdir()
            inspection_id = uuid.uuid4()
            link = storage.root / str(inspection_id)
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError:
                self.skipTest("Creating directory symlinks is not permitted on this platform.")
            with self.assertRaises(StorageError):
                storage.uploads_dir(inspection_id)


if __name__ == "__main__":
    unittest.main()
