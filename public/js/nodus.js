import { getPass, setPass, h, clear } from './common.js';
import { toJpeg } from './image.js';

const $ = (id) => document.getElementById(id);

const ICONS = {
  doc: 'M7 3h7l5 5v13H7z M14 3v5h5 M10 13h6 M10 17h6',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4 21c.6-4 4-6 8-6 M15 19l2 2 4-4',
  chat: 'M4 5h16v11H9l-5 4z M8 9h8 M8 12h5',
  search: 'M7 3h7l5 5v6 M7 3v18h6 M17 19a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M19.5 18.5L22 21',
  check: 'M4 4h16v16H4z M8 12l3 3 5-6',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 7v5l3 2',
  clip: 'M20 11l-8.5 8.5a5 5 0 0 1-7-7L13 4a3.5 3.5 0 0 1 5 5l-8.5 8.5a2 2 0 0 1-3-3L14 7',
  up: 'M12 19V5 M6 11l6-6 6 6',
};
function icon(name) {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS(NS, 'path');
  p.setAttribute('d', ICONS[name]);
  svg.append(p);
  return h('span', { class: 'ic' }, svg);
}
document.querySelectorAll('[data-icon]').forEach((el) => el.append(icon(el.dataset.icon).firstChild));

const SKILLS = [
  { key: 'estimate', label: '見積書の下書き', icon: 'doc', card: 'メール・FAXから項目抽出' },
  { key: 'job', label: '求人原稿の作成', icon: 'user' },
  { key: 'reply', label: '問い合わせ返信', icon: 'chat', card: '社内ルールに沿った回答作成' },
  { key: 'rules', label: '社内規程を検索', icon: 'search', card: 'マニュアルから該当箇所を提示' },
  { key: 'invoice', label: '請求書チェック', icon: 'check' },
];
const byKey = Object.fromEntries(SKILLS.map((s) => [s.key, s]));
let skill = 'estimate';
let file = null;
let busy = false;

