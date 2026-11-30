#!/usr/bin/env python3
"""导出 AI 早报发布物料：封面、SRT、简介、来源和哈希清单。"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from .publish_bilibili import build_desc, build_tags, build_title, latest_video
    from .validate_content import load_localized_content
except ImportError:
    from publish_bilibili import build_desc, build_tags, build_title, latest_video
    from validate_content import load_localized_content


def srt_time(seconds: float) -> str:
    millis = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def wrap_text(text: str, width: int = 42) -> str:
    lines = []
    current = ""
    for char in text:
        current += char
        if len(current) >= width and char in "，。；：！？、 ":
            lines.append(current.strip())
            current = ""
    if current.strip():
        lines.append(current.strip())
    return "\n".join(lines[:3])


def build_srt(content: dict, timeline: dict) -> str:
    narration = {screen["id"]: screen.get("narration", "") for screen in content["screens"]}
    cues = []
    for index, screen in enumerate(timeline.get("screens", []), 1):
        text = narration.get(screen["id"], "")
        if not text:
            continue
        start = float(screen.get("voiceStart", screen.get("segStart", 0)))
        end = start + float(screen.get("dur", 0))
        cues.append(f"{index}\n{srt_time(start)} --> {srt_time(end)}\n{wrap_text(text)}\n")
    return "\n".join(cues)


def build_localized_title(content: dict, locale: str = "zh") -> str:
    if locale == "zh":
        return build_title(content)
    meta = content.get("meta", {})
    cover = content["screens"][0]
    title = meta.get("publish_title") or cover.get("title") or "AI Briefing"
    issue = meta.get("issue") or meta.get("date") or ""
    if issue and "AI Briefing" not in title:
        title = f"{title} | AI Briefing {issue}"
    return title[:80]


def build_description(content: dict, project: Path, locale: str = "zh") -> str:
    if locale == "zh":
        return build_desc(content, project)
    meta = content.get("meta", {})
    explicit = meta.get("publish_description") or meta.get("description")
    if explicit:
        return str(explicit)
    stories = [s for s in content["screens"] if s.get("type") == "story"]
    lines = [f"{len(stories)} AI stories, each with a source screenshot.", ""]
    timeline_path = project / "assets" / "audio" / "timeline.json"
    times = {}
    if timeline_path.exists():
        timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
        times = {s["id"]: s.get("segStart", s.get("voiceStart", 0)) for s in timeline.get("screens", [])}
    lines.append("00:00 Cover")
    for story in stories:
        start = times.get(story["id"], 0)
        lines.append(f"{int(start) // 60:02d}:{int(start) % 60:02d} {story.get('title', '')}")
    sources = []
    for story in stories:
        source = (story.get("evidence") or {}).get("source") or ""
        if source and source not in sources:
            sources.append(source)
    if sources:
        lines += ["", "Sources: " + ", ".join(sources)]
    caption = content["screens"][0].get("caption")
    if caption:
        lines += ["", caption]
    return "\n".join(lines)


def build_localized_tags(content: dict, locale: str = "zh") -> str:
    if locale == "zh":
        return build_tags(content)
    explicit = content.get("meta", {}).get("publish_tags")
    if explicit:
        return str(explicit)
    tags = ["AI", "Technology", "News"]
    for screen in content["screens"]:
        vendor = screen.get("vendor")
        if screen.get("type") == "story" and vendor and vendor not in tags:
            tags.append(vendor)
    return ",".join(tags[:10])


def source_rows(content: dict, project: Path) -> list[dict]:
    manifest_path = project / "assets" / "evidence" / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        try:
            manifest = {item.get("image"): item for item in json.loads(manifest_path.read_text(encoding="utf-8"))}
        except (OSError, json.JSONDecodeError, TypeError):
            manifest = {}
    rows = []
    for screen in content["screens"]:
        if screen.get("type") != "story":
            continue
        evidence = screen.get("evidence") or {}
        record = manifest.get(evidence.get("image"), {})
        rows.append({
            "id": screen["id"],
            "title": screen["title"],
            "source": screen.get("source", ""),
            "evidence_label": evidence.get("label", ""),
            "domain": evidence.get("source", ""),
            "url": record.get("final_url") or evidence.get("url") or "",
        })
    return rows


def file_record(path: Path, project: Path) -> dict:
    raw = path.read_bytes()
    return {
        "path": path.relative_to(project).as_posix(),
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="导出 AI 早报发布物料")
    parser.add_argument("--project", default=".")
    parser.add_argument("--locale", choices=["zh", "en"], default="zh", help="交付物语言")
    parser.add_argument("--video", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--title", default=None)
    parser.add_argument("--tags", default=None)
    parser.add_argument("--tid", type=int, default=231)
    parser.add_argument("--copyright", type=int, default=1, choices=[1, 2])
    parser.add_argument("--season-id", type=int, default=None)
    parser.add_argument("--section-id", type=int, default=None)
    args = parser.parse_args()

    project = Path(args.project).resolve()
    try:
        content = load_localized_content(project, args.locale)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"[fail] 内容读取或语言合并失败：{exc}")
        return 1
    suffix = "" if args.locale == "zh" else ".en"
    timeline_path = project / "assets" / "audio" / "timeline.json"
    timeline = json.loads(timeline_path.read_text(encoding="utf-8")) if timeline_path.exists() else {"screens": []}
    video = Path(args.video) if args.video else latest_video(project)
    if not video or not video.exists():
        print("[fail] 找不到视频，用 --video 指定")
        return 1
    out_dir = Path(args.out_dir) if args.out_dir else project / "delivery"
    out_dir.mkdir(parents=True, exist_ok=True)

    cover_sources = {
        f"cover_16x9{suffix}.jpg": project / "out" / "covers" / f"cover_16x9{suffix}.jpg",
        f"cover_4x3{suffix}.jpg": project / "out" / "covers" / f"cover_4x3{suffix}.jpg",
    }
    for name, src in cover_sources.items():
        if not src.exists():
            print(f"[fail] 缺少封面 {src}")
            return 1
        shutil.copy2(src, out_dir / name)

    title = (args.title or build_localized_title(content, args.locale))[:80]
    desc = build_description(content, project, args.locale)
    tags = args.tags or build_localized_tags(content, args.locale)
    srt = build_srt(content, timeline)
    subtitles_name = f"subtitles{suffix}.srt"
    description_name = f"description{suffix}.md"
    sources_name = f"sources{suffix}.md"
    publish_name = f"publish{suffix}.json"
    (out_dir / subtitles_name).write_text(srt, encoding="utf-8")
    (out_dir / description_name).write_text(f"# {title}\n\n{desc}\n", encoding="utf-8")

    rows = source_rows(content, project)
    sources_lines = ["# 来源清单" if args.locale == "zh" else "# Sources", ""]
    for row in rows:
        link = f"[{row['domain']}]({row['url']})" if row["url"] else row["domain"]
        sources_lines.append(f"- **{row['title']}** — {row['evidence_label']} / {link} （{row['source']}）")
    (out_dir / sources_name).write_text("\n".join(sources_lines) + "\n", encoding="utf-8")

    publish = {
        "title": title,
        "desc": desc,
        "tags": tags,
        "tid": args.tid,
        "copyright": args.copyright,
        "video": str(video),
        "cover": str(out_dir / f"cover_16x9{suffix}.jpg"),
        "season_id": args.season_id,
        "section_id": args.section_id,
    }
    if args.locale == "en":
        publish["locale"] = "en"
    (out_dir / publish_name).write_text(json.dumps(publish, ensure_ascii=False, indent=2), encoding="utf-8")

    files = [
        video,
        out_dir / f"cover_16x9{suffix}.jpg",
        out_dir / f"cover_4x3{suffix}.jpg",
        out_dir / subtitles_name,
        out_dir / description_name,
        out_dir / sources_name,
        out_dir / publish_name,
    ]
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "files": [file_record(path, project) if path.is_relative_to(project) else {"path": str(path), "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in files],
    }
    if args.locale == "en":
        manifest["locale"] = "en"
    manifest_name = "manifest.json" if args.locale == "zh" else "manifest.en.json"
    (out_dir / manifest_name).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[delivery] {out_dir}")
    for path in files:
        print(f"  {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())