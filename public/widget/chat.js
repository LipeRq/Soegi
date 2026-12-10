/* Nodus Consulting サイトのチャットボット（埋め込み用）
 * 使い方：サイトの </body> の前に1行貼る
 *   <script src="https://demo.withsoegi.jp/widget/chat.js" data-profile="soegi" data-mobile-offset="76" defer></script>
 *   data-mobile-offset：スマホ幅（640px未満）で、画面下に固定のバーがあるときに上へずらす高さ（px）
 * - サイトのCSSと混ざらないよう Shadow DOM の中に作る。スタイルは CSSOM で入れる（CSPの style-src に引っかからない）
 * - 答えはサーバーで「サイトの内容だけ」「決めたリンク・カードだけ」に絞ってから返す。画面は textContent だけで組み立てる
 * - 答えは少しずつ受け取って表示する（/api/site-chat-stream）。使えないときは、まとめて受け取る（/api/site-chat）
 * - 最初の画面（ご依頼の種類・デモと見本）は /api/site-home の固定のデータ。取れなければ、あいさつと質問の候補だけ出す
 * - 画像は、このスクリプトと同じ所（デモ側の /img/）から読む。デモ側のページは CSP で外の画像を読めないため
 * - 会話はこのタブの中（sessionStorage）だけに置き、ページを移っても続ける。サーバーには保存しない
 * - 見た目はサイトに合わせ、落ち着いた色と控えめな動きにする。画面の言葉に「AI」を出さない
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

  // ---- 見た目（サイトの配色：青緑・白・薄い灰緑。グラデーションや光る飾りは使わない） --------------
  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; }
    .root {
      --teal: #1A6D73; --teal-h: #14565B; --teal-t: #1A6D73; --soft: #DCF0F0; --soft-ink: #104A4F;
      --ink: #1B2428; --ink2: #44525A; --ink3: #5A676E; --line: #D5DDDF; --line2: #E6ECED;
      --surface: #FFFFFF; --sunk: #EEF2F1; --glass: rgba(244,248,248,.94); --glass-a: rgba(236,244,244,.48); --focus: rgba(26,109,115,.35); --err: #FBEFF1;
      --hd: #124F55; --tint: rgba(196,228,228,.55); --bubble: rgba(255,255,255,.6); --bubble-u: rgba(26,109,115,.86); --cardg: rgba(255,255,255,.7); --hd-a: rgba(18,79,85,.86); --lift: 0 1px 2px rgba(16,74,79,.06), 0 10px 24px -14px rgba(16,74,79,.45);
      --shadow: 0 1px 2px rgba(29,35,39,.06), 0 28px 56px -20px rgba(16,58,62,.45);
      --mo: 0px; --ease: cubic-bezier(.22,.8,.24,1);
      --head: "Zen Maru Gothic", "BIZ UDPGothic", "Hiragino Maru Gothic ProN", "Yu Gothic", Meiryo, sans-serif;
      --body: "BIZ UDPGothic", "Hiragino Kaku Gothic ProN", "Yu Gothic", "YuGothic", Meiryo, sans-serif;
      position: fixed; right: 18px; bottom: 18px; z-index: 2147483000;
      font-family: var(--body); color: var(--ink); font-size: 15px; line-height: 1.75; -webkit-font-smoothing: antialiased;
    }
    .root.dark {
      --teal: #1B767D; --teal-h: #18686E; --teal-t: #7FD3D8; --soft: #17302F; --soft-ink: #CFEFF0;
      --ink: #E7ECEE; --ink2: #BAC3C8; --ink3: #98A3A9; --line: #313A3F; --line2: #262D31;
      --surface: #20272B; --sunk: #20262A; --glass: rgba(20,26,29,.95); --glass-a: rgba(20,26,29,.56); --focus: rgba(127,211,216,.4); --err: #3A1F25;
      --hd: #0E3A3F; --tint: rgba(23,64,66,.5); --bubble: rgba(36,44,48,.6); --bubble-u: rgba(27,118,125,.86); --cardg: rgba(32,39,43,.72); --hd-a: rgba(14,58,63,.86); --lift: 0 1px 2px rgba(0,0,0,.3), 0 10px 24px -14px rgba(0,0,0,.7);
      --shadow: 0 1px 2px rgba(0,0,0,.3), 0 28px 56px -18px rgba(0,0,0,.75);
    }
    @media (max-width: 639.98px) { .root { bottom: calc(16px + var(--mo) + env(safe-area-inset-bottom, 0px)); right: 12px; } }
    button { font: inherit; cursor: pointer; color: inherit; }
    a { color: inherit; }
    svg { display: block; }
    :focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
    .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }

    /* 呼び出しボタン */
    .fab { display: flex; align-items: center; gap: 10px; min-height: 54px; padding: 8px 20px 8px 9px; border: 0; border-radius: 28px;
      background: var(--teal); color: #fff; font-family: var(--head); font-size: 15.5px; font-weight: 700; letter-spacing: .04em;
      box-shadow: 0 10px 26px -12px rgba(16,74,79,.6); transition: transform 260ms var(--ease), background 200ms; animation: fabIn 520ms var(--ease) both; }
    .fab:hover { background: var(--teal-h); transform: translateY(-2px); }
    .fab .mk { width: 38px; height: 38px; border-radius: 50%; background: rgba(255,255,255,.14); display: grid; place-items: center; }
    .fab .mk svg { width: 20px; height: 20px; }
    .fab[hidden] { display: none; }

    /* ひとこと */
    .nudge { position: absolute; right: 0; bottom: 68px; width: max-content; max-width: 320px; display: flex; align-items: flex-start; gap: 6px;
      padding: 10px 8px 10px 15px; background: var(--surface); color: var(--ink); border: 1px solid var(--line); border-radius: 14px 14px 4px 14px;
      box-shadow: var(--shadow); font-size: 14px; line-height: 1.6; animation: rise 360ms var(--ease) both; }
    .nudge[hidden] { display: none; }
    .nudge .go { border: 0; background: none; padding: 0; text-align: left; flex: 1; font-size: 14px; line-height: 1.6; }
    .nudge .nx { border: 0; background: none; color: var(--ink3); width: 28px; height: 28px; border-radius: 8px; font-size: 18px; line-height: 1; flex: none; }
    .nudge .nx:hover { background: var(--sunk); }

    /* 窓：少しだけ後ろが透ける */
    .panel { position: absolute; right: 0; bottom: 0; width: min(440px, calc(100vw - 24px)); height: min(720px, calc(100vh - 36px - var(--mo)));
      display: flex; flex-direction: column; overflow: hidden; background: var(--glass); border: 1px solid var(--line); border-radius: 20px; box-shadow: var(--shadow);
      transform-origin: 100% 100%; transition: opacity 220ms var(--ease), transform 300ms var(--ease), width 320ms var(--ease), height 320ms var(--ease); }
    @supports (backdrop-filter: blur(1px)) { .panel { background: var(--glass-a); backdrop-filter: blur(28px) saturate(1.5); } }
    /* 上の方だけ、うっすら青緑を重ねて、白いカードや吹き出しを浮かせる（光らせる飾りは付けない） */
    .panel::before { content: ""; position: absolute; inset: 0; z-index: -1; pointer-events: none; background: linear-gradient(180deg, var(--tint), transparent 55%); }
    .panel { isolation: isolate; }
    .root.big .panel { width: min(780px, calc(100vw - 48px)); height: calc(100vh - 40px - var(--mo)); }
    .panel.closed { opacity: 0; transform: translateY(14px) scale(.97); pointer-events: none; }
    .panel[hidden] { display: none; }
    @media (max-width: 639.98px) {
      /* 画面いっぱいに開くので、後ろのページの文字が透けないよう不透明にする */
      .panel { position: fixed; inset: 0; width: 100vw; height: 100vh; height: 100dvh; border-radius: 0; border: 0; transform-origin: 50% 100%; background: #F6F9F9; backdrop-filter: none; }
      .root.dark .panel { background: #161C1F; }
      .panel.closed { transform: translateY(24px); }
      .ib.exp { display: none; }
      .svc { padding-left: 2px; padding-right: 2px; }
      .svc b { font-size: 12px; }
    }

    .hd { display: flex; align-items: center; gap: 11px; padding: 13px 10px 13px 15px; color: #fff; background: var(--hd); }
    .hd .av { width: 40px; height: 40px; background: rgba(255,255,255,.14); }
    .hd .av svg { width: 21px; height: 21px; }
    .hd .t { min-width: 0; flex: 1; }
    .hd b { display: block; font-family: var(--head); font-size: 16.5px; letter-spacing: .03em; line-height: 1.35; }
    .hd small { display: block; font-size: 12px; opacity: .85; line-height: 1.4; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .ib { flex: none; width: 40px; height: 40px; border: 0; border-radius: 10px; background: none; color: #fff; display: grid; place-items: center; transition: background 200ms; }
    .ib:hover { background: rgba(255,255,255,.14); }
    .ib svg { width: 20px; height: 20px; }
    .av { flex: none; width: 30px; height: 30px; border-radius: 50%; background: var(--teal); color: #fff; display: grid; place-items: center; }
    .av svg { width: 16px; height: 16px; }

    /* 会話 */
    .log { position: relative; /* 発言の位置（offsetTop）を、この中で測るため */ flex: 1; overflow-y: auto; overscroll-behavior: contain; padding: 18px 16px 10px; display: flex; flex-direction: column; gap: 16px; scrollbar-width: thin; }
    .row { display: flex; gap: 9px; align-items: flex-end; animation: rise 320ms var(--ease) both; }
    .row.u { justify-content: flex-end; }
    .row.b > .av { align-self: flex-start; }
    .col { min-width: 0; max-width: calc(100% - 40px); display: flex; flex-direction: column; gap: 10px; }
    .bub { padding: 10px 14px; border-radius: 16px; white-space: pre-wrap; word-break: break-word; overflow-wrap: anywhere; }
    .row.u .bub { max-width: 86%; background: var(--teal); color: #fff; border-bottom-right-radius: 4px; }
    .row.b .bub { background: var(--surface); border: 1px solid var(--line2); border-top-left-radius: 4px; box-shadow: var(--lift); }
    .row.b .bub.e { background: var(--err); border-color: #E3B5BE; }
    .bub .stop { display: block; margin-top: 4px; font-size: 12px; color: var(--ink3); }
    .ink { animation: fade 260ms linear both; }
    .caret::after { content: ""; display: inline-block; width: 2px; height: 1.05em; margin-left: 2px; vertical-align: -2px; background: var(--teal-t); animation: blink 1s steps(1) infinite; }
    .row.b .typing { display: inline-flex; align-items: center; gap: 10px; padding: 12px 15px; align-self: flex-start; color: var(--ink3); font-size: 13px; }
    .typing .dots { display: inline-flex; gap: 5px; }
    .typing i { width: 7px; height: 7px; border-radius: 50%; background: var(--ink3); animation: bounce 1.2s var(--ease) infinite; }
    .typing i:nth-child(2) { animation-delay: .15s; } .typing i:nth-child(3) { animation-delay: .3s; }

    /* 最初の画面 */
    .home { display: flex; flex-direction: column; gap: 22px; padding-bottom: 4px; }
    .home > * { animation: rise 420ms var(--ease) both; animation-delay: calc(var(--i, 0) * 80ms); }
    .hello h2 { margin: 2px 0 6px; font-family: var(--head); font-size: 24px; line-height: 1.4; letter-spacing: .02em; color: var(--ink); }
    .hello p { margin: 0; color: var(--ink2); font-size: 14.5px; line-height: 1.85; }
    .sec h3 { margin: 0 0 10px; font-family: var(--head); font-size: 14.5px; letter-spacing: .03em; color: var(--ink); }
    .sec .note { margin: 8px 0 0; font-size: 12px; color: var(--ink3); }
    .svcs { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
    .svc { display: flex; flex-direction: column; align-items: center; gap: 8px; min-height: 104px; padding: 14px 4px 12px; text-align: center; border: 1px solid var(--line2); border-radius: 14px; background: var(--surface); box-shadow: var(--lift);
      transition: transform 240ms var(--ease), border-color 200ms, background 200ms; }
    .svc:hover { transform: translateY(-2px); border-color: var(--teal-t); background: var(--soft); }
    .svc .ic { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; color: var(--teal-t); background: var(--soft); }
    .svc:hover .ic { background: var(--surface); }
    .svc .ic svg { width: 22px; height: 22px; }
    .svc b { font-family: var(--head); font-size: 12.5px; line-height: 1.45; word-break: auto-phrase; } /* 折り返すときは文節で */
    .rail { display: flex; gap: 10px; overflow-x: auto; scroll-snap-type: x mandatory; padding: 2px 2px 8px; margin: 0 -2px; scrollbar-width: thin; }
    .show { flex: 0 0 168px; scroll-snap-align: start; display: flex; flex-direction: column; text-decoration: none; border: 1px solid var(--line2); border-radius: 14px; overflow: hidden; background: var(--surface); box-shadow: var(--lift);
      transition: transform 240ms var(--ease), border-color 200ms; }
    .root.big .show { flex-basis: 210px; }
    .show:hover { transform: translateY(-3px); border-color: var(--teal-t); }
    .show .pic { position: relative; aspect-ratio: 16 / 10; overflow: hidden; background: var(--sunk); border-bottom: 1px solid var(--line2); }
    .show .pic img { display: block; width: 100%; height: 100%; object-fit: cover; object-position: top left; }
    .show .tag { position: absolute; left: 7px; top: 7px; padding: 0 8px; border-radius: 999px; font-size: 11px; font-weight: 700; line-height: 1.8; color: var(--soft-ink); background: var(--soft); }
    .show b { display: block; padding: 8px 10px 10px; font-size: 13px; line-height: 1.5; }
    .railnav { display: flex; justify-content: flex-end; gap: 6px; }
    .railnav button { width: 32px; height: 32px; border-radius: 50%; border: 1px solid var(--line); background: var(--surface); display: grid; place-items: center; transition: border-color 200ms, color 200ms; }
    .railnav button:hover { border-color: var(--teal-t); color: var(--teal-t); }
    .railnav svg { width: 16px; height: 16px; }

    /* カード（答えと一緒に出すもの） */
    .card { border: 1px solid var(--line2); border-radius: 14px; background: var(--surface); overflow: hidden; box-shadow: var(--lift); animation: rise 380ms var(--ease) both; }
    .card h4 { margin: 0; padding: 9px 14px; font-family: var(--head); font-size: 13.5px; letter-spacing: .04em; color: var(--soft-ink); background: var(--soft); }
    .card .bd { padding: 11px 14px 13px; }
    .card .note { margin: 8px 0 0; font-size: 12px; color: var(--ink3); line-height: 1.6; }
    .card a.more { display: inline-flex; align-items: center; gap: 4px; margin-top: 8px; font-size: 13px; font-weight: 700; color: var(--teal-t); text-decoration: none; }
    .card a.more:hover { text-decoration: underline; }
    .card a.more svg, .links a svg, a.cta svg { width: 14px; height: 14px; }
    .pt { width: 100%; border-collapse: collapse; font-size: 13px; }
    .pt tr { animation: rise 320ms var(--ease) both; animation-delay: calc(var(--i, 0) * 50ms + 80ms); }
    .pt td { padding: 7px 0; border-bottom: 1px dashed var(--line); vertical-align: top; line-height: 1.6; }
    .pt tr:last-child td { border-bottom: 0; }
    .pt td + td { padding-left: 10px; text-align: right; font-weight: 700; white-space: nowrap; color: var(--teal-t); }
    .steps { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; counter-reset: s; }
    .steps li { display: grid; grid-template-columns: 26px 1fr; gap: 10px; align-items: start; position: relative; animation: rise 340ms var(--ease) both; animation-delay: calc(var(--i, 0) * 70ms + 80ms); }
    .steps li::before { counter-increment: s; content: counter(s); width: 26px; height: 26px; border-radius: 50%; background: var(--teal); color: #fff; display: grid; place-items: center; font-size: 13px; font-weight: 700; line-height: 1; }
    .steps li:not(:last-child)::after { content: ""; position: absolute; left: 12px; top: 30px; bottom: -10px; width: 2px; background: var(--line); }
    .steps b { display: block; font-family: var(--head); font-size: 14px; line-height: 1.5; }
    .steps span { display: block; font-size: 12.5px; color: var(--ink2); line-height: 1.6; }
    .track { display: flex; gap: 10px; overflow-x: auto; scroll-snap-type: x mandatory; padding: 2px 2px 8px; scrollbar-width: thin; }
    .tile { flex: 0 0 min(74%, 300px); scroll-snap-align: start; text-decoration: none; border: 1px solid var(--line2); border-radius: 12px; overflow: hidden; background: var(--sunk); transition: transform 240ms var(--ease), border-color 200ms; }
    .tile:hover { transform: translateY(-2px); border-color: var(--teal-t); }
    .tile img { display: block; width: 100%; height: auto; aspect-ratio: 16 / 10; object-fit: cover; object-position: top left; }
    .tile b { display: block; padding: 8px 10px 0; font-size: 13px; line-height: 1.5; }
    .tile small { display: block; padding: 0 10px 9px; font-size: 12px; color: var(--ink2); line-height: 1.5; }
    .acts { display: grid; gap: 8px; }
    .acts a { display: flex; align-items: center; gap: 10px; min-height: 44px; padding: 6px 13px; border: 1px solid var(--line); border-radius: 12px; text-decoration: none; font-size: 14px; transition: border-color 200ms, background 200ms; }
    .acts a:hover { border-color: var(--teal-t); background: var(--soft); }
    .acts a.primary { background: var(--teal); border-color: var(--teal); color: #fff; font-weight: 700; }
    .acts a.primary:hover { background: var(--teal-h); }
    .acts svg { width: 18px; height: 18px; flex: none; }

    /* リンク・相談の案内・質問の候補 */
    .links { display: flex; flex-wrap: wrap; gap: 6px; }
    .links a { display: inline-flex; align-items: center; gap: 4px; min-height: 34px; padding: 3px 12px; border: 1px solid var(--line); border-radius: 17px; text-decoration: none; font-size: 13px; background: var(--surface); transition: color 200ms, border-color 200ms; }
    .links a:hover { color: var(--teal-t); border-color: var(--teal-t); }
    a.cta { display: flex; justify-content: center; align-items: center; gap: 6px; min-height: 46px; border-radius: 12px; background: var(--teal); color: #fff; font-family: var(--head); font-weight: 700; text-decoration: none; letter-spacing: .03em;
      animation: rise 380ms var(--ease) both; transition: background 200ms; }
    a.cta:hover { background: var(--teal-h); }
    .fu, .chips { display: flex; flex-wrap: wrap; gap: 7px; }
    .fu { flex-direction: column; align-items: flex-start; }
    .chip { max-width: 100%; min-height: 34px; padding: 5px 13px; border: 1px solid var(--line); border-radius: 17px; background: var(--surface);
      color: var(--teal-t); font-size: 13px; text-align: left; line-height: 1.5; transition: border-color 200ms, background 200ms; animation: rise 320ms var(--ease) both; animation-delay: var(--d, 0ms); }
    .chip:hover { border-color: var(--teal-t); background: var(--soft); }
    .sug { display: flex; flex-wrap: wrap; gap: 7px; padding: 0 16px 10px; }

    /* 会話の欄と「最新へ」 */
    .logwrap { position: relative; flex: 1; min-height: 0; display: flex; flex-direction: column; }
    .jump { position: absolute; left: 50%; bottom: 10px; transform: translateX(-50%); display: inline-flex; align-items: center; gap: 6px; min-height: 34px; padding: 4px 14px;
      border: 1px solid var(--line); border-radius: 17px; background: var(--cardg); color: var(--teal-t); font-size: 12.5px; font-weight: 700; box-shadow: var(--lift); animation: rise 240ms var(--ease) both; }
    .jump svg { width: 14px; height: 14px; transform: rotate(90deg); }
    .jump:hover { border-color: var(--teal-t); }
    .jump[hidden] { display: none; }

    /* よく使う質問（会話の途中でも、入力欄の上にいつも出す） */
    .quick { display: flex; gap: 6px; overflow-x: auto; padding: 6px 14px 4px; scrollbar-width: none; }
    .quick::-webkit-scrollbar { display: none; }
    .quick::after { content: ""; flex: 0 0 8px; } /* 右端の余白（横に送ったときも詰まらない） */
    .quick[hidden] { display: none; }
    .quick button, .quick a { flex: none; display: inline-flex; align-items: center; gap: 4px; min-height: 32px; padding: 3px 12px; border: 1px solid var(--line2); border-radius: 16px;
      background: var(--cardg); color: var(--ink2); font-size: 12.5px; text-decoration: none; white-space: nowrap; box-shadow: var(--lift); transition: color 200ms, border-color 200ms, background 200ms; }
    .quick button:hover { color: var(--teal-t); border-color: var(--teal-t); }
    .quick button:disabled { opacity: .5; cursor: default; }
    .quick .go { background: var(--teal); border-color: var(--teal); color: #fff; font-weight: 700; }
    .quick .go:hover { background: var(--teal-h); }
    .quick svg { width: 13px; height: 13px; }

    /* 入力 */
    form { margin: 4px 14px 8px; display: flex; align-items: flex-end; gap: 8px; padding: 6px 6px 6px 13px; border: 1px solid var(--line2); border-radius: 16px; background: var(--surface); box-shadow: var(--lift); transition: border-color 200ms, box-shadow 200ms; }
    form:focus-within { border-color: var(--teal-t); box-shadow: 0 0 0 3px var(--focus), var(--lift); }
    textarea { flex: 1; min-width: 0; max-height: 140px; min-height: 38px; resize: none; border: 0; outline: 0; padding: 7px 0; background: none; font: inherit; color: var(--ink); line-height: 1.6; }
    textarea:focus-visible { outline: 0; } /* 入力欄の枠（form）が光るので、二重にしない */
    textarea::placeholder { color: var(--ink3); }
    .send { flex: none; width: 40px; height: 40px; border: 0; border-radius: 12px; background: var(--teal); color: #fff; display: grid; place-items: center; transition: background 200ms, opacity 200ms; }
    .send:hover:not(:disabled) { background: var(--teal-h); }
    .send:disabled { opacity: .35; cursor: default; }
    .send svg { width: 18px; height: 18px; }
    .cnt { margin: -4px 18px 4px; text-align: right; font-size: 11px; color: var(--ink3); }
    .cnt[hidden] { display: none; }
    .ft { margin: 0; padding: 0 16px 12px; font-size: 11px; color: var(--ink3); line-height: 1.55; }

    /* 吹き出しとカードも少し透かす（後ろの青緑がほんのり見える）。透かせないブラウザでは白のまま */
    @supports (backdrop-filter: blur(1px)) {
      .row.b .bub { background: var(--bubble); backdrop-filter: blur(12px) saturate(1.3); }
      .row.u .bub { background: var(--bubble-u); backdrop-filter: blur(12px); }
      .card, .acts a:not(.primary), .links a, .chip { background: var(--cardg); backdrop-filter: blur(10px); }
      .acts a:not(.primary):hover, .chip:hover { background: var(--soft); }
      .hd { background: var(--hd-a); }
    }

    @keyframes rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
    @keyframes fade { from { opacity: 0; } to { opacity: 1; } }
    @keyframes fabIn { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
    @keyframes bounce { 0%, 80%, 100% { transform: translateY(0); opacity: .45; } 40% { transform: translateY(-4px); opacity: 1; } }
    @keyframes blink { 50% { opacity: 0; } }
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
  /** 画像の場所。「/img/…」はこのスクリプトと同じ所から読む */
  const imgSrc = (s) => (typeof s === 'string' && /^\/img\/[\w/.-]+$/.test(s) ? BASE + s : safeHref(s));
  const linkAttrs = (h) => { const href = safeHref(h); return isOtherSite(href) ? { href, target: '_blank', rel: 'noopener' } : { href, target: targetOf(href) }; };
  const stagger = (n, i) => { n.style.setProperty('--i', String(i)); return n; };

  // ---- 部品 ----------------------------------------------------------------------------------
  const fab = el('button', { class: 'fab', type: 'button', 'aria-expanded': 'false', 'aria-controls': 'soegi-chat-panel' },
    withIcon(el('span', { class: 'mk' }), 'mark'), '質問する');

  const nudgeText = el('button', { class: 'go', type: 'button' });
  const nudge = el('div', { class: 'nudge', hidden: true, role: 'status' }, nudgeText,
    el('button', { class: 'nx', type: 'button', 'aria-label': 'ひとことを閉じる', onclick: () => dismissNudge() }, '×'));
  nudgeText.addEventListener('click', () => { dismissNudge(); toggle(true); });

  const title = el('b', {});
  const log = el('div', { class: 'log', 'aria-live': 'off' });
  const live = el('div', { class: 'sr', 'aria-live': 'polite' });
  const sug = el('div', { class: 'sug' });
  const jump = withIcon(el('button', { class: 'jump', type: 'button', hidden: true, onclick: () => log.scrollTo({ top: log.scrollHeight, behavior: reduceMotion.matches ? 'auto' : 'smooth' }) }, '最新へ'), 'arrow', 'beforeend');
  const logwrap = el('div', { class: 'logwrap' }, log, jump);
  const quick = el('div', { class: 'quick', hidden: true, role: 'group', 'aria-label': 'よく使う質問' });
  log.addEventListener('scroll', () => { jump.hidden = log.scrollHeight - log.scrollTop - log.clientHeight < 220; }, { passive: true });
  const input = el('textarea', { rows: '1', maxlength: String(MAX), 'aria-label': '質問', placeholder: '質問を入力（何語でもどうぞ）', autocomplete: 'off', enterkeyhint: 'send' });
  const send = withIcon(el('button', { class: 'send', type: 'submit', 'aria-label': '送る' }), 'send');
  const cnt = el('div', { class: 'cnt', hidden: true, 'aria-hidden': 'true' });
  const form = el('form', { onsubmit: (e) => { e.preventDefault(); if (busy) stop(); else ask(input.value); } }, input, send);
  const expBtn = withIcon(el('button', { class: 'ib exp', type: 'button', 'aria-label': '大きく表示する', title: '大きく表示する', onclick: () => setBig(!wrap.classList.contains('big')) }), 'grow');
  const resetBtn = withIcon(el('button', { class: 'ib', type: 'button', 'aria-label': '新しく質問を始める', title: '新しく質問を始める', onclick: () => resetChat() }), 'reset');
  const closeBtn = withIcon(el('button', { class: 'ib', type: 'button', 'aria-label': '閉じる', onclick: () => toggle(false) }), 'close');
  const panel = el('div', { class: 'panel closed', id: 'soegi-chat-panel', role: 'dialog', 'aria-label': 'サイトの質問窓口', hidden: true },
    el('div', { class: 'hd' }, avatar(), el('div', { class: 't' }, title, el('small', {}, 'サイトの内容からお答えします')), expBtn, resetBtn, closeBtn),
    logwrap, live, sug, quick, form, cnt,
    el('p', { class: 'ft' }, '名前や電話番号などは入力しないでください。自動の答えは間違えることがあります。会話はサーバーに保存せず、このタブを閉じると消えます。'));
  const wrap = el('div', { class: 'root', lang: 'ja' }, nudge, panel, fab); // lang：日本語の文節で折り返すため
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
      closeTimer = setTimeout(() => { panel.hidden = true; fab.hidden = false; fab.focus(); }, reduceMotion.matches ? 0 : 260);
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

  const showView = (x) => el('a', { class: 'show', ...linkAttrs(x.href) },
    el('div', { class: 'pic' },
      x.img ? el('img', { src: imgSrc(x.img), alt: '', loading: 'lazy', decoding: 'async', width: '800', height: '500' }) : null,
      x.tag ? el('span', { class: 'tag' }, x.tag) : null),
    el('b', {}, x.title));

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
      b.style.setProperty('--d', `${160 + i * 60}ms`);
      return b;
    });
  }

  function homeView(h) {
    let i = 0;
    const box = el('div', { class: 'home' });
    box.append(stagger(el('div', { class: 'hello' }, el('h2', {}, h.hello || 'こんにちは。'), el('p', {}, h.lead || '')), i++));
    if (Array.isArray(h.services) && h.services.length) {
      // ご依頼の種類は、名前だけのボタン。押すと、その説明を質問として聞く
      box.append(stagger(el('section', { class: 'sec' },
        el('h3', {}, h.services_title || ''),
        el('div', { class: 'svcs' }, h.services.map((s) => el('button', { class: 'svc', type: 'button', onclick: () => ask(s.ask || `${s.title}について教えて`) },
          withIcon(el('span', { class: 'ic', 'aria-hidden': 'true' }), s.icon), el('b', {}, s.title))))), i++));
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
        el('img', { src: imgSrc(it.img), alt: '', loading: 'lazy', decoding: 'async', width: '800', height: '500' }), el('b', {}, it.title), el('small', {}, it.sub))));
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
    const add = (n) => { if (!n) return; if (animate) n.style.animationDelay = `${i * 90}ms`; i += 1; col.append(n); };
    for (const c of a.cards || []) add(cardView(c));
    const links = el('div', { class: 'links' }, (a.links || []).map((l) => withIcon(el('a', linkAttrs(l.href), l.label), 'arrow', 'beforeend')));
    if (links.childElementCount) add(links);
    if (a.consult) add(withIcon(el('a', { class: 'cta', ...linkAttrs(a.consult.href) }, a.consult.label), 'arrow', 'beforeend'));
    if (a.followups && a.followups.length) add(el('div', { class: 'fu' }, a.followups.map((q, k) => { const b = el('button', { class: 'chip', type: 'button', onclick: () => ask(q) }, q); b.style.setProperty('--d', `${k * 60}ms`); return b; })));
  }

  /** 入力欄の上の帯。会話が始まってから出す（最初の画面には同じ入り口が並んでいるため） */
  function updateQuick() {
    const list = homes[profile] && homes[profile].quick;
    quick.hidden = !(messages.length && Array.isArray(list) && list.length);
    if (quick.hidden) { quick.replaceChildren(); return; }
    quick.replaceChildren(...list.map((x) => (x.href
      ? withIcon(el('a', { class: 'go', ...linkAttrs(x.href) }, x.label), 'arrow', 'beforeend')
      : el('button', { type: 'button', onclick: () => ask(x.ask) }, x.label))));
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
    updateQuick();
  }

  // ---- 文字を滑らかに出す ----------------------------------------------------------------------
  /** 届いた文字を少しずつ表示する。まとめて届いても、読みやすい速さにならす */
  function typer(bub) {
    let target = '';
    let shown = 0;
    let raf = 0;
    let closing = false;
    let resolveDone;
    const finished = new Promise((r) => { resolveDone = r; });
    const base = document.createTextNode('');
    let fresh = null; // いま出てきたところだけ、ふわっと出す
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
    quick.querySelectorAll('button').forEach((n) => { n.disabled = b; });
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
    updateQuick();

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
