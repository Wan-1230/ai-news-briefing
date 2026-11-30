# 流程细节

## 0. 创建工程

```bash
python scripts/new_project.py --dir ../ai_brief --fonts-dir ../hf_news/assets/fonts
cd ../ai_brief
```

生成结构：

```
ai_brief/
├── build.py                # 配音 → 时间轴 → 混音 → index.html
├── template.tpl            # HyperFrames 模板（4K、双层进度条、擦除转场、来源截图面板）
├── package.json            # npx hyperframes@0.8.197
├── content.example.json    # 8 条完整示例
├── config/sources.yaml     # 信源开关与 URL
├── scripts/
│   ├── collect_daily.py    # 多源采集、健康报告、跨日状态、语义去重
│   ├── semantic_dedupe.py  # 词法/本地 embedding 后端、簇与信源重叠报告
│   ├── record_feedback.py  # 人工反馈 JSONL、构建入选记录
│   ├── weekly_review.py    # ISO 周复盘、小样本保护
│   ├── capture_evidence.py # 原文截图、哈希、质量与审核
│   ├── validate_content.py # content/evidence 门禁
│   ├── verify_speech.py    # 最终母带 ASR 关键实体回读
│   ├── make_covers.py      # 16:9 / 4:3 横版封面
│   ├── export_delivery.py  # SRT、简介、来源、哈希清单
│   ├── publish_bilibili.py # dry-run、上传、合集、对账
│   └── tts_provider.py     # Qwen3-TTS / 火山
├── assets/
│   ├── fonts/              # NotoSansSC-VF.ttf / NotoSerifSC-VF.ttf
│   ├── logos/              # 厂商 SVG
│   ├── vendor/gsap.min.js
│   ├── audio/raw|vo|mix
│   └── evidence/           # 截图 + manifest.json
├── state/seen.json         # 跨日去重状态
├── delivery/               # 发布物料
└── out/                    # 候选清单、抽帧、成片、投稿日志
```

## 1. 采集候选

```bash
python scripts/collect_daily.py --top 20 --recommend 8 \
  --strict-sources --min-candidates 100 --min-official 2
```

- 信源从 `config/sources.yaml` 读取；默认 ai-news-radar、AI HOT、follow-builders、OpenAI/DeepMind RSS。
- `--offline` 只读本地克隆；`--no-rss` 跳过 RSS；`--new-only` 只输出窗口内新候选。
- 输出：`candidates-<date>.json|md`、`source-health-<date>.json`；状态写入 `state/seen.json`。
- 字段新增：`source_health / history_status / first_seen / last_seen / independent_source_count`；语义合并候选另有 `dedupe`。
- 远端失败回退本地数据时，数据超过 26h 会拒绝回退；候选默认过滤超过 72h 的旧闻。
- 严格模式会把失败、降级、空信源以及数量/官方确认不足都变成非零退出。

语义去重默认 `off`，需要时显式开启：

```bash
python scripts/collect_daily.py --semantic-dedupe report --semantic-backend lexical \
  --semantic-threshold 0.62
python scripts/collect_daily.py --semantic-dedupe merge --semantic-backend auto \
  --semantic-model /path/to/local-model
```

- `report` 不改变候选数量与顺序；`merge` 在旧 `dedupe()` 后、`annotate_history()` 前合并，并重算 `confidence` 与推荐。
- `lexical` 为标题字符 2-gram Dice；`embeddings` 仅懒加载显式本地模型。`auto` 无模型或模型不可用时降级为 `lexical`，在 `degraded/degraded_reason` 标记；显式 `embeddings` 失败返回非零。
- 配对硬门禁：厂家兼容、双方时间相差 ≤72h、数字/型号实体不冲突；canonical 依次按官方来源、独立信源数、当前分数、时效选择。
- 非 `off` 时生成 `dedupe-<date>.json|md` 与 `source-overlap-<date>.json|md`。重叠系数为 Jaccard，只报告绝对数量，不自动改信源配置。

