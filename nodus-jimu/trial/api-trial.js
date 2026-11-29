/* Nodus AI 試用版のつなぎ。サーバーの API と同じ形（web/api-server.js と同じ NodusAPI）を、ブラウザの中で用意する。
 * - 計算・日付・赤枠：logic.js（サーバーの app/ と同じ決まり。答えが同じことを trial/check で確かめている）
 * - ファイル：export.js（会社の書式に書き込む）
 * - Claude：claude.ai の sample（見る人の Claude）。頼むのは読み取り・振り分け・下書き・資料の答えだけ
 * - 履歴：このブラウザの中だけ（localStorage）
 */
(function () {
  "use strict";
  const B = window.Bantou, X = window.BantouExport;
  let D = null, master = null, today = null, sample = null, dl = null, images = null, checked = false;
  const store = { jobs: [], seq: 1 };
  const KEY = "nodus-trial-jobs";
  try { const raw = localStorage.getItem(KEY); if (raw) Object.assign(store, JSON.parse(raw)); } catch (_) {}
  const keep = () => { try { localStorage.setItem(KEY, JSON.stringify(store)); } catch (_) {} };

  const SKILLS = [
    { id: "estimate", type: "estimate", name: "見積書の下書き", note: "メール・FAXから項目抽出", home: true },
    { id: "job_post", type: "job_post", name: "求人原稿の作成", note: "メモから求人の原稿", home: false },
    { id: "reply", type: "reply", name: "問い合わせ返信", note: "社内ルールに沿った回答作成", home: true },
    { id: "qa", type: "knowledge_qa", name: "社内規程を検索", note: "マニュアルから該当箇所を提示", home: true },
    { id: "invoices", type: "invoice_batch", name: "請求書チェック", note: "台帳から作って赤枠を確認", home: false },
    { id: "notices", type: "notice_batch", name: "点検の案内", note: "時期が来るお客さんへまとめて", home: false },
  ];
  const JOB_DOCS = ["採用と待遇"];   // 求人原稿で数字・待遇を確かめる資料（サーバーの skills/job_post.yaml と同じ）

  class ApiError extends Error { constructor(msg, status) { super(msg); this.status = status || 400; } }
  const fail = (msg, status) => { throw new ApiError(msg, status); };
  /** BigInt を文字にする（サーバーの JSON と同じ形） */
  const plain = (v) => JSON.parse(JSON.stringify(v, (_, x) => (typeof x === "bigint" ? x.toString() : x)));
  const ym = (d) => `${d.y}-${String(d.m).padStart(2, "0")}`;
  const mask = (t) => B.maskPersonal(t || "")[0];

  // ------------------------------------------------------------------ はじめ（見本のデータと Claude）
  let aiDone;
  const aiReady = new Promise((r) => { aiDone = r; });   // Claude が使えるかが分かったとき
  const ready = (async () => {
    D = await fetch("data.json").then((r) => { if (!r.ok) throw new Error("data"); return r.json(); });
    master = B.buildMaster(D.master);
    today = B.parseDate(D.demo_today);
    const bytes = (b64) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)).buffer;
    D.files = { estimate: bytes(D.templates.estimate), invoice: bytes(D.templates.invoice) };
    const use = (name) => (window.claude && typeof window.claude.use === "function" ? window.claude.use(name).catch(() => null) : Promise.resolve(null));
    use("downloads").then((x) => { dl = x; });
    use("sample").then(async (x) => {
      sample = x;
      if (x) images = (await x.limits().catch(() => null))?.images || null;
      checked = true; aiDone();
    });
  })();
  ready.catch(() => aiDone());

  const ERR = {
    not_granted: "Claude の利用が許可されていません。", rate_limited: "混み合っています。少し待ってから、もう一度押してください。",
    queue_overflow: "混み合っています。少し待ってから、もう一度押してください。", invalid_json: "うまく読み取れませんでした。もう一度押してください。",
    empty_completion: "うまく読み取れませんでした。もう一度押してください。", prompt_too_large: "長すぎます。短くしてください。",
    image_rejected: "この画像は送れません。", images_unavailable: "この画面では画像を送れません。", refused: "Claude が答えませんでした。",
    session_expired: "ログインが切れました。ページを開き直してください。",
  };
  async function ask(prompt, opts) {
    if (!sample) fail(checked ? "この画面では Claude を呼べません。claude.ai で開くと使えます。" : "Claude の準備中です。少し待ってから、もう一度押してください。");
    try { return await sample.json(prompt, opts); }
    catch (e) { if (e && e.code === "not_granted") sample = null; fail(ERR[e && e.code] || "Claude につながりませんでした。もう一度押してください。"); }
  }

  // ------------------------------------------------------------------ 社員・頼みごと・履歴
  function me() {
    const past = Array.from({ length: 12 }, (_, i) => { const [y, m] = B.shiftMonth(today.y, today.m, -i); return { value: ym({ y, m }), label: `${y}年${m}月` }; });
    const fut = Array.from({ length: 24 }, (_, i) => { const [y, m] = B.shiftMonth(today.y, today.m, i); return { value: ym({ y, m }), label: `${y}年${m}月` }; });
    const w = B.defaultWindow(today);
    return { product: "Nodus AI", company: D.company.name, user: { id: 1, login_id: "trial", name: "見本の社員", role: "staff", role_label: "一般", active: true },
             mock: false, skills: SKILLS, confidence_threshold: D.confidence_threshold, max_upload_mb: 5, today: D.demo_today,
             months_past: past, months_future: fut, notice_default: { start_month: ym(w[0]), end_month: ym(w[1]) } };
  }
  async function request(fd) {
    const file = fd.get("file");
    if (file && typeof file !== "string") return { skill_id: "estimate", type: "estimate" };
    const text = String(fd.get("text") || "").trim();
    if (!text) fail("頼みたいことを書いてください。");
    if (text.length > 6000) fail("6000文字までにしてください。");
    const sent = mask(text).slice(0, 1500);
    let r = null;
    if (sample) { try { r = B.settleRoute(await ask(`${B.PROMPTS.route}\n\n頼みごと:\n${sent}`, { modelTier: "quick" })); } catch (_) { r = null; } }
    if (!r) r = B.keywordRoute(sent);   // Claude が使えないときは決まった手順で振り分ける
    const s = SKILLS.find((x) => ({ estimate: "estimate", invoices: "invoice_batch", notices: "notice_batch", question: "knowledge_qa", job_post: "job_post", reply: "reply" })[r.job] === x.type);
    if (!s) return { skill_id: null };
    const out = { skill_id: s.id, type: s.type };
    if (s.type === "invoice_batch") {
      const m = r.period_phrase ? B.monthFromPhrase(r.period_phrase, today) : ym(today);
      out.month = m; out.period_unknown = m === null;
    } else if (s.type === "notice_batch") {
      const w = B.windowFromPhrase(r.period_phrase, today);
      out.period_unknown = w === null;
      if (w) { out.start_month = ym(w[0]); out.end_month = ym(w[1]); }
    } else out[{ knowledge_qa: "question", job_post: "memo", reply: "inquiry", estimate: "text" }[s.type]] = text;
    return out;
  }
  function saveJob(b) {
    const at = new Date().toISOString().slice(0, 19);
    let j = b.id ? store.jobs.find((x) => x.id === b.id && x.skill_id === b.skill_id) : null;
    if (j) Object.assign(j, { title: b.title, state: b.state, updated_at: at });
    else { j = { id: store.seq++, skill_id: b.skill_id, title: b.title, state: b.state, updated_at: at }; store.jobs.unshift(j); }
    store.jobs.sort((a, c) => (a.updated_at < c.updated_at ? 1 : -1));
    store.jobs = store.jobs.slice(0, 30);
    keep();
    return { id: j.id };
  }

  // ------------------------------------------------------------------ 見積書の下書き
  const SAMPLES = () => [
    { file: "mail_01.txt", label: "注文メール（建設）" }, { file: "mail_02.txt", label: "注文メール（製造）" },
    ...(images ? [{ file: "fax.png", label: "注文FAX（手書き）" }] : []),
  ];
  async function sampleBlob(name) {
    if (name === "mail_01.txt" || name === "mail_02.txt") return new Blob([D.samples[name.slice(0, 7)]], { type: "text/plain" });
    if (name === "fax.png") return (await fetch("fax.png")).blob();
    fail("見本が見つかりません。", 404);
  }
  const calcEst = (req) => B.calcEstimate(req, master, D.tax_rate, D.confidence_threshold, D.maps.estimate.lines.rows);
  async function readOrder(fd) {
    const file = fd.get("file"), text = fd.get("text");
    let prompt = B.PROMPTS.extract.replace("{OWN}", D.own_names.join("・"));
    const opts = { modelTier: "default" };
    let kind = "text", filename = "貼り付けた文.txt", body = null;
    if (file && typeof file !== "string") {
      filename = file.name || "注文";
      if (file.type === "application/pdf" || /\.pdf$/i.test(filename)) fail("試用版ではPDFは読めません。画像か文で試してください。");
      if (!/^image\//.test(file.type)) { body = (await file.text()).slice(0, 20000); }
      else {
        if (!images) fail("この画面では画像を送れません。文を貼り付けてください。");
        if (!images.mediaTypes.includes(file.type) || file.size > images.maxInputBytes) fail("この画像は送れません（形式か大きさ）。");
        kind = "image"; opts.images = [file]; prompt += "\n\n画像は、届いた注文書（FAX・写真）です。";
      }
    } else body = String(text || "").slice(0, 20000);
    if (kind === "text") { if (!body.trim()) fail("注文のファイルか文章を入れてください。"); prompt += `\n\n<原文>\n${body}\n</原文>`; }
    const raw = await ask(prompt, opts);
    if (!raw || typeof raw !== "object" || !Array.isArray(raw.items)) fail("読み取り結果の形が崩れていました。もう一度押してください。");
    const ex = B.finalizeExtraction(raw);
    const req = { header: B.headerFromExtraction(ex), lines: B.linesFromExtraction(ex, master) };
    return { filename, kind, text: kind === "text" ? body : null, notes: ex.unreadable_notes, request: req, result: plain(calcEst(req)) };
  }

  // ------------------------------------------------------------------ 点検の案内（本文がまだ無い種類だけ Claude に下書きを頼む。サーバーと同じ）
  async function notices(req) {
    let batch;
    try { batch = B.buildNotices(req, D.installs, D.customers, D.rules); } catch (e) { fail(e.message); }
    const drafted = {}, notes = [];
    for (const l of batch.letters) {
      if (l.category in (req.letters || {})) continue;
      try {
        const raw = await ask(`${B.PROMPTS.letter}\n\n案内の種類：${l.title}\n対象：${l.category}`, { modelTier: "quick", cache: false });
        const [body, note] = B.checkLetter(raw && typeof raw.body === "string" ? raw.body : "");
        if (body) drafted[l.category] = body;
        if (note) notes.push(`${l.category}：${note}`);
      } catch (e) { notes.push(`${l.category}：${e.message}`); }
    }
    if (Object.keys(drafted).length) batch = B.buildNotices({ ...req, letters: { ...(req.letters || {}), ...drafted } }, D.installs, D.customers, D.rules);
    return { ...plain(batch), notes };
  }

  // ------------------------------------------------------------------ 社内規程を検索・求人原稿・返信
  const sectionsOf = (titles) => (titles ? D.knowledge.filter((s) => titles.includes(s.title)) : D.knowledge);
  const jobTexts = () => sectionsOf(JOB_DOCS).map((s) => `${s.heading}\n${s.text}`);
  async function askQA(body) {
    const q = String(body.question || "").trim();
    if (!q) fail("質問を書いてください。");
    if (q.length > 500) fail("質問は500文字までにしてください。");
    const [sent, masked] = B.maskPersonal(q);
    const raw = await ask(`${B.PROMPTS.qa}\n\n<docs>\n${B.docsText(D.knowledge)}\n</docs>\n\n質問: ${sent}`, { modelTier: "default" });
    const r = B.settleAnswer(q, raw, D.knowledge);
    return { found: r.found, answer: r.answer, citations: r.citations.map(({ text, ...c }) => c), notes: r.notes, masked };
  }
  async function draftJob(body) {
    const memo = String(body.memo || "").trim();
    if (!memo) fail("求人のメモを書いてください。");
    if (memo.length > 3000) fail("メモは3000文字までにしてください。");
    const docs = sectionsOf(JOB_DOCS);
    const raw = await ask(`${B.PROMPTS.jobPost}\n\n<docs>\n${B.docsText(docs)}\n</docs>\n\n<memo>\n${mask(memo)}\n</memo>`, { modelTier: "default" });
    const req = { memo, draft: B.finalizeJobPost(raw), confirmed: [] };
    return { request: req, result: B.checkJobPost(req, jobTexts()) };
  }
  async function draftReply(body) {
    const inquiry = String(body.inquiry || "").trim(), memo = String(body.memo || "").trim();
    if (!inquiry && !memo) fail("問い合わせの文か、伝えたいことを入れてください。");
    if (inquiry.length > 6000 || memo.length > 3000) fail("長すぎます。短くしてください。");
    const raw = await ask(`${B.PROMPTS.reply}\n\n<docs>\n${B.docsText(D.knowledge)}\n</docs>\n\n<inquiry>\n${mask(inquiry)}\n</inquiry>\n<memo>\n${mask(memo) || "（なし）"}\n</memo>`, { modelTier: "default" });
    const cites = Array.isArray(raw && raw.citations) ? raw.citations.slice(0, 10).map((c) => ({ doc_id: String(c.doc_id || ""), section_id: String(c.section_id || ""), quote: String(c.quote || "") })) : [];
    const draft = { subject: B.trimTo(raw && raw.subject, 200), body: B.trimTo(raw && raw.body, 4000), citations: cites, needs_staff: !!(raw && raw.needs_staff) };
    const req = { inquiry, memo, draft, confirmed: [] };
    return { request: req, result: B.checkReply(req, D.knowledge) };
  }

  // ------------------------------------------------------------------ 道（サーバーの API と同じ形）
  const POST = {
    "/api/request": request,
    "/api/jobs": async (b) => saveJob(b),
    "/api/skills/estimate/read": readOrder,
    "/api/skills/estimate/check-estimate": async (req) => plain(calcEst(req)),
    "/api/skills/invoices/check-invoices": async (req) => plain(B.buildInvoices(req, D.customers, D.deliveries, master, D.tax_rate, D.maps.invoice.lines.rows)),
    "/api/skills/notices/check-notices": notices,
    "/api/skills/qa/ask": askQA,
    "/api/skills/job_post/draft-job-post": draftJob,
    "/api/skills/job_post/check-job-post": async (req) => B.checkJobPost(req, jobTexts()),
    "/api/skills/reply/draft-reply": draftReply,
    "/api/skills/reply/check-reply": async (req) => B.checkReply(req, D.knowledge),
    "/api/skills/reply/finish-reply": async (req) => { try { return B.replyText(req, B.checkReply(req, D.knowledge), D.company); } catch (e) { fail(e.message, 422); } },
  };
  const FILES = {
    "/api/skills/estimate/finish-estimate": async (req) => {
      const d = new Date(), t = [d.getHours(), d.getMinutes(), d.getSeconds()].map((n) => String(n).padStart(2, "0")).join("");
      return X.estimateXlsx(ExcelJS, D.files.estimate, D.maps.estimate, calcEst(req), req.header, D.demo_today, `Q${D.demo_today.replace(/-/g, "")}-${t}`);
    },
    "/api/skills/invoices/finish-invoices": async (req) => X.invoiceZip(ExcelJS, JSZip, D.files.invoice, D.maps.invoice,
      B.buildInvoices(req, D.customers, D.deliveries, master, D.tax_rate, D.maps.invoice.lines.rows)),
    "/api/skills/notices/finish-notices": async (req) => X.noticesZip(ExcelJS, JSZip, B.buildNotices(req, D.installs, D.customers, D.rules), D.company, D.demo_today),
    "/api/skills/job_post/finish-job-post": async (req) => X.jobPostDocx(JSZip, req, B.checkJobPost(req, jobTexts()), D.company),
  };
  const TYPES = { xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", zip: "application/zip", docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" };
  async function get(path) {
    await ready;
    if (path === "/api/me") return me();
    if (path === "/api/jobs") return { jobs: store.jobs.map(({ state, ...j }) => j) };
    let m = path.match(/^\/api\/jobs\/(\d+)$/);
    if (m) { const j = store.jobs.find((x) => x.id === Number(m[1])); if (!j) fail("その履歴は見つかりません。", 404); return j; }
    if (path === "/api/skills/estimate/info") { await aiReady; return { samples: SAMPLES(), master: D.master.map(({ aliases, ...r }) => r) }; }
    m = path.match(/^\/api\/skills\/qa\/source\/([^/]+)\/([^/]+)$/);
    if (m) { const s = D.knowledge.find((x) => x.doc_id === decodeURIComponent(m[1]) && x.section_id === decodeURIComponent(m[2])); if (!s) fail("その箇所は見つかりません。", 404); return s; }
    fail("試用版では使えません。", 404);
  }

  window.NodusAPI = {
    mode: "trial",
    ready,
    aiReady,
    get,
    post: async (path, body) => { await ready; const fn = POST[path]; if (!fn) fail("試用版では使えません。", 404); return fn(body || {}); },
    blob: async (path) => { await ready; const m = path.match(/^\/api\/skills\/estimate\/samples\/(.+)$/); if (!m) fail("見本が見つかりません。", 404); return sampleBlob(decodeURIComponent(m[1])); },
    file: async (path, body) => {
      await ready;
      const fn = FILES[path];
      if (!fn) fail("試用版では使えません。", 404);
      if (typeof ExcelJS === "undefined" || typeof JSZip === "undefined") fail("ファイルを作る部品を読み込めませんでした。ページを開き直してください。");
      let f;
      try { f = await fn(body); } catch (e) { fail(e.message || "ファイルを作れませんでした。", 422); }
      return { name: f.name, blob: new Blob([f.data], { type: TYPES[f.name.split(".").pop()] || "application/octet-stream" }) };
    },
    save: async ({ name, blob }) => {
      if (!dl) fail("この画面ではファイルを保存できません。claude.ai で開いてください。");
      try { return (await dl.save({ filename: name, data: blob })).status; }
      catch (e) {
        fail({ declined: "保存をやめました。", rate_limited: "少し待ってから、もう一度押してください。", host_unavailable: "このアプリでは保存できません。ブラウザで開いてください。" }[e && e.code] || "保存できませんでした。");
      }
    },
    copy: async (text) => { try { await navigator.clipboard.writeText(text); return true; } catch (_) { return false; } },
    logout: async () => {},
    protection: [
      "見本の会社・見本のデータだけで動きます。",
      "質問・頼みごと・問い合わせのメールアドレスや電話番号は、伏せてから Claude に渡します。",
      "金額と日付は、このページの決まったプログラムで計算します。Claude は計算しません。",
      "履歴は、このブラウザの中にだけ残ります。",
    ],
    /** はじめの画面に出す一言（Claude が使えないときなど） */
    banner: () => (!checked ? null : sample ? null : "この画面では Claude を呼べません。claude.ai で開くと、読み取り・下書き・質問が使えます。請求書チェックは使えます。"),
  };
})();
