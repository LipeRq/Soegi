// video.html を1枚ずつ撮って MP4 にする。
//   node render.cjs            → nodus-intro.mp4（1080×1920・30fps・音なしの音声トラック付き）
//   node render.cjs still 2.5 7.5 …  → 指定の秒の静止画（確認用）
// 書体は Google Fonts から読む（プロキシがあれば使う）。ffmpeg と playwright が要る。
const { chromium } = require("playwright");
const http = require("http"), fs = require("fs"), path = require("path"), { spawn } = require("child_process");
const DIR = __dirname, FPS = 30;
const server = http.createServer((req, res) => {
  const p = path.join(DIR, decodeURIComponent(req.url.split("?")[0]));
  if (!p.startsWith(DIR) || !fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "content-type": p.endsWith(".svg") ? "image/svg+xml" : p.endsWith(".png") ? "image/png" : "text/html; charset=utf-8" });
  fs.createReadStream(p).pipe(res);
}).listen(0);
(async () => {
  const port = server.address().port;
  const proxy = process.env.HTTPS_PROXY ? { server: process.env.HTTPS_PROXY, bypass: "127.0.0.1,localhost" } : undefined;
  const browser = await chromium.launch(proxy ? { proxy } : {});
  const page = await (await browser.newContext({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1, ignoreHTTPSErrors: true })).newPage();
  await page.goto(`http://127.0.0.1:${port}/video.html`);
  await page.waitForFunction(() => window.ready === true);
  await page.evaluate(() => { for (let t = 0; t < window.DURATION; t += 1) window.render(t); });   // 全部の文字を一度描いて、書体を読ませる
  await page.evaluate(() => document.fonts.ready);
  const ok = await page.evaluate(() => ["Noto Sans JP"].map((f) => document.fonts.check(`40px "${f}"`, "見積")));
  console.log("fonts loaded:", ok.join(" "));
  const stage = await page.$("#stage");
  const shot = async (t, type = "png") => { await page.evaluate((x) => window.render(x), t); await page.evaluate(() => document.fonts.ready); return stage.screenshot({ type }); };
  if (process.argv[2] === "still") {
    for (const s of process.argv.slice(3)) fs.writeFileSync(path.join(DIR, `still_${s}.png`), await shot(Number(s)));
  } else {
    const dur = await page.evaluate(() => window.DURATION), n = Math.round(dur * FPS);
    const out = path.join(DIR, "nodus-intro.mp4");
    const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS), "-i", "-",
      "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000", "-shortest",
      "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-profile:v", "high", "-movflags", "+faststart",
      "-c:a", "aac", "-b:a", "128k", out], { stdio: ["pipe", "inherit", "inherit"] });
    for (let i = 0; i < n; i++) {
      const buf = await shot(i / FPS);
      if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
      if (i % 150 === 0) console.log(`frame ${i}/${n}`);
    }
    ff.stdin.end();
    await new Promise((r) => ff.on("close", r));
    fs.writeFileSync(path.join(DIR, "cover.png"), await shot(27.8));
    console.log("wrote", out);
  }
  await browser.close(); server.close();
})().catch((e) => { console.error(e); server.close(); process.exit(1); });
