# AI 早报 P2 增强设计规格

- 日期：2026-11-30
- 状态：已批准，进入实施
- 范围：语义去重与信源重叠、反馈台账与周复盘、BGM/SFX、双语交付、ASR 关键实体回读、HyperFrames 模板模块化、封面 A/B
- 基线：提交 `93d1468`，15 项离线测试通过，现有中文单体模板与 A 封面为默认路径

## 1. 目标

在不改变现有定位、视觉风格、中文默认成片和 B 站发布边界的前提下，为 AI 早报流水线增加四组可独立开关、独立验证、独立回滚的增强能力：

1. P2-1 采集智能化与反馈闭环。
2. P2-2 音频增强、双语交付与 ASR 回读。
3. P2-3 HyperFrames sub-composition 模块化。
4. P2-4 封面 A/B 实验。

每批必须包含实现、离线测试、真实工程验证、文档更新和回滚说明。全部批次完成后，同步本地技能包与公开仓库，运行 CI，并按用户既有约定提交和推送。

## 2. 非目标

- 不自动发布 B 站视频，不修改现有线上稿件。
- 不强制下载语义模型或 ASR 模型。
- 不自动改写新闻稿，不自动调整信源权重。
- 不删除现有点击音、来源截图、进度条或封面钩子结构。
- 不把旧文件名、旧字段或旧模板行为标记为废弃。
- 不在小样本下输出点击率、来源成功率等容易误导的比例结论。

## 3. 总体架构原则

### 3.1 默认路径不变

以下默认值必须保持：

- 语义去重：`off`。
- 反馈记录：不自动运行。
- 构建语言：`zh`。
- 模板模式：`monolith`。
- BGM 与额外 SFX：不启用。
- ASR：`off`。
- 封面设计：`A`。

未显式开启新功能时，现有命令、输出文件名、内容字段和渲染行为保持兼容。

### 3.2 可选依赖显式降级

- `auto` 模式缺少可选依赖时继续运行，但在报告中写入 `degraded` 和原因。
- `required` 模式缺少可选依赖、模型或必需数据时返回非零。
- 禁止把词法去重结果标记为语义模型结果，禁止把跳过的 ASR 标记为通过。

### 3.3 单一事实源

- 技能源目录：用户级 `skills/ai-news-briefing`。
- 发布镜像：公开仓库中的 `ai-news-briefing/` 子目录。
- 本地参考图 `references/assets/cover-reference-bilibili.png` 仅保留在技能源目录，不进入公开仓库。
- 真实回归工程：使用真实 `hf_news` 工程的隔离副本，保留内容、配音、证据与字体。

## 4. P2-1 采集智能化与反馈闭环

### 4.1 语义去重

在 `scaffold/scripts/collect_daily.py` 的现有 `dedupe()` 之后、`annotate_history()` 之前插入语义层，确保合并后的信源与可信度参与评分和跨日状态。

CLI 新增：

- `--semantic-dedupe off|report|merge`，默认 `off`。
- `--semantic-backend lexical|embeddings|auto`，默认 `auto`。
- `--semantic-threshold`，默认值由实现固定并写入文档。
- `--semantic-model`，可选；未提供时读取 `AI_BRIEFING_EMBEDDING_MODEL`。

处理规则：

1. `off` 不生成语义报告，不改变候选。
2. `report` 计算候选对与簇，只写报告，不改变候选。
3. `merge` 使用现有 `merge_into()` 合并候选，并保留 `dedupe` 元数据。
4. 词法后端使用字符 n-gram 相似度；embeddings 后端懒加载本地模型。
5. `auto` 优先使用显式配置的本地 embeddings；没有模型时使用词法后端并标记降级。
6. 候选配对必须满足兼容性门禁：厂家兼容、时间窗兼容、数字与型号实体不冲突。
7. 簇的 canonical 依次按官方来源、独立信源数、当前分数、时效选择。
8. 合并后重新计算 `source_count`、`independent_source_count`、`confidence` 和推荐结果。

新增字段：

- `independent_source_count`：按去重后的可注册域名计算。
- `source_count`：保留旧语义，避免破坏现有消费者。
- `dedupe`：记录 backend、threshold、cluster id、canonical、merged urls、reason。

输出：

- `out/daily/dedupe-<date>.json`
- `out/daily/dedupe-<date>.md`
- `out/daily/source-overlap-<date>.json`
- `out/daily/source-overlap-<date>.md`

信源重叠报告包含：来源对、共同候选数、各自独有候选数、重叠系数、典型共同事件。只报告绝对数量，不自动修改来源配置。

### 4.2 反馈台账

新增 `scaffold/scripts/record_feedback.py`：

- 追加写入 `out/daily/feedback-<date>.jsonl`。
- 字段：`timestamp`、`date`、`issue`、`bvid`、`story_id`、`candidate_url`、`action`、`reason`、`source`、`content_hash`。
- `action` 支持 `selected`、`rejected`、`corrected`、`published`、`cover_result`。
- 写入采用追加模式，失败返回非零，不覆盖历史。
- 构建新增 `--record-selection`；开启时按内容哈希记录实际入选 story，重复构建不重复写入相同记录。

