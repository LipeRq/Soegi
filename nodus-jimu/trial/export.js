/* うちの番頭 試用版：会社の書式（Excel）に書き込む・請求書をまとめる・案内状（Word）を作る。
 * もとの Python 版（app/core/excel.py・app/jobs/*.py の export）と同じ書き方。
 * - 書式は対応表にあるセルだけに書く。注文や台帳から来た文字は "=" で始まっても数式にしない（文字として入れる）。
 * - 金額・小計・税・合計は Excel の数式（1円未満切り捨て）。表示用の結果にはこのページで計算した値を添える。
 */
(function (root) {
  "use strict";
  const B = root.Bantou || (typeof require !== "undefined" ? require("./logic.js") : null);

  class ExportError extends Error {}
  const num = (s) => (s === null || s === undefined ? null : Number(s));
  const jpDate = (isoStr) => { const [y, m, d] = isoStr.split("-").map(Number); return `${y}年${m}月${d}日`; };
  const excelDate = (isoStr) => { const [y, m, d] = isoStr.split("-").map(Number); return new Date(Date.UTC(y, m - 1, d)); };
  const safeName = (s, limit = 40) => String(s || "").trim().replace(/[\\/:*?"<>|\r\n\t]/g, "").slice(0, limit);
  const stamp = (isoStr) => isoStr.replace(/-/g, "");

  class SheetWriter {
    static async open(ExcelJS, template, map) {
      const wb = new ExcelJS.Workbook();
      try { await wb.xlsx.load(template.slice(0)); } catch (e) { throw new ExportError("書式ファイルが開けません。"); }
      const ws = wb.getWorksheet(map.sheet);
      if (!ws) throw new ExportError(`書式に「${map.sheet}」のシートがありません。`);
      return new SheetWriter(wb, ws, map);
    }
    constructor(wb, ws, map) { this.wb = wb; this.ws = ws; this.map = map; }
    cell(ref) {
      const c = this.ws.getCell(ref);
      if (c.isMerged && c.master && c.master.address !== c.address) throw new ExportError(`書式のセル ${ref} は結合セルの途中です。`);
      return c;
    }
    text(ref, v) { this.cell(ref).value = v === null || v === undefined || v === "" ? null : String(v); }
    value(ref, v) { this.cell(ref).value = v === undefined ? null : v; }
    formula(ref, f, result) { this.cell(ref).value = { formula: f, result: result === null || result === undefined ? undefined : Number(result) }; }
    fields(values) {
      for (const [name, spec0] of Object.entries(this.map.fields)) {
        const spec = typeof spec0 === "string" ? { cell: spec0 } : spec0;
        let v = values[name];
        if (v instanceof Date || typeof v === "number") { this.value(spec.cell, v); continue; }
        v = String(v ?? "").trim();
        this.text(spec.cell, v ? `${spec.prefix || ""}${v}${spec.suffix || ""}` : null);
      }
    }
    lines(rows, textCols) {
      const L = this.map.lines, col = L.columns;
      if (rows.length > L.rows) throw new ExportError(`明細が ${rows.length} 行あります。書式に入るのは ${L.rows} 行までです。`);
      for (let i = 0; i < L.rows; i++) {
        const r = L.first_row + i;
        for (const [key, c] of Object.entries(col)) {
          if (i >= rows.length) { this.value(`${c}${r}`, null); continue; }
          if (key === "amount") this.formula(`${c}${r}`, `ROUNDDOWN(ROUND(${col.quantity}${r}*${col.unit_price}${r},6),0)`, rows[i].amount);
          else if (textCols.includes(key)) this.text(`${c}${r}`, rows[i][key]);
          else this.value(`${c}${r}`, num(rows[i][key]));
        }
      }
    }
    totals(taxRate, sums) {
      const t = this.map.totals, a = this.map.lines.columns.amount, L = this.map.lines;
      this.formula(t.subtotal, `SUM(${a}${L.first_row}:${a}${L.first_row + L.rows - 1})`, sums.subtotal);
      this.value(t.tax_rate, Number(taxRate));
      this.formula(t.tax, `ROUNDDOWN(ROUND(${t.subtotal}*${t.tax_rate},6),0)`, sums.tax);
      this.formula(t.total, `${t.subtotal}+${t.tax}`, sums.total);
      if (t.headline_total) this.formula(t.headline_total, `${t.total}`, sums.total);
    }
    async bytes() {
      this.wb.calcProperties = { ...(this.wb.calcProperties || {}), fullCalcOnLoad: true };
      return new Uint8Array(await this.wb.xlsx.writeBuffer());
    }
  }

  /** 見積書（Excel 1つ） */
  async function estimateXlsx(ExcelJS, template, map, result, header, issueIso, estimateNo) {
    if (!result.complete) throw new ExportError(`赤枠が ${result.review_count} か所残っています。`);
    if (result.lines.some((l) => l.amount === null)) throw new ExportError("金額が決まっていない行があります。");
    const w = await SheetWriter.open(ExcelJS, template, map);
    w.fields({ estimate_no: estimateNo, issue_date: excelDate(issueIso), customer_name: header.customer_name, contact_person: header.contact_person,
               subject: header.subject, delivery_date: header.delivery_date, delivery_place: header.delivery_place, remarks: header.remarks });
    w.lines(result.lines.map((l, i) => ({ no: i + 1, name: l.name, spec: l.spec, quantity: l.quantity, unit: l.master_unit || l.unit, unit_price: l.unit_price, amount: l.amount })),
            ["name", "spec", "unit"]);
    w.totals(result.tax_rate, result);
    const cust = safeName(header.customer_name);
    return { name: ["見積書", ...(cust ? [cust] : []), stamp(issueIso)].join("_") + ".xlsx", data: await w.bytes() };
  }

  function styleHead(c, ExcelJS) {
    c.font = { name: "游ゴシック", size: 10, bold: true };
    c.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FFEDEDED" } };
    c.border = { bottom: { style: "thin", color: { argb: "FF808080" } } };
  }
  async function invoiceSummary(ExcelJS, batch, invoices) {
    const wb = new ExcelJS.Workbook(), ws = wb.addWorksheet("請求一覧");
    const [y, m] = batch.month.split("-").map(Number);
    ws.getCell("A1").value = `請求一覧　${y}年${m}月分`;
    ws.getCell("A1").font = { name: "游ゴシック", size: 14, bold: true };
    ["取引先", "締め", "請求期間", "件数", "小計", "消費税", "合計"].forEach((h, i) => {
      const c = ws.getCell(3, i + 1); c.value = h; styleHead(c); c.alignment = { horizontal: "center" };
      ws.getColumn(i + 1).width = [30, 10, 34, 7, 13, 12, 13][i];
    });
    let r = 4, cnt = 0;
    for (const inv of invoices) {
      const n = inv.lines.filter((l) => !l.excluded).length; cnt += n;
      const vals = [String(inv.customer_name), inv.closing_label, `${jpDate(inv.period_start)}〜${jpDate(inv.period_end)}`, n, Number(inv.subtotal), Number(inv.tax)];
      vals.forEach((v, i) => { const c = ws.getCell(r, i + 1); c.value = v; c.font = { name: "游ゴシック", size: 10 }; });
      ws.getCell(r, 7).value = { formula: `E${r}+F${r}`, result: Number(inv.total) };
      ws.getCell(r, 7).font = { name: "游ゴシック", size: 10 };
      for (const col of "EFG") ws.getCell(`${col}${r}`).numFmt = "#,##0";
      r++;
    }
    ws.getCell(r, 1).value = "合計"; ws.getCell(r, 1).font = { name: "游ゴシック", size: 10, bold: true };
    const sum = { D: cnt, E: invoices.reduce((s, i) => s + i.subtotal, 0n), F: invoices.reduce((s, i) => s + i.tax, 0n), G: invoices.reduce((s, i) => s + i.total, 0n) };
    for (const col of "DEFG") {
      const c = ws.getCell(`${col}${r}`);
      c.value = { formula: `SUM(${col}4:${col}${r - 1})`, result: Number(sum[col]) };
      c.font = { name: "游ゴシック", size: 10, bold: true }; c.numFmt = "#,##0"; c.border = { top: { style: "thin", color: { argb: "FF808080" } } };
    }
    ws.pageSetup = { paperSize: 9, orientation: "landscape", fitToPage: true, fitToWidth: 1, fitToHeight: 0 };
    wb.calcProperties = { fullCalcOnLoad: true };
    return new Uint8Array(await wb.xlsx.writeBuffer());
  }

  /** 請求書：取引先ごとの Excel と請求一覧をまとめた zip */
  async function invoiceZip(ExcelJS, JSZip, template, map, batch) {
    if (!batch.complete) throw new ExportError(`赤枠が ${batch.review_count} か所残っています。`);
    const billable = batch.invoices.filter((i) => i.lines.some((l) => !l.excluded));
    const zip = new JSZip(), names = [], ym = batch.month.replace("-", "");
    for (const inv of billable) {
      const lines = inv.lines.filter((l) => !l.excluded);
      if (lines.some((l) => l.amount === null)) throw new ExportError(`${inv.customer_name}：金額が決まっていない行があります。`);
      const w = await SheetWriter.open(ExcelJS, template, map);
      w.fields({ invoice_no: `${ym}-${inv.customer_code}`, issue_date: excelDate(inv.period_end), customer_name: `${inv.customer_name} ${inv.honorific}`,
                 postal: inv.postal ? `〒${inv.postal}` : null, address: inv.address,
                 period: `${jpDate(inv.period_start)}〜${jpDate(inv.period_end)}（${inv.closing_label}）`, payment_terms: inv.payment_terms });
      w.lines(lines.map((l) => ({ date: `${+l.date.slice(5, 7)}/${+l.date.slice(8, 10)}`, slip_no: l.slip_no, name: [l.name, l.spec].filter(Boolean).join(" "),
                                  quantity: l.quantity, unit: l.unit, unit_price: l.unit_price, amount: l.amount })), ["date", "slip_no", "name", "unit"]);
      w.totals(batch.tax_rate, inv);
      const fname = `請求書_${safeName(inv.customer_name)}_${safeName(inv.customer_code)}_${ym}.xlsx`;
      zip.file(fname, await w.bytes()); names.push(fname);
    }
    const listName = `請求一覧_${ym}.xlsx`;
    zip.file(listName, await invoiceSummary(ExcelJS, batch, billable)); names.push(listName);
    return { name: `請求書_${ym}.zip`, data: await zip.generateAsync({ type: "uint8array", compression: "DEFLATE" }), files: names };
  }

  // ------------------------------------------------------------------ 案内状（Word）
  const xml = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" }[c]))
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, "");
  const run = (text, o = {}) => {
    const pr = (o.bold ? "<w:b/>" : "") + (o.size ? `<w:sz w:val="${o.size * 2}"/><w:szCs w:val="${o.size * 2}"/>` : "");
    return String(text).split("\n").map((t, i) => `<w:r>${pr ? `<w:rPr>${pr}</w:rPr>` : ""}${i ? "<w:br/>" : ""}<w:t xml:space="preserve">${xml(t)}</w:t></w:r>`).join("");
  };
  const para = (runs, align) => `<w:p>${align ? `<w:pPr><w:jc w:val="${align}"/></w:pPr>` : ""}${runs}</w:p>`;
  function lettersDocx(JSZip, batch, company, issueIso) {
    const bodies = new Map(batch.letters.map((l) => [l.category, l])), active = batch.targets.filter((t) => !t.excluded), out = [];
    active.forEach((t, i) => {
      out.push(para(run(jpDate(issueIso)), "right"));
      if (t.postal) out.push(para(run(`〒${t.postal}`)));
      out.push(para(run(t.address || "")));
      out.push(para(run(`${t.customer_name} ${t.honorific}`, { size: 13 })));
      out.push(para(run([company.name, company.address, company.tel ? `TEL ${company.tel}` : null].filter(Boolean).join("\n")), "right"));
      out.push(para(run(t.title || "", { bold: true, size: 14 }), "center"));
      for (const line of (bodies.get(t.category).body || "").split("\n")) out.push(para(run(line)));
      const [dy, dm] = t.due_date.split("-").map(Number);
      out.push(para(run("対象：", { bold: true }) + run([t.item_name, t.place ? `（${t.place}）` : null].filter(Boolean).join(" ") + "\n")
        + run("目安の時期：", { bold: true }) + run(`${dy}年${dm}月ごろ（${t.base_label} ${jpDate(t.base_date)} から）`)));
      if (i < active.length - 1) out.push('<w:p><w:r><w:br w:type="page"/></w:r></w:p>');
    });
    return docxFrom(JSZip, out.join(""));
  }
  const W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"';
  /** 本文（段落の XML）から Word のファイルを作る。A4・明朝 */
  function docxFrom(JSZip, bodyXml) {
    const doc = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document ${W}><w:body>${bodyXml}`
      + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1417" w:right="1417" w:bottom="1134" w:left="1417" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr></w:body></w:document>';
    const styles = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles ${W}><w:docDefaults><w:rPrDefault><w:rPr>`
      + '<w:rFonts w:ascii="游明朝" w:hAnsi="游明朝" w:eastAsia="游明朝" w:cs="游明朝"/><w:sz w:val="21"/><w:szCs w:val="21"/><w:lang w:val="ja-JP" w:eastAsia="ja-JP"/>'
      + '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="80" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
      + '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style></w:styles>';
    const z = new JSZip();
    z.file("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      + '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
      + '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
      + '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>');
    z.file("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
      + '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>');
    z.file("word/_rels/document.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
      + '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>');
    z.file("word/document.xml", doc);
    z.file("word/styles.xml", styles);
    return z.generateAsync({ type: "uint8array", compression: "DEFLATE" });
  }

  /** 求人原稿（Word）。app/jobs/drafts.py の export_job_post と同じ並び */
  async function jobPostDocx(JSZip, req, result, company) {
    if (!result.complete) throw new ExportError(`赤枠が ${result.review_count} か所残っています。`);
    const d = req.draft, B2 = root.Bantou || B, out = [];
    out.push(para(run(`${d.job_title || ""} 募集`, { bold: true, size: 16 }), "center"));
    if (company.name) out.push(para(run(company.name), "center"));
    const cell = (text, w) => `<w:tc><w:tcPr><w:tcW w:w="${w}" w:type="dxa"/></w:tcPr>${para(run(text))}</w:tc>`;
    const rowsXml = B2.JOB_FIELDS.filter(([k]) => !["description", "appeal"].includes(k) && d[k]).map(([k, label]) => `<w:tr>${cell(label, 1814)}${cell(d[k], 7257)}</w:tr>`).join("");
    if (rowsXml) {
      const bd = ["top", "left", "bottom", "right", "insideH", "insideV"].map((x) => `<w:${x} w:val="single" w:sz="4" w:space="0" w:color="808080"/>`).join("");
      out.push(`<w:tbl><w:tblPr><w:tblW w:w="9071" w:type="dxa"/><w:tblBorders>${bd}</w:tblBorders></w:tblPr><w:tblGrid><w:gridCol w:w="1814"/><w:gridCol w:w="7257"/></w:tblGrid>${rowsXml}</w:tbl>`);
    }
    for (const [k, label] of [["description", "仕事内容"], ["appeal", "PRの文"]]) {
      if (!d[k]) continue;
      out.push(para(run(label, { bold: true })));
      for (const line of d[k].split("\n")) out.push(para(run(line)));
    }
    const name = `求人原稿_${safeName(d.job_title) || "下書き"}.docx`;
    return { name, data: await docxFrom(JSZip, out.join("")) };
  }
  async function sendList(ExcelJS, batch) {
    const wb = new ExcelJS.Workbook(), ws = wb.addWorksheet("送付リスト");
    ["〒", "住所", "宛名", "種類", "対象", "目安の時期"].forEach((h, i) => { const c = ws.getCell(1, i + 1); c.value = h; styleHead(c); ws.getColumn(i + 1).width = [10, 40, 26, 14, 30, 12][i]; });
    let r = 2;
    for (const t of batch.targets) {
      if (t.excluded) continue;
      const [dy, dm] = t.due_date.split("-").map(Number);
      [t.postal, t.address, `${t.customer_name} ${t.honorific}`, t.category, [t.item_name, t.place].filter(Boolean).join(" "), `${dy}年${dm}月`].forEach((v, i) => {
        const c = ws.getCell(r, i + 1);
        c.value = v ? String(v) : null;
        c.font = { name: "游ゴシック", size: 10 }; c.alignment = { vertical: "middle", shrinkToFit: i === 1 || i === 4 };
      });
      r++;
    }
    ws.pageSetup = { paperSize: 9, orientation: "landscape", fitToPage: true, fitToWidth: 1, fitToHeight: 0, printTitlesRow: "1:1" };
    return new Uint8Array(await wb.xlsx.writeBuffer());
  }
  /** 案内：案内状（Word）と送付リスト（Excel）をまとめた zip */
  async function noticesZip(ExcelJS, JSZip, batch, company, issueIso) {
    if (!batch.complete) throw new ExportError(`赤枠が ${batch.review_count} か所残っています。`);
    const st = stamp(issueIso), z = new JSZip();
    const files = { [`案内状_${st}.docx`]: await lettersDocx(JSZip, batch, company, issueIso), [`送付リスト_${st}.xlsx`]: await sendList(ExcelJS, batch) };
    for (const [n, d] of Object.entries(files)) z.file(n, d);
    return { name: `案内_${st}.zip`, data: await z.generateAsync({ type: "uint8array", compression: "DEFLATE" }), files: Object.keys(files) };
  }

  const api = { ExportError, estimateXlsx, invoiceZip, noticesZip, jobPostDocx, jpDate };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.BantouExport = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
