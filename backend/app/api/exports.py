from types import SimpleNamespace

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..core.security import audit, current_user, error, meeting_access
from ..exports.generator import docx_bytes, pdf_bytes
from ..models import Participant, ProtocolRevision, User
from ..services.protocols import protocol_data
from .protocol import readable

router = APIRouter(tags=["Exports"])


@router.get("/meetings/{meeting_id}/export/{format}")
def export(
    meeting_id: str,
    format: str,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    if format not in ("docx", "pdf"):
        error(404, "NOT_FOUND", "Формат экспорта не найден.")
    meeting = meeting_access(db, user, meeting_id)
    readable(db, user, meeting)
    protocol = protocol_data(db, meeting_id)
    if protocol["status"] == "APPROVED":
        approved = db.scalar(
            select(ProtocolRevision)
            .where(
                ProtocolRevision.meeting_id == meeting_id,
                ProtocolRevision.version == protocol["version"],
            )
            .order_by(ProtocolRevision.created_at.desc())
        )
        if approved:
            protocol = approved.snapshot
    people = list(
        db.scalars(
            select(Participant)
            .where(Participant.meeting_id == meeting_id)
            .order_by(Participant.full_name)
        )
    )
    if protocol["status"] == "APPROVED" and protocol.get("meeting_snapshot"):
        meeting = SimpleNamespace(**protocol["meeting_snapshot"])
        people = [SimpleNamespace(**x) for x in protocol["participants_snapshot"]]
    approver = (
        db.get(User, protocol["approved_by"]) if protocol["approved_by"] else None
    )
    content = (docx_bytes if format == "docx" else pdf_bytes)(
        meeting, people, protocol, approver.full_name if approver else "Не указан"
    )
    audit(
        db,
        user,
        "EXPORT_CREATED",
        entity_id=meeting_id,
        details={"format": format, "version": protocol["version"]},
    )
    db.commit()
    mime = (
        "application/pdf"
        if format == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return Response(
        content,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="protocol-v{protocol["version"]}.{format}"',
            "Cache-Control": "private, no-store",
        },
    )