新增 `scaffold/scripts/weekly_review.py`：

- 读取指定 ISO 周的候选、反馈和 `out/publish-<BV>.json`。
- 输出 `out/weekly-<ISO周>.json` 与 `out/weekly-<ISO周>.md`。
- 汇总入选厂家、分类、来源、拒绝原因、修正原因、发布状态和封面人工结果。
- `--min-sample` 默认 10；不足时只列绝对数量并标注样本不足。
- 不自动修改 `sources.yaml`，不自动改稿，不输出小样本比例排名。

### 4.3 P2-1 验收

- 相同事件不同标题可在 `merge` 模式合并。
- 不同厂家、不同数字、不同型号不得误合并。
- `report` 模式候选数量与顺序不变。
- `independent_source_count` 不受同域多 URL 污染。
- 重叠报告数量可与 fixture 手工核算。
- 反馈重复写入受内容哈希与 action 去重。
- 周报在小样本下不输出比例结论。
- 默认 `off` 路径的现有测试与输出保持通过。

## 5. P2-2 音频增强、双语交付与 ASR 回读

### 5.1 BGM 与 SFX

`content.json` 的 `meta.audio` 为可选字段：

- `bgm`：相对工程根目录的音频路径。
- `bgm_volume`：默认 `0.06`。
- `transition_sfx`：可选转场音效路径。
- `transition_sfx_volume`：默认 `0.25`。
- `duck_db`：默认 `12`。

`build.py` 新增覆盖参数：

- `--bgm`
- `--bgm-volume`
- `--transition-sfx`
- `--transition-sfx-volume`

混音规则：

1. 未配置 BGM/SFX 时走原分支，PCM 输出保持不变。
2. BGM 按成片时长循环或裁切，并做淡入淡出。
3. 每个点击音前后使用平滑 ducking 包络，确保点击前静音窗口和点击峰值门槛仍成立。
4. 额外 SFX 叠加在现有点击点，不改变 `voiceStart`、`at`、`total`。
5. 不做会改变时长的最终 `loudnorm`。
6. 全局缩放后重新计算点击音窗口指标，出现削波返回非零。

输出 `assets/audio/audio-report.json`，记录输入哈希、增益、峰值、RMS、duck 窗口、点击音指标和是否降级。

### 5.2 双语交付

保留现有中文字段不变，新增可选 `locales.en` 覆盖层：

- `meta`：标题、简介等元数据。
- `cover`：标题、钩子、副钩子。
- `screens`：以 screen id 为键，覆盖标题、副标题、卡片和旁白。

`build.py` 新增 `--locale zh|en`，默认 `zh`：

- 每次构建只朗读一种语言。
- 英文模式启动前合并覆盖层并执行完整内容校验。
- 缺失任一朗读屏幕的英文旁白时返回非零。
- 语言、实际朗读文本进入 TTS 缓存签名。
- Qwen provider 传入对应语言；火山 provider 使用显式语言配置，不支持时清晰失败。

`make_covers.py` 与 `export_delivery.py` 新增 `--locale`：

- 英文封面使用合并后的内容。
- 默认中文输出文件名不变。
- 英文输出 `subtitles.en.srt`、`description.en.md`、`publish.en.json`。
- 来源清单保持原 URL，不伪造翻译来源。

### 5.3 ASR 关键实体回读

新增 `scripts/verify_speech.py`：

- 输入：工程目录、实际 `vo_<id>.wav`、内容实体列表。
- 后端：lazy-load faster-whisper；模型路径来自参数或 `AI_BRIEFING_ASR_MODEL`。
- 模式：`off|auto|required`，默认 `off`。
- `auto` 缺依赖或模型时跳过并标记 `skipped`。
- `required` 缺依赖、模型或实体时返回非零。
- 实体来源：story 显式 `entities`，以及从厂家、型号、数字、单位、大写型号词保守提取。
- 规范化：大小写、空白、连字符、常见别名、数字读法。
- 输出 `out/asr-report.json`，包含逐条 transcript、expected、found、missing、confidence 和状态。
- ASR 不自动改稿，不把相似音误判为确定通过。

`build.py` 新增 `--asr-check off|auto|required`，在最终母带配音生成后执行。

### 5.4 P2-2 验收

- 无 BGM 时现有混音哈希与点击音指标不变。
- 有 BGM 时点击前静音窗口 `quiet_peak <= 0.05`，点击峰值 `hit_peak >= 0.10`。
- BGM 不改变成片时长，不产生削波。
- 英文模式缺失翻译清晰失败。
- 英文 TTS 缓存随语言和文本变化失效。
- 英文 SRT、简介和 publish 元数据可生成。
- ASR 使用注入 transcript 的离线测试覆盖规范化、缺失实体和 required 失败。
- 真实 ASR 只验证，不修改旁白。

## 6. P2-3 HyperFrames 模板模块化

### 6.1 生成模式

`build.py` 新增 `--composition-mode monolith|modular`，默认 `monolith`。

- `monolith`：继续生成现有单体 `index.html`。
- `modular`：生成根 `index.html` 与 `compositions/stage.html`。

模块化结构：

