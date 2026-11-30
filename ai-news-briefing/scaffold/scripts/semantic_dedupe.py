#!/usr/bin/env python3
"""语义去重与信源重叠报告；词法后端仅依赖 Python 标准库。"""

from __future__ import annotations

import argparse
import heapq
import importlib
import ipaddress
import itertools
import json
import math
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from collect_daily import Candidate

DEFAULT_THRESHOLD = 0.62
TIME_WINDOW_HOURS = 72
MULTI_LABEL_SUFFIXES = {
    "co.uk", "org.uk", "me.uk", "ac.uk", "com.cn", "net.cn", "org.cn", "gov.cn",
    "edu.cn", "co.jp", "ne.jp", "or.jp", "co.kr", "or.kr", "com.au", "net.au",
    "org.au", "co.nz", "net.nz", "org.nz", "co.za", "org.za", "com.br", "com.sg",
    "com.hk", "com.tw", "com.mx", "com.ar", "com.tr", "co.in", "firm.in",
}
PRIVATE_SUFFIXES = {
    "github.io", "gitlab.io", "pages.dev", "vercel.app", "netlify.app",
    "substack.com", "medium.com", "blogspot.com", "wordpress.com",
}
MODEL_ENTITY_RE = re.compile(
    r"(?<![a-z0-9])(?:[a-z]{1,12}[\s_-]?\d+(?:\.\d+)*(?:[a-z]{1,8})?"
    r"|[a-z]{1,12}[\s_-]?(?:pro|max|ultra|mini|flash|preview|sonnet|opus|haiku))(?![a-z0-9])",
    re.I,
)
NUMBER_ENTITY_RE = re.compile(
    r"(?<![a-z0-9.])\d+(?:,\d{3})*(?:\.\d+)?"
    r"(?:\s*(?:%|亿|万|美元|元|token|tokens|参数|gb|mb|tb|kb|hz|khz|mhz|ghz|nm|秒|分钟|小时|天|周|月|年|倍))?",
    re.I,
)
MODEL_IGNORE = {
    "ai", "api", "agi", "cpu", "gpu", "ram", "rom", "gb", "tb", "mb", "kb",
    "nm", "hz", "fps", "ml", "llm", "sdk", "cli", "ide", "url", "seo", "saas",
    "ipo", "s1", "html", "css", "usb", "wifi", "5g", "4g", "3g", "2g",
}


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value or ""))).strip()


def registrable_domain(url: str) -> str:
    """提取去重计数用域名；内置常见多级后缀，无法识别时保守取最后两段。"""
    text = _clean(url)
    host = urlsplit(text if "://" in text else "//" + text).hostname or ""
    host = host.lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return ""
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    if "." not in host:
        return host
    labels = host.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in PRIVATE_SUFFIXES:
        return ".".join(labels[-2:])
    if len(labels) >= 3 and ".".join(labels[-2:]) in MULTI_LABEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def independent_source_count(candidate: Candidate) -> int:
    urls = [candidate.url]
    urls.extend(str(item.get("url") or "") for item in candidate.merged_from if isinstance(item, dict))
    return len({domain for url in urls if (domain := registrable_domain(url))})


def _lexical_text(candidate: Candidate) -> str:
    text = _clean(candidate.title).lower()
    text = re.sub(r"https?://\S+", " ", text)
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", text, flags=re.UNICODE)


def lexical_similarity(left: Candidate, right: Candidate) -> float:
    """标题字符 2-gram Dice 系数；短于两个字符时退化为相等判断。"""
    a, b = _lexical_text(left), _lexical_text(right)
    if not a or not b:
        return 1.0 if a == b else 0.0
    if len(a) < 2 or len(b) < 2:
        return 1.0 if a == b else 0.0
    a_grams = {a[index:index + 2] for index in range(len(a) - 1)}
    b_grams = {b[index:index + 2] for index in range(len(b) - 1)}
    return 2 * len(a_grams & b_grams) / (len(a_grams) + len(b_grams))


def _parse_time(value: str) -> datetime | None:
    value = _clean(value)
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _model_entities(candidate: Candidate) -> set[str]:
    text = _clean(f"{candidate.title} {candidate.summary}")
    normalized = set()
    for match in MODEL_ENTITY_RE.finditer(text):
        key = re.sub(r"[^a-z0-9]", "", match.group(0).lower())
        if key and key not in MODEL_IGNORE and not re.fullmatch(r"(?:ai|api|agi)\d{4}", key):
            normalized.add(key)
    return normalized


