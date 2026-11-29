"""会社ごとのデータベース（SQLite 1ファイル）：社員、記録、使った量。

会社ごとにファイルを分ける（data/companies/<会社>/app.db）。他社のデータとは混ざらず、
解約のときはフォルダごと消せば全部消える。
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Iterator, Optional

from ..tenants import hash_password, verify_password

ROLES = ("admin", "staff")
ROLE_LABELS = {"admin": "管理者", "staff": "一般"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  login_id TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('admin', 'staff')),
  password_hash TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  user_id INTEGER,
  user_name TEXT,
  action TEXT NOT NULL,
  skill_id TEXT,
  detail TEXT
);
CREATE INDEX IF NOT EXISTS audit_at ON audit(at);
CREATE TABLE IF NOT EXISTS usage (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  month TEXT NOT NULL,
  user_id INTEGER,
  skill_id TEXT,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  input_tokens INTEGER NOT NULL,
  output_tokens INTEGER NOT NULL,
  cache_read_tokens INTEGER NOT NULL DEFAULT 0,
  cache_write_tokens INTEGER NOT NULL DEFAULT 0,
  cost_yen TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS usage_month ON usage(month);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL,
  skill_id TEXT NOT NULL,
  title TEXT NOT NULL,
  state TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_user ON jobs(user_id, updated_at);
"""


@dataclass(frozen=True)
class User:
    id: int
    login_id: str
    name: str
    role: str
    active: bool

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def public(self) -> dict:
        return {"id": self.id, "login_id": self.login_id, "name": self.name, "role": self.role, "role_label": ROLE_LABELS[self.role], "active": self.active}


# 仮のパスワードの文字：見まちがえやすい I l 1 O 0 と記号を使わない（口頭やメモで伝えるため）
_PW_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"


def temp_password(n: int = 12) -> str:
    return "".join(secrets.choice(_PW_CHARS) for _ in range(n))


class StoreError(ValueError):
    """画面にそのまま出せる日本語のメッセージ。"""


def _row_user(r: sqlite3.Row) -> User:
    return User(id=r["id"], login_id=r["login_id"], name=r["name"], role=r["role"], active=bool(r["active"]))


