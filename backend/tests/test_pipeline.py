import shutil
import subprocess
from pathlib import Path

import pytest
from app.core.db import SessionLocal
from app.models import MediaFile, ProcessingJob, Protocol, TranscriptSegment
from app.services.storage import normalize, probe, storage
from app.workers.worker import claim, run_job
from conftest import add_protocol, create_meeting, login
from sqlalchemy import select


def ffmpeg_tools(monkeypatch):
    root = Path("/tmp/audioprotocol-tools/ffmpeg-root/usr/bin")
    ffmpeg = shutil.which("ffmpeg") or (
        str(root / "ffmpeg") if (root / "ffmpeg").exists() else None
    )
    ffprobe = shutil.which("ffprobe") or (
        str(root / "ffprobe") if (root / "ffprobe").exists() else None
    )
    if not ffmpeg or not ffprobe:
        pytest.skip("FFmpeg/ffprobe are required for media integration tests")
    monkeypatch.setenv("FFMPEG_PATH", ffmpeg)
    monkeypatch.setenv("FFPROBE_PATH", ffprobe)
    return ffmpeg


def test_real_audio_video_private_upload(client, monkeypatch, tmp_path):
    ffmpeg = ffmpeg_tools(monkeypatch)
    audio = tmp_path / "audio.wav"
    video = tmp_path / "video.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            str(audio),
        ],
        check=True,
    )
    subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=size=160x120:duration=2",
            "-i",
            str(audio),
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            str(video),
        ],
        check=True,
    )
    for file, mime in [(audio, "audio/wav"), (video, "video/mp4")]:
        mid = create_meeting(client)
        with file.open("rb") as stream:
            result = client.post(
                f"/api/v1/meetings/{mid}/media",
                files={"file": ("../../input.fake", stream, mime)},
            )
        assert result.status_code == 201, result.text
        assert result.json()["duration"] > 1
        assert (
            client.get(
                f"/api/v1/meetings/{mid}/media", headers={"Range": "bytes=0-99"}
            ).status_code
            == 206
        )
        with SessionLocal() as db:
            media = db.scalar(select(MediaFile).where(MediaFile.meeting_id == mid))
            path = storage.path(media.storage_key)
            assert path.name != "../../input.fake"
        target = tmp_path / (mid + ".wav")
        normalize(path, target)
        assert probe(target)[0] >= 1
        login(client, "PARTICIPANT")
        assert client.get(f"/api/v1/meetings/{mid}/media").status_code == 404
        login(client, "ADMIN")
        assert client.delete(f"/api/v1/meetings/{mid}").status_code == 200
        assert not path.exists()


