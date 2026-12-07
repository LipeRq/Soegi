"""リールの BGM（生楽器の音源で演奏）と効果音を作る。ナレーションなし。

    python make_bgm.py <出力フォルダ>
    → bgm.mid（譜面）、sfx.wav（効果音）。演奏は render_bgm.sh（FluidSynth＋FluidR3_GM）

「AIっぽさ」を避けるためにしていること：
- 合成音ではなく、録音した楽器の音（FluidR3_GM：Rhodes、アコースティックベース、ブラシのドラム、ヴィブラフォン）
- よくある C–Am–F–G の繰り返しと、8分音符の均一な分散和音をやめる。F のキーで ii–V の動きを入れた小さなジャズの編成
- 人の演奏のように、8分音符をはね（スウィング）、タイミングと強さを少しずつ揺らす。押さえる位置（ボイシング）も手の届く形
- 場面の切り替えにシュッという音を足さない。ドラムのブラシのこすりで流れをつなぐ
- 効果音は画面で何かが起きる所だけ（紙がすべる、ペンでチェック、キーを打つ）。音量は小さく
場面：0–4.2 夜（静かに入る）／4.2 会社の紹介（ベースと旋律）／9.0 仕事の例（ドラムが入る）／
      19 約束（旋律が戻る）／23.4 ロゴ（F に着地して余韻）／29 終わり
"""
from __future__ import annotations

import struct
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48000
DUR = 29.0
rng = np.random.default_rng(11)
BEAT = .6            # 100 BPM
BAR0 = 4.2           # 1小節目の頭（会社の紹介に切り替わる所）
SWING = .58          # 8分音符のはね（.5 でまっすぐ）


def at(bar: float, beat: float = 0.0) -> float:
    """小節と拍（0始まり、.5 は裏の8分）を秒に。裏の8分ははねる。"""
    whole, frac = divmod(beat, 1.0)
    if abs(frac - .5) < 1e-6:
        frac = SWING
    return BAR0 + (bar * 4 + whole + frac) * BEAT


# ------------------------------------------------------------------ 譜面（秒, ch, note, vel, 長さ秒）
EP, BASS, VIB, DR = 0, 1, 2, 9
notes: list[tuple[float, int, int, int, float]] = []


def play(t: float, ch: int, n: int, vel: int, dur: float, human: bool = True) -> None:
    if human:
        t += rng.normal(0, .009)
        vel = int(np.clip(vel + rng.integers(-7, 8), 1, 127))
    notes.append((max(0.0, t), ch, n, vel, dur))


def chord(t: float, ns: list[int], vel: int, dur: float, roll: float = .012) -> None:
    """和音。人の手のように、下の音から少しずつずらして弾く。"""
    for i, n in enumerate(sorted(ns)):
        play(t + i * roll * rng.uniform(.6, 1.4), EP, n, vel - i * 2, dur)


V = {  # 手の届く押さえ方（根音はベース）
    "Fmaj9": [57, 60, 64, 67], "Gm9": [58, 62, 65, 69], "C13": [58, 64, 69], "Am7": [55, 60, 64, 69],
    "Dm9": [60, 64, 65, 69], "Bbmaj9": [57, 60, 62, 65], "C9sus": [58, 62, 65, 67],
}
ROOT = {"Fmaj9": 41, "Gm9": 43, "C13": 36, "Am7": 45, "Dm9": 38, "Bbmaj9": 46, "C9sus": 36}
LOOP = [[("Fmaj9", 4)], [("Gm9", 2), ("C13", 2)], [("Am7", 2), ("Dm9", 2)], [("Bbmaj9", 2), ("C9sus", 2)]]

# 0–4.2 夜：Dm9 をそっと、上で1音、Bb から C へ押し出して 4.2 で F に入る
chord(.12, [50] + V["Dm9"], 46, 2.6, roll=.03)
play(1.45, EP, 77, 34, 1.0)
play(2.4, BASS, 46, 58, 1.1); chord(2.4, V["Bbmaj9"], 44, 1.1)
play(3.55, BASS, 36, 62, .6); chord(3.55, V["C9sus"], 48, .6)          # 拍の前に入る（食い）
play(3.0, DR, 40, 46, 1.2); play(3.6, DR, 40, 64, .6)                    # ブラシのこすりで盛り上げる

