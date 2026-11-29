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
