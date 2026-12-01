# ai-news-briefing

把每日 AI 资讯做成一支带**原文截图**的 4K 新闻视频。这是一个可在 Qoder / Claude Code 等支持 SKILL.md 的智能体里运行的技能包。

![预览](docs/preview-cover.jpg)

## 它做什么

1. **采集与健康检查**：合并 ai-news-radar、AI HOT、follow-builders 与官方 RSS；信源配置化，输出健康报告和跨日 `new/continuing` 状态。
2. **语义去重与信源重叠**：可选 `off/report/merge`；词法基线、可选本地 embeddings、独立域名计数、硬门禁防误合并。
3. **选稿与抓证据**：截图记录 HTTP 状态、SHA-256、质量和人工审核；官方页不可截时用媒体来源并标注。
4. **写稿与校验**：生成 `content.json`；构建前检查字段、索引数量、截图存在性、哈希和审核状态。
5. **配音与合成**：本地 Qwen3-TTS 或火山 TTS；缓存按文案/音色/速度/模型/语言签名失效；可选 BGM、转场 SFX 与点击窗 ducking。
6. **渲染**：HyperFrames 渲染 4K MP4，**不设 30 秒上限**；支持单体与 sub-composition 双模板；同时生成 A/B 两种 16:9 与 4:3 钩子封面。
7. **硬验收**：规格、时长、封面、点击音任一失败即非零。
8. **发布物料**：SRT、简介、来源、封面、`publish.json` 和 SHA-256 清单；可输出英文交付物。
9. **B 站投稿**：dry-run → intent/hash → 上传 → 合集 → 状态读回，避免重复投稿和假成功。
10. **反馈闭环**：JSONL 台账、ISO 周复盘、封面实验结果；小样本只报绝对数量。

## 仓库结构

```text
.
├── ai-news-briefing/          # 技能包（复制到 skills 目录即可用）
│   ├── SKILL.md
│   ├── scripts/               # new_project.py / verify_render.py
│   ├── tests/                 # 离线单测
│   ├── references/            # 流程、content schema、封面设计、故障排查、信息源、B 站投稿
│   └── scaffold/              # build.py、template.tpl、config、采集/截图/校验/TTS/封面/反馈/ASR/发布脚本
├── docs/preview-cover.jpg
├── LICENSE
└── README.md
```

## 封面

构建结束会自动读 `content.json`，生成两张横版封面（不是截视频帧）：

- `out/covers/cover_16x9.png|jpg`：1920×1080，适合 B 站等横版平台
- `out/covers/cover_4x3.png|jpg`：1440×1080，适合公众号/其他位置
- 旧文件名始终指向**选中设计**；候选文件为 `cover_A_16x9.*`、`cover_B_16x9.*`、`cover_A_4x3.*`、`cover_B_4x3.*`
- A：左侧超大钩子 + 右侧 logo 墙（默认）
- B：同品牌深色居中海报 + 底部 logo 栏
- `manifest.json` 记录选中设计、候选尺寸与 SHA-256；`cover-experiment.json` 记录 A/B 实验状态
- 封面不放 8 条索引小字；缩略图尺寸下先读大字
- 版式、钩子公式、A/B 与自检见 [`references/cover-design.md`](ai-news-briefing/references/cover-design.md)

## 安装

Qoder（用户级）：

```bash
git clone https://github.com/Wan-1230/ai-news-briefing.git
cp -r ai-news-briefing/ai-news-briefing ~/.qoder-cn/skills/
```

项目级：把 `ai-news-briefing/` 复制到项目的 `.qoder/skills/`。

安装后在对话里说“生成今天的 AI 早报视频”，或调用 `/ai-news-briefing`。

## 依赖

- Python 3.12：`numpy`、`soundfile`、`playwright`（含 Chromium）、`requests`、`pyyaml`、`pillow`
- Node 18+：`npx --yes hyperframes@0.8.197`
- FFmpeg / ffprobe：加入 PATH，或设置 `FFMPEG_BIN` / `FFPROBE_BIN`
- 字体：`NotoSansSC-VF.ttf`、`NotoSerifSC-VF.ttf`（Noto Sans/Serif SC 可变字体，仓库不打包）
- 语音（二选一）：
  - 本地 Qwen3-TTS：`AI_BRIEFING_TTS_MODEL` 指向模型目录
  - 火山 TTS：`VOLC_TTS_APPID` / `VOLC_TTS_TOKEN` / `VOLC_TTS_VOICE_TYPE`
- 可选语义去重：`sentence-transformers` + 本地 embedding 模型
- 可选 ASR：`faster-whisper` + 本地模型

## 快速开始

