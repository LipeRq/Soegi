// 画面の通し確認（見本モード）。1280x800 と 1024x768 で、ログイン → 3つの仕事 → 仕上げ、社内の質問、
// 管理者のページ、一般の社員の画面まで操作し、各状態の画面を撮る。できたファイル（Excel・Word）は e2e/verify_outputs.py で確かめ、PDF・画像にする。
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

async function settle(page) { await page.waitForLoadState('networkidle'); await page.waitForTimeout(500); await page.waitForLoadState('networkidle'); }
async function shot(page, dir, name) {
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true });
  await page.screenshot({ path: path.join(dir, `${name}_view.png`) });
}
async function redCount(page, sel) {
  const t = await page.locator(sel).innerText();
  const m = t.match(/赤い枠が (\d+) か所/);
  return m ? Number(m[1]) : 0;
}
async function noHScroll(page, label) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check(over <= 0, `${label}: 横スクロールなし（${over}px）`);
}

// 仕上げボタンを押し、保存したファイルと、そのときの確認結果（サーバーの計算）を控える
async function finish(page, vp, job, lastCheck) {
  const respP = page.waitForResponse((r) => r.url().endsWith(`/finish-${job}`));
  const dlP = page.waitForEvent('download');
  await page.click('#finishBtn');
  const [resp, dl] = await Promise.all([respP, dlP]);
  const m = (resp.headers()['content-disposition'] || '').match(/filename\*=UTF-8''([^;]+)/);
  const name = m ? decodeURIComponent(m[1]) : '';
  const file = path.join(filesDir, `${vp}_${job}${path.extname(name)}`);
  await dl.saveAs(file);
  await page.waitForSelector('#finishDone:not([hidden])');
  check((await page.locator('#finishDone').innerText()).includes(name), `${vp} ${job}: 保存名 ${name} が画面に出る`);
  check(await page.locator('#finishBtn').isVisible() && (await page.locator('#finishBtn').innerText()).includes('もう一度'), `${vp} ${job}: 保存後もボタンが見える`);
  expected.push({ job, file, name, x_total: resp.headers()['x-total'] || null, check: lastCheck });
}

function track(page) {
  const last = {};
  page.on('response', async (r) => {
    const m = r.url().match(/\/api\/skills\/[^/]+\/(check-invoices|check-notices|check-estimate|read)$/);
    if (m && r.ok()) {
      const job = { 'check-invoices': 'invoices', 'check-notices': 'notices', 'check-estimate': 'estimate', read: 'estimate' }[m[1]];
      try { const j = await r.json(); last[job] = j.result || j; } catch {}
    }
  });
  return last;
}

