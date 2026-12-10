// デモC：サイトのチャットボット。サイトに書いてある内容だけで答え、リンクは決めた一覧からだけ出す。
import { langKey } from './lang.js';

/** 宿の情報を、チャットボットの節の形にする */
export function innToSections(inn) {
  const access = new Set(['access', 'pickup']);
  return [
    { id: 'stay', heading: '宿の概要', text: `${inn.name}。${inn.about}` },
    ...inn.items.map((i) => ({ id: access.has(i.id) ? 'access' : 'stay', heading: i.label, text: i.text })),
    { id: 'contact', heading: 'お問い合わせ', text: '空室・料金・予約は、お問い合わせください（デモ用の架空の宿のため、連絡先はありません）。' },
  ];
}

export function buildSiteContext(profile) {
  return profile.sections.map((s, i) => `[${s.id}] (${i + 1}) ${s.heading}\n${s.text}`).join('\n\n');
}

const NOT_FOUND = {
  ja: 'すみません、サイトには載っていない内容です。お問い合わせください。',
  en: "Sorry, that isn't covered on this website. Please contact us.",
  zh: '抱歉，網站上沒有這方面的資訊。請與我們聯繫。',
  ko: '죄송합니다. 사이트에 없는 내용입니다. 문의해 주세요.',
  vi: 'Xin lỗi, nội dung này không có trên trang web. Vui lòng liên hệ với chúng tôi.',
  id: 'Maaf, hal itu tidak ada di situs ini. Silakan hubungi kami.',
};

/**
 * 訪問者が見ているページの名前。決めた一覧にあるページだけ返す（それ以外は空文字。入力をそのままプロンプトに入れない）
 * @param {object} profile
 * @param {unknown} path location.pathname
 */
export function pageLabel(profile, path) {
  if (!profile.pages || typeof path !== 'string') return '';
  let p = path.split(/[?#]/)[0].slice(0, 200).replace(/index\.html$/, '');
  if (!p.endsWith('/') && !/\.[a-z0-9]+$/i.test(p)) p += '/';
  return Object.hasOwn(profile.pages, p) ? profile.pages[p] : '';
}

/** カードの一覧（プロンプトに載せる説明用） */
export function cardMenu(profile) {
  return Object.entries(profile.cards ?? {}).map(([id, c]) => `${id}（${c.about}）`).join('、');
}

const MAX_CARDS = 2;
const MAX_FOLLOWUPS = 3;
// 画面に「AI」という語を出さない（決まりごと）。次の質問の候補は、言い換えずに外す
const AI_WORD = /(?<![A-Za-z])A\.?I(?![A-Za-z])|ＡＩ|人工知能/;

/** 次の質問の候補：短く、重複なく、決まりに合うものだけ */
export function cleanFollowups(list) {
  const out = [];
  for (const raw of list ?? []) {
    const q = String(raw).replace(/\s+/g, ' ').trim();
    if (!q || q.length > 40 || AI_WORD.test(q) || out.includes(q)) continue;
    out.push(q);
    if (out.length >= MAX_FOLLOWUPS) break;
  }
  return out;
}

export function finalizeSiteAnswer(profile, v) {
  const lang = langKey(v.language);
  const links = [];
  for (const id of v.link_ids) {
    const l = profile.links[id];
    if (l && !links.some((x) => x.href === l.href)) links.push({ label: l.label, href: l.href });
  }
  const cards = [];
  for (const id of v.card_ids ?? []) {
    const c = profile.cards?.[id];
    if (c && !cards.some((x) => x.id === id)) {
      const { about, ...shown } = c; // 説明文はプロンプト用。画面には送らない
      cards.push({ id, ...shown });
    }
  }
  const found = v.found && v.answer.trim() !== '';
  return {
    language: lang,
    found,
    answer: found ? v.answer : (NOT_FOUND[lang] ?? NOT_FOUND.en),
    links: links.slice(0, 3),
    cards: found ? cards.slice(0, MAX_CARDS) : [],
    consult: (v.suggest_consult || !found) ? profile.consult : null,
    followups: cleanFollowups(v.followups),
    category: v.category || 'その他',
  };
}
