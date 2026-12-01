import { test } from 'node:test';
import assert from 'node:assert/strict';
import { nodus } from '../src/demos/nodus.js';

const env = { AI_PROVIDER: 'mock' };

test('Nodus AI：見積は単価表から金額と税をプログラムで計算する', async () => {
  const r = await nodus(env, { skill: 'estimate', text: '見積をお願いします' });
  assert.equal(r.lines[0].amount, 430 * 600);
  assert.equal(r.subtotal, 258000 + 152000 + 192000);
  assert.equal(r.tax, Math.floor(r.subtotal * 0.08));
  assert.equal(r.total, r.subtotal + r.tax);
});

test('Nodus AI：請求書の明細の計算ちがいを見つける', async () => {
  const r = await nodus(env, { skill: 'invoice', text: '請求書' });
  assert.equal(r.allOk, false);
  assert.equal(r.rows.filter((x) => !x.ok).length, 1);
  assert.match(r.checks[0].text, /2,000 × 12 = 24,000円/);
});

test('Nodus AI：空の入力と不明なスキルは断る', async () => {
  await assert.rejects(nodus(env, { skill: 'estimate', text: '' }), /入力/);
  await assert.rejects(nodus(env, { skill: 'x', text: 'a' }), /スキル/);
});
