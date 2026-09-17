import os

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..core.security import audit, current_user, error, hasher, role
from ..models import AuditLog, User
from ..models import Session as LoginSession
from ..schemas import UserCreate, UserPatch
from ..services.protocols import serialize
from .auth import public_user

router = APIRouter(tags=["Administration"])


@router.get("/users/directory")
def directory(user=Depends(current_user), db: Session = Depends(get_db)):
    role(user, "ADMIN", "OPERATOR")
    return [
        {"id": x.id, "full_name": x.full_name, "role": x.role}
        for x in db.scalars(
            select(User)
            .where(User.active.is_(True))
            .order_by(User.full_name)
            .limit(1000)
        )
    ]


@router.get("/admin/users")
def users(
    page: int = Query(1, ge=1),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    role(user, "ADMIN")
    return {
        "items": [
            public_user(x)
            for x in db.scalars(
                select(User).order_by(User.created_at).offset((page - 1) * 50).limit(50)
            )
        ],
        "total": db.scalar(select(func.count()).select_from(User)),
    }


@router.post("/admin/users", status_code=201)
def create_user(
    data: UserCreate, user=Depends(current_user), db: Session = Depends(get_db)
):
    role(user, "ADMIN")
    email = data.email.lower().strip()
    if db.scalar(select(User.id).where(User.email == email)):
        error(409, "USER_EXISTS", "Пользователь уже существует.")
    target = User(
        email=email,
        full_name=data.full_name,
        password_hash=hasher.hash(data.password),
        role=data.role,
    )
    db.add(target)
    db.flush()
    audit(db, user, "USER_CREATED", "user", target.id)
    db.commit()
    return public_user(target)


@router.patch("/admin/users/{user_id}")
def change(
    user_id: str,
    data: UserPatch,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    role(user, "ADMIN")
    target = db.get(User, user_id)
    if not target:
        error(404, "NOT_FOUND", "Пользователь не найден.")
    if target.id == user.id and (
        data.role and data.role != "ADMIN" or data.active is False
    ):
        error(409, "SELF_LOCKOUT", "Нельзя лишить себя доступа администратора.")
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is None:
            error(422, "INVALID_INPUT", "Поле не может быть пустым.")
        setattr(target, key, value)
    db.execute(delete(LoginSession).where(LoginSession.user_id == target.id))
    audit(
        db,
        user,
        "USER_ROLE_CHANGED",
        "user",
        target.id,
        {"role": target.role, "active": target.active},
    )
    db.commit()
    return public_user(target)


@router.get("/admin/audit-log")
def logs(
    page: int = Query(1, ge=1),
    action: str = "",
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    role(user, "ADMIN")
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action == action)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    return {
        "items": [
            serialize(x)
            for x in db.scalars(
                query.order_by(AuditLog.timestamp.desc())
                .offset((page - 1) * 50)
                .limit(50)
            )
        ],
        "total": total,
    }


@router.get("/admin/settings")
def settings(user=Depends(current_user)):
    role(user, "ADMIN")
    return {
        "transcription_provider": os.getenv("TRANSCRIPTION_PROVIDER", "unavailable"),
        "diarization_provider": os.getenv("DIARIZATION_PROVIDER", "unavailable"),
        "analysis_provider": os.getenv("ANALYSIS_PROVIDER", "unavailable"),
        "ai_key_configured": bool(os.getenv("AI_API_KEY")),
        "max_upload_size": int(os.getenv("MAX_UPLOAD_SIZE", str(250 * 1024 * 1024))),
        "configuration": "Настройки провайдеров задаются в окружении сервера; секреты через UI не отображаются.",
    }
