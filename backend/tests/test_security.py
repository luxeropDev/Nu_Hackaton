from io import BytesIO

from app.core.db import SessionLocal
from app.models import (
    ActionItem,
    AuditLog,
    MeetingAccess,
    Participant,
    User,
)
from conftest import add_protocol, create_meeting, login
from docx import Document
from pypdf import PdfReader
from sqlalchemy import select


def grant(meeting_id, role, edit=False):
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.role == role))
        db.add(MeetingAccess(meeting_id=meeting_id, user_id=u.id, can_edit=edit))
        db.commit()
        return u.id


def test_auth(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "operator@test.local", "password": "wrong"},
        ).status_code
        == 401
    )
    user = login(client, "OPERATOR")
    assert client.get("/api/v1/auth/me").json()["id"] == user["id"]
    assert client.cookies.get("ap_session")
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_rbac_and_idor(client):
    mid = create_meeting(client)
    sid = add_protocol(mid)
    login(client, "PARTICIPANT")
    for path in [
        "",
        "/media",
        "/transcript",
        "/protocol",
        "/participants",
        "/processing",
        "/export/pdf",
    ]:
        assert client.get("/api/v1/meetings/" + mid + path).status_code == 404, path
    assert client.get("/api/v1/meetings").json()["total"] == 0
    assert (
        client.patch(
            "/api/v1/transcript/segments/" + sid, json={"text": "Hacked"}
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/meetings",
            json={"title": "X", "meeting_date": "2026-01-01T00:00:00Z"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/admin/users").status_code == 403
    assert (
        client.post(
            "/api/v1/meetings/" + mid + "/protocol/approve", json={"version": 1}
        ).status_code
        == 403
    )
    grant(mid, "PARTICIPANT")
    assert client.get("/api/v1/meetings/" + mid).status_code == 200
    assert client.get("/api/v1/meetings/" + mid + "/protocol").status_code == 403
    assert (
        client.patch(
            "/api/v1/transcript/segments/" + sid, json={"text": "Hacked"}
        ).status_code
        == 403
    )


def test_transcript_preserves_raw_and_mapping(client):
    mid = create_meeting(client)
    sid = add_protocol(mid)
    r = client.patch(
        "/api/v1/transcript/segments/" + sid, json={"text": "Исправленный текст"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["raw_text"] != "Исправленный текст"
    assert r.json()["edited_at"]
    r = client.post(
        "/api/v1/meetings/" + mid + "/participants",
        json={"full_name": "Дана Ахметова", "speaker_id": "SPEAKER_00"},
    )
    assert r.status_code == 201, r.text
    assert (
        client.get("/api/v1/meetings/" + mid + "/transcript?q=Исправленный").json()[
            "items"
        ][0]["speaker_name"]
        == "Дана Ахметова"
    )
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "TRANSCRIPT_EDITED"))


def test_protocol_approval_revisions_and_exports(client):
    mid = create_meeting(client)
    sid = add_protocol(mid)
    p = client.get("/api/v1/meetings/" + mid + "/protocol").json()
    assert (
        p["action_items"][0]["deadline"] is None
        and p["action_items"][0]["assignee_name"] is None
    )
    grant(mid, "MANAGER", True)
    login(client, "MANAGER")
    assert (
        client.post(
            "/api/v1/meetings/" + mid + "/protocol/approve", json={"version": 99}
        ).status_code
        == 409
    )
    r = client.post(
        "/api/v1/meetings/" + mid + "/protocol/approve", json={"version": p["version"]}
    )
    assert r.status_code == 200, r.text
    approved = r.json()
    assert approved["approved_at"]
    assert approved["status"] == "APPROVED"
    docx = client.get("/api/v1/meetings/" + mid + "/export/docx")
    assert docx.status_code == 200
    doc = Document(BytesIO(docx.content))
    assert "ПРОТОКОЛ" in "\n".join(p.text for p in doc.paragraphs)
    pdf = client.get("/api/v1/meetings/" + mid + "/export/pdf")
    assert pdf.status_code == 200, pdf.text[:200]
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
    assert "Ә Қ Ғ Ң Ө Ұ Ү Һ І" in text
    login(client, "OPERATOR")
    assert (
        client.patch(
            "/api/v1/transcript/segments/" + sid, json={"text": "Silent change"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/meetings/" + mid + "/process", json={"mode": "ANALYSIS"}
        ).status_code
        == 409
    )
    r = client.post(
        "/api/v1/meetings/" + mid + "/protocol/revision",
        json={"version": approved["version"]},
    )
    assert r.status_code == 200, r.text
    versions = client.get("/api/v1/meetings/" + mid + "/protocol/revisions").json()
    assert len(versions) >= 2


def test_action_permissions(client):
    mid = create_meeting(client)
    add_protocol(mid)
    participant = grant(mid, "PARTICIPANT")
    with SessionLocal() as db:
        person = Participant(
            meeting_id=mid, full_name="PARTICIPANT", user_id=participant
        )
        db.add(person)
        db.flush()
        task = db.scalar(select(ActionItem).where(ActionItem.meeting_id == mid))
        task.participant_id = person.id
        tid = task.id
        db.commit()
    grant(mid, "MANAGER")
    login(client, "MANAGER")
    p = client.get("/api/v1/meetings/" + mid + "/protocol").json()
    assert (
        client.post(
            "/api/v1/meetings/" + mid + "/protocol/approve",
            json={"version": p["version"]},
        ).status_code
        == 200
    )
    login(client, "PARTICIPANT")
    assert client.get("/api/v1/action-items").json()["total"] == 1
    assert (
        client.patch("/api/v1/action-items/" + tid, json={"status": "DONE"}).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/action-items/" + tid, json={"status": "CANCELLED"}
        ).status_code
        == 403
    )
    with SessionLocal() as db:
        task = db.get(ActionItem, tid)
        task.participant_id = None
        db.commit()
    assert (
        client.patch("/api/v1/action-items/" + tid, json={"status": "TODO"}).status_code
        == 403
    )


def test_upload_validation(client, monkeypatch):
    mid = create_meeting(client)
    assert (
        client.post(
            "/api/v1/meetings/" + mid + "/media",
            files={"file": ("../../x.exe", b"executable", "application/x-msdownload")},
        ).status_code
        == 415
    )
    from app.core.security import error
    from app.services import storage as module

    monkeypatch.setattr(module, "MAX_UPLOAD_SIZE", 10)
    r = client.post(
        "/api/v1/meetings/" + mid + "/media",
        files={"file": ("x.mp3", b"x" * 11, "audio/mpeg")},
    )
    assert r.status_code == 413
    monkeypatch.setattr(module, "MAX_UPLOAD_SIZE", 1000)

    def invalid(path):
        error(422, "MEDIA_INVALID", "Неверная запись")

    monkeypatch.setattr(module, "probe", invalid)
    r = client.post(
        "/api/v1/meetings/" + mid + "/media",
        files={"file": ("x.mp3", b"not mp3", "audio/mpeg")},
    )
    assert r.status_code == 422
    assert not list(module.MEDIA_ROOT.glob("*.media"))


def test_origin(client):
    login(client, "OPERATOR")
    assert (
        client.post(
            "/api/v1/meetings",
            headers={"Origin": "https://evil.example"},
            json={"title": "x", "meeting_date": "2026-01-01T00:00:00Z"},
        ).status_code
        == 403
    )
