import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DBSession

from ..core.config import SECURE_COOKIE
from ..core.db import get_db
from ..core.security import audit, current_user, error, hasher
from ..models import Session, User, now
from ..schemas import Login

router = APIRouter(prefix="/auth", tags=["Authentication"])
attempts = defaultdict(deque)
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(24))


def public_user(user):
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "active": user.active,
    }


@router.post("/login")
def login(
    data: Login, request: Request, response: Response, db: DBSession = Depends(get_db)
):
    key = request.client.host if request.client else "unknown"
    queue = attempts[key]
    while queue and queue[0] < time.monotonic() - 300:
        queue.popleft()
    if len(queue) >= 10:
        error(429, "RATE_LIMITED", "Слишком много попыток. Подождите 5 минут.")
    queue.append(time.monotonic())
    user = db.scalar(select(User).where(User.email == data.email.lower().strip()))
    try:
        valid = hasher.verify(
            user.password_hash if user else DUMMY_HASH,
            data.password,
        )
    except Exception:
        valid = False
    if not valid or not user or not user.active:
        error(401, "INVALID_LOGIN", "Неверная почта или пароль.")
    token = secrets.token_urlsafe(48)
    db.execute(delete(Session).where(Session.expires_at < now()))
    db.add(
        Session(
            token_hash=hashlib.sha256(token.encode()).hexdigest(),
            user_id=user.id,
            expires_at=now() + timedelta(hours=12),
        )
    )
    audit(db, user, "LOGIN", "user", user.id)
    db.commit()
    response.set_cookie(
        "ap_session",
        token,
        httponly=True,
        secure=SECURE_COOKIE,
        samesite="strict",
        max_age=43200,
        path="/",
    )
    return public_user(user)


@router.get("/me")
def me(user=Depends(current_user)):
    return public_user(user)


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: DBSession = Depends(get_db),
):
    db.execute(
        delete(Session).where(
            Session.token_hash
            == hashlib.sha256(
                request.cookies.get("ap_session", "").encode()
            ).hexdigest()
        )
    )
    db.commit()
    response.delete_cookie("ap_session", path="/")
    return {"ok": True}