def test_unavailable_asr_no_fake_transcript(client, monkeypatch, tmp_path):
    ffmpeg = ffmpeg_tools(monkeypatch)
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "unavailable")
    source = tmp_path / "source.wav"
    subprocess.run(
        [ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=duration=1", str(source)],
        check=True,
    )
    mid = create_meeting(client)
    with source.open("rb") as stream:
        assert (
            client.post(
                f"/api/v1/meetings/{mid}/media",
                files={"file": ("x.wav", stream, "audio/wav")},
            ).status_code
            == 201
        )
    response = client.post(f"/api/v1/meetings/{mid}/process", json={"mode": "FULL"})
    assert response.status_code == 202
    job_id = claim()
    assert job_id == response.json()["id"]
    assert claim() is None
    run_job(job_id)
    with SessionLocal() as db:
        job = db.get(ProcessingJob, job_id)
        assert job.state == "FAILED" and job.stage == "TRANSCRIBE"
        assert (
            db.scalar(
                select(TranscriptSegment).where(TranscriptSegment.meeting_id == mid)
            )
            is None
        )
        assert db.scalar(select(Protocol).where(Protocol.meeting_id == mid)) is None
    assert (
        client.post(
            f"/api/v1/meetings/{mid}/process", json={"mode": "FULL"}
        ).status_code
        == 202
    )


def test_human_edits_protected(client):
    mid = create_meeting(client)
    add_protocol(mid)
    p = client.get(f"/api/v1/meetings/{mid}/protocol").json()
    patch = {
        key: p[key]
        for key in ["version", "discussion_summary", "final_summary", "warnings"]
    }
    patch["agenda_items"] = [
        {key: x[key] for key in ["title", "summary", "evidence_segment_ids"]}
        for x in p["agenda_items"]
    ]
    patch["decisions"] = [
        {
            key: x[key]
            for key in ["text", "confidence", "requires_review", "evidence_segment_ids"]
        }
        for x in p["decisions"]
    ]
    patch["action_items"] = [
        {
            key: x[key]
            for key in [
                "id",
                "description",
                "assignee_name",
                "participant_id",
                "deadline",
                "status",
                "confidence",
                "requires_review",
                "evidence_segment_ids",
            ]
        }
        for x in p["action_items"]
    ]
    patch["discussion_summary"] = "Проверено человеком"
    response = client.patch(f"/api/v1/meetings/{mid}/protocol", json=patch)
    assert response.status_code == 200, response.text
    assert response.json()["action_items"][0]["id"] == p["action_items"][0]["id"]
    assert (
        client.post(
            f"/api/v1/meetings/{mid}/process", json={"mode": "ANALYSIS"}
        ).status_code
        == 409
    )
    assert (
        client.patch(f"/api/v1/meetings/{mid}/protocol", json=patch).status_code == 409
    )
    patch["version"] = response.json()["version"]
    patch["decisions"][0]["evidence_segment_ids"] = ["foreign-segment"]
    assert (
        client.patch(f"/api/v1/meetings/{mid}/protocol", json=patch).status_code == 422
    )
    assert (
        client.get(f"/api/v1/meetings/{mid}/protocol").json()["discussion_summary"]
        == "Проверено человеком"
    )


def test_stale_jobs_recover_and_utc_dates(client):
    from datetime import timedelta

    from app.models import Meeting, now
    from app.workers.worker import recover_expired

    mid = create_meeting(client)
    with SessionLocal() as db:
        meeting = db.get(Meeting, mid)
        job = ProcessingJob(
            meeting_id=mid,
            requested_by=meeting.created_by,
            state="RUNNING",
            updated_at=now() - timedelta(minutes=6),
        )
        db.add(job)
        db.commit()
    recover_expired()
    assert client.get(f"/api/v1/meetings/{mid}/processing").json()["state"] == "FAILED"
    r = client.patch(
        f"/api/v1/meetings/{mid}", json={"meeting_date": "2026-09-17T10:00:00+05:00"}
    )
    assert r.status_code == 200
    assert r.json()["meeting_date"].startswith("2026-09-17T05:00:00")
    assert (
        client.get("/api/v1/action-items?deadline_before=2026-10-01").status_code == 200
    )


def test_approved_export_frozen_while_task_execution_changes(client):
    mid = create_meeting(client)
    add_protocol(mid)
    login(client, "ADMIN")
    p = client.get(f"/api/v1/meetings/{mid}/protocol").json()
    assert (
        client.post(
            f"/api/v1/meetings/{mid}/protocol/approve", json={"version": p["version"]}
        ).status_code
        == 200
    )
    first = client.get(f"/api/v1/meetings/{mid}/export/docx").content
    assert (
        client.patch(
            "/api/v1/action-items/" + p["action_items"][0]["id"],
            json={"status": "DONE"},
        ).status_code
        == 200
    )
    second = client.get(f"/api/v1/meetings/{mid}/export/docx").content
    from io import BytesIO

    from docx import Document

    def rows(data):
        return [
            [c.text for c in r.cells] for r in Document(BytesIO(data)).tables[0].rows
        ]

    assert rows(first) == rows(second)
    assert rows(second)[1][-1] == "К исполнению"


def test_mediarecorder_webm_and_avi_playback(client, monkeypatch, tmp_path):
    ffmpeg = ffmpeg_tools(monkeypatch)
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "unavailable")
    # A live WebM has no Duration element, just like MediaRecorder output.
    webm = tmp_path / "recording.webm"
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=2",
            "-c:a",
            "libopus",
            "-live",
            "1",
            str(webm),
        ],
        check=True,
    )
    assert probe(webm)[0] > 1.9
    avi = tmp_path / "legacy.avi"
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=size=160x120:duration=2",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=2",
            "-c:v",
            "mpeg4",
            "-c:a",
            "mp3",
            "-shortest",
            str(avi),
        ],
        check=True,
    )
    for path, mime in [(webm, "audio/webm"), (avi, "video/x-msvideo")]:
        mid = create_meeting(client)
        with path.open("rb") as stream:
            result = client.post(
                f"/api/v1/meetings/{mid}/recordings",
                files={"file": (path.name, stream, mime)},
            )
        assert result.status_code == 201, result.text
        assert (
            client.post(
                f"/api/v1/meetings/{mid}/process", json={"mode": "FULL"}
            ).status_code
            == 202
        )
        run_job(claim())
        assert client.get(f"/api/v1/meetings/{mid}").json()["media"][
            "playback_available"
        ]
        result = client.get(f"/api/v1/meetings/{mid}/media?playback=true")
        assert (
            result.status_code == 200 and result.headers["content-type"] == "audio/mpeg"
        )
        with SessionLocal() as db:
            media = db.scalar(select(MediaFile).where(MediaFile.meeting_id == mid))
            keys = [media.storage_key, media.playback_storage_key]
        login(client, "ADMIN")
        assert client.delete(f"/api/v1/meetings/{mid}").status_code == 200
        assert all(not storage.path(key).exists() for key in keys)