```bash
python ai-news-briefing/scripts/new_project.py --dir ./ai_brief --fonts-dir ./fonts
cd ai_brief
python scripts/collect_daily.py --top 20 --recommend 8 \
  --strict-sources --min-candidates 100 --min-official 2 \
  --semantic-dedupe report
# 写 assets/evidence/evidence_plan.json（字段见 references/pipeline.md）
python scripts/capture_evidence.py --plan assets/evidence/evidence_plan.json
python scripts/capture_evidence.py --approve <id1,id2>
# 写 content.json（schema 见 references/content-schema.md）
python build.py --speed 1.5 --strict-evidence
export PATH="<ffmpeg-dir>:$PATH"
npx --yes hyperframes@0.8.197 compositions
npx --yes hyperframes@0.8.197 check
npx --yes hyperframes@0.8.197 render --quality high --output out/ai_brief_4k.mp4
python ai-news-briefing/scripts/verify_render.py out/ai_brief_4k.mp4
python scripts/export_delivery.py --project . --season-id <合集ID> --section-id <小节ID>
```

## 可选增强

```bash
# 模块化模板（根合成 + compositions/stage.html）
python build.py --composition-mode modular --speed 1.5 --strict-evidence

# 双语：英文旁白、英文封面与英文交付物
python build.py --locale en --speed 1.5 --strict-evidence
python scripts/make_covers.py --project . --locale en
python scripts/export_delivery.py --project . --locale en

# BGM / 转场 SFX
python build.py --bgm assets/audio/bgm.wav --bgm-volume 0.06 \
  --transition-sfx assets/audio/transition.wav

# ASR 关键实体回读（只读母带，不改稿）
python scripts/verify_speech.py --project . --engine required \
  --model /path/to/local/faster-whisper-model

# 封面 A/B
python scripts/make_covers.py --project . --all-variants

# 反馈与周复盘
python scripts/record_feedback.py --date 2026-11-30 --story-id kimi_k31 \
  --action corrected --reason "数字与原文不一致" --content-hash <sha256>
python scripts/weekly_review.py --project . --week 2026-W49 --min-sample 10
```

## B 站发布（可选）

可以用 [biliup](https://github.com/biliup/biliup) 自动投稿：先在本机扫码登录，再用 `biliup upload` 传视频、标题、分区、标签和 16:9 封面；上传成功后用 `biliup season add --vid <BV> <SECTION_ID>` 加入“AI早报”合集的“正片”小节。

脚手架里的 `scripts/publish_bilibili.py` 把整套流程串起来：

```bash
python scripts/export_delivery.py --project . --season-id <合集ID> --section-id <小节ID>
python scripts/publish_bilibili.py --project . --cookie <cookies.json>          # dry-run
  # 确认后加 --execute
```

脚本优先读 `delivery/publish.json`；上传前写 intent 和视频哈希，已有 BV 默认续做对账；上传后自动加入合集并读回公开状态。默认只做 dry-run，`cookies.json` 不进仓库。详见 `ai-news-briefing/references/bilibili.md`。

## 已验证

- 离线单测：**74 项全部通过**，覆盖语义去重、独立域名计数、反馈台账、周复盘、音频 ducking、双语覆盖层、ASR 规范化、A/B 封面、单体/模块化结构。
- 模块化实测：`compositions` 列出 `main` 与 `stage`；`check` 0 error、0 lint warning；关键帧与单体视觉一致（2s 完全一致，20/49s 最大 1 灰阶）；4K 完整渲染 3840×2160 / 30fps / AAC 48k / 58.433s，硬验收通过。
- A 封面实测：A 版 16:9/4:3 PNG SHA-256 与改造前完全一致；A/B 均通过 320px 缩略图检查。
- BGM 实测：9 个 duck 窗口，点击峰值最低 0.471，点击前静音窗最高 0.0055，无削波。
- 英文实测：Qwen 生成 4.96 秒英文样音；英文封面、`subtitles.en.srt`、`description.en.md`、`publish.en.json` 均生成。
- ASR 实测：faster-whisper 已跑通并输出非空转写；tiny 模型不足以通过中文关键实体校验，生产应使用更大模型。
- 语速实测：默认从 `1.68` 降到 `1.5`，同一段旁白 5.467s → 6.117s，整片时间轴 58.402s → 64.188s。
- 默认中文单体路径保持兼容；现有混音无 BGM 时走旧分支。

## CI

GitHub Actions 运行 Python 3.12 离线单测与脚手架编译；不访问新闻源、不下载模型、不调用 TTS、不上传视频。

## 第三方与版权

- 仓库内置 `gsap.min.js`，版权归 GreenSock/Webflow，遵循其 Standard License。
- `assets/logos/` 的厂商标识来自 Simple Icons（CC0）；商标归各厂商所有，仅用于资讯封面标注。
- Noto 字体、Qwen3-TTS 模型、HyperFrames 均不随仓库分发，需自行安装（各遵循其原始许可）。
- 生成视频里的新闻截图版权归原站点所有；公开发布前请自行确认使用授权，并保留来源标注。

## License

MIT
