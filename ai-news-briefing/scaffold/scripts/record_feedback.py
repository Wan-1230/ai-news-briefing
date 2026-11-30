#!/usr/bin/env python3
"""追加人工反馈与构建入选记录，按内容哈希、动作和故事 ID 去重。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
ACTIONS = ("selected", "rejected", "corrected", "published", "cover_result")
FIELDS = (
    "timestamp", "date", "issue", "bvid", "story_id", "candidate_url",
    "action", "reason", "source", "content_hash",
)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def content_hash(story: dict[str, Any]) -> str:
    payload = json.dumps(story, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validate_date(value: str) -> str:
    if not DATE_RE.fullmatch(value):
        raise ValueError("date 必须是 YYYY-MM-DD")
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"date 无效：{value}") from exc
    return value


def _normalize_timestamp(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"timestamp 无效：{value}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _feedback_key(record: dict[str, Any]) -> tuple[str, str, str]:
    return record["content_hash"], record["action"], record["story_id"]


def _read_keys(out_dir: Path) -> set[tuple[str, str, str]]:
    keys = set()
    for path in sorted(out_dir.glob("feedback-*.jsonl")):
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"反馈台账损坏：{path}:{line_number}") from exc
                if not isinstance(record, dict) or any(field not in record for field in ("content_hash", "action", "story_id")):
                    raise ValueError(f"反馈台账缺少去重字段：{path}:{line_number}")
                keys.add(_feedback_key(record))
    return keys


def append_feedback(
    out_dir: Path,
    *,
    timestamp: str | None = None,
    date: str,
    issue: str = "",
    bvid: str = "",
    story_id: str,
    candidate_url: str = "",
    action: str,
    reason: str = "",
    source: str = "",
    content_hash: str,
    metrics: dict[str, Any] | None = None,
) -> bool:
    if action not in ACTIONS:
        raise ValueError(f"action 必须是 {'/'.join(ACTIONS)}")
    if not story_id:
        raise ValueError("story_id 不能为空")
    if not content_hash:
        raise ValueError("content_hash 不能为空")
    record = {
        "timestamp": _normalize_timestamp(timestamp or datetime.now(timezone.utc).isoformat()),
        "date": _validate_date(date),
        "issue": str(issue or ""),
        "bvid": str(bvid or ""),
        "story_id": str(story_id),
        "candidate_url": str(candidate_url or ""),
        "action": action,
        "reason": str(reason or ""),
        "source": str(source or ""),
        "content_hash": str(content_hash),
    }
    if metrics is not None:
        record["metrics"] = metrics
    out_dir = Path(out_dir)
    key = _feedback_key(record)
    if key in _read_keys(out_dir):
        return False
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"feedback-{record['date']}.jsonl"
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    return True


def _candidate_url(project: Path, story: dict[str, Any]) -> str:
    evidence = story.get("evidence") if isinstance(story.get("evidence"), dict) else {}
    direct = story.get("candidate_url") or story.get("url") or evidence.get("url") or evidence.get("final_url")
    if direct:
        return str(direct)
    image = evidence.get("image")
    if not image:
        return ""
    manifest_path = project / "assets" / "evidence" / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    if isinstance(manifest, list):
        for record in manifest:
            if isinstance(record, dict) and record.get("image") == image:
                return str(record.get("final_url") or record.get("url") or "")
    return ""


def record_selection(project: Path, content: dict[str, Any], bvid: str = "") -> int:
    project = Path(project)
    meta = content.get("meta") if isinstance(content.get("meta"), dict) else {}
    date = str(meta.get("date") or "")
    issue = str(meta.get("issue") or "")
    written = 0
    for story in content.get("screens", []):
        if not isinstance(story, dict) or story.get("type") != "story":
            continue
        evidence = story.get("evidence") if isinstance(story.get("evidence"), dict) else {}
        if append_feedback(
            project / "out" / "daily",
            date=date,
            issue=issue,
            bvid=bvid,
            story_id=str(story.get("id") or ""),
            candidate_url=_candidate_url(project, story),
            action="selected",
            reason="构建入选",
            source=str(evidence.get("source") or story.get("source") or ""),
            content_hash=content_hash(story),
        ):
            written += 1
    return written


def action_has_metrics(args: argparse.Namespace) -> bool:
    return any(
        value not in (None, "")
        for value in (args.cover_design, args.period, args.impressions, args.clicks, args.ctr)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="追加 AI 早报人工反馈台账")
    parser.add_argument("--out-dir", default=str(PROJECT / "out" / "daily"), help="反馈 JSONL 目录")
    parser.add_argument("--timestamp", default=None, help="ISO 时间；默认当前 UTC 时间")
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"), help="反馈日期 YYYY-MM-DD")
    parser.add_argument("--issue", default="", help="期号")
    parser.add_argument("--bvid", default="", help="BV 号，可空")
    parser.add_argument("--story-id", required=True, help="故事 ID")
    parser.add_argument("--candidate-url", default="", help="候选原文 URL")
    parser.add_argument("--action", required=True, help=f"反馈动作：{'/'.join(ACTIONS)}")
    parser.add_argument("--reason", default="", help="拒绝、修正或封面人工结果")
    parser.add_argument("--source", default="", help="来源名称或域名")
    parser.add_argument("--content-hash", required=True, help="内容 SHA-256；重复键不追加")
    parser.add_argument("--cover-design", choices=["A", "B"], default=None, help="封面实验结果：设计")
    parser.add_argument("--period", default="", help="封面实验结果：统计周期")
    parser.add_argument("--impressions", type=int, default=None, help="封面实验结果：曝光")
    parser.add_argument("--clicks", type=int, default=None, help="封面实验结果：点击")
    parser.add_argument("--ctr", type=float, default=None, help="封面实验结果：点击率原值")
    args = parser.parse_args(argv)
    metrics = None
    if action_has_metrics(args):
        metrics = {}
        for key, value in (
            ("design", args.cover_design),
            ("period", args.period or None),
            ("impressions", args.impressions),
            ("clicks", args.clicks),
            ("ctr", args.ctr),
        ):
            if value not in (None, ""):
                metrics[key] = value
        if args.impressions is not None and args.impressions < 0:
            parser.error("--impressions 不能为负")
        if args.clicks is not None and args.clicks < 0:
            parser.error("--clicks 不能为负")
        if args.impressions is not None and args.clicks is not None and args.clicks > args.impressions:
            parser.error("--clicks 不能大于 --impressions")
        if args.ctr is not None and not 0 <= args.ctr <= 1:
            parser.error("--ctr 必须在 0–1 之间")
        if not metrics:
            metrics = None
    try:
        written = append_feedback(
            Path(args.out_dir),
            timestamp=args.timestamp,
            date=args.date,
            issue=args.issue,
            bvid=args.bvid,
            story_id=args.story_id,
            candidate_url=args.candidate_url,
            action=args.action,
            reason=args.reason,
            source=args.source,
            content_hash=args.content_hash,
            metrics=metrics,
        )
    except (OSError, ValueError) as exc:
        print(f"[fail] 反馈写入失败：{exc}", file=sys.stderr)
        return 1
    print("[skip] 重复反馈，未追加" if not written else "[ok] 反馈已追加")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
