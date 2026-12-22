"""Application settings loaded from environment variables, secret files, and an optional .env file."""
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

DEFAULT_CORS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:5180",
    "http://127.0.0.1:5180",
)
DEFAULT_JWT_SECRET = "dev-only-insecure-secret-change-me-in-production-32chars"
VALID_ENVS = ("dev", "test", "staging", "prod", "production")
VALID_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
APP_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DB_PATH = (APP_ROOT / "database" / "db" / "dev.db").as_posix()


class SettingsError(ValueError):
    """Raised when runtime configuration is missing or unsafe for the active environment."""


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


def read_secret(name: str, default: str | None = None) -> str | None:
    """Read a secret from `<NAME>_FILE` first (Docker/K8s/Secrets Manager), else `<NAME>`, else default."""
    file_var = f"{name}_FILE"
    file_path = os.environ.get(file_var, "").strip()
    if file_path:
        path = Path(file_path)
        if not path.exists():
            raise SettingsError(f"{file_var}: {file_path} not found")
        return path.read_text(encoding="utf-8").rstrip("\r\n")
    value = os.environ.get(name)
    return value if value is not None else default


def build_database_url() -> str:
    """Return DATABASE_URL if set; else build PostgreSQL URL from DB_* parts; else local SQLite."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return url
    host = os.environ.get("DB_HOST", "").strip()
    if not host:
        return f"sqlite:///{DEFAULT_DB_PATH}"
    user = os.environ.get("DB_USER", "app")
    password = read_secret("DB_PASSWORD", "") or ""
    port = os.environ.get("DB_PORT", "5432")
    name = os.environ.get("DB_NAME", "reconcile_db")
    return f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}/{name}"


def mask_url(url: str) -> str:
    """Hide credentials in a database URL before logging or printing."""
    return re.sub(r"://([^:/@]+):[^@]*@", r"://\1:***@", url)


@dataclass(frozen=True)
class Settings:
    """Typed runtime configuration (secrets hidden from repr)."""

    app_name: str
    environment: str
    database_url: str = field(repr=False)
    jwt_secret: str = field(repr=False)
    jwt_expire_minutes: int
    cors_origins: tuple[str, ...]
    log_level: str = "INFO"
    debug: bool = False

    def summary(self) -> str:
        jwt_state = f"set ({len(self.jwt_secret)} characters)" if self.jwt_secret else "not set"
        return (
            f"APP_ENV={self.environment} | database={mask_url(self.database_url)} | "
            f"JWT_SECRET {jwt_state} | LOG_LEVEL={self.log_level} | DEBUG={self.debug}"
        )


def get_settings() -> Settings:
    """Build and validate settings from environment variables and secret files."""
    load_dotenv()
    raw_cors = os.environ.get("CORS_ORIGINS", "")
    cors = tuple(o.strip() for o in raw_cors.split(",") if o.strip()) or DEFAULT_CORS
    env = os.environ.get("APP_ENV", "dev").strip().lower() or "dev"
    log_level = os.environ.get("LOG_LEVEL", "INFO").strip().upper() or "INFO"
    debug = os.environ.get("DEBUG", "").strip().lower() in ("1", "true", "yes")
    db_url = build_database_url()
    secret = (read_secret("JWT_SECRET", "") or "").strip()

    problems: list[str] = []
    if env not in VALID_ENVS:
        problems.append(f"APP_ENV must be one of {', '.join(VALID_ENVS)}, got {env!r}")
    if log_level not in VALID_LOG_LEVELS:
        problems.append(f"LOG_LEVEL must be one of {', '.join(VALID_LOG_LEVELS)}, got {log_level!r}")

    strict = env in {"staging", "prod", "production"}
    if strict:
        if not db_url.startswith("postgresql"):
            problems.append(f"{env} requires a PostgreSQL database URL")
        if len(secret) < 32 or secret.startswith(("change-me", "dev-only-insecure")):
            problems.append("JWT_SECRET must be at least 32 characters and not use a placeholder value")
        if debug:
            problems.append(f"DEBUG must be off in {env}")
        if "*" in cors:
            problems.append("CORS_ORIGINS must not contain '*' in staging/prod")
    else:
        if not secret:
            secret = DEFAULT_JWT_SECRET
        elif len(secret) < 32:
            problems.append("JWT_SECRET must be at least 32 characters long")

    if problems:
        raise SettingsError("; ".join(problems))

    return Settings(
        app_name=os.environ.get("APP_NAME", "invoice-reconciliation-app"),
        environment=env,
        database_url=db_url,
        jwt_secret=secret,
        jwt_expire_minutes=int(os.environ.get("JWT_EXPIRE_MINUTES", "60")),
        cors_origins=cors,
        log_level=log_level,
        debug=debug,
    )