def _number_entities(candidate: Candidate) -> set[str]:
    text = _clean(f"{candidate.title} {candidate.summary}")
    return {
        value
        for match in NUMBER_ENTITY_RE.finditer(text)
        if (value := _normalize_number(match.group(0)))
    }


def _normalize_number(value: str) -> str:
    value = _clean(value).lower().replace(",", "")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(.*)", value)
    if not match:
        return value
    number, unit = match.groups()
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    unit = re.sub(r"\s+", "", unit).replace("tokens", "token")
    return number + unit


def pair_gate_reasons(left: Candidate, right: Candidate) -> list[str]:
    reasons = []
    if left.vendor != "行业" and right.vendor != "行业" and left.vendor != right.vendor:
        reasons.append("vendor 不兼容")
    left_time, right_time = _parse_time(left.published_at), _parse_time(right.published_at)
    if left_time and right_time and abs((left_time - right_time).total_seconds()) > TIME_WINDOW_HOURS * 3600:
        reasons.append(f"time 超出 {TIME_WINDOW_HOURS}h")
    left_models, right_models = _model_entities(left), _model_entities(right)
    if left_models and right_models and left_models != right_models:
        reasons.append("model 冲突")
    left_numbers, right_numbers = _number_entities(left), _number_entities(right)
    if left_numbers and right_numbers and left_numbers != right_numbers:
        reasons.append("number 冲突")
    return reasons


def _official(candidate: Candidate) -> bool:
    if candidate.source_kind == "official":
        return True
    from collect_daily import is_official_url
    return is_official_url(candidate.url)


def _canonical_key(candidate: Candidate, index: int) -> tuple:
    published = _parse_time(candidate.published_at) or datetime.min.replace(tzinfo=timezone.utc)
    return (
        int(_official(candidate)),
        independent_source_count(candidate),
        round(float(candidate.score()), 6),
        published,
        -index,
    )


def _cluster_similarity(left: list[int], right: list[int], scores: list[list[float]]) -> float:
    return min(scores[a][b] for a in left for b in right)


def _build_clusters(candidates: list[Candidate], scores: list[list[float]], threshold: float) -> list[list[int]]:
    """完全链接聚类，避免 A~B、B~C 但 A 与 C 门禁冲突的传递误合并。"""
    gates = {
        (left, right): pair_gate_reasons(candidates[left], candidates[right])
        for left, right in itertools.combinations(range(len(candidates)), 2)
    }
    clusters = {index: [index] for index in range(len(candidates))}
    versions = {index: 0 for index in range(len(candidates))}
    heap = []
    for (left, right), reasons in gates.items():
        if reasons or scores[left][right] + 1e-12 < threshold:
            continue
        heapq.heappush(heap, (-scores[left][right], left, right, 0, 0))
    while heap:
        _, left, right, left_version, right_version = heapq.heappop(heap)
        if left not in clusters or right not in clusters:
            continue
        if versions[left] != left_version or versions[right] != right_version:
            continue
        merged = sorted(clusters[left] + clusters[right])
        del clusters[right]
        clusters[left] = merged
        versions[left] += 1
        for other in sorted(list(clusters)):
            if other == left:
                continue
            if any(gates[tuple(sorted((a, b)))] for a in merged for b in clusters[other]):
                continue
            similarity = _cluster_similarity(merged, clusters[other], scores)
            if similarity + 1e-12 < threshold:
                continue
            first, second = sorted((left, other))
            heapq.heappush(heap, (-similarity, first, second, versions[first], versions[second]))
    return sorted(clusters.values(), key=lambda cluster: min(cluster))


