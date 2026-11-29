// 画面の通し確認（見本モード）。1280x800・1024x768 で、ログイン → 頼みごと → 6つのスキル → 仕上げ、履歴、管理、
// 一般の社員の画面まで操作し、各状態の画面を撮る。スマホの幅（390）でも主な画面を見る。
// できたファイル（Excel・Word）は e2e/verify_outputs.py で確かめ、PDF・画像にする。
//   node e2e/run_e2e.mjs
import { spawn, spawnSync } from 'node:child_process';
import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const here = path.dirname(fileURLToPath(import.meta.url));
const base = path.join(here, '..');
const outDir = path.join(here, 'output');
const filesDir = path.join(outDir, 'files');
const PORT = Number(process.env.E2E_PORT || 8775);
const URL_ = `http://127.0.0.1:${PORT}/`;

rmSync(outDir, { recursive: true, force: true });
mkdirSync(filesDir, { recursive: true });
// 見本の会社を別の場所に写して使う（リポジトリの data/ は書き換えない）。見本の社員もそこに作る
const companies = path.join(outDir, 'companies');
const prep = spawnSync('python', ['-c', `import shutil,sys; sys.path.insert(0,'scripts'); from seed_demo_users import seed; from pathlib import Path
shutil.copytree('data/companies', ${JSON.stringify(companies)}, ignore=shutil.ignore_patterns('app.db')); seed(Path(${JSON.stringify(companies)}))`], { cwd: base, stdio: 'inherit' });
if (prep.status !== 0) throw new Error('could not prepare demo companies');
const server = spawn('python', ['-m', 'uvicorn', 'app.main:app', '--port', String(PORT), '--log-level', 'warning'], {
  cwd: base, env: { ...process.env, MOCK_MODE: 'true', SECRET_KEY: 'e2e-secret', COMPANIES_DIR: companies }, stdio: 'inherit',
});
process.on('exit', () => { try { server.kill(); } catch {} });

async function waitServer() {
  for (let i = 0; i < 100; i++) { try { if ((await fetch(URL_)).ok) return; } catch {} await new Promise((r) => setTimeout(r, 200)); }
  throw new Error('server did not start');
}

const failures = [];
const check = (ok, msg) => { if (ok) console.log('ok', msg); else { failures.push(msg); console.error('NG', msg); } };
const expected = [];
const MEMO = '現場スタッフ募集\n雇用形態：正社員\n給与：日給12,000円〜15,000円\n勤務時間：8:00〜17:00\n休日：日曜・祝日、月2回土曜\n勤務地：山形市内の現場\n配管工事の補助作業。未経験でも大丈夫';
const INQ = '件名：給湯器の故障について\n株式会社サンプル設備工業 御中\n昨日から給湯器のお湯が出ません。3年前に取り付けてもらったものです。\n佐藤';

async function settle(page) { await page.waitForLoadState('networkidle'); await page.waitForTimeout(400); await page.waitForLoadState('networkidle'); }
async function shot(page, dir, name) {
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true });
  await page.screenshot({ path: path.join(dir, `${name}_view.png`) });
}
/** 上のまとめの赤枠の数（「赤枠なし」は 0） */
async function red(page) {
  const t = await page.locator('#view .badge').first().innerText();
  const m = t.match(/赤枠 (\d+) か所/);
  return m ? Number(m[1]) : 0;
}
async function noHScroll(page, label) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check(over <= 0, `${label}: 横スクロールなし（${over}px）`);
}
async function type(page, sel, value) { await page.fill(sel, value); await page.press(sel, 'Tab'); await settle(page); }
async function compose(page, text) {
  await page.click('#new'); await page.waitForSelector('[data-k=compose]');
  await page.fill('[data-k=compose]', text); await page.click('.send'); await settle(page);
}
const skill = (page, name) => page.click(`#skills button:has-text("${name}")`).then(() => settle(page));

