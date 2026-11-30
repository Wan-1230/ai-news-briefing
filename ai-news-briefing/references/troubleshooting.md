# 常见故障

## 网络与抓取

| 现象 | 处理 |
|---|---|
| `urllib` 拉 900KB+ 的 GitHub raw 超时（40s+） | 用 `curl` 子进程抓取；本 skill 的 `collect_daily.py` 已改用 curl |
| `requests` 读 GitHub raw 超时，但浏览器能开 | 同上，curl 比 requests/urllib 稳定 |
| TechCrunch RSS 报 `CRYPT_E_REVOCATION_OFFLINE` | curl 加 `--ssl-no-revoke` |
| X / OpenAI 官网 / GitHub HTML / Product Hunt 打不开 | 换 IT之家、界面新闻、36氪、ITBear 等可访问媒体报道；来源标签改 `媒体报道` |
| HuggingFace 直连超时 | 用 AI HOT / ai-news-radar 里已有的模型发布条目，或厂商官方博客 |
| raw.githubusercontent 偶发 reset | curl 加 `--retry 3 --retry-delay 1`；失败回退本地 clone |

## Playwright 截图

| 现象 | 处理 |
|---|---|
| `Executable doesn't exist at ...chromium_headless_shell-1248` | 本机缓存版本和 Python 包不一致：`AI_BRIEFING_CHROMIUM` 指向已有 `chromium-<rev>/chrome-win64/chrome.exe` |
| 截图只有导航和空白 | 页面标题被滚动动画隐藏或留白过大：调整 `position`（`center 80%–100%`），或把截图裁到正文区域（PIL crop） |
| 登录弹窗遮住正文 | 截图脚本已注入 CSS 隐藏 cookie/login 弹层；不够时在计划里换来源 |
| 正文太长截不全 | 用 `fit: "contain"` 完整显示，或裁到标题+首段 |

## 配音

| 现象 | 处理 |
|---|---|
| CPU 生成 10 条要 10 分钟以上 | `tts_provider.synthesize_qwen` 会优先 `device_map="cuda"`；确认 `torch.cuda.is_available()` |
| 显存不足 | 关掉其它占显存进程；0.6B float32 约 4.3GB |
| 出现 `SoX could not be found` | Qwen TTS 的提示，不影响输出 |
| 想用云晓辰-知性 | 只有火山 TTS 路径：`VOLC_TTS_APPID` / `VOLC_TTS_TOKEN` / `VOLC_TTS_VOICE_TYPE`；voice_type 必须从控制台取，不能猜 |
| 改文案后配音没变 | `build.py` 默认复用已有 `raw_*.wav`；加 `--force-tts` 或删掉对应 raw 文件 |

## 音频增强、英文与 ASR

| 现象 | 处理 |
|---|---|
| `meta.audio.bgm` 不存在或是绝对路径 | 改为工程内相对路径；CLI 覆盖可用绝对路径，但文件必须存在且为 48 kHz |
| 增强混音报削波 | 检查 `audio-report.json` 的 `source_peak/peak/clipped_samples`；降低 BGM/SFX 音量，不要用最终 `loudnorm` 掩盖 |
| 增强混音报点击门槛失败 | 查看 `click_metrics`；提高 `duck_db` 或降低 BGM 音量，确保 `quiet_peak <= 0.05`、`hit_peak >= 0.10` |
| 英文构建提示缺少 `narration` | 在 `locales.en.screens.<id>.narration` 为每个朗读屏补英文旁白；不会回退中文朗读 |
| 英文缓存仍是中文 | 使用带语言和实际文案的新签名；英文模式会拒绝无签名旧缓存，必要时加 `--force-tts` |
| 火山英文 TTS 失败 | 设置 `VOLC_TTS_LANGUAGE=en`，并确认控制台音色支持英文；脚本不会静默猜语言 |
| ASR `auto` 显示 `skipped` | 可选依赖 `faster-whisper` 或本地模型缺失；安装依赖并设置 `AI_BRIEFING_ASR_MODEL` 后重跑 |
| ASR `required` 返回非零 | 缺依赖、本地模型、实际 `vo_<id>.wav` 或关键实体都视为失败；不会自动改稿 |
| ASR 模型名触发下载 | 只接受本地模型目录；不要传联网模型名，测试和 CI 不下载模型 |
| ASR 报实体缺失 | 查看 `out/asr-report.json` 的 `transcript/expected/found/missing`；人工修正旁白或显式 `entities` 后重新构建 |

真实验证命令：

```bash
python -m pip install faster-whisper
python scripts/verify_speech.py --project . --engine required \
  --model /path/to/local/faster-whisper-model
```

## 封面

| 现象 | 处理 |
|---|---|
| 构建日志出现 `[covers] skipped` | Playwright 或 Chromium 不可用；设置 `AI_BRIEFING_CHROMIUM`，或单独跑 `python scripts/make_covers.py` |
| 封面中文变方框 | `assets/fonts/` 缺 Noto Sans SC / Noto Serif SC；用 `new_project.py --fonts-dir` 复制 |
| 标题溢出/压住索引 | 缩短 `cover.title`，或调 `make_covers.py` 的 `.title` 字号和 `max-width` |
| B 站上传封面失败 | 用 16:9 的 JPG（1920×1080），不要用 4:3；单张 < 5MB，格式 JPG/PNG |
| 4:3 版面太空 | 已默认列出全部 8 条索引；条目少时可调 `.portrait .layout` 的 `gap` 或增大字号 |

