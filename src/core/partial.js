// 途中まで届いたJSON（ストリーミング中のツール呼び出しの引数）から、値を読み取る。
// 届いた分だけを、最後に JSON.parse したときと同じ文字に直して返す（未完成のエスケープは次回に回す）。

/**
 * 文字列の値を、届いている分だけ返す。
 * @param {string} text 途中までのJSON
 * @param {string} key  読みたいキー（最上位のオブジェクトにあるもの）
 * @returns {{value:string, complete:boolean} | null} キーの値がまだ始まっていなければ null
 */
export function readPartialString(text, key) {
  const m = new RegExp(`"${key}"\\s*:\\s*"`).exec(text);
  if (!m) return null;
  let i = m.index + m[0].length;
  const start = i;
  let safe = i; // ここまでは確実に読める
  let complete = false;
  while (i < text.length) {
    const c = text[i];
    if (c === '"') { complete = true; safe = i; break; }
    if (c === '\\') {
      const n = text[i + 1];
      if (n === undefined) break;
      if (n === 'u') {
        if (!/^[0-9a-fA-F]{4}$/.test(text.slice(i + 2, i + 6))) break;
        i += 6;
      } else {
        i += 2;
      }
    } else {
      i += 1;
    }
    safe = i;
  }
  let value = decode(text.slice(start, safe));
  // サロゲートペアの前半だけで止まっていたら、後半が届くまで待つ
  if (!complete && /[\uD800-\uDBFF]$/.test(value)) value = value.slice(0, -1);
  return { value, complete };
}

/** 真偽値を返す。まだ届いていなければ null */
export function readPartialBool(text, key) {
  const m = new RegExp(`"${key}"\\s*:\\s*(true|false)`).exec(text);
  return m ? m[1] === 'true' : null;
}

function decode(raw) {
  try {
    return JSON.parse(`"${raw}"`);
  } catch {
    // 生の改行などの制御文字が混ざっていたら、エスケープしてから読む
    try {
      return JSON.parse(`"${raw.replace(/[\u0000-\u001f]/g, (ch) => `\\u${ch.charCodeAt(0).toString(16).padStart(4, '0')}`)}"`);
    } catch {
      return '';
    }
  }
}
