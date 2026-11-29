"""設定（.env から読む）。値の意味は .env.example を参照。"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    return default if not raw else raw in {"1", "true", "yes", "on"}


def _path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else BASE_DIR / p


def parse_tax_rate(raw: str) -> Decimal:
    """0 以上 1 未満、小数6桁まで（Excel の数式と1円単位で一致させるため）。"""
    try:
        rate = Decimal(str(raw).strip())
    except InvalidOperation as e:
        raise ValueError(f"税率が数として読めません: {raw!r}") from e
    if not rate.is_finite() or not (0 <= rate < 1) or rate.as_tuple().exponent < -6:
        raise ValueError(f"税率は 0 以上 1 未満、小数6桁までで書いてください（10% なら 0.10）: {raw!r}")
    return rate


def _ratio(name: str, default: str) -> float:
    raw = (os.getenv(name) or default).strip()
    try:
        v = float(raw)
    except ValueError as e:
        raise ValueError(f"{name} が数として読めません: {raw!r}") from e
    if not 0.0 <= v <= 1.0:
        raise ValueError(f"{name} は 0〜1 で書いてください: {raw!r}")
    return v


@dataclass(frozen=True)
class Settings:
    mock_mode: bool
    llm_provider: str
    anthropic_api_key: str | None
    anthropic_model: str
    anthropic_effort: str
    anthropic_fallbacks: bool
    openai_api_key: str | None
    openai_model: str
    default_tax_rate: Decimal
    confidence_threshold: float
    max_upload_bytes: int
    companies_dir: Path
    secret_key: str
    secret_key_is_random: bool
    cookie_secure: bool
    timezone: ZoneInfo


def load_settings() -> Settings:
    secret = os.getenv("SECRET_KEY") or ""
    mb = float(os.getenv("MAX_UPLOAD_MB") or "10")
    if not 0 < mb <= 50:
        raise ValueError("MAX_UPLOAD_MB は 0 より大きく 50 以下で書いてください")
    return Settings(
        mock_mode=_bool("MOCK_MODE", False),
        llm_provider=(os.getenv("LLM_PROVIDER") or "anthropic").strip().lower(),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        anthropic_model=os.getenv("ANTHROPIC_MODEL") or "claude-opus-5-5",
        anthropic_effort=os.getenv("ANTHROPIC_EFFORT") or "medium",
        anthropic_fallbacks=_bool("ANTHROPIC_FALLBACKS", True),
        openai_api_key=os.getenv("OPENAI_API_KEY") or None,
        openai_model=os.getenv("OPENAI_MODEL") or "gpt-4.1",
        default_tax_rate=parse_tax_rate(os.getenv("TAX_RATE") or "0.10"),
        confidence_threshold=_ratio("CONFIDENCE_THRESHOLD", "0.8"),
        max_upload_bytes=int(mb * 1024 * 1024),
        companies_dir=_path("COMPANIES_DIR", BASE_DIR / "data" / "companies"),
        secret_key=secret or secrets.token_urlsafe(32),
        secret_key_is_random=not secret,
        cookie_secure=_bool("COOKIE_SECURE", False),
        timezone=ZoneInfo(os.getenv("TIMEZONE") or "Asia/Tokyo"),
    )
