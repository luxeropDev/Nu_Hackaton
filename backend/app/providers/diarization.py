import os
from pathlib import Path
from typing import Protocol

from ..schemas import SpeakerTurn
from .transcription import ProviderUnavailable


class DiarizationProvider(Protocol):
    def diarize(self, path: Path) -> list[SpeakerTurn]: ...


class PyannoteDiarization:
    def _pipeline(self):
        token = os.getenv("HF_TOKEN")
        if not token:
            raise ProviderUnavailable("Диаризация недоступна: не задан HF_TOKEN.")
        try:
            from pyannote.audio import Pipeline
        except ImportError as exc:
            raise ProviderUnavailable(
                "Диаризация недоступна: установите optional requirements-diarization.txt."
            ) from exc
        try:
            return Pipeline.from_pretrained(
                "pyannote/speaker-diarization-3.1", use_auth_token=token
            )
        except Exception as exc:
            raise ProviderUnavailable(
                "Диаризация недоступна: проверьте HF_TOKEN и лицензии моделей pyannote."
            ) from exc

    def diarize(self, path):
        pipeline = self._pipeline()
        result = pipeline(str(path))
        return [
            SpeakerTurn(speaker_id=speaker, start=turn.start, end=turn.end)
            for turn, _, speaker in result.itertracks(yield_label=True)
        ]


def diarization_provider():
    if os.getenv("DIARIZATION_PROVIDER") == "pyannote":
        return PyannoteDiarization()
    raise ProviderUnavailable("Диаризация не настроена; говорящий неизвестен.")


def merge_speaker(segment, turns):
    overlap = [
        (max(0, min(segment.end, t.end) - max(segment.start, t.start)), t.speaker_id)
        for t in turns
    ]
    if not overlap:
        return None
    duration, speaker = max(overlap)
    return speaker if duration > (segment.end - segment.start) * 0.5 else None
