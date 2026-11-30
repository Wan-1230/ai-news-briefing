#!/usr/bin/env python3
"""按 ISO 周汇总候选、人工反馈与发布状态；小样本只输出绝对数量。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")
ACTIONS = ("selected", "rejected", "corrected", "published", "cover_result")


def iso_week_range(value: str) -> tuple[str, date, date]:
    match = WEEK_RE.fullmatch(value)
    if not match:
        raise ValueError("ISO 周必须是 YYYY-Www，例如 2026-W49")
    year, week = int(match.group(1)), int(match.group(2))
    try:
        start = date.fromisocalendar(year, week, 1)
    except ValueError as exc:
        raise ValueError(f"ISO 周无效：{value}") from exc
    return f"{year:04d}-W{week:02d}", start, start + timedelta(days=6)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 损坏：{path}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"JSON 顶层必须是对象：{path}")
    return data


def _record_date(record: dict[str, Any]) -> date | None:
    value = str(record.get("date") or "")
    if value:
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None
    value = str(record.get("published_at") or record.get("timestamp") or "")
    if value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    return None


def _load_candidates(daily_dir: Path, start: date, end: date) -> tuple[list[dict[str, Any]], int, list[str]]:
    candidates = []
    seen = set()
    days = 0
    warnings = []
    for path in sorted(daily_dir.glob("candidates-*.json")):
        match = re.fullmatch(r"candidates-(\d{4}-\d{2}-\d{2})\.json", path.name)
        if not match:
            continue
        try:
            file_date = datetime.strptime(match.group(1), "%Y-%m-%d").date()
        except ValueError:
            continue
        if not start <= file_date <= end:
            continue
        report = _read_json(path)
        rows = list(report.get("top") or []) + list(report.get("recommended") or [])
        valid = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            key = str(row.get("url") or row.get("story_id") or row.get("title") or "")
            if not key or key in seen:
                continue
            seen.add(key)
            item = dict(row)
            item["candidate_date"] = file_date.isoformat()
            candidates.append(item)
            valid += 1
        if valid:
            days += 1
        else:
            warnings.append(f"候选文件无可用条目：{path.name}")
    return candidates, days, warnings


def _load_feedback(daily_dir: Path, start: date, end: date) -> tuple[list[dict[str, Any]], list[str]]:
    records = []
    seen = set()
    warnings = []
    for path in sorted(daily_dir.glob("feedback-*.jsonl")):
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"反馈台账损坏：{path}:{line_number}") from exc
                if not isinstance(record, dict):
                    raise ValueError(f"反馈记录必须是对象：{path}:{line_number}")
                record_date = _record_date(record)
                if record_date is None or not start <= record_date <= end:
                    continue
                action = str(record.get("action") or "")
                if action not in ACTIONS:
                    raise ValueError(f"反馈 action 无效：{path}:{line_number}")
                key = (str(record.get("content_hash") or ""), action, str(record.get("story_id") or ""))
                if key in seen:
                    continue
                seen.add(key)
                records.append(record)
    if not records:
        warnings.append("本周没有反馈记录")
    return records, warnings


def _load_publications(out_dir: Path, start: date, end: date, feedback_bvids: set[str]) -> tuple[list[dict[str, Any]], list[str]]:
    publications = []
    warnings = []
    for path in sorted(out_dir.glob("publish-*.json")):
        record = _read_json(path)
        published = _record_date(record)
        bvid = str(record.get("bvid") or path.stem.removeprefix("publish-"))
        if (published is None or not start <= published <= end) and bvid not in feedback_bvids:
            continue
        item = dict(record)
        item["log_file"] = path.name
        publications.append(item)
    if not publications:
        warnings.append("本周没有发布日志")
    return publications, warnings


def _breakdown(counter: Counter, sample_size: int, allow_ratio: bool) -> list[dict[str, Any]]:
    items = sorted(counter.items(), key=(lambda item: (-item[1], item[0])) if allow_ratio else (lambda item: item[0]))
    rows = []
    for name, count in items:
        row = {"name": name or "未填写", "count": count}
        if allow_ratio and sample_size:
            row["ratio"] = round(count / sample_size, 4)
        rows.append(row)
    return rows


def _reason_rows(records: list[dict[str, Any]], action: str, min_sample: int, sufficient: bool) -> list[dict[str, Any]]:
    counter = Counter(str(record.get("reason") or "未填写") for record in records if record.get("action") == action)
    total = sum(counter.values())
    return _breakdown(counter, total, sufficient and total >= min_sample)


def _cover_metric_rows(records: list[dict[str, Any]], min_sample: int) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, int]] = {}
    for record in records:
        if record.get("action") != "cover_result" or not isinstance(record.get("metrics"), dict):
            continue
        metrics = record["metrics"]
        design = str(metrics.get("design") or "未填写")
        group = groups.setdefault(design, {"count": 0, "impressions": 0, "clicks": 0})
        group["count"] += 1
        for key in ("impressions", "clicks"):
            value = metrics.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                group[key] += value
    rows = []
    for design, group in sorted(groups.items()):
        row = {"design": design, **group}
        row["ctr"] = (
            round(group["clicks"] / group["impressions"], 4)
            if group["count"] >= min_sample and group["impressions"] > 0
            else None
        )
        rows.append(row)
    return rows


def build_weekly_review(project: Path, week: str, min_sample: int = 10) -> dict[str, Any]:
    if isinstance(min_sample, bool) or not isinstance(min_sample, int) or min_sample <= 0:
        raise ValueError("min_sample 必须是正整数")
    project = Path(project)
    week, start, end = iso_week_range(week)
    out_dir = project / "out"
    candidates, candidate_days, warnings = _load_candidates(out_dir / "daily", start, end)
    feedback, feedback_warnings = _load_feedback(out_dir / "daily", start, end)
    feedback_bvids = {str(record.get("bvid") or "") for record in feedback if record.get("bvid")}
    publications, publication_warnings = _load_publications(out_dir, start, end, feedback_bvids)
    warnings.extend(feedback_warnings)
    warnings.extend(publication_warnings)

    candidate_by_url = {str(item.get("url") or ""): item for item in candidates if item.get("url")}
    selected_records = [record for record in feedback if record.get("action") == "selected"]
    selected_keys = {
        (str(record.get("story_id") or ""), str(record.get("content_hash") or ""))
        for record in selected_records
    }
    sample_size = len(selected_keys)
    sufficient = sample_size >= min_sample
    vendors, categories, sources = Counter(), Counter(), Counter()
    for record in selected_records:
        candidate = candidate_by_url.get(str(record.get("candidate_url") or ""), {})
        vendors[str(candidate.get("vendor") or "未匹配候选")] += 1
        categories[str(candidate.get("news_type") or candidate.get("category") or "未匹配候选")] += 1
        sources[str(candidate.get("source") or record.get("source") or "未填写")] += 1

    publication_statuses = Counter()
    for record in publications:
        archive_state = record.get("archive_state")
        if archive_state == 0:
            status = "已发布"
        elif archive_state is not None:
            status = f"稿件状态 {archive_state}"
        elif record.get("status") == "published":
            status = "已发布"
        elif record.get("status") == "uploaded":
            status = "已上传，状态未核验"
        else:
            status = "上传结果未知"
        if record.get("season_ok") is False:
            status += "；合集失败"
        elif record.get("season_verified") is False:
            status += "；合集未核验"
        publication_statuses[status] += 1

    report = {
        "schema_version": 1,
        "week": week,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "candidate_count": len(candidates),
        "candidate_days": candidate_days,
        "feedback_count": len(feedback),
        "sample_size": sample_size,
        "min_sample": min_sample,
        "sample_sufficient": sufficient,
        "sample_warning": "" if sufficient else f"样本不足：入选 {sample_size} 条，低于门槛 {min_sample}；仅列绝对数量，不作比例结论或排名",
        "selected": {
            "count": sample_size,
            "vendors": _breakdown(vendors, sample_size, sufficient),
            "categories": _breakdown(categories, sample_size, sufficient),
            "sources": _breakdown(sources, sample_size, sufficient),
        },
        "action_counts": {action: sum(record.get("action") == action for record in feedback) for action in ACTIONS},
        "rejected_reasons": _reason_rows(feedback, "rejected", min_sample, sufficient),
        "corrected_reasons": _reason_rows(feedback, "corrected", min_sample, sufficient),
        "cover_results": _reason_rows(feedback, "cover_result", min_sample, sufficient),
        "cover_metrics": _cover_metric_rows(feedback, min_sample),
        "publication_statuses": _breakdown(publication_statuses, len(publications), sufficient and len(publications) >= min_sample),
        "publications": [
            {
                "bvid": str(record.get("bvid") or ""),
                "published_at": str(record.get("published_at") or ""),
                "title": str(record.get("title") or ""),
                "archive_state": record.get("archive_state"),
                "season_ok": record.get("season_ok"),
                "season_verified": record.get("season_verified"),
            }
            for record in publications
        ],
        "warnings": warnings,
    }
    return report


def _md(value: Any) -> str:
    return str(value if value is not None else "").replace("|", "/").replace("\n", " ")


def _breakdown_table(lines: list[str], title: str, rows: list[dict[str, Any]]) -> None:
    lines += ["", f"## {title}", ""]
    if rows and "ratio" in rows[0]:
        lines += ["| 项目 | 数量 | 占比 |", "|---|---:|---:|"]
        lines.extend(f"| {_md(row['name'])} | {row['count']} | {row['ratio']:.1%} |" for row in rows)
    else:
        lines += ["| 项目 | 数量 |", "|---|---:|"]
        lines.extend(f"| {_md(row['name'])} | {row['count']} |" for row in rows)
    if not rows:
        lines.append("| - | 0 |")


def render_weekly_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# {report['week']} AI 早报周复盘",
        "",
        f"- 区间：{report['start_date']} 至 {report['end_date']}",
        f"- 候选：{report['candidate_count']} 条（{report['candidate_days']} 个有候选的日期）；反馈：{report['feedback_count']} 条",
        f"- 入选样本：{report['sample_size']} 条；门槛：{report['min_sample']} 条",
    ]
    if not report["sample_sufficient"]:
        lines.append(f"- {report['sample_warning']}")
    _breakdown_table(lines, "入选厂家", report["selected"]["vendors"])
    _breakdown_table(lines, "入选分类", report["selected"]["categories"])
    _breakdown_table(lines, "入选来源", report["selected"]["sources"])
    _breakdown_table(lines, "拒绝原因", report["rejected_reasons"])
    _breakdown_table(lines, "修正原因", report["corrected_reasons"])
    _breakdown_table(lines, "封面人工结果", report["cover_results"])
    if report["cover_metrics"]:
        lines += ["", "## 封面实验指标", "", "| 设计 | 记录数 | 曝光 | 点击 | 点击率 |", "|---|---:|---:|---:|---:|"]
        for row in report["cover_metrics"]:
            ctr = f"{row['ctr']:.2%}" if row["ctr"] is not None else "样本不足"
            lines.append(f"| {_md(row['design'])} | {row['count']} | {row['impressions']} | {row['clicks']} | {ctr} |")
    _breakdown_table(lines, "发布状态", report["publication_statuses"])
    lines += ["", "## 发布日志", "", "| BV | 标题 | 发布时间 | 稿件状态 | 合集核验 |", "|---|---|---|---|---|"]
    for record in report["publications"]:
        lines.append(
            f"| {_md(record['bvid'])} | {_md(record['title'])} | {_md(record['published_at'])} | "
            f"{_md(record['archive_state'])} | {_md(record['season_verified'])} |"
        )
    if not report["publications"]:
        lines.append("| - | - | - | - | - |")
    lines += ["", "## 动作计数", ""]
    lines.extend(f"- {action}：{count}" for action, count in report["action_counts"].items())
    if report["warnings"]:
        lines += ["", "## 数据提示", ""]
        lines.extend(f"- {_md(warning)}" for warning in report["warnings"])
    return "\n".join(lines) + "\n"


def write_weekly_review(project: Path, report: dict[str, Any], out_dir: Path | None = None) -> tuple[Path, Path]:
    out_dir = Path(out_dir) if out_dir is not None else Path(project) / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"weekly-{report['week']}.json"
    md_path = out_dir / f"weekly-{report['week']}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_weekly_markdown(report), encoding="utf-8")
    return json_path, md_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 ISO 周 AI 早报复盘")
    parser.add_argument("--project", default=str(PROJECT), help="早报工程目录")
    parser.add_argument("--week", required=True, help="ISO 周，例如 2026-W49")
    parser.add_argument("--min-sample", default="10", help="入选样本门槛，正整数，默认 10")
    parser.add_argument("--out-dir", default=None, help="输出目录；默认 <project>/out")
    args = parser.parse_args(argv)
    try:
        min_sample = int(args.min_sample)
        report = build_weekly_review(Path(args.project), args.week, min_sample=min_sample)
        json_path, md_path = write_weekly_review(Path(args.project), report, Path(args.out_dir) if args.out_dir else None)
    except (OSError, ValueError) as exc:
        print(f"[fail] 周复盘失败：{exc}", file=sys.stderr)
        return 1
    print(f"样本：{report['sample_size']}，门槛：{report['min_sample']}，充足：{report['sample_sufficient']}")
    print(f"JSON: {json_path}")
    print(f"MD:   {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
