import { extractStructured } from '../ai.js';
import { HttpError, withRetry, UNTRUSTED_NOTE, jstToday } from '../http.js';
import { knowledge } from './knowledge.js';
import data from '../../public/data/nodus.json' with { type: 'json' };

const MAX_TEXT = 4000;
const NONE = '該当なし';
const yen = (n) => Math.round(Number(n) || 0);

const str = { type: 'string' };
const num = { type: ['number', 'null'] };
const strs = { type: 'array', items: str };

const TOOLS = {
  estimate: {
    name: 'submit_nodus_estimate', description: '見積依頼の内容',
    schema: {
      type: 'object', required: ['customer', 'subject', 'delivery', 'items', 'questions'],
      properties: {
        customer: str, subject: str, delivery: str, questions: strs,
        items: { type: 'array', items: { type: 'object', required: ['product', 'written', 'qty'], properties: { product: { type: 'string', enum: [...data.products.map((p) => p.name), NONE] }, written: str, qty: num } } },
      },
    },
    system: [
      `あなたは「${data.company}」の見積担当の補助です。見積依頼のメールやFAXから、宛先・件名・納期・品目と数量を取り出します。`,
      '品目は下の商品一覧から選ぶ。一覧に無いものは「該当なし」にし、written に書かれていたとおりの名前を入れる。',
      '金額は計算しない。数量が書かれていなければ qty は null。分からないこと・確認が必要なことは questions に短く書く。',
      `商品一覧：${data.products.map((p) => p.name).join('／')}`,
    ],
  },
  job: {
    name: 'submit_nodus_job', description: '求人原稿',
    schema: {
      type: 'object', required: ['title', 'catch', 'sections', 'questions'],
      properties: { title: str, catch: str, questions: strs, sections: { type: 'array', items: { type: 'object', required: ['heading', 'text'], properties: { heading: str, text: str } } } },
    },
    system: [
      `あなたは「${data.company}」の採用担当の補助です。メモから、ハローワークや求人サイトに載せる求人原稿をつくります。`,
      'sections は「仕事内容」「応募資格」「勤務時間」「給与」「休日・休暇」「勤務地」「待遇」「応募方法」の順。',
      'メモと下の会社の決まりに無いこと（特に給与の額）は作らず【要確認】と書き、questions にも入れる。誇張しない。',
      `会社の決まり：${data.jobRules.join('／')}`,
    ],
  },
  reply: {
    name: 'submit_nodus_reply', description: '問い合わせへの返信の下書き',
    schema: { type: 'object', required: ['subject', 'body', 'checks'], properties: { subject: str, body: str, checks: strs } },
    system: [
      `あなたは「${data.company}」の問い合わせ担当の補助です。届いた問い合わせに、丁寧な日本語で返信の下書きを書きます。`,
      '下の社内ルールに書いてあることだけで答える。ルールに無いこと、約束になることは書かず「担当者よりご連絡します」とし、checks に入れる。',
      `社内ルール：${data.replyRules.join('／')}`,
      `署名は「${data.company} お客様窓口」。`,
    ],
  },
  invoice: {
    name: 'submit_nodus_invoice', description: '請求書の読み取り',
    schema: {
      type: 'object', required: ['issuer', 'invoice_no', 'items', 'subtotal', 'tax', 'total'],
      properties: {
        issuer: str, invoice_no: str, subtotal: num, tax: num, total: num,
        items: { type: 'array', items: { type: 'object', required: ['name', 'qty', 'unit_price', 'amount'], properties: { name: str, qty: num, unit_price: num, amount: num } } },
      },
    },
    system: [
      '請求書から、発行元・登録番号・明細（品名・数量・単価・金額）・小計・消費税・合計を、書かれている数字のとおりに写します。',
      '計算や訂正はしない。読めない数字は null。',
    ],
  },
};

