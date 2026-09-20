import os
import tempfile
import threading
import wave
from pathlib import Path
from typing import Protocol

import httpx

from ..schemas import TranscriptionResult


class ProviderUnavailable(Exception):
    pass


class TranscriptionProvider(Protocol):
    def transcribe(
        self, media_path: Path, language: str | None
    ) -> TranscriptionResult: ...


class OpenAITranscription:
    def _request(self, media_path, language):
        key = os.getenv("AI_API_KEY")
        if not key:
            raise ProviderUnavailable("Не задан AI_API_KEY для распознавания.")
        data = {
            "model": os.getenv("ASR_MODEL", "whisper-1"),
            "response_format": "verbose_json",
            "timestamp_granularities[]": "segment",
        }
        if language:
            data["language"] = language
        with media_path.open("rb") as stream, httpx.Client(timeout=600) as client:
            response = client.post(
                os.getenv("AI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
                + "/audio/transcriptions",
                headers={"Authorization": f"Bearer {key}"},
                data=data,
                files={"file": (media_path.name, stream, "audio/wav")},
            )
        response.raise_for_status()
        value = response.json()
        return TranscriptionResult(
            language=language
            or {"russian": "ru", "kazakh": "kk", "english": "en"}.get(
                value.get("language"),
                value.get("language") if len(value.get("language", "")) == 2 else None,
            ),
            duration=value["duration"],
            segments=[
                {"start": x["start"], "end": x["end"], "text": x["text"]}
                for x in value["segments"]
                if x["text"].strip()
            ],
        )

    def transcribe(self, media_path, language=None):
        if media_path.stat().st_size <= 24 * 1024 * 1024:
            return self._request(media_path, language)
        # The media service supplies a mono 16 kHz PCM WAV. Exact sample offsets
        # avoid accumulating timestamp drift across lengthy recordings.
        segments = []
        detected = None
        with (
            wave.open(str(media_path), "rb") as source,
            tempfile.TemporaryDirectory() as directory,
        ):
            sample_rate = source.getframerate()
            total_frames = source.getnframes()
            offset = 0
            while offset < total_frames:
                frames = min(600 * sample_rate, total_frames - offset)
                chunk_path = Path(directory) / "chunk.wav"
                with wave.open(str(chunk_path), "wb") as target:
                    target.setparams(source.getparams())
                    remaining = frames
                    while remaining:
                        count = min(16000, remaining)
                        target.writeframes(source.readframes(count))
                        remaining -= count
                part = self._request(chunk_path, language)
                detected = part.language
                for segment in part.segments:
                    segment.start += offset / sample_rate
                    segment.end += offset / sample_rate
                    segments.append(segment)
                offset += frames
        return TranscriptionResult(
            language=detected, duration=total_frames / sample_rate, segments=segments
        )


class FasterWhisperTranscription:
    _models = {}
    _lock = threading.Lock()

    @classmethod
    def _model(cls):
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ProviderUnavailable(
                "Установите faster-whisper для локального распознавания."
            ) from exc
        model_name = os.getenv("WHISPER_MODEL", "small")
        device = os.getenv("WHISPER_DEVICE", "cpu")
        compute_type = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
        threads = int(os.getenv("WHISPER_CPU_THREADS", "0"))
        key = (model_name, device, compute_type, threads)
        with cls._lock:
            if key not in cls._models:
                kwargs = {"device": device, "compute_type": compute_type}
                if threads > 0:
                    kwargs["cpu_threads"] = threads
                cls._models[key] = WhisperModel(model_name, **kwargs)
            return cls._models[key]

    def transcribe(self, media_path, language=None):
        model = self._model()
        segments, info = model.transcribe(
            str(media_path), language=language, vad_filter=True
        )
        return TranscriptionResult(
            language=info.language,
            duration=info.duration,
            segments=[
                {"start": s.start, "end": s.end, "text": s.text}
                for s in segments
                if s.text.strip()
            ],
        )


def transcription_provider():
    provider = os.getenv("TRANSCRIPTION_PROVIDER", "unavailable")
    if provider == "openai":
        return OpenAITranscription()
    if provider == "faster_whisper":
        return FasterWhisperTranscription()
    raise ProviderUnavailable(
        "Распознавание не настроено. Выберите TRANSCRIPTION_PROVIDER."
    )