// 仕上げのボタンを押し、保存したファイルと、そのときの確認結果（サーバーの計算）を控える
async function finish(page, vp, job, label, lastCheck) {
  const respP = page.waitForResponse((r) => r.url().endsWith(`/finish-${job}`));
  const dlP = page.waitForEvent('download');
  await page.click(`button:has-text("${label}")`);
  const [resp, dl] = await Promise.all([respP, dlP]);
  const m = (resp.headers()['content-disposition'] || '').match(/filename\*=UTF-8''([^;]+)/);
  const name = m ? decodeURIComponent(m[1]) : '';
  const file = path.join(filesDir, `${vp}_${job}${path.extname(name)}`);
  await dl.saveAs(file);
  await page.waitForSelector('text=保存しました');
  check((await page.locator('text=保存しました').innerText()).includes(name), `${vp} ${job}: 保存名 ${name} が画面に出る`);
  expected.push({ job, file, name, x_total: resp.headers()['x-total'] || null, check: lastCheck });
}

function track(page) {
  const last = {};
  page.on('response', async (r) => {
    const m = r.url().match(/\/api\/skills\/[^/]+\/(check-invoices|check-notices|check-estimate|read|draft-job-post|check-job-post)$/);
    if (m && r.ok()) {
      const job = { 'check-invoices': 'invoices', 'check-notices': 'notices', 'check-estimate': 'estimate', read: 'estimate', 'draft-job-post': 'job-post', 'check-job-post': 'job-post' }[m[1]];
      try { const j = await r.json(); last[job] = j.result || j; } catch {}
    }
  });
  return last;
}
async function login(page, id, pw) {
  await page.goto(URL_);
  await page.fill('#company', 'sample-setsubi'); await page.fill('#login_id', id); await page.fill('#password', pw); await page.click('button[type=submit]');
  await page.waitForSelector('text=今日はどの業務を進めますか？'); await settle(page);
}
/** 見積の明細のうち、読み取った品名が text の行の印 */
async function lineId(page, text) {
  const k = await page.locator('tbody tr', { hasText: `読み取り：${text}` }).first().locator('select').getAttribute('data-k');
  return k.replace(/-code$/, '');
}

