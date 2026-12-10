/* Nodus Consulting サイトのチャットボット（埋め込み用）
 * 使い方：サイトの </body> の前に1行貼る
 *   <script src="https://demo.withsoegi.jp/widget/chat.js" data-profile="soegi" data-mobile-offset="76" defer></script>
 *   data-mobile-offset：スマホ幅（640px未満）で、画面下に固定のバーがあるときに上へずらす高さ（px）
 * - サイトのCSSと混ざらないよう Shadow DOM の中に作る。スタイルは CSSOM で入れる（CSPの style-src に引っかからない）
 * - 答えはサーバーで「サイトの内容だけ」「決めたリンク・カードだけ」に絞ってから返す。画面は textContent だけで組み立てる
 * - 答えは少しずつ受け取って表示する（/api/site-chat-stream）。使えないときは、まとめて受け取る（/api/site-chat）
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

  // ---- 見た目 ------------------------------------------------------------------------------
  // color-mix() が使えないブラウザ向けに、同じ場所へ先に固定の色を書いておく
  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; }
    .root {
      --teal: #1A6D73; --teal-h: #14565B; --teal-t: #1A6D73; --soft: #DCF0F0; --soft-ink: #104A4F;
      --ink: #1B2428; --ink2: #44525A; --ink3: #5A676E; --line: #D5DDDF; --line2: #E6ECED;
      --surface: #FFFFFF; --sunk: #EEF2F1; --focus: rgba(26,109,115,.5); --err: #FBEFF1;
      --shadow: 0 1px 2px rgba(29,35,39,.06), 0 24px 48px -18px rgba(29,35,39,.38);
      --mo: 0px; --ease: cubic-bezier(.22,.8,.24,1);
      position: fixed; right: 16px; bottom: 16px; z-index: 2147483000;
      font-family: "BIZ UDPGothic", "Hiragino Kaku Gothic ProN", "Yu Gothic", "YuGothic", Meiryo, sans-serif;
      color: var(--ink); font-size: 15px; line-height: 1.75; -webkit-font-smoothing: antialiased;
    }
    .root.dark {
      --teal: #1B767D; --teal-h: #18686E; --teal-t: #5CC2C8; --soft: #17302F; --soft-ink: #CFEFF0;
      --ink: #E7ECEE; --ink2: #BAC3C8; --ink3: #98A3A9; --line: #313A3F; --line2: #262D31;
      --surface: #1A1F22; --sunk: #20262A; --focus: rgba(92,194,200,.55); --err: #3A1F25;
      --shadow: 0 1px 2px rgba(0,0,0,.3), 0 24px 48px -16px rgba(0,0,0,.7);
    }
    @media (max-width: 639.98px) { .root { bottom: calc(16px + var(--mo) + env(safe-area-inset-bottom, 0px)); right: 12px; } }
    button { font: inherit; cursor: pointer; color: inherit; }
    a { color: inherit; }
    svg { display: block; }
    :focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
    .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }

    /* 呼び出しボタン */
    .fab { position: relative; display: flex; align-items: center; gap: 10px; min-height: 54px; padding: 8px 20px 8px 10px; border: 0; border-radius: 28px;
      background: var(--teal); color: #fff; font-weight: 700; letter-spacing: .02em; box-shadow: 0 10px 28px -10px rgba(16,74,79,.6);
      transition: transform 220ms var(--ease), background 220ms, box-shadow 220ms; animation: fabIn 600ms var(--ease) both; }
    .fab:hover { background: var(--teal-h); transform: translateY(-2px); box-shadow: 0 14px 32px -10px rgba(16,74,79,.7); }
    .fab .mk { width: 36px; height: 36px; border-radius: 50%; background: rgba(255,255,255,.16); display: grid; place-items: center; }
    .fab .mk svg { width: 20px; height: 20px; }
    .fab.pulse::after { content: ""; position: absolute; inset: 0; border-radius: inherit; animation: pulse 2.4s ease-out 1.2s 2; pointer-events: none; }
    .fab[hidden] { display: none; }

    /* ひとこと（しばらく見ていたら、そっと出す） */
    .nudge { position: absolute; right: 0; bottom: 66px; width: max-content; max-width: 320px; display: flex; align-items: flex-start; gap: 6px;
      padding: 10px 8px 10px 14px; background: var(--surface); color: var(--ink); border: 1px solid var(--line); border-radius: 14px 14px 4px 14px;
      box-shadow: var(--shadow); font-size: 14px; line-height: 1.6; animation: rise 420ms var(--ease) both; }
    .nudge[hidden] { display: none; }
    .nudge .go { border: 0; background: none; padding: 0; text-align: left; flex: 1; font-size: 14px; line-height: 1.6; }
    .nudge .nx { border: 0; background: none; color: var(--ink3); width: 28px; height: 28px; border-radius: 8px; font-size: 18px; line-height: 1; flex: none; }
    .nudge .nx:hover { background: var(--sunk); }

    /* 窓 */
    .panel { position: absolute; right: 0; bottom: 0; width: min(400px, calc(100vw - 24px)); height: min(640px, calc(100vh - 32px - var(--mo)));
      display: flex; flex-direction: column; overflow: hidden; background: var(--surface); border: 1px solid var(--line); border-radius: 18px; box-shadow: var(--shadow);
      transform-origin: 100% 100%; transition: opacity 220ms var(--ease), transform 260ms var(--ease); }
    .panel.closed { opacity: 0; transform: translateY(12px) scale(.96); pointer-events: none; }
    .panel[hidden] { display: none; }
    @media (max-width: 639.98px) {
      .panel { position: fixed; inset: 0; width: 100vw; height: 100vh; height: 100dvh; border-radius: 0; border: 0; transform-origin: 50% 100%; }
      .panel.closed { transform: translateY(24px); }
    }
    .hd { display: flex; align-items: center; gap: 10px; padding: 12px 10px 12px 14px; border-bottom: 1px solid var(--line2);
      background: var(--soft); background: linear-gradient(180deg, var(--soft), var(--surface)); }
    .av { flex: none; width: 36px; height: 36px; border-radius: 50%; background: var(--teal); color: #fff; display: grid; place-items: center; }
    .av svg { width: 20px; height: 20px; }
    .hd .t { min-width: 0; flex: 1; }
    .hd b { display: block; font-size: 15px; line-height: 1.4; }
    .hd small { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--ink2); line-height: 1.4; }
    .hd small::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: #2E7652; box-shadow: 0 0 0 3px rgba(46,118,82,.18); }
    .ib { flex: none; width: 40px; height: 40px; border: 0; border-radius: 10px; background: none; color: var(--ink2); display: grid; place-items: center; }
    .ib:hover { background: var(--sunk); }
    .ib svg { width: 20px; height: 20px; }

    /* 会話 */
    .log { position: relative; /* 発言の位置（offsetTop）を、この中で測るため */ flex: 1; overflow-y: auto; overscroll-behavior: contain; padding: 16px 14px 8px; display: flex; flex-direction: column; gap: 14px; }
    .row { display: flex; gap: 8px; align-items: flex-end; animation: rise 320ms var(--ease) both; }
    .row.u { justify-content: flex-end; }
    .row.b .av { width: 28px; height: 28px; align-self: flex-start; }
    .row.b .av svg { width: 16px; height: 16px; }
    .col { min-width: 0; max-width: calc(100% - 36px); display: flex; flex-direction: column; gap: 8px; }
    .bub { padding: 9px 13px; border-radius: 16px; white-space: pre-wrap; word-break: break-word; overflow-wrap: anywhere; }
    .row.u .bub { max-width: 85%; background: var(--teal); color: #fff; border-bottom-right-radius: 4px; }
    .row.b .bub { background: var(--sunk); border: 1px solid var(--line2); border-top-left-radius: 4px; }
    .row.b .bub.e { background: var(--err); border-color: #E3B5BE; }
    .bub .stop { display: block; margin-top: 4px; font-size: 12px; color: var(--ink3); }
    .caret::after { content: ""; display: inline-block; width: 2px; height: 1.05em; margin-left: 2px; vertical-align: -2px; background: var(--teal-t); animation: blink 1s steps(1) infinite; }
    .row.b .typing { display: inline-flex; gap: 5px; padding: 14px 16px; align-self: flex-start; }
    .typing i { width: 7px; height: 7px; border-radius: 50%; background: var(--ink3); animation: bounce 1.2s var(--ease) infinite; }
    .typing i:nth-child(2) { animation-delay: .15s; } .typing i:nth-child(3) { animation-delay: .3s; }

    /* カード */
    .card { border: 1px solid var(--line); border-radius: 14px; background: var(--surface); overflow: hidden; animation: rise 420ms var(--ease) both; }
    .card h4 { margin: 0; padding: 9px 14px; font-size: 13px; letter-spacing: .04em; color: var(--soft-ink); background: var(--soft); }
    .card .bd { padding: 10px 14px 12px; }
    .card .note { margin: 8px 0 0; font-size: 12px; color: var(--ink3); line-height: 1.6; }
    .card a.more { display: inline-flex; align-items: center; gap: 4px; margin-top: 8px; font-size: 13px; font-weight: 700; color: var(--teal-t); text-decoration: none; }
    .card a.more:hover { text-decoration: underline; }
    .card a.more svg, .links a svg, a.cta svg { width: 14px; height: 14px; }
    .pt { width: 100%; border-collapse: collapse; font-size: 13px; }
    .pt td { padding: 7px 0; border-bottom: 1px dashed var(--line); vertical-align: top; line-height: 1.6; }
    .pt tr:last-child td { border-bottom: 0; }
    .pt td + td { padding-left: 10px; text-align: right; font-weight: 700; white-space: nowrap; color: var(--teal-t); }
    .steps { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; counter-reset: s; }
    .steps li { display: grid; grid-template-columns: 26px 1fr; gap: 10px; align-items: start; position: relative; }
    .steps li::before { counter-increment: s; content: counter(s); width: 26px; height: 26px; border-radius: 50%; background: var(--teal); color: #fff; display: grid; place-items: center; font-size: 13px; font-weight: 700; line-height: 1; }
    .steps li:not(:last-child)::after { content: ""; position: absolute; left: 12px; top: 30px; bottom: -10px; width: 2px; background: var(--line); }
    .steps b { display: block; font-size: 14px; line-height: 1.5; }
    .steps span { display: block; font-size: 12.5px; color: var(--ink2); line-height: 1.6; }
    .track { display: flex; gap: 10px; overflow-x: auto; scroll-snap-type: x mandatory; padding: 2px 2px 8px; scrollbar-width: thin; }
    .tile { flex: 0 0 74%; scroll-snap-align: start; text-decoration: none; border: 1px solid var(--line2); border-radius: 12px; overflow: hidden; background: var(--sunk); transition: transform 220ms var(--ease), border-color 220ms; }
    .tile:hover { transform: translateY(-2px); border-color: var(--teal-t); }
    .tile img { display: block; width: 100%; height: auto; aspect-ratio: 16 / 10; object-fit: cover; background: var(--line2); }
    .tile b { display: block; padding: 8px 10px 0; font-size: 13px; line-height: 1.5; }
    .tile small { display: block; padding: 0 10px 9px; font-size: 12px; color: var(--ink2); line-height: 1.5; }
    .nav { display: flex; justify-content: flex-end; gap: 6px; }
    .nav button { width: 32px; height: 32px; border-radius: 50%; border: 1px solid var(--line); background: var(--surface); display: grid; place-items: center; }
    .nav button:hover { border-color: var(--teal-t); color: var(--teal-t); }
    .nav svg { width: 16px; height: 16px; }
    .acts { display: grid; gap: 8px; }
    .acts a { display: flex; align-items: center; gap: 10px; min-height: 44px; padding: 6px 12px; border: 1px solid var(--line); border-radius: 12px; text-decoration: none; font-size: 14px; transition: border-color 220ms, background 220ms; }
    .acts a:hover { border-color: var(--teal-t); background: var(--soft); }
    .acts a.primary { background: var(--teal); border-color: var(--teal); color: #fff; font-weight: 700; }
    .acts a.primary:hover { background: var(--teal-h); }
    .acts svg { width: 18px; height: 18px; flex: none; }

    /* リンク・相談の案内・次の質問 */
    .links { display: flex; flex-wrap: wrap; gap: 6px; }
    .links a { display: inline-flex; align-items: center; gap: 4px; min-height: 34px; padding: 3px 12px; border: 1px solid var(--line); border-radius: 17px; text-decoration: none; font-size: 13px; background: var(--surface); transition: border-color 220ms, color 220ms; }
    .links a:hover { border-color: var(--teal-t); color: var(--teal-t); }
    a.cta { display: flex; justify-content: center; align-items: center; gap: 6px; min-height: 44px; border-radius: 12px; background: var(--teal); color: #fff; font-weight: 700; text-decoration: none; animation: rise 420ms var(--ease) both; }
    a.cta:hover { background: var(--teal-h); }
    .fu { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; }
    .chip { max-width: 100%; min-height: 34px; padding: 5px 12px; border: 1px solid var(--teal-t); border-radius: 17px; background: var(--surface);
      color: var(--teal-t); font-size: 13px; text-align: left; line-height: 1.5; transition: background 220ms, transform 220ms var(--ease); animation: rise 360ms var(--ease) both; animation-delay: var(--d, 0ms); }
    .chip:hover { background: var(--soft); transform: translateX(2px); }
    .sug { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 14px 10px; }

    /* 入力 */
    form { margin: 0 12px 8px; display: flex; align-items: flex-end; gap: 6px; padding: 6px 6px 6px 12px; border: 1px solid var(--line); border-radius: 16px; background: var(--surface); transition: border-color 220ms, box-shadow 220ms; }
    form:focus-within { border-color: var(--teal-t); box-shadow: 0 0 0 3px var(--focus); }
    textarea { flex: 1; min-width: 0; max-height: 120px; min-height: 36px; resize: none; border: 0; outline: 0; padding: 6px 0; background: none; font: inherit; color: var(--ink); line-height: 1.6; }
    textarea:focus-visible { outline: 0; } /* 入力欄の枠（form）が光るので、二重にしない */
    textarea::placeholder { color: var(--ink3); }
    .send { flex: none; width: 40px; height: 40px; border: 0; border-radius: 12px; background: var(--teal); color: #fff; display: grid; place-items: center; transition: background 220ms, transform 220ms var(--ease); }
    .send:hover:not(:disabled) { background: var(--teal-h); transform: translateY(-1px); }
    .send:disabled { opacity: .4; cursor: default; }
    .send svg { width: 18px; height: 18px; }
    .cnt { margin: -4px 16px 4px; text-align: right; font-size: 11px; color: var(--ink3); }
    .cnt[hidden] { display: none; }
    .ft { margin: 0; padding: 0 14px 10px; font-size: 11px; color: var(--ink3); line-height: 1.5; }

    @keyframes rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
    @keyframes fabIn { from { opacity: 0; transform: translateY(16px) scale(.9); } to { opacity: 1; transform: none; } }
    @keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(26,109,115,.45); } 100% { box-shadow: 0 0 0 16px rgba(26,109,115,0); } }
    @keyframes bounce { 0%, 80%, 100% { transform: translateY(0); opacity: .45; } 40% { transform: translateY(-5px); opacity: 1; } }
    @keyframes blink { 50% { opacity: 0; } }
    .still *, .still *::before, .still *::after { animation: none !important; transition: none !important; }
  `;

  // 固定の図だけ（外からの文字は入れない）
  const SVG = {
    mark: '<svg viewBox="280 250 1500 1500" aria-hidden="true"><path fill="currentColor" d="M725 562H968L1198 1179L1449 466L1735 284L1326 1497H1073L848 867L613 1523L321 1709Z"/></svg>',
    close: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    reset: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4v4h4"/></svg>',
    send: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
    stop: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/></svg>',
    arrow: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
    prev: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 6l-6 6 6 6"/></svg>',
    next: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>',
    form: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/></svg>',
    tel: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2"/></svg>',
    mail: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/></svg>',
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
  const withIcon = (node, name, where = 'afterbegin') => { node.insertAdjacentHTML(where, SVG[name]); return node; };
  const avatar = () => withIcon(el('span', { class: 'av', 'aria-hidden': 'true' }), 'mark');
  const targetOf = (href) => (/^(#|tel:|mailto:)/.test(href) ? null : '_top');
  const safeHref = (h) => (typeof h === 'string' && /^(https:\/\/|#|tel:|mailto:)/.test(h) ? h : '#');

  // ---- 部品 ----------------------------------------------------------------------------------
  const fab = el('button', { class: 'fab pulse', type: 'button', 'aria-expanded': 'false', 'aria-controls': 'soegi-chat-panel' },
    withIcon(el('span', { class: 'mk' }), 'mark'), '質問する');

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
  const resetBtn = withIcon(el('button', { class: 'ib', type: 'button', 'aria-label': '新しく質問を始める', title: '新しく質問を始める', onclick: () => resetChat() }), 'reset');
  const closeBtn = withIcon(el('button', { class: 'ib', type: 'button', 'aria-label': '閉じる', onclick: () => toggle(false) }), 'close');
  const panel = el('div', { class: 'panel closed', id: 'soegi-chat-panel', role: 'dialog', 'aria-label': 'サイトの質問窓口', hidden: true },
    el('div', { class: 'hd' }, avatar(), el('div', { class: 't' }, title, el('small', {}, 'サイトの内容から、すぐにお答えします')), resetBtn, closeBtn),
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
    mark(name) { try { sessionStorage.setItem(`nodus-chat:${name}`, '1'); } catch { /* なし */ } },
  };
  let messages = []; // {role:'user'|'bot', text, data?}
  let isOpen = false;
  const persist = () => store.save({ messages: messages.slice(-KEEP), open: isOpen });

  // ---- 開け閉め ------------------------------------------------------------------------------
  let closeTimer = 0;
  function toggle(open) {
    if (open === isOpen) return;
    isOpen = open;
    clearTimeout(closeTimer);
    fab.setAttribute('aria-expanded', String(open));
    if (open) {
      dismissNudge(true);
      panel.hidden = false;
      fab.hidden = true;
      requestAnimationFrame(() => requestAnimationFrame(() => panel.classList.remove('closed')));
      if (mobileQuery.matches) document.documentElement.style.overflow = 'hidden';
      setTimeout(() => input.focus(), reduceMotion.matches ? 0 : 120);
      scrollEnd(true);
    } else {
      panel.classList.add('closed');
      document.documentElement.style.overflow = '';
      closeTimer = setTimeout(() => { panel.hidden = true; fab.hidden = false; fab.focus(); }, reduceMotion.matches ? 0 : 240);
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

  function showSuggestions() {
    const info = pageInfo();
    const list = info ? info.suggest : (SUGGEST[profile] || []);
    sug.replaceChildren(...list.map((q, i) => {
      const b = el('button', { class: 'chip', type: 'button', onclick: () => ask(q) }, q);
      b.style.setProperty('--d', `${120 + i * 70}ms`);
      return b;
    }));
  }

  function cardView(c) {
    const bd = el('div', { class: 'bd' });
    if (c.type === 'price' && Array.isArray(c.rows)) {
      bd.append(el('table', { class: 'pt' }, el('tbody', {}, c.rows.map((r) => el('tr', {}, el('td', {}, r.name), el('td', {}, r.price))))));
    } else if (c.type === 'steps' && Array.isArray(c.steps)) {
      bd.append(el('ol', { class: 'steps' }, c.steps.map((s) => el('li', {}, el('div', {}, el('b', {}, s.label), el('span', {}, s.text))))));
    } else if (c.type === 'gallery' && Array.isArray(c.items)) {
      const track = el('div', { class: 'track', tabindex: '0', role: 'region', 'aria-label': c.title || '' }, c.items.map((it) => el('a', { class: 'tile', href: safeHref(it.href), target: targetOf(safeHref(it.href)) },
        el('img', { src: safeHref(it.img), alt: '', loading: 'lazy', decoding: 'async', width: '1200', height: '750' }), el('b', {}, it.title), el('small', {}, it.sub))));
      const by = (dir) => () => track.scrollBy({ left: dir * track.clientWidth * 0.8, behavior: reduceMotion.matches ? 'auto' : 'smooth' });
      bd.append(track, el('div', { class: 'nav' },
        withIcon(el('button', { type: 'button', 'aria-label': '前の見本', onclick: by(-1) }), 'prev'),
        withIcon(el('button', { type: 'button', 'aria-label': '次の見本', onclick: by(1) }), 'next')));
    } else if (c.type === 'contact' && Array.isArray(c.items)) {
      bd.append(el('div', { class: 'acts' }, c.items.map((it, i) => withIcon(
        el('a', { href: safeHref(it.href), target: targetOf(safeHref(it.href)), class: i === 0 ? 'primary' : null }, it.label), SVG[it.kind] ? it.kind : 'arrow'))));
    } else {
      return null;
    }
    if (c.note) bd.append(el('p', { class: 'note' }, c.note));
    if (c.link) bd.append(withIcon(el('a', { class: 'more', href: safeHref(c.link.href), target: targetOf(safeHref(c.link.href)) }, c.link.label), 'arrow', 'beforeend'));
    return el('div', { class: 'card' }, el('h4', {}, c.title || ''), bd);
  }

  /** 答えの文のあとに出すもの（カード・リンク・相談の案内・次の質問）。新しい答えでは少しずつずらして出す */
  function extras(col, a, animate) {
    let i = 0;
    const add = (n) => { if (!n) return; if (animate) n.style.animationDelay = `${i * 90}ms`; i += 1; col.append(n); };
    for (const c of a.cards || []) add(cardView(c));
    const links = el('div', { class: 'links' }, (a.links || []).map((l) => withIcon(el('a', { href: safeHref(l.href), target: targetOf(safeHref(l.href)) }, l.label), 'arrow', 'beforeend')));
    if (links.childElementCount) add(links);
    if (a.consult) add(withIcon(el('a', { class: 'cta', href: safeHref(a.consult.href), target: targetOf(safeHref(a.consult.href)) }, a.consult.label), 'arrow', 'beforeend'));
    if (a.followups && a.followups.length) add(el('div', { class: 'fu' }, a.followups.map((q) => el('button', { class: 'chip', type: 'button', onclick: () => ask(q) }, q))));
  }

  function render() {
    log.replaceChildren(botRow(GREET[profile] || '').row);
    if (!messages.length) { showSuggestions(); return; }
    sug.replaceChildren();
    for (const m of messages) {
      if (m.role === 'user') { log.append(userRow(m.text)); continue; }
      const r = botRow(m.text);
      if (m.data) extras(r.col, m.data, false);
      log.append(r.row);
    }
    // 次の質問の候補は、最後の答えのものだけ残す
    [...log.querySelectorAll('.fu')].slice(0, -1).forEach((n) => n.remove());
    log.querySelectorAll('.row').forEach((n) => { n.style.animation = 'none'; });
  }

  // ---- 文字を滑らかに出す ----------------------------------------------------------------------
  /** 届いた文字を少しずつ表示する。まとめて届いても、読みやすい速さにならす */
  function typer(bub) {
    let shown = '';
    let target = '';
    let raf = 0;
    let closing = false;
    let resolveDone;
    const finished = new Promise((r) => { resolveDone = r; });
    const tick = () => {
      raf = 0;
      if (reduceMotion.matches) shown = target;
      else shown = target.slice(0, shown.length + Math.max(1, Math.ceil((target.length - shown.length) / 10)));
      bub.textContent = shown;
      scrollEnd(false);
      if (shown.length < target.length) raf = requestAnimationFrame(tick);
      else if (closing) { bub.classList.remove('caret'); resolveDone(); }
    };
    const kick = () => { if (!raf) raf = requestAnimationFrame(tick); };
    return {
      push(text) { target += text; kick(); },
      /** 確定の文。流れてきた文の続きでなければ、最初から出し直す */
      set(text) { if (!text.startsWith(shown)) shown = ''; target = text; kick(); },
      end() { closing = true; kick(); return finished; },
      cut() { if (raf) cancelAnimationFrame(raf); raf = 0; target = shown; bub.textContent = shown; bub.classList.remove('caret'); resolveDone(); },
      get text() { return shown; },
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
    log.append(userRow(q));
    messages.push({ role: 'user', text: q });
    persist();

    const r = botRow('');
    const dots = el('div', { class: 'bub typing', role: 'img', 'aria-label': '答えを準備しています' }, el('i'), el('i'), el('i'));
    r.bub.replaceWith(dots);
    log.append(r.row);
    scrollEnd(true);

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
    }
  }

  function resetChat() {
    if (busy) stop();
    messages = [];
    persist();
    render();
    input.focus();
  }

  // ---- 入力欄 ------------------------------------------------------------------------------
  function resize() {
    input.style.height = 'auto';
    input.style.height = `${Math.min(input.scrollHeight, 120)}px`;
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
  }

  setProfile(profile);
  if (store.seen('fab')) fab.classList.remove('pulse'); else store.mark('fab');
  const mount = () => {
    document.body.append(host);
    // ページを移る前に開いていたら、開いたまま（スマホは画面を覆うので開かない）
    if (store.load()?.open && !mobileQuery.matches) toggle(true);
    else scheduleNudge();
  };
  if (document.body) mount(); else document.addEventListener('DOMContentLoaded', mount);
  window.SoegiChat = { open: () => toggle(true), close: () => toggle(false), setProfile, ask };
})();