门槛：候选池 ≥ 100；官方确认 ≥ 2；所有启用信源状态为 `ok`。

## 2. 选稿与写截图计划

从 `recommended` 里选 6–10 条。每条都要有能打开的原文页；官方页打不开时，用 IT之家、界面新闻、36氪、ITBear 等媒体报道替代，并保留官方链接在旁白来源里。

写 `assets/evidence/evidence_plan.json`：

```json
{
  "items": [
    {
      "id": "anthropic_ipo",
      "url": "https://www.anthropic.com/news/s1-sec",
      "label": "官方公告",
      "source": "anthropic.com",
      "position": "center center",
      "fit": "cover"
    }
  ]
}
```

- `id`：同时用作截图文件名与 content.json 的 story id。
- `label`：`官方公告` / `官方博客` / `官方研究` / `媒体报道` / `技术博客`。
- `position`：`object-position`，如 `top center`、`center 85%`、`center center`。页面顶部留白多时，用 `center 80%–100%` 把正文移到面板里。
- `fit`：`cover`（默认，铺满）或 `contain`（正文很长很宽时完整显示）。

## 3. 抓证据截图

```bash
python scripts/capture_evidence.py --plan assets/evidence/evidence_plan.json
python scripts/capture_evidence.py --list
python scripts/capture_evidence.py --approve anthropic_ipo,meta_funding
```

- 输出：`assets/evidence/<id>.png`、`manifest.json`、`out/evidence_text/<id>.txt`。
- manifest 记录 `http_status / final_url / title / h1 / text_length / quality / bytes / width / height / sha256 / approved`。
- 质量分为 `ok / thin / login_wall / blank`；严格构建只放行 `ok` 且 `approved=true`。
- 重跑截图会重置审核状态，但把上一次审核保存在 `previous_review`。
- 计划缺失默认报错；只有显式 `--allow-builtin` 才使用内置示例。

## 4. 写 content.json

结构见 `references/content-schema.md`。硬要求：

- `narration` 只写截图正文/候选摘要里有的事实，1–2 句，约 25–50 字。
- 每条 story 2 张卡片（内容少时 `single: true` + 1 张），`body` 约 30–60 字。
- `source` 写 `来源 · 域名 · 原文 <日期>`；`evidence.captured` 写 `截取 <日期>`。
- `nav` 只放实际用到的类型；底部进度条按 `nav.w` 分配宽度。
- 封面 `index` 条数 = story 条数；`meta` 写 `["<date>", "公开信息整理", "<N> 条要闻"]`。

## 5. 构建

```bash
python build.py --speed 1.68 --strict-evidence
python build.py --reuse-tts --reuse-master --speed 1.68 --strict-evidence
python build.py --reuse-tts --reuse-master --speed 1.68 --strict-evidence --record-selection

# 英文构建；缺任一英文朗读旁白会非零退出
python build.py --locale en --speed 1.68 --strict-evidence

# 可选增强混音与 ASR 回读
python build.py --bgm assets/audio/bgm.wav --bgm-volume 0.06 \
  --transition-sfx assets/audio/transition.wav --transition-sfx-volume 0.25 \
  --asr-check auto
```

- 构建前执行 `validate_content.py`：字段、ID、nav、卡片、截图文件、manifest、哈希、审核状态、`meta.audio` 和英文覆盖层。
- `--record-selection` 在校验通过后记录实际入选的 `type=story`；写入 `out/daily/feedback-<date>.jsonl`，按 `content_hash + action + story_id` 去重，重复构建不重复写。
- 配音缓存签名包含实际旁白、语言、provider、音色、速度、模型路径；任一变化自动重做。英文模式不静默复用无签名旧缓存。
- GPU 可用时 Qwen3-TTS 自动走 CUDA；CPU 生成很慢。火山英文需 `VOLC_TTS_LANGUAGE=en`，不支持时明确失败。
- 未配置 BGM/SFX 时走原 PCM 分支；配置后 BGM 循环/裁切、淡入淡出、点击窗口平滑 ducking，SFX 叠加但不改时间轴。
- 输出 `index.html`、`mix.wav`、`timeline.json`、`assets/audio/audio-report.json`；封面生成失败会直接终止构建。
- `--asr-check off|auto|required` 在最终母带生成后执行；`auto` 缺 `faster-whisper` 或本地模型时写 `skipped` 并继续，`required` 失败返回非零。

