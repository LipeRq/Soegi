#!/usr/bin/env python3
"""Nodus AI CM (no images): HTML motion graphics + synthesized BGM/SE -> out/nodus-ai-cm.mp4

  python3 cm.py
"""
import subprocess, sys, tempfile, wave
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'reel'))
import reel  # noqa: E402

SECONDS = 31.0
CUES = [  # (秒, 効果音, 音量dB)
    (0.15, 'pop', -12), (0.50, 'pop', -12), (0.85, 'pop', -12), (1.35, 'alert', -8), (2.05, 'whoosh', -10),
    (2.95, 'whoosh', -8), (3.5, 'chime', -8), (5.55, 'whoosh', -10), (9.9, 'chime', -7),
    (11.15, 'whoosh', -10), (13.3, 'alert', -6), (14.1, 'pop', -8), (16.35, 'whoosh', -10), (19.0, 'chime', -8),
    (20.95, 'whoosh', -10), (23.6, 'chime', -7), (24.95, 'whoosh', -10),
    (25.5, 'pop', -14), (25.68, 'pop', -14), (25.86, 'pop', -14), (26.04, 'pop', -14), (26.22, 'pop', -14),
    (27.25, 'whoosh', -9), (28.7, 'pop', -6),
]
CFG = {'width': 1080, 'height': 1920, 'fps': 30, 'transition': {'type': 'cut', 'duration': 0}, 'cuts': [],
       'audio': {'sample_rate': 48000, 'bpm': 92, 'bgm_db': -16, 'fade_out': 1.5, 'loudness_lufs': -14, 'bitrate': '192k'}}


def audio(path):
    A = CFG['audio']; sr = A['sample_rate']
    music = reel.bgm(SECONDS, sr, A['bpm']) * reel.db(A['bgm_db'])
    f = int(A['fade_out'] * sr); music[-f:] *= np.cos(np.linspace(0, np.pi / 2, f)) ** 2
    for at, kind, gain in CUES:
        s = reel.sfx(kind, sr)
        reel.place(music, s / (np.max(np.abs(s)) + 1e-9), at, sr, reel.db(gain))
    music *= reel.db(-1) / max(np.max(np.abs(music)), 1e-9)
    st = (np.stack([music, music], 1) * 32767).astype('<i2')
    with wave.open(path, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes(st.tobytes())


def main():
    out = HERE / 'out' / 'nodus-ai-cm.mp4'; out.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        v, a = f'{t}/v.mp4', f'{t}/a.wav'
        print('映像を作っています')
        subprocess.run(['node', str(HERE / 'render.mjs'), v, str(SECONDS), '30'], check=True)
        print('音を作っています')
        audio(a)
        reel.mux(CFG, v, a, str(out))
    r = reel.probe(str(out))
    print(f"  {r['w']}x{r['h']} {r['fps']:.0f}fps {r['pix']} 音声{r['arate']}Hz 尺{r['dur']:.2f}秒 {r['lufs']} LUFS")
    reel.contact_sheet({**CFG, 'cuts': [{'duration': d} for d in (3.0, 2.6, 5.6, 5.2, 4.6, 4.0, 2.3, 3.7)]}, str(out), str(out.with_name('cm_check.png')))
    print(f'出力：{out}')


if __name__ == '__main__':
    main()