function estimateResult(v) {
  const lines = (v.items ?? []).map((it) => {
    const p = data.products.find((x) => x.name === it.product);
    const qty = Number.isFinite(it.qty) ? it.qty : null;
    return p
      ? { name: p.name, qty, unit: p.unit, price: p.price, amount: qty == null ? null : yen(p.price * qty) }
      : { name: it.written || it.product, qty, unit: '', price: null, amount: null };
  });
  const subtotal = lines.reduce((s, l) => s + (l.amount ?? 0), 0);
  const tax = Math.floor(subtotal * data.taxRate);
  const checks = [...(v.questions ?? [])];
  for (const l of lines) {
    if (l.price == null) checks.push(`「${l.name}」は商品一覧に無いため、単価を入れてください`);
    else if (l.qty == null) checks.push(`「${l.name}」の数量が書かれていません`);
  }
  return { customer: v.customer, subject: v.subject, delivery: v.delivery, lines, subtotal, tax, total: subtotal + tax, taxRate: data.taxRate, checks };
}

function invoiceResult(v) {
  const rows = (v.items ?? []).map((it) => {
    const expect = Number.isFinite(it.qty) && Number.isFinite(it.unit_price) ? yen(it.qty * it.unit_price) : null;
    return { ...it, expect, ok: expect != null && expect === yen(it.amount) };
  });
  const sum = rows.reduce((s, r) => s + yen(r.amount), 0);
  const checks = [];
  const add = (ok, text) => checks.push({ ok, text });
  rows.forEach((r) => { if (!r.ok) add(false, `「${r.name}」：${Number(r.qty).toLocaleString('ja-JP')} × ${Number(r.unit_price).toLocaleString('ja-JP')} = ${r.expect?.toLocaleString('ja-JP') ?? '？'}円（記載は${yen(r.amount).toLocaleString('ja-JP')}円）`); });
  add(sum === yen(v.subtotal), `小計：明細の合計は${sum.toLocaleString('ja-JP')}円${sum === yen(v.subtotal) ? '' : `（記載は${yen(v.subtotal).toLocaleString('ja-JP')}円）`}`);
  const rate = [0.1, 0.08].find((r) => Math.floor(yen(v.subtotal) * r) === yen(v.tax));
  add(rate != null, rate != null ? `消費税：${rate * 100}%で合っています` : `消費税：小計の10%・8%のどちらとも合いません（記載は${yen(v.tax).toLocaleString('ja-JP')}円）`);
  add(yen(v.subtotal) + yen(v.tax) === yen(v.total), `合計：小計＋消費税＝${(yen(v.subtotal) + yen(v.tax)).toLocaleString('ja-JP')}円${yen(v.subtotal) + yen(v.tax) === yen(v.total) ? '' : `（記載は${yen(v.total).toLocaleString('ja-JP')}円）`}`);
  add(/^T\d{13}$/.test(String(v.invoice_no || '').replace(/[\s-]/g, '')), v.invoice_no ? `登録番号：${v.invoice_no}` : '登録番号：見当たりません');
  return { issuer: v.issuer, invoiceNo: v.invoice_no, rows, subtotal: v.subtotal, tax: v.tax, total: v.total, checks, allOk: checks.every((c) => c.ok) };
}

export async function nodus(env, body) {
  const skill = String(body?.skill || '');
  const text = typeof body?.text === 'string' ? body.text.trim() : '';
  const image = typeof body?.image === 'string' ? body.image : '';
  if (!text && !image) throw new HttpError(400, '内容を入力するか、ファイルを添付してください');
  if (text.length > MAX_TEXT) throw new HttpError(400, `${MAX_TEXT}文字までにしてください`);

  if (skill === 'rules') {
    const r = await knowledge(env, { question: text.slice(0, 500) });
    return { skill, found: r.found, answer: r.answer, notice: r.confirmText, citations: r.citations.map((c) => ({ title: c.title, heading: c.heading, quote: c.quote })) };
  }
  const t = TOOLS[skill];
  if (!t) throw new HttpError(400, 'スキルを選んでください');
  const v = await withRetry(async () => {
    const out = await extractStructured(env, {
      tool: t,
      system: [...t.system, UNTRUSTED_NOTE].join('\n'),
      userText: `今日の日付：${jstToday()}\n${text || '（添付の画像を読んでください）'}`,
      imageBase64: image || undefined,
      maxTokens: 2500,
    });
    if (!out || typeof out !== 'object') throw new Error('schema: object');
    return out;
  });
  if (skill === 'estimate') return { skill, ...estimateResult(v) };
  if (skill === 'invoice') return { skill, ...invoiceResult(v) };
  return { skill, ...v };
}
