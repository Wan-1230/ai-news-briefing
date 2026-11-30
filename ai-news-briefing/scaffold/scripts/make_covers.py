#!/usr/bin/env python3
"""根据 content.json 生成 16:9 与 4:3 的 B 站风格封面。"""

from __future__ import annotations

import hashlib
import html
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

try:
    from .validate_content import load_localized_content
except ImportError:
    from validate_content import load_localized_content

VARIANTS = (
    ("16x9", 1920, 1080, 1920, 1080),
    ("4x3", 1440, 1080, 1440, 1080),
)
DESIGNS = ("A", "B")

LOGO_MAP = {
    "openai": ("openai.svg", "OpenAI"),
    "anthropic": ("anthropic.svg", "Anthropic"),
    "meta": ("meta.svg", "Meta"),
    "kimi": ("kimi.svg", "Kimi"),
    "minimax": ("minimax.svg", "MiniMax"),
    "kuaishou": ("kuaishou.svg", "快手·可灵"),
    "vllm": ("vllm.svg", "vLLM"),
    "deepseek": ("deepseek.svg", "DeepSeek"),
    "google": ("google.svg", "Google"),
    "mistral": ("mistralai.svg", "Mistral"),
    "tencent": ("tencentqq.svg", "腾讯混元"),
    "reddit": ("reddit.svg", "Reddit"),
    "apple": ("apple.svg", "Apple"),
    "linux": ("linux.svg", "Linux"),
    "oracle": ("oracle.svg", "Oracle"),
    "nvidia": ("nvidia.svg", "NVIDIA"),
    "baidu": ("baidu.svg", "百度"),
    "bytedance": ("bytedance.svg", "字节跳动"),
}

VENDOR_KEY = {
    "OpenAI": "openai",
    "Anthropic": "anthropic",
    "Meta": "meta",
    "Kimi": "kimi",
    "MiniMax": "minimax",
    "快手": "kuaishou",
    "Kuaishou": "kuaishou",
    "vLLM": "vllm",
    "DeepSeek": "deepseek",
    "Google": "google",
    "Alphabet": "google",
    "Mistral": "mistral",
    "Tencent": "tencent",
    "腾讯混元": "tencent",
    "Reddit": "reddit",
    "Apple": "apple",
    "Linux": "linux",
    "Oracle": "oracle",
    "NVIDIA": "nvidia",
    "Baidu": "baidu",
    "百度": "baidu",
    "字节跳动": "bytedance",
    "ByteDance": "bytedance",
}


def find_chromium() -> Path | None:
    env = os.environ.get("AI_BRIEFING_CHROMIUM")
    if env and Path(env).exists():
        return Path(env)
    for root in (
        Path.home() / "AppData" / "Local" / "ms-playwright",
        Path.home() / ".cache" / "ms-playwright",
        Path("/ms-playwright"),
    ):
        if not root.exists():
            continue
        for pattern in (
            "chromium-*/chrome-win64/chrome.exe",
            "chromium-*/chrome-linux/chrome",
            "chromium-*/chrome-mac/Chromium.app/Contents/MacOS/Chromium",
        ):
            matches = sorted(root.glob(pattern), reverse=True)
            if matches:
                return matches[0]
    return None


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def logo_keys(cover: dict, stories: list[dict]) -> list[str]:
    explicit = cover.get("logos")
    if explicit:
        return [key for key in explicit if key in LOGO_MAP][:8]
    keys = []
    for story in stories:
        key = VENDOR_KEY.get(story.get("vendor"))
        if key and key not in keys:
            keys.append(key)
    return keys[:6] or ["openai", "anthropic", "meta", "kimi", "minimax", "kuaishou"]


def logo_cell(key: str, project: Path) -> str:
    filename, name = LOGO_MAP.get(key, (None, key))
    src = project / "assets" / "logos" / filename if filename else None
    if src and src.exists():
        visual = f'<img src="{src.resolve().as_uri()}" alt="{esc(name)}" />'
    else:
        visual = f'<span class="logo-word">{esc(name)}</span>'
    return f'<div class="logo"><div class="logo-img">{visual}</div><span>{esc(name)}</span></div>'


def font_size(lines: list[str], base: int) -> int:
    longest = max((len(line) for line in lines), default=1)
    if longest > 9:
        return int(base * 0.62)
    if longest > 7:
        return int(base * 0.74)
    if longest > 5:
        return int(base * 0.86)
    return base


