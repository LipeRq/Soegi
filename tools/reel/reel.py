#!/usr/bin/env python3
"""9:16 stills -> Instagram reel MP4 with synthesized BGM and UI sounds.

  python3 reel.py init     # create 5 dummy 9:16 images in input/
  python3 reel.py          # build out/reel.mp4 + out/contact_sheet.png
"""
import json, math, os, re, subprocess, sys, tempfile, wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.mp4'}


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def load_config(path):
    cfg = json.loads(Path(path).read_text(encoding='utf-8'))
    cfg['_dir'] = Path(path).resolve().parent
    return cfg


def inputs(cfg):
    d = cfg['_dir'] / cfg['input_dir']
    files = sorted(p for p in d.iterdir() if p.suffix.lower() in EXTS)
    n = len(cfg['cuts'])
    if len(files) < n:
        sys.exit(f'{d} に {n} 個の素材が必要です（いま {len(files)} 個）。`python3 reel.py init` でダミーを作れます')
    return files[:n]


# ---------------------------------------------------------------- init

def init(cfg):
    d = cfg['_dir'] / cfg['input_dir']
    d.mkdir(parents=True, exist_ok=True)
    W, H = cfg['width'], cfg['height']
    colors = [(242, 241, 236), (233, 241, 238), (246, 236, 234), (238, 240, 246), (30, 107, 106)]
    for i, bg in enumerate(colors[:len(cfg['cuts'])], 1):
        im = Image.new('RGB', (W, H), bg)
        g = ImageDraw.Draw(im)
        ink = (255, 255, 255) if sum(bg) < 300 else (29, 40, 40)
        big = ImageFont.load_default(size=220)
        small = ImageFont.load_default(size=56)
        g.text((W / 2, H * 0.40), f'CUT {i}', fill=ink, font=big, anchor='mm')
        g.text((W / 2, H * 0.52), f'{cfg["cuts"][i-1]["duration"]}s / {cfg["cuts"][i-1]["sfx"]}', fill=ink, font=small, anchor='mm')
        for k in range(1, 10):
            g.line([(0, H * k / 10), (W, H * k / 10)], fill=tuple(max(0, c - 18) for c in bg), width=2)
        im.save(d / f'{i:02d}_dummy.png')
    print(f'ダミー画像を {d} に作りました')


# ---------------------------------------------------------------- video

def cover(im, W, H):
    s = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((x, y, x + W, y + H))


def ease(t):
    return t * t * (3 - 2 * t)


def render_still(path, cut, seconds, cfg, out):
    W, H, fps = cfg['width'], cfg['height'], cfg['fps']
    OS = 2
    src = cover(Image.open(path).convert('RGB'), W * OS, H * OS)
    z0, z1 = cut['zoom']
    fx, fy = cut['focus']
    n = round(seconds * fps)
    ff = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(fps), '-i', '-',
                           '-c:v', 'libx264', '-preset', 'medium', '-crf', '12', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
    SW, SH = W * OS, H * OS
    for i in range(n):
        z = z0 + (z1 - z0) * ease(i / max(1, n - 1))
        cw, ch = SW / z, SH / z
        x0 = min(max(fx * SW - cw / 2, 0), SW - cw)
        y0 = min(max(fy * SH - ch / 2, 0), SH - ch)
        frame = src.resize((W, H), Image.LANCZOS, box=(x0, y0, x0 + cw, y0 + ch))
        ff.stdin.write(frame.tobytes())
    ff.stdin.close()
    if ff.wait():
        sys.exit('ffmpeg の書き出しに失敗しました')


def render_movie(path, seconds, cfg, out):
    W, H, fps = cfg['width'], cfg['height'], cfg['fps']
    run(['ffmpeg', '-y', '-loglevel', 'error', '-stream_loop', '-1', '-i', str(path), '-t', f'{seconds:.3f}', '-an',
         '-vf', f'scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},fps={fps}',
         '-c:v', 'libx264', '-preset', 'medium', '-crf', '12', '-pix_fmt', 'yuv420p', out])


