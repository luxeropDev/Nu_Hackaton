"""Explicit administrator CLI: deletes expired meetings and their private media."""

import argparse

from sqlalchemy import select

from ..core.db import SessionLocal
from ..models import AuditLog, MediaFile, Meeting, ProcessingJob, now
from .storage import storage


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        meetings = list(
            db.scalars(select(Meeting).where(Meeting.retention_until < now()))
        )
        for meeting in meetings:
            if db.scalar(
                select(ProcessingJob.id).where(
                    ProcessingJob.meeting_id == meeting.id,
                    ProcessingJob.state.in_(["QUEUED", "RUNNING"]),
                )
            ):
                continue
            print(meeting.id)
            if not args.execute:
                continue
            media = db.scalar(
                select(MediaFile).where(MediaFile.meeting_id == meeting.id)
            )
            media_keys = (
                [media.storage_key, media.playback_storage_key] if media else []
            )
            db.add(
                AuditLog(
                    action="RETENTION_DELETED",
                    entity_type="meeting",
                    entity_id=meeting.id,
                    details={},
                )
            )
            db.delete(meeting)
            db.commit()
            for key in media_keys:
                if key:
                    storage.delete(key)
        if args.execute:
            # Reconcile storage after crashes between DB commit and unlink.
            keys = set(db.scalars(select(MediaFile.storage_key))) | set(
                db.scalars(select(MediaFile.playback_storage_key))
            )
            from ..core.config import MEDIA_ROOT

            if MEDIA_ROOT.exists():
                for path in [
                    *MEDIA_ROOT.glob("*.media"),
                    *MEDIA_ROOT.glob("*.playback.mp3"),
                ]:
                    if (
                        path.name not in keys
                        and path.stat().st_mtime < now().timestamp() - 86400
                    ):
                        path.unlink()


if __name__ == "__main__":
    main()