## 6. 封面

封面不是截视频帧，而是按 B 站缩略图逻辑重排：**超大钩子 + 厂商 logo 墙 + 一行副钩子**。完整版式、尺寸和自检见 `references/cover-design.md`。

```bash
python scripts/make_covers.py --project . --locale zh
python scripts/make_covers.py --project . --locale en
python scripts/make_covers.py --project . --all-variants
python scripts/make_covers.py --project . --design B
```

- `cover.design` 支持 `A`（左右分栏，默认）和 `B`（居中海报 + 底部 logo 栏）；显式 B 失败不回退。
- 中文旧文件名保持 `cover_16x9.png|jpg`、`cover_4x3.png|jpg`，并指向选中设计。
- 候选文件为 `cover_A_16x9.*`、`cover_B_16x9.*`、`cover_A_4x3.*`、`cover_B_4x3.*`；英文加 `.en`。
- `manifest.json` 记录选中设计、候选尺寸与 SHA-256；`cover-experiment.json` 记录 A/B 实验状态和指标字段。

- 16:9：1920×1080，用于 B 站等横版平台；JPG < 5MB，满足 B 站 ≥1146×717 的要求。
- 4:3：1440×1080，用于公众号、小红书、站内推荐等位置；左侧大字、右侧 2×3 logo 墙。
- 两张都输出 PNG（无损）和 JPG（上传用）。
- 大标题：`cover.hook_lines`，1–3 行，每行 2–6 字；`cover.headline` 只作长文案/备选。钩子必须有事实支撑。
- 副钩子：`cover.subhook`，一行事实；不要放 8 条索引小字。
- Logo：`cover.logos` 指定 key，素材在 `assets/logos/`；当前支持 `openai/anthropic/meta/kimi/minimax/kuaishou/vllm/deepseek/google/mistral/tencent/reddit/apple/linux/oracle/nvidia/baidu/bytedance`，缺文件时自动退化为文字标。
- 字体缺失会显示方框；确保 `assets/fonts/NotoSansSC-VF.ttf` 和 `NotoSerifSC-VF.ttf` 存在。
- 钩子太长时减少每行字数，或调 `make_covers.py` 的 `font_size()`；不要让大字缩到失去冲击力。

## 7. 渲染与验收

```bash
export PATH="<ffmpeg-dir>:$PATH"
npx --yes hyperframes@0.8.197 compositions
npx --yes hyperframes@0.8.197 check
npx --yes hyperframes@0.8.197 snapshot --at 2,9,20,49,57.5 --output out/snap --no-end
npx --yes hyperframes@0.8.197 render --quality high --output out/ai_brief_4k.mp4
python ../ai-news-briefing/scripts/verify_render.py out/ai_brief_4k.mp4

# 模块化：根合成 + compositions/stage.html
python build.py --composition-mode modular --speed 1.68 --strict-evidence
npx --yes hyperframes@0.8.197 compositions

# 真实验证 ASR（只读 vo_<id>.wav，不改稿）
python scripts/verify_speech.py --project . --engine required \
  --model /path/to/local/faster-whisper-model
```

门槛：

