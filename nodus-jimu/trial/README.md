# 試用版（ブラウザだけで動く）

claude.ai のページとして公開している試用版。画面はサーバー版と同じ `web/app.js`。
サーバーの代わりに `api-trial.js` が同じ形の API をブラウザの中で用意し、見本の会社のデータで動く。

| ファイル | 中身 |
|---|---|
| api-trial.js | サーバーの API の代わり（Claude は claude.ai の sample、保存は downloads、履歴はこのブラウザだけ） |
| logic.js | 計算と確かめ。`app/` と同じ決まり（金額は整数だけ、1円未満切り捨て、税は1枚に1回、下書きの数字・約束・言い方の赤枠） |
| export.js | 会社の書式（Excel）への書き込み、請求書の zip、案内状・求人原稿（Word） |
| data.json | 見本の会社のデータと書式（`build.py` が作る） |
| build.py | `data.json` と `dist/index.html`（画面＋つなぎ）を作る |

```bash
python trial/build.py
```

公開するときは `dist/index.html` を画面にし、`web/app.js`・`trial/api-trial.js`・`trial/logic.js`・`trial/export.js`・`trial/data.json`・
`fax.png`（`data/companies/sample-setsubi/samples/fax_01_handwritten.png` の写し）を並べる。

ログイン・管理者のページ・使用量の上限・PDFの読み取りは、サーバー版だけにある。

Python 版と同じ答えになるかの確認（請求・案内・見積・日付・下書きの赤枠・振り分け）：

```bash
python3 trial/check/ref.py /tmp/ref.json
```

```bash
node trial/check/compare.js /tmp/ref.json
```
