const path = require("path"), T = path.join(__dirname, "..") + "/";
const B = require(T + "logic.js"), D = require(T + "data.json"), R = require(process.argv[2] || "./ref.json");
const master = B.buildMaster(D.master), today = { y: 2026, m: 11, d: 29 };
let bad = 0, ok = 0;
const eq = (label, a, b) => { const A = JSON.stringify(a), Bs = JSON.stringify(b); if (A === Bs) ok++; else { bad++; console.log("NG", label, "\n  js:", A, "\n  py:", Bs); } };
const s = (x) => (x === null || x === undefined ? null : String(x));
const dec = (x) => (x === null || x === undefined ? null : String(Number(x)));  // "2860.00" と "2860" をそろえる

function cmpInv(label, js, py) {
  eq(label + " total", s(js.grand_total), s(py.grand_total));
  eq(label + " review", js.review_count, py.review_count);
  eq(label + " complete", js.complete, py.complete);
  eq(label + " count", js.invoices.length, py.invoices.length);
  eq(label + " nodeliv", js.no_delivery_customers, py.no_delivery_customers);
  py.invoices.forEach((pi, k) => {
    const ji = js.invoices[k] || {};
    eq(`${label} ${pi.customer_code} head`, [ji.customer_code, ji.period_start, ji.period_end, ji.closing_label, s(ji.subtotal), s(ji.tax), s(ji.total), ji.review_count, (ji.issues || []).map((i) => i.code)],
       [pi.customer_code, pi.period_start, pi.period_end, pi.closing_label, s(pi.subtotal), s(pi.tax), s(pi.total), pi.review_count, pi.issues.map((i) => i.code)]);
    pi.lines.forEach((pl, j) => { const jl = (ji.lines || [])[j] || {};
      eq(`${label} ${pl.row_id}`, [jl.row_id, jl.date, jl.name, jl.unit, dec(jl.quantity), dec(jl.unit_price), s(jl.amount), jl.excluded, (jl.issues || []).map((i) => i.code)],
         [pl.row_id, pl.date, pl.name, pl.unit, dec(pl.quantity), dec(pl.unit_price), s(pl.amount), pl.excluded, pl.issues.map((i) => i.code)]); });
  });
  eq(label + " orphans", js.orphans.map((o) => [o.row_id, o.issues.map((i) => i.code)]), py.orphans.map((o) => [o.row_id, o.issues.map((i) => i.code)]));
}
for (const m of Object.keys(R.inv)) cmpInv("inv " + m, B.buildInvoices({ month: m }, D.customers, D.deliveries, master, D.tax_rate, 22), R.inv[m]);
cmpInv("inv fixed", B.buildInvoices(R.inv_fixed_req, D.customers, D.deliveries, master, D.tax_rate, 22), R.inv_fixed);

for (const [k, py] of Object.entries(R.notices)) {
  const [a, b] = k.split("_"); const js = B.buildNotices({ start_month: a, end_month: b }, D.installs, D.customers, D.rules);
  eq("nt " + k, [js.start, js.end, js.review_count, js.complete, js.targets.map((t) => [t.record_id, t.base_date, t.due_date, t.issues.map((i) => i.code)]), js.problems.map((t) => [t.record_id, t.issues.map((i) => i.code)]), js.letters.map((l) => [l.category, l.count])],
     [py.start, py.end, py.review_count, py.complete, py.targets.map((t) => [t.record_id, t.base_date, t.due_date, t.issues.map((i) => i.code)]), py.problems.map((t) => [t.record_id, t.issues.map((i) => i.code)]), py.letters.map((l) => [l.category, l.count])]);
}
for (const [p, v] of Object.entries(R.month)) eq("month " + p, B.monthFromPhrase(p === "None" ? null : p, today), v);
for (const [p, v] of Object.entries(R.window)) { const r = (p === "None" ? B.defaultWindow(today) : B.windowFromPhrase(p, today)); eq("window " + p, r ? [B.iso(r[0]), B.iso(r[1])] : null, v); }
for (const [k, v] of Object.entries(R.closing)) { const [m, c] = k.split("|"); const r = B.invoicePeriod(m, c); eq("closing " + k, [B.iso(r[0]), B.iso(r[1]), r[2]], v); }
for (const [n, v] of Object.entries(R.find)) eq("find " + n, master.find(n)?.code ?? null, v);
for (const [n, v] of Object.entries(R.cand)) eq("cand " + n, master.candidates(n).map((c) => c.code), v);

for (const [f, { extraction, result }] of Object.entries(R.est)) {
  const x = B.finalizeExtraction(extraction);
  const lines = B.linesFromExtraction(x, master), header = B.headerFromExtraction(x);
  const r = B.calcEstimate({ header, lines }, master, D.tax_rate, D.confidence_threshold, 15);
  eq("est " + f, [s(r.subtotal), s(r.tax), s(r.total), r.review_count, r.header_issues.map((i) => i.code), r.lines.map((l) => [l.master_code, dec(l.quantity), dec(l.unit_price), s(l.amount), l.issues.map((i) => i.code), l.suggestions.map((c) => c.code)])],
     [s(result.subtotal), s(result.tax), s(result.total), result.review_count, result.header_issues.map((i) => i.code), result.lines.map((l) => [l.master_code, dec(l.quantity), dec(l.unit_price), s(l.amount), l.issues.map((i) => i.code), l.suggestions.map((c) => c.code)])]);
}
for (const [t, v] of Object.entries(R.nums)) eq("nums " + t, [...B.numbersIn(t)].sort(), v);
for (const [t, v] of Object.entries(R.mask)) eq("mask " + t, B.maskPersonal(t), v);
for (const [t, v] of Object.entries(R.staff)) eq("staff " + t, /けが|怪我|ケガ|切り傷|血|やけど|火傷|体調|発熱|熱が|頭痛|倒れ|転落|墜落|感電|薬品|危な|事故|労災|給料|給与|賃金|残業代|割増|解雇|クビ|退職金|在留|ビザ|ハラスメント|セクハラ|パワハラ/.test(t), v);
const s0 = D.knowledge[0].text;
for (const [q, v] of R.quote) eq("quote " + q, B.quoteInText(q, s0), v);

// ---- 文書の下書きと振り分け
const D2 = D, B2 = B;
if (R.job_post) {
  const jobTexts = D2.knowledge.filter((s) => s.title === "採用と待遇").map((s) => `${s.heading}\n${s.text}`);
  R.job_post.forEach((c, i) => {
    const req = { ...c.request, draft: B2.finalizeJobPost(c.request.draft) };
    eq("job_post " + i, B2.checkJobPost(req, jobTexts), c.result);
  });
  R.reply.forEach((c, i) => {
    const res = B2.checkReply(c.request, D2.knowledge);
    eq("reply " + i, res, c.result);
    if (c.final) eq("reply final " + i, B2.replyText(c.request, res, D2.company), c.final);
  });
  for (const [t, v] of R.route) eq("route " + t.slice(0, 20), B2.keywordRoute(t), v);
}
console.log(`ok ${ok} / ng ${bad}`);
process.exit(bad ? 1 : 0);
