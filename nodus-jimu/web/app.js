/* Nodus AI の画面。サーバー版と試用版で同じもの。
 * 画面はサーバーの API（window.NodusAPI）とだけ話す。金額・日付・赤枠はすべてサーバー（試用版はブラウザの中の同じ決まり）が決める。
 * この画面は、決まった結果を見せて、担当者の直しを送り返すだけ。計算はしない。
 */
"use strict";
const A = window.NodusAPI;
const S = { me: null, skills: [], info: {}, history: [], view: "home", job: null, admin: null,
            compose: { text: "", file: null, skillId: null }, routing: false, homeNote: null, menu: false, safe: false };

// ------------------------------------------------------------------ 小さな道具
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k === "html") el.innerHTML = v;   // アイコン（このファイルの中の固定の SVG）だけに使う
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (["checked", "disabled", "open", "selected", "readOnly"].includes(k)) el[k] = !!v;
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  for (const kid of kids.flat(Infinity)) if (kid !== null && kid !== undefined && kid !== false) el.append(kid instanceof Node ? kid : String(kid));
  return el;
}
const $ = (sel) => document.querySelector(sel);
const yen = (v) => { try { return "¥" + BigInt(String(v).split(".")[0]).toLocaleString("ja-JP"); } catch (_) { return "¥" + v; } };
const num = (v) => (v === null || v === undefined || v === "" ? "" : Number(v).toLocaleString("ja-JP", { maximumFractionDigits: 3 }));
const jpDate = (iso) => { if (!iso) return ""; const [y, m, d] = String(iso).split("-").map(Number); return `${y}年${m}月${d}日`; };
const jpMonth = (ym) => { const [y, m] = String(ym).split("-").map(Number); return `${y}年${m}月`; };
const md = (iso) => { const p = String(iso || "").split("-"); return p.length === 3 ? `${+p[1]}/${+p[2]}` : String(iso || ""); };