def build_html(content: dict, variant: str, project: Path, locale: str = "zh", design: str = "A") -> str:
    design = str(design or "A").upper()
    if design not in DESIGNS:
        raise ValueError(f"封面设计只能是 {'/'.join(DESIGNS)}")
    cover = content["screens"][0]
    stories = [s for s in content["screens"] if s.get("type") == "story"]
    meta = content.get("meta", {})
    date = meta.get("date", "")
    issue = meta.get("issue", cover.get("issueStamp", ""))
    headline = cover.get("headline") or cover.get("title", "")
    hook_lines = cover.get("hook_lines") or [headline]
    accent_index = cover.get("hook_accent", len(hook_lines) - 1)
    subhook = cover.get("subhook") or cover.get("subtitle", "")
    meta_line = cover.get("subtitle", "")
    brand = "AI 早报" if locale == "zh" else "AI Briefing"
    public_label = "公开信息整理" if locale == "zh" else "Public information roundup"
    keys = logo_keys(cover, stories)
    logos = "".join(logo_cell(key, project) for key in keys)
    hook_size = font_size(hook_lines, 250 if variant == "16x9" else 192)
    if design == "B":
        hook_size = font_size(hook_lines, 236 if variant == "16x9" else 184)
    hook_html = []
    for index, line in enumerate(hook_lines):
        cls = "line accent" if index == accent_index else "line"
        hook_html.append(f'<span class="{cls}">{esc(line)}</span>')
    font_sans = (project / "assets" / "fonts" / "NotoSansSC-VF.ttf").resolve().as_uri()
    font_serif = (project / "assets" / "fonts" / "NotoSerifSC-VF.ttf").resolve().as_uri()
    classes = ["cover", "portrait" if variant == "4x3" else "landscape"]
    if design == "B":
        classes.append("design-b")
    return f'''<!doctype html>
<html lang="{'zh-CN' if locale == 'zh' else 'en'}">
<head>
<meta charset="utf-8">
<style>
@font-face {{ font-family: "HF Sans"; src: url("{font_sans}") format("truetype"); font-weight: 100 900; font-display: block; }}
@font-face {{ font-family: "HF Serif"; src: url("{font_serif}") format("truetype"); font-weight: 100 900; font-display: block; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #141210; color: #F7F1E4; font-family: "HF Sans", sans-serif; }}
.cover {{ position: relative; width: 100vw; height: 100vh; overflow: hidden;
  background:
    radial-gradient(circle at 10% 8%, rgba(232,93,42,.24), transparent 34%),
    radial-gradient(circle at 92% 88%, rgba(247,241,228,.06), transparent 40%),
    #141210; }}
.cover::after {{ content: ""; position: absolute; inset: 0; pointer-events: none; opacity: .16;
  background-image: radial-gradient(rgba(247,241,228,.16) .6px, transparent .6px);
  background-size: 5px 5px; }}
.topbar {{ position: absolute; top: 50px; left: 100px; right: 100px; display: flex;
  justify-content: space-between; align-items: center; z-index: 2; }}
.brand {{ display: flex; align-items: center; gap: 12px; font-weight: 800; font-size: 28px; letter-spacing: .08em; }}
.brand i {{ width: 12px; height: 12px; border-radius: 50%; background: #E85D2A; display: inline-block; }}
.date {{ font-size: 18px; letter-spacing: .08em; color: #A99B8C; }}
.layout {{ position: absolute; left: 100px; right: 100px; top: 120px; bottom: 72px; display: grid;
  grid-template-columns: 1.58fr .82fr; gap: 24px; z-index: 2; }}
.copy {{ min-width: 0; display: flex; flex-direction: column; justify-content: center; }}
.hook {{ font-family: "HF Serif", serif; font-weight: 900; font-size: {hook_size}px;
  line-height: .92; letter-spacing: -.055em; max-width: 1200px; }}
.hook .line {{ display: block; white-space: nowrap; }}
.hook .accent {{ display: inline-block; margin-top: 18px; padding: 0 14px 4px;
  background: #E85D2A; color: #141210; }}
.subhook {{ margin: 30px 0 0; font-size: 48px; line-height: 1.28; letter-spacing: -.02em; color: #F7F1E4; max-width: 1180px; }}
.meta {{ margin: 14px 0 0; font-size: 24px; letter-spacing: .05em; color: #B8A999; }}
.logos {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 30px 12px;
  align-content: center; justify-items: center; }}
.logo {{ text-align: center; min-width: 0; }}
.logo-img {{ width: 128px; height: 128px; display: grid; place-items: center; margin: 0 auto 10px; }}
.logo-img img {{ width: 116px; height: 116px; object-fit: contain; filter: brightness(0) invert(1); }}
.logo-img .logo-word {{ font-size: 26px; font-weight: 800; color: #F7F1E4; white-space: nowrap; }}
.logo span {{ display: block; font-size: 19px; color: #D3C5B4; letter-spacing: .02em; white-space: nowrap; }}
.issue {{ position: absolute; right: 30px; bottom: 40px; z-index: 1;
  font-family: Georgia, serif; font-size: 210px; line-height: .8; letter-spacing: -.06em;
  color: rgba(247,241,228,.05); }}
.foot {{ position: absolute; left: 100px; right: 100px; bottom: 26px; display: flex;
  justify-content: space-between; font-size: 15px; letter-spacing: .08em; color: #A99B8C; z-index: 2; }}
.portrait .layout {{ display: grid; grid-template-columns: 1.3fr .7fr; gap: 16px; top: 100px; bottom: 64px; left: 80px; right: 80px; }}
.portrait .copy {{ justify-content: center; }}
.portrait .hook {{ font-size: {hook_size}px; max-width: 920px; }}
.portrait .subhook {{ font-size: 34px; margin-top: 22px; max-width: 880px; }}
.portrait .meta {{ font-size: 20px; margin-top: 10px; }}
.portrait .logos {{ grid-template-columns: repeat(2, 1fr); gap: 26px 8px; align-content: center;
  justify-items: center; border-top: 0; padding-top: 0; margin-top: 0; }}
.portrait .logo-img {{ width: 108px; height: 108px; margin-bottom: 7px; }}
.portrait .logo-img img {{ width: 98px; height: 98px; }}
.portrait .logo span {{ font-size: 17px; }}
.portrait .issue {{ font-size: 150px; right: 24px; bottom: 40px; }}
.design-b .layout {{ display: flex; flex-direction: column; left: 84px; right: 84px; top: 132px; bottom: 148px; }}
.design-b .copy {{ flex: 1; width: 100%; align-items: center; text-align: center; justify-content: center; }}
.design-b .hook {{ font-size: {hook_size}px; max-width: 1650px; }}
.design-b .hook .line {{ white-space: nowrap; }}
.design-b .subhook {{ font-size: 44px; margin-top: 26px; max-width: 1500px; }}
.design-b .meta {{ font-size: 22px; margin-top: 12px; }}
.design-b .logos {{ display: flex; width: 100%; flex-wrap: nowrap; justify-content: center; align-items: flex-start;
  gap: 36px; padding-top: 24px; border-top: 1px solid rgba(247,241,228,.18); }}
.design-b .logo-img {{ width: 92px; height: 92px; margin-bottom: 8px; }}
.design-b .logo-img img {{ width: 82px; height: 82px; }}
.design-b .logo span {{ font-size: 17px; }}
.design-b .issue {{ font-size: 170px; right: 26px; bottom: 42px; }}
.design-b.portrait .layout {{ left: 72px; right: 72px; top: 112px; bottom: 132px; }}
.design-b.portrait .hook {{ font-size: {hook_size}px; max-width: 1260px; }}
.design-b.portrait .subhook {{ font-size: 32px; max-width: 1180px; }}
.design-b.portrait .logos {{ gap: 24px; flex-wrap: wrap; }}
.design-b.portrait .logo-img {{ width: 78px; height: 78px; }}
.design-b.portrait .logo-img img {{ width: 70px; height: 70px; }}
.design-b.portrait .logo span {{ font-size: 15px; }}
</style>
</head>
<body>
<div class="{' '.join(classes)}">
  <header class="topbar">
    <div class="brand"><i></i>{esc(brand)}</div>
    <div class="date">{esc(date)} · {esc(issue)}</div>
  </header>
  <main class="layout">
    <section class="copy">
      <div class="hook">{''.join(hook_html)}</div>
      <p class="subhook">{esc(subhook)}</p>
      <p class="meta">{esc(meta_line)}</p>
    </section>
    <aside class="logos">{logos}</aside>
  </main>
  <div class="issue">{esc(issue)}</div>
  <footer class="foot"><span>{esc(brand)} · {esc(issue)}</span><span>{esc(date)} · {esc(public_label)}</span></footer>
</div>
</body>
</html>'''