- 根合成保留 `main`、音频 clip 和 stage host。
- host 使用 `data-composition-src="compositions/stage.html"`。
- 子合成包含舞台 CSS、DOM、GSAP 时间轴和转场逻辑。
- 子文件使用 `<template>` 包装，并注册 `window.__timelines["stage"]`。
- 根与子合成 ID 不冲突。
- 字体和资源路径按 HyperFrames 项目根解析规则调整。

### 6.2 不变性验证

- `hyperframes compositions` 能列出 root 与 stage。
- `hyperframes check` 无 error。
- 关键帧覆盖：封面入场、每次转场前后、尾屏。
- 单体与模块化关键帧逐像素对比；允许 ≤1 灰阶的字体抗锯齿差异。
- 完整 render 后核对 3840×2160、30fps、时长、AAC 48k、点击音和封面。
- 不要求 MP4 容器字节相同，但解码帧必须一致。

### 6.3 P2-3 验收

- 默认单体路径字节级兼容。
- 模块化路径无重复 ID、无字体 404、无 GSAP 时序漂移。
- 转场、进度条、点击环和来源截图面板视觉一致。
- 旧工程未升级模板时仍可运行。
- `new_project.py --update` 可安全升级脚本与模板，不覆盖内容、证据和音频。

## 7. P2-4 封面 A/B 实验

### 7.1 设计方案

`cover.design` 支持 `A|B`，默认 `A`。

- A：现有左侧超大钩子 + 右侧 logo 墙。
- B：同品牌深色居中海报 + 底部 logo 栏。
- B 沿用相同字体、橙色强调、事实副钩子和厂商标识，不改变新闻事实。
- 两种设计都支持 16:9 与 4:3。

### 7.2 文件与兼容

- 候选文件：`cover_A_16x9.*`、`cover_B_16x9.*`、`cover_A_4x3.*`、`cover_B_4x3.*`。
- 旧文件 `cover_16x9.*`、`cover_4x3.*` 继续作为选中版别名。
- `--all-variants` 生成两种设计；否则只生成选中设计及别名。
- 显式选择 B 但生成失败时返回非零，不静默回退 A。
- manifest 保留旧字段，新增 `design`、`selected`、`variants`、尺寸与 SHA-256。
- 新增 `out/covers/cover-experiment.json`，记录实验状态、人工选择和后续指标字段。

### 7.3 指标闭环

`record_feedback.py` 的 `cover_result` 可记录：

- BV、封面设计、统计周期、曝光、点击、点击率原值。
- 周报只比较达到 `--min-sample` 的绝对数量；不足时明确标注样本不足。
- 不自动把高点击封面设为默认，需人工确认。

### 7.4 P2-4 验收

- A 默认路径与旧文件哈希兼容。
- A/B 两种设计均通过尺寸、JPG 小于 5MB、字体加载和文字溢出检查。
- 320px 缩略图下钩子可读，logo 不遮挡标题。
- manifest 中哈希与实际文件一致。
- 交付导出继续读取旧别名文件。
- 封面实验结果可进入周复盘。

## 8. 文档与发布

更新以下文档：

- `SKILL.md`
- `README.md`
- `references/pipeline.md`
- `references/content-schema.md`
- `references/cover-design.md`
- `references/sources.md`
- `references/troubleshooting.md`
- `references/bilibili.md`

更新 `scripts/new_project.py` 的模板复制与下一步提示，确保新工程包含 P2 脚本和配置。

CI 保持离线，不下载模型、不访问新闻源、不调用 TTS、不上传视频。新增测试使用 fixture、假 provider 和注入 transcript。

全部验收通过后：

1. 同步技能源目录与发布镜像。
2. 运行完整离线测试和真实工程回归。
3. 检查公开仓库不包含 cookie、私人参考图或模型文件。
4. 按 Conventional Commits 提交并推送 `origin main`。

## 9. 回滚策略

- 每批功能默认关闭，可通过 CLI 或配置恢复旧路径。
- 模板保留 `monolith` 模式。
- 封面保留旧文件名与 A 默认值。
- 音频未配置时走原混音分支。
- 语义去重 `report` 模式可用于先观察再启用 `merge`。
- ASR 与 embeddings 不写回内容，不破坏原始数据。
- 发布前保留真实工程现有 `index.html`、混音、封面和成片基线哈希；异常时用旧脚本或旧模板重新生成，不删除用户产物。

## 10. 总体验收清单

- P2-1 语义去重、独立信源数、重叠报告、反馈台账、周复盘全部实现并测试。
- P2-2 BGM/SFX、ducking、音频报告、英文覆盖层、英文交付物、ASR 回读全部实现并测试。
- P2-3 单体/模块化双模式、子合成、视觉不变性、完整渲染验收全部实现并测试。
- P2-4 A/B 封面、别名兼容、manifest、实验记录、缩略图验收全部实现并测试。
- 默认中文路径回归通过，现有 15 项测试保持通过并新增 P2 测试。
- 真实 `hf_news` 工程完成浏览器与音频验证。
- 文档、CI、发布仓库同步完成。
- 未执行 B 站上传，未泄露凭证或私人参考图。