def build_video(cfg, files, tmp):
    tr = cfg['transition']
    td = tr['duration'] if tr['type'] != 'cut' else 0.0
    segs = []
    for i, (f, cut) in enumerate(zip(files, cfg['cuts'])):
        seconds = cut['duration'] + (td if i < len(files) - 1 else 0)
        out = str(tmp / f'seg{i}.mp4')
        print(f'  カット{i+1}: {f.name}（{cut["duration"]}秒）')
        (render_movie if f.suffix.lower() == '.mp4' else lambda *a: render_still(a[0], cut, *a[1:]))(f, seconds, cfg, out)
        segs.append(out)
    out = str(tmp / 'video.mp4')
    args = ['ffmpeg', '-y', '-loglevel', 'error']
    for s in segs:
        args += ['-i', s]
    if td:
        parts, prev, t = [], '[0:v]', 0.0
        for i in range(1, len(segs)):
            t += cfg['cuts'][i - 1]['duration']
            lab = f'[v{i}]'
            parts.append(f'{prev}[{i}:v]xfade=transition={tr["type"]}:duration={td}:offset={t:.3f}{lab}')
            prev = lab
        graph = ';'.join(parts)
    else:
        graph = ''.join(f'[{i}:v]' for i in range(len(segs))) + f'concat=n={len(segs)}:v=1:a=0[v{len(segs)-1}]'
        prev = f'[v{len(segs)-1}]'
    args += ['-filter_complex', graph, '-map', prev, '-r', str(cfg['fps']), '-c:v', 'libx264', '-preset', 'slow', '-crf', '18', '-pix_fmt', 'yuv420p', out]
    run(args)
    return out


# ---------------------------------------------------------------- audio

def db(x):
    return 10 ** (x / 20)


def lowpass(x, sr, cutoff, slope=1.5):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    X *= 1 / np.sqrt(1 + (f / cutoff) ** (2 * slope * 2))
    return np.fft.irfft(X, len(x))


def env_exp(n, sr, attack, decay):
    t = np.arange(n) / sr
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-t / decay)


def tone(freq, seconds, sr, harmonics=((1, 1.0), (2, 0.25), (3, 0.08)), attack=0.005, decay=0.4):
    n = int(seconds * sr)
    t = np.arange(n) / sr
    y = sum(a * np.sin(2 * np.pi * freq * h * t) for h, a in harmonics)
    return y * env_exp(n, sr, attack, decay)


def place(buf, clip, at, sr, gain=1.0):
    i = int(at * sr)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(clip))
    buf[i:j] += clip[:j - i] * gain


NOTE = lambda m: 440 * 2 ** ((m - 69) / 12)


def bgm(total, sr, bpm):
    n = int(total * sr)
    out = np.zeros(n)
    beat = 60 / bpm
    bar = beat * 4
    chords = [[53, 57, 60, 64], [52, 55, 59, 62], [50, 53, 57, 60], [48, 52, 55, 59]]  # Fmaj7 Em7 Dm7 Cmaj7
    bass = [41, 40, 38, 36]
    t = 0.0
    k = 0
    pad = np.zeros(n)
    while t < total:
        ch = chords[k % 4]
        L = int(bar * sr) + int(0.6 * sr)
        tt = np.arange(L) / sr
        env = np.clip(tt / 0.8, 0, 1) * np.clip((bar + 0.6 - tt) / 0.6, 0, 1)
        p = sum(np.sin(2 * np.pi * NOTE(m) * tt) + 0.5 * np.sin(2 * np.pi * NOTE(m) * 1.004 * tt) for m in ch) * env * 0.08
        place(pad, p, t, sr)
        for s, (pos, idx) in enumerate([(0, 0), (1.5, 2), (2, 1), (3, 3)]):
            ep = tone(NOTE(ch[idx] + 12), 1.6, sr, ((1, 1), (2, .35), (3, .12), (4, .05)), 0.004, 0.55)
            ep *= 1 + 0.15 * np.sin(2 * np.pi * 5 * np.arange(len(ep)) / sr)
            place(out, ep, t + pos * beat, sr, 0.11)
        place(out, tone(NOTE(bass[k % 4]), bar, sr, ((1, 1), (2, .2)), 0.01, 0.9), t, sr, 0.22)
        for b in range(4):
            bt = t + b * beat
            if b in (0, 2):
                L2 = int(0.35 * sr); x = np.arange(L2) / sr
                f = 55 + 70 * np.exp(-x / 0.04)
                kick = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-x / 0.12)
                place(out, kick, bt, sr, 0.30)
            if b in (1, 3):
                L3 = int(0.18 * sr)
                sn = np.random.default_rng(b + k).normal(0, 1, L3) * np.exp(-np.arange(L3) / sr / 0.05)
                place(out, lowpass(sn, sr, 2500), bt, sr, 0.05)
            for e in (0, 0.5):
                L4 = int(0.05 * sr)
                hh = np.random.default_rng(1000 + b * 7 + k).normal(0, 1, L4) * np.exp(-np.arange(L4) / sr / 0.012)
                place(out, hh, bt + e * beat, sr, 0.012)
        t += bar
        k += 1
    mix = lowpass(out + pad, sr, 5000)
    return mix / (np.max(np.abs(mix)) + 1e-9)


