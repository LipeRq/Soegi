"""Python 版の結果を JSON に書き出す（試用版の計算と見比べるため）。"""
import json, sys
from datetime import date
from decimal import Decimal
from pathlib import Path
BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE))
from app.core.money import PriceMaster
from app.core import periods, knowledge
from app.core.reader import MockExtractor, InputDoc, finalize
from app.jobs import invoices as inv, notices as nt, estimate as est
from app.schemas import InvoiceRequest, NoticeRequest, EstimateRequest, DeliveryFix

C = BASE / "data" / "companies" / "sample-setsubi"
master = PriceMaster.from_csv(C / "price_master.csv")
customers = inv.load_customers(C / "customers.csv")
deliveries = inv.load_deliveries(C / "deliveries.csv")
records = nt.load_records(C / "installs.csv")
rules = nt.load_rules(C / "notice_rules.csv")
today = date(2026, 11, 29)
out = {}

def dump_batch(b):
    return json.loads(b.model_dump_json())

out["inv"] = {}
for m in ["2026-10", "2026-11", "2026-12"]:
    out["inv"][m] = dump_batch(inv.build(InvoiceRequest(month=m), customers, deliveries, master, Decimal("0.10"), 22))
# 直したあと（赤枠を全部なおす）
b = inv.build(InvoiceRequest(month="2026-11"), customers, deliveries, master, Decimal("0.10"), 22)
fixes = []
for i in b.invoices:
    for l in i.lines:
        for s in l.issues:
            if s.code == "price_missing": fixes.append({"row_id": l.row_id, "unit_price": "1500"})
            if s.code in ("quantity_invalid", "quantity_missing"): fixes.append({"row_id": l.row_id, "quantity": "3"})
            if s.code in ("unit_mismatch", "unknown_item", "unit_missing", "name_missing"): fixes.append({"row_id": l.row_id, "exclude": True})
for o in b.orphans:
    fixes.append({"row_id": o.row_id, "exclude": True})
addrs = {i.customer_code: "山形県山形市1-1" for i in b.invoices if any(s.code == "address_missing" for s in i.issues)}
# 同じ行の fix をまとめる
merged = {}
for f in fixes: merged.setdefault(f["row_id"], {"row_id": f["row_id"]}).update(f)
req = {"month": "2026-11", "fixes": list(merged.values()), "addresses": addrs}
out["inv_fixed_req"] = req
out["inv_fixed"] = dump_batch(inv.build(InvoiceRequest.model_validate(req), customers, deliveries, master, Decimal("0.10"), 22))

out["notices"] = {}
for s, e in [("2026-12", "2027-02"), ("2026-11", "2026-11"), ("2027-01", "2027-06")]:
    batch, _ = nt.build(NoticeRequest(start_month=s, end_month=e), records, customers, rules, lambda c, t: (None, None), allow_draft=False)
    out["notices"][f"{s}_{e}"] = json.loads(batch.model_dump_json())

phr = ["今月", "先月", "11月分", "10月", "12月", "2026年9月", "来月", "再来月", "前々月", "請求", None]
out["month"] = {str(p): periods.month_from_phrase(p, today) for p in phr}
wp = ["来月から3か月", "今月", "12月から三ヶ月", "1月", "来月", "2027年2月から2か月", "よくわからない", None, "来月から13か月"]
def w(p):
    r = periods.window_from_phrase(p, today)
    return None if r is None else [r[0].isoformat(), r[1].isoformat()]
out["window"] = {str(p): w(p) for p in wp}
out["closing"] = {f"{m}|{c}": [x.isoformat() if hasattr(x, "isoformat") else x for x in periods.invoice_period(m, c)] for m in ["2026-11", "2026-03", "2027-01"] for c in ["末", "20", "15", "25"]}
names = ["VP管 50A", "エルボ 50A", "チーズ50A", "塩ビ接着剤", "コンパネ 12mm", "単管パイプ 4m", "クランプ", "養生シート", "ＶＰ５０", "vp管50", "単管 4m", "エルボ"]
out["find"] = {n: (master.find(n).code if master.find(n) else None) for n in names}
out["cand"] = {n: [c.code for c in master.candidates(n)] for n in names}

ex = MockExtractor(C / "samples", ("株式会社サンプル設備工業", "サンプル設備工業"))
out["est"] = {}
for f in ["mail_01_construction.txt", "mail_02_manufacturing.txt", "fax_01_handwritten.png", "order_03_printed.pdf"]:
    p = C / "samples" / f
    if f.endswith(".txt"):
        doc = InputDoc(kind="text", filename=f, text=p.read_text(encoding="utf-8"))
    else:
        doc = InputDoc(kind="image" if f.endswith(".png") else "pdf", filename=f, data=p.read_bytes(), media_type="image/png" if f.endswith(".png") else "application/pdf")
    x = ex.extract(doc)
    lines = est.lines_from_extraction(x, master)
    header = est.header_from_extraction(x)
    r = est.calculate_estimate(EstimateRequest(header=header, lines=lines), master, Decimal("0.10"), 0.8, 15)
    out["est"][f] = {"extraction": json.loads(x.model_dump_json()), "result": json.loads(r.model_dump_json())}

