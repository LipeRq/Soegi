"""会社（利用者）ごとのデータとログイン。

1社につき data/companies/<会社コード>/ に、会社の情報・スキルの設定・台帳・書式・資料・データベースを置く。
画面からの要求は、ログインしている会社のフォルダの中だけを読む（他社のフォルダには届かない）。
社員のログインは会社ごとのデータベース（core/store.py）。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Optional

from .config import parse_tax_rate

COMPANY_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
PBKDF2_ITERATIONS = 240_000


def hash_password(password: str, salt: Optional[bytes] = None, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_b64, digest_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(salt_b64), int(iterations))
        return hmac.compare_digest(digest, base64.b64decode(digest_b64))
    except (ValueError, TypeError):
        return False


class TenantError(Exception):
    pass


@dataclass(frozen=True)
class Tenant:
    id: str
    dir: Path
    info: dict

    @property
    def name(self) -> str:
        return self.info["name"]

    @property
    def tax_rate(self) -> Optional[Decimal]:
        raw = self.info.get("tax_rate")
        return None if raw is None or str(raw).strip() == "" else parse_tax_rate(str(raw))

    def path(self, *parts: str) -> Path:
        p = (self.dir / Path(*parts)).resolve()
        if self.dir.resolve() not in p.parents:
            raise TenantError("会社のフォルダの外は読めません。")
        return p

    def public_info(self) -> dict:
        """書類に載せる会社の情報（名前・住所・電話・登録番号・振込先）。"""
        return {k: v for k, v in self.info.items() if isinstance(v, str)}

    @property
    def store(self):
        from .core.store import Store

        return Store(self.dir / "app.db")

    @property
    def ai(self) -> dict:
        """AIの設定（provider・model・monthly_cap_yen・mask_personal_info）。"""
        return dict(self.info.get("ai") or {})


class TenantStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def get(self, company_id: Optional[str]) -> Optional[Tenant]:
        company_id = (company_id or "").strip().lower()
        if not COMPANY_ID_RE.match(company_id):
            return None
        d = self.root / company_id
        info_path = d / "company.json"
        if not info_path.is_file():
            return None
        info = json.loads(info_path.read_text(encoding="utf-8"))
        return Tenant(id=company_id, dir=d, info=info)