await waitServer();
const browser = await chromium.launch();
// 文字のフォントは外の配信元から読む。通し確認では読みに行かない（ネットにつながらない所でも同じ結果にする）
async function newCtx(opts) {
  const c = await browser.newContext(opts);
  await c.route(/fonts\.(googleapis|gstatic)\.com/, (r) => r.fulfill({ body: '', contentType: 'text/css' }));
  return c;
}
for (const vp of [{ name: '1280x800', width: 1280, height: 800 }, { name: '1024x768', width: 1024, height: 768 }]) {
  const dir = path.join(outDir, vp.name);
  mkdirSync(dir, { recursive: true });
  const ctx = await newCtx({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 1, acceptDownloads: true, locale: 'ja-JP' });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 40[13]/.test(m.text())) errors.push(m.text()); });
  const last = track(page);

  // ログイン
  await page.goto(URL_);
  await shot(page, dir, '01_login');
  await page.fill('#company', 'sample-setsubi'); await page.fill('#login_id', 'jimu'); await page.fill('#password', 'wrong'); await page.click('button[type=submit]');
  await page.waitForSelector('#err:not([hidden])');
  await shot(page, dir, '02_login_error');
  await page.fill('#password', 'setsubi-jimu'); await page.click('button[type=submit]');
  await page.waitForSelector('text=今日はどの業務を進めますか？'); await settle(page);
  await shot(page, dir, '03_home');
  await noHScroll(page, `${vp.name} home`);
  check(await page.locator('.cards .card').count() === 3, `${vp.name}: はじめの画面にスキルが3つ`);

  // 分からない頼みごと
  await compose(page, 'こんにちは');
  check((await page.locator('.home-note').innerText()).includes('まだ覚えていません'), `${vp.name}: 分からない頼みごとは案内が出る`);
  // 期間の言葉が分からない頼みごと → 勝手に決めず、選んでもらう
  await compose(page, '上半期の請求書をまとめて');
  check((await page.locator('.notice.red').first().innerText()).includes('選んでください') && await page.locator('button:has-text("まとめて受け取る")').count() === 0,
    `${vp.name}: 分からない期間は選んでもらう`);
  await shot(page, dir, '03b_period_unknown');

  // 請求書チェック（頼みごとから）
  await compose(page, '今月の請求書をぜんぶ作って');
  await page.waitForSelector('text=請求する月'); await settle(page);
  await shot(page, dir, '04_invoices_review');
  check(await red(page) > 0, `${vp.name}: 請求で赤枠が出る`);
  check(await page.locator('button:has-text("まとめて受け取る")').isDisabled(), `${vp.name}: 請求は赤枠が残る間は作れない`);
  await noHScroll(page, `${vp.name} invoices`);
  await type(page, '[data-k="ip-D020"]', '380');
  await type(page, '[data-k="iq-D024"]', '10');
  await type(page, '[data-k="ia-C005"]', '山形県上山市見本1-1');
  await page.click('[data-k="ix-D025"]'); await settle(page);
  check(await red(page) === 0, `${vp.name}: 請求の赤枠を直せる`);
  await shot(page, dir, '05_invoices_fixed');
  await finish(page, vp.name, 'invoices', 'まとめて受け取る', last.invoices);

  // 点検の案内（左のスキルから）
  await skill(page, '点検の案内');
  await page.waitForSelector('text=送る相手'); await settle(page);
  await shot(page, dir, '06_notices_review');
  check(await red(page) > 0, `${vp.name}: 案内で赤枠が出る`);
  await type(page, '[data-k="na-R004"]', '山形県山形市見本町9-9');
  await type(page, '[data-k="nd-R006"]', '2017-01-20');
  await page.click('[data-k="nx-R012"]'); await settle(page);
  await page.click('[data-k="nx-R007"]'); await settle(page);
  check(await red(page) === 0, `${vp.name}: 案内の赤枠を直せる`);
  await shot(page, dir, '07_notices_fixed');
  await finish(page, vp.name, 'notices', '案内状を受け取る', last.notices);

  // 見積書の下書き（頼みごとから → FAXの見本）
  await compose(page, 'このFAXの見積をお願い');
  await page.waitForSelector('text=注文FAX（手書き）');
  check(await page.locator('text=見積書の中身').count() === 0, `${vp.name}: 短い頼みごとは注文として読まない`);
  await page.click('button:has-text("注文FAX（手書き）")');
  await page.waitForSelector('text=見積書の中身'); await settle(page);
  await shot(page, dir, '08_estimate_review');
  check(await red(page) > 0, `${vp.name}: 見積で赤枠が出る`);
  const vvf = await lineId(page, 'VVF 1.6-3C');
  await page.click(`[data-k="${vvf}-c"]`); await settle(page);
  await page.locator('.fields > div', { has: page.locator('[data-k="h-contact_person"]') }).locator('button:has-text("確認した")').click(); await settle(page);
  const outlet = await lineId(page, 'コンセント');
  await page.selectOption(`[data-k="${outlet}-code"]`, '__manual'); await settle(page);
  await type(page, `[data-k="${outlet}-mp"]`, '380');
  check(await red(page) === 0, `${vp.name}: 見積の赤枠を直せる`);
  await shot(page, dir, '09_estimate_fixed');
  await finish(page, vp.name, 'estimate', 'Excelで受け取る', last.estimate);
  await noHScroll(page, `${vp.name} estimate`);

  // 社内規程を検索（頼みごとから）
  await compose(page, '見積書の有効期限は何日ですか');
  await page.waitForSelector('.qa-item .cite'); await settle(page);
  check((await page.locator('.qa-item').first().innerText()).includes('見積の決まり'), `${vp.name}: 答えに出典（見積の決まり）が付く`);
  await page.click('.qa-item summary'); await page.waitForSelector('.cite pre');
  await shot(page, dir, '10_question');
  await page.fill('[data-k=qa-text]', '会社の創業は何年ですか'); await page.click('button:has-text("聞く")'); await settle(page);
  check((await page.locator('.qa-item').first().innerText()).includes('見当たりません'), `${vp.name}: 資料に無いことは「見当たりません」`);
  await noHScroll(page, `${vp.name} question`);

  // 求人原稿の作成（メモを貼る → 振り分け → 下書き → 年齢の言い方は赤枠 → 直して Word）
  await compose(page, MEMO);
  await page.waitForSelector('text=求人原稿'); await settle(page);
  check(await red(page) === 0, `${vp.name}: 求人：メモどおりなら赤枠なし`);
  await type(page, '[data-k="d-appeal"]', '若い人が多い職場です。賞与あり。');
  const jr = await page.locator('.draft-field', { has: page.locator('[data-k="d-appeal"]') }).innerText();
  check(await red(page) > 0 && jr.includes('若い') && jr.includes('賞与'), `${vp.name}: 求人：年齢の言い方・書かれていない待遇は赤枠`);
  await shot(page, dir, '11_job_post_red');
  await type(page, '[data-k="d-appeal"]', '未経験から始めた先輩が多い職場です。');
  check(await red(page) === 0, `${vp.name}: 求人：言い換えると赤枠が消える`);
  await finish(page, vp.name, 'job-post', 'Wordで受け取る', last['job-post']);

  // 問い合わせ返信（メールを貼る → 振り分け → 下書き → 送る文）
  await compose(page, INQ);
  await page.waitForSelector('text=返信の下書き'); await settle(page);
  check(await red(page) === 0, `${vp.name}: 返信：赤枠なし`);
  await type(page, '[data-k="d-body"]', '佐藤様\n修理は無料で、5日以内に直します。');
  const rr = await page.locator('.draft-field', { has: page.locator('[data-k="d-body"]') }).innerText();
  check(rr.includes('無料') && rr.includes('5'), `${vp.name}: 返信：無い約束・数字は赤枠`);
  await shot(page, dir, '12_reply_red');
  await type(page, '[data-k="d-body"]', '佐藤様\nお問い合わせいただき、ありがとうございます。担当者より改めてご連絡いたします。');
  await page.click('button:has-text("送る文にする")'); await page.waitForSelector('.final');
  check((await page.locator('.final').innerText()).includes('TEL 023-000-0000'), `${vp.name}: 返信：署名が付く`);
  await shot(page, dir, '13_reply_final');
  // こちらから送るお詫び（問い合わせ無し・伝えたいことだけ）
  await compose(page, '納期変更のお詫び文を書いて');
  await page.waitForSelector('[data-k=rp-memo]');
  check((await page.inputValue('[data-k=rp-memo]')).includes('お詫び') && await page.locator('text=返信の下書き').count() === 0, `${vp.name}: 短い頼みごとは「伝えたいこと」に入り、すぐには書かない`);
  await page.fill('[data-k=rp-memo]', '新しい納期は12月15日です。お詫びを入れる'); await page.click('button:has-text("返信を下書き")'); await settle(page);
  check(await red(page) === 0 && (await page.inputValue('[data-k="d-body"]')).includes('12月15日'), `${vp.name}: 指示の数字は使える`);

  // 最近の履歴から開き直す
  const hist = await page.locator('#history button').allInnerTexts();
  check(hist.length >= 5 && hist.some((t) => t.includes('求人：現場スタッフ')), `${vp.name}: 履歴に残る（${hist.length}件）`);
  await page.click('#history button:has-text("求人：現場スタッフ")'); await settle(page);
  check((await page.inputValue('[data-k="d-appeal"]')).includes('未経験'), `${vp.name}: 履歴から開くと続きから`);
  await shot(page, dir, '14_history');

  // 管理
  await page.click('#meBox button:has-text("管理")'); await page.waitForSelector('text=記録（新しい順）'); await settle(page);
  check((await page.locator('section:has-text("記録（新しい順）")').innerText()).includes('質問'), `${vp.name}: 記録に質問が残る`);
  await page.fill('[data-k=adm-name]', '見本 次郎'); await page.fill('[data-k=adm-login]', `jiro${vp.width}`); await page.click('button:has-text("社員を足す")');
  await page.waitForSelector('.pwbox code'); await settle(page);
  check((await page.locator('.pwbox').innerText()).includes('仮のパスワード'), `${vp.name}: 社員を足すと仮のパスワードが出る`);
  await shot(page, dir, '15_admin');
  await noHScroll(page, `${vp.name} admin`);
  await page.click('button:has-text("控えました")');
  check(await page.locator('.pwbox').count() === 0, `${vp.name}: 「控えました」で仮のパスワードが消える`);
  check(errors.length === 0, `${vp.name}: 画面のエラーなし ${errors.join(' / ')}`);
  errors.length = 0;
  // 短いパスワードは断られる（このときの 400 だけは、わざと起こしたもの）
  await page.click('#meBox button:has-text("パスワード")');
  await page.fill('#pwCur', 'setsubi-jimu'); await page.fill('#pwNew', 'abcdefgh'); await page.evaluate(() => { document.getElementById('pwNew').value = 'abc'; document.getElementById('pwNew').removeAttribute('minlength'); });
  await page.click('#pwForm button[type=submit]'); await page.waitForTimeout(500);
  check((await page.locator('#pwErr').innerText()).includes('8文字'), `${vp.name}: 短いパスワードは断られる`);
  await shot(page, dir, '16_password');
  await page.click('#pwCancel');
  check(errors.filter((e) => !/status of 400/.test(e)).length === 0, `${vp.name}: 画面のエラーなし ${errors.join(' / ')}`);
  await ctx.close();

  // 一般の社員：使えるスキルだけが出る。管理は出ない
  const ctx2 = await newCtx({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 1, locale: 'ja-JP' });
  const p2 = await ctx2.newPage();
  await login(p2, 'eigyo', 'setsubi-eigyo');
  check(await p2.locator('#skills button:has-text("請求書チェック")').count() === 0 && await p2.locator('#meBox button:has-text("管理")').count() === 0,
    `${vp.name}: 一般の社員には請求書チェックと管理が出ない`);
  check(await p2.locator('#history button').count() === 0, `${vp.name}: 他の社員の履歴は見えない`);
  await shot(p2, dir, '17_staff_home');
  await ctx2.close();
}

