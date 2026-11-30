#!/usr/bin/env python3
"""硬验收 AI 早报成片：规格、时长、封面和切换点点击音。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def resolve_bin(name: str, env_key: str) -> str | None:
    env = os.environ.get(env_key)
    if env and Path(env).exists():
        return env
    return shutil.which(name)


def probe(ffprobe: str, video: Path) -> dict:
    out = subprocess.run(
        [
            ffprobe, "-v", "error",
            "-show_entries", "format=duration,size,bit_rate",
            "-show_entries", "stream=index,codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels",
            "-of", "json", str(video),
        ],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


def click_metrics(mix: Path, timeline: dict) -> list[dict]:
    import numpy as np
    import soundfile as sf

    audio, sr = sf.read(str(mix))
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    records = []
    for tr in timeline.get("transitions", []):
        at = float(tr.get("clickAt", tr["at"]))
        pre = audio[int((at - 0.12) * sr):int((at - 0.02) * sr)]
        hit = audio[int(at * sr):int((at + 0.10) * sr)]
        if hit.size == 0:
            records.append({"at": at, "hit_peak": 0.0, "quiet_peak": 0.0})
            continue
        records.append({
            "at": at,
            "hit_peak": float(np.max(np.abs(hit))),
            "quiet_peak": float(np.max(np.abs(pre))) if pre.size else 0.0,
        })
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description="硬验收 AI 早报成片")
    parser.add_argument("video", help="成片 MP4 路径")
    parser.add_argument("--mix", default="assets/audio/mix.wav")
    parser.add_argument("--timeline", default="assets/audio/timeline.json")
    parser.add_argument("--covers-dir", default="out/covers")
    args = parser.parse_args()

    errors: list[str] = []
    video = Path(args.video).resolve()
    if not video.exists():
        print(f"[fail] 找不到 {video}")
        return 1
    ffprobe = resolve_bin("ffprobe", "FFPROBE_BIN")
    if not ffprobe:
        print("[fail] 找不到 ffprobe，设置 FFPROBE_BIN 或加入 PATH")
        return 1

    info = probe(ffprobe, video)
    video_stream = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    audio_stream = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    duration = float(info["format"].get("duration", 0))
    print(f"[video] {video}")
    print(
        f"[spec] {video_stream.get('width')}x{video_stream.get('height')} "
        f"{video_stream.get('r_frame_rate')} {duration:.3f}s "
        f"{int(info['format'].get('size', 0)) / 1024 / 1024:.1f}MB"
    )
    print(
        f"[audio] {audio_stream.get('codec_name')} {audio_stream.get('sample_rate')}Hz "
        f"{audio_stream.get('channels')}ch"
    )
    if (video_stream.get("width"), video_stream.get("height")) != (3840, 2160):
        errors.append("视频不是 3840×2160")
    if video_stream.get("r_frame_rate") != "30/1":
        errors.append("视频不是 30fps")
    if audio_stream.get("codec_name") != "aac" or audio_stream.get("sample_rate") != "48000" or audio_stream.get("channels") != 2:
        errors.append("音轨不是 AAC 48k 立体声")
    if duration <= 0:
        errors.append("视频时长为 0")

    timeline_path = Path(args.timeline)
    timeline = {}
    if timeline_path.exists():
        timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
        expected_duration = float(timeline.get("total", 0))
        if expected_duration and abs(duration - expected_duration) > 0.15:
            errors.append(f"成片时长 {duration:.3f}s 与时间轴 {expected_duration:.3f}s 不一致")
    else:
        errors.append("缺少 timeline.json")

    mix = Path(args.mix)
    if not mix.exists():
        errors.append("缺少 mix.wav")
    elif not timeline.get("transitions"):
        errors.append("时间轴没有切换点，无法验证点击音")
    else:
        try:
            metrics = click_metrics(mix, timeline)
            for item in metrics:
                print(f"[click] {item['at']:6.2f}s peak={item['hit_peak']:.3f} quiet={item['quiet_peak']:.3f}")
                if item["hit_peak"] < 0.10:
                    errors.append(f"切换点 {item['at']:.2f}s 点击音过弱")
                if item["quiet_peak"] > 0.05:
                    errors.append(f"切换点 {item['at']:.2f}s 前静音段异常")
        except ImportError:
            errors.append("缺少 numpy/soundfile，无法验证点击音")

    covers_dir = Path(args.covers_dir)
    expected = {"cover_16x9.png": (1920, 1080), "cover_4x3.png": (1440, 1080)}
    try:
        from PIL import Image
        for name, size in expected.items():
            path = covers_dir / name
            if not path.exists():
                errors.append(f"缺少封面 {path}")
                continue
            with Image.open(path) as image:
                actual = image.size
            print(f"[cover] {name} {actual[0]}x{actual[1]}")
            if actual != size:
                errors.append(f"封面 {name} 尺寸错误：{actual}")
    except ImportError:
        errors.append("缺少 Pillow，无法验证封面")

    if errors:
        print(f"[fail] {len(errors)} 项验收失败", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print("[ok] 成片硬验收通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())