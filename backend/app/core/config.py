from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _dotenv_files() -> tuple[str, ...]:
    """Absolute paths so .env loads regardless of process cwd (e.g. uvicorn from backend/)."""
    root = _repo_root()
    return (
        str(root / "backend" / ".env"),
        str(root / ".env"),
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_dotenv_files(),
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    openai_api_key: str = Field(default="", validation_alias="OPENAI_API_KEY")

    @field_validator("openai_api_key", mode="before")
    @classmethod
    def strip_api_key(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip()
        return v
    openai_base_url: str | None = Field(default=None, validation_alias="OPENAI_BASE_URL")
    default_model: str = Field(default="gpt-4o-mini", validation_alias="DEFAULT_MODEL")
    data_dir: Path = Field(default=Path("data"), validation_alias="DATA_DIR")
    cors_origins: str = Field(
        default="http://127.0.0.1:5173,http://localhost:5173",
        validation_alias="CORS_ORIGINS",
    )
    enable_tools: bool = Field(default=True, validation_alias="ENABLE_TOOLS")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if not s.data_dir.is_absolute():
        root = _repo_root()
        s.data_dir = (root / s.data_dir).resolve()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    return s


def mask_secret(key: str) -> str:
    if not key:
        return "(empty)"
    if len(key) <= 8:
        return "***"
    return f"{key[:4]}...{key[-4:]}"