def sfx(kind, sr):
    if kind == 'whoosh':
        n = int(0.55 * sr); t = np.arange(n) / sr
        noise = np.random.default_rng(7).normal(0, 1, n)
        y = np.zeros(n)
        for a, b in ((0, n // 3), (n // 3, 2 * n // 3), (2 * n // 3, n)):
            seg = lowpass(noise[a:b], sr, 600 + 3400 * (a / n))
            y[a:b] = seg
        env = np.sin(np.pi * np.clip(t / 0.55, 0, 1)) ** 2
        return lowpass(y * env, sr, 4000)
    if kind == 'chime':
        a = tone(NOTE(76), 0.9, sr, ((1, 1), (2, .3), (3, .1)), 0.004, 0.35)
        b = tone(NOTE(81), 1.2, sr, ((1, 1), (2, .3), (3, .1)), 0.004, 0.45)
        y = np.zeros(int(1.4 * sr)); place(y, a, 0, sr); place(y, b, 0.12, sr)
        return y
    if kind == 'alert':
        y = np.zeros(int(0.7 * sr))
        for at in (0, 0.18):
            place(y, tone(NOTE(72), 0.3, sr, ((1, 1), (3, .2), (5, .06)), 0.003, 0.07), at, sr)
        return lowpass(y, sr, 3500)
    if kind == 'pop':
        n = int(0.25 * sr); t = np.arange(n) / sr
        f = 300 + 900 * np.exp(-t / 0.03)
        return np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t / 0.06)
    return np.zeros(1)


def build_audio(cfg, total, tmp):
    A = cfg['audio']; sr = A['sample_rate']
    music = bgm(total, sr, A['bpm']) * db(A['bgm_db'])
    fade = int(A['fade_out'] * sr)
    music[-fade:] *= np.cos(np.linspace(0, np.pi / 2, fade)) ** 2
    fx = np.zeros_like(music)
    t = 0.0
    for cut in cfg['cuts']:
        if cut.get('sfx'):
            s = sfx(cut['sfx'], sr)
            place(fx, s / (np.max(np.abs(s)) + 1e-9), t + cut.get('sfx_at', 0), sr, db(A['sfx_db']))
        t += cut['duration']
    mix = music + fx
    mix *= db(-1) / max(np.max(np.abs(mix)), 1e-9)
    stereo = np.stack([mix, mix], 1)
    path = str(tmp / 'mix.wav')
    with wave.open(path, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((stereo * 32767).astype('<i2').tobytes())
    return path


def mux(cfg, video, audio, out):
    A = cfg['audio']
    p = subprocess.run(['ffmpeg', '-hide_banner', '-i', audio, '-af', f'loudnorm=I={A["loudness_lufs"]}:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-'],
                       capture_output=True, text=True)
    m = json.loads(re.search(r'\{[^{}]*"input_i"[^{}]*\}', p.stderr).group(0))
    gain = A['loudness_lufs'] - float(m['input_i'])
    for _ in range(5):
        ln = f'volume={gain:.2f}dB,alimiter=limit=0.84:attack=5:release=60:level=false'
        e = subprocess.run(['ffmpeg', '-hide_banner', '-i', audio, '-af', f'{ln},ebur128', '-f', 'null', '-'], capture_output=True, text=True).stderr
        got = float(re.findall(r'I:\s+(-?[\d.]+) LUFS', e)[-1])
        if abs(got - A['loudness_lufs']) < 0.3:
            break
        gain += A['loudness_lufs'] - got
    run(['ffmpeg', '-y', '-loglevel', 'error', '-i', video, '-i', audio, '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
         '-af', f'{ln},aresample={A["sample_rate"]}', '-c:a', 'aac', '-b:a', A['bitrate'], '-ar', str(A['sample_rate']),
         '-shortest', '-movflags', '+faststart', out])


# ---------------------------------------------------------------- verify

def probe(out):
    j = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', out], capture_output=True, text=True).stdout)
    v = next(s for s in j['streams'] if s['codec_type'] == 'video')
    a = [s for s in j['streams'] if s['codec_type'] == 'audio']
    vol = subprocess.run(['ffmpeg', '-hide_banner', '-i', out, '-map', '0:a', '-af', 'ebur128', '-f', 'null', '-'], capture_output=True, text=True).stderr
    lufs = float(re.findall(r'I:\s+(-?[\d.]+) LUFS', vol)[-1]) if a else None
    num, den = map(int, v['r_frame_rate'].split('/'))
    return dict(w=v['width'], h=v['height'], fps=num / den, pix=v['pix_fmt'], audio=bool(a),
                arate=int(a[0]['sample_rate']) if a else None, dur=float(j['format']['duration']), lufs=lufs)


def contact_sheet(cfg, out, sheet):
    W, H = cfg['width'], cfg['height']
    td = cfg['transition']['duration'] if cfg['transition']['type'] != 'cut' else 0
    shots, t = [], 0.0
    for i, cut in enumerate(cfg['cuts']):
        shots.append((f'cut{i+1} middle', t + cut['duration'] / 2))
        if i < len(cfg['cuts']) - 1:
            b = t + cut['duration']
            shots.append((f'{i+1}>{i+2} before', b - 0.10))
            shots.append((f'{i+1}>{i+2} sliding', b + td / 2))
            shots.append((f'{i+1}>{i+2} after', b + td + 0.10))
        t += cut['duration']
    tw, th = 270, 480
    cols = 4
    rows = math.ceil(len(shots) / cols)
    font = ImageFont.load_default(size=18)
    S = Image.new('RGB', (cols * (tw + 12) + 12, rows * (th + 40) + 12), 'white')
    with tempfile.TemporaryDirectory() as td_:
        for k, (label, ts) in enumerate(shots):
            f = Path(td_) / f'{k}.png'
            run(['ffmpeg', '-y', '-loglevel', 'error', '-ss', f'{ts:.3f}', '-i', out, '-frames:v', '1', str(f)])
            im = Image.open(f).convert('RGBA')
            ov = Image.new('RGBA', im.size, (0, 0, 0, 0)); g = ImageDraw.Draw(ov)
            red = (230, 40, 40, 70); edge = (230, 40, 40, 200)
            for box in ((0, 0, W, H * .12), (0, H * .70, W, H), (W * .85, 0, W, H)):
                g.rectangle(box, fill=red, outline=edge, width=4)
            im = Image.alpha_composite(im, ov).convert('RGB').resize((tw, th), Image.LANCZOS)
            x, y = 12 + (k % cols) * (tw + 12), 12 + (k // cols) * (th + 40)
            S.paste(im, (x, y))
            ImageDraw.Draw(S).text((x, y + th + 6), f'{ts:5.2f}s  {label}', fill=(30, 30, 30), font=font)
    S.save(sheet)


# ---------------------------------------------------------------- main

def build(cfg):
    files = inputs(cfg)
    out = cfg['_dir'] / cfg['output']
    out.parent.mkdir(parents=True, exist_ok=True)
    total = sum(c['duration'] for c in cfg['cuts'])
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        print('映像を作っています')
        video = build_video(cfg, files, tmp)
        print('音を作っています')
        audio = build_audio(cfg, total, tmp)
        mux(cfg, video, audio, str(out))
    r = probe(str(out))
    checks = [
        ('解像度 1080x1920', (r['w'], r['h']) == (cfg['width'], cfg['height'])),
        (f'フレームレート {cfg["fps"]}fps', abs(r['fps'] - cfg['fps']) < 0.01),
        ('yuv420p', r['pix'] == 'yuv420p'),
        ('音声あり 48kHz', r['audio'] and r['arate'] == cfg['audio']['sample_rate']),
        (f'総尺 {total:.2f}秒（実測 {r["dur"]:.2f}秒）', abs(r['dur'] - total) < 0.15),
        (f'無音でない（{r["lufs"]} LUFS）', r['lufs'] is not None and r['lufs'] > -30),
    ]
    sheet = out.with_name('contact_sheet.png')
    contact_sheet(cfg, str(out), str(sheet))
    for name, ok in checks:
        print(('  OK  ' if ok else '  NG  ') + name)
    print(f'出力：{out}\n確認用：{sheet}')
    if not all(ok for _, ok in checks):
        sys.exit(1)


if __name__ == '__main__':
    args = sys.argv[1:]
    cfg = load_config(HERE / 'config.json')
    if args[:1] == ['init']:
        init(cfg)
    else:
        build(cfg)