def _resolve_backend(candidates: list[Candidate], backend: str, model: str | None) -> tuple[str, Any, bool, str]:
    model = _clean(model or os.environ.get("AI_BRIEFING_EMBEDDING_MODEL", ""))
    if backend == "lexical":
        return "lexical", None, False, ""
    if backend not in ("auto", "embeddings"):
        raise ValueError("semantic backend 只能是 lexical、embeddings 或 auto")
    if not model:
        if backend == "embeddings":
            raise ValueError("embeddings 后端需要 --semantic-model 或 AI_BRIEFING_EMBEDDING_MODEL 指定的本地模型")
        return "lexical", None, True, "未配置本地 embedding 模型，auto 降级为 lexical"
    model_path = Path(model).expanduser()
    if not model_path.exists():
        reason = f"本地 embedding 模型不存在：{model}"
        if backend == "embeddings":
            raise ValueError(reason)
        return "lexical", None, True, reason + "；auto 降级为 lexical"
    if len(candidates) < 2:
        return "embeddings", None, False, ""
    try:
        module = importlib.import_module("sentence_transformers")
        encoder = module.SentenceTransformer(str(model_path))
        return "embeddings", encoder, False, ""
    except Exception as exc:
        reason = f"本地 embedding 模型加载失败：{type(exc).__name__}: {exc}"
        if backend == "embeddings":
            raise ValueError(reason) from exc
        return "lexical", None, True, reason + "；auto 降级为 lexical"


def _as_vector(value: Any) -> list[float]:
    if hasattr(value, "tolist"):
        value = value.tolist()
    vector = [float(item) for item in value]
    if not vector or any(not math.isfinite(item) for item in vector):
        raise ValueError("embedding 向量为空或包含非有限值")
    return vector


def _embedding_scores(candidates: list[Candidate], encoder: Any) -> list[list[float]]:
    texts = [_clean(candidate.title) for candidate in candidates]
    try:
        encoded = encoder.encode(texts, convert_to_numpy=True)
        vectors = [_as_vector(value) for value in encoded]
        if len(vectors) != len(candidates) or len({len(vector) for vector in vectors}) != 1:
            raise ValueError("embedding 数量或维度不一致")
    except Exception as exc:
        raise ValueError(f"embedding 编码失败：{type(exc).__name__}: {exc}") from exc
    scores = [[0.0] * len(candidates) for _ in candidates]
    for left, right in itertools.combinations(range(len(candidates)), 2):
        a, b = vectors[left], vectors[right]
        denominator = math.sqrt(sum(value * value for value in a) * sum(value * value for value in b))
        similarity = sum(x * y for x, y in zip(a, b)) / denominator if denominator else 0.0
        scores[left][right] = scores[right][left] = max(-1.0, min(1.0, similarity))
    return scores


def _lexical_scores(candidates: list[Candidate]) -> list[list[float]]:
    scores = [[1.0 if left == right else 0.0 for right in range(len(candidates))] for left in range(len(candidates))]
    for left, right in itertools.combinations(range(len(candidates)), 2):
        scores[left][right] = scores[right][left] = lexical_similarity(candidates[left], candidates[right])
    return scores


def _rejections_by_cluster(candidates: list[Candidate], clusters: list[list[int]], scores: list[list[float]], threshold: float) -> dict[int, list[str]]:
    membership = {member: index for index, cluster in enumerate(clusters) for member in cluster}
    reasons = {index: [] for index in range(len(clusters))}
    for left, right in itertools.combinations(range(len(candidates)), 2):
        if membership[left] == membership[right]:
            continue
        gate = pair_gate_reasons(candidates[left], candidates[right])
        if not gate and scores[left][right] + 1e-12 < threshold:
            gate = [f"similarity 低于阈值 {threshold:.3f}"]
        if gate:
            text = "；".join(gate)
            for index in {membership[left], membership[right]}:
                if text not in reasons[index]:
                    reasons[index].append(text)
    return reasons


