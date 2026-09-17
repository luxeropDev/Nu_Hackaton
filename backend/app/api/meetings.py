from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..core.security import audit, current_user, error, meeting_access, role, visible
from ..models import (
    ActionItem,
    MediaFile,
    Meeting,
    MeetingAccess,
    Participant,
    ProcessingJob,
    TranscriptSegment,
    User,
    now,
)
from ..schemas import (
    AccessInput,
    MeetingCreate,
    MeetingPatch,
    ParticipantInput,
    Process,
    SegmentPatch,
)
from ..services.protocols import check_mutable, serialize
from ..services.storage import save_upload, storage

router = APIRouter(tags=["Meetings"])


def locked(db, meeting):
    db.refresh(meeting, with_for_update=True)
    if db.scalar(
        select(ProcessingJob.id).where(
            ProcessingJob.meeting_id == meeting.id,
            ProcessingJob.state.in_(["QUEUED", "RUNNING"]),
        )
    ):
        error(409, "PROCESSING_BUSY", "Дождитесь завершения обработки.")


@router.get("/meetings")
def meetings(
    q: str = "",
    status: str = "",
    protocol_status: str = "",
    sort: str = "date_desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    conditions = [visible(user)]
    if q:
        conditions.append(Meeting.title.ilike("%" + q[:200] + "%"))
    if status:
        conditions.append(Meeting.status == status)
    if protocol_status:
        conditions.append(Meeting.protocol_status == protocol_status)
    order = {
        "date_desc": Meeting.meeting_date.desc(),
        "date_asc": Meeting.meeting_date.asc(),
        "title": Meeting.title.asc(),
    }.get(sort, Meeting.meeting_date.desc())
    total = db.scalar(select(func.count()).select_from(Meeting).where(*conditions))
    pc = (
        select(Participant.meeting_id, func.count().label("n"))
        .group_by(Participant.meeting_id)
        .subquery()
    )
    tc = (
        select(
            ActionItem.meeting_id,
            func.count().label("n"),
            func.sum(
                (ActionItem.status == "DONE").cast(__import__("sqlalchemy").Integer)
            ).label("done"),
        )
        .group_by(ActionItem.meeting_id)
        .subquery()
    )
    rows = db.execute(
        select(Meeting, User.full_name, pc.c.n, tc.c.n, tc.c.done)
        .join(User, Meeting.created_by == User.id)
        .outerjoin(pc, pc.c.meeting_id == Meeting.id)
        .outerjoin(tc, tc.c.meeting_id == Meeting.id)
        .where(*conditions)
        .order_by(order, Meeting.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [
            {
                **serialize(m),
                "creator_name": creator,
                "participant_count": p or 0,
                "action_item_count": t or 0,
                "completed_count": done or 0,
            }
            for m, creator, p, t, done in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/meetings", status_code=201)
def create(
    data: MeetingCreate, user=Depends(current_user), db: Session = Depends(get_db)
):
    role(user, "ADMIN", "OPERATOR")
    meeting = Meeting(**data.model_dump(), created_by=user.id)
    db.add(meeting)
    db.flush()
    audit(db, user, "MEETING_CREATED", entity_id=meeting.id)
    db.commit()
    return serialize(meeting)


@router.get("/meetings/{meeting_id}")
def get(meeting_id: str, user=Depends(current_user), db: Session = Depends(get_db)):
    meeting = meeting_access(db, user, meeting_id)
    access = db.scalar(
        select(MeetingAccess).where(
            MeetingAccess.meeting_id == meeting_id, MeetingAccess.user_id == user.id
        )
    )
    can_edit = (
        user.role == "ADMIN"
        or (user.role == "OPERATOR" and meeting.created_by == user.id)
        or (user.role in ("MANAGER", "OPERATOR") and access and access.can_edit)
    )
    media = db.scalar(select(MediaFile).where(MediaFile.meeting_id == meeting_id))
    return {
        **serialize(meeting),
        "can_edit": bool(can_edit),
        "media": {
            "playback_available": bool(media.playback_storage_key),
            "playback_mime": "audio/mpeg" if media.playback_storage_key else None,
            **{
                k: v
                for k, v in serialize(media).items()
                if k not in ("storage_key", "playback_storage_key")
            },
        }
        if media
        else None,
    }


@router.patch("/meetings/{meeting_id}")
def patch(
    meeting_id: str,
    data: MeetingPatch,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    meeting = meeting_access(db, user, meeting_id, edit=True, operator=True)
    check_mutable(db, meeting)
    locked(db, meeting)
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is None and key in ("title", "description", "meeting_date"):
            error(422, "INVALID_INPUT", "Поле не может быть пустым.")
        setattr(meeting, key, value)
    audit(db, user, "MEETING_UPDATED", entity_id=meeting_id)
    db.commit()
    return serialize(meeting)


@router.delete("/meetings/{meeting_id}")
def remove(meeting_id: str, user=Depends(current_user), db: Session = Depends(get_db)):
    role(user, "ADMIN")
    meeting = meeting_access(db, user, meeting_id)
    locked(db, meeting)
    media = db.scalar(select(MediaFile).where(MediaFile.meeting_id == meeting_id))
    keys = [media.storage_key, media.playback_storage_key] if media else []
    audit(db, user, "MEETING_DELETED", entity_id=meeting_id)
    db.delete(meeting)
    db.commit()
    for key in keys:
        if key:
            storage.delete(key)
    return {"ok": True}


@router.post("/meetings/{meeting_id}/media", status_code=201)
@router.post("/meetings/{meeting_id}/recordings", status_code=201)
async def upload(
    meeting_id: str,
    file: UploadFile = File(...),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    meeting = meeting_access(db, user, meeting_id, edit=True, operator=True)
    check_mutable(db, meeting)
    locked(db, meeting)
    if db.scalar(select(MediaFile.id).where(MediaFile.meeting_id == meeting_id)):
        error(
            409,
            "MEDIA_EXISTS",
            "Запись уже загружена. Создайте другое совещание для новой записи.",
        )
    original_name = (file.filename or "recording")[:255]
    key, size, duration, mime = await save_upload(file)
    try:
        media = MediaFile(
            meeting_id=meeting_id,
            storage_key=key,
            original_name=original_name,
            size=size,
            duration=duration,
            mime=mime,
        )
        db.add(media)
        meeting.duration = duration
        meeting.status = "UPLOADED"
        audit(
            db,
            user,
            "MEDIA_UPLOADED",
            entity_id=meeting_id,
            details={"size": size, "mime": mime},
        )
        db.commit()
    except BaseException:
        db.rollback()
        storage.delete(key)
        raise
    return {"id": media.id, "duration": duration, "size": size, "mime": mime}


@router.get("/meetings/{meeting_id}/media")
def media(
    meeting_id: str,
    playback: bool = False,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    meeting_access(db, user, meeting_id)
    media = db.scalar(select(MediaFile).where(MediaFile.meeting_id == meeting_id))
    if not media:
        error(404, "NOT_FOUND", "Запись отсутствует.")
    return FileResponse(
        storage.path(
            media.playback_storage_key
            if playback and media.playback_storage_key
            else media.storage_key
        ),
        media_type="audio/mpeg"
        if playback and media.playback_storage_key
        else media.mime,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/meetings/{meeting_id}/process", status_code=202)
def process(
    meeting_id: str,
    data: Process,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    meeting = meeting_access(db, user, meeting_id, edit=True, operator=True)
    locked(db, meeting)
    protocol = check_mutable(db, meeting)
    if protocol and protocol.human_edited:
        error(409, "HUMAN_EDITS", "Создайте новую редакцию для повторного анализа.")
    if data.mode == "FULL":
        if not db.scalar(
            select(MediaFile.id).where(MediaFile.meeting_id == meeting_id)
        ):
            error(409, "NO_MEDIA", "Сначала загрузите запись.")
        if db.scalar(
            select(TranscriptSegment.id).where(
                TranscriptSegment.meeting_id == meeting_id,
                TranscriptSegment.edited_by.is_not(None),
            )
        ):
            error(
                409,
                "HUMAN_EDITS",
                "Транскрипт отредактирован. Используйте анализ текущего транскрипта.",
            )
    elif not db.scalar(
        select(TranscriptSegment.id).where(TranscriptSegment.meeting_id == meeting_id)
    ):
        error(409, "NO_TRANSCRIPT", "Транскрипт отсутствует.")
    job = ProcessingJob(meeting_id=meeting_id, requested_by=user.id, mode=data.mode)
    db.add(job)
    meeting.status = "PROCESSING"
    meeting.processing_status = "QUEUED"
    audit(db, user, "PROCESSING_STARTED", entity_id=meeting_id)
    db.commit()
    return serialize(job)


@router.get("/meetings/{meeting_id}/processing")
def progress(
    meeting_id: str, user=Depends(current_user), db: Session = Depends(get_db)
):
    meeting_access(db, user, meeting_id)
    job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.meeting_id == meeting_id)
        .order_by(ProcessingJob.created_at.desc())
    )
    return (
        serialize(job)
        if job
        else {"state": "IDLE", "stage": "UPLOAD", "progress": 0, "warnings": []}
    )


@router.get("/meetings/{meeting_id}/participants")
def participants(
    meeting_id: str, user=Depends(current_user), db: Session = Depends(get_db)
):
    meeting_access(db, user, meeting_id)
    return [
        serialize(p)
        for p in db.scalars(
            select(Participant)
            .where(Participant.meeting_id == meeting_id)
            .order_by(Participant.full_name)
        )
    ]


def save_person(db, user, meeting, data, person=None):
    check_mutable(db, meeting)
    locked(db, meeting)
    if data.user_id and not db.get(User, data.user_id):
        error(422, "INVALID_USER", "Пользователь не найден.")
    if data.speaker_id:
        if not db.scalar(
            select(TranscriptSegment.id).where(
                TranscriptSegment.meeting_id == meeting.id,
                TranscriptSegment.speaker_id == data.speaker_id,
            )
        ):
            error(422, "INVALID_SPEAKER", "Говорящий не найден.")
        other = db.scalar(
            select(Participant).where(
                Participant.meeting_id == meeting.id,
                Participant.speaker_id == data.speaker_id,
            )
        )
        if other and (not person or other.id != person.id):
            error(409, "SPEAKER_LINKED", "Говорящий уже связан с участником.")
    old_user = person.user_id if person else None
    if not person:
        person = Participant(meeting_id=meeting.id)
        db.add(person)
    for key, value in data.model_dump().items():
        setattr(person, key, value)
    db.flush()
    if data.user_id and not db.scalar(
        select(MeetingAccess.id).where(
            MeetingAccess.meeting_id == meeting.id,
            MeetingAccess.user_id == data.user_id,
        )
    ):
        db.add(MeetingAccess(meeting_id=meeting.id, user_id=data.user_id))
    if (
        old_user
        and old_user != data.user_id
        and not db.scalar(
            select(Participant.id).where(
                Participant.meeting_id == meeting.id, Participant.user_id == old_user
            )
        )
    ):
        db.execute(
            delete(MeetingAccess).where(
                MeetingAccess.meeting_id == meeting.id,
                MeetingAccess.user_id == old_user,
            )
        )
    audit(
        db,
        user,
        "SPEAKER_RENAMED" if data.speaker_id else "PARTICIPANT_UPDATED",
        entity_id=meeting.id,
    )
    db.commit()
    return serialize(person)


@router.post("/meetings/{meeting_id}/participants", status_code=201)
def add_person(
    meeting_id: str,
    data: ParticipantInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    return save_person(
        db, user, meeting_access(db, user, meeting_id, edit=True, operator=True), data
    )


@router.patch("/participants/{person_id}")
def patch_person(
    person_id: str,
    data: ParticipantInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    person = db.get(Participant, person_id)
    if not person:
        error(404, "NOT_FOUND", "Участник не найден.")
    return save_person(
        db,
        user,
        meeting_access(db, user, person.meeting_id, edit=True, operator=True),
        data,
        person,
    )


@router.post("/meetings/{meeting_id}/access")
def grant(
    meeting_id: str,
    data: AccessInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    meeting_access(db, user, meeting_id, edit=True, operator=True)
    if not db.get(User, data.user_id):
        error(422, "INVALID_USER", "Пользователь не найден.")
    access = db.scalar(
        select(MeetingAccess).where(
            MeetingAccess.meeting_id == meeting_id,
            MeetingAccess.user_id == data.user_id,
        )
    )
    if not access:
        access = MeetingAccess(meeting_id=meeting_id, user_id=data.user_id)
        db.add(access)
    access.can_edit = data.can_edit
    audit(
        db,
        user,
        "ACCESS_GRANTED",
        entity_id=meeting_id,
        details={"user_id": data.user_id, "can_edit": data.can_edit},
    )
    db.commit()
    return {"ok": True}


@router.get("/meetings/{meeting_id}/transcript")
def transcript(
    meeting_id: str,
    q: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=500),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    meeting = meeting_access(db, user, meeting_id)
    query = select(TranscriptSegment).where(
        TranscriptSegment.meeting_id == meeting_id,
        TranscriptSegment.generation == meeting.transcript_generation,
    )
    if q:
        query = query.where(TranscriptSegment.text.ilike("%" + q[:200] + "%"))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    people = {
        p.speaker_id: p.full_name
        for p in db.scalars(
            select(Participant).where(
                Participant.meeting_id == meeting_id,
                Participant.speaker_id.is_not(None),
            )
        )
    }
    return {
        "items": [
            {**serialize(s), "speaker_name": people.get(s.speaker_id)}
            for s in db.scalars(
                query.order_by(TranscriptSegment.start_time)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ],
        "total": total,
    }


@router.patch("/transcript/segments/{segment_id}")
def edit_segment(
    segment_id: str,
    data: SegmentPatch,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    segment = db.get(TranscriptSegment, segment_id)
    if not segment:
        error(404, "NOT_FOUND", "Фрагмент не найден.")
    meeting = meeting_access(db, user, segment.meeting_id, edit=True, operator=True)
    check_mutable(db, meeting)
    locked(db, meeting)
    if segment.generation != meeting.transcript_generation:
        error(409, "ARCHIVED_TRANSCRIPT", "Исторический фрагмент нельзя изменять.")
    segment.text = data.text
    segment.edited_by = user.id
    segment.edited_at = now()
    audit(db, user, "TRANSCRIPT_EDITED", "transcript_segment", segment.id)
    db.commit()
    return serialize(segment)


@router.get("/dashboard")
def dashboard(user=Depends(current_user), db: Session = Depends(get_db)):
    condition = visible(user)
    counts = {}
    for name, extra in [
        ("meetings", True),
        ("processing", Meeting.processing_status.in_(["RUNNING", "QUEUED"])),
        ("review", Meeting.protocol_status == "READY_FOR_REVIEW"),
    ]:
        counts[name] = db.scalar(
            select(func.count()).select_from(Meeting).where(condition, extra)
        )
    query = (
        select(ActionItem)
        .join(Meeting, ActionItem.meeting_id == Meeting.id)
        .where(condition)
    )
    if user.role == "PARTICIPANT":
        query = query.join(
            Participant, ActionItem.participant_id == Participant.id
        ).where(Participant.user_id == user.id, Meeting.protocol_status == "APPROVED")
    active = query.where(ActionItem.status.in_(["TODO", "IN_PROGRESS"]))
    counts["active"] = db.scalar(select(func.count()).select_from(active.subquery()))
    counts["overdue"] = db.scalar(
        select(func.count()).select_from(
            active.where(ActionItem.deadline < now()).subquery()
        )
    )
    return counts


@router.get("/transcript/segments/{segment_id}")
def source_segment(
    segment_id: str, user=Depends(current_user), db: Session = Depends(get_db)
):
    segment = db.get(TranscriptSegment, segment_id)
    if not segment:
        error(404, "NOT_FOUND", "Фрагмент не найден.")
    meeting = meeting_access(db, user, segment.meeting_id)
    person = (
        db.scalar(
            select(Participant).where(
                Participant.meeting_id == meeting.id,
                Participant.speaker_id == segment.speaker_id,
            )
        )
        if segment.generation == meeting.transcript_generation and segment.speaker_id
        else None
    )
    return {
        **serialize(segment),
        "speaker_name": person.full_name if person else None,
        "archived": segment.generation != meeting.transcript_generation,
    }


@router.get("/meetings/{meeting_id}/speakers")
def speakers(
    meeting_id: str, user=Depends(current_user), db: Session = Depends(get_db)
):
    meeting = meeting_access(db, user, meeting_id)
    rows = db.execute(
        select(TranscriptSegment.speaker_id, func.count())
        .where(
            TranscriptSegment.meeting_id == meeting_id,
            TranscriptSegment.generation == meeting.transcript_generation,
            TranscriptSegment.speaker_id.is_not(None),
        )
        .group_by(TranscriptSegment.speaker_id)
        .order_by(TranscriptSegment.speaker_id)
    )
    return [
        {"speaker_id": speaker_id, "segment_count": count} for speaker_id, count in rows
    ]
