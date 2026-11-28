# 見積書づくり（FAX・メール → 見積書Excel）MVP

注文メール・FAX画像・PDFから品名・数量・単位などを書き写し、自社の単価表と照らし合わせて、
今使っている見積書の書式（Excel）に入れて出力する、1画面のツールです。登場する会社・単価はすべて架空です。

操作は1画面・3つだけです。

1. **注文を入れる**：ファイルを置く／メールの文章を貼り付ける
2. **赤い枠を直す**：読み取りに自信がない欄、単価表にない品名、数量・単位の抜けは赤い枠で出ます。原本と見比べて直します
3. **Excelを作る**：赤い枠が0になると押せます

## 決まりごと

| 決まり | どこで守っているか |
|---|---|
| 読み取り係（LLM）は「書き写し」と「備考の下書き」だけ。単価・金額・税・合計は扱わない | `app/ai_extractor.py`（返させるJSONの形に金額の欄が無い。数量は文字のまま。備考の下書きに金額があれば捨てる）、`app/schemas.py`（金額の欄を持たず、余計な欄は捨てる） |
| 計算はプログラムが `Decimal` で行う。行の金額・消費税は1円未満切り捨て（税は小計に1回） | `app/calculator.py` |
| 推測で埋めない。単価表に無い品名・数量や単位の抜け・あいまいな数量（「約40」）・自信の低い行は `null` ／赤枠 | `app/calculator.py`（照合は正規化後の完全一致だけ。似た品目は「候補」として出すだけ。単位は単価表から補わない・換算しない） |
| 既存の書式を崩さない。対応表のセルにだけ値と数式を入れる | `app/excel_exporter.py`、`data/template_map.json` |

## 動かし方

```bash
pip install -r requirements.txt
cp .env.example .env          # 鍵が無ければ見本モードで動きます
uvicorn app.main:app --port 8000
```

ブラウザで http://127.0.0.1:8000/ を開きます。画面の「見本で試す」で、建設・製造のメール、手書きFAX、運輸会社のPDF注文書を試せます。

- 見本モード（`MOCK_MODE=true` または鍵なし）：メール文は決まった手順で書き写し、画像・PDFは `data/samples/<ファイル名>.mock.json`（見本の読み取り結果）を返します。画面右上に「見本モード」と出ます
- 本番：`.env` で `LLM_PROVIDER=anthropic`（既定のモデル `claude-opus-5-5`、構造化出力で JSON の形を固定、断られたときのサーバー側引き継ぎ `fallbacks` を既定で有効）または `openai` と、その鍵を設定します

## 自社の書式・単価表に替える

- 単価表：`data/price_master.csv`（`code,name,spec,unit,unit_price,category,aliases`。`aliases` は `|` 区切りの別名。保存すれば再起動なしで反映）
- 見積書の書式：自社の `.xlsx` を `data/template_estimate.xlsx` に置き、`data/template_map.json` のセル番地を合わせます。
  明細行は `lines.first_row` から `lines.rows` 行。行数を超える注文は赤枠で止まります
- 見本の書式は `python scripts/make_template.py` で作り直せます
- 注意：openpyxl で保存するため、書式に入っている画像（社印・ロゴ）・図形は消えます。社印は印刷後に押すか、セルの文字で表してください

## テスト・通し確認

```bash
python -m pytest tests/
node e2e/run_e2e.mjs          # 見本モードで 1280x800・1024x768 の画面を撮り、出力Excelを確かめる
```

`e2e/run_e2e.mjs` は Playwright で画面を操作し、`e2e/output/<画面の大きさ>/` に各状態の画面、
`e2e/output/excel/` に出力Excel・PDF・画像と `verify_report.json` を保存します。
Excel は LibreOffice で計算し直し、数式エラーが無いこと、小計・消費税・合計と行ごとの金額がサーバーの
Decimal 計算と1円単位で一致すること、A4縦1ページに収まることを確かめます。

見本の FAX 画像・PDF は `node scripts/make_samples.mjs <@fontsource/zen-kurenaido の index.css>` で作り直せます
（手書き風の書体 Zen Kurenaido、SIL OFL 1.1）。

## 構成

```text
app/main.py            入口（画面と /api/extract・/api/calculate・/api/export）
app/schemas.py         データの形（抽出結果・画面の入力・計算結果・赤枠の理由）
app/ai_extractor.py    書き写し（anthropic / openai / 見本モード）
app/calculator.py      単価表との照合・Decimal 計算・赤枠の判定
app/excel_exporter.py  書式への書き込み
app/static/index.html  1画面・3つの手順（Tailwind CSS は CDN と同じファイルを static/vendor に同梱）
data/                  単価表・書式・対応表・見本
tests/                 calculator のテスト
e2e/                   画面の通し確認と出力Excelの確認
```