- 默认 `--composition-mode monolith`，单体路径不变。
- 模块化路径必须能列出 `main` 与 `stage` 两个 composition；`stage` 使用 `<template>`、`data-composition-src="compositions/stage.html"`，并注册 `window.__timelines["stage"]`。
- 模块化与单体在封面入场、每次转场前后、尾屏的关键帧应逐像素一致。
- `check`：0 error；Layout 0 error；Motion 0 error。`text_below_floor`、`line_unread` 是建议项，能改文案就改，改不动不阻塞。
- 抽帧：封面索引完整；每条右侧来源截图能看到标题/正文/域名/截取日期；底栏厂家名称不溢出。
- `verify_render.py` 是硬验收：3840×2160、30fps、AAC 48k、时长与时间轴一致、封面尺寸正确、每个切换点点击音峰值 ≥ 0.10 且点击前静音段峰值 ≤ 0.05；任一失败返回非零。
- 尾屏：在最后一个切换点 +0.5s 之后抽帧（内容入场从 `ts+0.5` 开始）。
- 封面：`cover_16x9` 1920×1080、`cover_4x3` 1440×1080；两张都要打开看，标题不能溢出、不能压住 logo。

## 8. 发布物料与 B 站

```bash
python scripts/export_delivery.py --project . --season-id <合集ID> --section-id <小节ID>
python scripts/export_delivery.py --project . --locale en --season-id <合集ID> --section-id <小节ID>
python scripts/publish_bilibili.py --project . --cookie <cookies.json>          # dry-run
python scripts/publish_bilibili.py --project . --cookie <cookies.json> --execute
```

- 中文 `delivery/` 文件名保持不变；英文输出 `subtitles.en.srt`、`description.en.md`、`publish.en.json`、`sources.en.md`、`manifest.en.json` 和 `.en` 封面。
- 英文标题/简介/标签来自合并后的 `locales.en`；来源清单保留原 URL，不伪造翻译来源。
- 投稿脚本优先读 `publish.json`；上传前写 intent 和视频哈希，已有 BV 默认续做对账，避免重复投稿。
- 上传后执行 `season add`，再用公开 API 核对稿件状态、用 `season sections` 核对合集归属。

## 9. 人工反馈与周复盘

```bash
# 追加人工反馈；action: selected/rejected/corrected/published/cover_result
python scripts/record_feedback.py --date 2026-11-30 --issue 11.30 \
  --story-id kimi_k31 --candidate-url https://kimi.com/blog/k3-1 \
  --action corrected --reason "数字与原文不一致" --source kimi.com \
  --content-hash <story-sha256>

# 发布与封面人工结果
python scripts/record_feedback.py --date 2026-11-30 --bvid BV1xxx \
  --story-id issue --action published --reason "上传完成" --content-hash <issue-sha256>
python scripts/record_feedback.py --date 2026-11-30 --bvid BV1xxx \
  --story-id cover-B --action cover_result --reason "B 版进入下一轮" \
  --content-hash <cover-b-sha256> --cover-design B \
  --period 2026-11-24..11-30 --impressions 12000 --clicks 840

# 指定 ISO 周；默认样本门槛 10
python scripts/weekly_review.py --project . --week 2026-W49 --min-sample 10
```

- 反馈文件：`out/daily/feedback-<date>.jsonl`，基础字段为 `timestamp/date/issue/bvid/story_id/candidate_url/action/reason/source/content_hash`；封面实验记录可带 `metrics`。
- `metrics` 可包含 `design/period/impressions/clicks/ctr`；曝光、点击必须为非负整数，点击不得大于曝光，`ctr` 在 0–1。
- 去重键：`content_hash + action + story_id`，跨日期台账生效；同一封面更新指标时应使用新的内容哈希。
- 周报读取本周 `candidates-<date>.json`、`feedback-<date>.jsonl` 与 `out/publish-<BV>.json`，输出 `out/weekly-<ISO周>.json|md`。
- 周报汇总入选厂家、分类、来源、拒绝/修正原因、发布状态与封面人工结果；封面实验指标按设计汇总，记录数不足 `--min-sample` 时点击率显示“样本不足”。
- 周复盘只读候选、反馈与发布日志，不自动修改 `config/sources.yaml` 或 `content.json`。
