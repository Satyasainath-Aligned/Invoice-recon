"""Application settings loaded from environment variables and an optional .env file."""
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CORS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:5180",
    "http://127.0.0.1:5180",
)
DEFAULT_JWT_SECRET = "dev-only-insecure-secret-change-me-in-production-32chars"
APP_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DB_PATH = (APP_ROOT / "database" / "db" / "dev.db").as_posix()


def load_dotenv(path: Path | None = None) -> None:
    """Read KEY=VALUE lines from .env into os.environ without overwriting existing keys."""
    candidates = [path] if path is not None else [Path(".env"), APP_ROOT / ".env"]
    for candidate in candidates:
        if not candidate.exists():
            continue
        for raw_line in candidate.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())
        break


@dataclass(frozen=True)
class Settings:
    """Typed runtime configuration."""

    app_name: str
    environment: str
    database_url: str
    jwt_secret: str
    jwt_expire_minutes: int
    cors_origins: tuple[str, ...]


def get_settings() -> Settings:
    """Build current settings from environment variables."""
    load_dotenv()
    raw_cors = os.environ.get("CORS_ORIGINS", "")
    cors = tuple(o.strip() for o in raw_cors.split(",") if o.strip()) or DEFAULT_CORS
    env = os.environ.get("APP_ENV", "dev").strip() or "dev"
    secret = os.environ.get("JWT_SECRET", "").strip()
    if not secret:
        if env in {"prod", "production"}:
            raise RuntimeError("JWT_SECRET must be set in production environments.")
        secret = DEFAULT_JWT_SECRET
    elif len(secret) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters long.")

    return Settings(
        app_name=os.environ.get("APP_NAME", "invoice-reconciliation-app"),
        environment=env,
        database_url=os.environ.get("DATABASE_URL", "").strip() or f"sqlite:///{DEFAULT_DB_PATH}",
        jwt_secret=secret,
        jwt_expire_minutes=int(os.environ.get("JWT_EXPIRE_MINUTES", "60")),
        cors_origins=cors,
    )
