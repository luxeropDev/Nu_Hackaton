import sys
import types

import pytest
from app.core.rate_limit import LoginRateLimiter
from app.providers.diarization import PyannoteDiarization
from app.providers.transcription import FasterWhisperTranscription, ProviderUnavailable


def test_faster_whisper_model_is_cached(monkeypatch):
    created = []

    class FakeModel:
        def __init__(self, *args, **kwargs):
            created.append((args, kwargs))

    monkeypatch.setitem(
        sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel)
    )
    monkeypatch.setenv("WHISPER_MODEL", "tiny")
    FasterWhisperTranscription._models.clear()
    assert FasterWhisperTranscription._model() is FasterWhisperTranscription._model()
    assert len(created) == 1


def test_pyannote_requires_token(monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    with pytest.raises(ProviderUnavailable, match="HF_TOKEN"):
        PyannoteDiarization()._pipeline()


def test_local_rate_limit_and_production_fail_closed():
    limiter = LoginRateLimiter(redis_url="", production=False)
    assert limiter.allow("127.0.0.1")
    strict = LoginRateLimiter(redis_url="", production=True)
    assert not strict.allow("127.0.0.1")
