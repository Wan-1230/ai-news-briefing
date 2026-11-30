# ai-news-briefing

把每日 AI 资讯做成一支带**原文截图**的 4K 新闻视频。这是一个可在 Qoder / Claude Code 等支持 SKILL.md 的智能体里运行的技能包。

![预览](docs/preview-cover.jpg)

## 它做什么

1. **采集与健康检查**：合并 ai-news-radar、AI HOT、follow-builders 与官方 RSS；信源配置化，输出健康报告和跨日 `new/continuing` 状态。
2. **选稿与抓证据**：截图记录 HTTP 状态、SHA-256、质量和人工审核；官方页不可截时用媒体来源并标注。
3. **写稿与校验**：生成 `content.json`；构建前检查字段、索引数量、截图存在性、哈希和审核状态。
4. **配音与合成**：本地 Qwen3-TTS 或火山 TTS；缓存按文案/音色/速度/模型签名失效。
5. **渲染**：HyperFrames 渲染 4K MP4，**不设 30 秒上限**；同时生成 16:9 与 4:3 钩子封面。
6. **硬验收**：规格、时长、封面、点击音任一失败即非零。
7. **发布物料**：SRT、简介、来源、封面、`publish.json` 和 SHA-256 清单。
8. **B 站投稿**：dry-run → intent/hash → 上传 → 合集 → 状态读回，避免重复投稿和假成功。

## 仓库结构

```text
.
├── ai-news-briefing/          # 技能包（复制到 skills 目录即可用）
│   ├── SKILL.md
│   ├── scripts/               # new_project.py / verify_render.py
│   ├── tests/                 # 离线单测
│   ├── references/            # 流程、content schema、封面设计、故障排查、信息源、B 站投稿
│   └── scaffold/              # build.py、template.tpl、config、采集/截图/校验/TTS/封面/发布脚本
├── docs/preview-cover.jpg
├── LICENSE
└── README.md
```

## 封面

构建结束会自动读 `content.json`，生成两张横版封面（不是截视频帧）：

- `out/covers/cover_16x9.png|jpg`：1920×1080，适合 B 站等横版平台
- `out/covers/cover_4x3.png|jpg`：1440×1080，适合公众号/其他位置
- 版式参照 B 站缩略图：深色底、超大 `cover.hook_lines`（1–3 行、每行 2–6 字）、右侧/底部厂商 logo 墙、一行 `cover.subhook` 事实
- 封面不放 8 条索引小字；缩略图尺寸下先读大字
- JPG 单张 < 5MB，满足 B 站封面要求
- 版式、钩子公式、尺寸与自检见 [`references/cover-design.md`](ai-news-briefing/references/cover-design.md)

## 安装

Qoder（用户级）：

```bash
git clone https://github.com/Wan-1230/ai-news-briefing.git
cp -r ai-news-briefing/ai-news-briefing ~/.qoder-cn/skills/
```

项目级：把 `ai-news-briefing/` 复制到项目的 `.qoder/skills/`。

安装后在对话里说“生成今天的 AI 早报视频”，或调用 `/ai-news-briefing`。

## 依赖

- Python 3.12：`numpy`、`soundfile`、`playwright`（含 Chromium）、`pyyaml`、`pillow`
- Node 18+：`npx --yes hyperframes@0.8.197`
- FFmpeg / ffprobe：加入 PATH，或设置 `FFMPEG_BIN` / `FFPROBE_BIN`
- 字体：`NotoSansSC-VF.ttf`、`NotoSerifSC-VF.ttf`（Noto Sans/Serif SC 可变字体，仓库不打包）
- 语音（二选一）：
  - 本地 Qwen3-TTS：`AI_BRIEFING_TTS_MODEL` 指向模型目录
  - 火山 TTS：`VOLC_TTS_APPID` / `VOLC_TTS_TOKEN` / `VOLC_TTS_VOICE_TYPE`

## 快速开始

```bash
python ai-news-briefing/scripts/new_project.py --dir ./ai_brief --fonts-dir ./fonts
cd ai_brief
python scripts/collect_daily.py --top 20 --recommend 8 \
  --strict-sources --min-candidates 100 --min-official 2
# 写 assets/evidence/evidence_plan.json（字段见 references/pipeline.md）
python scripts/capture_evidence.py --plan assets/evidence/evidence_plan.json
python scripts/capture_evidence.py --approve <id1,id2>
# 写 content.json（schema 见 references/content-schema.md）
python build.py --speed 1.68 --strict-evidence
export PATH="<ffmpeg-dir>:$PATH"
npx --yes hyperframes@0.8.197 check
npx --yes hyperframes@0.8.197 render --quality high --output out/ai_brief_4k.mp4
python ai-news-briefing/scripts/verify_render.py out/ai_brief_4k.mp4
python scripts/export_delivery.py --project . --season-id <合集ID> --section-id <小节ID>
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

- 脚手架工程 `hyperframes check`：**Check passed**，Lint 0 error、Layout 0 error、Motion 0 error。
- 实测成片：3840×2160 / 30fps / H.264 + AAC 48k / 58.434s，9 个切换点点击音峰值 ≈ 0.475，静音段 0.003。
- 采集实测：单日 200+ 条候选，去重后 227 条，官方/多源/单源三档可信度标注。
- 封面实测：16:9 1920×1080、4:3 1440×1080，JPG 单张约 0.2MB。
- B 站实测：biliup 1.3.4 上传 4K 成片成功，并加入“AI早报”合集“正片”小节（2026-10-28）。
- 离线单测：15 项全部通过，覆盖内容校验、证据哈希/审核、信源配置、跨日状态、SRT、BV 解析和 logo 注册一致性。
- 跨日状态实测：首次 193 条 `new`，第二次 193 条 `continuing`。
- 发布物料实测：封面、SRT、简介、来源、`publish.json`、SHA-256 清单均已生成。
- 成片硬验收：规格、时长、9 个点击音、两张封面全部通过。

## CI

GitHub Actions 运行 Python 3.12 离线单测与脚手架编译；不访问新闻源、不调用 TTS、不上传视频。

## 第三方与版权

- 仓库内置 `gsap.min.js`，版权归 GreenSock/Webflow，遵循其 Standard License。
- `assets/logos/` 的厂商标识来自 Simple Icons（CC0）；商标归各厂商所有，仅用于资讯封面标注。
- Noto 字体、Qwen3-TTS 模型、HyperFrames 均不随仓库分发，需自行安装（各遵循其原始许可）。
- 生成视频里的新闻截图版权归原站点所有；公开发布前请自行确认使用授权，并保留来源标注。

## License

MIT