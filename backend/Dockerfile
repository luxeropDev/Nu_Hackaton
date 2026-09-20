FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ARG LOCAL_ASR=false
RUN if [ "$LOCAL_ASR" = "true" ]; then pip install --no-cache-dir faster-whisper==1.2.1; fi
COPY . .
RUN useradd --uid 10001 --create-home app && mkdir -p /data/media /models && chown -R app:app /app /data /models && chmod 700 /data/media
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
FROM base AS diarization
USER root
RUN pip install --no-cache-dir -r requirements-diarization.txt
USER app

FROM base AS runtime
