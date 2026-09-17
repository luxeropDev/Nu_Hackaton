import hashlib
from datetime import datetime, timezone

from argon2 import PasswordHasher
from fastapi import Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DBSession

from ..models import AuditLog, Meeting, MeetingAccess, Session, User
from .db import get_db

hasher = PasswordHasher()


def error(status, code, message):
    raise HTTPException(status, detail={"code": code, "message": message})


def audit(db, user, action, entity="meeting", entity_id=None, details=None):
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            entity_type=entity,
            entity_id=entity_id,
            details=details or {},
        )
    )


def current_user(request: Request, db: DBSession = Depends(get_db)):
    token = request.cookies.get("ap_session", "")
    session = (
        db.get(Session, hashlib.sha256(token.encode()).hexdigest()) if token else None
    )
    if not session or session.expires_at.replace(tzinfo=timezone.utc) < datetime.now(
        timezone.utc
    ):
        error(401, "UNAUTHENTICATED", "Войдите в систему.")
    user = db.get(User, session.user_id)
    if not user or not user.active:
        error(401, "UNAUTHENTICATED", "Учётная запись недоступна.")
    request.state.user_id = user.id
    return user


def role(user, *roles):
    if user.role not in roles:
        error(403, "FORBIDDEN", "Недостаточно прав.")


def visible(user):
    if user.role == "ADMIN":
        return True
    return or_(
        Meeting.created_by == user.id,
        Meeting.id.in_(
            select(MeetingAccess.meeting_id).where(MeetingAccess.user_id == user.id)
        ),
    )


def meeting_access(db, user, meeting_id, edit=False, operator=False):
    query = select(Meeting).where(Meeting.id == meeting_id, visible(user))
    if edit:
        query = query.with_for_update()
    meeting = db.scalar(query)
    if not meeting:
        error(404, "NOT_FOUND", "Совещание не найдено.")
    if operator:
        role(user, "ADMIN", "OPERATOR")
    if edit:
        if user.role == "ADMIN":
            return meeting
        if user.role == "OPERATOR" and meeting.created_by == user.id:
            return meeting
        access = db.scalar(
            select(MeetingAccess).where(
                MeetingAccess.meeting_id == meeting.id, MeetingAccess.user_id == user.id
            )
        )
        if user.role in ("OPERATOR", "MANAGER") and access and access.can_edit:
            return meeting
        error(403, "FORBIDDEN", "Редактирование недоступно.")
    return meeting