_READY: set[str] = set()  # 表を作り終えたデータベース（同じプロセスで2回目からは作らない）


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            key = str(self.path.resolve())
            if key not in _READY or not self.path.exists():
                con.execute("PRAGMA journal_mode=WAL")  # 読みながら書けるように
                con.executescript(SCHEMA)
                _READY.add(key)
            yield con
            con.commit()
        finally:
            con.close()

    # ------------------------------------------------------------ 社員
    def add_user(self, login_id: str, name: str, role: str, password: Optional[str] = None, now: Optional[datetime] = None) -> tuple[User, str]:
        """社員を足す。パスワードを渡さなければ仮のパスワードを作って返す（画面で一度だけ見せる）。"""
        login_id = (login_id or "").strip().lower()
        name = (name or "").strip()
        if not login_id or not all(c.isalnum() or c in "-_." for c in login_id) or len(login_id) > 40:
            raise StoreError("ログインIDは英数字と - _ . で、40文字までにしてください。")
        if not name or len(name) > 40:
            raise StoreError("名前を40文字までで入れてください。")
        if role not in ROLES:
            raise StoreError("役割が正しくありません。")
        password = password or temp_password()
        if len(password) < 8:
            raise StoreError("パスワードは8文字以上にしてください。")
        with self.connect() as con:
            if con.execute("SELECT 1 FROM users WHERE login_id = ?", (login_id,)).fetchone():
                raise StoreError("そのログインIDはもう使われています。")
            cur = con.execute(
                "INSERT INTO users (login_id, name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                (login_id, name, role, hash_password(password), (now or datetime.now()).isoformat(timespec="seconds")),
            )
            return User(cur.lastrowid, login_id, name, role, True), password

    def authenticate(self, login_id: str, password: str) -> Optional[User]:
        with self.connect() as con:
            r = con.execute("SELECT * FROM users WHERE login_id = ?", ((login_id or "").strip().lower(),)).fetchone()
        if r is None:
            verify_password(password, hash_password("x", b"0" * 16))  # 有無を時間で当てられないように
            return None
        if not r["active"] or not verify_password(password, r["password_hash"]):
            return None
        return _row_user(r)

    def get_user(self, user_id: Optional[int]) -> Optional[User]:
        if user_id is None:
            return None
        with self.connect() as con:
            r = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _row_user(r) if r else None

    def users(self) -> list[User]:
        with self.connect() as con:
            return [_row_user(r) for r in con.execute("SELECT * FROM users ORDER BY active DESC, role, login_id")]

    def set_active(self, user_id: int, active: bool) -> User:
        with self.connect() as con:
            r = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if r is None:
                raise StoreError("その社員が見つかりません。")
            if not active and r["role"] == "admin":
                n = con.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1").fetchone()[0]
                if n <= 1:
                    raise StoreError("最後の管理者は止められません。")
            con.execute("UPDATE users SET active = ? WHERE id = ?", (1 if active else 0, user_id))
            r = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _row_user(r)

    def change_password(self, user_id: int, current: str, new: str) -> None:
        """本人がパスワードを変える。今のパスワードが合わなければ変えない。"""
        if len(new or "") < 8:
            raise StoreError("新しいパスワードは8文字以上にしてください。")
        with self.connect() as con:
            r = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if r is None or not verify_password(current or "", r["password_hash"]):
                raise StoreError("今のパスワードが違います。")
            con.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new), user_id))

    def reset_password(self, user_id: int) -> str:
        password = temp_password()
        with self.connect() as con:
            if con.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), user_id)).rowcount != 1:
                raise StoreError("その社員が見つかりません。")
        return password

    # ------------------------------------------------------------ 記録
    def log(self, action: str, user: Optional[User], skill_id: Optional[str] = None, detail: Optional[dict] = None, now: Optional[datetime] = None) -> None:
        with self.connect() as con:
            con.execute(
                "INSERT INTO audit (at, user_id, user_name, action, skill_id, detail) VALUES (?, ?, ?, ?, ?, ?)",
                ((now or datetime.now()).isoformat(timespec="seconds"), user.id if user else None, user.name if user else None,
                 action, skill_id, json.dumps(detail or {}, ensure_ascii=False)),
            )

    def audit(self, limit: int = 200, user_id: Optional[int] = None, skill_id: Optional[str] = None) -> list[dict]:
        q, args = "SELECT * FROM audit WHERE 1=1", []
        if user_id is not None:
            q += " AND user_id = ?"
            args.append(user_id)
        if skill_id:
            q += " AND skill_id = ?"
            args.append(skill_id)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(max(1, min(limit, 1000)))
        with self.connect() as con:
            return [{**dict(r), "detail": json.loads(r["detail"] or "{}")} for r in con.execute(q, args)]

    # ------------------------------------------------------------ 使った量
    def add_usage(self, month: str, user: Optional[User], skill_id: Optional[str], provider: str, model: str,
                  input_tokens: int, output_tokens: int, cache_read: int, cache_write: int, cost_yen: Decimal, now: Optional[datetime] = None) -> None:
        with self.connect() as con:
            con.execute(
                "INSERT INTO usage (at, month, user_id, skill_id, provider, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cost_yen)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ((now or datetime.now()).isoformat(timespec="seconds"), month, user.id if user else None, skill_id, provider, model,
                 int(input_tokens), int(output_tokens), int(cache_read), int(cache_write), str(cost_yen)),
            )

    def month_cost(self, month: str) -> Decimal:
        with self.connect() as con:
            rows = con.execute("SELECT cost_yen FROM usage WHERE month = ?", (month,)).fetchall()
        return sum((Decimal(r["cost_yen"]) for r in rows), Decimal("0"))

    def month_summary(self, month: str) -> dict:
        with self.connect() as con:
            by_skill = con.execute(
                "SELECT skill_id, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens FROM usage WHERE month = ? GROUP BY skill_id ORDER BY skill_id",
                (month,),
            ).fetchall()
            costs = con.execute("SELECT skill_id, cost_yen FROM usage WHERE month = ?", (month,)).fetchall()
        cost_by_skill: dict = {}
        for r in costs:
            cost_by_skill[r["skill_id"]] = cost_by_skill.get(r["skill_id"], Decimal("0")) + Decimal(r["cost_yen"])
        return {
            "month": month,
            "skills": [{"skill_id": r["skill_id"], "calls": r["calls"], "input_tokens": r["input_tokens"] or 0, "output_tokens": r["output_tokens"] or 0,
                        "cost_yen": str(cost_by_skill.get(r["skill_id"], Decimal("0")))} for r in by_skill],
            "cost_yen": str(sum(cost_by_skill.values(), Decimal("0"))),
        }

    # ------------------------------------------------------------ 最近の履歴（社員ごと。本人にしか見えない）
    MAX_JOB_STATE = 2_000_000  # 1件の大きさ（文字）
    KEEP_JOBS = 50             # 社員ごとに残す件数（古いものから消す）

    def save_job(self, user: User, skill_id: str, title: str, state: dict, job_id: Optional[int] = None, now: Optional[datetime] = None) -> int:
        body = json.dumps(state, ensure_ascii=False)
        if len(body) > self.MAX_JOB_STATE:
            raise StoreError("この仕事は大きすぎて、履歴に残せません。")
        at = (now or datetime.now()).isoformat(timespec="seconds")
        title = (title or "").strip()[:80] or "業務"
        with self.connect() as con:
            if job_id is not None:
                cur = con.execute("UPDATE jobs SET title = ?, state = ?, updated_at = ? WHERE id = ? AND user_id = ? AND skill_id = ?",
                                  (title, body, at, job_id, user.id, skill_id))
                if cur.rowcount == 1:
                    return job_id
            cur = con.execute("INSERT INTO jobs (user_id, skill_id, title, state, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                              (user.id, skill_id, title, body, at, at))
            new_id = cur.lastrowid
            con.execute("DELETE FROM jobs WHERE user_id = ? AND id NOT IN (SELECT id FROM jobs WHERE user_id = ? ORDER BY updated_at DESC, id DESC LIMIT ?)",
                        (user.id, user.id, self.KEEP_JOBS))
            return new_id

    def jobs(self, user: User, limit: int = 20) -> list[dict]:
        with self.connect() as con:
            rows = con.execute("SELECT id, skill_id, title, updated_at FROM jobs WHERE user_id = ? ORDER BY updated_at DESC, id DESC LIMIT ?",
                               (user.id, max(1, min(limit, 50)))).fetchall()
        return [dict(r) for r in rows]

    def job(self, user: User, job_id: int) -> Optional[dict]:
        with self.connect() as con:
            r = con.execute("SELECT * FROM jobs WHERE id = ? AND user_id = ?", (job_id, user.id)).fetchone()
        if r is None:
            return None
        return {"id": r["id"], "skill_id": r["skill_id"], "title": r["title"], "updated_at": r["updated_at"], "state": json.loads(r["state"])}
