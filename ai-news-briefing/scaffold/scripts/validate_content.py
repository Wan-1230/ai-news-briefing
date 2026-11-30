#!/usr/bin/env python3
"""校验 AI 早报 content.json，在配音和渲染前阻止低质量输入。"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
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
AUDIO_VOLUME_DEFAULTS = {"bgm_volume": 0.06, "transition_sfx_volume": 0.25}
COVER_LOCALE_FIELDS = (
    "title", "headline", "hook_lines", "subhook", "subtitle", "caption",
    "kicker", "meta", "issueStamp", "index",
)
SCREEN_LOCALE_FIELDS = (
    "title", "subtitle", "cards", "narration", "caption", "kicker", "source", "vendor",
)


def _finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_audio(content: dict) -> list[str]:
    """校验可选混音配置；路径只允许工程内相对路径，避免误读私人文件。"""
    meta = content.get("meta") if isinstance(content, dict) else None
    audio = meta.get("audio") if isinstance(meta, dict) else None
    if audio is None:
        return []
    if not isinstance(audio, dict):
        return ["meta.audio 必须是对象"]
    errors: list[str] = []
    for field, default in AUDIO_VOLUME_DEFAULTS.items():
        value = audio.get(field, default)
        if not _finite_number(value) or not 0 <= value <= 1:
            errors.append(f"meta.audio.{field} 必须是 0–1 的有限数值")
    duck_db = audio.get("duck_db", 12)
    if not _finite_number(duck_db) or not 0 <= duck_db <= 60:
        errors.append("meta.audio.duck_db 必须是 0–60 的有限数值")
    for field in ("bgm", "transition_sfx"):
        if field not in audio or audio[field] is None:
            continue
        value = audio[field]
        if not isinstance(value, str) or not value.strip():
            errors.append(f"meta.audio.{field} 必须是非空相对路径")
            continue
        path = Path(value)
        if path.is_absolute() or ".." in path.parts:
            errors.append(f"meta.audio.{field} 不能越出工程目录")
    return errors


def _validate_locale_cards(value, prefix: str, errors: list[str]) -> None:
    if not isinstance(value, list) or not 1 <= len(value) <= 2:
        errors.append(f"{prefix} 必须是 1–2 张卡片的数组")
        return
    for index, card in enumerate(value):
        if not isinstance(card, dict) or not str(card.get("title", "")).strip() or not str(card.get("body", "")).strip():
            errors.append(f"{prefix}[{index}] 缺少 title/body")
        elif card.get("icon", "spark") not in ICON_KEYS:
            errors.append(f"{prefix}[{index}].icon 未知：{card.get('icon')}")


def validate_locales(content: dict) -> list[str]:
    """校验英文覆盖层；存在 locales.en 时要求每个朗读屏都有英文旁白。"""
    if not isinstance(content, dict) or "locales" not in content:
        return []
    locales = content.get("locales")
    if not isinstance(locales, dict):
        return ["locales 必须是对象"]
    if "en" not in locales:
        return []
    en = locales.get("en")
    if not isinstance(en, dict):
        return ["locales.en 必须是对象"]
    errors: list[str] = []
    meta = en.get("meta", {})
    cover = en.get("cover", {})
    screens = en.get("screens", {})
    if not isinstance(meta, dict):
        errors.append("locales.en.meta 必须是对象")
    if not isinstance(cover, dict):
        errors.append("locales.en.cover 必须是对象")
        cover = {}
    if not isinstance(screens, dict):
        errors.append("locales.en.screens 必须是以屏幕 id 为键的对象")
        screens = {}
    if isinstance(cover, dict):
        for field in ("hook_lines", "meta", "index"):
            if field in cover and not isinstance(cover[field], list):
                errors.append(f"locales.en.cover.{field} 必须是数组")
        for field in ("title", "headline", "subhook", "subtitle", "caption", "kicker", "issueStamp"):
            if field in cover and not isinstance(cover[field], str):
                errors.append(f"locales.en.cover.{field} 必须是字符串")
    base_screens = content.get("screens")
    if not isinstance(base_screens, list):
        return errors
    known_ids = {str(s.get("id")) for s in base_screens if isinstance(s, dict) and s.get("id")}
    for sid in screens:
        if sid not in known_ids:
            errors.append(f"locales.en.screens 含未知屏幕 id：{sid}")
    for screen in base_screens:
        if not isinstance(screen, dict) or not screen.get("id"):
            continue
        sid = str(screen["id"])
        overlay = screens.get(sid, {})
        if not isinstance(overlay, dict):
            errors.append(f"locales.en.screens.{sid} 必须是对象")
            continue
        narration = overlay.get("narration")
        if not isinstance(narration, str) or not narration.strip():
            errors.append(f"locales.en.screens.{sid}.narration 缺少英文朗读旁白")
        for field in ("title", "subtitle", "caption", "kicker", "source", "vendor"):
            if field in overlay and not isinstance(overlay[field], str):
                errors.append(f"locales.en.screens.{sid}.{field} 必须是字符串")
        if "cards" in overlay:
            _validate_locale_cards(overlay["cards"], f"locales.en.screens.{sid}.cards", errors)
    return errors


def merge_locale(content: dict, locale: str = "zh") -> dict:
    """返回指定语言的只读合并结果；中文保持旧对象与旧字段不变。"""
    if locale == "zh":
        return content
    if locale != "en":
        raise ValueError(f"不支持的 locale：{locale}")
    errors = validate_locales(content)
    if errors:
        raise ValueError("英文覆盖层无效：" + "；".join(errors))
    merged = copy.deepcopy(content)
    en = merged.get("locales", {}).get("en", {})
    if isinstance(en.get("meta"), dict):
        merged.setdefault("meta", {}).update(copy.deepcopy(en["meta"]))
    cover_overlay = en.get("cover") if isinstance(en.get("cover"), dict) else {}
    screens = merged.get("screens", [])
    if screens and isinstance(screens[0], dict):
        for field in COVER_LOCALE_FIELDS:
            if field in cover_overlay:
                screens[0][field] = copy.deepcopy(cover_overlay[field])
    screen_overlays = en.get("screens") if isinstance(en.get("screens"), dict) else {}
    for screen in screens:
        if not isinstance(screen, dict):
            continue
        overlay = screen_overlays.get(str(screen.get("id")), {})
        for field in SCREEN_LOCALE_FIELDS:
            if field in overlay:
                screen[field] = copy.deepcopy(overlay[field])
    return merged


def load_localized_content(project: Path, locale: str = "zh") -> dict:
    content = json.loads((project / "content.json").read_text(encoding="utf-8"))
    return merge_locale(content, locale)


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
    errors.extend(validate_audio(content))
    errors.extend(validate_locales(content))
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