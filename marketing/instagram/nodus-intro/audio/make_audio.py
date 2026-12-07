"""リールの音（ナレーション＋BGM＋効果音）を作る。

    python make_audio.py <出力フォルダ>

- ナレーション：OpenJTalk（pyopenjtalk）で読み上げ、場面の時間に置く。収まらない行だけ少し速く読む。
- BGM：この場で音を合成する（既存の曲を使わないので、著作権の心配がない）。
  0〜4.2秒（夜の場面）は Am の低い音と時計の音、4.2秒から C–Am–F–G をピアノと柔らかい和音で。
  9秒から軽いリズム、23.2秒（ロゴ）で鐘を鳴らして C に着地し、最後は消えていく。
- 効果音：場面の切り替え（斜めの帯）に風の音、書類が積み上がるところに小さな音。
- ナレーションの間は BGM を下げる。出力は 48kHz の WAV（voice.wav・bgm.wav・mix.wav）。
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np
import pyopenjtalk

SR = 48000
DUR = 29.0
N = int(SR * DUR)
rng = np.random.default_rng(7)

# ------------------------------------------------------------------ ナレーション（開始の秒、終わってほしい秒、文）
LINES = [
    (0.35, 4.10, "見積、請求、問い合わせ。ぜんぶ、手作業ですか？"),
    (4.75, 8.95, "私たちは、現場と、データと、仕組みを結ぶ会社です。"),
    (9.45, 12.30, "ファックスの注文から、見積書の下書き。"),
    (12.75, 15.55, "請求書の、まとめてチェック。"),
    (16.00, 18.90, "売上の見える化まで。"),
    (19.45, 23.15, "入れて終わりにせず、毎月のふり返りで、一緒に育てます。"),
    (24.60, 28.60, "まずは無料相談、六十分から。"),
]


def trim(x: np.ndarray, thr: float = 0.02) -> np.ndarray:
    idx = np.where(np.abs(x) > thr * np.abs(x).max())[0]
    return x[max(0, idx[0] - 480): idx[-1] + 2400] if len(idx) else x


def speak(text: str, room: float) -> tuple[np.ndarray, float]:
    """場面に収まる速さで読む（1.15倍から始め、収まらなければ少しずつ速く。1.45倍まで）。"""
    for speed in (1.15, 1.22, 1.3, 1.38, 1.45):
        x, sr = pyopenjtalk.tts(text, speed=speed)
        x = trim(x.astype(np.float64))
        if sr != SR:
            x = np.interp(np.arange(0, len(x), sr / SR), np.arange(len(x)), x)
        if len(x) / SR <= room:
            break
    return x / np.abs(x).max() * 0.9, speed


def voice_track() -> tuple[np.ndarray, list]:
    v = np.zeros(N)
    info = []
    for start, end, text in LINES:
        x, speed = speak(text, end - start)
        i = int(start * SR)
        v[i: i + len(x)] += x[: N - i]
        info.append((start, round(start + len(x) / SR, 2), end, speed, text))
    return v, info


# ------------------------------------------------------------------ 音の部品
def env(n: int, a: float, d: float, sustain: float = 1.0, r: float = 0.0) -> np.ndarray:
    t = np.arange(n) / SR
    e = np.minimum(1, t / max(a, 1e-4)) * (sustain + (1 - sustain) * np.exp(-t / max(d, 1e-4)))
    if r > 0:
        e *= np.minimum(1, (n / SR - t) / r)
    return e


def mtof(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def piano(m: int, dur: float, vel: float = 1.0) -> np.ndarray:
    """柔らかいピアノに近い音（倍音ごとに速く減衰させる）。"""
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = mtof(m)
    y = np.zeros(n)
    for k, amp in enumerate([1, .42, .22, .12, .06, .03], start=1):
        y += amp * np.sin(2 * np.pi * f * k * t * (1 + .0004 * k)) * np.exp(-t * (1.6 + .9 * k))
    return vel * y * env(n, .004, 10, 1, .05)


def pad(ms: list[int], dur: float, vol: float = 1.0) -> np.ndarray:
    """ゆっくり立ち上がる和音（少しずらした音を重ねて、やわらかく）。"""
    n = int(dur * SR)
    t = np.arange(n) / SR
    y = np.zeros(n)
    for m in ms:
        f = mtof(m)
        for det in (-0.12, 0.0, 0.11):
            ff = f * 2 ** (det / 12)
            y += np.sin(2 * np.pi * ff * t) + .18 * np.sin(2 * np.pi * 2 * ff * t) + .05 * np.sin(2 * np.pi * 3 * ff * t)
    y /= len(ms) * 3
    return vol * y * env(n, .6, 10, 1, .8)


def kick() -> np.ndarray:
    n = int(.32 * SR)
    t = np.arange(n) / SR
    f = 46 + 90 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)


def shaker() -> np.ndarray:
    n = int(.09 * SR)
    x = rng.standard_normal(n)
    x = np.diff(x, prepend=0)          # 高い音だけ残す
    return x * np.exp(-np.arange(n) / SR * 45) * .25


def tick() -> np.ndarray:
    n = int(.03 * SR)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * 2600 * t) + .5 * np.sin(2 * np.pi * 4100 * t)) * np.exp(-t * 260)


def whoosh(dur: float = .7) -> np.ndarray:
    n = int(dur * SR)
    x = rng.standard_normal(n)
    out = np.zeros(n)
    t = np.linspace(0, 1, n)
    # 移動平均の幅を変えて、低い音から高い音へ（帯が通る感じ）
    for w, wt in ((40, (1 - t)), (12, np.sin(np.pi * t)), (3, t)):
        k = np.ones(w) / w
        out += np.convolve(x, k, mode="same") * wt
    return out * np.sin(np.pi * t) ** 2 * .22


def bell(m: int) -> np.ndarray:
    n = int(2.4 * SR)
    t = np.arange(n) / SR
    f = mtof(m)
    y = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t * d) for r, a, d in ((1, 1, 1.4), (2.76, .4, 2.6), (5.4, .2, 4), (8.9, .08, 6)))
    return y * env(n, .002, 10)


def put(track: np.ndarray, x: np.ndarray, at: float, gain: float = 1.0) -> None:
    i = int(at * SR)
    if i >= N:
        return
    seg = x[: N - i]
    track[i: i + len(seg)] += gain * seg


# ------------------------------------------------------------------ BGM
def bgm() -> np.ndarray:
    music = np.zeros(N)
    fx = np.zeros(N)
    beat = .6                                 # 100 BPM
    # 夜（0〜4.2秒）：Am の低い和音、時計の音、低い脈
    put(music, pad([45, 52, 60, 64], 4.6, .55), 0.0)
    for k in range(7):
        put(fx, tick(), .1 + k * beat, .35)
        put(music, piano(33, .5, .35), .1 + k * beat)
    for at in (1.25, 1.55, 1.85):             # 書類が積み上がる
        put(fx, piano(88, .25, .25), at)
    # 4.2秒から：C – Am – F – G（1小節 2.4秒）
    prog = [([48, 55, 60, 64, 67], [60, 64, 67, 72]), ([45, 52, 57, 60, 64], [57, 60, 64, 69]),
            ([41, 48, 53, 57, 60], [53, 57, 60, 65]), ([43, 50, 55, 59, 62], [55, 59, 62, 67])]
    t0, bar = 4.2, 2.4
    k = 0
    while t0 + k * bar < 23.2:
        at = t0 + k * bar
        chord, arp = prog[k % 4]
        put(music, pad(chord[1:], bar + .9, .5), at)
        put(music, piano(chord[0] - 12, bar, .55), at)                       # 低い音
        pattern = [0, 1, 2, 3, 2, 1, 2, 3]
        for j, p in enumerate(pattern):                                      # 8分音符の分散和音
            vel = .32 if j % 2 else .42
            if at + j * beat / 2 < 23.2:
                put(music, piano(arp[p] + (12 if j == 3 else 0), 1.2, vel), at + j * beat / 2)
        if at >= 9.0 - 1e-6:
            for b in range(4):
                if b in (0, 2):
                    put(music, kick(), at + b * beat, .55)
                put(fx, shaker(), at + b * beat + beat / 2, .5)
        k += 1
    # 23.2秒（ロゴ）：鐘と C に着地して、消えていく
    put(fx, bell(84), 23.25, .35)
    put(music, pad([48, 55, 60, 64, 71], 6.0, .6), 23.2)
    for j, m in enumerate([60, 64, 67, 71, 72, 76]):
        put(music, piano(m, 2.5, .38), 23.3 + j * .45)
    put(music, piano(36, 5.5, .6), 23.2)
    # 斜めの切り替えの音
    for at in (4.2, 9.0, 19.0, 23.2):
        put(fx, whoosh(.65), at - .1, 1.0)
    for at in (12.3, 15.6):
        put(fx, whoosh(.5), at - .1, .6)
    # 終わりは消えていく
    fade = np.ones(N)
    i0 = int(27.6 * SR)
    fade[i0:] = np.linspace(1, 0, N - i0) ** 1.5
    return music * fade, fx * fade


def duck(voice: np.ndarray, depth: float = .42) -> np.ndarray:
    """声が出ている間、BGM を下げる（なめらかに）。"""
    hop = 480
    lvl = np.abs(voice[: len(voice) // hop * hop]).reshape(-1, hop).max(axis=1)
    on = (lvl > .03).astype(float)
    g = np.ones_like(on)
    cur = 1.0
    for i, o in enumerate(on):
        target = depth if o else 1.0
        rate = .25 if target < cur else .06        # 下げるのは速く、戻すのはゆっくり
        cur += (target - cur) * rate
        g[i] = cur
    g = np.repeat(g, hop)
    return np.concatenate([g, np.ones(N - len(g))])


def write(path: Path, x: np.ndarray) -> None:
    x = np.clip(x, -1, 1)
    st = np.stack([x, x], axis=1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((st * 32767).astype(np.int16).tobytes())


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    v, info = voice_track()
    for s, e, limit, speed, text in info:
        print(f"{s:5.2f}–{e:5.2f}（{limit:5.2f}まで）×{speed} {text}{'  ※はみ出し' if e > limit else ''}")
    music, fx = bgm()
    music = music / np.abs(music).max() * .5
    fx = fx / np.abs(fx).max() * .35
    g = duck(v)
    write(out / "voice.wav", v * .9)
    write(out / "bgm.wav", music + fx)
    write(out / "mix.wav", v * .9 + (music * g + fx * (.5 + .5 * g)) * .55)
    print("wrote", out)
