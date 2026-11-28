// 画面の通し確認（見本モードで動かす）。1280x800 と 1024x768 の2つの大きさで、
// 各状態の画面を撮り、保存した Excel を e2e/verify_excel.py で確かめる（PDF・画像にする）。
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
const excelDir = path.join(outDir, 'excel');
const PORT = Number(process.env.E2E_PORT || 8765);
const URL_ = `http://127.0.0.1:${PORT}/`;

rmSync(outDir, { recursive: true, force: true });
mkdirSync(excelDir, { recursive: true });

const server = spawn('python', ['-m', 'uvicorn', 'app.main:app', '--port', String(PORT), '--log-level', 'warning'], {
  cwd: base, env: { ...process.env, MOCK_MODE: 'true', OWN_COMPANY_NAMES: '株式会社サンプル設備工業' }, stdio: 'inherit',
});
const stop = () => { try { server.kill(); } catch {} };
process.on('exit', stop);

async function waitServer() {
  for (let i = 0; i < 100; i++) {
    try { const r = await fetch(URL_ + 'api/config'); if (r.ok) return; } catch {}
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error('server did not start');
}

const failures = [];
function check(cond, msg) { if (!cond) { failures.push(msg); console.error('NG', msg); } else console.log('ok', msg); }

const VIEWPORTS = [{ name: '1280x800', width: 1280, height: 800 }, { name: '1024x768', width: 1024, height: 768 }];
const expected = [];

async function settle(page) {
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(450); // 計算の待ち（250ms）より長く
  await page.waitForLoadState('networkidle');
}

async function shot(page, dir, name) {
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true });
  await page.screenshot({ path: path.join(dir, `${name}_view.png`) });
}

async function noHScroll(page, label) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check(over <= 0, `${label}: 横スクロールなし（はみ出し ${over}px）`);
}

function rowByText(page, text) {
  // 「注文の書き方」の列で探す（品目の選択肢の文字には当てない）
  return page.locator('#lineBody tr.row').filter({ has: page.locator('td:nth-child(2)', { hasText: text }) });
}

async function bannerCount(page) {
  const t = await page.locator('#banner').innerText();
  const m = t.match(/赤い枠が (\d+) か所/);
  return m ? Number(m[1]) : 0;
}

async function exportAndSave(page, file) {
  const respP = page.waitForResponse((r) => r.url().endsWith('/api/export'));
  const dlP = page.waitForEvent('download');
  await page.click('#exportBtn');
  const [resp, dl] = await Promise.all([respP, dlP]);
  const target = path.join(excelDir, file);
  await dl.saveAs(target);
  // 画面に出ている計算結果（サーバーが Decimal で計算したもの）と照らし合わせるため控える
  const result = await page.evaluate(() => state.result);
  // 保存名はサーバーの Content-Disposition（filename*）で決まる。headless の Chromium は日本語の
  // download 属性を "download" に置き換えるので、ヘッダーと画面の表示で確かめる。
  const cd = resp.headers()['content-disposition'] || '';
  const m = cd.match(/filename\*=UTF-8''([^;]+)/);
  const headerName = m ? decodeURIComponent(m[1]) : '';
  await page.waitForSelector('#exportDone:not([hidden])');
  const shown = await page.locator('#exportDone').innerText();
  check(headerName && shown.includes(headerName), `保存名が画面に出る：${headerName}`);
  expected.push({ file: target, subtotal: result.subtotal, tax: result.tax, total: result.total, amounts: result.lines.map((l) => l.amount), x_total: resp.headers()['x-total'], name: headerName });
  return headerName;
}

await waitServer();
const browser = await chromium.launch();

