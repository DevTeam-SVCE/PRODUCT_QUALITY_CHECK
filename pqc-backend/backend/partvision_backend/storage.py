"""Restricted filesystem layout for original uploads and generated inspection artifacts."""
from datetime import datetime, timedelta, timezone
import logging
import os
from pathlib import Path, PurePosixPath
import re
import stat
import uuid

from sqlalchemy.exc import SQLAlchemyError

from .settings import get_settings


log = logging.getLogger(__name__)
UPLOAD_NAME = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.[a-z0-9]{1,8}$")
UPLOAD_MARKER = ".uploading"


class StorageError(OSError):
    """A storage operation failed or encountered an unsafe filesystem object."""


class FileStorage:
    def __init__(self, data_dir=None):
        requested_root = Path(data_dir or get_settings().data_dir).expanduser().absolute()
        try:
            if requested_root.is_symlink():
                raise StorageError("The configured storage root must not be a symlink.")
            requested_root.mkdir(parents=True, exist_ok=True, mode=0o700)
            if requested_root.is_symlink() or not requested_root.is_dir():
                raise StorageError("The configured storage root is not a safe directory.")
            self.root = requested_root.resolve(strict=True)
            self._restrict_directory(self.root)
        except OSError as exc:
            if isinstance(exc, StorageError):
                raise
            raise StorageError("The configured storage directory could not be initialized.") from exc

    def _assert_root_safe(self):
        try:
            if self.root.is_symlink() or self.root.resolve(strict=True) != self.root:
                raise StorageError("The configured storage root is no longer safe.")
        except OSError as exc:
            raise StorageError("The configured storage root is unavailable.") from exc

    @staticmethod
    def _restrict_directory(path):
        if os.name == "posix":
            os.chmod(path, 0o700)

    def _ensure_directory(self, path):
        self._assert_root_safe()
        path = Path(path)
        try:
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
            if path.is_symlink() or not path.is_dir():
                raise StorageError("A storage directory is not safe.")
            resolved = path.resolve(strict=True)
            resolved.relative_to(self.root)
            self._restrict_directory(resolved)
            return resolved
        except (OSError, ValueError) as exc:
            if isinstance(exc, StorageError):
                raise
            raise StorageError("A storage directory could not be safely created.") from exc

    def inspection_dir(self, inspection_id):
        try:
            safe_id = uuid.UUID(str(inspection_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("inspection_id must be a UUID") from exc
        return self._ensure_directory(self.root / str(safe_id))

    def uploads_dir(self, inspection_id):
        return self._ensure_directory(self.inspection_dir(inspection_id) / "uploads")

    def artifacts_dir(self, inspection_id):
        return self._ensure_directory(self.inspection_dir(inspection_id) / "artifacts")

    def processing_staging_dir(self, inspection_id):
        return self._ensure_directory(self.inspection_dir(inspection_id) / "processing")

    def artifact_staging_dir(self, inspection_id, token):
        try:
            token = uuid.UUID(str(token))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("artifact token must be a UUID") from exc
        return self._ensure_directory(self.artifacts_dir(inspection_id) / str(token))

    def remove_artifact_staging(self, inspection_id, token):
        """Remove generated files in one UUID-scoped staging directory."""
        self._assert_root_safe()
        try:
            safe_id = uuid.UUID(str(inspection_id))
            token = uuid.UUID(str(token))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("inspection_id and artifact token must be UUIDs") from exc
        base = self.root / str(safe_id) / "artifacts"
        staging = base / str(token)
        if base.is_symlink() or staging.is_symlink():
            raise StorageError("Refusing to remove a symlinked artifact directory.")
        try:
            resolved = staging.resolve(strict=True)
            resolved.relative_to(self.root)
            if resolved != staging:
                raise StorageError("The artifact staging directory contains a redirected path.")
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            raise StorageError("The artifact staging directory is not safely scoped.") from exc
        allowed = {
            "inspection_annotated.png",
            "inspection_measurements.csv",
            "inspection_report.json",
        }
        try:
            for item in staging.iterdir():
                if item.name not in allowed or item.is_symlink() or not item.is_file():
                    raise StorageError("Refusing to remove an unexpected artifact object.")
                item.unlink()
            staging.rmdir()
        except OSError as exc:
            raise StorageError("The unreferenced artifact staging directory could not be removed.") from exc

    def upload_path(self, inspection_id, filename):
        suffix = Path(filename).suffix.lower()
        if not suffix or len(suffix) > 16 or Path(filename).name != filename:
            raise ValueError("filename must be a basename with a short extension")
        return self.uploads_dir(inspection_id) / f"{uuid.uuid4()}{suffix}"

    def open_upload(self, inspection_id, path):
        upload_dir = self.uploads_dir(inspection_id)
        candidate = Path(path).absolute()
        if candidate.parent != upload_dir or not UPLOAD_NAME.fullmatch(candidate.name):
            raise StorageError("The upload path is not a generated file in its inspection directory.")
        if candidate.parent.is_symlink():
            raise StorageError("The upload directory must not be a symlink.")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(candidate, flags, 0o600)
            return os.fdopen(descriptor, "wb")
        except OSError as exc:
            raise StorageError("The upload file could not be safely created.") from exc

    def begin_upload(self, inspection_id):
        upload_dir = self.uploads_dir(inspection_id)
        marker = upload_dir / UPLOAD_MARKER
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(marker, flags, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(b"upload in progress\n")
        except OSError as exc:
            try:
                marker.unlink(missing_ok=True)
            except OSError:
                log.exception("Could not remove a failed upload marker")
            raise StorageError("The upload marker could not be created.") from exc
        return marker

    def touch_upload(self, inspection_id):
        marker = self.uploads_dir(inspection_id) / UPLOAD_MARKER
        try:
            os.utime(marker, None)
        except OSError as exc:
            raise StorageError("The upload marker could not be updated.") from exc

    def finish_upload(self, inspection_id):
        marker = self.uploads_dir(inspection_id) / UPLOAD_MARKER
        try:
            marker.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError("The upload marker could not be removed.") from exc

    def artifact_path(self, inspection_id, filename):
        if not filename or Path(filename).name != filename or filename in (".", ".."):
            raise ValueError("artifact filename must be a basename")
        return self.artifacts_dir(inspection_id) / filename

    def resolve(self, storage_key):
        self._assert_root_safe()
        key = PurePosixPath(str(storage_key))
        if key.is_absolute() or not key.parts or any(part in ("", ".", "..") for part in key.parts):
            raise ValueError("storage_key must be a normalized relative path")
        path = (self.root / Path(*key.parts)).resolve()
        try:
            path.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("storage_key resolves outside the data directory") from exc
        return path

    def resolve_inspection_file(self, inspection_id, storage_key):
        """Resolve only a recognized upload/artifact layout for the given inspection."""
        try:
            safe_id = uuid.UUID(str(inspection_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("inspection_id must be a UUID") from exc
        key = PurePosixPath(str(storage_key))
        parts = key.parts
        if not parts or parts[0] != str(safe_id):
            raise ValueError("storage key does not belong to this inspection")
        if len(parts) == 3 and parts[1] == "uploads" and UPLOAD_NAME.fullmatch(parts[2]):
            pass
        elif len(parts) == 4 and parts[1] == "artifacts":
            try:
                uuid.UUID(parts[2])
            except ValueError as exc:
                raise ValueError("artifact storage key has an invalid staging token") from exc
            if parts[3] not in {
                "inspection_annotated.png",
                "inspection_measurements.csv",
                "inspection_report.json",
            }:
                raise ValueError("artifact storage key has an invalid filename")
        else:
            raise ValueError("storage key does not match an inspection file layout")
        candidate = self.root
        for part in parts:
            candidate = candidate / part
            if candidate.is_symlink():
                raise ValueError("storage key traverses a symbolic link")
        path = self.resolve(storage_key)
        expected_dir = self.root / str(safe_id)
        if path != expected_dir.joinpath(*parts[1:]).resolve():
            raise ValueError("storage key resolves to an unexpected inspection path")
        return path

    def storage_key(self, path):
        resolved = Path(path).resolve()
        try:
            relative = resolved.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("file is outside the configured data directory") from exc
        return PurePosixPath(*relative.parts).as_posix()

    def delete_file(self, inspection_id, path):
        """Remove only a generated upload file directly inside the named inspection directory."""
        self._assert_root_safe()
        upload_dir = self.uploads_dir(inspection_id)
        candidate = Path(path).absolute()
        if candidate.parent != upload_dir or not UPLOAD_NAME.fullmatch(candidate.name):
            raise StorageError("Refusing to remove a file outside the inspection upload directory.")
        try:
            file_stat = candidate.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISLNK(file_stat.st_mode) or not stat.S_ISREG(file_stat.st_mode):
            raise StorageError("Refusing to remove a non-regular upload file.")
        candidate.unlink()

    def remove_empty_inspection_dirs(self, inspection_id):
        """Remove empty upload/inspection directories without traversing arbitrary paths."""
        self._assert_root_safe()
        try:
            safe_id = uuid.UUID(str(inspection_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("inspection_id must be a UUID") from exc
        inspection_path = self.root / str(safe_id)
        if inspection_path.is_symlink():
            raise StorageError("Refusing to remove a symlinked inspection directory.")
        uploads_path = inspection_path / "uploads"
        if uploads_path.is_symlink():
            raise StorageError("Refusing to remove a symlinked upload directory.")
        for path in (uploads_path, inspection_path):
            try:
                path.rmdir()
            except FileNotFoundError:
                pass
            except OSError:
                if path.exists():
                    raise

    def recover_abandoned_uploads(self, session_factory, older_than=timedelta(hours=24), now=None):
        """Remove stale upload directories only after confirming no inspection or file rows exist.

        Run as explicit maintenance while upload traffic is quiesced. Unreadable state is preserved.
        """
        from .db.models import File, Inspection

        now = now or datetime.now(timezone.utc)
        removed = preserved = unresolved = 0
        try:
            entries = list(os.scandir(self.root))
        except OSError as exc:
            raise StorageError("The storage root could not be scanned for abandoned uploads.") from exc

        for entry in entries:
            try:
                inspection_id = uuid.UUID(entry.name)
            except ValueError:
                continue
            if str(inspection_id) != entry.name or entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                continue
            inspection_path = self.root / entry.name
            uploads_path = inspection_path / "uploads"
            if uploads_path.is_symlink() or not uploads_path.is_dir():
                continue
            marker = uploads_path / UPLOAD_MARKER
            try:
                activity_time = marker.stat(follow_symlinks=False).st_mtime if marker.exists() else \
                    uploads_path.stat().st_mtime
            except OSError:
                unresolved += 1
                log.exception("Could not inspect upload activity for stale inspection %s", inspection_id)
                continue
            if datetime.fromtimestamp(activity_time, timezone.utc) > now - older_than:
                continue

            db = None
            try:
                db = session_factory()
                has_inspection = db.query(Inspection.id).filter(Inspection.id == inspection_id).first() is not None
                has_files = db.query(File.id).filter(File.inspection_id == inspection_id).first() is not None
            except SQLAlchemyError:
                if db is not None:
                    try:
                        db.rollback()
                    except SQLAlchemyError:
                        log.exception("Could not roll back orphan recovery query")
                unresolved += 1
                log.exception("Could not verify database state for stale inspection %s", inspection_id)
                continue
            finally:
                if db is not None:
                    db.close()
            if has_inspection or has_files:
                preserved += 1
                continue

            try:
                children = list(os.scandir(uploads_path))
                safe = True
                for child in children:
                    if child.name == UPLOAD_MARKER and not child.is_symlink():
                        Path(child.path).unlink(missing_ok=True)
                    elif UPLOAD_NAME.fullmatch(child.name) and child.is_file(follow_symlinks=False):
                        Path(child.path).unlink(missing_ok=True)
                    else:
                        safe = False
                if safe:
                    self.remove_empty_inspection_dirs(inspection_id)
                    removed += 1
                else:
                    preserved += 1
            except OSError:
                unresolved += 1
                log.exception("Could not clean stale upload directory for inspection %s", inspection_id)
        return {"removed": removed, "preserved": preserved, "unresolved": unresolved}

    def recover_orphan_artifacts(self, session_factory, older_than=timedelta(days=7), now=None):
        """Remove aged artifact directories only after checking references and PROCESSING state."""
        from .db.models import File, Inspection

        self._assert_root_safe()
        now = now or datetime.now(timezone.utc)
        removed = preserved = unresolved = 0
        try:
            inspections = list(os.scandir(self.root))
        except OSError as exc:
            raise StorageError("The storage root could not be scanned for orphan artifacts.") from exc

        for inspection_entry in inspections:
            try:
                inspection_id = uuid.UUID(inspection_entry.name)
            except ValueError:
                continue
            if str(inspection_id) != inspection_entry.name or inspection_entry.is_symlink() \
                    or not inspection_entry.is_dir(follow_symlinks=False):
                continue
            artifacts_dir = self.root / inspection_entry.name / "artifacts"
            if artifacts_dir.is_symlink() or not artifacts_dir.is_dir():
                continue
            try:
                attempts = list(os.scandir(artifacts_dir))
            except OSError:
                unresolved += 1
                log.exception("Could not inspect artifacts for inspection %s", inspection_id)
                continue

            for attempt_entry in attempts:
                try:
                    token = uuid.UUID(attempt_entry.name)
                except ValueError:
                    continue
                if str(token) != attempt_entry.name or attempt_entry.is_symlink() \
                        or not attempt_entry.is_dir(follow_symlinks=False):
                    continue
                attempt_path = artifacts_dir / attempt_entry.name
                try:
                    modified = datetime.fromtimestamp(attempt_entry.stat(follow_symlinks=False).st_mtime, timezone.utc)
                except OSError:
                    unresolved += 1
                    log.exception("Could not inspect artifact staging directory %s for %s", token, inspection_id)
                    continue
                if modified > now - older_than:
                    continue

                db = None
                try:
                    db = session_factory()
                    inspection = db.get(Inspection, inspection_id)
                    key_prefix = f"{inspection_id}/artifacts/{token}/"
                    referenced = db.query(File.id).filter(
                        File.inspection_id == inspection_id,
                        File.storage_key.like(key_prefix + "%"),
                    ).first() is not None
                except SQLAlchemyError:
                    if db is not None:
                        try:
                            db.rollback()
                        except SQLAlchemyError:
                            log.exception("Could not roll back orphan artifact verification")
                    unresolved += 1
                    log.exception(
                        "Could not verify artifact staging directory %s for inspection %s; preserving it",
                        token, inspection_id,
                    )
                    continue
                finally:
                    if db is not None:
                        db.close()

                if referenced or (inspection is not None and inspection.status == "PROCESSING"):
                    preserved += 1
                    continue
                try:
                    self.remove_artifact_staging(inspection_id, token)
                    removed += 1
                except (OSError, ValueError):
                    unresolved += 1
                    log.exception(
                        "Could not safely remove orphan artifact staging directory %s for inspection %s",
                        token, inspection_id,
                    )
        return {"removed": removed, "preserved": preserved, "unresolved": unresolved}


def get_storage():
    try:
        return FileStorage()
    except OSError as exc:
        raise StorageError("The configured storage directory is unavailable.") from exc