# 4.2–23.4：8小節（4小節の進行を2回）。和音は次の和音まで鳴らし、ベースはほぼ音の長さいっぱい（切れ目を作らない）
starts = []
for bar in range(8):
    beat = 0
    for name, length in LOOP[bar % 4]:
        early = bar in (1, 3, 5, 7) and beat == 2           # 2つ目の和音は裏から食って入る（毎回ではない）
        starts.append((at(bar, beat - .5) if early else at(bar, beat), at(bar, beat), name, length, bar, beat))
        beat += length
for i, (tc, t, name, length, bar, beat) in enumerate(starts):
    nxt_c = starts[i + 1][0] if i + 1 < len(starts) else at(8, 0)
    chord(tc, V[name], 50 if bar < 2 else 46, nxt_c - tc + .04)
    if length == 4:                                           # 長い小節は 3拍裏に、上の2音だけ軽く足す
        for n in V[name][-2:]:
            play(at(bar, 2.5), EP, n + 12, 30, BEAT * 1.4)
    half = length * BEAT / (2 if length == 4 else 1)
    play(t, BASS, ROOT[name], 76, half * .95)
    if length == 4:
        play(at(bar, 2), BASS, ROOT[name] + 7, 66, half * (.75 if bar % 2 == 1 else .95))
for bar in range(1, 8, 2):                                    # 小節の終わりに、次の根音へ半音で近づく
    nxt = LOOP[(bar + 1) % 4][0][0]
    play(at(bar, 3.5), BASS, ROOT[nxt] + 1, 60, BEAT * .45)

# 旋律（ヴィブラフォン）：会社の紹介と、約束の所だけ。仕事の例の間は休む
MEL = [
    (0, .5, 72, .35), (0, 1, 76, .9), (0, 2.5, 74, .35), (0, 3, 72, 1.1),
    (1, .5, 70, .35), (1, 1, 69, .9), (1, 2.5, 67, .35), (1, 3, 64, 1.2),
    (6, 0, 76, .9), (6, 2, 74, .3), (6, 2.5, 72, .35), (6, 3, 69, 1.0),
    (7, 0, 74, .9), (7, 2, 72, .3), (7, 2.5, 70, .35), (7, 3, 67, 1.2),
]
for b, bt, n, d in MEL:
    play(at(b, bt), VIB, n, 62, d)

# ドラム（ブラシ）：4.2–9 はライドだけ薄く、9.0 から。終わりの前に小さなフィル
for bar in range(8):
    for b in range(4):
        t = at(bar, b)
        if bar < 2:
            if b in (0, 2):
                play(t, DR, 51, 30, .3)
            continue
        light = bar >= 6
        play(t, DR, 40, 34 if light else 40, .55)                       # こする
        if b in (1, 3):
            play(t, DR, 38, 52 if light else 60, .2)                    # 2・4拍のタップ
            play(t, DR, 44, 34, .2)
        if b == 0:
            play(t, DR, 36, 50, .3)
        play(t, DR, 51, 34, .3)                                          # ライドのはね
        if b in (1, 3):
            play(at(bar, b + .5), DR, 51, 26, .2)
play(at(1, 3.5), DR, 38, 44, .1); play(at(1, 3.75), DR, 38, 50, .1)      # 9.0 に入る前のフィル
play(at(7, 3), DR, 38, 46, .1); play(at(7, 3.5), DR, 38, 54, .1); play(at(7, 3.75), DR, 39, 58, .1)

# 23.4 ロゴ：F に着地。ヴィブラフォンをゆっくり鳴らして余韻
END = at(8, 0)
play(END, BASS, 29, 80, 4.5)
chord(END, [53] + V["Fmaj9"], 54, 5.0, roll=.05)
for i, n in enumerate([77, 81, 84, 88]):
    play(END + .2 + i * .32, VIB, n, 56 - i * 4, 3.5)
play(END, DR, 51, 44, 2.0); play(END, DR, 36, 46, .4)