def analyze_semantic_dedupe(
    candidates: list[Candidate],
    mode: str = "report",
    backend: str = "auto",
    threshold: float = DEFAULT_THRESHOLD,
    model: str | None = None,
    date: str = "",
) -> dict:
    if mode not in ("off", "report", "merge"):
        raise ValueError("semantic dedupe mode 只能是 off、report 或 merge")
    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("semantic threshold 必须在 [0, 1] 内")
    items = list(candidates)
    if mode == "off":
        return {"mode": mode, "candidate_count": len(items), "clusters": [], "cluster_count": 0, "merged_count": 0, "potential_merge_count": 0}
    effective_backend, encoder, degraded, degraded_reason = _resolve_backend(items, backend, model)
    try:
        scores = _embedding_scores(items, encoder) if effective_backend == "embeddings" and encoder is not None else _lexical_scores(items)
    except ValueError as exc:
        if backend != "auto":
            raise
        effective_backend, degraded, degraded_reason = "lexical", True, f"{exc}；auto 降级为 lexical"
        scores = _lexical_scores(items)
    clusters = _build_clusters(items, scores, threshold)
    rejections = _rejections_by_cluster(items, clusters, scores, threshold)
    records = []
    for cluster_id, members in enumerate(clusters, 1):
        canonical_index = max(members, key=lambda index: _canonical_key(items[index], index))
        canonical = items[canonical_index]
        ordered = [canonical_index] + [index for index in members if index != canonical_index]
        similarity = _cluster_similarity(members, members, scores) if len(members) > 1 else 1.0
        if len(members) > 1:
            reason = (
                f"{effective_backend} 完全链接相似度 {similarity:.3f} ≥ {threshold:.3f}；"
                "vendor/time/number/model 门禁通过；canonical 按官方来源→独立信源数→分数→时效选择"
            )
        else:
            reason = "独立保留：" + ("；".join(rejections[cluster_id - 1]) or "没有其它候选")
        records.append({
            "cluster_id": f"semantic-{cluster_id:03d}",
            "cluster": f"semantic-{cluster_id:03d}",
            "canonical": canonical.url,
            "canonical_title": canonical.title,
            "urls": [items[index].url for index in ordered],
            "merged_urls": [items[index].url for index in ordered],
            "member_indices": ordered,
            "members": [
                {
                    "url": items[index].url,
                    "title": items[index].title,
                    "source": items[index].source,
                    "independent_source_count": independent_source_count(items[index]),
                    "score": round(items[index].score(), 1),
                }
                for index in ordered
            ],
            "similarity": round(similarity, 4),
            "reason": reason,
        })
    return {
        "schema_version": 1,
        "date": date,
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "mode": mode,
        "requested_backend": backend,
        "backend": effective_backend,
        "model": _clean(model or os.environ.get("AI_BRIEFING_EMBEDDING_MODEL", "")),
        "degraded": degraded,
        "degraded_reason": degraded_reason,
        "threshold": threshold,
        "time_window_hours": TIME_WINDOW_HOURS,
        "candidate_count": len(items),
        "cluster_count": len(clusters),
        "merged_count": len(items) - len(clusters) if mode == "merge" else 0,
        "potential_merge_count": len(items) - len(clusters),
        "clusters": records,
    }


def apply_semantic_dedupe(
    candidates: list[Candidate],
    mode: str = "off",
    backend: str = "auto",
    threshold: float = DEFAULT_THRESHOLD,
    model: str | None = None,
    date: str = "",
    analysis: dict | None = None,
) -> list[Candidate]:
    if mode == "off":
        return list(candidates)
    analysis = analysis or analyze_semantic_dedupe(candidates, mode=mode, backend=backend, threshold=threshold, model=model, date=date)
    if mode == "report":
        return list(candidates)
    from collect_daily import merge_into
    result = []
    for record in analysis["clusters"]:
        member_indices = record.get("member_indices")
        if member_indices is None:
            by_url = {candidate.url: index for index, candidate in enumerate(candidates)}
            member_indices = [by_url[url] for url in record["merged_urls"]]
        canonical = candidates[member_indices[0]]
        for index in member_indices[1:]:
            merge_into(canonical, candidates[index])
        canonical.dedupe = {
            "backend": analysis["backend"],
            "threshold": analysis["threshold"],
            "cluster": record["cluster_id"],
            "canonical": canonical.url,
            "merged_urls": list(record["merged_urls"]),
            "reason": record["reason"],
        }
        result.append(canonical)
    return result


def build_source_overlap(candidates: list[Candidate], date: str = "") -> dict:
    source_events: dict[str, set[int]] = {}
    for index, candidate in enumerate(candidates):
        sources = {_clean(candidate.source)}
        sources.update(_clean(item.get("source")) for item in candidate.merged_from if isinstance(item, dict))
        sources.discard("")
        if not sources:
            sources.add(registrable_domain(candidate.url) or "未知来源")
        for source in sources:
            source_events.setdefault(source, set()).add(index)
    pairs = []
    for source_a, source_b in itertools.combinations(sorted(source_events), 2):
        events_a, events_b = source_events[source_a], source_events[source_b]
        shared = events_a & events_b
        if not shared:
            continue
        union = events_a | events_b
        pairs.append({
            "source_a": source_a,
            "source_b": source_b,
            "shared_count": len(shared),
            "only_a_count": len(events_a - events_b),
            "only_b_count": len(events_b - events_a),
            "overlap_coefficient": round(len(shared) / len(union), 4),
            "typical_shared_events": [
                {"title": candidates[index].title, "url": candidates[index].url}
                for index in sorted(shared)[:3]
            ],
        })
    pairs.sort(key=lambda pair: (-pair["shared_count"], pair["source_a"], pair["source_b"]))
    return {
        "schema_version": 1,
        "date": date,
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "candidate_count": len(candidates),
        "source_count": len(source_events),
        "coefficient": "Jaccard: shared / (only_a + only_b + shared)",
        "pairs": pairs,
    }


