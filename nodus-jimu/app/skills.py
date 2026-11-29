"""スキル（任せる業務1つ分）の読み込み。

会社ごとに data/companies/<会社>/skills/*.yaml を置く。中身は「型」と「設定」と「使える役割」だけ。
会社ごとにプログラムは書かない。新しい種類の業務は、型（app/jobs/）を1つ足して全社で使う。

    type: invoice_batch        # 型
    name: 請求書をまとめて作る
    note: 取引先ぜんぶの1か月分
    roles: [admin]             # 使える役割（admin・staff）
    order: 20                  # ボタンの並び順
    home: true                 # はじめの画面に大きく出す（3つまで）
    settings:                  # 型ごとの設定（ファイルは会社のフォルダからの場所）
      customers: customers.csv
      ...
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from .tenants import Tenant

# 型 → 設定に必ず要るもの（ファイルの場所）
TYPES: dict[str, tuple[str, ...]] = {
    "estimate": ("master", "template", "template_map"),
    "invoice_batch": ("customers", "deliveries", "master", "template", "template_map"),
    "notice_batch": ("records", "customers", "rules"),
    "knowledge_qa": (),
    "job_post": (),
    "reply": (),
}
# 頼みごとの振り分け（reader.Route.job）→ 型
JOB_TO_TYPE = {"estimate": "estimate", "invoices": "invoice_batch", "notices": "notice_batch", "question": "knowledge_qa",
               "job_post": "job_post", "reply": "reply"}
ROLES = ("admin", "staff")
SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


class SkillError(ValueError):
    pass


@dataclass(frozen=True)
class Skill:
    id: str
    type: str
    name: str
    note: str
    roles: tuple[str, ...]
    order: int
    settings: dict[str, Any] = field(default_factory=dict)
    home: bool = False  # はじめの画面に大きく出す（3つまで）

    def allows(self, role: str) -> bool:
        return role in self.roles

    def file(self, tenant: Tenant, key: str) -> Path:
        return tenant.path(str(self.settings[key]))

    def public(self) -> dict:
        return {"id": self.id, "type": self.type, "name": self.name, "note": self.note, "home": self.home}


def _load_one(path: Path) -> Skill:
    sid = path.stem
    if not SKILL_ID_RE.match(sid):
        raise SkillError(f"スキルのファイル名が正しくありません: {path.name}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise SkillError(f"{path.name} の書き方が正しくありません。") from e
    if not isinstance(raw, dict):
        raise SkillError(f"{path.name} の書き方が正しくありません。")
    stype = raw.get("type")
    if stype not in TYPES:
        raise SkillError(f"{path.name}：型 {stype!r} はありません（{', '.join(TYPES)}）。")
    name = str(raw.get("name") or "").strip()
    if not name:
        raise SkillError(f"{path.name}：name がありません。")
    roles = tuple(raw.get("roles") or ROLES)
    if not roles or any(r not in ROLES for r in roles):
        raise SkillError(f"{path.name}：roles は admin・staff から選んでください。")
    settings = raw.get("settings") or {}
    if not isinstance(settings, dict):
        raise SkillError(f"{path.name}：settings の書き方が正しくありません。")
    missing = [k for k in TYPES[stype] if not settings.get(k)]
    if missing:
        raise SkillError(f"{path.name}：settings に {', '.join(missing)} がありません。")
    try:
        order = int(raw.get("order", 100))
    except (TypeError, ValueError) as e:
        raise SkillError(f"{path.name}：order は数で書いてください。") from e
    return Skill(id=sid, type=stype, name=name, note=str(raw.get("note") or ""), roles=roles, order=order, settings=settings, home=bool(raw.get("home")))


def load_skills(tenant: Tenant) -> list[Skill]:
    d = tenant.path("skills")
    if not d.is_dir():
        return []
    skills = [_load_one(p) for p in sorted(d.glob("*.yaml"))]
    for s in skills:  # ファイルの場所が会社のフォルダの外を指していないか（tenant.path が確かめる）
        for key in TYPES[s.type]:
            s.file(tenant, key)
    return sorted(skills, key=lambda s: (s.order, s.id))


def load_skills_safe(tenant: Tenant) -> tuple[list[Skill], list[str]]:
    """書き方の誤ったスキルだけを外して読む。（使えるスキル, 誤りの説明）。誤りは管理者の画面に出す。"""
    from .tenants import TenantError

    d = tenant.path("skills")
    if not d.is_dir():
        return [], []
    skills, errors = [], []
    for p in sorted(d.glob("*.yaml")):
        try:
            s = _load_one(p)
            for key in TYPES[s.type]:
                s.file(tenant, key)
            skills.append(s)
        except (SkillError, TenantError) as e:
            errors.append(str(e))
    return sorted(skills, key=lambda s: (s.order, s.id)), errors


def skill_for(skills: list[Skill], role: str, skill_id: Optional[str] = None, stype: Optional[str] = None) -> Optional[Skill]:
    for s in skills:
        if s.allows(role) and (skill_id is None or s.id == skill_id) and (stype is None or s.type == stype):
            return s
    return None
