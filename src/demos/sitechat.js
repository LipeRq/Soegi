// デモC：サイトのチャットボット。サイトに書いてある内容だけで答える。
// 同じIPから1日30回まで、1回300文字まで。会話の履歴は画面側が持ち、直近の数往復だけ送ってもらう（保存しない）。
// 答えは2通りで返す：まとめて返す（/api/site-chat、LINE からも使う）と、少しずつ返す（/api/site-chat-stream）。
import { extractStructured, streamStructured, AIError } from '../ai.js';
import { SITE_TOOL, validateSiteAnswer } from '../schemas.js';
import { HttpError, withRetry, UNTRUSTED_NOTE } from '../http.js';
import { buildSiteContext, finalizeSiteAnswer, innToSections, pageLabel, cardMenu } from '../core/sitebot.js';
import { readPartialBool, readPartialString } from '../core/partial.js';
import { allowPerDay } from '../guard.js';
import { pricingKnowledge, pricingRows } from '../../public/js/pricing.js';
import bot from '../../public/data/sitebot.json' with { type: 'json' };
import inn from '../../public/data/yukiakari.json' with { type: 'json' };

export const CHAT_MAX = 300;
export const CHAT_PER_DAY = 30;
const HISTORY_TURNS = 6;
const ANSWER_MAX = 1500;

/** 料金と宿の情報を差し込んだ、プロフィールごとの知識 */
export function loadProfiles() {
  const out = {};
  for (const [key, p] of Object.entries(bot.profiles)) {
    const sections = p.sections === '__INN__'
      ? innToSections(inn)
      : p.sections.map((s) => (s.text === '__PRICING__' ? { ...s, text: pricingKnowledge() } : s));
    const cards = p.cards
      ? Object.fromEntries(Object.entries(p.cards).map(([id, c]) => [id, c.rows === '__PRICING__' ? { ...c, ...pricingRows() } : c]))
      : undefined;
    out[key] = { ...p, key, sections, cards };
  }
  return out;
}
const PROFILES = loadProfiles();

function systemFor(p) {
  const cards = cardMenu(p);
  return [
    `あなたは「${p.name}」のサイトの案内係です。サイトを見に来た方の質問に、下の「サイトの内容」だけを使って答えます。`,
    UNTRUSTED_NOTE,
    '決まりごと：',
    '- サイトの内容に書いてあることだけで答える。書いていないことは found を false にする（推測で答えない）。',
    '- 質問と同じ言語で、短く答える。1〜2文、日本語なら合わせて80文字くらいまで。結論を最初に書く。',
    '- 前置き（「ご質問ありがとうございます」など）、質問の言い直し、締めのあいさつは書かない。箇条書きにしない。',
    '- 金額・時間などの数字はサイトの内容のとおりに書く。言葉づかいは丁寧語（です・ます）にする。',
    '- できないこと・お引き受けしないことは、はっきり「お引き受けしていません」と伝える。',
    '- 効果や結果を約束しない（「◯時間減ります」などと言わない）。',
    '- 相談・問い合わせに進むと役立つ質問なら suggest_consult を true にする。',
    '- 名前・電話番号・住所などの個人情報を聞き出さない。',
    '- 「AI」という語は使わず、「自動化」「仕組み」「外部の文章作成サービス」などと言い換える。ただし、生成AIを使うかを聞かれたら、外部の文章作成サービス（生成AI）を使うことを正確に答える。',
    `- link_ids には関係するページの id を、次の中から選ぶ：${Object.keys(p.links).join(', ')}`,
    ...(cards ? [
      `- card_ids には、答えと一緒に見せると役立つカードの id を、次の中から最大2つ選ぶ（役立たなければ空）：${cards}`,
      '- カードを出すときは、カードに載っている一覧や手順を文章で繰り返さない。答えは要点の1文にして、「下にまとめました」などで詳しくはカードに任せる。',
    ] : ['- card_ids は空にする。']),
    '- followups には、訪問者が次に聞きそうな質問を、質問と同じ言語で2〜3個入れる。1つ20文字前後で、サイトの内容で答えられるものだけにする。「AI」という語は使わない。',
    '- 「訪問者がいま見ているページ」が書かれていたら、答えの参考にする（質問と関係なければ触れない）。',
    '',
    '# サイトの内容',
    buildSiteContext(p),
  ].join('\n');
}

const cleanHistory = (h) => (Array.isArray(h) ? h : [])
  .filter((m) => m && (m.role === 'user' || m.role === 'bot') && typeof m.text === 'string')
  .slice(-HISTORY_TURNS)
  .map((m) => `${m.role === 'user' ? '訪問者' : '案内係'}：${m.text.slice(0, 600)}`);

