import json
import logging
import os
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, update

from ..core.db import SessionLocal
from ..models import (
    MediaFile,
    Meeting,
    Participant,
    ProcessingJob,
    TranscriptSegment,
    User,
    now,
)
from ..providers.analysis import analysis_provider
from ..providers.diarization import diarization_provider, merge_speaker
from ..providers.transcription import transcription_provider
from ..services.protocols import save_analysis
from ..services.storage import create_playback, normalize, storage

log = logging.getLogger("worker")


def stage(job_id, name, progress):
    with SessionLocal() as db:
        job = db.get(ProcessingJob, job_id)
        if not job or job.state != "RUNNING":
            raise RuntimeError("Job lease lost")
        job.stage = name
        job.progress = progress
        job.updated_at = now()
        db.commit()
    log.info(
        json.dumps(
            {
                "meeting_id": job.meeting_id,
                "processing_job_id": job_id,
                "processing_stage": name,
            }
        )
    )


def execute_job(job_id):
    try:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            meeting = db.get(Meeting, job.meeting_id)
            meeting.processing_status = "RUNNING"
            db.commit()
            language = meeting.language
            meeting_id = meeting.id
            mode = job.mode
            media = db.scalar(
                select(MediaFile).where(MediaFile.meeting_id == meeting.id)
            )
            source = storage.path(media.storage_key) if media else None
        if mode == "FULL":
            with tempfile.TemporaryDirectory() as temporary:
                stage(job_id, "PREPROCESS_MEDIA", 10)
                path = Path(temporary) / "audio.wav"
                normalize(source, path)
                if media.mime.startswith("video/") or media.mime == "audio/webm":
                    key = (
                        media.playback_storage_key or uuid.uuid4().hex + ".playback.mp3"
                    )
                    if not storage.path(key).exists():
                        try:
                            create_playback(path, key)
                            with SessionLocal() as db:
                                db.get(MediaFile, media.id).playback_storage_key = key
                                db.commit()
                        except BaseException:
                            storage.delete(key)
                            raise
                stage(job_id, "TRANSCRIBE", 25)
                provider = transcription_provider()
                result = provider.transcribe(path, language)
                if any(s.end > result.duration + 2 for s in result.segments):
                    raise ValueError("Invalid provider timestamps")
                stage(job_id, "DIARIZE", 60)
                warnings = []
                try:
                    turns = diarization_provider().diarize(path)
                except Exception:
                    turns = []
                    warnings = [
                        "Диаризация недоступна. Говорящие неизвестны; разделение не выполнено."
                    ]
                stage(job_id, "MERGE", 70)
                with SessionLocal() as db:
                    meeting = db.get(Meeting, meeting_id)
                    has_previous = db.scalar(
                        select(TranscriptSegment.id).where(
                            TranscriptSegment.meeting_id == meeting_id
                        )
                    )
                    if has_previous:
                        meeting.transcript_generation += 1
                        for person in db.scalars(
                            select(Participant).where(
                                Participant.meeting_id == meeting_id
                            )
                        ):
                            person.speaker_id = None
                        warnings.append(
                            "Создана новая версия транскрипта. Связи говорящих требуют повторной проверки."
                        )
                    for segment in result.segments:
                        db.add(
                            TranscriptSegment(
                                meeting_id=meeting_id,
                                generation=meeting.transcript_generation,
                                start_time=segment.start,
                                end_time=segment.end,
                                raw_text=segment.text,
                                text=segment.text,
                                speaker_id=merge_speaker(segment, turns),
                            )
                        )
                    meeting = db.get(Meeting, meeting_id)
                    meeting.status = "TRANSCRIBED"
                    meeting.language = result.language
                    job = db.get(ProcessingJob, job_id)
                    job.warnings = warnings
                    db.commit()
        stage(job_id, "ANALYZE", 80)
        with SessionLocal() as db:
            segments = [
                {
                    "id": s.id,
                    "text": s.text,
                    "start_time": s.start_time,
                    "end_time": s.end_time,
                    "speaker_id": s.speaker_id,
                }
                for s in db.scalars(
                    select(TranscriptSegment)
                    .where(
                        TranscriptSegment.meeting_id == meeting_id,
                        TranscriptSegment.generation
                        == db.get(Meeting, meeting_id).transcript_generation,
                    )
                    .order_by(TranscriptSegment.start_time)
                )
            ]
        result = analysis_provider().analyze(segments)
        stage(job_id, "GENERATE_PROTOCOL", 95)
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            meeting = db.get(Meeting, meeting_id)
            if job.state != "RUNNING":
                raise RuntimeError("Job lease lost")
            protocol = save_analysis(
                db, meeting, result, db.get(User, job.requested_by)
            )
            protocol.origin = os.getenv("ANALYSIS_PROVIDER", "unavailable")
            job.state = "DONE"
            job.stage = "READY_FOR_REVIEW"
            job.progress = 100
            meeting.processing_status = "DONE"
            db.commit()
    except Exception as exc:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if not job:
                return
            job.state = "FAILED"
            from ..providers.transcription import ProviderUnavailable

            job.error = (
                str(exc)
                if isinstance(exc, ProviderUnavailable)
                else "Обработка не выполнена. Проверьте провайдера, запись и настройки сервера; повторите попытку."
            )
            meeting = db.get(Meeting, job.meeting_id)
            meeting.processing_status = "FAILED"
            meeting.status = "FAILED"
            db.commit()
        log.error(
            json.dumps({"processing_job_id": job_id, "error_type": type(exc).__name__})
        )


def claim():
    with SessionLocal() as db:
        # Single worker MVP; PostgreSQL also supports concurrent claims with SKIP LOCKED.
        job = db.scalar(
            select(ProcessingJob)
            .where(ProcessingJob.state == "QUEUED")
            .order_by(ProcessingJob.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if not job:
            return None
        changed = db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job.id, ProcessingJob.state == "QUEUED")
            .values(state="RUNNING", updated_at=now())
        ).rowcount
        db.commit()
        return job.id if changed else None


@contextmanager
def heartbeat(job_id):
    stop = threading.Event()

    def beat():
        while not stop.wait(20):
            try:
                with SessionLocal() as db:
                    db.execute(
                        update(ProcessingJob)
                        .where(
                            ProcessingJob.id == job_id, ProcessingJob.state == "RUNNING"
                        )
                        .values(updated_at=now())
                    )
                    db.commit()
            except Exception as exc:
                log.error(
                    json.dumps(
                        {
                            "processing_job_id": job_id,
                            "error_type": type(exc).__name__,
                            "processing_stage": "HEARTBEAT",
                        }
                    )
                )

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=2)


def run_job(job_id):
    with heartbeat(job_id):
        execute_job(job_id)


def recover_expired():
    with SessionLocal() as db:
        for job in db.scalars(
            select(ProcessingJob)
            .where(
                ProcessingJob.state == "RUNNING",
                ProcessingJob.updated_at < now() - timedelta(minutes=5),
            )
            .with_for_update(skip_locked=True)
        ):
            job.state = "FAILED"
            job.error = "Worker прерван. Повторите обработку."
            meeting = db.get(Meeting, job.meeting_id)
            meeting.processing_status = "FAILED"
            meeting.status = "FAILED"
        db.commit()


def main():
    logging.basicConfig(level=logging.INFO)
    while True:
        recover_expired()
        job_id = claim()
        if job_id:
            run_job(job_id)
        else:
            time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
