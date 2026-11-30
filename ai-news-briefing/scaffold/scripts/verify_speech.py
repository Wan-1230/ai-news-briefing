#!/usr/bin/env python3
"""对最终母带配音做关键实体 ASR 回读；只报告，不自动改稿。"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import sys
import unicodedata
from pathlib import Path

_NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALE_WORDS = {"hundred": 100, "thousand": 1000, "million": 1_000_000, "billion": 1_000_000_000}
_NUMBER_WORD_PATTERN = "|".join(sorted((*_NUMBER_WORDS, *_SCALE_WORDS), key=len, reverse=True))
_EN_NUMBER_RE = re.compile(rf"\b(?:{_NUMBER_WORD_PATTERN})(?:(?:\s+|\s+and\s+)(?:{_NUMBER_WORD_PATTERN}))*\b", re.I)
_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10_000, "亿": 100_000_000}
_CN_NUMBER_RE = re.compile(r"[零〇一二两三四五六七八九十百千万亿]+")
_MODEL_RE = re.compile(r"\b(?=[A-Za-z0-9.-]*\d)[A-Za-z][A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)*\b")
_ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,7}\b")
_QUANTITY_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%|％|亿|万|毫秒|秒|小时|天|tokens?|percent|B|M|GB|MB|倍|次|个|张)",
    re.I,
)
_ALIASES = {
    "open ai": "openai", "open-ai": "openai", "deep seek": "deepseek",
    "mini max": "minimax", "q wen": "qwen", "g p t": "gpt", "k ling": "kling",
    "快手": "kuaishou", "可灵": "kling", "月之暗面": "kimi", "谷歌": "google",
    "微软": "microsoft", "腾讯": "tencent", "字节跳动": "bytedance",
    "百度": "baidu", "英伟达": "nvidia",
}
_UNIT_ALIASES = {
    "milliseconds": "ms", "millisecond": "ms", "毫秒": "ms",
    "seconds": "s", "second": "s", "秒": "s",
    "hours": "h", "hour": "h", "小时": "h",
    "tokens": "token", "dollars": "dollar", "美元": "dollar",
    "percent": "%", "percentage": "%",
}


def _english_number_to_int(text: str) -> int:
    total = 0
    current = 0
    for word in text.lower().replace("-", " ").split():
        if word == "and":
            continue
        if word in _NUMBER_WORDS:
            current += _NUMBER_WORDS[word]
        elif word in _SCALE_WORDS:
            scale = _SCALE_WORDS[word]
            if scale == 100:
                current = max(1, current) * 100
            else:
                total += max(1, current) * scale
                current = 0
    return total + current


def _chinese_number_to_int(text: str) -> int:
    if "亿" in text:
        left, right = text.split("亿", 1)
        return _chinese_number_to_int(left or "一") * 100_000_000 + _chinese_number_to_int(right)
    if "万" in text:
        left, right = text.split("万", 1)
        return _chinese_number_to_int(left or "一") * 10_000 + _chinese_number_to_int(right)
    total = 0
    current = 0
    for char in text:
        if char in _CN_DIGITS:
            digit = _CN_DIGITS[char]
            current = current * 10 + digit if current else digit
        elif char in _CN_UNITS:
            total += max(1, current) * _CN_UNITS[char]
            current = 0
    return total + current


def normalize_text(text: str) -> str:
    """统一大小写、空白、连字符、别名和常见数字读法。"""
    value = unicodedata.normalize("NFKC", str(text)).lower()
    for alias, canonical in _ALIASES.items():
        value = re.sub(rf"(?<!\w){re.escape(alias)}(?!\w)", canonical, value)
    value = re.sub(r"[-‐‑‒–—−]", " ", value)
    value = _EN_NUMBER_RE.sub(lambda match: str(_english_number_to_int(match.group(0))), value)
    value = _CN_NUMBER_RE.sub(lambda match: str(_chinese_number_to_int(match.group(0))), value)
    value = re.sub(r"(\d+)\s+point\s+(\d+)", r"\1.\2", value)
    value = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", value)
    for alias, canonical in _UNIT_ALIASES.items():
        value = re.sub(rf"(?<!\w){re.escape(alias)}(?!\w)", canonical, value)
    value = re.sub(r"[^\w.%]+", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def _entity_dicts(value) -> list[dict]:
    if value is None:
        return []
    if isinstance(value, (str, dict)):
        value = [value]
    records = []
    if not isinstance(value, list):
        return records
    for item in value:
        if isinstance(item, str) and item.strip():
            records.append({"text": item.strip(), "aliases": []})
        elif isinstance(item, dict):
            text = item.get("text") or item.get("name") or item.get("entity")
            if text:
                aliases = item.get("aliases", [])
                if isinstance(aliases, str):
                    aliases = [aliases]
                records.append({"text": str(text), "aliases": [str(x) for x in aliases]})
    return records


def extract_entities(screen: dict) -> list[dict]:
    narration = str(screen.get("narration", ""))
    records = _entity_dicts(screen.get("entities"))
    vendor = str(screen.get("vendor", "")).strip()
    if vendor and vendor != "行业":
        records.append({"text": vendor, "aliases": []})
    for pattern in (_MODEL_RE, _ACRONYM_RE, _QUANTITY_RE):
        records.extend({"text": match.group(0), "aliases": []} for match in pattern.finditer(narration))
    records.extend({"text": match.group(0), "aliases": []} for match in re.finditer(r"\b\d+(?:\.\d+)?\b", narration))
    unique = []
    seen = set()
    for record in records:
        key = normalize_text(record["text"])
        if key and key not in seen:
            seen.add(key)
            unique.append(record)
    return unique


def _contains(haystack: str, needle: str) -> bool:
    return bool(needle) and f" {needle} " in f" {haystack} "


def _transcriber_result(result) -> tuple[str, float | None]:
    if isinstance(result, str):
        return result, None
    if isinstance(result, dict):
        return str(result.get("text", "")), result.get("confidence")
    if isinstance(result, (tuple, list)) and len(result) == 2 and isinstance(result[0], str):
        confidence = result[1]
        return result[0], confidence if isinstance(confidence, (int, float)) else None
    segments = list(result)
    text = " ".join(str(getattr(segment, "text", "")).strip() for segment in segments if getattr(segment, "text", ""))
    probabilities = [getattr(segment, "avg_logprob", None) for segment in segments]
    probabilities = [value for value in probabilities if isinstance(value, (int, float))]
    confidence = math.exp(sum(probabilities) / len(probabilities)) if probabilities else None
    return text, confidence


def _load_audio_16k(path: Path):
    """用 soundfile 解码并重采样，避开 faster-whisper 对 PyAV 版本敏感的解码路径。"""
    import numpy as np
    import soundfile as sf

    audio, sample_rate = sf.read(str(path), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sample_rate != 16_000:
        target_length = max(1, int(round(len(audio) * 16_000 / sample_rate)))
        source_positions = np.linspace(0.0, 1.0, len(audio), endpoint=False)
        target_positions = np.linspace(0.0, 1.0, target_length, endpoint=False)
        audio = np.interp(target_positions, source_positions, audio).astype(np.float32)
    return audio


def _load_local_transcriber(model: Path):
    from faster_whisper import WhisperModel

    whisper = WhisperModel(str(model), device="auto", compute_type="auto")

    def transcribe(path: Path):
        segments, _ = whisper.transcribe(_load_audio_16k(path), beam_size=5, vad_filter=True)
        return _transcriber_result(segments)

    return transcribe


def _write_report(project: Path, report: dict) -> Path:
    out = project / "out" / "asr-report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def verify_speech(
    project: Path,
    engine: str = "off",
    model: str | None = None,
    content: dict | None = None,
    transcriber=None,
) -> dict:
    project = Path(project).resolve()
    if engine not in ("off", "auto", "required"):
        raise ValueError(f"不支持的 ASR 模式：{engine}")
    if content is None:
        content = json.loads((project / "content.json").read_text(encoding="utf-8"))
    screens = content.get("screens", []) if isinstance(content, dict) else []
    items = []
    for screen in screens:
        if not isinstance(screen, dict) or not screen.get("id"):
            continue
        entities = extract_entities(screen)
        items.append({
            "id": screen["id"],
            "audio": f"assets/audio/vo_{screen['id']}.wav",
            "transcript": "",
            "expected": [record["text"] for record in entities],
            "found": [],
            "missing": [],
            "confidence": None,
            "status": engine,
        })
        items[-1]["_entity_records"] = entities
    public_items = [{key: value for key, value in item.items() if not key.startswith("_")} for item in items]
    report = {
        "schema_version": 1,
        "engine": engine,
        "model": model or os.environ.get("AI_BRIEFING_ASR_MODEL"),
        "status": engine,
        "reason": None,
        "items": public_items,
        "summary": {"total": len(items), "passed": 0, "failed": 0, "skipped": len(items) if engine in ("off", "auto") else 0},
    }
    if engine == "off":
        _write_report(project, report)
        return report

    has_entities = any(item["expected"] for item in items)
    if not has_entities:
        report["status"] = "skipped" if engine == "auto" else "failed"
        report["reason"] = "没有可回读的关键实体"
        for item in report["items"]:
            item["status"] = report["status"]
        report["summary"]["skipped"] = len(items) if engine == "auto" else 0
        report["summary"]["failed"] = len(items) if engine == "required" else 0
        _write_report(project, report)
        return report

    if transcriber is None:
        if importlib.util.find_spec("faster_whisper") is None:
            report["status"] = "skipped" if engine == "auto" else "failed"
            report["reason"] = "缺少 faster-whisper 可选依赖"
            for item in report["items"]:
                item["status"] = report["status"]
            report["summary"]["skipped"] = len(items) if engine == "auto" else 0
            report["summary"]["failed"] = len(items) if engine == "required" else 0
            _write_report(project, report)
            return report
        model_value = model or os.environ.get("AI_BRIEFING_ASR_MODEL")
        model_path = Path(model_value).expanduser() if model_value else None
        if model_path is None or not model_path.exists():
            report["status"] = "skipped" if engine == "auto" else "failed"
            report["reason"] = "缺少本地 ASR 模型；设置 AI_BRIEFING_ASR_MODEL 或传 --model"
            report["model"] = str(model_path) if model_path else None
            for item in report["items"]:
                item["status"] = report["status"]
            report["summary"]["skipped"] = len(items) if engine == "auto" else 0
            report["summary"]["failed"] = len(items) if engine == "required" else 0
            _write_report(project, report)
            return report
        try:
            transcriber = _load_local_transcriber(model_path)
        except Exception as exc:
            report["status"] = "failed"
            report["reason"] = f"ASR 模型加载失败：{type(exc).__name__}: {exc}"
            for item in report["items"]:
                item["status"] = "failed"
            report["summary"]["failed"] = len(items)
            report["summary"]["skipped"] = 0
            _write_report(project, report)
            return report

    passed = failed = 0
    for item, public in zip(items, report["items"]):
        audio_path = project / item["audio"]
        if not audio_path.exists() or audio_path.stat().st_size == 0:
            public["status"] = "failed"
            public["missing"] = list(public["expected"])
            public["error"] = f"缺少实际母带配音：{audio_path}"
            failed += 1
            continue
        try:
            transcript, confidence = _transcriber_result(transcriber(audio_path))
        except Exception as exc:
            public["status"] = "failed"
            public["missing"] = list(public["expected"])
            public["error"] = f"ASR 执行失败：{type(exc).__name__}: {exc}"
            failed += 1
            continue
        normalized_transcript = normalize_text(transcript)
        found = []
        missing = []
        for record in item["_entity_records"]:
            candidates = [record["text"], *record.get("aliases", [])]
            if any(_contains(normalized_transcript, normalize_text(candidate)) for candidate in candidates):
                found.append(record["text"])
            else:
                missing.append(record["text"])
        public.update({
            "transcript": transcript,
            "confidence": confidence,
            "found": found,
            "missing": missing,
            "status": "passed" if not missing else "failed",
        })
        if missing:
            failed += 1
        else:
            passed += 1
    report["status"] = "passed" if failed == 0 and passed > 0 else "failed"
    report["summary"] = {"total": len(items), "passed": passed, "failed": failed, "skipped": 0}
    _write_report(project, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="校验最终母带配音的关键实体回读")
    parser.add_argument("--project", default=".")
    parser.add_argument("--engine", "--mode", dest="engine", choices=["off", "auto", "required"], default="off")
    parser.add_argument("--model", default=None, help="本地 faster-whisper 模型目录")
    args = parser.parse_args()
    project = Path(args.project).resolve()
    try:
        report = verify_speech(project, args.engine, args.model)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"[asr][fail] {exc}", file=sys.stderr)
        return 1
    print(f"[asr] {report['status']} -> out/asr-report.json")
    if report.get("reason"):
        print(f"[asr] {report['reason']}")
    for item in report["items"]:
        print(f"  {item['id']}: {item['status']} missing={item['missing']}")
    return 1 if report["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
