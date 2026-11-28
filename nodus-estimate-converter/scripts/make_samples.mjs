// デモ用の見本（架空）を作る。FAX は手書き風の画像（PNG）、取引先の注文書は PDF。
//   node scripts/make_samples.mjs <zen-kurenaido の index.css のパス>
// 手書き風の書体は Zen Kurenaido（SIL OFL 1.1、npm の @fontsource/zen-kurenaido）。本物の手書きではない。
// 文字は1文字ずつ少し揺らす（毎回同じになるよう乱数は使わない）。作るときだけ Playwright を使う。
import { writeFileSync, mkdirSync, mkdtempSync } from 'node:fs';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, '..', 'data', 'samples');
const fontCss = process.argv[2];
if (!fontCss) { console.error('usage: node scripts/make_samples.mjs <path to @fontsource/zen-kurenaido/index.css>'); process.exit(1); }
mkdirSync(out, { recursive: true });

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const wobble = (text, seed, faint = false) => [...String(text)].map((ch, i) => {
  const k = (seed * 31 + i * 17) % 11;
  const rot = (k - 5) * 1.1; const dy = ((k * 7) % 5) - 2;
  return `<span style="display:inline-block;transform:translateY(${dy}px) rotate(${rot}deg);${faint ? 'opacity:.38;filter:blur(.9px)' : ''}">${ch === ' ' ? '&nbsp;' : esc(ch)}</span>`;
}).join('');

const fax = `<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="${pathToFileURL(fontCss)}">
<style>
body{margin:0;background:#fff}
.page{width:1240px;height:1754px;box-sizing:border-box;padding:110px 110px;position:relative;background:#fff;color:#151515;transform:rotate(-0.7deg);font-family:'Zen Kurenaido',sans-serif;filter:grayscale(1) contrast(1.2) blur(.4px)}
.faxhead{position:absolute;top:30px;left:70px;right:70px;font:22px monospace;color:#333;display:flex;justify-content:space-between}
h1{font-size:64px;text-align:center;margin:30px 0 50px;letter-spacing:.3em}
.row{font-size:40px;margin:14px 0}
table{width:100%;border-collapse:collapse;margin-top:40px;font-size:42px}
td,th{border:2px solid #222;padding:14px 18px;height:64px}
th{font-size:34px;font-weight:normal}
.noise{position:absolute;inset:0;opacity:.2;mix-blend-mode:multiply;pointer-events:none}
</style></head><body><div class="page">
<div class="faxhead"><span>2026/11/28 09:12  FROM: 0237-00-0001</span><span>P.001/001</span></div>
<h1>${wobble('注文書', 1)}</h1>
<div class="row">${wobble('株式会社サンプル設備工業 御中', 2)}</div>
<div class="row" style="margin-top:36px">${wobble('有限会社 村山電設　担当 斎藤', 3)}</div>
<div class="row">${wobble('現場：東根市神町 K様邸 新築', 4)}</div>
<div class="row">${wobble('納期：12/5（金）', 5)}</div>
<table><tr><th style="width:62%">品名</th><th>数量</th><th>備考</th></tr>
<tr><td>${wobble('VVF 2.0-2C', 6)}</td><td>${wobble('3巻', 7)}</td><td></td></tr>
<tr><td>${wobble('VVF 1.6-3C', 8)}</td><td>${wobble('1', 9, true)}${wobble('巻', 10)}</td><td></td></tr>
<tr><td>${wobble('PF管 16', 11)}</td><td>${wobble('2巻', 12)}</td><td></td></tr>
<tr><td>${wobble('4t車 チャーター', 13)}</td><td>${wobble('1台', 14)}</td><td>${wobble('12/5朝', 15)}</td></tr>
<tr><td>${wobble('コンセント WN1512', 16)}</td><td>${wobble('20個', 17)}</td><td></td></tr>
<tr><td>&nbsp;</td><td></td><td></td></tr>
</table>
<div class="row" style="margin-top:50px">${wobble('よろしくお願いします。', 18)}</div>
<svg class="noise" xmlns="http://www.w3.org/2000/svg" width="1240" height="1754"><filter id="n"><feTurbulence type="fractalNoise" baseFrequency="1.5" numOctaves="2" seed="5"/><feColorMatrix values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -2.2 1.4"/></filter><rect width="100%" height="100%" filter="url(#n)"/></svg>
</div></body></html>`;

const pdf = `<!doctype html><html><head><meta charset="utf-8"><style>
@page{size:A4;margin:18mm 16mm}
body{font-family:'IPAPGothic','IPAGothic',sans-serif;color:#111;font-size:11pt}
h1{text-align:center;font-size:20pt;letter-spacing:.4em;margin:0 0 8mm}
.top{display:flex;justify-content:space-between;margin-bottom:6mm}
table{width:100%;border-collapse:collapse;margin-top:6mm}
th,td{border:1px solid #444;padding:2.2mm 2.5mm}
th{background:#eee;font-weight:normal}
td.n{text-align:right}
.meta td{border:none;padding:1mm 0}
</style></head><body>
<h1>注文書</h1>
<div class="top"><div style="font-size:13pt">株式会社サンプル設備工業 御中</div><div>No. 2611-045<br>2026年11月27日</div></div>
<div style="text-align:right;margin-bottom:6mm">東北ロジ運輸株式会社<br>総務部 購買課　担当：加藤<br>TEL 023-000-2222</div>
<table class="meta"><tr><td style="width:24mm">件名</td><td>天童営業所 倉庫修繕用資材</td></tr>
<tr><td>納期</td><td>2026年12月12日</td></tr>
<tr><td>納入場所</td><td>天童市高擶 東北ロジ運輸 天童営業所</td></tr></table>
<table><tr><th style="width:10mm">No</th><th>品名・規格</th><th style="width:20mm">数量</th><th style="width:16mm">単位</th><th style="width:40mm">備考</th></tr>
<tr><td>1</td><td>単管パイプ 4m</td><td class="n">40</td><td>本</td><td></td></tr>
<tr><td>2</td><td>直交クランプ</td><td class="n">120</td><td>個</td><td></td></tr>
<tr><td>3</td><td>養生シート 1.8m×5.4m</td><td class="n">15</td><td>枚</td><td></td></tr>
<tr><td>4</td><td>2t車</td><td class="n">1</td><td>台</td><td>資材の引き取り</td></tr>
<tr><td>5</td><td>パレット回収</td><td class="n">2</td><td>回</td><td></td></tr>
</table>
<p style="margin-top:8mm">上記のとおり注文いたします。お見積りのうえ、ご連絡ください。</p>
</body></html>`;

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1240, height: 1754 } });
// 書体を file:// から読ませるため、いったんファイルに書いて開く
const tmp = path.join(mkdtempSync(path.join(os.tmpdir(), 'samples-')), 'fax.html');
writeFileSync(tmp, fax);
await page.goto(pathToFileURL(tmp).href, { waitUntil: 'networkidle' });
await page.evaluate(() => document.fonts.ready);
await page.screenshot({ path: path.join(out, 'fax_01_handwritten.png') });
await page.setContent(pdf, { waitUntil: 'networkidle' });
const buf = await page.pdf({ format: 'A4', printBackground: true });
writeFileSync(path.join(out, 'order_03_printed.pdf'), buf);
await browser.close();
console.log('wrote fax_01_handwritten.png, order_03_printed.pdf');
