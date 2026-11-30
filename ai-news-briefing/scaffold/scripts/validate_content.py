#!/usr/bin/env python3
"""校验 AI 早报 content.json，在配音和渲染前阻止低质量输入。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
ID_RE = re.compile(r"^[a-z0-9_]+$")
PLACEHOLDER_RE = re.compile(r"TODO|待补充|待填写|占位|placeholder|lorem ipsum", re.I)
LOGO_KEYS = {
    "openai", "anthropic", "meta", "kimi", "minimax", "kuaishou", "vllm", "deepseek",
    "google", "apple", "baidu", "bytedance", "linux", "mistral", "nvidia", "oracle", "reddit", "tencent",
}
ICON_KEYS = {"calendar", "refresh", "clock", "workflow", "cube", "layout", "monitor", "spark", "moon", "users"}


def validate_content(content: dict, project: Path, strict_evidence: bool = False) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    stats = {"screens": 0, "stories": 0, "evidence": 0, "warnings": 0, "errors": 0}
    project = project.resolve()

    if not isinstance(content, dict):
        return ["content.json 顶层必须是对象"], warnings, stats
    meta = content.get("meta")
    screens = content.get("screens")
    nav = content.get("nav")
    if not isinstance(meta, dict):
        errors.append("meta 必须是对象")
    if not isinstance(screens, list) or not screens:
        errors.append("screens 必须是非空数组")
        return errors, warnings, stats
    if not isinstance(nav, list) or not nav:
        errors.append("nav 必须是非空数组")
        nav = []
    stats["screens"] = len(screens)

    date = str((meta or {}).get("date", ""))
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        errors.append(f"meta.date 无效：{date!r}")
    if not (meta or {}).get("issue"):
        errors.append("meta.issue 不能为空")
    if (meta or {}).get("voice_provider", "qwen-local") not in ("qwen-local", "volcengine"):
        errors.append("meta.voice_provider 只能是 qwen-local 或 volcengine")

    nav_names = []
    for index, item in enumerate(nav):
        if not isinstance(item, dict) or not item.get("name"):
            errors.append(f"nav[{index}] 缺少 name")
            continue
        if item["name"] in nav_names:
            errors.append(f"nav 类型重复：{item['name']}")
        nav_names.append(item["name"])
        if not isinstance(item.get("w"), (int, float)) or item.get("w", 0) <= 0:
            errors.append(f"nav[{index}].w 必须是正数")

    ids = []
    stories = []
    evidence_records = {}
    manifest_path = project / "assets" / "evidence" / "manifest.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            evidence_records = {item.get("image"): item for item in manifest if isinstance(item, dict)}
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            errors.append(f"evidence manifest 无法读取：{exc}")

    for index, screen in enumerate(screens):
        if not isinstance(screen, dict):
            errors.append(f"screens[{index}] 必须是对象")
            continue
        sid = screen.get("id")
        if not sid or not ID_RE.match(str(sid)):
            errors.append(f"screens[{index}].id 无效：{sid!r}")
        elif sid in ids:
            errors.append(f"屏幕 id 重复：{sid}")
        else:
            ids.append(sid)
        if screen.get("nav") not in nav_names:
            errors.append(f"{sid or index}: nav 未声明：{screen.get('nav')!r}")
        if screen.get("category") not in nav_names:
            errors.append(f"{sid or index}: category 未声明：{screen.get('category')!r}")
        for field_name in ("categoryColor", "vendorColor"):
            if not HEX_RE.match(str(screen.get(field_name, ""))):
                errors.append(f"{sid or index}: {field_name} 不是 #RRGGBB")
        if PLACEHOLDER_RE.search(str(screen.get("title", "")) + str(screen.get("narration", ""))):
            errors.append(f"{sid or index}: 标题或旁白含占位文案")
        if not str(screen.get("narration", "")).strip():
            errors.append(f"{sid or index}: narration 不能为空")
        elif len(str(screen["narration"])) > 120:
            warnings.append(f"{sid or index}: 旁白超过 120 字，建议拆短")

        kind = screen.get("type")
        if kind == "cover":
            if index != 0:
                errors.append("cover 必须是第一屏")
            if not screen.get("headline") and not screen.get("title"):
                errors.append("cover 缺少 headline/title")
            hook_lines = screen.get("hook_lines") or []
            if hook_lines:
                if not isinstance(hook_lines, list) or not 1 <= len(hook_lines) <= 3:
                    errors.append("cover.hook_lines 必须是 1–3 行的数组")
                else:
                    for line in hook_lines:
                        if not isinstance(line, str) or not 1 <= len(line) <= 12:
                            errors.append(f"cover.hook_lines 单行需为 1–12 字：{line!r}")
                        elif len(line) > 8:
                            warnings.append(f"封面钩子偏长：{line}")
            logos = screen.get("logos") or []
            if logos:
                unknown = [key for key in logos if key not in LOGO_KEYS]
                if unknown:
                    errors.append(f"cover.logos 含未知 key：{unknown}")
                if len(logos) > 6:
                    warnings.append("封面 logo 超过 6 个，缩略图可能拥挤")
        elif kind == "outro":
            if index != len(screens) - 1:
                errors.append("outro 必须是最后一屏")
            if not isinstance(screen.get("recap"), list) or not screen.get("recap"):
                errors.append("outro.recap 不能为空")
        elif kind == "story":
            stories.append(screen)
            for field_name in ("title", "subtitle", "source", "caption", "vendor"):
                if not str(screen.get(field_name, "")).strip():
                    errors.append(f"{sid}: {field_name} 不能为空")
            if len(str(screen.get("title", ""))) > 60:
                warnings.append(f"{sid}: 标题超过 60 字")
            source = str(screen.get("source", ""))
            if "来源" not in source or "原文" not in source:
                warnings.append(f"{sid}: source 建议写成“来源 · 域名 · 原文 YYYY-MM-DD”")
            cards = screen.get("cards")
            if not isinstance(cards, list) or not 1 <= len(cards) <= 2:
                errors.append(f"{sid}: cards 必须是 1–2 张卡片")
            else:
                for card_index, card in enumerate(cards):
                    if not isinstance(card, dict) or not card.get("title") or not card.get("body"):
                        errors.append(f"{sid}.cards[{card_index}] 缺少 title/body")
                    elif card.get("icon", "spark") not in ICON_KEYS:
                        errors.append(f"{sid}.cards[{card_index}].icon 未知：{card.get('icon')}")
            evidence = screen.get("evidence")
            if not isinstance(evidence, dict):
                errors.append(f"{sid}: 缺少 evidence")
                continue
            image_rel = evidence.get("image")
            if not image_rel:
                errors.append(f"{sid}: evidence.image 不能为空")
                continue
            image_path = (project / image_rel).resolve()
            try:
                image_path.relative_to(project)
            except ValueError:
                errors.append(f"{sid}: evidence.image 不能越出工程目录")
                continue
            if not image_path.exists():
                errors.append(f"{sid}: 截图不存在：{image_rel}")
                continue
            if image_path.stat().st_size < 10_000:
                errors.append(f"{sid}: 截图小于 10KB，可能是空白页：{image_rel}")
            try:
                with Image.open(image_path) as image:
                    if image.width < 800 or image.height < 250:
                        errors.append(f"{sid}: 截图尺寸过小：{image.width}x{image.height}")
            except Exception as exc:
                errors.append(f"{sid}: 截图无法读取：{exc}")
            for field_name in ("label", "source", "captured"):
                if not str(evidence.get(field_name, "")).strip():
                    errors.append(f"{sid}: evidence.{field_name} 不能为空")
            record = evidence_records.get(image_rel)
            if not record:
                errors.append(f"{sid}: manifest 缺少 {image_rel}")
            else:
                if record.get("status") != "ok":
                    errors.append(f"{sid}: 截图状态不是 ok：{record.get('status')}")
                if not record.get("final_url") or not record.get("captured_at"):
                    errors.append(f"{sid}: manifest 缺少 final_url/captured_at")
                if not record.get("sha256"):
                    if strict_evidence:
                        errors.append(f"{sid}: 严格模式要求截图 sha256")
                    else:
                        warnings.append(f"{sid}: 截图缺少 sha256，建议重跑 capture_evidence.py")
                else:
                    actual_hash = hashlib.sha256(image_path.read_bytes()).hexdigest()
                    if actual_hash != record["sha256"]:
                        errors.append(f"{sid}: 截图 sha256 与 manifest 不一致")
                if record.get("quality") not in (None, "ok"):
                    if strict_evidence:
                        errors.append(f"{sid}: 截图质量异常：{record.get('quality')}")
                    else:
                        warnings.append(f"{sid}: 截图质量异常：{record.get('quality')}")
                if strict_evidence and record.get("approved") is not True:
                    errors.append(f"{sid}: 严格模式要求人工审核 approved=true")
                elif not strict_evidence and record.get("approved") is not True:
                    warnings.append(f"{sid}: 截图尚未人工审核")
            stats["evidence"] += 1
        else:
            errors.append(f"{sid}: 未知屏幕类型：{kind}")

    stats["stories"] = len(stories)
    if screens and screens[0].get("type") == "cover":
        index_items = screens[0].get("index")
        if not isinstance(index_items, list) or len(index_items) != len(stories):
            errors.append(f"cover.index 条数({len(index_items or [])})必须等于 story 条数({len(stories)})")
    if not stories:
        errors.append("至少需要 1 条 story")
    stats["errors"] = len(errors)
    stats["warnings"] = len(warnings)
    return errors, warnings, stats


def main() -> int:
    parser = argparse.ArgumentParser(description="校验 AI 早报 content.json")
    parser.add_argument("--project", default=".")
    parser.add_argument("--strict-evidence", action="store_true", help="要求截图 sha256 且人工审核通过")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    project = Path(args.project).resolve()
    try:
        content = json.loads((project / "content.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[fail] content.json 无法读取：{exc}")
        return 1
    errors, warnings, stats = validate_content(content, project, args.strict_evidence)
    if args.json:
        print(json.dumps({"stats": stats, "errors": errors, "warnings": warnings}, ensure_ascii=False, indent=2))
    else:
        print(f"[validate] screens={stats['screens']} stories={stats['stories']} evidence={stats['evidence']} errors={len(errors)} warnings={len(warnings)}")
        for warning in warnings:
            print(f"[warn] {warning}")
        for error in errors:
            print(f"[fail] {error}")
        if not errors:
            print("[ok] content.json 校验通过")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())