/** モデルに渡す内容。system は毎回同じ（前方一致のキャッシュが効く）。ページと会話は userText に入れる */
function siteRequest(p, message, historyRaw, path) {
  const history = cleanHistory(historyRaw);
  const page = pageLabel(p, path);
  return {
    tool: SITE_TOOL,
    system: systemFor(p),
    userText: [
      page ? `訪問者がいま見ているページ：${page}\n` : '',
      history.length ? `これまでの会話：\n${history.join('\n')}\n` : '',
      `今回の質問：${message}`,
    ].join(''),
    maxTokens: 1200,
  };
}

const profileOf = (key) => PROFILES[key] ?? PROFILES.soegi;

/**
 * チャットの最初の画面（できること・デモと見本）。固定のデータだけを返す（モデルは使わない）
 * 見本は、カード（samples）と同じ一覧を使う
 * @param {string} key プロフィール
 * @returns {object|null} 最初の画面が無いプロフィールは null
 */
export function siteHome(key) {
  const p = PROFILES[key];
  if (!p?.home) return null;
  const samples = p.cards?.samples?.items ?? [];
  const showcase = p.home.showcase.flatMap((x) => (x === '__SAMPLES__'
    ? samples.map((s) => ({ img: s.img, tag: '見本', title: s.short || s.title, href: s.href }))
    : [x]));
  return { name: p.name, ...p.home, showcase };
}

/** AIに答えさせて、サイトの内容と照合した形にする（回数の制限は呼び出し側で）。LINE からも使う */
export async function answerSite(env, profileKey, message, historyRaw = [], path = '') {
  const p = profileOf(profileKey);
  const req = siteRequest(p, message, historyRaw, path);
  const v = await withRetry(async () => validateSiteAnswer(await extractStructured(env, req)));
  return finalizeSiteAnswer(p, v);
}

/** 入力の確認と、1日の回数の確認（少しずつ返す前に済ませ、エラーは普通のエラー応答で返す） */
async function admit(env, body, ip) {
  const message = typeof body?.message === 'string' ? body.message.trim() : '';
  if (!message) throw new HttpError(400, '質問を入力してください');
  if (message.length > CHAT_MAX) throw new HttpError(400, `${CHAT_MAX}文字までにしてください`);
  const day = await allowPerDay(env, 'chat', ip, CHAT_PER_DAY);
  if (!day.ok) throw new HttpError(429, '本日の質問の上限に達しました。お電話かメールでお問い合わせください');
  return message;
}

export async function siteChat(env, body, ip) {
  const message = await admit(env, body, ip);
  return answerSite(env, body?.profile, message, body?.history, body?.page);
}

const isShapeError = (e) => e instanceof Error && (e.message.startsWith('schema:') || e.message.includes('JSONではありません'));

function publicMessage(e) {
  if (e instanceof AIError) return e.message;
  if (isShapeError(e)) return '答えの形が崩れました。もう一度お試しください';
  return '答えを出せませんでした。時間をおいてお試しください';
}

/**
 * 少しずつ返す版。Server-Sent Events の形で、次の3種類を送る。
 *   {t:'text', v:'…'}   答えの続き（found が true と分かってから）
 *   {t:'done', data:{…}} 照合済みの答え（answerSite と同じ形）。画面はこれで答えを確定する
 *   {t:'error', error:'…'}
 * @param {{waitUntil?:(p:Promise<unknown>)=>void}} [ctx] Worker の ctx（応答を返したあとも、書き終えるまで動かすため）
 * @returns {Promise<ReadableStream<Uint8Array>>}
 */
export async function siteChatStream(env, body, ip, ctx) {
  const message = await admit(env, body, ip);
  const p = profileOf(body?.profile);
  const req = siteRequest(p, message, body?.history, body?.page);

  const enc = new TextEncoder();
  const { readable, writable } = new TransformStream();
  const writer = writable.getWriter();
  // 相手が途中で閉じたときの書き込みエラーは無視する
  const send = (obj) => writer.write(enc.encode(`data: ${JSON.stringify(obj)}\n\n`)).catch(() => {});

  const run = async () => {
    let sent = 0;
    const onUpdate = (partial) => {
      if (readPartialBool(partial, 'found') !== true) return;
      const s = readPartialString(partial, 'answer');
      if (!s) return;
      const value = s.value.slice(0, ANSWER_MAX);
      if (value.length > sent) { send({ t: 'text', v: value.slice(sent) }); sent = value.length; }
    };
    try {
      let v;
      try {
        v = validateSiteAnswer(await streamStructured(env, req, onUpdate));
      } catch (e) {
        if (!isShapeError(e)) throw e;
        // 形が崩れたときは1回だけ、まとめて受け取り直す（画面は done の答えで置き換える）
        v = validateSiteAnswer(await extractStructured(env, req));
      }
      await send({ t: 'done', data: finalizeSiteAnswer(p, v) });
    } catch (e) {
      await send({ t: 'error', error: publicMessage(e) });
    } finally {
      await writer.close().catch(() => {});
    }
  };
  const job = run();
  ctx?.waitUntil?.(job);
  return readable;
}
