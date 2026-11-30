---
name: ai-news-briefing
description: 生成每日 AI 早报视频：聚合 ai-news-radar、AI HOT、follow-builders 与官方 RSS，抓取新闻原文截图作为可信参考，写入中文旁白与卡片，用 HyperFrames 渲染 4K 成片，自动生成 16:9/4:3 横版封面并验收。Use when the user asks for an AI 早报 / AI 日报视频 / 每日 AI 资讯成片 / daily AI briefing video, or wants to turn collected AI news into a rendered news video.
---

# AI 早报视频

## 总览

把「每日 AI 资讯 → 带原文截图的 4K 新闻视频」拆成 8 步：采集与健康检查、选稿、证据截图与审核、写稿、构建、渲染与硬验收、发布物料、B 站投稿。成片时长由内容决定，不设 30 秒上限。

P2 增强全部为可选开关，默认仍走中文、单体模板、A 封面、无 BGM 的旧路径：

- 语义去重与信源重叠报告。
- 反馈台账与 ISO 周复盘。
- BGM/转场 SFX、英文覆盖层、ASR 关键实体回读。
- 单体/模块化双模板。
- 封面 A/B 实验。

## 前置依赖

- Python 3.12：`numpy`、`soundfile`、`playwright`（含 Chromium）、`requests`、`pyyaml`、`pillow`；TTS 另需 `torch`、`qwen_tts`
- Node 18+：`npx --yes hyperframes@0.8.197`（compositions / check / snapshot / render）
- FFmpeg / ffprobe：设置 `FFMPEG_BIN` / `FFPROBE_BIN`，或把所在目录加入 PATH
- 字体：`NotoSansSC-VF.ttf`、`NotoSerifSC-VF.ttf` 放到工程 `assets/fonts/`
- 语音（二选一）：
  - 本地 Qwen3-TTS：`AI_BRIEFING_TTS_MODEL` 指向模型目录（GPU 可用时自动走 CUDA；中英文都走同一入口）
  - 火山 TTS：`VOLC_TTS_APPID` / `VOLC_TTS_TOKEN` / `VOLC_TTS_VOICE_TYPE`（云晓辰-知性的 voice_type 必须从控制台取；英文需显式语言配置）
- 截图浏览器：`AI_BRIEFING_CHROMIUM` 指向 `chrome.exe`（Playwright 缓存里的 Chromium 也可）
- 可选语义去重：`sentence-transformers` + 本地 embedding 模型；缺失时 `auto` 明确降级为词法后端
- 可选 ASR：`faster-whisper` + 本地模型；缺失时 `auto` 标记 skipped，`required` 返回非零

## 快速开始

```bash
python scripts/new_project.py --dir ../ai_brief --fonts-dir ../hf_news/assets/fonts
cd ../ai_brief
python scripts/collect_daily.py --top 20 --recommend 8 \
  --strict-sources --min-candidates 100 --min-official 2 \
  --semantic-dedupe report
# 按 references/pipeline.md 写 assets/evidence/evidence_plan.json
python scripts/capture_evidence.py --plan assets/evidence/evidence_plan.json
python scripts/capture_evidence.py --approve <id1,id2>
# 按 references/content-schema.md 写 content.json
python build.py --speed 1.68 --strict-evidence
export PATH="<ffmpeg-dir>:$PATH"
npx --yes hyperframes@0.8.197 compositions
npx --yes hyperframes@0.8.197 check
npx --yes hyperframes@0.8.197 snapshot --at 2,9,20,49,57.5 --output out/snap --no-end
npx --yes hyperframes@0.8.197 render --quality high --output out/ai_brief_4k.mp4
python ../ai-news-briefing/scripts/verify_render.py out/ai_brief_4k.mp4
python scripts/export_delivery.py --project . --season-id <合集ID> --section-id <小节ID>
# 可选：B 站发布（默认 dry-run，确认后加 --execute）
python scripts/publish_bilibili.py --project . --cookie <cookies.json>
```

## 八步流程与门槛

1. **采集与健康检查**：`collect_daily.py` 从 `config/sources.yaml` 读取信源，输出 `candidates-<date>.json|md` 和 `source-health-<date>.json`。生产命令加 `--strict-sources --min-candidates 100 --min-official 2`；任一信源失败/降级/空或数量不足必须返回非零。跨日状态写入 `state/seen.json`，候选标记 `new/continuing`。语义去重默认 `off`；`--semantic-dedupe report` 只生成 `dedupe-<date>` 与 `source-overlap-<date>` 报告，`merge` 才改候选。`independent_source_count` 按独立域名计数，旧 `source_count` 保留。
2. **选稿**：从 `recommended` 里选 6–10 条。每条必须有可打开、可截图的原文页；优先官方公告、模型发布、产品更新；过滤周报/日报/观点文；不为时长删新闻。
3. **证据截图与审核**：写 `assets/evidence/evidence_plan.json`，运行 `capture_evidence.py`。manifest 记录 HTTP 状态、SHA-256、尺寸、正文长度和质量；人工看图后运行 `--approve <id1,id2>`。官方页不可截时用 IT之家、界面新闻、36氪、ITBear 等媒体报道，`label` 写 `媒体报道`。
4. **写稿**：只使用截图正文和候选摘要里的事实；每条 1–2 句旁白、2 张卡片；写 `content.json`（schema 见 `references/content-schema.md`）；来源行写 `来源 · 域名 · 原文 <日期>`，截图脚注写 `截取 <日期>`。封面图按 `references/cover-design.md` 的骨架写：`cover.hook_lines`（1–3 行、每行 2–6 字）、`cover.subhook`（一行事实）、`cover.logos`（厂商 logo 墙）；钩子必须有事实支撑，不能编造数字。
5. **构建**：`python build.py --speed 1.68 --strict-evidence`。构建前执行 `validate_content.py`；严格模式要求截图哈希且人工审核通过。配音缓存按文案/音色/速度/模型/语言签名失效。输出 `index.html`、`assets/audio/mix.wav`、`assets/audio/timeline.json`、`assets/audio/audio-report.json`，并自动生成封面；封面失败会终止构建。
   - 可选 BGM/SFX：`--bgm`、`--bgm-volume`、`--transition-sfx`、`--transition-sfx-volume`；未配置时混音走旧分支。
   - 双语：`--locale en` 读取 `locales.en`，每次只朗读一种语言；缺任一朗读屏英文旁白直接失败。
   - 模板：`--composition-mode modular` 生成根合成与 `compositions/stage.html`；默认 `monolith`。
   - ASR：`--asr-check auto|required`；`auto` 缺模型跳过，`required` 缺模型或实体失败。
   - 反馈：`--record-selection` 记录实际入选 story，重复内容不重复写。
