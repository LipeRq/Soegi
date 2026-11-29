# 試用版（ブラウザだけで動く）

claude.ai のページとして公開している試用版のもと。サーバーなしで、見本の会社のデータで動く。

| ファイル | 中身 |
|---|---|
| index.html | 画面 |
| logic.js | 計算と確かめ。`app/` と同じ決まり（金額は整数だけ、1円未満切り捨て、税は1枚に1回） |
| export.js | 会社の書式（Excel）への書き込み、請求書の zip、案内状（Word） |
| data.json | 見本の会社のデータと書式（Excel を base64 で入れてある） |

公開するときは、上の4つと `fax.png`（`data/companies/sample-setsubi/samples/fax_01_handwritten.png` の写し）を並べる。

Claude に頼むのは、注文の読み取り・頼みごとの振り分け・案内状の下書き・資料からの答えだけ。ログイン、管理画面、使用量の上限はサーバー版だけにある。

Python 版と同じ答えになるかの確認：

```bash
python3 trial/check/ref.py /tmp/ref.json
```

```bash
node trial/check/compare.js /tmp/ref.json
```