def _md(value: Any) -> str:
    return str(value or "").replace("|", "/").replace("\n", " ")


def render_dedupe_markdown(report: dict) -> str:
    lines = [
        f"# {report.get('date') or '当日'} 语义去重报告",
        "",
        f"- 模式：{report['mode']}；后端：{report['backend']}（请求 {report['requested_backend']}）",
        f"- 阈值：{report['threshold']:.3f}；时间窗：±{report['time_window_hours']}h",
        f"- 候选 {report['candidate_count']} 条；簇 {report['cluster_count']} 个；实际合并 {report['merged_count']} 条；潜在合并 {report['potential_merge_count']} 条",
    ]
    if report["degraded"]:
        lines.append(f"- 降级：{report['degraded_reason']}")
    lines += ["", "| 簇 | canonical | 合并 URL 数 | 原因 |", "|---|---|---:|---|"]
    for cluster in report["clusters"]:
        lines.append(
            f"| {cluster['cluster_id']} | {_md(cluster['canonical_title'])}<br>{_md(cluster['canonical'])} | "
            f"{len(cluster['merged_urls'])} | {_md(cluster['reason'])} |"
        )
    if not report["clusters"]:
        lines.append("| - | - | 0 | 无候选 |")
    return "\n".join(lines) + "\n"


def render_overlap_markdown(report: dict) -> str:
    lines = [
        f"# {report.get('date') or '当日'} 信源重叠报告",
        "",
        f"- 候选 {report['candidate_count']} 条；来源 {report['source_count']} 个；仅列共同候选数 > 0 的来源对。",
        f"- 重叠系数：{report['coefficient']}。",
        "",
        "| 来源对 | 共同数 | 甲独有 | 乙独有 | 重叠系数 |",
        "|---|---:|---:|---:|---:|",
    ]
    for pair in report["pairs"]:
        lines.append(
            f"| {_md(pair['source_a'])} ↔ {_md(pair['source_b'])} | {pair['shared_count']} | "
            f"{pair['only_a_count']} | {pair['only_b_count']} | {pair['overlap_coefficient']:.4f} |"
        )
    if not report["pairs"]:
        lines.append("| - | 0 | 0 | 0 | 0.0000 |")
    lines += ["", "## 典型共同事件", ""]
    for pair in report["pairs"]:
        lines.append(f"### {_md(pair['source_a'])} ↔ {_md(pair['source_b'])}")
        lines.append("")
        for event in pair["typical_shared_events"]:
            lines.append(f"- {_md(event['title'])}：{_md(event['url'])}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_semantic_reports(
    out_dir: Path,
    date: str,
    candidates: list[Candidate],
    mode: str = "off",
    backend: str = "auto",
    threshold: float = DEFAULT_THRESHOLD,
    model: str | None = None,
    analysis: dict | None = None,
) -> tuple[Path, Path, Path, Path] | tuple[()]:
    if mode == "off":
        return ()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dedupe = analysis or analyze_semantic_dedupe(candidates, mode=mode, backend=backend, threshold=threshold, model=model, date=date)
    overlap = build_source_overlap(candidates, date=date)
    outputs = (
        out_dir / f"dedupe-{date}.json",
        out_dir / f"dedupe-{date}.md",
        out_dir / f"source-overlap-{date}.json",
        out_dir / f"source-overlap-{date}.md",
    )
    outputs[0].write_text(json.dumps(dedupe, ensure_ascii=False, indent=2), encoding="utf-8")
    outputs[1].write_text(render_dedupe_markdown(dedupe), encoding="utf-8")
    outputs[2].write_text(json.dumps(overlap, ensure_ascii=False, indent=2), encoding="utf-8")
    outputs[3].write_text(render_overlap_markdown(overlap), encoding="utf-8")
    return outputs


def threshold_value(value: str) -> float:
    try:
        threshold = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("阈值必须是数字") from exc
    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise argparse.ArgumentTypeError("阈值必须在 [0, 1] 内")
    return threshold