const ICONS = {
  doc: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/><path d="M10 13h6M10 17h6"/>',
  person: '<circle cx="10" cy="8" r="4"/><path d="M3 21c0-4 3-7 7-7"/><path d="M15 20.5l.8-2.8 4.6-4.6 2 2-4.6 4.6z"/>',
  chat: '<path d="M4 5h16v11H9.5L5 20v-4H4z"/><path d="M8 9.5h8M8 12.5h5"/>',
  search: '<path d="M13 3H6v18h5"/><path d="M13 3l5 5v2"/><path d="M13 3v5h5"/><circle cx="16.5" cy="16.5" r="3.5"/><path d="M19 19l2.5 2.5"/>',
  check: '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M8.5 12.2l2.6 2.6 4.6-5.6"/>',
  bell: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  clip: '<path d="M20 11.5l-8.2 8.2a5 5 0 0 1-7.1-7.1l8.6-8.6a3.4 3.4 0 0 1 4.8 4.8l-8.6 8.6a1.8 1.8 0 0 1-2.6-2.6l7.9-7.9"/>',
  up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
};
const icon = (name, cls) => h("span", { class: cls || "", "aria-hidden": "true", style: "display:inline-flex",
  html: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>` });
const TYPE_ICON = { estimate: "doc", job_post: "person", reply: "chat", knowledge_qa: "search", invoice_batch: "check", notice_batch: "bell" };
const skillById = (id) => S.skills.find((s) => s.id === id) || null;

// 待っている間の表示（秒を数える）
setInterval(() => { for (const el of document.querySelectorAll("[data-t0]")) el.lastChild.textContent = `${el.dataset.label}（${Math.round((Date.now() - el.dataset.t0) / 1000)}秒）`; }, 1000);
const busy = (b) => h("span", { class: "busy", "data-t0": b.t0, "data-label": b.label }, h("i", { class: "spin" }), b.label);
async function work(job, label, fn) {
  job.ui.busy = { label, t0: Date.now() }; job.ui.error = null; render();
  try { return await fn(); } catch (e) { job.ui.error = e.message || "うまくいきませんでした。"; return null; }
  finally { job.ui.busy = null; render(); }
}

/** 画面を描き直す。入力中の欄（data-k）とスクロール位置はそのまま */
function render() {
  renderSide();
  const active = document.activeElement, key = active && active.dataset ? active.dataset.k : null;
  const sel = key && "selectionStart" in active ? [active.selectionStart, active.selectionEnd] : null;
  const y = window.scrollY, view = $("#view");
  view.replaceChildren(S.view === "job" && S.job ? viewJob(S.job) : S.view === "admin" ? viewAdmin() : viewHome());
  if (key) {
    const el = view.querySelector(`[data-k="${CSS.escape(key)}"]`);
    if (el) { el.focus({ preventScroll: true }); if (sel && el.setSelectionRange) try { el.setSelectionRange(...sel); } catch (_) {} }
  }
  window.scrollTo(0, y);
}
function go(view) { S.view = view; S.menu = false; render(); window.scrollTo(0, 0); }

// ------------------------------------------------------------------ 左の列
function renderSide() {
  $("#side").classList.toggle("open", S.menu);
  $("#menuBtn").setAttribute("aria-expanded", String(S.menu));
  const cur = S.view === "job" && S.job ? S.job.skill.id : null;
  $("#skills").replaceChildren(...S.skills.map((s) => h("li", {}, h("button", { type: "button", "aria-current": cur === s.id && !S.job.id ? "true" : null, onclick: () => openSkill(s, {}) },
    icon(TYPE_ICON[s.type] || "doc"), h("span", {}, s.name)))));
  const curJob = S.view === "job" && S.job ? S.job.id : null;
  $("#history").replaceChildren(...(S.history.length ? S.history.slice(0, 12).map((j) => {
    const s = skillById(j.skill_id);
    return h("li", {}, h("button", { type: "button", title: j.title, "aria-current": curJob === j.id ? "true" : null, onclick: () => openHistory(j.id) },
      icon(s && s.type === "estimate" ? "doc" : "clock"), h("span", {}, j.title)));
  }) : [h("li", { class: "empty" }, "まだありません")]));
  const safe = $("#safeText");
  safe.classList.toggle("hidden", !S.safe);
  $("#safe").setAttribute("aria-expanded", String(S.safe));
  if (S.safe && !safe.childNodes.length) safe.append(h("b", {}, "守っていること"), h("ul", {}, (A.protection || []).map((t) => h("li", {}, t))));
}
function renderMe() {
  const m = S.me, box = $("#meBox");
  if (A.mode === "trial") { box.replaceChildren(h("span", {}, "試用版・", h("b", {}, m.company))); return; }
  box.replaceChildren(h("b", {}, m.user.name), h("span", {}, `（${m.user.role_label}）`),
    m.mock ? h("span", { class: "modetag", title: "AIの鍵が無いため、決まった手順で動いています" }, "見本モード") : null,
    h("span", { style: "flex-basis:100%;height:0" }),
    h("button", { type: "button", onclick: openPassword }, "パスワード"),
    m.user.role === "admin" ? h("button", { type: "button", onclick: openAdmin }, "管理") : null,
    h("button", { type: "button", onclick: () => A.logout() }, "ログアウト"));
}

// ------------------------------------------------------------------ はじめの画面
function viewHome() {
  const c = S.compose;
  const chosen = c.skillId ? skillById(c.skillId) : null;
  const box = h("textarea", { "data-k": "compose", "aria-label": "頼みたいこと", value: c.text, placeholder: "メール文面やメモを貼り付けるか、ファイルをドロップしてください...",
    oninput: (e) => { c.text = e.target.value; $(".send").disabled = !c.text.trim() && !c.file; },
    onkeydown: (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } } });
  const file = h("input", { type: "file", class: "sr", accept: ".txt,.eml,.png,.jpg,.jpeg,.pdf", onchange: (e) => setFile(e.target.files[0]) });
  const chipBtn = h("button", { type: "button", class: "select-btn", id: "skillPick", "aria-haspopup": "menu", onclick: (e) => { e.stopPropagation(); openSkillMenu(chipBtn); } },
    chosen ? chosen.name : "おまかせ", h("span", { class: "caret", "aria-hidden": "true" }, "▼"));
  const comp = h("div", { class: "composer",
    ondragover: (e) => { e.preventDefault(); comp.classList.add("drag"); }, ondragleave: () => comp.classList.remove("drag"),
    ondrop: (e) => { e.preventDefault(); comp.classList.remove("drag"); setFile(e.dataTransfer.files[0]); } },
    box,
    h("div", { class: "bar" },
      h("label", { class: "attach" }, icon("clip"), "ファイル添付", file),
      c.file ? h("span", { class: "file-tag" }, c.file.name, h("button", { type: "button", class: "x", "aria-label": "外す", onclick: () => { c.file = null; render(); } }, "×")) : null,
      h("span", { class: "pick" }, h("label", { for: "skillPick" }, "スキル"), chipBtn),
      h("button", { type: "button", class: "send", disabled: S.routing || (!c.text.trim() && !c.file), onclick: send },
        S.routing ? [h("i", { class: "spin", style: "border-color:rgba(255,255,255,.35);border-top-color:currentColor" }), "振り分け中"] : ["依頼する", icon("up")])));
  const home = S.skills.filter((s) => s.home).slice(0, 3);
  const cards = (home.length ? home : S.skills.slice(0, 3)).map((s) => h("button", { type: "button", class: "card", onclick: () => openSkill(s, {}) },
    icon(TYPE_ICON[s.type] || "doc", "ic"), h("b", {}, s.name), h("span", { class: "note" }, s.note)));
  const m = S.me, warn = [], banner = A.banner && A.banner();
  if (banner) warn.push(h("div", { class: "notice red" }, banner));
  if (m.usage && m.usage.level !== "ok") warn.push(h("div", { class: "notice red" }, m.usage.level === "over" ? "今月のAIの使用量が上限に達しました。AIを使う仕事は止まっています。" : "今月のAIの使用量が上限に近づいています。"));
  if (m.skill_errors && m.skill_errors.length) warn.push(h("div", { class: "notice red" }, "設定に誤りがあるスキル：", m.skill_errors.join(" ／ ")));
  const d = new Date(`${m.today}T00:00:00`);
  return h("div", { class: "wrap home" },
    h("p", { class: "today" }, `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日（${"日月火水木金土"[d.getDay()]}）　${m.company}`),
    h("h1", {}, "今日はどの業務を進めますか？"),
    warn, comp,
    S.homeNote ? h("p", { class: "home-note", role: "alert" }, S.homeNote) : null,
    h("div", { class: "cards" }, cards),
    h("p", { class: "foot" }, "※計算は専用プログラムで行い、最終確認は担当者が実施します。"));
}
function openSkillMenu(anchor) {
  closeMenus();
  const r = anchor.getBoundingClientRect();
  const pick = (id) => { S.compose.skillId = id; closeMenus(); render(); };
  const menu = h("div", { class: "menu", role: "menu", style: `left:${r.left + window.scrollX}px;top:${r.bottom + window.scrollY + 6}px` },
    h("button", { type: "button", role: "menuitemradio", "aria-checked": String(!S.compose.skillId), onclick: () => pick(null) }, "おまかせ（頼みごとから選ぶ）"),
    S.skills.map((s) => h("button", { type: "button", role: "menuitemradio", "aria-checked": String(S.compose.skillId === s.id), onclick: () => pick(s.id) }, icon(TYPE_ICON[s.type] || "doc"), s.name)));
  document.body.append(menu);
  menu.querySelector("button").focus();
}
function closeMenus() { document.querySelectorAll(".menu").forEach((m) => m.remove()); }
document.addEventListener("click", (e) => { if (!e.target.closest(".menu")) closeMenus(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenus(); if (S.menu) { S.menu = false; renderSide(); } } });

function setFile(f) {
  if (!f) return;
  const max = (S.me.max_upload_mb || 10) * 1024 * 1024;
  if (f.size > max) { S.homeNote = `ファイルが大きすぎます（${S.me.max_upload_mb}MBまで）。`; render(); return; }
  S.compose.file = f; S.homeNote = null;
  const est = S.skills.find((s) => s.type === "estimate");
  if (est && !S.compose.skillId) S.compose.skillId = est.id;   // ファイルは注文として読む
  render();
}
/** 頼みごとの欄の文を、スキルの材料にする。貼り付けたメール・メモ（長い文）だけを材料にし、短い頼みごと（「求人を作って」）は材料にしない */
function payloadFor(skill, text, routed) {
  const rich = text.includes("\n") || text.length >= 60, p = { ...routed };
  delete p.text; delete p.memo; delete p.inquiry;
  if (skill.type === "estimate" && rich) p.text = text;
  if (skill.type === "job_post") { p.memo = rich ? text : ""; p.auto = rich; }
  if (skill.type === "reply") { if (rich) p.inquiry = text; else p.memo = text; }
  if (skill.type === "knowledge_qa" && text) p.question = routed.question || text;
  return p;
}
async function send() {
  const c = S.compose, text = c.text.trim();
  if ((!text && !c.file) || S.routing) return;
  S.homeNote = null;
  let skill = c.skillId ? skillById(c.skillId) : null, payload = {};
  const needRoute = !skill || (text && ["invoice_batch", "notice_batch"].includes(skill.type) && !c.file);
  if (needRoute) {
    S.routing = true; render();
    try {
      const fd = new FormData();
      if (c.file && !skill) fd.append("file", c.file); else fd.append("text", text);
      const r = await A.post("/api/request", fd);
      if (!skill) skill = r.skill_id ? skillById(r.skill_id) : null;
      if (skill && r.skill_id === skill.id) payload = r;
    } catch (e) { S.homeNote = e.message; }
    S.routing = false;
    if (!skill) { S.homeNote = S.homeNote || "この頼みごとは、まだ覚えていません。左のスキルから選んでください。"; render(); return; }
  }
  payload = payloadFor(skill, text, payload);
  if (c.file) payload.file = c.file;
  S.compose = { text: "", file: null, skillId: null };
  openSkill(skill, payload);
}

// ------------------------------------------------------------------ 仕事（スキル1回分）と履歴
function newJob(skill, state) { return { id: null, skill, title: skill.name, state, ui: { busy: null, error: null, seq: 0 }, blob: null, blobUrl: null }; }
function openSkill(skill, payload) {
  const T = TYPES[skill.type];
  if (!T) return;
  S.job = newJob(skill, T.init(payload || {}));
  go("job");
  T.start && T.start(S.job, payload || {});
}
async function openHistory(id) {
  try {
    const j = await A.get(`/api/jobs/${id}`);
    const skill = skillById(j.skill_id);
    if (!skill || !TYPES[skill.type]) return;
    S.job = newJob(skill, j.state);
    S.job.id = j.id; S.job.title = j.title;
    go("job");
    TYPES[skill.type].restore && TYPES[skill.type].restore(S.job);
  } catch (e) { S.homeNote = e.message; go("home"); }
}
/** 仕事の途中の状態を履歴に残す（本人にしか見えない）。仕事ごとに、続けて変えたときは最後の1回だけ送る */
function persist(job) {
  clearTimeout(job.ui.saveTimer);
  job.ui.saveTimer = setTimeout(async () => {
    const title = (TYPES[job.skill.type].title(job) || job.skill.name).slice(0, 80);
    try {
      const r = await A.post("/api/jobs", { id: job.id, skill_id: job.skill.id, title, state: job.state });
      job.id = r.id; job.title = title;
      S.history = [{ id: r.id, skill_id: job.skill.id, title, updated_at: new Date().toISOString() }, ...S.history.filter((x) => x.id !== r.id)];
      renderSide();
    } catch (_) { /* 履歴に残せなくても、仕事は続けられる */ }
  }, 600);
}

function viewJob(job) {
  const T = TYPES[job.skill.type];
  return h("div", { class: "wrap wide work" },
    h("div", { class: "work-head" }, h("h2", {}, job.skill.name), h("span", { class: "sub" }, job.id ? job.title : job.skill.note)),
    job.ui.error ? h("div", { class: "notice red", role: "alert" }, job.ui.error) : null,
    T.view(job));
}
const steps = (labels, now) => h("div", { class: "steps", "aria-label": "手順" }, labels.map((t, i) => h("span", { class: "step" + (i + 1 === now ? " now" : ""), "aria-current": i + 1 === now ? "step" : null }, h("b", {}, i + 1), t)));
const reviewBadge = (n, emptyText) => n ? h("span", { class: "badge red" }, `赤枠 ${n} か所`) : h("span", { class: "badge green" }, emptyText || "赤枠なし");
function finishBtn(job, label, enabled, onclick) {
  return h("button", { type: "button", class: "btn primary", disabled: !enabled || !!job.ui.busy, onclick }, label);
}
async function deliver(job, path, body) {
  job.ui.saved = null; job.ui.saveError = null;
  await work(job, "ファイルを作っています", async () => {
    try {
      const f = await A.file(path, body);
      const st = await A.save(f);
      job.ui.saved = st === "saved" ? `保存しました：${f.name}` : null;
    } catch (e) { job.ui.saveError = e.message; }
  });
}
const savedLine = (job) => [job.ui.saved ? h("p", { class: "small ok", style: "margin:8px 0 0" }, job.ui.saved) : null,
  job.ui.saveError ? h("p", { class: "msg-l", role: "alert" }, job.ui.saveError) : null];

// ------------------------------------------------------------------ 見積書の下書き
const EST = {
  init: (p) => ({ source: p.text ? { kind: "text", text: p.text, label: "貼り付けた文" } : null, request: null, result: null, notes: [] }),
  title: (job) => { const c = job.state.request && job.state.request.header.customer_name; return c ? `${c} 見積` : "見積書の下書き"; },
  async start(job, p) {
    await EST.info(job);
    if (p.file) await EST.useFile(job, p.file, p.file.name);
    else if (job.state.source) await EST.read(job);
  },
  async restore(job) { await EST.info(job); },
  async info(job) {
    const sid = job.skill.id;
    if (!S.info[sid]) { try { S.info[sid] = await A.get(`/api/skills/${sid}/info`); } catch (e) { job.ui.error = e.message; } }
    render();
  },
  async useFile(job, blob, name) {
    const kind = /\.pdf$/i.test(name) || blob.type === "application/pdf" ? "pdf" : /^image\//.test(blob.type) || /\.(png|jpe?g)$/i.test(name) ? "image" : "text";
    if (job.blobUrl) URL.revokeObjectURL(job.blobUrl);
    job.blob = null; job.blobUrl = null;
    if (kind === "text") job.state.source = { kind, text: (await blob.text()).slice(0, 20000), label: name };
    else { job.blob = blob; job.blobUrl = URL.createObjectURL(blob); job.state.source = { kind, label: name }; }
    await EST.read(job);
  },
  async sample(job, s) {
    const blob = await work(job, "見本を開いています", () => A.blob(`/api/skills/${job.skill.id}/samples/${encodeURIComponent(s.file)}`));
    if (blob) await EST.useFile(job, blob, s.file);
  },
  async read(job) {
    const src = job.state.source;
    if (!src) return;
    const fd = new FormData();
    if (src.kind === "text") fd.append("text", src.text);
    else if (job.blob) fd.append("file", new File([job.blob], src.label, { type: job.blob.type }));
    else { job.ui.error = "原本は履歴に残していません。もう一度ファイルを選んでください。"; render(); return; }
    const r = await work(job, "読み取っています", () => A.post(`/api/skills/${job.skill.id}/read`, fd));
    if (!r) return;
    job.state.request = r.request; job.state.result = r.result; job.state.notes = r.notes || [];
    if (src.kind === "text" && r.text) src.text = r.text;
    persist(job); render();
  },
  async check(job) {
    const n = ++job.ui.seq;
    try {
      const r = await A.post(`/api/skills/${job.skill.id}/check-estimate`, job.state.request);
      if (n !== job.ui.seq) return;
      job.state.result = r; job.ui.error = null; job.ui.saved = null;
      persist(job);
    } catch (e) { job.ui.error = e.message; }
    render();
  },
  view(job) {
    const st = job.state, r = st.result, info = S.info[job.skill.id] || { samples: [], master: [] };
    const now = !r ? 1 : r.complete ? 3 : 2;
    const pick = h("section", { class: "panel" },
      h("h3", {}, "注文"),
      h("div", { class: "row" },
        info.samples.map((s) => h("button", { type: "button", class: "btn", onclick: () => EST.sample(job, s) }, s.label)),
        h("label", { class: "btn" }, "ファイルを選ぶ", h("input", { type: "file", class: "sr", accept: ".txt,.eml,.png,.jpg,.jpeg,.pdf", onchange: (e) => e.target.files[0] && EST.useFile(job, e.target.files[0], e.target.files[0].name) }))),
      h("textarea", { class: "f", "data-k": "est-paste", rows: 3, style: "margin-top:10px", placeholder: "または、注文のメール文をここに貼り付け",
        onchange: (e) => { const t = e.target.value.trim(); if (t) { job.state.source = { kind: "text", text: t.slice(0, 20000), label: "貼り付けた文" }; e.target.value = ""; EST.read(job); } } }),
      h("div", { class: "row", style: "margin-top:10px" },
        st.source ? h("button", { type: "button", class: "btn primary", disabled: !!job.ui.busy, onclick: () => EST.read(job) }, r ? "読み取り直す" : "読み取る") : null,
        job.ui.busy ? busy(job.ui.busy) : null,
        st.source ? h("span", { class: "small muted" }, "選んだもの：" + st.source.label) : null));
    const src = st.source ? EST.sourceBox(job) : null;
    if (!r) return h("div", {}, steps(["注文を選ぶ", "赤枠を直す", "Excelで受け取る"], now), pick, src ? h("section", { class: "panel" }, h("h3", {}, "原本"), src) : null);
    return h("div", {}, steps(["注文を選ぶ", "赤枠を直す", "Excelで受け取る"], now), pick,
      h("div", { class: "two" }, h("section", { class: "panel" }, h("h3", {}, "原本"), src), EST.review(job, info)));
  },
  sourceBox(job) {
    const src = job.state.source, box = h("div", { class: "source" });
    if (src.kind === "text") box.append(h("pre", {}, src.text));
    else if (!job.blobUrl) box.append(h("p", { class: "small muted", style: "padding:12px;margin:0" }, "原本は履歴に残していません。"));
    else if (src.kind === "image") box.append(h("img", { src: job.blobUrl, alt: "注文の原本" }));
    else if (A.pdf) { if (!job.pdfBox) { job.pdfBox = h("div", {}); A.pdf(job.blob, job.pdfBox).catch(() => job.pdfBox.append(h("p", { class: "small muted" }, "PDFを表示できません。"))); } box.append(job.pdfBox); }
    else box.append(h("p", { class: "small muted", style: "padding:12px;margin:0" }, "PDFはここでは表示できません。"));
    return box;
  },
  review(job, info) {
    const st = job.state, r = st.result, req = st.request, hd = req.header;
    const set = () => EST.check(job);
    const hIss = (f) => r.header_issues.filter((i) => i.field === f);
    const field = (f, label, area) => {
      const iss = hIss(f);
      const input = h(area ? "textarea" : "input", { class: "f" + (iss.length ? " bad" : ""), "data-k": "h-" + f, value: hd[f] || "", rows: area ? 2 : null,
        onchange: (e) => { hd[f] = e.target.value.trim() || null; if (hd.uncertain_fields.includes(f) && !hd.confirmed_fields.includes(f)) hd.confirmed_fields.push(f); set(); } });
      const ok = iss.some((i) => i.code === "header_uncertain") ? h("button", { type: "button", class: "btn mini", onclick: () => { hd.confirmed_fields.push(f); set(); } }, "確認した") : null;
      return [h("label", {}, label), h("div", {}, h("div", { class: "row", style: "flex-wrap:nowrap" }, input, ok), iss.map((i) => h("div", { class: "msg" }, i.message)))];
    };
    const rows = r.lines.map((l, i) => {
      const line = req.lines[i], has = (f) => l.issues.some((x) => x.field === f), id = line.line_id;
      const setLine = (patch) => { Object.assign(line, patch); set(); };
      const opts = [h("option", { value: "" }, "（品目を選ぶ）")];
      if (l.suggestions && l.suggestions.length) opts.push(h("optgroup", { label: "近い品目" }, l.suggestions.map((c) => h("option", { value: c.code, selected: line.master_code === c.code }, `${c.name} ${c.spec}`))));
      opts.push(h("optgroup", { label: "単価表" }, info.master.map((it) => h("option", { value: it.code, selected: !line.manual && line.master_code === it.code }, `${it.name} ${it.spec}`))));
      opts.push(h("option", { value: "__manual", selected: line.manual }, "単価表にない品（手で入れる）"));
      const sel = h("select", { class: "f" + (has("name") ? " bad" : ""), "data-k": `${id}-code`, onchange: (e) => {
        const v = e.target.value;
        if (v === "__manual") setLine({ manual: true, master_code: null, manual_name: line.manual_name || line.source_name });
        else { const it = info.master.find((m) => m.code === v); setLine({ manual: false, master_code: v || null, unit: line.unit || (it ? it.unit : null) }); }
      } }, opts);
      const nameCell = line.manual
        ? h("div", {}, sel,
            h("input", { class: "f" + (has("name") ? " bad" : ""), "data-k": `${id}-mn`, placeholder: "品名", value: line.manual_name || "", style: "margin-top:4px", onchange: (e) => setLine({ manual_name: e.target.value }) }),
            h("input", { class: "f", "data-k": `${id}-ms`, placeholder: "規格（なくてもよい）", value: line.manual_spec || "", style: "margin-top:4px", onchange: (e) => setLine({ manual_spec: e.target.value }) }))
        : sel;
      const extra = l.issues.length || l.low_confidence || l.note;
      const main = h("tr", { class: has("row") ? "bad-row" : null, style: extra ? "border-bottom:0" : null },
        h("td", { class: "num" }, l.no),
        h("td", { style: "min-width:200px" }, nameCell, line.source_name ? h("div", { class: "small muted" }, "読み取り：" + line.source_name) : null),
        h("td", {}, h("input", { class: "f" + (has("quantity") ? " bad" : ""), "data-k": `${id}-q`, value: line.quantity || "", inputmode: "decimal", style: "width:76px;text-align:right", onchange: (e) => setLine({ quantity: e.target.value.trim() || null }) })),
        h("td", {}, h("input", { class: "f" + (has("unit") ? " bad" : ""), "data-k": `${id}-u`, value: line.unit || "", style: "width:58px", onchange: (e) => setLine({ unit: e.target.value.trim() || null }) }),
          l.master_unit && has("unit") ? h("div", { class: "msg" }, `単価表は「${l.master_unit}」`) : null),
        h("td", { class: "num" }, line.manual
          ? h("input", { class: "f" + (has("unit_price") ? " bad" : ""), "data-k": `${id}-mp`, value: line.manual_unit_price || "", inputmode: "decimal", style: "width:96px;text-align:right", onchange: (e) => setLine({ manual_unit_price: e.target.value }) })
          : num(l.unit_price)),
        h("td", { class: "num" }, l.amount === null ? "" : num(l.amount)),
        h("td", {}, h("button", { type: "button", class: "btn mini", title: "この行を消す", "aria-label": "この行を消す", onclick: () => { req.lines.splice(i, 1); set(); } }, "×")));
      if (!extra) return main;
      return [main, h("tr", { class: "sub" + (has("row") ? " bad-row" : "") }, h("td", {}), h("td", { colspan: 6 },
        h("div", { class: "row", style: "gap:4px 14px" },
          l.issues.map((x) => h("span", { class: "msg" }, x.message)),
          l.low_confidence ? h("label", { class: "small" }, h("input", { type: "checkbox", "data-k": `${id}-c`, checked: line.confirmed, onchange: (e) => setLine({ confirmed: e.target.checked }) }), " 原本と見比べた") : null,
          l.note ? h("span", { class: "small muted" }, "メモ：" + l.note) : null)))];
    });
    const addRow = () => {
      req.lines.push({ line_id: "N" + Date.now().toString(36), source_name: null, master_code: null, manual: false, manual_name: null, manual_spec: null, manual_unit_price: null,
                       quantity: null, unit: null, confidence: 1, uncertain_fields: [], confirmed: false, note: null });
      set();
    };
    const other = r.header_issues.filter((i) => !["customer_name", "contact_person", "subject", "delivery_date", "delivery_place", "remarks"].includes(i.field));
    return h("section", { class: "panel" },
      h("div", { class: "row", style: "justify-content:space-between;margin-bottom:10px" }, h("h3", { style: "margin:0" }, "見積書の中身"), reviewBadge(r.review_count)),
      st.notes.length ? h("div", { class: "notice" }, st.notes.map((n) => h("div", {}, n))) : null,
      h("div", { class: "fields", style: "margin-bottom:14px" }, field("customer_name", "宛先"), field("contact_person", "ご担当"), field("subject", "件名"),
        field("delivery_date", "納期"), field("delivery_place", "納入場所"), field("remarks", "備考", true)),
      h("div", { class: "tbl" }, h("table", {},
        h("thead", {}, h("tr", {}, ["No", "品目（単価表）", "数量", "単位", "単価", "金額", ""].map((t, k) => h("th", { class: [0, 4, 5].includes(k) ? "num" : null }, t)))),
        h("tbody", {}, rows))),
      other.map((i) => h("p", { class: "msg-l" }, i.message)),
      h("div", { class: "row", style: "margin-top:8px" }, h("button", { type: "button", class: "btn mini", onclick: addRow }, "＋ 行を足す")),
      h("div", { class: "totals" },
        h("div", { class: "sum" }, h("span", {}, "小計 ", h("b", {}, yen(r.subtotal))), h("span", {}, `消費税（${Math.round(Number(r.tax_rate) * 100)}%） `, h("b", {}, yen(r.tax))), h("span", {}, "合計 ", h("b", {}, yen(r.total)))),
        finishBtn(job, "Excelで受け取る", r.complete, () => deliver(job, `/api/skills/${job.skill.id}/finish-estimate`, req))),
      !r.complete ? h("p", { class: "small muted", style: "margin:8px 0 0" }, "赤枠がなくなると受け取れます。") : null,
      savedLine(job));
  },
};

// ------------------------------------------------------------------ 請求書チェック
const INV = {
  init: (p) => ({ month: p.period_unknown ? null : p.month || (S.me.months_past[0] || {}).value, fixes: [], addresses: {}, batch: null,
                  note: p.period_unknown ? "いつの分か分かりませんでした。月を選んでください。" : null }),
  title: (job) => (job.state.month ? `${jpMonth(job.state.month)}分 請求書チェック` : "請求書チェック"),
  start: (job) => { if (job.state.month) INV.check(job); },
  restore: (job) => { if (job.state.month) INV.check(job); },
  async check(job, first) {
    const st = job.state, n = ++job.ui.seq;
    const r = await work(job, "台帳から作っています", () => A.post(`/api/skills/${job.skill.id}/check-invoices`, { month: st.month, fixes: st.fixes, addresses: st.addresses }));
    if (!r || n !== job.ui.seq) return;
    st.batch = r; job.ui.saved = null; render();
    persist(job);
  },
  fix(job, rowId, patch) {
    const fx = job.state.fixes, i = fx.findIndex((f) => f.row_id === rowId);
    if (i < 0) fx.push({ row_id: rowId, ...patch }); else fx[i] = { ...fx[i], ...patch };
    INV.check(job);
  },
  lineRow(job, l, editable) {
    const f = job.state.fixes.find((x) => x.row_id === l.row_id) || {}, has = (x) => l.issues.some((i) => i.field === x);
    const touched = l.issues.length > 0 || !!f.row_id;
    const q = touched && editable ? h("input", { class: "f" + (has("quantity") ? " bad" : ""), "data-k": `iq-${l.row_id}`, value: l.quantity_raw ?? "", inputmode: "decimal", style: "width:72px;text-align:right",
      onchange: (e) => INV.fix(job, l.row_id, { quantity: e.target.value.trim() }) }) : num(l.quantity);
    const p = touched && editable ? h("input", { class: "f" + (has("unit_price") ? " bad" : ""), "data-k": `ip-${l.row_id}`, value: f.unit_price ?? l.unit_price_raw ?? (l.unit_price !== null ? num(l.unit_price).replace(/,/g, "") : ""), inputmode: "decimal",
      style: "width:92px;text-align:right", onchange: (e) => INV.fix(job, l.row_id, { unit_price: e.target.value.trim() }) }) : num(l.unit_price);
    return h("tr", { class: has("row") ? "bad-row" : null, style: l.excluded ? "opacity:.5" : null },
      h("td", { style: "white-space:nowrap" }, md(l.date)), h("td", { class: "small", style: "white-space:nowrap" }, l.slip_no || ""),
      h("td", { class: has("name") ? "bad" : null }, [l.name, l.spec].filter(Boolean).join(" ") || "—"),
      h("td", { class: "num" }, q), h("td", { class: has("unit") ? "bad" : null }, l.unit || ""), h("td", { class: "num" }, p),
      h("td", { class: "num" }, l.amount === null || l.excluded ? "" : num(l.amount)),
      h("td", { style: "min-width:140px" }, l.issues.map((i) => h("div", { class: "msg" }, i.message)),
        touched ? h("label", { class: "small" }, h("input", { type: "checkbox", "data-k": `ix-${l.row_id}`, checked: l.excluded, onchange: (e) => INV.fix(job, l.row_id, { exclude: e.target.checked }) }), " 今回は外す") : null));
  },
  view(job) {
    const st = job.state, b = st.batch;
    const head = () => h("tr", {}, ["日付", "伝票", "品名", "数量", "単位", "単価", "金額", ""].map((t, k) => h("th", { class: [3, 5, 6].includes(k) ? "num" : null }, t)));
    const billable = b ? b.invoices.filter((i) => i.lines.some((l) => !l.excluded)) : [];
    const top = h("section", { class: "panel" },
      h("div", { class: "row" }, h("label", { class: "small muted", for: "invMonth" }, "請求する月"),
        h("select", { class: "f", id: "invMonth", "data-k": "inv-month", style: "width:auto", onchange: (e) => { st.month = e.target.value; st.fixes = []; st.addresses = {}; st.note = null; INV.check(job); } },
          st.month ? null : h("option", { value: "", selected: true, disabled: true }, "（月を選ぶ）"),
          S.me.months_past.map((m) => h("option", { value: m.value, selected: m.value === st.month }, m.label + "分"))),
        h("span", { class: "small muted" }, "台帳から作成（AIは使いません）"),
        job.ui.busy ? busy(job.ui.busy) : null),
      b ? h("div", { class: "totals" },
        h("div", { class: "sum" }, h("span", {}, "請求書 ", h("b", {}, `${billable.length} 社`)), h("span", {}, "合計 ", h("b", {}, yen(b.grand_total))),
          !billable.length && !b.review_count ? h("span", { class: "badge red" }, "この月の納品はありません") : reviewBadge(b.review_count)),
        finishBtn(job, "まとめて受け取る（zip）", b.complete, () => deliver(job, `/api/skills/${job.skill.id}/finish-invoices`, { month: st.month, fixes: st.fixes, addresses: st.addresses }))) : null,
      savedLine(job),
      b && b.no_delivery_customers ? h("p", { class: "small muted", style: "margin:8px 0 0" }, `この月に納品のない取引先 ${b.no_delivery_customers} 社は作りません。`) : null);
    if (!b) return h("div", {}, steps(["月を選ぶ", "赤枠を直す", "まとめて受け取る"], 1), st.note ? h("div", { class: "notice red" }, st.note) : null, top);
    const custs = b.invoices.map((inv) => {
      const active = inv.lines.filter((l) => !l.excluded);
      const addr = inv.issues.some((i) => i.code === "address_missing")
        ? h("div", { style: "margin:8px 0" }, h("input", { class: "f bad", "data-k": `ia-${inv.customer_code}`, placeholder: "住所を入れる（今回だけ使います）", value: st.addresses[inv.customer_code] || "",
            onchange: (e) => { st.addresses[inv.customer_code] = e.target.value; INV.check(job); } }))
        : null;
      return h("details", { class: "cust", open: inv.review_count > 0 },
        h("summary", {}, h("span", { class: "cust-name" }, inv.customer_name),
          h("span", { class: "small muted" }, inv.period_start ? `${jpDate(inv.period_start)}〜${jpDate(inv.period_end)}（${inv.closing_label}）` : inv.closing_label),
          h("span", { class: "small" }, `${active.length} 件`), h("b", {}, yen(inv.total)), inv.review_count ? h("span", { class: "badge red" }, `赤枠 ${inv.review_count}`) : null),
        h("div", { class: "inner" }, inv.issues.filter((i) => i.code !== "address_missing").map((i) => h("p", { class: "msg-l" }, i.message)), addr,
          h("div", { class: "tbl" }, h("table", {}, h("thead", {}, head()), h("tbody", {}, inv.lines.map((l) => INV.lineRow(job, l, true))))),
          h("div", { class: "small muted", style: "text-align:right;margin-top:6px" }, `小計 ${yen(inv.subtotal)}　消費税 ${yen(inv.tax)}`)));
    });
    const orphans = b.orphans.length ? h("section", { class: "panel" }, h("h3", {}, "どの請求書にも入らない納品"),
      h("div", { class: "tbl" }, h("table", {}, h("thead", {}, head()), h("tbody", {}, b.orphans.map((l) => INV.lineRow(job, l, false)))))) : null;
    return h("div", {}, steps(["月を選ぶ", "赤枠を直す", "まとめて受け取る"], b.complete ? 3 : 2), st.note ? h("div", { class: "notice red" }, st.note) : null, top, custs, orphans);
  },
};

// ------------------------------------------------------------------ 点検の案内
const NT = {
  init: (p) => ({ start_month: p.period_unknown ? null : p.start_month || S.me.notice_default.start_month, end_month: p.period_unknown ? null : p.end_month || S.me.notice_default.end_month,
                  letters: {}, exclude: [], dates: {}, addresses: {}, batch: null, notes: [],
                  note: p.period_unknown ? "時期が分かりませんでした。はじめと終わりの月を選んでください。" : null }),
  title: (job) => (job.state.start_month ? `点検の案内 ${jpMonth(job.state.start_month)}〜${jpMonth(job.state.end_month)}` : "点検の案内"),
  start: (job) => { if (job.state.start_month && job.state.end_month) NT.check(job); },
  restore: (job) => { if (job.state.start_month && job.state.end_month) NT.check(job); },
  req: (st) => ({ start_month: st.start_month, end_month: st.end_month, letters: st.letters, exclude: st.exclude, dates: st.dates, addresses: st.addresses }),
  async check(job) {
    const st = job.state, n = ++job.ui.seq;
    const r = await work(job, "記録から探しています", () => A.post(`/api/skills/${job.skill.id}/check-notices`, NT.req(st)));
    if (!r || n !== job.ui.seq) return;
    for (const l of r.letters) if (!(l.category in st.letters)) st.letters[l.category] = l.body || "";   // 下書きは1回だけ（直した本文を上書きしない）
    st.batch = r; st.notes = r.notes || []; job.ui.saved = null; render();
    persist(job);
  },
  view(job) {
    const st = job.state, b = st.batch;
    const pickM = (key) => h("select", { class: "f", "data-k": "nt-" + key, style: "width:auto", "aria-label": key === "start_month" ? "はじめの月" : "終わりの月",
      onchange: (e) => { st[key] = e.target.value; if (st.start_month && st.end_month) { st.note = null; NT.check(job); } else render(); } },
      st[key] ? null : h("option", { value: "", selected: true, disabled: true }, "（選ぶ）"),
      S.me.months_future.map((m) => h("option", { value: m.value, selected: m.value === st[key] }, m.label)));
    const active = b ? b.targets.filter((t) => !t.excluded) : [];
    const top = h("section", { class: "panel" },
      h("div", { class: "row" }, h("span", { class: "small muted" }, "目安の時期"), pickM("start_month"), "〜", pickM("end_month"),
        job.ui.busy ? busy(job.ui.busy) : null),
      b ? h("div", { class: "totals" },
        h("div", { class: "sum" }, h("span", {}, "送る相手 ", h("b", {}, `${active.length} 件`)),
          !active.length && !b.review_count ? h("span", { class: "badge red" }, "送る相手がいません") : reviewBadge(b.review_count)),
        finishBtn(job, "案内状を受け取る（zip）", b.complete, () => deliver(job, `/api/skills/${job.skill.id}/finish-notices`, NT.req(st)))) : null,
      savedLine(job));
    if (!b) return h("div", {}, st.note ? h("div", { class: "notice red" }, st.note) : null, top);
    const letters = h("section", { class: "panel" }, h("h3", {}, "案内状の本文（種類ごと）"),
      h("p", { class: "small muted", style: "margin-top:0" }, "宛名・日付・時期は自動で入ります。本文に数字は書きません。"),
      st.notes.map((n) => h("div", { class: "notice red" }, n)),
      b.letters.map((l) => h("div", { class: "letter" },
        h("div", { class: "row", style: "justify-content:space-between" }, h("b", {}, `${l.title}（${l.count} 件）`),
          h("button", { type: "button", class: "btn mini", disabled: !!job.ui.busy, onclick: () => { delete st.letters[l.category]; NT.check(job); } }, "下書きし直す")),
        h("textarea", { class: "f" + (l.issues.length ? " bad" : ""), "data-k": "lt-" + l.category, value: st.letters[l.category] || "", placeholder: "本文",
          onchange: (e) => { st.letters[l.category] = e.target.value; NT.check(job); } }),
        l.issues.map((i) => h("div", { class: "msg" }, i.message)))));
    const tRow = (t, problem) => {
      const has = (c) => t.issues.some((i) => i.code === c);
      return h("tr", { style: t.excluded ? "opacity:.5" : null },
        h("td", {}, t.customer_name ? `${t.customer_name} ${t.honorific}` : h("span", { class: "muted" }, t.customer_code),
          has("address_missing") ? h("input", { class: "f bad", "data-k": "na-" + t.record_id, placeholder: "住所（今回だけ使います）", style: "margin-top:4px", value: st.addresses[t.customer_code] || "",
            onchange: (e) => { st.addresses[t.customer_code] = e.target.value; NT.check(job); } }) : null),
        h("td", {}, t.category), h("td", { class: "small" }, [t.item_name, t.place].filter(Boolean).join("・")),
        h("td", { class: has("date_missing") ? "bad" : null }, problem && has("date_missing")
          ? h("input", { type: "date", class: "f", "data-k": "nd-" + t.record_id, value: st.dates[t.record_id] || "", "aria-label": "基準の日",
              onchange: (e) => { if (e.target.value) st.dates[t.record_id] = e.target.value; else delete st.dates[t.record_id]; NT.check(job); } })
          : t.base_date ? h("span", {}, jpDate(t.base_date), h("div", { class: "small muted" }, t.base_label)) : ""),
        h("td", { class: "num" }, t.due_date ? jpMonth(t.due_date.slice(0, 7)) : ""),
        h("td", { style: "min-width:130px" }, t.issues.map((i) => h("div", { class: "msg" }, i.message)),
          h("label", { class: "small" }, h("input", { type: "checkbox", "data-k": "nx-" + t.record_id, checked: t.excluded,
            onchange: (e) => { st.exclude = e.target.checked ? [...st.exclude, t.record_id] : st.exclude.filter((x) => x !== t.record_id); NT.check(job); } }), " 送らない")));
    };
    const head = () => h("tr", {}, ["宛名", "種類", "対象", "基準の日", "目安", ""].map((t, k) => h("th", { class: k === 4 ? "num" : null }, t)));
    const targets = h("section", { class: "panel" }, h("h3", {}, "送る相手"),
      b.targets.length ? h("div", { class: "tbl" }, h("table", {}, h("thead", {}, head()), h("tbody", {}, b.targets.map((t) => tRow(t, false))))) : h("p", { class: "muted" }, "この時期に当たるお客さんはいません。"));
    const problems = b.problems.length ? h("section", { class: "panel" }, h("h3", {}, "時期が決められない記録"),
      h("div", { class: "tbl" }, h("table", {}, h("thead", {}, head()), h("tbody", {}, b.problems.map((t) => tRow(t, true)))))) : null;
    return h("div", {}, steps(["時期を選ぶ", "赤枠を直す", "案内状を受け取る"], b.complete ? 3 : 2), st.note ? h("div", { class: "notice red" }, st.note) : null, top, letters, targets, problems);
  },
};

// ------------------------------------------------------------------ 社内規程を検索
const QA = {
  init: () => ({ items: [], text: "" }),
  title: (job) => (job.state.items.length ? `質問：${job.state.items[job.state.items.length - 1].q}` : "社内規程を検索"),
  start: (job, p) => { if (p.question) QA.ask(job, p.question); },
  async ask(job, q) {
    q = (q || "").trim();
    if (!q || job.ui.busy) return;
    const item = { q, result: null, error: null };
    job.state.items.unshift(item); job.state.text = "";
    const r = await work(job, "資料を見ています", () => A.post(`/api/skills/${job.skill.id}/ask`, { question: q }));
    if (r) { item.result = r; persist(job); } else { item.error = job.ui.error; job.ui.error = null; }
    render();
  },
  async source(job, c, box) {
    try { const r = await A.get(`/api/skills/${job.skill.id}/source/${encodeURIComponent(c.doc_id)}/${encodeURIComponent(c.section_id)}`); box.replaceChildren(h("pre", {}, r.text)); }
    catch (e) { box.replaceChildren(h("span", { class: "msg" }, e.message)); }
  },
  view(job) {
    const st = job.state;
    const box = h("textarea", { class: "f", "data-k": "qa-text", rows: 2, placeholder: "例：有給休暇は入社してどれくらいでもらえますか", value: st.text,
      oninput: (e) => { st.text = e.target.value; }, onkeydown: (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); QA.ask(job, st.text); } } });
    const items = st.items.map((it) => h("div", { class: "qa-item" },
      h("div", { class: "qa-q" }, "Q. " + it.q),
      !it.result && !it.error && job.ui.busy ? busy(job.ui.busy) : null,
      it.error ? h("p", { class: "msg-l" }, it.error) : null,
      it.result ? [
        it.result.answer ? h("div", { class: "answer" }, it.result.answer) : null,
        it.result.notes.map((n) => h("div", { class: "notice" + (/担当者/.test(n) && it.result.found ? " red" : "") }, n)),
        it.result.citations.map((c) => {
          const full = h("div", {});
          return h("div", { class: "cite" }, h("div", { class: "where" }, `根拠：${c.title} ＞ ${c.heading}`), h("q", {}, c.quote),
            h("details", { ontoggle: (e) => { if (e.target.open && !full.childNodes.length) QA.source(job, c, full); } }, h("summary", {}, "この節を全部見る"), full));
        }),
      ] : null));
    return h("div", {},
      h("section", { class: "panel" },
        h("div", { class: "row", style: "flex-wrap:nowrap;align-items:stretch" }, box, h("button", { type: "button", class: "btn primary", style: "min-width:84px", disabled: !!job.ui.busy, onclick: () => QA.ask(job, st.text) }, "聞く")),
        h("p", { class: "small muted", style: "margin:8px 0 0" }, "会社の資料だけから答え、根拠を示します。"),
        items));
  },
};

// ------------------------------------------------------------------ 文書の下書き（共通）
function wordsOf(issues) { return h("span", { class: "words" }, [...new Set(issues.flatMap((i) => i.words || []))].map((w) => h("i", {}, w))); }
function draftField(job, key, label, value, issues, opts, onChange, onConfirm) {
  const bad = issues.length > 0, confirmable = issues.some((i) => ["number", "perk", "promise"].includes(i.code));
  const input = h(opts.area ? "textarea" : "input", { class: "f" + (bad ? " bad" : ""), "data-k": "d-" + key, value: value || "", rows: opts.area ? opts.rows || 4 : null,
    onchange: (e) => onChange(e.target.value) });
  return h("div", { class: "draft-field" },
    h("div", { class: "lbl" }, h("span", {}, label), confirmable ? h("button", { type: "button", class: "btn mini", onclick: onConfirm }, "確認した") : null),
    input,
    issues.map((i) => h("div", { class: "msg" }, i.message, i.words && i.words.length ? wordsOf([i]) : null)));
}

// ------------------------------------------------------------------ 求人原稿の作成
const JOB_FIELDS = [["job_title", "職種"], ["employment", "雇用形態"], ["wage", "給与"], ["hours", "勤務時間"], ["holidays", "休日"], ["location", "勤務地"], ["requirements", "応募資格"], ["benefits", "待遇・福利厚生"]];
const JP = {
  init: (p) => ({ memo: p.memo || "", request: null, result: null }),
  title: (job) => (job.state.result ? job.state.result.title : "求人原稿の作成"),
  start: (job, p) => { if (p.memo && p.auto) JP.draft(job); },
  async draft(job) {
    const memo = job.state.memo.trim();
    if (!memo) return;
    const r = await work(job, "原稿を下書きしています", () => A.post(`/api/skills/${job.skill.id}/draft-job-post`, { memo }));
    if (!r) return;
    job.state.request = r.request; job.state.result = r.result; persist(job); render();
  },
  async check(job) {
    const n = ++job.ui.seq;
    try {
      const r = await A.post(`/api/skills/${job.skill.id}/check-job-post`, job.state.request);
      if (n !== job.ui.seq) return;
      job.state.result = r; job.ui.error = null; job.ui.saved = null; persist(job);
    } catch (e) { job.ui.error = e.message; }
    render();
  },
  view(job) {
    const st = job.state, r = st.result;
    if (!r) {
      return h("div", {}, steps(["メモを書く", "赤枠を直す", "Wordで受け取る"], 1),
        h("section", { class: "panel" }, h("h3", {}, "求人のメモ"),
          h("textarea", { class: "f", "data-k": "jp-memo", rows: 9, value: st.memo, oninput: (e) => { st.memo = e.target.value; },
            placeholder: "例：\n現場スタッフ募集（正社員）\n給与：日給12,000円〜15,000円\n勤務時間：8:00〜17:00\n休日：日曜・祝日、月2回土曜\n勤務地：山形市内の現場\n配管工事の補助作業。未経験でも大丈夫" }),
          h("p", { class: "small muted", style: "margin:6px 0 0" }, "給与・時間・休日は、メモと会社の資料にあるものだけを使います。"),
          h("div", { class: "row", style: "margin-top:10px" }, h("button", { type: "button", class: "btn primary", disabled: !!job.ui.busy, onclick: () => JP.draft(job) }, "下書きを作る"), job.ui.busy ? busy(job.ui.busy) : null)));
    }
    const req = st.request, d = req.draft, iss = (k) => r.issues.filter((i) => i.field === k);
    const set = (k) => (v) => { d[k] = v.trim() || null; JP.check(job); };
    const ok = (k) => () => { if (!req.confirmed.includes(k)) req.confirmed.push(k); JP.check(job); };
    return h("div", {}, steps(["メモを書く", "赤枠を直す", "Wordで受け取る"], r.complete ? 3 : 2),
      h("div", { class: "two" },
        h("section", { class: "panel" }, h("h3", {}, "元のメモ"), h("div", { class: "source" }, h("pre", {}, req.memo)),
          h("button", { type: "button", class: "btn mini", style: "margin-top:10px", onclick: () => { st.memo = req.memo; st.request = null; st.result = null; render(); } }, "メモを直して作り直す")),
        h("section", { class: "panel" },
          h("div", { class: "row", style: "justify-content:space-between;margin-bottom:10px" }, h("h3", { style: "margin:0" }, "求人原稿"), reviewBadge(r.review_count)),
          h("div", { class: "cols" }, JOB_FIELDS.map(([k, label]) => draftField(job, k, label, d[k], iss(k), {}, set(k), ok(k)))),
          draftField(job, "description", "仕事内容", d.description, iss("description"), { area: true, rows: 5 }, set("description"), ok("description")),
          draftField(job, "appeal", "PRの文", d.appeal, iss("appeal"), { area: true, rows: 3 }, set("appeal"), ok("appeal")),
          h("div", { class: "totals" }, h("span", {}),
            finishBtn(job, "Wordで受け取る", r.complete, () => deliver(job, `/api/skills/${job.skill.id}/finish-job-post`, req))),
          savedLine(job))));
  },
};

// ------------------------------------------------------------------ 問い合わせ返信
const RP = {
  init: (p) => ({ inquiry: p.inquiry || "", memo: p.memo || "", request: null, result: null, final: null }),
  title: (job) => (job.state.result ? job.state.result.title : "問い合わせ返信"),
  start: (job, p) => { if (p.inquiry) RP.draft(job); },
  async draft(job) {
    const st = job.state;
    if (!st.inquiry.trim() && !st.memo.trim()) { job.ui.error = "問い合わせの文か、伝えたいことを入れてください。"; render(); return; }
    const r = await work(job, "返信を下書きしています", () => A.post(`/api/skills/${job.skill.id}/draft-reply`, { inquiry: st.inquiry.trim(), memo: st.memo.trim() }));
    if (!r) return;
    st.request = r.request; st.result = r.result; st.final = null; persist(job); render();
  },
  async check(job) {
    const n = ++job.ui.seq;
    try {
      const r = await A.post(`/api/skills/${job.skill.id}/check-reply`, job.state.request);
      if (n !== job.ui.seq) return;
      job.state.result = r; job.state.final = null; job.ui.error = null; persist(job);
    } catch (e) { job.ui.error = e.message; }
    render();
  },
  async finish(job) {
    const r = await work(job, "仕上げています", () => A.post(`/api/skills/${job.skill.id}/finish-reply`, job.state.request));
    if (r) { job.state.final = r; persist(job); render(); }
  },
  view(job) {
    const st = job.state, r = st.result;
    const inputs = h("section", { class: "panel" }, h("h3", {}, "届いた問い合わせ"),
      h("textarea", { class: "f", "data-k": "rp-inq", rows: r ? 6 : 9, value: st.inquiry, oninput: (e) => { st.inquiry = e.target.value; }, placeholder: "お客様・取引先からのメール文を貼り付け（こちらから送るときは空のまま）" }),
      h("label", { class: "small muted", style: "display:block;margin-top:10px" }, "伝えたいこと（なくてもよい）",
        h("textarea", { class: "f", "data-k": "rp-memo", rows: 2, value: st.memo, oninput: (e) => { st.memo = e.target.value; }, placeholder: "例：新しい納期は12月15日。お詫びを入れる" })),
      h("p", { class: "small muted", style: "margin:6px 0 0" }, "会社の資料と、ここに書いたことだけを元に書きます。"),
      h("div", { class: "row", style: "margin-top:10px" }, h("button", { type: "button", class: "btn primary", disabled: !!job.ui.busy, onclick: () => RP.draft(job) }, r ? "下書きし直す" : "返信を下書き"), job.ui.busy ? busy(job.ui.busy) : null));
    if (!r) return h("div", {}, steps(["問い合わせを入れる", "赤枠を直す", "送る文を受け取る"], 1), inputs);
    const req = st.request, d = req.draft, iss = (k) => r.issues.filter((i) => i.field === k);
    const set = (k) => (v) => { d[k] = v; RP.check(job); };
    const ok = (k) => () => { if (!req.confirmed.includes(k)) req.confirmed.push(k); RP.check(job); };
    const out = st.final ? h("section", { class: "panel" }, h("h3", {}, "送る文"),
      h("p", { class: "small", style: "margin:0 0 6px" }, "件名：", h("b", {}, st.final.subject)),
      h("pre", { class: "final" }, st.final.body),
      h("div", { class: "row", style: "margin-top:10px" },
        h("button", { type: "button", class: "btn primary", onclick: async () => { job.ui.saved = (await A.copy(`件名：${st.final.subject}\n\n${st.final.body}`)) ? "コピーしました。メールに貼り付けてください。" : null; job.ui.saveError = job.ui.saved ? null : "コピーできませんでした。上の文を選んでコピーしてください。"; render(); } }, "コピー"),
        h("button", { type: "button", class: "btn", onclick: async () => { try { await A.save({ name: `返信_${(st.final.subject || "下書き").replace(/[\\/:*?"<>|]/g, "").slice(0, 30)}.txt`, blob: new Blob([`件名：${st.final.subject}\n\n${st.final.body}`], { type: "text/plain" }) }); job.ui.saved = "保存しました。"; } catch (e) { job.ui.saveError = e.message; } render(); } }, "テキストで保存")),
      savedLine(job)) : null;
    return h("div", {}, steps(["問い合わせを入れる", "赤枠を直す", "送る文を受け取る"], st.final ? 3 : 2),
      h("div", { class: "two" }, inputs,
        h("div", {},
          h("section", { class: "panel" },
            h("div", { class: "row", style: "justify-content:space-between;margin-bottom:10px" }, h("h3", { style: "margin:0" }, "返信の下書き"), reviewBadge(r.review_count)),
            r.notes.map((n) => h("div", { class: "notice red" }, n)),
            draftField(job, "subject", "件名", d.subject, iss("subject"), {}, set("subject"), ok("subject")),
            draftField(job, "body", "本文", d.body, iss("body"), { area: true, rows: 12 }, set("body"), ok("body")),
            r.citations.length ? h("div", {}, h("div", { class: "small muted" }, "根拠にした会社の資料"),
              r.citations.map((c) => h("div", { class: "cite" }, h("div", { class: "where" }, `${c.title} ＞ ${c.heading}`), h("q", {}, c.quote)))) : h("p", { class: "small muted" }, "会社の資料は使っていません。"),
            h("div", { class: "totals" }, h("span", { class: "small muted" }, "署名は仕上げで付きます"),
              finishBtn(job, "送る文にする", r.complete, () => RP.finish(job)))),
          out)));
  },
};

const TYPES = { estimate: EST, invoice_batch: INV, notice_batch: NT, knowledge_qa: QA, job_post: JP, reply: RP };

// ------------------------------------------------------------------ 管理（サーバー版の管理者だけ）
async function openAdmin() {
  S.admin = { users: null, usage: null, log: null, pw: null, error: null, roles: ["admin", "staff"] };
  go("admin");
  await loadAdmin();
}
async function loadAdmin() {
  const a = S.admin;
  try {
    const [u, g, l] = await Promise.all([A.get("/api/admin/users"), A.get("/api/admin/usage"), A.get("/api/admin/log?limit=100")]);
    a.users = u.users; a.usage = g; a.log = l.rows; a.error = null;
  } catch (e) { a.error = e.message; }
  render();
}
async function adminDo(fn) {
  const a = S.admin;
  a.error = null; a.pw = null;
  try { await fn(); await loadAdmin(); } catch (e) { a.error = e.message; render(); }
}
function viewAdmin() {
  const a = S.admin;
  if (!a) return h("div");
  const when = (at) => { const [d, t] = at.split("T"); const [, m, dd] = d.split("-"); return `${+m}/${+dd} ${t.slice(0, 5)}`; };
  const name = h("input", { class: "f", "data-k": "adm-name", placeholder: "名前", required: true, maxlength: 40 });
  const login = h("input", { class: "f", "data-k": "adm-login", placeholder: "ログインID（英数字）", required: true, maxlength: 40 });
  const role = h("select", { class: "f", "data-k": "adm-role", "aria-label": "役割" }, h("option", { value: "staff" }, "一般"), h("option", { value: "admin" }, "管理者"));
  const add = h("form", { class: "row", style: "margin-top:12px", onsubmit: (e) => { e.preventDefault(); adminDo(async () => {
    const r = await A.post("/api/admin/users", { name: name.value, login_id: login.value, role: role.value });
    S.admin.pwNext = { lead: `${r.user.name}さんを足しました。ログインID：${r.user.login_id}　仮のパスワード：`, password: r.password };
  }).then(() => { if (S.admin.pwNext) { S.admin.pw = S.admin.pwNext; S.admin.pwNext = null; render(); } }); } },
    h("div", { style: "flex:1 1 160px" }, name), h("div", { style: "flex:1 1 180px" }, login), h("div", { style: "flex:0 0 110px" }, role), h("button", { class: "btn primary", type: "submit" }, "社員を足す"));
  const u = a.usage;
  return h("div", { class: "wrap wide work" },
    h("div", { class: "work-head" }, h("h2", {}, "管理"), h("span", { class: "sub" }, "社員・使った量・記録")),
    a.error ? h("div", { class: "notice red", role: "alert" }, a.error) : null,
    a.pw ? h("div", { class: "notice" }, h("div", { class: "pwbox" }, h("span", {}, a.pw.lead), h("code", {}, a.pw.password),
      h("button", { type: "button", class: "btn mini", onclick: () => { a.pw = null; render(); } }, "控えました")),
      h("div", { class: "small muted" }, "この画面を離れると見られません。ログインしたら変えてもらってください。")) : null,
    h("section", { class: "panel" }, h("h3", {}, "社員"),
      a.users ? h("div", { class: "tbl" }, h("table", {}, h("thead", {}, h("tr", {}, ["名前", "ログインID", "役割", "", ""].map((t) => h("th", {}, t)))),
        h("tbody", {}, a.users.map((x) => h("tr", { style: x.active ? null : "opacity:.5" },
          h("td", {}, h("b", {}, x.name)), h("td", {}, x.login_id), h("td", {}, x.role_label), h("td", { class: "small muted" }, x.active ? "" : "止めています"),
          h("td", { class: "num" },
            h("button", { type: "button", class: "btn mini", onclick: () => adminDo(async () => { const r = await A.post(`/api/admin/users/${x.id}/reset`); S.admin.pwNext = { lead: `${x.name}さんの新しい仮のパスワード：`, password: r.password }; }).then(() => { if (S.admin.pwNext) { S.admin.pw = S.admin.pwNext; S.admin.pwNext = null; render(); } }) }, "パスワード再発行"), " ",
            h("button", { type: "button", class: "btn mini", onclick: () => adminDo(() => A.post(`/api/admin/users/${x.id}/active`, { active: !x.active })) }, x.active ? "止める" : "戻す"))))))) : h("p", { class: "busy" }, h("i", { class: "spin" }), "読み込み中…"),
      add),
    u ? h("section", { class: "panel" }, h("h3", {}, `今月のAIの使用量（${jpMonth(u.month)}）`),
      h("p", { style: "margin:0 0 8px", class: u.level === "ok" ? "" : "msg-l" }, u.cap_yen ? `${yen(u.used_yen)} ／ 上限 ${yen(u.cap_yen)}` : yen(u.used_yen), h("span", { class: "small muted" }, "（目安）"),
        u.mock ? h("span", { class: "small muted" }, "　見本モードのため、AIは使っていません。") : null),
      h("div", { class: "tbl" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "スキル"), h("th", { class: "num" }, "回数"), h("th", { class: "num" }, "目安"))),
        h("tbody", {}, u.skills.length ? u.skills.map((s) => h("tr", {}, h("td", {}, s.name), h("td", { class: "num" }, num(s.calls)), h("td", { class: "num" }, yen(s.cost_yen))))
          : h("tr", {}, h("td", { colspan: 3, class: "muted" }, "まだありません")))))) : null,
    a.log ? h("section", { class: "panel" }, h("h3", {}, "記録（新しい順）"),
      h("div", { class: "tbl" }, h("table", {}, h("thead", {}, h("tr", {}, ["日時", "社員", "したこと", "中身"].map((t) => h("th", {}, t)))),
        h("tbody", {}, a.log.map((x) => h("tr", {}, h("td", { class: "small", style: "white-space:nowrap" }, when(x.at)), h("td", { class: "small" }, x.user_name || ""),
          h("td", { class: "small" }, x.label), h("td", { class: "small", style: "word-break:break-all" }, x.text))))))) : null);
}

