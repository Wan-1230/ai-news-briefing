# content.json 字段

```json
{
  "meta": {
    "brand": "AI 早报",
    "date": "2026-10-26",
    "issue": "10.26",
    "voice_target": "云晓辰-知性",
    "voice_provider": "qwen-local",
    "voice_speaker": "Serena",
    "voice_note": "音色替换说明",
    "audio": {
      "bgm": "assets/audio/bgm.wav",
      "bgm_volume": 0.06,
      "transition_sfx": "assets/audio/transition.wav",
      "transition_sfx_volume": 0.25,
      "duck_db": 12
    }
  },
  "nav": [
    { "name": "要闻", "w": 24 },
    { "name": "模型发布", "w": 18 },
    { "name": "产品应用", "w": 20 },
    { "name": "开发生态", "w": 14 },
    { "name": "前沿与传闻", "w": 12 }
  ],
  "screens": []
}
```

## meta

| 字段 | 说明 |
|---|---|
| `date` / `issue` | 用于导航日期和封面角标；日期取系统时间，不猜 |
| `publish_title` | 可选，B 站投稿标题；不填时用 `cover.title` + `AI 早报 <issue>` |
| `voice_provider` | `qwen-local` 或 `volcengine`；`build.py --provider` 可覆盖 |
| `voice_speaker` | Qwen 音色名，默认 `Serena` |
| `voice_note` | 音色缺口说明，会写进工程备注 |

## meta.audio（可选）

不配置 `bgm` 和 `transition_sfx` 时保持原混音分支，PCM 字节不变。路径必须相对工程目录且不能越界；音量必须是 0–1 的有限数值，`duck_db` 范围 0–60。

| 字段 | 默认值 | 说明 |
|---|---|---|
| `bgm` | 无 | 按成片时长循环或裁切的背景音乐 |
| `bgm_volume` | `0.06` | BGM 基础音量 |
| `transition_sfx` | 无 | 叠加在每个现有点击点的转场音效 |
| `transition_sfx_volume` | `0.25` | 转场音效音量 |
| `duck_db` | `12` | 点击窗口内 BGM 平滑衰减量 |

`build.py --bgm/--bgm-volume/--transition-sfx/--transition-sfx-volume` 可覆盖配置。增强混音定长输出，不做最终 `loudnorm`；全局缩放后重新检查削波和点击门槛，并写 `assets/audio/audio-report.json`。

## locales.en（可选覆盖层）

中文原字段保持不变；英文覆盖层只覆盖需要翻译的文本。完整示例见 `scaffold/content.example.json`。

```json
{
  "locales": {
    "en": {
      "meta": { "publish_title": "English title", "publish_description": "English description." },
      "cover": { "title": "English cover", "hook_lines": ["AI News"], "subhook": "English subhook" },
      "screens": {
        "cover": { "narration": "English opening." },
        "story_id": {
          "title": "English story",
          "subtitle": "English subtitle",
          "cards": [{ "icon": "spark", "title": "Card", "body": "English body." }],
          "narration": "English narration."
        }
      }
    }
  }
}
```

- `screens` 以屏幕 id 为键；存在 `locales.en` 时，每个朗读屏都必须提供非空英文 `narration`，否则校验失败。
- `cover` 可覆盖 `title/headline/hook_lines/subhook/subtitle/caption/kicker/meta/issueStamp/index`。
- 屏幕可覆盖 `title/subtitle/cards/narration/caption/kicker/source/vendor`；`cards` 替换整组卡片。
- `meta.publish_title/publish_description/publish_tags` 用于英文发布元数据；来源 URL 不翻译、不伪造。
- `build.py --locale en` 只构建英文；Qwen 接收 `English`，火山需显式设置 `VOLC_TTS_LANGUAGE=en` 且音色支持英文。

## nav

只放实际用到的类型。`w` 是相对权重，决定顶部导航和底部类型条的宽度；相邻同类型的故事会自动合并成一个类型段。

## screens

数组顺序即上片顺序：`cover` → `story*` → `outro`。

### cover