## 构建与渲染

| 现象 | 处理 |
|---|---|
| `render` 报 FFmpeg not found | `export PATH="<ffmpeg-dir>:$PATH"`，或设 `FFMPEG_BIN` / `FFPROBE_BIN` |
| 混音比画布短 0.1s | 不要用最终 `loudnorm`；`build_mix` 用定长 PCM + 峰值归一 |
| 切换时旧内容压住新背景 | 每个 `.screen` 必须有 `z-index:1`，否则旧内容 z-index 2 会盖住新背景 |
| 底栏窄段序号溢出 | 尾屏段窄：`vseg-outro` 隐藏 `v-idx` 并缩小间距 |
| 检查报 `text_box_overflow` | 加宽容器或缩短文案，不要用 `data-layout-ignore` 掩盖 |
| `check` 报 `text_below_floor` / `line_unread` | 建议项：能缩短卡片文案就改；标签类小字不阻塞 |
| 抽帧在某时刻是空白 | 内容从切换点 `+0.5s` 才入场；换到切换点 `+0.6s` 之后抽帧 |

## 信源健康与跨日状态

| 现象 | 处理 |
|---|---|
| `source-health` 出现 `failed/degraded/empty` | 检查 `config/sources.yaml` 与网络；生产命令加 `--strict-sources`，不要把空结果当成功 |
| 远端失败后仍用旧数据 | 本地回退数据超过 26h 会被拒绝；需要离线复盘时显式加 `--offline` |
| 候选池太小 | 降低噪声或增加信源；生产门槛用 `--min-candidates 100 --min-official 2` |
| 每天重复同一条 | 确认 `state/seen.json` 已写入；用 `--new-only` 只看新候选，`--lookback-days` 调整窗口 |
| 状态文件损坏 | 脚本回退空状态并重新建立；不要把损坏文件当历史 |

## 内容校验与证据审核

| 现象 | 处理 |
|---|---|
| `cover.index` 条数不符 | 索引条数必须等于 story 条数 |
| `manifest 缺少截图` | 手动裁切图也要登记到 manifest；重跑 capture 可生成标准记录 |
| `sha256 不一致` | 截图被改动，重跑 capture 或更新 manifest；不要绕过 |
| 严格模式报 `approved=true` | 人工看图后运行 `capture_evidence.py --approve <id1,id2>` |
| 截图 `quality=login_wall/blank/thin` | 换来源或调整抓取位置；严格模式不会放行 |
| 截图计划不存在 | 写 `assets/evidence/evidence_plan.json`；只有演示时才用 `--allow-builtin` |

## 发布与对账

| 现象 | 处理 |
|---|---|
| 上传结束没有 BV | 查看 `out/publish-intent-*.json`；不要直接重传，先用 `biliup list` 对账 |
| intent 已有 BV | 默认跳过上传，继续 season add 和状态读回；`--force` 才强制重传 |
| 稿件已上传但合集失败 | 退出码 2；按日志里的 BV 手动 `season add` |
| 公开 API 状态非 0 | 退出码 3；可能审核中、私有或已删除，不能宣布发布成功 |
| 合集读回未找到 | 退出码 4；检查 season/section ID，必要时手动补入 |
| `--no-verify` | 只跳过读回，不再因 archive_state=None 误报失败 |

## 验收口径

- `check`：0 error 才继续。
- `snapshot`：至少看封面、两条故事、一条尾屏；来源截图要能读。
- `verify_render.py`：确认 3840×2160 / 30fps / AAC 48k；点击音 `peak ≥ 0.10`。

## 模块化模板

- `--composition-mode modular` 会生成根 `index.html` 与 `compositions/stage.html`；默认仍是单体。
- `compositions` 应同时列出 `main` 与 `stage`。若只见 `main`，检查 host 的 `data-composition-src` 是否从项目根解析。
- stage 必须包在 `<template>` 中，并注册 `window.__timelines["stage"]`；根合成只保留音频和空 `main` 时间轴。
- 子合成字体路径应为 `../assets/fonts/...`；证据截图使用生成时的绝对 `file:///` URI，不受影响。
- 关键帧必须与单体逐像素一致；不一致先查 stage CSS 是否被父级覆盖、字体是否 404、GSAP 是否仍注册到 `main`。

## ASR 回读

- `verify_speech.py` 默认 `off`；`auto` 缺 faster-whisper 或本地模型时标记 `skipped`，`required` 直接失败。
- 音频先由 soundfile 解码并重采样到 16k，再交给 faster-whisper，避免 PyAV 版本不兼容导致空转写。
- tiny 模型能跑通流程，但中文专有名词和数字识别不足；生产验收用 small/medium 等更大模型。
- ASR 只写 `out/asr-report.json`，不自动改 `content.json`；缺失实体应回到人工核对。