function setSkill(k) {
  skill = k;
  $('chip').textContent = `スキル：${byKey[k].label}`;
  document.querySelectorAll('#skills button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.key === k)));
}

for (const s of SKILLS) {
  $('skills').append(h('button', { type: 'button', dataset: { key: s.key }, onclick: () => { setSkill(s.key); $('text').focus(); } }, icon(s.icon), s.label));
  if (s.card) $('cards').append(h('button', { type: 'button', onclick: () => { setSkill(s.key); $('text').focus(); } }, icon(s.key === 'rules' ? 'doc' : s.icon), h('b', {}, s.label), h('small', {}, s.card)));
}
$('chip').addEventListener('click', () => {
  const i = SKILLS.findIndex((s) => s.key === skill);
  setSkill(SKILLS[(i + 1) % SKILLS.length].key);
});
setSkill(skill);

const HKEY = 'nodus-history';
const loadHistory = () => { try { return JSON.parse(sessionStorage.getItem(HKEY) || '[]'); } catch { return []; } };
const saveHistory = (list) => { try { sessionStorage.setItem(HKEY, JSON.stringify(list.slice(0, 8))); } catch { /* */ } };
function renderHistory() {
  const box = clear($('history'));
  for (const item of loadHistory()) {
    box.append(h('button', { type: 'button', onclick: () => openHistory(item) }, icon(item.skill === 'estimate' ? 'doc' : 'clock'), h('span', {}, item.title)));
  }
}
function titleOf(k, r, text) {
  if (k === 'estimate') return `${r.customer || '見積'} 見積メール確認`;
  if (k === 'invoice') return `${r.issuer || '請求書'} 請求書チェック`;
  if (k === 'job') return r.title ? `${r.title.split('（')[0]}求人案` : '求人案';
  if (k === 'reply') return (r.subject || '問い合わせ返信').replace(/^Re:\s*/, '');
  return text.slice(0, 18) || byKey[k].label;
}

function showFile() {
  const box = clear($('file'));
  box.hidden = !file;
  if (file) box.append(icon('clip'), h('span', {}, file.name), h('button', { type: 'button', 'aria-label': '外す', onclick: () => { file = null; showFile(); } }, '×'));
}
async function takeFile(f) {
  if (!f) return;
  if (f.type.startsWith('image/')) {
    const { base64 } = await toJpeg(f);
    file = { name: f.name, image: base64 };
  } else {
    file = { name: f.name, text: (await f.text()).slice(0, 4000) };
  }
  showFile();
}
$('pick').addEventListener('change', (e) => { takeFile(e.target.files[0]); e.target.value = ''; });
const form = $('form');
form.addEventListener('dragover', (e) => { e.preventDefault(); form.classList.add('drag'); });
form.addEventListener('dragleave', () => form.classList.remove('drag'));
form.addEventListener('drop', (e) => { e.preventDefault(); form.classList.remove('drag'); takeFile(e.dataTransfer.files[0]); });

async function post(path, body) {
  const res = await fetch(path, { method: 'POST', headers: { 'content-type': 'application/json', 'x-demo-pass': encodeURIComponent(getPass()) }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => null);
  if (res.status === 401) { setPass(''); $('gate').hidden = false; throw new Error('パスワードを入れ直してください'); }
  if (!res.ok || !data?.ok) throw new Error(data?.error || 'うまく処理できませんでした');
  return data.data;
}

const fmt = (n) => (n == null || Number.isNaN(Number(n)) ? '—' : Number(n).toLocaleString('ja-JP'));
const copyBtn = (text) => h('button', { type: 'button', onclick: async (e) => { await navigator.clipboard.writeText(text); e.target.textContent = 'コピーしました'; } }, 'コピー');
const checksList = (items) => (items?.length ? h('ul', { class: 'checks' }, items.map((c) => h('li', {}, h('span', { class: 'ng' }, '！'), c))) : null);
const marked = (t) => {
  const parts = String(t).split('【要確認】');
  return parts.flatMap((p, i) => (i ? [h('span', { class: 'todo' }, '【要確認】'), p] : [p]));
};

const RENDER = {
  estimate(r) {
    const text = [`${r.customer} 御中`, `件名：${r.subject}`, ...r.lines.map((l) => `${l.name}　${fmt(l.qty)}${l.unit}　@${fmt(l.price)}　${fmt(l.amount)}円`), `小計 ${fmt(r.subtotal)}円／消費税 ${fmt(r.tax)}円／合計 ${fmt(r.total)}円`].join('\n');
    return [
      h('p', { class: 'meta' }, h('span', {}, '宛先 ', h('b', {}, r.customer || '—')), h('span', {}, '件名 ', h('b', {}, r.subject || '—')), h('span', {}, '納期 ', h('b', {}, r.delivery || '—'))),
      h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, '品名'), h('th', { class: 'n' }, '数量'), h('th', { class: 'n' }, '単価'), h('th', { class: 'n' }, '金額'))),
        h('tbody', {}, r.lines.map((l) => h('tr', { class: l.price == null ? 'bad' : '' }, h('td', {}, l.name), h('td', { class: 'n' }, `${fmt(l.qty)}${l.unit}`), h('td', { class: 'n' }, fmt(l.price)), h('td', { class: 'n' }, fmt(l.amount)))))),
      h('div', { class: 'totals' }, h('div', {}, h('span', {}, '小計'), h('span', {}, `${fmt(r.subtotal)}円`)), h('div', {}, h('span', {}, `消費税（${Math.round(r.taxRate * 100)}%）`), h('span', {}, `${fmt(r.tax)}円`)), h('div', { class: 'grand' }, h('span', {}, '合計'), h('span', {}, `${fmt(r.total)}円`))),
      checksList(r.checks),
      h('div', { class: 'actions' }, copyBtn(text)),
    ];
  },
  invoice(r) {
    return [
      h('p', { class: `verdict ${r.allOk ? 'ok' : 'ng'}` }, r.allOk ? '問題は見つかりませんでした' : `${r.checks.filter((c) => !c.ok).length}か所、確認が必要です`),
      h('p', { class: 'meta' }, h('span', {}, '発行元 ', h('b', {}, r.issuer || '—'))),
      h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, '品名'), h('th', { class: 'n' }, '数量'), h('th', { class: 'n' }, '単価'), h('th', { class: 'n' }, '金額'), h('th', {}, ''))),
        h('tbody', {}, r.rows.map((x) => h('tr', { class: x.ok ? '' : 'bad' }, h('td', {}, x.name), h('td', { class: 'n' }, fmt(x.qty)), h('td', { class: 'n' }, fmt(x.unit_price)), h('td', { class: 'n' }, fmt(x.amount)), h('td', {}, h('span', { class: `mark ${x.ok ? 'ok' : 'ng'}` }, x.ok ? '✓' : '要確認')))))),
      h('ul', { class: 'checks list' }, r.checks.map((c) => h('li', {}, h('span', { class: c.ok ? 'ok' : 'ng' }, c.ok ? '✓' : '！'), c.text))),
    ];
  },
  reply(r) {
    return [h('p', { class: 'subject' }, `件名：${r.subject}`), h('p', { class: 'body' }, r.body), checksList(r.checks), h('div', { class: 'actions' }, copyBtn(`${r.subject}\n\n${r.body}`))];
  },
  job(r) {
    const text = [r.title, r.catch, ...r.sections.map((s) => `■${s.heading}\n${s.text}`)].join('\n\n');
    return [
      h('div', { class: 'job' }, h('p', { class: 'subject' }, r.title), h('p', { class: 'catch' }, r.catch), h('dl', {}, r.sections.flatMap((s) => [h('dt', {}, s.heading), h('dd', {}, marked(s.text))]))),
      checksList(r.questions),
      h('div', { class: 'actions' }, copyBtn(text)),
    ];
  },
  rules(r) {
    return [
      h('p', { class: 'body' }, r.answer),
      r.notice ? h('p', { class: 'notice' }, r.notice) : null,
      r.citations.length ? h('div', { class: 'cites' }, r.citations.map((c) => h('div', { class: 'cite' }, h('b', {}, `${c.title}｜${c.heading}`), c.quote))) : null,
    ];
  },
};