for (const vp of VIEWPORTS) {
  const dir = path.join(outDir, vp.name);
  mkdirSync(dir, { recursive: true });
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 1, acceptDownloads: true, locale: 'ja-JP' });
  const page = await ctx.newPage();
  const consoleErrors = [];
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', (e) => consoleErrors.push(String(e)));

  // 1) はじめの画面
  await page.goto(URL_);
  await settle(page);
  await shot(page, dir, '01_start');
  check(await page.locator('#exportBtn').isDisabled(), `${vp.name}: はじめは Excel ボタンが押せない`);
  await noHScroll(page, `${vp.name} start`);

  // 2) 建設のメール → 赤枠あり
  await page.click('[data-sample="mail_01_construction.txt"]');
  await page.waitForSelector('#step2Body:not([hidden])');
  await settle(page);
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot(page, dir, '02_mail_review');
  const n1 = await bannerCount(page);
  check(n1 > 0, `${vp.name}: 建設メールで赤枠が出る（${n1}か所）`);
  check(await page.locator('#exportBtn').isDisabled(), `${vp.name}: 赤枠が残っている間は Excel ボタンが押せない`);
  check(await page.locator('.need').count() > 0, `${vp.name}: 赤枠の欄がある`);
  await noHScroll(page, `${vp.name} review`);

  // 赤枠を直す：コンパネの数量、養生シートの品目・数量・単位
  await rowByText(page, 'コンパネ').locator('[data-k="quantity"]').fill('40');
  await settle(page);
  // 「約40」の行は読み取りの自信が低いので、数量を直しても「確認した」を押すまで赤枠が残る
  check(await rowByText(page, 'コンパネ').locator('[data-act="confirm"]').isVisible(), `${vp.name}: 自信の低い行は数量を直しても「確認した」が要る`);
  await rowByText(page, 'コンパネ').locator('[data-act="confirm"]').click();
  const yojo = rowByText(page, '養生シート');
  await yojo.locator('[data-pick]').first().click();
  await settle(page);
  await rowByText(page, '養生シート').locator('[data-k="quantity"]').fill('5');
  await rowByText(page, '養生シート').locator('[data-k="unit"]').fill('枚');
  await settle(page);
  await rowByText(page, '養生シート').locator('[data-act="confirm"]').click();
  await settle(page);
  await page.locator('#step2').scrollIntoViewIfNeeded();
  await shot(page, dir, '03_mail_fixed');
  check(await bannerCount(page) === 0, `${vp.name}: 直すと赤枠が 0 になる`);
  check(await page.locator('#exportBtn').isEnabled(), `${vp.name}: 赤枠が無くなると Excel ボタンが押せる`);

  // 3) Excel を作る
  const name1 = await exportAndSave(page, `${vp.name}_mail_construction.xlsx`);
  await settle(page);
  await page.locator('#step3').scrollIntoViewIfNeeded();
  await shot(page, dir, '04_mail_exported');
  await page.hover('#exportBtn');
  const bg = await page.$eval('#exportBtn', (b) => getComputedStyle(b).backgroundColor);
  check(bg !== 'rgba(0, 0, 0, 0)', `${vp.name}: 保存後もボタンが見える（背景 ${bg}）`);
  check((await page.locator('#exportBtn').innerText()).includes('もう一度'), `${vp.name}: 保存後のボタンは「もう一度Excelを作る」`);
  await page.mouse.move(0, 0);
  check(/見積書_.+\.xlsx$/.test(name1), `${vp.name}: 保存名 ${name1}`);

  // 4) 手書きFAX → 赤枠（読み取りの自信が低い行・単価表にない品・担当者名）
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.click('[data-sample="fax_01_handwritten.png"]');
  await page.waitForFunction(() => document.querySelector('#loaded').textContent.includes('fax_01'));
  await settle(page);
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot(page, dir, '05_fax_review');
  check(await bannerCount(page) > 0, `${vp.name}: FAXで赤枠が出る`);
  await rowByText(page, 'VVF 1.6-3C').locator('[data-act="confirm"]').click();
  await page.click('[data-hconfirm="contact_person"]');
  const outlet = rowByText(page, 'コンセント');
  await outlet.locator('[data-k="item"]').selectOption('__manual__');
  await settle(page);
  await rowByText(page, 'コンセント').locator('[data-k="manual_unit_price"]').fill('380');
  await settle(page);
  check(await bannerCount(page) === 0, `${vp.name}: FAXの赤枠を直せる`);
  await page.locator('#step2').scrollIntoViewIfNeeded();
  await shot(page, dir, '06_fax_fixed');
  await exportAndSave(page, `${vp.name}_fax_handwritten.xlsx`);

  // 5) PDFの注文書（赤枠なし）
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.click('[data-sample="order_03_printed.pdf"]');
  await page.waitForFunction(() => document.querySelector('#loaded').textContent.includes('order_03'));
  await page.waitForSelector('#pdfPages canvas');
  await settle(page);
  check(await page.locator('#pdfPages canvas').count() >= 1, `${vp.name}: PDFの原本がページの画像で見える`);
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot(page, dir, '07_pdf_review');
  check(await bannerCount(page) === 0, `${vp.name}: 印字のPDFは赤枠なし`);
  await exportAndSave(page, `${vp.name}_pdf_printed.xlsx`);

  check(consoleErrors.length === 0, `${vp.name}: 画面のエラーなし ${consoleErrors.join(' / ')}`);

  // 6) 読めないファイル → エラー表示（ここではサーバーが 400 を返すのが正しい）
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.setInputFiles('#fileInput', { name: '注文.docx', mimeType: 'application/octet-stream', buffer: Buffer.from('dummy') });
  await page.waitForSelector('#err1:not([hidden])');
  await shot(page, dir, '08_error');
  check((await page.locator('#err1').innerText()).includes('読めません'), `${vp.name}: 読めないファイルの案内が出る`);
  await ctx.close();
}

await browser.close();
stop();

writeFileSync(path.join(excelDir, 'expected.json'), JSON.stringify(expected, null, 2));
for (const e of expected) check(e.x_total === e.total, `${path.basename(e.file)}: 出力時の合計 ${e.x_total} = 画面の合計 ${e.total}`);
const v = spawnSync('python', [path.join(here, 'verify_excel.py'), path.join(excelDir, 'expected.json')], { cwd: base, stdio: 'inherit' });
check(v.status === 0, 'Excel: 数式エラーなし・合計一致・A4縦1ページ');

writeFileSync(path.join(outDir, 'summary.json'), JSON.stringify({ failures, viewports: VIEWPORTS.map((v) => v.name) }, null, 2));
if (failures.length) { console.error(`\nE2E 失敗 ${failures.length} 件`); process.exit(1); }
console.log('\nE2E すべて合格');