ks = json.load(open(BASE / "trial" / "data.json", encoding="utf-8"))["knowledge"]
txts = ["見積書の有効期限は30日です。", "三日以内に出す", "一度確認", "電話は023-123-4567、メールは a@b.jp", "1,500円と2.5時間", "十二か月ごと", "けがをした", "残業代は？"]
out["nums"] = {t: sorted(knowledge.numbers_in(t)) for t in txts}
out["mask"] = {t: list(knowledge.mask_personal_info(t)) for t in txts}
out["staff"] = {t: knowledge.needs_staff(t) for t in txts}
s0 = ks[0]["text"]
qs = [s0[:20], s0[2:30], s0[:5], s0[:6] + "…" + s0[10:18], "存在しない文章ですよこれは"]
out["quote"] = [[q, knowledge.quote_in_text(q, s0)] for q in qs]
json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False, indent=1, default=str)
print("ok", out["inv"]["2026-11"]["grand_total"], out["inv"]["2026-11"]["review_count"], out["inv_fixed"]["grand_total"], out["inv_fixed"]["review_count"])

# ---- 文書の下書き（求人原稿・返信）と、頼みごとの振り分け（見本モード）
from app.core.knowledge import KnowledgeBase
from app.core.reader import MockReader
from app.jobs import drafts
from app.schemas import JobPostDraft, JobPostRequest, ReplyDraft, ReplyRequest

kb = KnowledgeBase(C / "knowledge")
job_texts = [f"{s.heading}\n{s.text}" for s in kb.sections(["採用と待遇"])]
all_secs = kb.sections()
memo = "現場スタッフ募集\n雇用形態：正社員\n給与：日給12,000円〜15,000円\n勤務時間：8:00〜17:00\n休日：日曜・祝日、月2回土曜\n勤務地：山形市内の現場\n配管工事の補助作業。未経験でも大丈夫"
jp_cases = [
    {"job_title": "現場スタッフ", "employment": "正社員", "wage": "日給12,000円〜15,000円", "hours": "8:00〜17:00", "holidays": "日曜・祝日、月2回土曜", "location": "山形市内の現場", "description": "配管工事の補助作業です。"},
    {"job_title": "現場スタッフ", "wage": "月給30万円", "benefits": "社会保険完備、作業着支給、交通費支給", "appeal": "20代が活躍中の若い職場です。賞与年3回。2代目社長です。主婦歓迎", "description": "十二日の研修あり"},
    {"job_title": "事務", "employment": "パート", "wage": "時給1,000円", "hours": "9時〜15時", "holidays": "土日", "location": "本社", "description": "電話番。40歳まで。"},
]
out["job_post"] = []
for i, d in enumerate(jp_cases):
    for confirmed in ([], ["wage", "appeal"]):
        req = JobPostRequest(memo=memo, draft=drafts.finalize_job_post(JobPostDraft(**d)), confirmed=confirmed)
        out["job_post"].append({"request": req.model_dump(mode="json"), "result": drafts.check_job_post(req, job_texts).model_dump(mode="json")})
inq = "件名：給湯器の故障について\n株式会社サンプル設備工業 御中\n昨日から給湯器のお湯が出ません。3年前に取り付けてもらったものです。修理は無料でしょうか。\n佐藤（090-1234-5678）"
d007 = next(s for s in all_secs if s.title == "お客様対応の決まり" and "値引き" in s.heading)
rp_cases = [
    ({"subject": "Re: 給湯器の故障について", "body": "佐藤様\nお問い合わせありがとうございます。担当者より改めてご連絡いたします。", "citations": []}, ""),
    ({"subject": "Re: 給湯器の故障について", "body": "佐藤様\n修理は無料で、5日以内に必ず直します。3年前の製品ですね。", "citations": []}, ""),
    ({"subject": "Re: 値引きの件", "body": "値引きや無料の対応は、社長の承認を取ってからお伝えします。明日10時に伺います。",
      "citations": [{"doc_id": d007.doc_id, "section_id": d007.section_id, "quote": "値引きや無料の対応は、営業担当だけでは決めません。"}, {"doc_id": "D099", "section_id": "s01", "quote": "存在しない資料の文をここに書きます"}]}, "明日10時に伺えます"),
    ({"subject": None, "body": "", "citations": []}, ""),
]
out["reply"] = []
for d, m in rp_cases:
    for confirmed in ([], ["body"]):
        req = ReplyRequest(inquiry=inq, memo=m, draft=ReplyDraft(**d), confirmed=confirmed)
        res = drafts.check_reply(req, all_secs)
        out["reply"].append({"request": req.model_dump(mode="json"), "result": res.model_dump(mode="json"),
                             "final": drafts.reply_text(req, res, json.loads((C / "company.json").read_text(encoding="utf-8"))) if res.complete else None})
mr = MockReader(C / "samples")
route_texts = ["今月の請求書を作って", "先月分の請求書をお願い", "来月から3か月の点検案内を出して", "見積書の有効期限は？", "納期変更のお詫び文を書いて",
               "現場スタッフの求人を作って", "見積の問い合わせに返信して", "こんにちは", inq, (C / "samples" / "mail_02_manufacturing.txt").read_text(encoding="utf-8"),
               "有給は何日前までに出す？", "給湯器の交換時期のお知らせ"]
out["route"] = [[t, mr.route(t).model_dump()] for t in route_texts]
json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False, indent=1, default=str)
print("drafts", len(out["job_post"]), len(out["reply"]), "routes", len(out["route"]))
