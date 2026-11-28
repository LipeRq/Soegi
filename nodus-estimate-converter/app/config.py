"""設定（.env から読む）。値の意味は .env.example を参照。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else BASE_DIR / p


def _tax_rate(name: str, default: str) -> Decimal:
    """消費税率。0 以上 1 未満、小数6桁まで（Excel の数式 ROUND(…,6) と1円単位で一致させるため）。"""
    raw = (os.getenv(name) or default).strip()
    try:
        rate = Decimal(raw)
    except InvalidOperation as e:
        raise ValueError(f"{name} が数として読めません: {raw!r}") from e
    if not rate.is_finite() or not (0 <= rate < 1) or rate.as_tuple().exponent < -6:
        raise ValueError(f"{name} は 0 以上 1 未満、小数6桁までで書いてください（10% なら 0.10）: {raw!r}")
    return rate


def _ratio(name: str, default: str) -> float:
    raw = (os.getenv(name) or default).strip()
    try:
        v = float(raw)
    except ValueError as e:
        raise ValueError(f"{name} が数として読めません: {raw!r}") from e
    if not (0.0 <= v <= 1.0):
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
    tax_rate: Decimal
    confidence_threshold: float
    max_upload_bytes: int
    master_path: Path
    template_path: Path
    template_map_path: Path
    samples_dir: Path
    own_company_names: tuple[str, ...] = field(default_factory=tuple)


def load_settings() -> Settings:
    own = tuple(s.strip() for s in (os.getenv("OWN_COMPANY_NAMES") or "").split("|") if s.strip())
    return Settings(
        mock_mode=_bool("MOCK_MODE", False),
        llm_provider=(os.getenv("LLM_PROVIDER") or "anthropic").strip().lower(),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        anthropic_model=os.getenv("ANTHROPIC_MODEL") or "claude-opus-5-5",
        anthropic_effort=os.getenv("ANTHROPIC_EFFORT") or "medium",
        anthropic_fallbacks=_bool("ANTHROPIC_FALLBACKS", True),
        openai_api_key=os.getenv("OPENAI_API_KEY") or None,
        openai_model=os.getenv("OPENAI_MODEL") or "gpt-4.1",
        tax_rate=_tax_rate("TAX_RATE", "0.10"),
        confidence_threshold=_ratio("CONFIDENCE_THRESHOLD", "0.8"),
        max_upload_bytes=int(float(os.getenv("MAX_UPLOAD_MB") or "10") * 1024 * 1024),
        master_path=_path("PRICE_MASTER_PATH", BASE_DIR / "data" / "price_master.csv"),
        template_path=_path("TEMPLATE_PATH", BASE_DIR / "data" / "template_estimate.xlsx"),
        template_map_path=_path("TEMPLATE_MAP_PATH", BASE_DIR / "data" / "template_map.json"),
        samples_dir=_path("SAMPLES_DIR", BASE_DIR / "data" / "samples"),
        own_company_names=own,
    )
