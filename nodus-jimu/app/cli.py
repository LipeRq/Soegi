"""導入用のコマンド（Nodus が使う）。

    python -m app.cli add-user   <会社> <ログインID> <名前> <admin|staff>
    python -m app.cli import-docs <会社> <ファイル>...
    python -m app.cli list-docs  <会社>
    python -m app.cli remove-doc <会社> <資料ID>
    python -m app.cli eval-qa    <会社> [スキルID] [試験ファイル]

eval-qa は、想定質問ごとに「根拠にすべき資料を出典にしたか」「答えに出てほしい言葉が答えか引用にあるか」を数える。
資料に無い質問（doc が空）は、「見当たりません」と答えたら正解。AIの設定（見本モードか本物か）は .env と会社の設定に従う。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from .config import load_settings
from .core.knowledge import KnowledgeBase, KnowledgeError
from .core.store import StoreError
from .tenants import TenantStore


def _tenant(company: str):
    t = TenantStore(load_settings().companies_dir).get(company)
    if t is None:
        sys.exit(f"会社 {company} が見つかりません。")
    return t


def cmd_add_user(a) -> None:
    t = _tenant(a.company)
    try:
        user, password = t.store.add_user(a.login_id, a.name, a.role)
    except StoreError as e:
        sys.exit(str(e))
    t.store.log("admin.user_add", None, detail={"login_id": user.login_id, "role": user.role, "by": "cli"})
    print(f"追加しました：{user.login_id}（{user.name}）仮のパスワード：{password}")


def cmd_import_docs(a) -> None:
    t = _tenant(a.company)
    kb = KnowledgeBase(t.path("knowledge"))
    ok = 0
    for f in a.files:
        try:
            meta = kb.import_file(Path(f))
            print(f"取り込み：{meta['id']} {meta['title']}（{meta['sections']}節・{meta['chars']}文字）")
            ok += 1
        except (KnowledgeError, OSError) as e:
            print(f"取り込めない：{Path(f).name}：{e}")
    print(f"{ok}/{len(a.files)} 件")


def cmd_list_docs(a) -> None:
    for m in KnowledgeBase(_tenant(a.company).path("knowledge")).index():
        print(f"{m['id']}\t{m['title']}\t{m['sections']}節\t{m['chars']}文字\t{m['imported_at']}")


def cmd_remove_doc(a) -> None:
    try:
        KnowledgeBase(_tenant(a.company).path("knowledge")).remove(a.doc_id)
    except KnowledgeError as e:
        sys.exit(str(e))
    print(f"消しました：{a.doc_id}")


def run_eval(tenant, skill_id: str, eval_path: Path, reader) -> dict:
    from .jobs import qa
    from .skills import load_skills

    skill = next((s for s in load_skills(tenant) if s.id == skill_id and s.type == "knowledge_qa"), None)
    if skill is None:
        raise SystemExit(f"社内の質問のスキル {skill_id} がありません。")
    sections = KnowledgeBase(tenant.path("knowledge")).sections(skill.settings.get("documents") or None)
    titles = {s.doc_id: s.title for s in sections}
    items = yaml.safe_load(eval_path.read_text(encoding="utf-8"))
    rows, right = [], 0
    for it in items:
        r = qa.ask(it["q"], sections, reader, mask=True)
        if it.get("doc"):
            cited = {titles.get(c["doc_id"]) for c in r.citations}
            text = (r.answer or "") + " ".join(c["quote"] for c in r.citations)
            ok = r.found and it["doc"] in cited and (not it.get("expect") or it["expect"] in text)
        else:
            ok = not r.found
        right += ok
        rows.append({"q": it["q"], "ok": bool(ok), "found": r.found, "cited": [titles.get(c["doc_id"]) for c in r.citations], "answer": r.answer})
    return {"total": len(items), "right": right, "rows": rows}


def cmd_eval_qa(a) -> None:
    from datetime import datetime

    from .core.reader import MockReader
    from .main import Ctx, reader_of
    from .skills import load_skills

    t = _tenant(a.company)
    path = Path(a.eval_file) if a.eval_file else t.path("eval", "qa.yaml")
    users = [u for u in t.store.users() if u.active and u.is_admin]
    if not users:
        sys.exit("管理者の社員がいません。")
    skill = next((s for s in load_skills(t) if s.id == a.skill_id), None)
    reader = reader_of(Ctx(t, users[0]), skill)
    res = run_eval(t, a.skill_id, path, reader)
    mode = "見本モード" if isinstance(reader, MockReader) else "本物のAI"
    for r in res["rows"]:
        print(f"{'○' if r['ok'] else '×'} {r['q']} → {'、'.join(x for x in r['cited'] if x) or '見当たらない'}")
    print(f"\n正解 {res['right']}/{res['total']}（{mode}、{datetime.now():%Y-%m-%d %H:%M}）")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(required=True)
    s = sub.add_parser("add-user"); s.add_argument("company"); s.add_argument("login_id"); s.add_argument("name"); s.add_argument("role", choices=["admin", "staff"]); s.set_defaults(fn=cmd_add_user)
    s = sub.add_parser("import-docs"); s.add_argument("company"); s.add_argument("files", nargs="+"); s.set_defaults(fn=cmd_import_docs)
    s = sub.add_parser("list-docs"); s.add_argument("company"); s.set_defaults(fn=cmd_list_docs)
    s = sub.add_parser("remove-doc"); s.add_argument("company"); s.add_argument("doc_id"); s.set_defaults(fn=cmd_remove_doc)
    s = sub.add_parser("eval-qa"); s.add_argument("company"); s.add_argument("skill_id", nargs="?", default="qa"); s.add_argument("eval_file", nargs="?"); s.set_defaults(fn=cmd_eval_qa)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
