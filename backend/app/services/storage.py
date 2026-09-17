import json
import math
import os
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Protocol

from fastapi import UploadFile
from starlette.concurrency import run_in_threadpool

from ..core.config import MAX_UPLOAD_SIZE, MEDIA_ROOT
from ..core.security import error


class StorageService(Protocol):
    def path(self, key: str) -> Path: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def path(self, key):
        if Path(key).name != key or "/" in key or "\\" in key:
            raise ValueError("Invalid storage key")
        MEDIA_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
        return MEDIA_ROOT / key

    def delete(self, key):
        self.path(key).unlink(missing_ok=True)


storage = LocalStorage()


def executable(name):
    return os.getenv(name.upper() + "_PATH", name)


def probe(path):
    try:
        result = subprocess.run(
            [
                executable("ffprobe"),
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-format_whitelist",
                "mp3,wav,mov,avi,matroska,webm",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            timeout=30,
            check=True,
        )
        info = json.loads(result.stdout)
    except FileNotFoundError:
        error(503, "FFMPEG_UNAVAILABLE", "FFmpeg/ffprobe не установлены на сервере.")
    except (subprocess.SubprocessError, ValueError):
        error(
            422, "MEDIA_INVALID", "Файл не является корректной аудио- или видеозаписью."
        )
    formats = set(info.get("format", {}).get("format_name", "").split(","))
    if not formats.intersection(
        {"mp3", "wav", "mov", "mp4", "m4a", "avi", "matroska", "webm"}
    ):
        error(415, "MEDIA_FORMAT_UNSUPPORTED", "Формат файла не поддерживается.")
    if not any(x.get("codec_type") == "audio" for x in info.get("streams", [])):
        error(422, "NO_AUDIO", "В записи отсутствует аудиодорожка.")
    try:
        duration = float(info["format"]["duration"])
    except (KeyError, ValueError):
        duration = packet_duration(path)
    if not math.isfinite(duration) or duration <= 0 or duration > 12 * 3600:
        error(422, "MEDIA_DURATION", "Длительность должна быть от 0 до 12 часов.")
    video = any(x.get("codec_type") == "video" for x in info["streams"])
    if "webm" in formats:
        mime = "video/webm" if video else "audio/webm"
    elif "matroska" in formats:
        mime = "video/x-matroska" if video else "audio/webm"
    elif "avi" in formats:
        mime = "video/x-msvideo"
    elif "wav" in formats:
        mime = "audio/wav"
    elif "mp3" in formats:
        mime = "audio/mpeg"
    else:
        mime = "video/mp4" if video else "audio/mp4"
    return duration, mime


async def save_upload(file: UploadFile):
    allowed = {
        "audio/mpeg",
        "audio/mp3",
        "audio/wav",
        "audio/x-wav",
        "audio/mp4",
        "audio/x-m4a",
        "video/mp4",
        "video/x-msvideo",
        "video/avi",
        "video/x-matroska",
        "audio/webm",
        "video/webm",
        "application/octet-stream",
    }
    if (file.content_type or "").split(";")[0] not in allowed:
        error(415, "MEDIA_FORMAT_UNSUPPORTED", "Тип файла не поддерживается.")
    key = uuid.uuid4().hex + ".media"
    path = storage.path(key)
    size = 0
    try:
        with path.open("xb") as output:
            os.chmod(path, 0o600)
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_SIZE:
                    error(413, "MEDIA_TOO_LARGE", "Превышен допустимый размер записи.")
                output.write(chunk)
        duration, mime = await run_in_threadpool(probe, path)
        return key, size, duration, mime
    except BaseException:
        storage.delete(key)
        raise
    finally:
        await file.close()


def normalize(source, target):
    subprocess.run(
        [
            executable("ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-protocol_whitelist",
            "file,pipe",
            "-format_whitelist",
            "mp3,wav,mov,avi,matroska,webm",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(target),
        ],
        capture_output=True,
        timeout=1800,
        check=True,
    )


def packet_duration(path):
    # MediaRecorder WebM often has no duration header. Read packet timestamps
    # incrementally, with bounded memory and a hard process timeout.
    process = subprocess.Popen(
        [
            executable("ffprobe"),
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-format_whitelist",
            "mp3,wav,mov,avi,matroska,webm",
            "-select_streams",
            "a:0",
            "-show_entries",
            "packet=pts_time,duration_time",
            "-of",
            "csv=p=0",
            str(path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    timer = threading.Timer(30, process.kill)
    timer.start()
    first = None
    last = 0.0
    try:
        for line in process.stdout:
            values = line.strip().split(",")
            try:
                start = float(values[0])
                length = (
                    float(values[1]) if len(values) > 1 and values[1] != "N/A" else 0
                )
            except (ValueError, IndexError):
                continue
            if not math.isfinite(start) or not math.isfinite(length):
                continue
            first = start if first is None else min(first, start)
            last = max(last, start + length)
        if process.wait() != 0 or first is None:
            error(422, "MEDIA_INVALID", "Не удалось определить длительность записи.")
        return last - first
    finally:
        timer.cancel()
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()


def create_playback(source, key):
    subprocess.run(
        [
            executable("ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            str(storage.path(key)),
        ],
        capture_output=True,
        timeout=1800,
        check=True,
    )
