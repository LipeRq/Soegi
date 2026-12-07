#!/usr/bin/env bash
# BGM を演奏して、効果音を重ね、動画に入れる。
#   bash render_bgm.sh <作業フォルダ> <無音の動画> <出力の動画>
# 要るもの：python3（numpy）、fluidsynth、FluidR3_GM.sf2（apt の fluid-soundfont-gm）、ffmpeg
set -euo pipefail
W="$1"; VIDEO="$2"; OUT="$3"
HERE="$(cd "$(dirname "$0")" && pwd)"
SF2="${SF2:-/usr/share/sounds/sf2/FluidR3_GM.sf2}"
python3 "$HERE/make_bgm.py" "$W"
fluidsynth -ni -q -g 0.8 -r 48000 -R 1 -C 0 \
  -o synth.reverb.room-size=0.42 -o synth.reverb.damp=0.45 -o synth.reverb.width=0.8 -o synth.reverb.level=0.55 \
  -F "$W/music.wav" "$SF2" "$W/bgm.mid"
# 音楽＋効果音（小さめ）→ 低すぎる音を切る → 軽くまとめる → 最後をフェード → 29秒
ffmpeg -v error -y -i "$W/music.wav" -i "$W/sfx.wav" -filter_complex \
  "[1:a]volume=0.26[s];[0:a][s]amix=inputs=2:normalize=0:duration=first,highpass=f=35,acompressor=threshold=-18dB:ratio=2:attack=20:release=250,afade=t=out:st=27.6:d=1.4,atrim=0:29[a]" \
  -map "[a]" -ar 48000 "$W/bgm_mix.wav"
J=$(ffmpeg -hide_banner -nostats -i "$W/bgm_mix.wav" -af loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json -f null - 2>&1 | sed -n '/{/,/}/p')
read -r MI MTP MLRA MTH OFF < <(echo "$J" | python3 -c "import json,sys;d=json.load(sys.stdin);print(d['input_i'],d['input_tp'],d['input_lra'],d['input_thresh'],d['target_offset'])")
ffmpeg -v error -y -i "$VIDEO" -i "$W/bgm_mix.wav" -map 0:v -map 1:a -c:v copy \
  -af "loudnorm=I=-14:TP=-1.5:LRA=11:measured_I=$MI:measured_TP=$MTP:measured_LRA=$MLRA:measured_thresh=$MTH:offset=$OFF:linear=true" \
  -ar 48000 -c:a aac -b:a 192k -shortest -movflags +faststart "$OUT"
echo "wrote $OUT"