6. **渲染与硬验收**：compositions → check → snapshot → render high → `verify_render.py`。验收器任一失败即非零：3840×2160、30fps、AAC 48k、时长与时间轴一致、封面尺寸正确、每个切换点点击音峰值 ≥ 0.10 且点击前静音窗 ≤ 0.05。模块化必须列出 `main` 与 `stage`，关键帧与单体逐像素一致。
7. **发布物料**：`export_delivery.py` 输出 `delivery/`：两张封面、`subtitles.srt`、`description.md`、`sources.md`、`publish.json`、`manifest.json`（含 SHA-256）。`--locale en` 输出 `subtitles.en.srt`、`description.en.md`、`sources.en.md`、`publish.en.json`、`manifest.en.json` 与 `.en` 封面。
8. **B 站发布（可选）**：`publish_bilibili.py` 先读 `delivery/publish.json` dry-run；确认后加 `--execute`。上传前写 intent 和视频哈希，已有 BV 默认续做对账；上传后自动 `season add`、读回公开稿件状态和合集归属。

## 反馈与周复盘

```bash
python scripts/record_feedback.py --date 2026-11-30 --story-id kimi_k31 \
  --action corrected --reason "数字与原文不一致" --content-hash <sha256>
python scripts/record_feedback.py --date 2026-11-30 --story-id cover-B \
  --action cover_result --content-hash <sha256> --cover-design B \
  --period 2026-11-24..11-30 --impressions 12000 --clicks 840
python scripts/weekly_review.py --project . --week 2026-W49 --min-sample 10
```

- 反馈写入 `out/daily/feedback-<date>.jsonl`；去重键为 `content_hash + action + story_id`。
- 周报输出 `out/weekly-<ISO周>.json|md`；小样本只列绝对数量并标注样本不足，不自动改信源权重或稿子。
- 封面实验指标按设计汇总，记录数不足 `--min-sample` 时点击率显示“样本不足”。

## 硬规则

- 不编造事实、数字、日期；日期用系统时间现取。
- 官方一手源优先；X/社交/公众号默认单源，必须再有第二个来源才能进「要闻」。
- 证据标签分三档：官方公告/官方博客/官方研究、媒体报道、技术博客；媒体源不允许写成官方。
- 成片不设 30 秒上限，条数由内容价值决定。
- 封面从 `content.json` 生成，不截视频帧；16:9 用于 B 站等横版平台，4:3 用于公众号/其他位置；A 默认，B 只在显式选择或 A/B 实验时生成。
- 封面只放“超大钩子 + 厂商标识 + 一行副钩子”，不要放 8 条索引小字；缩略图尺寸下先读大字。
- B 站发布默认只做 dry-run；`cookies.json` 不进仓库，用户明确说“发”才执行上传。
- 不把空候选、旧数据回退、未审核截图、错误封面或未对账投稿当成成功；相关命令必须返回非零。
- 生产构建使用 `--strict-evidence`；截图重跑后旧审核只保留历史，不自动继承。
- 混音避免最终 `loudnorm` 截断时长，用定长 PCM + 峰值归一；启用 BGM/SFX 后重新核对点击窗与削波。
- 渲染前必须让 ffmpeg/ffprobe 在 PATH 或 `FFMPEG_BIN`/`FFPROBE_BIN` 中，否则 `render` 直接失败。
- 语义去重、embeddings、ASR 都不得静默伪装成功；降级写报告，严格模式失败。
- ASR 只报告，不自动改稿；tiny 模型不足以做中文实体验收，生产用更大本地模型。

## 资源

- `scaffold/`：可复制的工程脚手架（`build.py`、`template.tpl`、采集/截图/校验/TTS/封面/反馈/ASR/发布脚本、`config/sources.yaml`、GSAP、示例 `content.json`、示例截图计划）
- `scripts/new_project.py`：创建工程、复制脚手架与字体；`--update` 可升级旧工程脚本/模板/配置
- `scripts/verify_render.py`：规格、时长、封面、点击音硬验收
- `tests/`：离线单测；仓库 CI 运行 `unittest`
- `references/pipeline.md`：每步命令、字段与预期输出
- `references/content-schema.md`：`content.json` 全字段
- `references/cover-design.md`：封面 A/B、钩子公式、尺寸、logo 规则与自检清单
- `references/troubleshooting.md`：本机网络、Chromium、GPU TTS、FFmpeg、ASR、模块化等已知坑
- `references/sources.md`：信息源、可信度分级、语义去重与写稿红线
- `references/bilibili.md`：biliup 自动投稿方案（可选，默认 dry-run）
