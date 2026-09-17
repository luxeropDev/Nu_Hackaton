import os

os.environ["DATABASE_URL"] = "sqlite:////tmp/audioprotocol-tests.db"
os.environ["MEDIA_STORAGE_PATH"] = "/tmp/audioprotocol-test-media"
import pytest
from app.core.db import Base, SessionLocal, engine
from app.core.security import hasher
from app.main import app
from app.models import User
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def database():
    from app.core.config import MEDIA_ROOT

    MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    for path in MEDIA_ROOT.glob("*.media"):
        path.unlink()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        for role in ["ADMIN", "OPERATOR", "MANAGER", "PARTICIPANT"]:
            db.add(
                User(
                    email=role.lower() + "@test.local",
                    full_name=role,
                    password_hash=hasher.hash("correct-password-123"),
                    role=role,
                )
            )
        db.commit()
    from app.api.auth import attempts

    attempts.clear()
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def login(client, role):
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": role.lower() + "@test.local",
            "password": "correct-password-123",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_meeting(client):
    login(client, "OPERATOR")
    r = client.post(
        "/api/v1/meetings",
        json={"title": "Совещание Ә Қ Ғ", "meeting_date": "2026-09-16T10:00:00Z"},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def add_protocol(meeting_id):
    from app.models import Meeting, TranscriptSegment
    from app.schemas import MeetingAnalysis
    from app.services.protocols import save_analysis

    with SessionLocal() as db:
        s = TranscriptSegment(
            meeting_id=meeting_id,
            start_time=0,
            end_time=5,
            text="Решили запустить пилот. Нужно закончить отчёт.",
            raw_text="Решили запустить пилот. Нужно закончить отчёт.",
            speaker_id="SPEAKER_00",
        )
        db.add(s)
        db.flush()
        result = MeetingAnalysis.model_validate(
            {
                "agenda_items": [
                    {
                        "title": "Пилот",
                        "summary": "Запуск",
                        "evidence_segment_ids": [s.id],
                    }
                ],
                "discussion_summary": "Обсудили пилот",
                "decisions": [
                    {
                        "text": "Запустить пилот",
                        "confidence": 1,
                        "evidence_segment_ids": [s.id],
                    }
                ],
                "action_items": [
                    {
                        "description": "Закончить отчёт",
                        "assignee_name": None,
                        "deadline": None,
                        "confidence": 1,
                        "evidence_segment_ids": [s.id],
                    }
                ],
                "final_summary": "Пилот одобрен. Ә Қ Ғ Ң Ө Ұ Ү Һ І",
                "warnings": [],
            }
        )
        save_analysis(db, db.get(Meeting, meeting_id), result)
        db.commit()
        return s.id
