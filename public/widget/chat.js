/* Nodus Consulting サイトのチャットボット（埋め込み用）
 * 使い方：サイトの </body> の前に1行貼る
 *   <script src="https://demo.withsoegi.jp/widget/chat.js" data-profile="soegi" data-mobile-offset="76" defer></script>
 *   data-mobile-offset：スマホ幅（640px未満）で、画面下に固定のバーがあるときに上へずらす高さ（px）
 * - サイトのCSSと混ざらないよう Shadow DOM の中に作る。スタイルは CSSOM で入れる（CSPの style-src に引っかからない）
 * - 答えはサーバーで「サイトの内容だけ」「決めたリンク・カードだけ」に絞ってから返す。画面は textContent だけで組み立てる
 * - 答えは少しずつ受け取って表示する（/api/site-chat-stream）。使えないときは、まとめて受け取る（/api/site-chat）
 * - 最初の画面（できること・デモと見本）は /api/site-home の固定のデータ。取れなければ、あいさつと質問の候補だけ出す
 * - 会話はこのタブの中（sessionStorage）だけに置き、ページを移っても続ける。サーバーには保存しない
 * - 画面の言葉に「AI」を出さない
 */
(() => {
  if (window.SoegiChat) return;
  const script = document.currentScript;
  const BASE = script ? new URL(script.src).origin : location.origin;
  let profile = (script && script.dataset.profile) || 'soegi';
  const MAX = 300;
  const KEEP = 24; // タブの中に残す発言の数
  const mobileOffset = Math.min(200, Math.max(0, Number(script && script.dataset.mobileOffset) || 0));
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const mobileQuery = window.matchMedia('(max-width: 639.98px)');

  const NAMES = { soegi: 'Nodus Consulting', koumuten: 'やまなみ住建（架空）', yado: 'ゆきあかり荘（仮）' };
  const GREET = {
    soegi: 'Nodus Consulting について、お答えします。料金・進め方・対応地域など、何語でもどうぞ。',
    koumuten: 'やまなみ住建（架空）について、お答えします。工事の内容や料金の目安など、何語でもどうぞ。',
    yado: 'ゆきあかり荘（仮）について、お答えします。日本語・英語・中国語・韓国語でどうぞ。',
  };
  const SUGGEST = {
    soegi: ['料金はいくら？', 'うちは従業員10人の工務店だけど、何ができる？', '補助金の申請書を書いてくれる？', 'Do you support companies outside Yamagata?'],
    koumuten: ['外壁塗装はいくらくらい？', '見積りは無料？', '雨漏りは今日来てもらえる？', 'Can you renovate a kitchen?'],
    yado: ['チェックインは何時から？', '山形駅からどう行く？', '子どもが卵アレルギーです', '可以用信用卡嗎？'],
  };
  // 見ているページに合わせた、最初の質問の候補と、ひとこと（Nodus Consulting のサイトだけ）
  const PAGES = {
    '/price/': { nudge: '料金について、ご質問はありますか？', suggest: ['お試し導入には何が含まれる？', '続けるときの費用は？', '月額をやめたらどうなる？'] },
    '/graduate/': { nudge: '進め方について、お答えします', suggest: ['無料相談では何を聞かれる？', 'お試しで合わなかったら？', '続けるかはどう決める？'] },
    '/monthly/': { nudge: '月額サービスについて、お答えします', suggest: ['月額サービスには何がある？', '初期費用はいくら？', '3ヶ月で終了できる？'] },
    '/one-off/': { nudge: '単発のご依頼について、お答えします', suggest: ['ホームページ制作はいくらから？', '見える化パックとは？', '社内研修では何をする？'] },
    '/safety/': { nudge: '情報の取り扱いについて、お答えします', suggest: ['入力した内容は学習に使われる？', '秘密保持契約は結べる？', '預けた資料はどうなる？'] },
    '/about/': { nudge: 'Nodus Consulting について、お答えします', suggest: ['対応地域はどこ？', '名前の由来は？', '受付時間は？'] },
    '/contact/': { nudge: 'お申し込みの前に、気になることはありますか？', suggest: ['相談だけでもいい？', 'オンラインでも相談できる？', '電話の受付時間は？'] },
    '/demo/': { nudge: 'デモや見本について、お答えします', suggest: ['ホームページの見本を見たい', 'チャットボットを入れるといくら？', '進め方を教えて'] },
    '/sites/': { nudge: 'ホームページの制作について、お答えします', suggest: ['ホームページの見本を見たい', '制作はいくらから？', 'スマホでも読みやすい？'] },
  };
  const pagePath = () => {
    let p = location.pathname.replace(/index\.html$/, '');
    if (!p.endsWith('/') && !/\.[a-z0-9]+$/i.test(p)) p += '/';
    return p;
  };
  const pageInfo = () => (profile === 'soegi' ? PAGES[pagePath()] : null);

  // サイトと同じ書体（サイトが読み込み済みなら何もしない）
  const FONTS = 'https://fonts.googleapis.com/css2?family=BIZ+UDPGothic:wght@400;700&family=Zen+Maru+Gothic:wght@500;700&display=swap';
  function ensureFonts() {
    const has = [...document.querySelectorAll('link[href*="fonts.googleapis.com"]')].some((l) => /Zen\+Maru\+Gothic/.test(l.href) && /BIZ\+UDPGothic/.test(l.href));
    if (!has) document.head.append(Object.assign(document.createElement('link'), { rel: 'stylesheet', href: FONTS }));
  }

  // ---- 見た目 ------------------------------------------------------------------------------
  // backdrop-filter・color-mix が使えないブラウザでも読めるよう、先に不透明に近い色を置く
  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; }
    .root {
      --g1: #0C4248; --g2: #1A6D73; --g3: #2E9897; --aqua: #5CC2C8; --mint: #A9E4DD; --warm: 255,212,138;
      --grad: linear-gradient(135deg, var(--g1) 0%, var(--g2) 48%, var(--g3) 100%);
      --ink: #13212A; --ink2: #3D4C55; --ink3: #5D6A71; --teal-t: #146067;
      --glass: rgba(247,250,250,.9); --glass-a: rgba(247,250,250,.72); --card: rgba(255,255,255,.9); --chip: rgba(255,255,255,.78);
      --line: rgba(19,33,42,.09); --line2: rgba(19,33,42,.06); --soft: rgba(26,109,115,.08); --focus: rgba(46,152,151,.45); --err: #FBEFF1;
      --shadow: 0 2px 6px rgba(12,66,72,.06), 0 30px 60px -24px rgba(12,66,72,.45);
      --mo: 0px; --ease: cubic-bezier(.22,.8,.24,1); --spring: cubic-bezier(.2,1.25,.32,1);
      --head: "Zen Maru Gothic", "BIZ UDPGothic", "Hiragino Maru Gothic ProN", "Yu Gothic", Meiryo, sans-serif;
      --body: "BIZ UDPGothic", "Hiragino Kaku Gothic ProN", "Yu Gothic", "YuGothic", Meiryo, sans-serif;
      position: fixed; right: 18px; bottom: 18px; z-index: 2147483000;
      font-family: var(--body); color: var(--ink); font-size: 15px; line-height: 1.75; -webkit-font-smoothing: antialiased;
    }
    .root.dark {
      --g1: #0A3237; --g2: #17666C; --g3: #2A8E8E; --aqua: #6FD0D5;
      --ink: #E8EEF0; --ink2: #BCC6CB; --ink3: #9AA6AC; --teal-t: #7FD3D8;
      --glass: rgba(20,26,29,.92); --glass-a: rgba(20,26,29,.74); --card: rgba(34,42,46,.9); --chip: rgba(40,49,54,.8);
      --line: rgba(255,255,255,.09); --line2: rgba(255,255,255,.06); --soft: rgba(111,208,213,.1); --focus: rgba(111,208,213,.5); --err: #3A1F25;
      --shadow: 0 2px 6px rgba(0,0,0,.3), 0 30px 60px -20px rgba(0,0,0,.75);
    }
    @media (max-width: 639.98px) { .root { bottom: calc(16px + var(--mo) + env(safe-area-inset-bottom, 0px)); right: 12px; } }
    button { font: inherit; cursor: pointer; color: inherit; }
    a { color: inherit; }
    svg { display: block; }
    :focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
    .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }

    /* 呼び出しボタン：回る光の輪と、ときどき走る光 */
    .fab { position: relative; isolation: isolate; display: flex; align-items: center; gap: 10px; min-height: 58px; padding: 9px 22px 9px 9px; border: 0; border-radius: 30px;
      background: var(--grad); color: #fff; font-family: var(--head); font-size: 16px; font-weight: 700; letter-spacing: .04em; overflow: hidden;
      box-shadow: 0 14px 34px -12px rgba(12,66,72,.7), inset 0 1px 0 rgba(255,255,255,.25);
      transition: transform 300ms var(--spring), box-shadow 300ms; animation: fabIn 700ms var(--spring) both; }
    .fab::before { content: ""; position: absolute; inset: -60%; z-index: -1; background: conic-gradient(from 0deg, transparent 0 70%, rgba(var(--warm),.55) 80%, transparent 90%); animation: spin 5s linear infinite; }
    .fab::after { content: ""; position: absolute; inset: 2px; z-index: -1; border-radius: inherit; background: var(--grad); }
    .fab .shine { position: absolute; inset: 0; z-index: 2; pointer-events: none; background: linear-gradient(110deg, transparent 35%, rgba(255,255,255,.35) 50%, transparent 65%); transform: translateX(-120%); animation: shine 6s ease-in-out 2s infinite; }
    .fab:hover { transform: translateY(-3px) scale(1.03); box-shadow: 0 20px 40px -12px rgba(12,66,72,.8), inset 0 1px 0 rgba(255,255,255,.25); }
    .fab .mk { position: relative; width: 40px; height: 40px; border-radius: 50%; background: rgba(255,255,255,.16); display: grid; place-items: center; box-shadow: inset 0 0 0 1px rgba(255,255,255,.25); }
    .fab .mk svg { width: 21px; height: 21px; animation: float 3.6s ease-in-out infinite; }
    .fab .dot { position: absolute; right: 1px; top: 1px; width: 10px; height: 10px; border-radius: 50%; background: #7BE0A8; box-shadow: 0 0 0 2px var(--g2); }
    .fab.pulse .mk::after { content: ""; position: absolute; inset: 0; border-radius: 50%; animation: pulse 2.2s ease-out 1s 3; }
    .fab[hidden] { display: none; }

    /* ひとこと */
    .nudge { position: absolute; right: 0; bottom: 72px; width: max-content; max-width: 320px; display: flex; align-items: flex-start; gap: 6px;
      padding: 11px 8px 11px 15px; background: var(--glass); color: var(--ink); border: 1px solid var(--line); border-radius: 16px 16px 4px 16px;
      box-shadow: var(--shadow); font-size: 14px; line-height: 1.6; animation: pop 520ms var(--spring) both; }
    @supports (backdrop-filter: blur(1px)) { .nudge { background: var(--glass-a); backdrop-filter: blur(16px) saturate(1.4); } }
    .nudge[hidden] { display: none; }
    .nudge .go { border: 0; background: none; padding: 0; text-align: left; flex: 1; font-size: 14px; line-height: 1.6; }
    .nudge .nx { border: 0; background: none; color: var(--ink3); width: 28px; height: 28px; border-radius: 8px; font-size: 18px; line-height: 1; flex: none; }
    .nudge .nx:hover { background: var(--soft); }

    /* 窓：すりガラス。後ろで光がゆっくり動く */
    .panel { position: absolute; right: 0; bottom: 0; width: min(440px, calc(100vw - 24px)); height: min(720px, calc(100vh - 36px - var(--mo)));
      display: flex; flex-direction: column; overflow: hidden; isolation: isolate; background: var(--glass); border: 1px solid rgba(255,255,255,.5); border-radius: 24px; box-shadow: var(--shadow);
      transform-origin: 100% 100%; transition: opacity 260ms var(--ease), transform 460ms var(--spring), filter 300ms var(--ease), width 380ms var(--ease), height 380ms var(--ease); }
    .root.dark .panel { border-color: rgba(255,255,255,.08); }
    @supports (backdrop-filter: blur(1px)) { .panel { background: var(--glass-a); backdrop-filter: blur(26px) saturate(1.5); } }
    .root.big .panel { width: min(780px, calc(100vw - 48px)); height: calc(100vh - 40px - var(--mo)); }
    .panel.closed { opacity: 0; transform: translateY(18px) scale(.9); filter: blur(6px); pointer-events: none; }
    .panel[hidden] { display: none; }
    .bg { position: absolute; inset: 0; z-index: -1; overflow: hidden; pointer-events: none; }
    .bg i { position: absolute; width: 70%; aspect-ratio: 1; border-radius: 50%; filter: blur(40px); opacity: .5; }
    .bg i:nth-child(1) { left: -20%; top: 18%; background: radial-gradient(circle, rgba(92,194,200,.55), transparent 70%); animation: drift1 18s ease-in-out infinite alternate; }
    .bg i:nth-child(2) { right: -25%; bottom: -10%; background: radial-gradient(circle, rgba(var(--warm),.42), transparent 70%); animation: drift2 22s ease-in-out infinite alternate; }
    .root.dark .bg i { opacity: .28; }
    @media (max-width: 639.98px) {
      /* 画面いっぱいに開くので、後ろのページの文字が透けないよう、ほぼ不透明にする */
      .panel { position: fixed; inset: 0; width: 100vw; height: 100vh; height: 100dvh; border-radius: 0; border: 0; transform-origin: 50% 100%; background: #F3F7F7; backdrop-filter: none; }
      .root.dark .panel { background: #161C1F; }
      .panel.closed { transform: translateY(28px); }
      .ib.exp { display: none; }
    }

    .hd { position: relative; display: flex; align-items: center; gap: 11px; padding: 14px 10px 14px 16px; color: #fff; background: var(--grad); background-size: 180% 180%; animation: aurora 14s ease-in-out infinite alternate; }
    .hd::after { content: ""; position: absolute; inset: 0; pointer-events: none; background: radial-gradient(120% 140% at 85% -20%, rgba(var(--warm),.28), transparent 55%); }
    .hd .av { width: 42px; height: 42px; background: rgba(255,255,255,.16); box-shadow: inset 0 0 0 1px rgba(255,255,255,.3); }
    .hd .av svg { width: 22px; height: 22px; }
    .hd .t { position: relative; z-index: 1; min-width: 0; flex: 1; }
    .hd b { display: block; font-family: var(--head); font-size: 17px; letter-spacing: .03em; line-height: 1.35; }
    .hd small { display: flex; align-items: center; gap: 7px; font-size: 12px; opacity: .9; line-height: 1.4; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .hd small::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: #7BE0A8; box-shadow: 0 0 0 3px rgba(123,224,168,.25); animation: breathe 2.4s ease-in-out infinite; }
    .ib { position: relative; z-index: 1; flex: none; width: 40px; height: 40px; border: 0; border-radius: 12px; background: none; color: #fff; display: grid; place-items: center; transition: background 220ms; }
    .ib:hover { background: rgba(255,255,255,.16); }
    .ib svg { width: 20px; height: 20px; }
    .av { flex: none; width: 30px; height: 30px; border-radius: 50%; background: var(--grad); color: #fff; display: grid; place-items: center; }
    .av svg { width: 16px; height: 16px; }

    /* 会話 */
    .log { position: relative; /* 発言の位置（offsetTop）を、この中で測るため */ flex: 1; overflow-y: auto; overscroll-behavior: contain; padding: 18px 16px 10px; display: flex; flex-direction: column; gap: 16px; scrollbar-width: thin; }
    .row { display: flex; gap: 9px; align-items: flex-end; }
    .row.b { animation: inL 460ms var(--ease) both; }
    .row.u { justify-content: flex-end; animation: inR 420ms var(--ease) both; }
    .row.b > .av { align-self: flex-start; box-shadow: 0 6px 14px -6px rgba(12,66,72,.5); }
    .col { min-width: 0; max-width: calc(100% - 40px); display: flex; flex-direction: column; gap: 10px; }
    .bub { padding: 11px 15px; border-radius: 20px; white-space: pre-wrap; word-break: break-word; overflow-wrap: anywhere; }
    .row.u .bub { max-width: 86%; background: var(--grad); color: #fff; border-bottom-right-radius: 6px; box-shadow: 0 10px 22px -14px rgba(12,66,72,.7); }
    .row.b .bub { background: var(--card); border: 1px solid var(--line2); border-top-left-radius: 6px; box-shadow: 0 1px 2px rgba(12,66,72,.04), 0 12px 26px -18px rgba(12,66,72,.35); }
    .row.b .bub.e { background: var(--err); border-color: #E3B5BE; }
    .bub .stop { display: block; margin-top: 4px; font-size: 12px; color: var(--ink3); }
    .ink { animation: ink 420ms var(--ease) both; }
    .caret::after { content: ""; display: inline-block; width: 7px; height: 7px; margin-left: 5px; border-radius: 50%; vertical-align: 1px; background: var(--g3); box-shadow: 0 0 10px var(--aqua); animation: breathe 1s ease-in-out infinite; }
    .row.b .typing { display: inline-flex; align-items: center; gap: 10px; padding: 12px 16px; align-self: flex-start; color: var(--ink3); font-size: 13px; }
    .typing .dots { display: inline-flex; gap: 5px; }
    .typing i { width: 8px; height: 8px; border-radius: 50%; background: var(--grad); animation: bounce 1.1s var(--ease) infinite; }
    .typing i:nth-child(2) { animation-delay: .14s; } .typing i:nth-child(3) { animation-delay: .28s; }
    .typing span { background: linear-gradient(90deg, var(--ink3) 30%, var(--aqua) 50%, var(--ink3) 70%); background-size: 200% 100%; -webkit-background-clip: text; background-clip: text; color: transparent; animation: sheen 1.6s linear infinite; }

    /* 最初の画面 */
    .home { display: flex; flex-direction: column; gap: 22px; padding-bottom: 6px; }
    .home > * { animation: rise 560ms var(--ease) both; animation-delay: calc(var(--i, 0) * 90ms); }
    .hello h2 { margin: 2px 0 6px; font-family: var(--head); font-size: 26px; line-height: 1.35; letter-spacing: .02em; background: var(--grad); -webkit-background-clip: text; background-clip: text; color: transparent; }
    .root.dark .hello h2 { background: linear-gradient(120deg, #E8EEF0, var(--aqua)); -webkit-background-clip: text; background-clip: text; }
    .hello p { margin: 0; color: var(--ink2); font-size: 14.5px; line-height: 1.85; }
    .sec h3 { margin: 0 0 10px; display: flex; align-items: center; gap: 8px; font-family: var(--head); font-size: 15px; letter-spacing: .03em; }
    .sec h3::before { content: ""; width: 18px; height: 3px; border-radius: 3px; background: var(--grad); }
    .sec .note { margin: 8px 0 0; font-size: 12px; color: var(--ink3); }
    .svcs { display: grid; gap: 10px; }
    .svc { display: grid; grid-template-columns: 46px 1fr; gap: 12px; align-items: start; width: 100%; padding: 13px 14px; text-align: left; border: 1px solid var(--line2); border-radius: 18px; background: var(--card);
      box-shadow: 0 1px 2px rgba(12,66,72,.04); transition: transform 300ms var(--spring), box-shadow 300ms, border-color 300ms; }
    .svc:hover { transform: translateY(-3px); border-color: rgba(46,152,151,.4); box-shadow: 0 18px 34px -20px rgba(12,66,72,.55); }
    .svc .ic { width: 46px; height: 46px; border-radius: 14px; display: grid; place-items: center; color: #fff; background: var(--grad); box-shadow: 0 10px 20px -12px rgba(12,66,72,.8); }
    .svc .ic svg { width: 24px; height: 24px; }
    .svc b { display: block; font-family: var(--head); font-size: 15.5px; line-height: 1.45; }
    .svc .sub { display: block; font-size: 12px; color: var(--teal-t); line-height: 1.5; margin-top: 1px; }
    .svc .tx { display: block; font-size: 13px; color: var(--ink2); line-height: 1.65; margin-top: 4px; }
    .svc .foot { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; margin-top: 8px; }
    .svc .price { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; color: var(--teal-t); background: var(--soft); }
    .svc .ask { display: inline-flex; align-items: center; gap: 4px; font-size: 12.5px; font-weight: 700; color: var(--teal-t); }
    .svc .ask svg { width: 13px; height: 13px; transition: transform 300ms var(--ease); }
    .svc:hover .ask svg { transform: translateX(3px); }
    .rail { display: flex; gap: 12px; overflow-x: auto; scroll-snap-type: x mandatory; padding: 2px 2px 10px; margin: 0 -2px; scrollbar-width: thin; }
    .show { flex: 0 0 210px; scroll-snap-align: start; display: flex; flex-direction: column; text-decoration: none; border: 1px solid var(--line2); border-radius: 18px; overflow: hidden; background: var(--card);
      transition: transform 320ms var(--spring), box-shadow 320ms; }
    .root.big .show { flex-basis: 240px; }
    .show:hover { transform: translateY(-4px); box-shadow: 0 20px 36px -22px rgba(12,66,72,.6); }
    .show .pic { position: relative; aspect-ratio: 16 / 10; overflow: hidden; background: var(--soft); }
    .show .pic img { width: 100%; height: 100%; object-fit: cover; transition: transform 600ms var(--ease); }
    .show:hover .pic img, .show:hover .art > * { transform: scale(1.06); }
    .show .tag { position: absolute; left: 8px; top: 8px; padding: 1px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; color: #fff; background: rgba(12,66,72,.78); backdrop-filter: blur(6px); }
    .show .bd { padding: 10px 12px 12px; }
    .show b { display: block; font-size: 13px; line-height: 1.5; }
    .show small { display: block; margin-top: 2px; font-size: 11.5px; color: var(--ink2); line-height: 1.5; }
    .railnav { display: flex; justify-content: flex-end; gap: 6px; }
    .railnav button { width: 34px; height: 34px; border-radius: 50%; border: 1px solid var(--line); background: var(--card); display: grid; place-items: center; transition: transform 300ms var(--spring), color 200ms; }
    .railnav button:hover { transform: scale(1.08); color: var(--teal-t); }
    .railnav svg { width: 16px; height: 16px; }

    /* デモの絵（画面のイメージ。中の文字は飾り） */
    .art { position: absolute; inset: 0; background: var(--grad); }
    .art > * { position: absolute; transition: transform 600ms var(--ease); }
    .art .paper { left: 12%; top: 16%; width: 30%; height: 68%; background: #fff; border-radius: 4px; transform: rotate(-7deg); box-shadow: 0 10px 18px -8px rgba(0,0,0,.4); }
    .art .paper::before { content: ""; position: absolute; inset: 14% 14% auto; height: 60%; background: repeating-linear-gradient(#C9D3D6 0 3px, transparent 3px 11px); }
    .art .sheet { right: 9%; top: 20%; width: 42%; height: 60%; border-radius: 6px; background: #fff; overflow: hidden; box-shadow: 0 10px 18px -8px rgba(0,0,0,.4); }
    .art .sheet::before { content: ""; position: absolute; inset: 0; background: linear-gradient(#E3F1F1 0 18%, transparent 18%), repeating-linear-gradient(transparent 0 22%, #DCE3E5 22% calc(22% + 1px)); }
    .art .sheet::after { content: ""; position: absolute; left: 0; right: 0; top: 46%; height: 18%; background: rgba(255,214,102,.75); }
    .art .arrow { left: 45%; top: 44%; width: 9%; height: 12%; background: rgba(255,255,255,.85); clip-path: polygon(0 35%, 55% 35%, 55% 0, 100% 50%, 55% 100%, 55% 65%, 0 65%); }
    .art .bars { left: 12%; right: 12%; top: 18%; bottom: 18%; display: grid; gap: 9%; }
    .art .bars span { display: block; height: 100%; border-radius: 6px; background: rgba(255,255,255,.22); position: relative; overflow: hidden; }
    .art .bars span::after { content: ""; position: absolute; inset: 0 auto 0 0; width: var(--w); border-radius: 6px; background: var(--c); }
    .art .chart { left: 14%; right: 14%; top: 14%; bottom: 14%; background: #fff; border-radius: 8px; box-shadow: 0 10px 18px -8px rgba(0,0,0,.4); }
    .art .chart::before { content: ""; position: absolute; left: 10%; right: 10%; bottom: 14%; height: 62%; background: linear-gradient(90deg, #9FD8D8 0 12%, transparent 12% 22%, #6CC3C4 22% 34%, transparent 34% 44%, #2E9897 44% 56%, transparent 56% 66%, #1A6D73 66% 78%, transparent 78% 88%, #0C4248 88% 100%); clip-path: polygon(0 55%, 12% 55%, 12% 100%, 22% 100%, 22% 35%, 34% 35%, 34% 100%, 44% 100%, 44% 45%, 56% 45%, 56% 100%, 66% 100%, 66% 15%, 78% 15%, 78% 100%, 88% 100%, 88% 0, 100% 0, 100% 100%, 0 100%); }
    .art .chart::after { content: ""; position: absolute; left: 10%; top: 10%; width: 34%; height: 8%; border-radius: 4px; background: #DCE3E5; }
    .art .doc { left: 12%; top: 16%; width: 34%; height: 68%; background: #fff; border-radius: 6px; box-shadow: 0 10px 18px -8px rgba(0,0,0,.4); }
    .art .doc::before { content: ""; position: absolute; inset: 14% 14% auto; height: 64%; background: repeating-linear-gradient(#C9D3D6 0 3px, transparent 3px 10px); }
    .art .doc::after { content: ""; position: absolute; left: 12%; right: 12%; top: 44%; height: 12%; background: rgba(255,214,102,.75); }
    .art .say { right: 8%; top: 26%; width: 44%; padding: 7% 8%; border-radius: 14px 14px 14px 4px; background: #fff; font-size: 11px; line-height: 1.5; color: #13212A; box-shadow: 0 10px 18px -8px rgba(0,0,0,.4); }
    .art .say::before { content: ""; display: block; height: 5px; width: 80%; border-radius: 3px; background: #C9D3D6; box-shadow: 0 9px 0 #C9D3D6, 0 18px 0 #E4C76A; }
    .art .lang { padding: 3px 9px; border-radius: 12px 12px 12px 3px; background: rgba(255,255,255,.92); color: #13212A; font-size: 11px; font-weight: 700; box-shadow: 0 8px 14px -8px rgba(0,0,0,.45); }

    /* カード（答えと一緒に出すもの） */
    .card { border: 1px solid var(--line2); border-radius: 18px; background: var(--card); overflow: hidden; box-shadow: 0 14px 30px -22px rgba(12,66,72,.55); animation: rise 520ms var(--ease) both; }
    .card h4 { margin: 0; padding: 10px 15px; font-family: var(--head); font-size: 13.5px; letter-spacing: .05em; color: #fff; background: var(--grad); }
    .card .bd { padding: 12px 15px 14px; }
    .card .note { margin: 8px 0 0; font-size: 12px; color: var(--ink3); line-height: 1.6; }
    .card a.more { display: inline-flex; align-items: center; gap: 4px; margin-top: 8px; font-size: 13px; font-weight: 700; color: var(--teal-t); text-decoration: none; }
    .card a.more:hover { text-decoration: underline; }
    .card a.more svg, .links a svg, a.cta svg { width: 14px; height: 14px; }
    .pt { width: 100%; border-collapse: collapse; font-size: 13px; }
    .pt tr { animation: rise 420ms var(--ease) both; animation-delay: calc(var(--i, 0) * 60ms + 120ms); }
    .pt td { padding: 8px 0; border-bottom: 1px dashed var(--line); vertical-align: top; line-height: 1.6; }
    .pt tr:last-child td { border-bottom: 0; }
    .pt td + td { padding-left: 10px; text-align: right; font-weight: 700; white-space: nowrap; color: var(--teal-t); }
    .steps { list-style: none; margin: 0; padding: 0; display: grid; gap: 14px; counter-reset: s; }
    .steps li { display: grid; grid-template-columns: 28px 1fr; gap: 11px; align-items: start; position: relative; animation: rise 460ms var(--ease) both; animation-delay: calc(var(--i, 0) * 90ms + 120ms); }
    .steps li::before { counter-increment: s; content: counter(s); width: 28px; height: 28px; border-radius: 50%; background: var(--grad); color: #fff; display: grid; place-items: center; font-size: 13px; font-weight: 700; line-height: 1; box-shadow: 0 6px 12px -6px rgba(12,66,72,.7); }
    .steps li:not(:last-child)::after { content: ""; position: absolute; left: 13px; top: 32px; bottom: -12px; width: 2px; background: linear-gradient(var(--g3), transparent); }
    .steps b { display: block; font-family: var(--head); font-size: 14px; line-height: 1.5; }
    .steps span { display: block; font-size: 12.5px; color: var(--ink2); line-height: 1.6; }
    .track { display: flex; gap: 10px; overflow-x: auto; scroll-snap-type: x mandatory; padding: 2px 2px 8px; scrollbar-width: thin; }
    .tile { flex: 0 0 min(74%, 320px); scroll-snap-align: start; text-decoration: none; border: 1px solid var(--line2); border-radius: 14px; overflow: hidden; background: var(--soft); transition: transform 300ms var(--spring); }
    .tile:hover { transform: translateY(-3px); }
    .tile img { display: block; width: 100%; height: auto; aspect-ratio: 16 / 10; object-fit: cover; }
    .tile b { display: block; padding: 8px 10px 0; font-size: 13px; line-height: 1.5; }
    .tile small { display: block; padding: 0 10px 9px; font-size: 12px; color: var(--ink2); line-height: 1.5; }
    .acts { display: grid; gap: 8px; }
    .acts a { display: flex; align-items: center; gap: 10px; min-height: 46px; padding: 6px 14px; border: 1px solid var(--line); border-radius: 14px; text-decoration: none; font-size: 14px; transition: transform 300ms var(--spring), background 220ms; }
    .acts a:hover { transform: translateX(3px); background: var(--soft); }
    .acts a.primary { background: var(--grad); border-color: transparent; color: #fff; font-weight: 700; }
    .acts svg { width: 18px; height: 18px; flex: none; }

    /* リンク・相談の案内・質問の候補 */
    .links { display: flex; flex-wrap: wrap; gap: 6px; }
    .links a { display: inline-flex; align-items: center; gap: 4px; min-height: 34px; padding: 3px 13px; border: 1px solid var(--line); border-radius: 17px; text-decoration: none; font-size: 13px; background: var(--chip); transition: color 200ms, border-color 200ms; }
    .links a:hover { color: var(--teal-t); border-color: var(--g3); }
    a.cta { position: relative; overflow: hidden; display: flex; justify-content: center; align-items: center; gap: 6px; min-height: 48px; border-radius: 16px; background: var(--grad); color: #fff; font-family: var(--head); font-weight: 700; text-decoration: none; letter-spacing: .03em;
      box-shadow: 0 14px 26px -16px rgba(12,66,72,.8); animation: rise 520ms var(--ease) both; transition: transform 300ms var(--spring); }
    a.cta::after { content: ""; position: absolute; inset: 0; background: linear-gradient(110deg, transparent 35%, rgba(255,255,255,.3) 50%, transparent 65%); transform: translateX(-120%); animation: shine 5s ease-in-out 1.5s infinite; }
    a.cta:hover { transform: translateY(-2px); }
    .fu, .chips { display: flex; flex-wrap: wrap; gap: 7px; }
    .fu { flex-direction: column; align-items: flex-start; }
    .chip { max-width: 100%; min-height: 36px; padding: 6px 14px; border: 1px solid rgba(46,152,151,.45); border-radius: 18px; background: var(--chip);
      color: var(--teal-t); font-size: 13px; text-align: left; line-height: 1.5; transition: background 220ms, transform 300ms var(--spring), box-shadow 300ms; animation: rise 420ms var(--ease) both; animation-delay: var(--d, 0ms); }
    .chip:hover { background: var(--card); transform: translateY(-2px); box-shadow: 0 10px 20px -14px rgba(12,66,72,.6); }
    .sug { display: flex; flex-wrap: wrap; gap: 7px; padding: 0 16px 10px; }

    /* 入力 */
    form { margin: 4px 14px 8px; display: flex; align-items: flex-end; gap: 8px; padding: 7px 7px 7px 14px; border: 1px solid var(--line); border-radius: 20px; background: var(--card);
      box-shadow: 0 10px 26px -20px rgba(12,66,72,.6); transition: border-color 220ms, box-shadow 220ms; }
    form:focus-within { border-color: var(--g3); box-shadow: 0 0 0 4px var(--focus), 0 10px 26px -20px rgba(12,66,72,.6); }
    textarea { flex: 1; min-width: 0; max-height: 140px; min-height: 38px; resize: none; border: 0; outline: 0; padding: 7px 0; background: none; font: inherit; color: var(--ink); line-height: 1.6; }
    textarea:focus-visible { outline: 0; } /* 入力欄の枠（form）が光るので、二重にしない */
    textarea::placeholder { color: var(--ink3); }
    .send { flex: none; width: 42px; height: 42px; border: 0; border-radius: 50%; background: var(--grad); color: #fff; display: grid; place-items: center; box-shadow: 0 8px 16px -8px rgba(12,66,72,.8); transition: transform 300ms var(--spring), opacity 200ms; }
    .send:hover:not(:disabled) { transform: scale(1.08) rotate(-6deg); }
    .send:disabled { opacity: .35; cursor: default; box-shadow: none; }
    .send svg { width: 19px; height: 19px; }
    .cnt { margin: -4px 18px 4px; text-align: right; font-size: 11px; color: var(--ink3); }
    .cnt[hidden] { display: none; }
    .ft { margin: 0; padding: 0 16px 12px; font-size: 11px; color: var(--ink3); line-height: 1.55; }

    @keyframes rise { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: none; } }
    @keyframes inL { from { opacity: 0; transform: translateX(-10px) translateY(6px); filter: blur(3px); } to { opacity: 1; transform: none; filter: none; } }
    @keyframes inR { from { opacity: 0; transform: translateX(10px) translateY(6px) scale(.97); } to { opacity: 1; transform: none; } }
    @keyframes pop { from { opacity: 0; transform: translateY(10px) scale(.92); } to { opacity: 1; transform: none; } }
    @keyframes ink { from { opacity: 0; filter: blur(4px); } to { opacity: 1; filter: none; } }
    @keyframes fabIn { from { opacity: 0; transform: translateY(22px) scale(.8); } to { opacity: 1; transform: none; } }
    @keyframes spin { to { transform: rotate(360deg); } }
    @keyframes shine { 0%, 70% { transform: translateX(-120%); } 100% { transform: translateX(120%); } }
    @keyframes float { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-2px); } }
    @keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(169,228,221,.7); } 100% { box-shadow: 0 0 0 18px rgba(169,228,221,0); } }
    @keyframes breathe { 0%, 100% { opacity: 1; } 50% { opacity: .45; } }
    @keyframes bounce { 0%, 80%, 100% { transform: translateY(0); opacity: .5; } 40% { transform: translateY(-6px); opacity: 1; } }
    @keyframes sheen { to { background-position: -200% 0; } }
    @keyframes aurora { from { background-position: 0% 30%; } to { background-position: 100% 70%; } }
    @keyframes drift1 { to { transform: translate(30%, -18%) scale(1.15); } }
    @keyframes drift2 { to { transform: translate(-28%, -22%) scale(1.1); } }
    .still *, .still *::before, .still *::after { animation: none !important; transition: none !important; }
  `;

  // 固定の図だけ（外からの文字は入れない）
  const SVG = {
    mark: '<svg viewBox="280 250 1500 1500" aria-hidden="true"><path fill="currentColor" d="M725 562H968L1198 1179L1449 466L1735 284L1326 1497H1073L848 867L613 1523L321 1709Z"/></svg>',
    close: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    reset: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4v4h4"/></svg>',
    grow: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/></svg>',
    shrink: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 10h-6V4M4 14h6v6M14 10l7-7M10 14l-7 7"/></svg>',
    send: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
    stop: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/></svg>',
    arrow: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
    prev: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 6l-6 6 6 6"/></svg>',
    next: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>',
    form: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/></svg>',
    tel: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2"/></svg>',
    mail: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/></svg>',
    flow: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="7" height="6" rx="1.5"/><rect x="14" y="14" width="7" height="6" rx="1.5"/><path d="M6.5 10v3a2 2 0 0 0 2 2H14M17.5 14v-3a2 2 0 0 0-2-2H10"/></svg>',
    chat: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h16v10H9l-5 4z"/><path d="M8 9h8M8 12h5"/></svg>',
    box: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/></svg>',
  };

  const host = document.createElement('div');
  host.id = 'soegi-chat';
  const root = host.attachShadow({ mode: 'open' });
  if ('adoptedStyleSheets' in root && typeof CSSStyleSheet === 'function' && 'replaceSync' in CSSStyleSheet.prototype) {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(CSS);
    root.adoptedStyleSheets = [sheet];
  } else {
    const st = document.createElement('style');
    st.textContent = CSS;
    root.append(st);
  }

  const el = (tag, attrs = {}, ...kids) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else if (v !== false && v != null) n.setAttribute(k, v === true ? '' : v);
    }
    for (const k of kids.flat()) if (k != null) n.append(k.nodeType ? k : document.createTextNode(String(k)));
    return n;
  };
  /** 固定の図を入れた要素（図は SVG の定数だけ） */
  const withIcon = (node, name, where = 'afterbegin') => { node.insertAdjacentHTML(where, SVG[name] || SVG.arrow); return node; };
  const avatar = () => withIcon(el('span', { class: 'av', 'aria-hidden': 'true' }), 'mark');
  const isOtherSite = (href) => { try { const u = new URL(href); return u.origin !== location.origin && !u.hostname.endsWith('withsoegi.jp'); } catch { return false; } };
  const targetOf = (href) => (/^(#|tel:|mailto:)/.test(href) ? null : '_top');
  const safeHref = (h) => (typeof h === 'string' && /^(https:\/\/|#|tel:|mailto:)/.test(h) ? h : '#');
  const linkAttrs = (h) => { const href = safeHref(h); return isOtherSite(href) ? { href, target: '_blank', rel: 'noopener' } : { href, target: targetOf(href) }; };
  const stagger = (n, i) => { n.style.setProperty('--i', String(i)); return n; };

  // ---- 部品 ----------------------------------------------------------------------------------
  const fab = el('button', { class: 'fab pulse', type: 'button', 'aria-expanded': 'false', 'aria-controls': 'soegi-chat-panel' },
    el('span', { class: 'shine', 'aria-hidden': 'true' }),
    withIcon(el('span', { class: 'mk' }, el('span', { class: 'dot', 'aria-hidden': 'true' })), 'mark'), '質問する');

  const nudgeText = el('button', { class: 'go', type: 'button' });
  const nudge = el('div', { class: 'nudge', hidden: true, role: 'status' }, nudgeText,
    el('button', { class: 'nx', type: 'button', 'aria-label': 'ひとことを閉じる', onclick: () => dismissNudge() }, '×'));
  nudgeText.addEventListener('click', () => { dismissNudge(); toggle(true); });

  const title = el('b', {});
  const log = el('div', { class: 'log', 'aria-live': 'off' });
  const live = el('div', { class: 'sr', 'aria-live': 'polite' });
  const sug = el('div', { class: 'sug' });
  const input = el('textarea', { rows: '1', maxlength: String(MAX), 'aria-label': '質問', placeholder: '質問を入力（何語でもどうぞ）', autocomplete: 'off', enterkeyhint: 'send' });
  const send = withIcon(el('button', { class: 'send', type: 'submit', 'aria-label': '送る' }), 'send');
  const cnt = el('div', { class: 'cnt', hidden: true, 'aria-hidden': 'true' });
  const form = el('form', { onsubmit: (e) => { e.preventDefault(); if (busy) stop(); else ask(input.value); } }, input, send);
  const expBtn = withIcon(el('button', { class: 'ib exp', type: 'button', 'aria-label': '大きく表示する', title: '大きく表示する', onclick: () => setBig(!wrap.classList.contains('big')) }), 'grow');
  const resetBtn = withIcon(el('button', { class: 'ib', type: 'button', 'aria-label': '新しく質問を始める', title: '新しく質問を始める', onclick: () => resetChat() }), 'reset');
  const closeBtn = withIcon(el('button', { class: 'ib', type: 'button', 'aria-label': '閉じる', onclick: () => toggle(false) }), 'close');
  const panel = el('div', { class: 'panel closed', id: 'soegi-chat-panel', role: 'dialog', 'aria-label': 'サイトの質問窓口', hidden: true },
    el('div', { class: 'bg', 'aria-hidden': 'true' }, el('i'), el('i')),
    el('div', { class: 'hd' }, avatar(), el('div', { class: 't' }, title, el('small', {}, 'サイトの内容からお答えします')), expBtn, resetBtn, closeBtn),
    log, live, sug, form, cnt,
    el('p', { class: 'ft' }, '名前や電話番号などは入力しないでください。自動の答えは間違えることがあります。会話はサーバーに保存せず、このタブを閉じると消えます。'));
  const wrap = el('div', { class: 'root' }, nudge, panel, fab);
  wrap.style.setProperty('--mo', `${mobileOffset}px`);
  root.append(wrap);
  fab.addEventListener('click', () => toggle(true));

  // ---- 配色（サイトのテーマに合わせる） ----------------------------------------------------
  const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
  function applyTheme() {
    const t = document.documentElement.getAttribute('data-theme');
    wrap.classList.toggle('dark', t === 'dark' || (t !== 'light' && darkQuery.matches));
    wrap.classList.toggle('still', reduceMotion.matches);
  }
  darkQuery.addEventListener?.('change', applyTheme);
  reduceMotion.addEventListener?.('change', applyTheme);
  new MutationObserver(applyTheme).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  applyTheme();

  // ---- タブの中の保存（使えなければ保存しないだけ） --------------------------------------------
  const store = {
    key: () => `nodus-chat:v1:${profile}`,
    load() { try { return JSON.parse(sessionStorage.getItem(this.key()) || 'null'); } catch { return null; } },
    save(state) { try { sessionStorage.setItem(this.key(), JSON.stringify(state)); } catch { /* なし */ } },
    seen(name) { try { return sessionStorage.getItem(`nodus-chat:${name}`) === '1'; } catch { return false; } },
    mark(name, on = true) { try { if (on) sessionStorage.setItem(`nodus-chat:${name}`, '1'); else sessionStorage.removeItem(`nodus-chat:${name}`); } catch { /* なし */ } },
  };
  let messages = []; // {role:'user'|'bot', text, data?}
  let isOpen = false;
  const persist = () => store.save({ messages: messages.slice(-KEEP), open: isOpen });

  function setBig(on) {
    wrap.classList.toggle('big', on);
    expBtn.replaceChildren();
    withIcon(expBtn, on ? 'shrink' : 'grow');
    const label = on ? '元の大きさに戻す' : '大きく表示する';
    expBtn.setAttribute('aria-label', label);
    expBtn.setAttribute('title', label);
    store.mark('big', on);
  }

  // ---- 開け閉め ------------------------------------------------------------------------------
  let closeTimer = 0;
  function toggle(open) {
    if (open === isOpen) return;
    isOpen = open;
    clearTimeout(closeTimer);
    fab.setAttribute('aria-expanded', String(open));
    if (open) {
      dismissNudge(true);
      ensureFonts();
      loadHome();
      panel.hidden = false;
      fab.hidden = true;
      requestAnimationFrame(() => requestAnimationFrame(() => panel.classList.remove('closed')));
      if (mobileQuery.matches) document.documentElement.style.overflow = 'hidden';
      setTimeout(() => input.focus(), reduceMotion.matches ? 0 : 160);
      if (messages.length) scrollEnd(true);
    } else {
      panel.classList.add('closed');
      document.documentElement.style.overflow = '';
      closeTimer = setTimeout(() => { panel.hidden = true; fab.hidden = false; fab.focus(); }, reduceMotion.matches ? 0 : 280);
    }
    persist();
  }
  panel.addEventListener('keydown', (e) => { if (e.key === 'Escape') toggle(false); });

  // ---- ひとこと（1つのタブで1回だけ。スマホでは出さない） --------------------------------------
  let nudgeTimer = 0;
  function scheduleNudge() {
    const info = pageInfo();
    if (!info || store.seen('nudged') || isOpen) return;
    nudgeTimer = setTimeout(() => {
      if (isOpen || mobileQuery.matches) return;
      nudgeText.textContent = info.nudge;
      nudge.hidden = false;
      store.mark('nudged');
    }, 9000);
  }
  function dismissNudge(quiet) {
    clearTimeout(nudgeTimer);
    nudge.hidden = true;
    if (!quiet) store.mark('nudged');
  }

  // ---- 最初の画面 ----------------------------------------------------------------------------
  const homes = {}; // profile → データ（取れなかったら null）
  let homeLoading = null;
  let renderLater = false; // 答えを出している途中に届いたら、出し終えてから描き直す
  function loadHome() {
    if (profile in homes || homeLoading) return homeLoading;
    const p = profile;
    homeLoading = fetch(`${BASE}/api/site-home?profile=${encodeURIComponent(p)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { homes[p] = d && d.ok ? d.data : null; })
      .catch(() => { homes[p] = null; })
      .finally(() => {
        homeLoading = null;
        if (p !== profile || !homes[p]) return;
        if (busy) renderLater = true; else render();
      });
    return homeLoading;
  }

  function artView(kind) {
    const a = el('div', { class: 'art', 'aria-hidden': 'true' });
    if (kind === 'receipt') a.append(el('div', { class: 'paper' }), el('div', { class: 'arrow' }), el('div', { class: 'sheet' }));
    else if (kind === 'timecard') {
      const bars = el('div', { class: 'bars' });
      for (const [w, c] of [['48%', '#A9E4DD'], ['62%', '#A9E4DD'], ['80%', '#FFD666'], ['94%', '#FF9B85']]) {
        const s = el('span');
        s.style.setProperty('--w', w);
        s.style.setProperty('--c', c);
        bars.append(s);
      }
      a.append(bars);
    } else if (kind === 'report') a.append(el('div', { class: 'chart' }));
    else if (kind === 'knowledge') a.append(el('div', { class: 'doc' }), el('div', { class: 'say' }));
    else if (kind === 'inn') {
      const spots = [['您好', '10%', '16%'], ['Hello', '40%', '38%'], ['안녕하세요', '14%', '60%']];
      for (const [t, l, top] of spots) {
        const b = el('div', { class: 'lang' }, t);
        b.style.left = l;
        b.style.top = top;
        a.append(b);
      }
      const r = el('div', { class: 'say' });
      r.style.top = '30%';
      a.append(r);
    }
    return a;
  }

  function showView(x) {
    const pic = el('div', { class: 'pic' });
    if (x.art) pic.append(artView(x.art));
    else if (x.img) pic.append(el('img', { src: safeHref(x.img), alt: '', loading: 'lazy', decoding: 'async', width: '1200', height: '750' }));
    if (x.tag) pic.append(el('span', { class: 'tag' }, x.tag));
    return el('a', { class: 'show', ...linkAttrs(x.href) }, pic, el('div', { class: 'bd' }, el('b', {}, x.title), x.sub ? el('small', {}, x.sub) : null));
  }

  function railWithNav(items, label) {
    const rail = el('div', { class: 'rail', tabindex: '0', role: 'region', 'aria-label': label }, items);
    const by = (dir) => () => rail.scrollBy({ left: dir * rail.clientWidth * 0.85, behavior: reduceMotion.matches ? 'auto' : 'smooth' });
    return [rail, el('div', { class: 'railnav' },
      withIcon(el('button', { type: 'button', 'aria-label': '前へ', onclick: by(-1) }), 'prev'),
      withIcon(el('button', { type: 'button', 'aria-label': '次へ', onclick: by(1) }), 'next'))];
  }

  function questionChips() {
    const info = pageInfo();
    const list = info ? info.suggest : (SUGGEST[profile] || []);
    return list.map((q, i) => {
      const b = el('button', { class: 'chip', type: 'button', onclick: () => ask(q) }, q);
      b.style.setProperty('--d', `${200 + i * 70}ms`);
      return b;
    });
  }

  function homeView(h) {
    let i = 0;
    const box = el('div', { class: 'home' });
    box.append(stagger(el('div', { class: 'hello' }, el('h2', {}, h.hello || 'こんにちは。'), el('p', {}, h.lead || '')), i++));
    if (Array.isArray(h.services) && h.services.length) {
      box.append(stagger(el('section', { class: 'sec' },
        el('h3', {}, h.services_title || ''),
        el('div', { class: 'svcs' }, h.services.map((s) => el('button', { class: 'svc', type: 'button', onclick: () => ask(s.ask || `${s.title}について教えて`) },
          withIcon(el('span', { class: 'ic', 'aria-hidden': 'true' }), s.icon),
          el('span', {},
            el('b', {}, s.title), el('span', { class: 'sub' }, s.sub || ''), el('span', { class: 'tx' }, s.text || ''),
            el('span', { class: 'foot' }, el('span', { class: 'price' }, s.price || ''), withIcon(el('span', { class: 'ask' }, '質問する'), 'arrow', 'beforeend')))))),
        h.services_note ? el('p', { class: 'note' }, h.services_note) : null), i++));
    }
    if (Array.isArray(h.showcase) && h.showcase.length) {
      box.append(stagger(el('section', { class: 'sec' },
        el('h3', {}, h.showcase_title || ''),
        ...railWithNav(h.showcase.map(showView), h.showcase_title || ''),
        h.showcase_note ? el('p', { class: 'note' }, h.showcase_note) : null), i++));
    }
    box.append(stagger(el('section', { class: 'sec' }, el('h3', {}, pageInfo() ? 'このページでよくあるご質問' : 'よくあるご質問'), el('div', { class: 'chips' }, questionChips())), i++));
    return box;
  }

  // ---- 会話の表示 ------------------------------------------------------------------------------
  const nearEnd = () => log.scrollHeight - log.scrollTop - log.clientHeight < 80;
  function scrollEnd(force) { if (force || nearEnd()) log.scrollTop = log.scrollHeight; }
  /** 答えが出そろったら、下に足したカードが見えるところまで送る。ただし答えの頭は画面の上に残す */
  function reveal(row) {
    const target = Math.min(log.scrollHeight - log.clientHeight, row.offsetTop - 12);
    if (target > log.scrollTop) log.scrollTo({ top: target, behavior: reduceMotion.matches ? 'auto' : 'smooth' });
  }

  function botRow(text) {
    const bub = el('div', { class: 'bub' }, text ?? '');
    const col = el('div', { class: 'col' }, bub);
    const row = el('div', { class: 'row b' }, avatar(), col);
    return { row, col, bub };
  }
  const userRow = (text) => el('div', { class: 'row u' }, el('div', { class: 'bub' }, text));

  function cardView(c) {
    const bd = el('div', { class: 'bd' });
    if (c.type === 'price' && Array.isArray(c.rows)) {
      bd.append(el('table', { class: 'pt' }, el('tbody', {}, c.rows.map((r, i) => stagger(el('tr', {}, el('td', {}, r.name), el('td', {}, r.price)), i)))));
    } else if (c.type === 'steps' && Array.isArray(c.steps)) {
      bd.append(el('ol', { class: 'steps' }, c.steps.map((s, i) => stagger(el('li', {}, el('div', {}, el('b', {}, s.label), el('span', {}, s.text))), i))));
    } else if (c.type === 'gallery' && Array.isArray(c.items)) {
      const track = el('div', { class: 'track', tabindex: '0', role: 'region', 'aria-label': c.title || '' }, c.items.map((it) => el('a', { class: 'tile', ...linkAttrs(it.href) },
        el('img', { src: safeHref(it.img), alt: '', loading: 'lazy', decoding: 'async', width: '1200', height: '750' }), el('b', {}, it.title), el('small', {}, it.sub))));
      const by = (dir) => () => track.scrollBy({ left: dir * track.clientWidth * 0.8, behavior: reduceMotion.matches ? 'auto' : 'smooth' });
      bd.append(track, el('div', { class: 'railnav' },
        withIcon(el('button', { type: 'button', 'aria-label': '前の見本', onclick: by(-1) }), 'prev'),
        withIcon(el('button', { type: 'button', 'aria-label': '次の見本', onclick: by(1) }), 'next')));
    } else if (c.type === 'contact' && Array.isArray(c.items)) {
      bd.append(el('div', { class: 'acts' }, c.items.map((it, i) => withIcon(el('a', { ...linkAttrs(it.href), class: i === 0 ? 'primary' : null }, it.label), it.kind))));
    } else {
      return null;
    }
    if (c.note) bd.append(el('p', { class: 'note' }, c.note));
    if (c.link) bd.append(withIcon(el('a', { class: 'more', ...linkAttrs(c.link.href) }, c.link.label), 'arrow', 'beforeend'));
    return el('div', { class: 'card' }, el('h4', {}, c.title || ''), bd);
  }

  /** 答えの文のあとに出すもの（カード・リンク・相談の案内・次の質問）。新しい答えでは少しずつずらして出す */
  function extras(col, a, animate) {
    let i = 0;
    const add = (n) => { if (!n) return; if (animate) n.style.animationDelay = `${i * 110}ms`; i += 1; col.append(n); };
    for (const c of a.cards || []) add(cardView(c));
    const links = el('div', { class: 'links' }, (a.links || []).map((l) => withIcon(el('a', linkAttrs(l.href), l.label), 'arrow', 'beforeend')));
    if (links.childElementCount) add(links);
    if (a.consult) add(withIcon(el('a', { class: 'cta', ...linkAttrs(a.consult.href) }, a.consult.label), 'arrow', 'beforeend'));
    if (a.followups && a.followups.length) add(el('div', { class: 'fu' }, a.followups.map((q, k) => { const b = el('button', { class: 'chip', type: 'button', onclick: () => ask(q) }, q); b.style.setProperty('--d', `${k * 70}ms`); return b; })));
  }

  function render() {
    const h = homes[profile];
    log.replaceChildren();
    sug.replaceChildren();
    if (h) log.append(homeView(h));
    else {
      log.append(botRow(GREET[profile] || '').row);
      if (!messages.length) sug.replaceChildren(...questionChips());
    }
    for (const m of messages) {
      if (m.role === 'user') { log.append(userRow(m.text)); continue; }
      const r = botRow(m.text);
      if (m.data) extras(r.col, m.data, false);
      log.append(r.row);
    }
    // 次の質問の候補は、最後の答えのものだけ残す
    [...log.querySelectorAll('.fu')].slice(0, -1).forEach((n) => n.remove());
    if (messages.length) {
      log.querySelectorAll('.row, .home > *').forEach((n) => { n.style.animation = 'none'; });
      scrollEnd(true);
    }
  }

  // ---- 文字を滑らかに出す ----------------------------------------------------------------------
  /** 届いた文字を少しずつ、にじむように表示する。まとめて届いても、読みやすい速さにならす */
  function typer(bub) {
    let target = '';
    let shown = 0;
    let raf = 0;
    let closing = false;
    let resolveDone;
    const finished = new Promise((r) => { resolveDone = r; });
    const base = document.createTextNode('');
    let fresh = null; // いま出てきたところだけ、にじませる
    const flush = () => { if (fresh) { base.data += fresh.textContent; fresh.remove(); fresh = null; } };
    bub.replaceChildren(base);
    const tick = () => {
      raf = 0;
      const next = reduceMotion.matches ? target.length : Math.min(target.length, shown + Math.max(1, Math.ceil((target.length - shown) / 9)));
      if (next > shown) {
        flush();
        fresh = el('span', { class: 'ink' }, target.slice(shown, next));
        bub.append(fresh);
        shown = next;
        scrollEnd(false);
      }
      if (shown < target.length) raf = requestAnimationFrame(tick);
      else if (closing) { flush(); bub.classList.remove('caret'); resolveDone(); }
    };
    const kick = () => { if (!raf) raf = requestAnimationFrame(tick); };
    return {
      push(text) { target += text; kick(); },
      /** 確定の文。流れてきた文の続きでなければ、最初から出し直す */
      set(text) {
        if (!text.startsWith(target.slice(0, shown))) { flush(); base.data = ''; shown = 0; }
        target = text;
        kick();
      },
      end() { closing = true; kick(); return finished; },
      cut() { if (raf) cancelAnimationFrame(raf); raf = 0; flush(); target = target.slice(0, shown); bub.classList.remove('caret'); resolveDone(); },
      get text() { return target.slice(0, shown); },
    };
  }

  // ---- 質問する ------------------------------------------------------------------------------
  let busy = false;
  let controller = null;

  function setBusy(b) {
    busy = b;
    send.replaceChildren();
    withIcon(send, b ? 'stop' : 'send');
    send.setAttribute('aria-label', b ? '答えを止める' : '送る');
    send.disabled = !b && !input.value.trim();
  }
  function stop() { if (controller) controller.abort(); }

  const historyForServer = () => messages.filter((m) => m.text).slice(-6).map((m) => ({ role: m.role, text: m.text }));
  const requestBody = (q, prior) => JSON.stringify({ profile, message: q, history: prior, page: location.pathname });

  /** 少しずつ受け取る。使えないとき（古いサーバーなど）は null を返し、まとめて受け取る方に回す */
  async function askStream(q, prior, onText, signal) {
    const res = await fetch(`${BASE}/api/site-chat-stream`, { method: 'POST', headers: { 'content-type': 'application/json' }, signal, body: requestBody(q, prior) });
    if (res.status === 404 || res.status === 405) return null;
    if (!(res.headers.get('content-type') || '').includes('text/event-stream') || !res.body) {
      const data = await res.json().catch(() => null);
      throw new Error((data && data.error) || '答えを出せませんでした。時間をおいてお試しください');
    }
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    let result = null;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const block = buf.slice(0, i);
        buf = buf.slice(i + 2);
        if (!block.startsWith('data: ')) continue;
        let ev;
        try { ev = JSON.parse(block.slice(6)); } catch { continue; }
        if (ev.t === 'text' && typeof ev.v === 'string') onText(ev.v);
        else if (ev.t === 'done') result = ev.data;
        else if (ev.t === 'error') throw new Error(ev.error || '答えを出せませんでした');
      }
    }
    if (!result) throw new Error('通信が途中で切れました。もう一度お試しください');
    return result;
  }

  async function askOnce(q, prior, signal) {
    const res = await fetch(`${BASE}/api/site-chat`, { method: 'POST', headers: { 'content-type': 'application/json' }, signal, body: requestBody(q, prior) });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || !data.ok) throw new Error((data && data.error) || '答えを出せませんでした。時間をおいてお試しください');
    return data.data;
  }

  async function ask(text) {
    const q = String(text || '').trim();
    if (!q || busy) return;
    if (!isOpen) toggle(true);
    if (q.length > MAX) {
      log.append(el('div', { class: 'row b' }, avatar(), el('div', { class: 'col' }, el('div', { class: 'bub e' }, `${MAX}文字までにしてください`))));
      scrollEnd(true);
      return;
    }
    const prior = historyForServer();
    input.value = '';
    resize();
    sug.replaceChildren();
    log.querySelectorAll('.fu').forEach((n) => n.remove()); // 前の答えの「次の質問」は片づける
    const u = userRow(q);
    log.append(u);
    messages.push({ role: 'user', text: q });
    persist();

    const r = botRow('');
    const dots = el('div', { class: 'bub typing', role: 'img', 'aria-label': '答えを準備しています' },
      el('span', { class: 'dots', 'aria-hidden': 'true' }, el('i'), el('i'), el('i')), el('span', { 'aria-hidden': 'true' }, '答えを準備しています'));
    r.bub.replaceWith(dots);
    log.append(r.row);
    requestAnimationFrame(() => reveal(u));

    controller = new AbortController();
    setBusy(true);
    const t = typer(r.bub);
    let started = false;
    const begin = () => { if (!started) { started = true; dots.replaceWith(r.bub); r.bub.classList.add('caret'); } };
    try {
      let a = await askStream(q, prior, (v) => { begin(); t.push(v); }, controller.signal);
      if (a === null) a = await askOnce(q, prior, controller.signal);
      begin();
      t.set(a.answer); // 確定の答え（流れてきた文と同じ。答えられないときは決まった文）
      await t.end();
      extras(r.col, a, true);
      requestAnimationFrame(() => reveal(r.row));
      messages.push({ role: 'bot', text: a.answer, data: { cards: a.cards || [], links: a.links || [], consult: a.consult || null, followups: a.followups || [] } });
      live.textContent = a.answer;
      window.dispatchEvent(new CustomEvent('soegi-chat:answer', { detail: { profile, category: a.category, found: a.found, language: a.language } }));
    } catch (e) {
      begin();
      t.cut();
      if (e && e.name === 'AbortError') {
        if (t.text) {
          r.bub.append(el('span', { class: 'stop' }, '（ここで止めました）'));
          messages.push({ role: 'bot', text: t.text });
        } else {
          r.row.remove();
        }
      } else {
        // 通信そのものの失敗（英語のメッセージ）はそのまま見せない
        r.bub.textContent = e && e.message && /[^\x00-\x7F]/.test(e.message) ? e.message : '通信できませんでした。時間をおいてお試しください';
        r.bub.classList.add('e');
        scrollEnd(true);
      }
    } finally {
      controller = null;
      setBusy(false);
      persist();
      if (renderLater) { renderLater = false; render(); }
    }
  }

  function resetChat() {
    if (busy) stop();
    messages = [];
    persist();
    render();
    log.scrollTop = 0;
    input.focus();
  }

  // ---- 入力欄 ------------------------------------------------------------------------------
  function resize() {
    input.style.height = 'auto';
    input.style.height = `${Math.min(input.scrollHeight, 140)}px`;
    const n = input.value.length;
    cnt.hidden = n < MAX - 50;
    cnt.textContent = `${n} / ${MAX}`;
    if (!busy) send.disabled = !input.value.trim();
  }
  input.addEventListener('input', resize);
  input.addEventListener('keydown', (e) => {
    // 日本語の変換を確定する Enter では送らない。Shift+Enter は改行
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      if (!busy) ask(input.value);
    }
  });

  // ---- 始める ------------------------------------------------------------------------------
  function setProfile(p) {
    if (busy) stop();
    profile = p;
    title.textContent = NAMES[p] || '';
    const saved = store.load();
    messages = Array.isArray(saved?.messages) ? saved.messages.filter((m) => m && (m.role === 'user' || m.role === 'bot') && typeof m.text === 'string') : [];
    render();
    resize();
    if (isOpen) loadHome();
  }

  setProfile(profile);
  if (store.seen('big') && !mobileQuery.matches) setBig(true);
  if (store.seen('fab')) fab.classList.remove('pulse'); else store.mark('fab');
  const mount = () => {
    document.body.append(host);
    // ページを移る前に開いていたら、開いたまま（スマホは画面を覆うので開かない）
    if (store.load()?.open && !mobileQuery.matches) toggle(true);
    else scheduleNudge();
    // 開いたときに最初の画面がすぐ出るよう、少し待ってから読んでおく
    setTimeout(() => loadHome(), 1500);
  };
  if (document.body) mount(); else document.addEventListener('DOMContentLoaded', mount);
  window.SoegiChat = { open: () => toggle(true), close: () => toggle(false), setProfile, ask };
})();