// スマホの幅
{
  const dir = path.join(outDir, '390x844');
  mkdirSync(dir, { recursive: true });
  const ctx = await newCtx({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, locale: 'ja-JP' });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  await login(page, 'jimu', 'setsubi-jimu');
  await shot(page, dir, '01_home');
  await noHScroll(page, '390 home');
  await page.click('#menuBtn'); await page.waitForTimeout(300);
  await shot(page, dir, '02_menu');
  await page.click('#skills button:has-text("見積書の下書き")'); await settle(page);
  await page.click('button:has-text("注文メール（建設）")'); await page.waitForSelector('text=見積書の中身'); await settle(page);
  await shot(page, dir, '03_estimate');
  await noHScroll(page, '390 estimate');
  check(errors.length === 0, `390: 画面のエラーなし ${errors.join(' / ')}`);
  await ctx.close();
}
await browser.close();
server.kill();

for (const e of expected) if (e.x_total) check(e.x_total === (e.check.grand_total ?? e.check.total), `${e.name}: 出力の合計 ${e.x_total} = 画面の合計`);
writeFileSync(path.join(filesDir, 'expected.json'), JSON.stringify(expected, null, 2));
const v = spawnSync('python', [path.join(here, 'verify_outputs.py'), path.join(filesDir, 'expected.json')], { cwd: base, stdio: 'inherit' });
check(v.status === 0, 'できたファイル：数式エラーなし・合計一致・A4に収まる');
writeFileSync(path.join(outDir, 'summary.json'), JSON.stringify({ failures }, null, 2));
if (failures.length) { console.error(`\nE2E 失敗 ${failures.length} 件`); process.exit(1); }
console.log('\nE2E すべて合格');
