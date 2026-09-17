import os
from pathlib import Path

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./audioprotocol.db")
MEDIA_ROOT = Path(os.getenv("MEDIA_STORAGE_PATH", "./private_media")).resolve()
MAX_UPLOAD_SIZE = int(os.getenv("MAX_UPLOAD_SIZE", str(250 * 1024 * 1024)))
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"
SECURE_COOKIE = os.getenv("APP_ENV", "development") == "production"
