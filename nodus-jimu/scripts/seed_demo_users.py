"""見本の会社に、見本の社員を作る（パスワードは見本用。README に書いてある）。

    python scripts/seed_demo_users.py [会社のフォルダの置き場所]

社員とログは会社ごとのデータベース（app.db）に入る。app.db は使うたびに中身が変わるので、
リポジトリには入れず、このスクリプトで作る。すでに社員がいる会社には何もしない。
本番の会社の社員は、管理者のページか python -m app.cli add-user で作る。
"""
from __future__ import annotations

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from app.core.store import Store  # noqa: E402

DEMO_USERS = {
    "sample-setsubi": [("jimu", "佐藤 花子", "admin", "setsubi-jimu"), ("eigyo", "高橋 健", "staff", "setsubi-eigyo")],
    "sample-unyu": [("jimu", "加藤 美穂", "admin", "unyu-jimu1"), ("unten", "斎藤 大輔", "staff", "unyu-unten")],
}


def seed(companies_dir: Path) -> None:
    for company, users in DEMO_USERS.items():
        d = companies_dir / company
        if not d.is_dir():
            continue
        store = Store(d / "app.db")
        if store.users():
            continue
        for login_id, name, role, password in users:
            store.add_user(login_id, name, role, password)
        print(f"{company}: {len(users)}人")


if __name__ == "__main__":
    seed(Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / "data" / "companies")
