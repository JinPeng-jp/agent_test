"""Load repo .env into os.environ before Settings() runs (fixes uvicorn cwd / import order issues)."""

from __future__ import annotations

from pathlib import Path


def repo_root() -> Path:
    # This file: backend/app/env_bootstrap.py -> parents[2] == repo root
    return Path(__file__).resolve().parents[2]


def load_repo_dotenv() -> None:
    root = repo_root()
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(root / "backend" / ".env")
    load_dotenv(root / ".env", override=True)
    try:
        from app.core.config import get_settings

        get_settings.cache_clear()
    except ImportError:
        pass
