"""Explicit maintenance commands for conservative storage recovery."""
import argparse
from datetime import datetime, timedelta, timezone
import json

from .db.session import get_session_factory
from .db.models import Inspection
from .settings import get_settings
from .storage import get_storage


def fail_stale_processing(session_factory, older_than: timedelta, now=None) -> int:
    """Mark timed-out process records failed; preserve every uploaded and generated file."""
    from sqlalchemy import select

    now = now or datetime.now(timezone.utc)
    cutoff = now - older_than
    with session_factory.begin() as session:
        rows = session.scalars(
            select(Inspection)
            .where(
                Inspection.status == "PROCESSING",
                Inspection.started_at.is_not(None),
                Inspection.started_at < cutoff,
            )
            .with_for_update(skip_locked=True)
        ).all()
        for inspection in rows:
            inspection.status = "FAILED"
            inspection.error_code = "ABANDONED_PROCESSING"
            inspection.error_message = "The API process ended before inspection completion."
            inspection.completed_at = now
        return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_mutually_exclusive_group(required=True)
    operations.add_argument(
        "--recover-orphan-artifacts",
        action="store_true",
        help="remove aged, unreferenced artifact directories after checking database state",
    )
    operations.add_argument(
        "--fail-stale-processing",
        action="store_true",
        help="mark expired PROCESSING records FAILED without deleting files",
    )
    parser.add_argument("--older-than-days", type=int, default=7)
    parser.add_argument("--older-than-seconds", type=int)
    args = parser.parse_args()
    settings = get_settings()
    if args.recover_orphan_artifacts:
        if args.older_than_days < 1:
            parser.error("--older-than-days must be at least one")
        result = get_storage().recover_orphan_artifacts(
            get_session_factory(),
            older_than=timedelta(days=args.older_than_days),
        )
    else:
        age_seconds = args.older_than_seconds or settings.stale_processing_age_seconds
        if age_seconds <= settings.inspection_timeout_seconds:
            parser.error("--older-than-seconds must exceed PQC_INSPECTION_TIMEOUT_SECONDS")
        result = {
            "marked_failed": fail_stale_processing(
                get_session_factory(),
                older_than=timedelta(seconds=age_seconds),
            )
        }
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