await waitServer();
const browser = await chromium.launch();
for (const vp of [{ name: '1280x800', width: 1280, height: 800 }, { name: '1024x768', width: 1024, height: 768 }]) {
  const dir = path.join(outDir, vp.name);
  mkdirSync(dir, { recursive: true });
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 1, acceptDownloads: true, locale: 'ja-JP' });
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
  await page.waitForSelector('#home:not([hidden])'); await settle(page);
  await shot(page, dir, '03_home');
  await noHScroll(page, `${vp.name} home`);

  // 分からない頼みごと
  await page.fill('#ask', 'こんにちは'); await page.click('#askForm button[type=submit]');
  await page.waitForSelector('#askMsg:not([hidden])');
  check((await page.locator('#askMsg').innerText()).includes('分かりませんでした'), `${vp.name}: 分からない頼みごとは案内が出る`);

  // 期間の言葉が分からない頼みごと → 勝手に決めず、選んでもらう
  await page.fill('#ask', '上半期の請求書をまとめて'); await page.click('#askForm button[type=submit]');
  await page.waitForSelector('#jobErr:not([hidden])'); await settle(page);
  check((await page.locator('#jobErr').innerText()).includes('選んでください') && await page.locator('#finishBtn').isDisabled(), `${vp.name}: 分からない期間は選んでもらう`);
  await shot(page, dir, '03b_period_unknown');
  await page.click('#back');

  // ② 請求書（頼みごとから）
  await page.fill('#ask', '今月の請求書をぜんぶ作って'); await page.click('#askForm button[type=submit]');
  await page.waitForSelector('#invBody tr'); await settle(page);
  await shot(page, dir, '04_invoices_review');
  check(await redCount(page, '#invBanner') > 0, `${vp.name}: 請求で赤枠が出る`);
  check(await page.locator('#finishBtn').isDisabled(), `${vp.name}: 請求は赤枠が残る間は作れない`);
  await noHScroll(page, `${vp.name} invoices`);
  await page.fill('[data-fix="D020"][data-k="unit_price"]', '380');
  await page.fill('[data-fix="D024"][data-k="quantity"]', '10');
  await page.fill('[data-addr="C005"]', '山形県上山市見本1-1');
  await settle(page);
  await page.check('[data-exclude="D025"]');
  await settle(page);
  check(await redCount(page, '#invBanner') === 0, `${vp.name}: 請求の赤枠を直せる`);
  await shot(page, dir, '05_invoices_fixed');
  await finish(page, vp.name, 'invoices', last.invoices);

  // ③ 案内（ボタンから）
  await page.click('#back'); await page.click('[data-skill="notices"]');
  await page.waitForSelector('#ntBody tr'); await settle(page);
  await shot(page, dir, '06_notices_review');
  check(await redCount(page, '#ntBanner') > 0, `${vp.name}: 案内で赤枠が出る`);
  await page.fill('[data-addr="K004"]', '山形県山形市見本町9-9');
  await page.fill('[data-date="R006"]', '2017/1/20');
  await settle(page);
  await page.check('[data-exclude="R012"]'); await settle(page);
  await page.check('[data-exclude="R007"]'); await settle(page);
  check(await redCount(page, '#ntBanner') === 0, `${vp.name}: 案内の赤枠を直せる`);
  await shot(page, dir, '07_notices_fixed');
  await finish(page, vp.name, 'notices', last.notices);

  // ① 見積書（頼みごとから → FAXの見本）
  await page.click('#back');
  await page.fill('#ask', 'このFAXの見積をお願い'); await page.click('#askForm button[type=submit]');
  await page.waitForSelector('#p-estimate:not([hidden])');
  await page.click('[data-sample="fax_01_handwritten.png"]');
  await page.waitForSelector('#estBody:not([hidden])'); await settle(page);
  await shot(page, dir, '08_estimate_review');
  check(await redCount(page, '#estBanner') > 0, `${vp.name}: 見積で赤枠が出る`);
  const row = (t) => page.locator('#lineBody tr.row').filter({ has: page.locator('td:nth-child(2)', { hasText: t }) });
  await row('VVF 1.6-3C').locator('[data-act="confirm"]').click();
  await page.click('[data-hconfirm="contact_person"]');
  await row('コンセント').locator('[data-k="item"]').selectOption('__manual__'); await settle(page);
  await row('コンセント').locator('[data-k="manual_unit_price"]').fill('380'); await settle(page);
  check(await redCount(page, '#estBanner') === 0, `${vp.name}: 見積の赤枠を直せる`);
  await shot(page, dir, '09_estimate_fixed');
  await finish(page, vp.name, 'estimate', last.estimate);
  await noHScroll(page, `${vp.name} estimate`);

  // ④ 社内の質問（頼みごとから）
  await page.click('#back');
  await page.fill('#ask', '見積書の有効期限は何日ですか'); await page.click('#askForm button[type=submit]');
  await page.waitForSelector('#qaAnswer:not([hidden])'); await settle(page);
  check((await page.locator('#qaAnswer').innerText()).includes('見積の決まり'), `${vp.name}: 質問の答えに出典（見積の決まり）が付く`);
  await page.click('#qaAnswer [data-src="0"]'); await page.waitForSelector('#qaAnswer .src:not([hidden])');
  await shot(page, dir, '10_question');
  await page.fill('#qaInput', '会社の創業は何年ですか'); await page.click('#qaForm button[type=submit]'); await settle(page);
  check((await page.locator('#qaAnswer').innerText()).includes('見当たりません'), `${vp.name}: 資料に無いことは「見当たりません」`);
  await shot(page, dir, '11_question_not_found');
  await noHScroll(page, `${vp.name} question`);

  // 管理者のページ
  await page.click('#back'); await page.click('#adminLink');
  await page.waitForSelector('#admUsers tr'); await settle(page);
  check((await page.locator('#admLog').innerText()).includes('質問'), `${vp.name}: 記録に質問が残る`);
  await page.fill('#admName', '見本 次郎'); await page.fill('#admLogin', `jiro${vp.width}`); await page.click('#admAdd button[type=submit]');
  await page.waitForSelector('#admPw:not([hidden])'); await settle(page);
  check((await page.locator('#admPw').innerText()).includes('仮のパスワード'), `${vp.name}: 社員を足すと仮のパスワードが出る`);
  await shot(page, dir, '12_admin');
  await noHScroll(page, `${vp.name} admin`);
  await page.click('#admPwOk');
  check(await page.locator('#admPw').isHidden(), `${vp.name}: 「控えました」で仮のパスワードが消える`);
  // ここまでに画面のエラーが無いこと（この後はわざと 400 を起こすので、先に確かめる）
  check(errors.length === 0, `${vp.name}: 画面のエラーなし ${errors.join(' / ')}`);
  errors.length = 0;
  await page.click('#pwLink'); await page.waitForSelector('#p-password:not([hidden])');
  await page.fill('#pwCur', 'setsubi-jimu'); await page.fill('#pwNew', 'abc'); await page.fill('#pwNew2', 'abc'); await page.click('#p-password button[type=submit]');
  await page.waitForSelector('#jobErr:not([hidden])');
  check((await page.locator('#jobErr').innerText()).includes('8文字'), `${vp.name}: 短いパスワードは断られる`);
  await shot(page, dir, '12b_password');
  // 短いパスワードを断ったときの 400 だけは、わざと起こしたもの
  const expected400 = errors.filter((e) => /status of 400/.test(e)).length;
  check(expected400 <= 1, `${vp.name}: 400 はパスワードを断った1回だけ（${expected400}）`);
  errors.splice(0, errors.length, ...errors.filter((e) => !/status of 400/.test(e)));

  check(errors.length === 0, `${vp.name}: 画面のエラーなし ${errors.join(' / ')}`);
  await ctx.close();

  // 一般の社員：使えるスキルだけが出る。管理のボタンは出ない
  const ctx2 = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 1, locale: 'ja-JP' });
  const p2 = await ctx2.newPage();
  await p2.goto(URL_);
  await p2.fill('#company', 'sample-setsubi'); await p2.fill('#login_id', 'eigyo'); await p2.fill('#password', 'setsubi-eigyo'); await p2.click('button[type=submit]');
  await p2.waitForSelector('#skillButtons [data-skill]'); await settle(p2);
  check(await p2.locator('[data-skill="invoices"]').count() === 0 && await p2.locator('#adminLink').isHidden(), `${vp.name}: 一般の社員には請求と管理が出ない`);
  await shot(p2, dir, '13_staff_home');
  await ctx2.close();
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
