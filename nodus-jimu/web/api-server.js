/* Nodus AI：サーバー版のつなぎ。画面（app.js）は、この NodusAPI だけを通してサーバーと話す。
 * 試用版は同じ形の NodusAPI をブラウザの中で用意する（trial/api-trial.js）。 */
(function () {
  "use strict";
  const H = { "X-Requested-With": "jimu" };
  async function fail(res) {
    let detail = "うまくいきませんでした。";
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? "入力の形が正しくありません。" : detail;
    } catch (_) {}
    if (res.status === 401) { location.href = "/"; }
    const e = new Error(detail); e.status = res.status; throw e;
  }
  async function send(method, path, body) {
    const opts = { method, headers: { ...H }, credentials: "same-origin" };
    if (body instanceof FormData) opts.body = body;
    else if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
    let res;
    try { res = await fetch(path, opts); } catch (_) { const e = new Error("サーバーにつながりません。"); e.status = 0; throw e; }
    if (!res.ok) await fail(res);
    return res;
  }
  function nameOf(res, fallback) {
    const cd = res.headers.get("Content-Disposition") || "";
    const m = cd.match(/filename\*=UTF-8''([^;]+)/i);
    return m ? decodeURIComponent(m[1]) : fallback;
  }
  let pdfjs = null;
  window.NodusAPI = {
    mode: "server",
    get: async (path) => (await send("GET", path)).json(),
    post: async (path, body) => (await send("POST", path, body)).json(),
    file: async (path, body) => { const res = await send("POST", path, body); return { name: nameOf(res, "download"), blob: await res.blob() }; },
    blob: async (path) => (await send("GET", path)).blob(),
    save: async ({ name, blob }) => {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = name;
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
      return "saved";
    },
    copy: async (text) => { try { await navigator.clipboard.writeText(text); return true; } catch (_) { return false; } },
    logout: async () => { try { await send("POST", "/api/logout"); } finally { location.href = "/"; } },
    /** PDF の1〜3ページ目を画面に描く（原本と見比べるため） */
    pdf: async (blob, box) => {
      pdfjs = pdfjs || await import("/static/vendor/pdfjs/pdf.min.mjs");
      pdfjs.GlobalWorkerOptions.workerSrc = "/static/vendor/pdfjs/pdf.worker.min.mjs";
      const doc = await pdfjs.getDocument({ data: new Uint8Array(await blob.arrayBuffer()), cMapUrl: "/static/vendor/pdfjs/cmaps/", cMapPacked: true,
        standardFontDataUrl: "/static/vendor/pdfjs/standard_fonts/" }).promise;
      for (let i = 1; i <= Math.min(doc.numPages, 3); i++) {
        const page = await doc.getPage(i), vp = page.getViewport({ scale: 1.6 });
        const c = document.createElement("canvas"); c.width = vp.width; c.height = vp.height;
        await page.render({ canvasContext: c.getContext("2d"), viewport: vp }).promise;
        box.append(c);
      }
    },
    protection: [
      "会社ごとに別のデータベース。他社のデータとは混ざりません。",
      "質問・頼みごとのメールアドレスや電話番号は、伏せてから AI に渡します。",
      "金額と日付は、決まったプログラムで計算します。",
      "使った記録は、管理者が見られます。",
    ],
  };
})();