// ------------------------------------------------------------------ パスワード
function openPassword() {
  const d = $("#pwDlg");
  $("#pwCur").value = ""; $("#pwNew").value = ""; $("#pwErr").textContent = "";
  d.showModal();
}
$("#pwCancel").addEventListener("click", () => $("#pwDlg").close());
$("#pwForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await A.post("/api/me/password", { current: $("#pwCur").value, new: $("#pwNew").value });
    $("#pwDlg").close();
  } catch (err) { $("#pwErr").textContent = err.message; }
});

// ------------------------------------------------------------------ はじめ
$("#new").addEventListener("click", () => { S.job = null; S.homeNote = null; go("home"); const t = $("[data-k=compose]"); if (t) t.focus(); });
$("#menuBtn").addEventListener("click", () => { S.menu = !S.menu; renderSide(); });
$("#safe").addEventListener("click", () => { S.safe = !S.safe; renderSide(); });
(async function start() {
  try {
    S.me = await A.get("/api/me");
  } catch (e) {
    $("#view").replaceChildren(h("div", { class: "notice red", style: "margin-top:40px" }, e.message || "読み込めませんでした。開き直してください。"));
    return;
  }
  S.skills = S.me.skills;
  document.title = S.me.product;
  $("#pname").textContent = S.me.product; $("#topName").textContent = S.me.product;
  renderMe();
  render();
  if (A.aiReady) A.aiReady.then(() => render());
  try { S.history = (await A.get("/api/jobs")).jobs; renderSide(); } catch (_) { /* 履歴が読めなくても使える */ }
})();