| 字段 | 说明 |
|---|---|
| `id` | 必须是 `cover` |
| `kicker` | 左上角小字 |
| `title` / `subtitle` | 视频封面屏主标题、副标题 |
| `headline` | 长钩子/备选文案；没有 `hook_lines` 时作为封面大标题。必须基于事实，不能编造数字 |
| `hook_lines` | 封面图主视觉：1–3 行超大钩子，每行 2–6 字，如 `["AI 资本","战开打"]` |
| `hook_accent` | 强调行下标（0 开始），默认最后一行用橙色块 |
| `subhook` | 封面副钩子：一行事实，如 `Anthropic 冲 IPO · Meta 融资 950 亿` |
| `logos` | 封面 logo 墙，如 `["anthropic","meta","openai","kimi","minimax","kuaishou"]`；可用 `openai/anthropic/meta/kimi/minimax/kuaishou/vllm/deepseek/google/mistral/tencent/reddit/apple/linux/oracle/nvidia/baidu/bytedance` |
| `design` | 可选，`A`（左右分栏，默认）或 `B`（居中海报 + 底部 logo 栏） |
| `caption` | 底部字幕条 |
| `narration` | 开场旁白，通常 30–50 字 |
| `issueStamp` | 背景大号日期，如 `10.26` |
| `meta` | 封面信息行，如 `["2026-10-26", "公开信息整理", "8 条要闻"]` |
| `index` | 视频封面屏的今日索引；封面图不再显示索引 |

封面版式和尺寸见 `references/cover-design.md`。

### story

| 字段 | 说明 |
|---|---|
| `id` | 与截图文件名一致，如 `kimi_k31` |
| `nav` / `category` / `categoryColor` | 类型、类型名、类型色 |
| `vendor` / `vendorColor` | 厂家名、厂家色（底部厂家条和右侧竖排字用） |
| `kicker` | 如 `模型发布 · 03` |
| `title` / `subtitle` | 屏幕主标题、副标题 |
| `source` | `来源 · 域名 · 原文 <日期>` |
| `caption` | 底部字幕条 |
| `narration` | 旁白，1–2 句 |
| `cards` | 1–2 张卡片：`{ "icon": "...", "title": "...", "body": "..." }` |
| `single` | `true` 时只有一张卡片，单卡占满左侧 |
| `evidence` | 来源截图配置，见下 |
| `entities` | 可选 ASR 关键实体数组；支持字符串或 `{ "text": "...", "aliases": ["..."] }` |

可用图标：`calendar` `refresh` `clock` `workflow` `cube` `layout` `monitor` `spark` `moon` `users`。

### evidence

```json
{
  "image": "assets/evidence/kimi_k31.png",
  "label": "官方博客",
  "source": "kimi.com",
  "captured": "截取 2026-10-27",
  "position": "center 85%",
  "fit": "cover",
  "alt": "Kimi K3.1 Pro 官方博客截图"
}
```

- `label`：`官方公告` / `官方博客` / `官方研究` / `媒体报道` / `技术博客`。
- `position`：CSS `object-position`；正文在页面下半部时用 `center 80%–100%`。
- `fit`：`cover` 铺满；正文很宽用 `contain` 完整显示。
- 没有 `evidence` 的故事屏会退回旧版布局（左侧卡片占满宽度）。

### outro

| 字段 | 说明 |
|---|---|
| `id` | 必须是 `outro` |
| `kicker` / `title` / `subtitle` / `caption` / `narration` | 同封面 |
| `issueStamp` | 背景日期 |
| `recap` | 收尾厂家胶囊：`[{ "name": "Kimi", "color": "#2B2B2B" }]`，建议去重 |

## 时间轴规则（由 build.py 自动生成）

- `LEAD_IN=0.85`、`VOICE_GAP=0.24`、`TRANSITION_WINDOW=0.56`、`TAIL_HOLD=2.00`。
- 每条旁白生成 `vo_<id>.wav` 后，按真实时长排切换点；点击音在切换点 `+0.02s`。
- 屏幕入场动画从切换点 `+0.5s` 开始；最后一个屏幕的内容在 `+0.5s` 后才可见，抽帧要避开刚切入的瞬间。