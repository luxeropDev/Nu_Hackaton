from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, select

from ..core.security import audit, error
from ..models import (
    ActionItem,
    AgendaItem,
    Decision,
    Meeting,
    Participant,
    Protocol,
    ProtocolRevision,
    TranscriptSegment,
)


def serialize(obj):
    from datetime import datetime, timezone

    values = {c.name: getattr(obj, c.key) for c in obj.__table__.columns}
    for key, value in values.items():
        if isinstance(value, datetime):
            values[key] = (
                value.replace(tzinfo=timezone.utc)
                if value.tzinfo is None
                else value.astimezone(timezone.utc)
            )
    return jsonable_encoder(values)


def protocol_data(db, meeting_id):
    protocol = db.scalar(select(Protocol).where(Protocol.meeting_id == meeting_id))
    if not protocol:
        error(404, "NOT_FOUND", "Протокол ещё не создан.")
    value = serialize(protocol)
    value["agenda_items"] = [
        serialize(x)
        for x in db.scalars(
            select(AgendaItem)
            .where(AgendaItem.meeting_id == meeting_id)
            .order_by(AgendaItem.position, AgendaItem.id)
        )
    ]
    value["decisions"] = [
        serialize(x)
        for x in db.scalars(
            select(Decision)
            .where(Decision.meeting_id == meeting_id)
            .order_by(Decision.position, Decision.id)
        )
    ]
    value["action_items"] = [
        serialize(x)
        for x in db.scalars(
            select(ActionItem)
            .where(ActionItem.meeting_id == meeting_id)
            .order_by(ActionItem.created_at)
        )
    ]
    return value


def snapshot(db, protocol, user=None):
    if db.scalar(
        select(ProtocolRevision.id).where(
            ProtocolRevision.meeting_id == protocol.meeting_id,
            ProtocolRevision.version == protocol.version,
        )
    ):
        return
    value = protocol_data(db, protocol.meeting_id)
    value["transcript_sources"] = [
        serialize(x)
        for x in db.scalars(
            select(TranscriptSegment).where(
                TranscriptSegment.meeting_id == protocol.meeting_id
            )
        )
    ]
    value["participants_snapshot"] = [
        serialize(x)
        for x in db.scalars(
            select(Participant).where(Participant.meeting_id == protocol.meeting_id)
        )
    ]
    value["meeting_snapshot"] = serialize(db.get(Meeting, protocol.meeting_id))
    db.add(
        ProtocolRevision(
            meeting_id=protocol.meeting_id,
            version=protocol.version,
            snapshot=value,
            created_by=user.id if user else None,
        )
    )


def check_mutable(db, meeting):
    protocol = db.scalar(select(Protocol).where(Protocol.meeting_id == meeting.id))
    if protocol and protocol.status == "APPROVED":
        error(
            409, "PROTOCOL_LOCKED", "Создайте новую редакцию утверждённого протокола."
        )
    return protocol


def save_analysis(db, meeting, result, user=None, human=False):
    protocol = check_mutable(db, meeting)
    if protocol and not human and protocol.human_edited:
        error(409, "HUMAN_EDITS", "Создайте новую редакцию перед повторным анализом.")
    segment_ids = set(
        db.scalars(
            select(TranscriptSegment.id).where(
                TranscriptSegment.meeting_id == meeting.id,
                TranscriptSegment.generation == meeting.transcript_generation,
            )
        )
    )
    for item in [*result.agenda_items, *result.decisions, *result.action_items]:
        if not set(item.evidence_segment_ids).issubset(segment_ids):
            error(
                422, "INVALID_EVIDENCE", "Источник должен принадлежать этому совещанию."
            )
    existing = {
        x.id: x
        for x in db.scalars(
            select(ActionItem).where(ActionItem.meeting_id == meeting.id)
        )
    }
    supplied_ids = [x.id for x in result.action_items if getattr(x, "id", None)]
    if len(supplied_ids) != len(set(supplied_ids)):
        error(422, "DUPLICATE_TASK", "Повторяющееся поручение.")
    for item in result.action_items:
        participant_id = getattr(item, "participant_id", None)
        if participant_id:
            person = db.get(Participant, participant_id)
            if not person or person.meeting_id != meeting.id:
                error(422, "INVALID_ASSIGNEE", "Участник не принадлежит совещанию.")
        if getattr(item, "id", None) and item.id not in existing:
            error(422, "INVALID_TASK", "Поручение не принадлежит совещанию.")
    if protocol:
        snapshot(db, protocol, user)
        protocol.version += 1
    else:
        protocol = Protocol(meeting_id=meeting.id)
        db.add(protocol)
    for model in (AgendaItem, Decision):
        db.execute(delete(model).where(model.meeting_id == meeting.id))
    for position, item in enumerate(result.agenda_items):
        db.add(
            AgendaItem(meeting_id=meeting.id, position=position, **item.model_dump())
        )
    for position, item in enumerate(result.decisions):
        db.add(Decision(meeting_id=meeting.id, position=position, **item.model_dump()))
    kept = set()
    for item in result.action_items:
        values = item.model_dump()
        task_id = values.pop("id", None)
        task = existing.get(task_id) if task_id else None
        if task:
            kept.add(task_id)
            for key, value in values.items():
                setattr(task, key, value)
        else:
            db.add(ActionItem(meeting_id=meeting.id, **values))
    for task_id, task in existing.items():
        if task_id not in kept:
            db.delete(task)
    protocol.discussion_summary = result.discussion_summary
    protocol.final_summary = result.final_summary
    protocol.warnings = result.warnings
    protocol.human_edited = human
    protocol.status = "READY_FOR_REVIEW"
    protocol.approved_by = None
    protocol.approved_at = None
    meeting.protocol_status = "READY_FOR_REVIEW"
    meeting.status = "READY_FOR_REVIEW"
    audit(
        db,
        user,
        "PROTOCOL_EDITED" if human else "PROTOCOL_GENERATED",
        entity_id=meeting.id,
    )
    db.flush()
    return protocol
