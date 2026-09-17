from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..core.security import audit, current_user, error, meeting_access, role, visible
from ..models import (
    ActionItem,
    Meeting,
    Participant,
    Protocol,
    ProtocolRevision,
    now,
)
from ..schemas import ProtocolPatch, Review, TaskPatch
from ..services.protocols import protocol_data, save_analysis, serialize, snapshot
from .meetings import locked

router = APIRouter(tags=["Protocols and action items"])


def readable(db, user, meeting):
    protocol = db.scalar(select(Protocol).where(Protocol.meeting_id == meeting.id))
    if not protocol:
        error(404, "NOT_FOUND", "Протокол ещё не создан.")
    if user.role == "PARTICIPANT" and protocol.status != "APPROVED":
        error(403, "DRAFT_PRIVATE", "Протокол ещё не утверждён.")
    return protocol


@router.get("/meetings/{meeting_id}/protocol")
def get_protocol(
    meeting_id: str, user=Depends(current_user), db: Session = Depends(get_db)
):
    readable(db, user, meeting_access(db, user, meeting_id))
    return protocol_data(db, meeting_id)


@router.patch("/meetings/{meeting_id}/protocol")
def edit_protocol(
    meeting_id: str,
    data: ProtocolPatch,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    meeting = meeting_access(db, user, meeting_id, edit=True)
    locked(db, meeting)
    protocol = db.scalar(
        select(Protocol).where(Protocol.meeting_id == meeting_id).with_for_update()
    )
    if not protocol or protocol.version != data.version:
        error(409, "VERSION_CONFLICT", "Протокол изменён. Обновите страницу.")
    save_analysis(db, meeting, data, user, human=True)
    db.commit()
    return protocol_data(db, meeting_id)


@router.post("/meetings/{meeting_id}/protocol/approve")
def approve(
    meeting_id: str,
    data: Review,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    role(user, "ADMIN", "MANAGER")
    meeting = meeting_access(db, user, meeting_id)
    locked(db, meeting)
    protocol = db.scalar(
        select(Protocol).where(Protocol.meeting_id == meeting_id).with_for_update()
    )
    if not protocol or protocol.version != data.version:
        error(409, "VERSION_CONFLICT", "Обновите протокол перед утверждением.")
    if protocol.status != "READY_FOR_REVIEW":
        error(409, "INVALID_STATE", "Протокол не готов к утверждению.")
    snapshot(db, protocol, user)
    protocol.status = "APPROVED"
    protocol.approved_by = user.id
    protocol.approved_at = now()
    protocol.human_edited = True
    protocol.review_note = data.note
    protocol.version += 1
    meeting.protocol_status = "APPROVED"
    meeting.status = "APPROVED"
    audit(
        db,
        user,
        "PROTOCOL_APPROVED",
        entity_id=meeting_id,
        details={"version": protocol.version},
    )
    db.flush()
    snapshot(db, protocol, user)
    db.commit()
    return protocol_data(db, meeting_id)


@router.post("/meetings/{meeting_id}/protocol/reject")
def reject(
    meeting_id: str,
    data: Review,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    role(user, "ADMIN", "MANAGER")
    meeting = meeting_access(db, user, meeting_id)
    locked(db, meeting)
    protocol = db.scalar(
        select(Protocol).where(Protocol.meeting_id == meeting_id).with_for_update()
    )
    if not protocol or protocol.version != data.version:
        error(409, "VERSION_CONFLICT", "Обновите протокол.")
    if protocol.status != "READY_FOR_REVIEW":
        error(409, "INVALID_STATE", "Можно вернуть только протокол на проверке.")
    snapshot(db, protocol, user)
    protocol.status = "REJECTED"
    protocol.review_note = data.note
    protocol.version += 1
    meeting.protocol_status = "REJECTED"
    audit(db, user, "PROTOCOL_REJECTED", entity_id=meeting_id)
    db.commit()
    return protocol_data(db, meeting_id)


@router.post("/meetings/{meeting_id}/protocol/revision")
def revision(
    meeting_id: str,
    data: Review,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    meeting = meeting_access(db, user, meeting_id, edit=True)
    locked(db, meeting)
    protocol = db.scalar(
        select(Protocol).where(Protocol.meeting_id == meeting_id).with_for_update()
    )
    if not protocol or protocol.version != data.version:
        error(409, "VERSION_CONFLICT", "Обновите протокол.")
    snapshot(db, protocol, user)
    protocol.version += 1
    protocol.status = "DRAFT"
    protocol.human_edited = False
    protocol.approved_at = None
    protocol.approved_by = None
    meeting.protocol_status = "DRAFT"
    meeting.status = "TRANSCRIBED"
    audit(db, user, "PROTOCOL_REVISION_CREATED", entity_id=meeting_id)
    db.commit()
    return protocol_data(db, meeting_id)


@router.get("/meetings/{meeting_id}/protocol/revisions")
def revisions(
    meeting_id: str, user=Depends(current_user), db: Session = Depends(get_db)
):
    meeting = meeting_access(db, user, meeting_id)
    readable(db, user, meeting)
    role(user, "ADMIN", "OPERATOR", "MANAGER")
    return [
        serialize(x)
        for x in db.scalars(
            select(ProtocolRevision)
            .where(ProtocolRevision.meeting_id == meeting_id)
            .order_by(ProtocolRevision.created_at.desc())
        )
    ]


def task_state(task):
    if (
        task.deadline
        and task.status in ("TODO", "IN_PROGRESS")
        and task.deadline.replace(tzinfo=timezone.utc) < now()
    ):
        return "OVERDUE"
    return task.status


@router.get("/action-items")
def tasks(
    meeting_id: str = "",
    assignee: str = "",
    status: str = "",
    mine: bool = False,
    deadline_before: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=100),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    query = (
        select(ActionItem, Meeting.title, Participant.full_name)
        .join(Meeting, ActionItem.meeting_id == Meeting.id)
        .outerjoin(Participant, ActionItem.participant_id == Participant.id)
        .join(Protocol, Protocol.meeting_id == Meeting.id)
        .where(visible(user))
    )
    if user.role == "PARTICIPANT" or mine:
        query = query.where(
            Participant.user_id == user.id, Protocol.status == "APPROVED"
        )
    if meeting_id:
        query = query.where(Meeting.id == meeting_id)
    if assignee:
        query = query.where(Participant.id == assignee)
    if status == "OVERDUE":
        query = query.where(
            ActionItem.deadline < now(), ActionItem.status.in_(["TODO", "IN_PROGRESS"])
        )
    elif status:
        query = query.where(ActionItem.status == status)
    if deadline_before:
        from datetime import datetime

        try:
            cutoff = datetime.fromisoformat(deadline_before)
        except ValueError:
            error(422, "INVALID_DATE", "Некорректная дата.")
        if cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=timezone.utc)
            if len(deadline_before) == 10:
                cutoff += timedelta(days=1, microseconds=-1)
        query = query.where(ActionItem.deadline <= cutoff)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(
        query.order_by(
            ActionItem.deadline.asc().nullslast(), ActionItem.created_at.desc()
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "items": [
            {
                **serialize(t),
                "display_status": task_state(t),
                "meeting_title": title,
                "assignee_name": name or t.assignee_name,
            }
            for t, title, name in rows
        ],
        "total": total,
    }


@router.patch("/action-items/{task_id}")
def update_task(
    task_id: str,
    data: TaskPatch,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    task = db.get(ActionItem, task_id)
    if not task:
        error(404, "NOT_FOUND", "Поручение не найдено.")
    meeting = meeting_access(db, user, task.meeting_id)
    if user.role == "PARTICIPANT":
        person = (
            db.get(Participant, task.participant_id) if task.participant_id else None
        )
        readable(db, user, meeting)
        if not person or person.user_id != user.id:
            error(403, "FORBIDDEN", "Можно изменять только свои поручения.")
        if data.status == "CANCELLED":
            error(403, "FORBIDDEN", "Отмена доступна руководителю.")
    else:
        meeting_access(db, user, task.meeting_id, edit=True)
    task.status = data.status
    audit(
        db, user, "ACTION_ITEM_UPDATED", "action_item", task.id, {"status": data.status}
    )
    db.commit()
    return {**serialize(task), "display_status": task_state(task)}
