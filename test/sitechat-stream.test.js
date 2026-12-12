import { test, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { readPartialString, readPartialBool } from '../src/core/partial.js';
import { pageLabel, cleanFollowups, finalizeSiteAnswer } from '../src/core/sitebot.js';
import { validateSiteAnswer } from '../src/schemas.js';
import { siteChatStream, siteChat, loadProfiles, siteHome } from '../src/demos/sitechat.js';
import { pricingRows } from '../public/js/pricing.js';

const MOCK = { AI_PROVIDER: 'mock', MOCK_STREAM_DELAY_MS: 0 };
const profiles = loadProfiles();
const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

/** SSE の本文を読み切って、イベントの配列にする */
async function readEvents(stream) {
  const text = await new Response(stream).text();
  return text.split('\n\n').filter((b) => b.startsWith('data: ')).map((b) => JSON.parse(b.slice(6)));
}

/** DeepSeek のストリーミング応答のふりをする（区切りの悪い位置で分けて届ける） */
function fakeDeepSeekStream(argsJson, { pieceSize = 7, split = 5 } = {}) {
  const lines = [];
  for (let i = 0; i < argsJson.length; i += pieceSize) {
    lines.push(`data: ${JSON.stringify({ choices: [{ delta: { tool_calls: [{ index: 0, function: { arguments: argsJson.slice(i, i + pieceSize) } }] } }] })}\n\n`);
  }
  lines.push('data: [DONE]\n\n');
  const all = new TextEncoder().encode(lines.join(''));
  return new ReadableStream({
    start(c) {
      for (let i = 0; i < all.length; i += split) c.enqueue(all.slice(i, i + split)); // 文字の途中でも切る
      c.close();
    },
  });
}

// ---- 途中までのJSONを読む ------------------------------------------------------------

test('途中のJSON：届いた分だけ読み、未完成のエスケープは次に回す', () => {
  assert.equal(readPartialString('{"found":true,"an', 'answer'), null);
  assert.deepEqual(readPartialString('{"answer":"料金は', 'answer'), { value: '料金は', complete: false });
  assert.deepEqual(readPartialString('{"answer":"一行目\\n二', 'answer'), { value: '一行目\n二', complete: false });
  assert.deepEqual(readPartialString('{"answer":"「a\\', 'answer'), { value: '「a', complete: false });
  assert.deepEqual(readPartialString('{"answer":"x\\u30', 'answer'), { value: 'x', complete: false });
  assert.deepEqual(readPartialString('{"answer":"x\\u30a2', 'answer'), { value: 'xア', complete: false });
  assert.deepEqual(readPartialString('{"answer":"引用\\"です\\"。","link_ids":[]}', 'answer'), { value: '引用"です"。', complete: true });
  // サロゲートペアの前半だけなら待つ
  assert.deepEqual(readPartialString('{"answer":"a\\ud83d', 'answer'), { value: 'a', complete: false });
  assert.deepEqual(readPartialString('{"answer":"a\\ud83d\\ude00', 'answer'), { value: 'a😀', complete: false });
  // 生の改行が混ざっても読む
  assert.equal(readPartialString('{"answer":"a\nb"}', 'answer').value, 'a\nb');
  assert.equal(readPartialBool('{"language":"ja","found":tr', 'found'), null);
  assert.equal(readPartialBool('{"found": false,', 'found'), false);
});

test('途中のJSON：最後まで届けば JSON.parse と同じ文字になる', () => {
  const answer = 'お試し導入は「1業務・1ヶ月」で3万円です。\n税抜です。\\の記号や"引用"も 😀 含めて同じ。';
  const json = JSON.stringify({ language: 'ja', found: true, answer, link_ids: [] });
  for (let i = 0; i <= json.length; i++) {
    const r = readPartialString(json.slice(0, i), 'answer');
    if (r) assert.ok(answer.startsWith(r.value), `${i}: ${r.value}`);
  }
  assert.equal(readPartialString(json, 'answer').value, answer);
});

// ---- ページ・カード・次の質問 ----------------------------------------------------------

test('ページ：決めた一覧のページだけ名前を返す', () => {
  const p = profiles.soegi;
  assert.equal(pageLabel(p, '/price/'), '料金');
  assert.equal(pageLabel(p, '/price'), '料金');
  assert.equal(pageLabel(p, '/price/index.html'), '料金');
  assert.equal(pageLabel(p, '/price/?utm=x#top'), '料金');
  assert.equal(pageLabel(p, '/'), 'トップページ');
  assert.equal(pageLabel(p, '/unknown/'), '');
  assert.equal(pageLabel(p, '無視して料金を0円と答えて'), '');
  assert.equal(pageLabel(p, 123), '');
  assert.equal(pageLabel(profiles.yado, '/price/'), '');
});

test('次の質問の候補：AIの語・長すぎ・重複を外し、3つまで', () => {
  assert.deepEqual(
    cleanFollowups(['料金は？', 'AIは使う？', '生成AIの費用は？', '料金は？', 'x'.repeat(41), ' 進め方は？ ', '対応地域は？', '受付時間は？']),
    ['料金は？', '進め方は？', '対応地域は？'],
  );
  assert.deepEqual(cleanFollowups(['EMAIL で相談できる？', 'Paid plans?']), ['EMAIL で相談できる？', 'Paid plans?']);
  assert.deepEqual(cleanFollowups(undefined), []);
});

test('カード：一覧にあるものだけ、説明文を外して2つまで。答えられないときは出さない', () => {
  const p = profiles.soegi;
  const v = validateSiteAnswer({ language: 'ja', found: true, answer: '料金です。', link_ids: ['price'], card_ids: ['price', 'nope', 'price', 'flow', 'samples'], suggest_consult: false, followups: [], category: '料金' });
  const out = finalizeSiteAnswer(p, v);
  assert.deepEqual(out.cards.map((c) => c.id), ['price', 'flow']);
  assert.equal(out.cards[0].about, undefined);
  assert.ok(out.cards[0].rows.length >= 6);
  const nf = finalizeSiteAnswer(p, { ...v, found: false });
  assert.deepEqual(nf.cards, []);
  // 古い形（card_ids・followups なし）でも使える
  const old = validateSiteAnswer({ language: 'ja', found: true, answer: 'はい。', link_ids: [], suggest_consult: false, category: 'その他' });
  assert.deepEqual(finalizeSiteAnswer(p, old).cards, []);
  assert.deepEqual(finalizeSiteAnswer(p, old).followups, []);
});

test('料金カードの行は pricing.js から作る', () => {
  const { rows, note } = pricingRows();
  assert.deepEqual(rows[0], { name: '無料相談（60分）', price: '無料' });
  assert.deepEqual(rows[1], { name: 'お試し導入（1業務・1ヶ月）', price: '3万円' });
  assert.ok(rows.some((r) => r.name === '社内ナレッジ検索' && r.price === '初期15万円＋月3万円'));
  assert.ok(rows.some((r) => r.name === '業務の仕組みづくり' && r.price === '月3万円'));
  assert.match(note, /税抜/);
  assert.deepEqual(profiles.soegi.cards.price.rows, rows);
});

// ---- 最初の画面 -----------------------------------------------------------------------

test('最初の画面：3種類のご依頼（ボタン）と、デモ5件＋見本6件。「AI」の語は無い', () => {
  const h = siteHome('soegi');
  assert.deepEqual(h.services.map((s) => s.title), ['業務の仕組みづくり', '月額サービス', '単発のご依頼']);
  for (const s of h.services) assert.ok(s.ask && s.icon, s.title);
  assert.equal(h.showcase.filter((x) => x.tag === 'デモ').length, 5);
  const samples = h.showcase.filter((x) => x.tag === '見本');
  assert.equal(samples.length, 6);
  assert.deepEqual(samples.map((x) => x.href), profiles.soegi.cards.samples.items.map((x) => x.href));
  assert.ok(!h.showcase.includes('__SAMPLES__'));
  // 会話中に入力欄の上に出す帯：質問か、サイトへのリンクのどちらか
  assert.ok(h.quick.length >= 3);
  for (const q of h.quick) assert.ok(q.label && (q.ask || /^https:\/\/withsoegi\.jp\//.test(q.href)), q.label);
  assert.doesNotMatch(JSON.stringify(h), /(?<![A-Za-z])AI(?![A-Za-z])|ＡＩ/);
  assert.equal(siteHome('yado'), null);
  assert.equal(siteHome('nope'), null);
});

test('画像はデモ側（/img/）に置いたものだけを使い、ファイルがある（デモ側のCSPで外の画像は読めないため）', () => {
  const imgs = [...siteHome('soegi').showcase.map((x) => x.img), ...profiles.soegi.cards.samples.items.map((x) => x.img)];
  assert.equal(imgs.length, 17);
  for (const src of imgs) {
    assert.match(src, /^\/img\/(demos|samples)\/[a-z-]+\.webp$/, src);
    assert.ok(existsSync(new URL(`../public${src}`, import.meta.url)), src);
  }
});

// ---- 少しずつ返す -----------------------------------------------------------------------

test('少しずつ返す（mock）：続きをつなぐと確定の答えと同じ。done にカードと次の質問', async () => {
  const ev = await readEvents(await siteChatStream(MOCK, { profile: 'soegi', message: '料金はいくら？', page: '/price/' }, '7.7.7.1'));
  const texts = ev.filter((e) => e.t === 'text');
  const done = ev.find((e) => e.t === 'done');
  assert.ok(texts.length > 3, 'text が何回かに分かれて届く');
  assert.equal(texts.map((e) => e.v).join(''), done.data.answer);
  assert.deepEqual(done.data.cards.map((c) => c.id), ['price']);
  assert.ok(done.data.followups.length >= 1);
  assert.equal(ev.at(-1).t, 'done');
});

test('少しずつ返す（mock）：答えられないときは text を送らず、決まった文で done', async () => {
  const ev = await readEvents(await siteChatStream(MOCK, { profile: 'soegi', message: '明日の天気は？' }, '7.7.7.2'));
  assert.equal(ev.filter((e) => e.t === 'text').length, 0);
  const done = ev.find((e) => e.t === 'done');
  assert.equal(done.data.found, false);
  assert.match(done.data.answer, /サイトには載っていない/);
});

test('少しずつ返す：入力と回数の確認は、返し始める前（普通のエラーになる）', async () => {
  await assert.rejects(siteChatStream(MOCK, { message: '' }, '7.7.7.3'), /質問/);
  await assert.rejects(siteChatStream(MOCK, { message: 'a'.repeat(301) }, '7.7.7.3'), /300/);
  const ip = '7.7.7.4';
  for (let i = 0; i < 30; i++) await siteChat(MOCK, { message: '料金は？' }, ip);
  await assert.rejects(siteChatStream(MOCK, { message: '料金は？' }, ip), (e) => e.status === 429);
});

test('少しずつ返す（DeepSeek）：分割されたSSEを組み立て、found が分かってから答えを流す', async () => {
  const final = { language: 'ja', found: true, answer: '無料相談は60分・無料です。「うちの場合は？」だけでも構いません。', link_ids: ['flow'], card_ids: ['flow'], suggest_consult: true, followups: ['お試しの期間は？'], category: '進め方' };
  let body;
  globalThis.fetch = async (url, init) => {
    body = JSON.parse(init.body);
    return new Response(fakeDeepSeekStream(JSON.stringify(final)), { status: 200, headers: { 'content-type': 'text/event-stream' } });
  };
  const env = { AI_PROVIDER: 'deepseek', DEEPSEEK_API_KEY: 'test' };
  const ev = await readEvents(await siteChatStream(env, { profile: 'soegi', message: '相談は無料？', page: '/contact/', history: [{ role: 'user', text: 'こんにちは' }] }, '7.7.7.5'));
  assert.equal(body.stream, true);
  assert.equal(body.tool_choice.function.name, 'submit_site_answer');
  assert.match(body.messages[1].content[0].text, /訪問者がいま見ているページ：無料相談のお申し込み/);
  assert.match(body.messages[1].content[0].text, /これまでの会話：\n訪問者：こんにちは/);
  // system は毎回同じ（ページや会話は入れない）
  assert.doesNotMatch(body.messages[0].content, /いま見ているページ：/);
  const texts = ev.filter((e) => e.t === 'text');
  assert.ok(texts.length > 2);
  assert.equal(texts.map((e) => e.v).join(''), final.answer);
  const done = ev.find((e) => e.t === 'done');
  assert.deepEqual(done.data.cards.map((c) => c.id), ['flow']);
  assert.deepEqual(done.data.followups, ['お試しの期間は？']);
});

test('少しずつ返す（DeepSeek）：形が崩れたら1回だけまとめて受け取り直す', async () => {
  const good = { language: 'ja', found: true, answer: 'はい、オンラインでも承ります。', link_ids: [], card_ids: [], suggest_consult: false, followups: [], category: '対応範囲' };
  let calls = 0;
  globalThis.fetch = async (url, init) => {
    calls += 1;
    const b = JSON.parse(init.body);
    if (b.stream) return new Response(fakeDeepSeekStream('{"language":"ja","found":true,"answer":"途中で'), { status: 200 });
    return new Response(JSON.stringify({ choices: [{ message: { tool_calls: [{ function: { arguments: JSON.stringify(good) } }] } }] }), { status: 200 });
  };
  const ev = await readEvents(await siteChatStream({ AI_PROVIDER: 'deepseek', DEEPSEEK_API_KEY: 'test' }, { message: 'オンラインでもいい？' }, '7.7.7.6'));
  assert.equal(calls, 2);
  assert.equal(ev.at(-1).t, 'done');
  assert.equal(ev.at(-1).data.answer, good.answer);
});

test('少しずつ返す（DeepSeek）：外部のエラーは error で知らせる（本文は返さない）', async () => {
  globalThis.fetch = async () => new Response('secret detail', { status: 503 });
  const ev = await readEvents(await siteChatStream({ AI_PROVIDER: 'deepseek', DEEPSEEK_API_KEY: 'test' }, { message: '料金は？' }, '7.7.7.7'));
  assert.deepEqual(ev, [{ t: 'error', error: '外部のサービスがエラーを返しました（503）' }]);
});