function resultCard(k, r) {
  return h('section', { class: 'res' }, h('h2', {}, icon(byKey[k].icon), byKey[k].label), RENDER[k](r));
}
function userBubble(k, text, name) {
  return h('div', { class: 'msg-user' }, h('small', {}, byKey[k].label), name ? `📎 ${name}${text ? '\n' : ''}` : '', text);
}

function openHistory(item) {
  document.querySelector('.app').classList.add('chat');
  const t = clear($('thread'));
  t.append(userBubble(item.skill, item.text, item.file), resultCard(item.skill, item.result));
  setSkill(item.skill);
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const text = $('text').value.trim();
  if (busy || (!text && !file)) return;
  busy = true; $('send').disabled = true;
  const k = skill; const f = file;
  const app = document.querySelector('.app');
  app.classList.add('chat');
  const t = $('thread');
  t.append(userBubble(k, text, f?.name));
  const wait = h('div', { class: 'thinking' }, h('i'), h('i'), h('i'), `${byKey[k].label}を進めています`);
  t.append(wait);
  $('text').value = ''; file = null; showFile();
  wait.scrollIntoView({ behavior: 'smooth', block: 'end' });
  try {
    const r = await post('/api/nodus', { skill: k, text: f?.text ? `${text}\n\n${f.text}`.trim() : text, image: f?.image });
    const card = resultCard(k, r);
    wait.replaceWith(card);
    card.scrollIntoView({ behavior: 'smooth', block: 'start' });
    const list = loadHistory();
    list.unshift({ skill: k, title: titleOf(k, r, text), text, file: f?.name, result: r });
    saveHistory(list); renderHistory();
  } catch (ex) {
    wait.replaceWith(h('p', { class: 'error' }, ex.message));
  } finally {
    busy = false; $('send').disabled = false;
  }
});
$('text').addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) form.requestSubmit(); });

$('new').addEventListener('click', () => {
  document.querySelector('.app').classList.remove('chat');
  clear($('thread'));
  $('text').value = ''; file = null; showFile();
  $('text').focus();
});

$('gate-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const v = $('pass').value;
  const res = await fetch('/api/verify', { method: 'POST', headers: { 'content-type': 'application/json', 'x-demo-pass': encodeURIComponent(v) }, body: '{}' }).catch(() => null);
  if (res?.ok) { setPass(v); $('gate').hidden = true; $('gate-err').textContent = ''; $('text').focus(); }
  else $('gate-err').textContent = 'パスワードが違います';
});
if (!getPass()) $('gate').hidden = false;
renderHistory();