# ------------------------------------------------------------------ MIDI に書く
def vlq(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(out)


def write_midi(path: Path) -> None:
    tpq = 480
    tick = lambda s: int(round(s / BEAT * tpq))
    ev = []
    for t, ch, n, vel, d in notes:
        ev.append((tick(t), 1, bytes([0x90 | ch, n, vel])))
        ev.append((tick(t + d), 0, bytes([0x80 | ch, n, 0])))
    ev.sort(key=lambda e: (e[0], e[1]))
    head = bytes([0xFF, 0x51, 3]) + (600000).to_bytes(3, "big")                # 100 BPM
    setup = [bytes([0xC0 | EP, 4]), bytes([0xC0 | BASS, 32]), bytes([0xC0 | VIB, 11]), bytes([0xC0 | DR, 40]),
             bytes([0xB0 | EP, 91, 52]), bytes([0xB0 | VIB, 91, 70]), bytes([0xB0 | BASS, 91, 25]), bytes([0xB0 | DR, 91, 45]),
             bytes([0xB0 | EP, 10, 52]), bytes([0xB0 | VIB, 10, 78]), bytes([0xB0 | BASS, 10, 64]), bytes([0xB0 | DR, 10, 64]),
             bytes([0xB0 | EP, 7, 100]), bytes([0xB0 | VIB, 7, 78]), bytes([0xB0 | BASS, 7, 112]), bytes([0xB0 | DR, 7, 96])]
    data = b"\x00" + head + b"".join(b"\x00" + s for s in setup)
    last = 0
    for tk, _, msg in ev:
        data += vlq(tk - last) + msg
        last = tk
    data += b"\x00\xFF\x2F\x00"
    path.write_bytes(b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpq) + b"MTrk" + struct.pack(">I", len(data)) + data)


# ------------------------------------------------------------------ 効果音（画面で何かが起きる所だけ）
N = int(SR * DUR)


def band(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(X, len(x))


def paper(dur: float = .24) -> np.ndarray:
    """紙がすべって置かれる音：ざらつきのある雑音と、置いたときの軽い音。"""
    n = int(dur * SR)
    t = np.arange(n) / SR
    grain = np.repeat(rng.random(n // 240 + 1), 240)[:n]
    grain = np.convolve(grain, np.ones(120) / 120, mode="same")
    x = band(rng.standard_normal(n), 1200, 7500) * (.4 + grain)
    x *= np.minimum(1, t / .02) * np.exp(-t / (dur * .3))
    thud_n = int(.06 * SR)
    th = np.zeros(n)
    tt = np.arange(thud_n) / SR
    th[n - thud_n - int(.02 * SR): n - int(.02 * SR)] = (np.sin(2 * np.pi * 170 * tt) * .6 + band(rng.standard_normal(thud_n), 200, 2500) * .5) * np.exp(-tt * 70)
    return (x * .7 + th * .5) / 1.2


def pen() -> np.ndarray:
    """ペンで紙にチェックを書く音（2画）。"""
    out = np.zeros(int(.3 * SR))
    for s, d in ((0, .06), (.08, .16)):
        n = int(d * SR)
        t = np.arange(n) / SR
        x = band(rng.standard_normal(n), 2500, 9000) * (1 + .5 * np.sin(2 * np.pi * 60 * t)) * np.sin(np.pi * t / d) ** .7
        out[int(s * SR): int(s * SR) + n] += x
    return out * .6


def key() -> np.ndarray:
    """キーボードを1回打つ音（押す音と、底に当たる音）。"""
    n = int(.05 * SR)
    t = np.arange(n) / SR
    body = rng.uniform(260, 340)
    a = band(rng.standard_normal(n), 1500, 6000) * np.exp(-t * 400)
    b = np.sin(2 * np.pi * body * t) * np.exp(-t * 140) * .5
    d = int(rng.uniform(.012, .02) * SR)
    c = np.zeros(n)
    c[d:] = band(rng.standard_normal(n - d), 800, 4000) * np.exp(-np.arange(n - d) / SR * 300) * .6
    return (a + b + c) * rng.uniform(.75, 1.0)


def put(track: np.ndarray, x: np.ndarray, t: float, g: float) -> None:
    i = int(t * SR)
    seg = x[: N - i]
    track[i: i + len(seg)] += g * seg


def sfx() -> np.ndarray:
    tr = np.zeros(N)
    for t in (1.2, 1.5, 1.8):                 # 書類のカードが積み上がる
        put(tr, paper(), t, rng.uniform(.55, .7))
    for t, g in ((9.28, .5), (9.98, .45), (12.58, .45)):   # 注文書・見積・請求の表が出る
        put(tr, paper(.28), t, g)
    put(tr, pen(), 14.38, .9)                 # 「直した」
    url = "withsoegi.jp"
    for i in range(len(url)):                 # サイト名を打つ
        put(tr, key(), 25.4 + i * (1.0 / len(url)) + rng.normal(0, .012), .8)
    return tr


def write_wav(path: Path, x: np.ndarray) -> None:
    x = x / max(1e-9, np.abs(x).max()) * .5
    st = np.stack([x, x], axis=1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((st * 32767).astype(np.int16).tobytes())


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    write_midi(out / "bgm.mid")
    write_wav(out / "sfx.wav", sfx())
    print(f"wrote {len(notes)} notes, end chord at {END:.2f}s")
