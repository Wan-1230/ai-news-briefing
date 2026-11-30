# 信息源与可信度

## 采集源

| 源 | 角色 | 说明 |
|---|---|---|
| ai-news-radar | 主雷达 | GitHub Actions 每 30 分钟–4 小时更新；24h 约 200 条，含官方/媒体/X 聚簇事件 |
| AI HOT | 中文精选 | 公共 API `https://aihot.virxact.com/api/public/items?mode=selected&limit=50`，需浏览器 UA |
| follow-builders | 观点层 | 26 个 X builder、6 档播客、2 个博客；适合补充观点，不适合当要闻唯一来源 |
| OpenAI / DeepMind RSS | 官方核验 | 直接读官方 feed，用于交叉确认 |
| IT之家 / 界面 / 36氪 / ITBear | 可截图媒体 | 官方页不可截时作为证据来源，标注 `媒体报道` |

## 可信度分级

- `官方确认`：URL 属于厂商官方域名，或来自官方 RSS/官方模型卡/官方公告。
- `多源印证`：默认路径沿用 `source_count ≥ 2` 或聚簇来源名 ≥ 2；语义 `merge` 路径按 `independent_source_count ≥ 2` 重算。
- `单源信号`：只有 1 个独立来源，尤其是 X/微博/公众号。可进候选池，但不进「要闻」推荐。
- `source_count` 保留旧语义：候选自报来源数与 `merged_from` URL 数的最大值。
- `independent_source_count` 按 `merged_from` 与主 URL 的可注册域名去重计数；同域多 URL 只算 1 个独立信源。

## 语义去重（P2-1）

在现有 `dedupe()` 后、`annotate_history()` 前执行，默认关闭，不改变默认采集路径。

```bash
# 只报告，不改变候选数量与顺序
python scripts/collect_daily.py --semantic-dedupe report --semantic-backend lexical

# 合并候选，并重新计算 confidence 与推荐
python scripts/collect_daily.py --semantic-dedupe merge --semantic-backend lexical \
  --semantic-threshold 0.62

# 显式本地 embedding 模型；模型目录不存在时 auto 降级为 lexical
python scripts/collect_daily.py --semantic-dedupe merge --semantic-backend auto \
  --semantic-model /path/to/local-model
```

- `--semantic-dedupe off|report|merge`：默认 `off`；`off` 不生成语义报告，`report` 只写报告，`merge` 复用 `merge_into()`。
- `--semantic-backend lexical|embeddings|auto`：默认 `auto`。`lexical` 使用标题字符 2-gram Dice 系数，仅依赖 Python 标准库。
- `--semantic-threshold`：默认 `0.62`，范围 `[0,1]`；完全链接聚类要求簇内所有候选对都达到阈值。
- `--semantic-model`：本地模型目录；未传时读取 `AI_BRIEFING_EMBEDDING_MODEL`。`embeddings` 显式模式缺少模型或加载失败返回非零；`auto` 无模型、路径不存在或加载/编码失败时降级为 `lexical`，并在报告 `degraded/degraded_reason` 标记。
- 硬门禁：厂家均已知且不同则拒绝；双方均有时间且相差超过 72h 则拒绝；双方均提取到型号或数字实体且集合不同则拒绝。缺失时间或单侧缺失实体不单独阻断。
- canonical 顺序：官方来源 → 当前 `independent_source_count` → 当前分数 → 发布时间；同分保持输入顺序。
- 报告：`out/daily/dedupe-<date>.json|md` 记录后端、阈值、簇、canonical、合并 URL 与原因；`out/daily/source-overlap-<date>.json|md` 记录来源对、共同数、各自独有数、典型共同事件。
- 重叠系数使用 Jaccard：`shared / (only_a + only_b + shared)`；只列共同候选数大于 0 的来源对，不自动修改 `sources.yaml`。

## 过滤规则（已在 collect_daily.py 内置）

- 周报/日报/周刊/速递/早报/newsletter/digest/roundup 降权并排除出推荐。
- `详解/手把手/教程/观点/复盘/解读/如何/指南/玩法/实测` 视为观点文，排除出推荐。
- `传闻/曝/据称/据悉/可能/计划/或将/未证实` 在非官方来源上降权。
- 同厂家 + 同事件关键词（模型名、IPO、融资、收购）合并为一条。
- 厂家按标题中最早出现的位置判定，避免被摘要里的其它厂家带偏。

## 写稿红线

- 旁白和卡片只能使用截图正文、候选摘要里出现的事实；数字、日期、型号必须能在来源里找到。
- 官方发布与媒体报道分开标注，不把媒体转述写成官方口径。
- 日期用系统时间现取；没有官方发布时要明确说明，不用传闻或旧模型填充。
- 成片条数和时长由内容决定，不设 30 秒上限；不为卡时长删掉重要条目。