def generate_covers(
    project: Path,
    chromium: str | None = None,
    locale: str = "zh",
    design: str | None = None,
    all_variants: bool = False,
) -> list[Path]:
    project = project.resolve()
    if locale not in ("zh", "en"):
        raise ValueError(f"不支持的 locale：{locale}")
    content = load_localized_content(project, locale)
    cover = content["screens"][0]
    selected = str(design or cover.get("design") or "A").upper()
    if selected not in DESIGNS:
        raise ValueError(f"封面设计只能是 {'/'.join(DESIGNS)}")
    targets = list(DESIGNS) if all_variants else [selected]
    out_dir = project / "out" / "covers"
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = "" if locale == "zh" else ".en"
    generated = []
    if sync_playwright is None:
        raise RuntimeError("生成封面需要 playwright；请先安装 playwright 与 Chromium")
    exe = Path(chromium) if chromium else find_chromium()
    with sync_playwright() as p:
        launch = {"headless": True}
        if exe and exe.exists():
            launch["executable_path"] = str(exe)
        browser = p.chromium.launch(**launch)
        for target in targets:
            for name, width, height, out_w, out_h in VARIANTS:
                html_path = out_dir / f"cover_{target}_{name}{suffix}.html"
                html_path.write_text(build_html(content, name, project, locale, target), encoding="utf-8")
                page = browser.new_page(
                    viewport={"width": width, "height": height},
                    device_scale_factor=2,
                    locale="zh-CN" if locale == "zh" else "en-US",
                )
                page.goto(html_path.as_uri())
                page.evaluate("() => document.fonts.ready.then(() => true)")
                page.wait_for_timeout(350)
                png = out_dir / f"cover_{target}_{name}{suffix}.png"
                page.screenshot(path=str(png))
                page.close()
                image = Image.open(png).convert("RGB")
                if image.size != (out_w, out_h):
                    image = image.resize((out_w, out_h), Image.LANCZOS)
                    image.save(png, optimize=True)
                jpg = out_dir / f"cover_{target}_{name}{suffix}.jpg"
                image.save(jpg, quality=92, optimize=True)
                generated.extend([png, jpg])
        browser.close()

    aliases = []
    for name, _, _, out_w, out_h in VARIANTS:
        for ext in ("png", "jpg"):
            source = out_dir / f"cover_{selected}_{name}{suffix}.{ext}"
            alias = out_dir / f"cover_{name}{suffix}.{ext}"
            shutil.copy2(source, alias)
            aliases.append(alias)

    variants = []
    for path in generated:
        target = path.stem.removeprefix("cover_").split("_", 1)[0]
        ratio = path.stem.rsplit("_", 1)[-1].removesuffix(suffix)
        with Image.open(path) as image:
            width, height = image.size
        variants.append({
            "design": target,
            "ratio": ratio,
            "path": str(path.relative_to(project)).replace("\\", "/"),
            "bytes": path.stat().st_size,
            "width": width,
            "height": height,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "locale": locale,
        "headline": cover.get("headline") or cover.get("title", ""),
        "design": selected,
        "selected": selected,
        "covers": [str(p.relative_to(project)).replace("\\", "/") for p in aliases],
        "variants": variants,
    }
    manifest_path = out_dir / ("manifest.json" if locale == "zh" else "manifest.en.json")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    experiment = {
        "schema_version": 1,
        "generated_at": manifest["generated_at"],
        "locale": locale,
        "status": "ready",
        "selected": selected,
        "designs": targets,
        "variants": [
            {key: item[key] for key in ("design", "ratio", "path", "width", "height", "sha256")}
            for item in variants
        ],
        "metrics": None,
    }
    experiment_path = out_dir / ("cover-experiment.json" if locale == "zh" else "cover-experiment.en.json")
    experiment_path.write_text(json.dumps(experiment, ensure_ascii=False, indent=2), encoding="utf-8")
    return generated + aliases


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="生成 16:9 与 4:3 B 站风格封面")
    parser.add_argument("--project", default=".", help="工程目录")
    parser.add_argument("--locale", choices=["zh", "en"], default="zh", help="封面语言")
    parser.add_argument("--design", choices=list(DESIGNS), default=None, help="封面设计；默认读 cover.design 或 A")
    parser.add_argument("--all-variants", action="store_true", help="生成 A/B 两种设计，旧文件名仍指向选中设计")
    args = parser.parse_args()
    for path in generate_covers(
        Path(args.project),
        locale=args.locale,
        design=args.design,
        all_variants=args.all_variants,
    ):
        print(path)
