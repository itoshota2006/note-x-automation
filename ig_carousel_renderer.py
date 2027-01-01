#!/usr/bin/env python3
"""
Instagram Carousel 4:5 (1080x1350px) Summary & Save Slide Renderer (Slides 3-5)

Reuses the dark-navy editorial design language (#0F172A + semantic accents)
from x_card_renderer.py, adapted for mobile-first Instagram legibility:
  - Exact 4:5 aspect ratio (1080x1350px)
  - Large, high-contrast Japanese typography readable on smartphone screens
  - No decorative footer bar or boxed bottom CTA frame (clean breathing room)
  - Three slide archetypes:
      * Slide 3 (compare / viewpoints): 評価の視点・見落としポイント
      * Slide 4 (steps):                臨床で使える実践ステップ
      * Slide 5 (summary):              保存版まとめ＆シンプルなnote案内テキスト
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from x_card_renderer import (
    PALETTES,
    SEMANTIC_COLORS,
    _esc,
    _svg_card_icon,
    detect_palette_id,
    find_chrome,
)

IG_WIDTH = 1080
IG_HEIGHT = 1350


@dataclass
class InstagramSlideItem:
    tag: str
    heading: str
    body: str
    tone: str = "ok"  # "ok" | "ng" | "gold" | "neutral"
    icon: str = "check"


@dataclass
class InstagramSlideSpec:
    slide_number: int  # 3, 4, or 5
    total_slides: int = 5
    role_badge: str = "評価の視点"
    category_badge: str = "理学療法士の臨床整理"
    title: str = ""
    lead: str = ""
    layout_type: str = "steps"  # "compare" | "steps" | "summary"
    items: list[InstagramSlideItem] = field(default_factory=list)
    note_hint: str = ""  # Slide 5 plain-text note pointer (no box/frame)
    palette_id: str = "eval_reasoning"


def _title_size_px(title: str) -> int:
    n = len(title.strip())
    if n <= 14:
        return 58
    if n <= 20:
        return 52
    if n <= 28:
        return 46
    return 42


def _tone_styles(tone: str, palette: dict[str, str]) -> dict[str, str]:
    sc = SEMANTIC_COLORS
    if tone == "ng":
        return {
            "border": sc["ng_main"],
            "bg": "rgba(239, 68, 68, 0.10)",
            "tag_bg": "rgba(239, 68, 68, 0.22)",
            "tag_fg": sc["ng_text"],
            "icon_fg": sc["ng_main"],
            "heading_fg": "#FEE2E2",
        }
    if tone == "gold":
        return {
            "border": sc["gold_main"],
            "bg": "rgba(251, 191, 36, 0.10)",
            "tag_bg": "rgba(251, 191, 36, 0.22)",
            "tag_fg": sc["gold_text"],
            "icon_fg": sc["gold_main"],
            "heading_fg": "#FEF3C7",
        }
    if tone == "neutral":
        return {
            "border": sc["border"],
            "bg": sc["surface"],
            "tag_bg": "rgba(148, 163, 184, 0.18)",
            "tag_fg": sc["muted"],
            "icon_fg": sc["ok_bright"],
            "heading_fg": sc["white"],
        }
    # Default "ok" / accent
    return {
        "border": palette["accent"],
        "bg": sc["surface"],
        "tag_bg": palette["accent_soft"],
        "tag_fg": palette["accent_bright"],
        "icon_fg": palette["accent_bright"],
        "heading_fg": sc["white"],
    }


def _render_compare_cards(items: list[InstagramSlideItem], palette: dict[str, str]) -> str:
    blocks: list[str] = []
    for item in items[:3]:
        st = _tone_styles(item.tone, palette)
        icon_svg = _svg_card_icon(item.icon or "target", st["icon_fg"])
        blocks.append(
            f"""
            <div class="card compare-card" style="background:{st['bg']}; border-color:{st['border']};">
              <div class="card-top">
                <span class="item-tag" style="background:{st['tag_bg']}; color:{st['tag_fg']};">{_esc(item.tag)}</span>
                <span class="item-icon">{icon_svg}</span>
              </div>
              <div class="item-heading" style="color:{st['heading_fg']};">{_esc(item.heading)}</div>
              <div class="item-body">{_esc(item.body)}</div>
            </div>
            """
        )
    return '<div class="cards-stack compare-stack">' + "".join(blocks) + "</div>"


def _render_step_cards(items: list[InstagramSlideItem], palette: dict[str, str]) -> str:
    blocks: list[str] = []
    visible = items[:3]
    for idx, item in enumerate(visible, 1):
        st = _tone_styles(item.tone if item.tone else "ok", palette)
        step_num = f"{idx:02d}"
        blocks.append(
            f"""
            <div class="card step-card" style="background:{st['bg']}; border-color:{st['border']};">
              <div class="step-num-col" style="background:{st['tag_bg']}; color:{st['tag_fg']}; border-color:{st['border']};">
                <span class="step-prefix">STEP</span>
                <span class="step-digit">{step_num}</span>
              </div>
              <div class="step-content">
                <div class="step-tag" style="color:{st['tag_fg']};">{_esc(item.tag)}</div>
                <div class="item-heading" style="color:{st['heading_fg']};">{_esc(item.heading)}</div>
                <div class="item-body">{_esc(item.body)}</div>
              </div>
            </div>
            """
        )
        if idx < len(visible):
            blocks.append(
                f"""
                <div class="step-arrow" aria-hidden="true">
                  <svg width="42" height="28" viewBox="0 0 42 28" fill="none">
                    <path d="M21 2V22M21 22L11 13M21 22L31 13" stroke="{palette['accent_bright']}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
                  </svg>
                </div>
                """
            )
    return '<div class="cards-stack steps-stack">' + "".join(blocks) + "</div>"


def _render_summary_cards(
    items: list[InstagramSlideItem],
    palette: dict[str, str],
    note_hint: str,
) -> str:
    blocks: list[str] = []
    for idx, item in enumerate(items[:4], 1):
        st = _tone_styles(item.tone if item.tone else ("gold" if idx == 1 else "ok"), palette)
        icon_svg = _svg_card_icon(item.icon or "check", st["icon_fg"])
        blocks.append(
            f"""
            <div class="card summary-card" style="background:{st['bg']}; border-color:{st['border']};">
              <div class="summary-icon-box" style="background:{st['tag_bg']}; border-color:{st['border']};">
                {icon_svg}
              </div>
              <div class="summary-content">
                <div class="summary-heading" style="color:{st['heading_fg']};">{_esc(item.heading)}</div>
                <div class="summary-body">{_esc(item.body)}</div>
              </div>
            </div>
            """
        )
    hint_html = ""
    if note_hint.strip():
        lines = [line.strip() for line in note_hint.strip().splitlines() if line.strip()]
        hint_html = (
            '<div class="plain-note-hint">'
            + "<br>".join(_esc(line) for line in lines)
            + "</div>"
        )
    return '<div class="cards-stack summary-stack">' + "".join(blocks) + hint_html + "</div>"


def build_ig_slide_html(spec: InstagramSlideSpec) -> str:
    palette = PALETTES.get(spec.palette_id, PALETTES["eval_reasoning"])
    sc = SEMANTIC_COLORS
    title_px = _title_size_px(spec.title)

    if spec.layout_type == "compare":
        body_html = _render_compare_cards(spec.items, palette)
    elif spec.layout_type == "summary":
        body_html = _render_summary_cards(spec.items, palette, spec.note_hint)
    else:
        body_html = _render_step_cards(spec.items, palette)

    lead_html = f'<p class="lead">{_esc(spec.lead)}</p>' if spec.lead.strip() else ""
    title_html = "<br>".join(_esc(ln) for ln in spec.title.splitlines() if ln.strip()) or _esc(spec.title)
    slide_counter = f"{spec.slide_number:02d} / {spec.total_slides:02d}"

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {IG_WIDTH}px;
    height: {IG_HEIGHT}px;
    overflow: hidden;
  }}
  body {{
    background-color: {sc["bg"]};
    background-image:
      radial-gradient(rgba(148, 163, 184, 0.10) 1.4px, transparent 1.4px),
      radial-gradient(circle at 86% 10%, {palette["bg_glow_1"]} 0%, transparent 46%),
      radial-gradient(circle at 12% 88%, {palette["bg_glow_2"]} 0%, transparent 46%);
    background-size: 28px 28px, 100% 100%, 100% 100%;
    font-family: "Hiragino Kaku Gothic ProN", "Hiragino Sans", "Noto Sans CJK JP", "Noto Sans JP", "Yu Gothic", sans-serif;
    color: {sc["text"]};
    position: relative;
    line-break: strict;
    overflow-wrap: break-word;
    -webkit-font-smoothing: antialiased;
  }}
  .top-bar {{
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 10px;
    background: linear-gradient(90deg, {palette["accent"]} 0%, {palette["accent_bright"]} 55%, {sc["gold_main"]} 100%);
  }}
  .canvas {{
    width: {IG_WIDTH}px;
    height: {IG_HEIGHT}px;
    padding: 54px 56px 56px;
    display: flex;
    flex-direction: column;
    gap: 32px;
    overflow: hidden;
  }}
  .header {{
    display: flex;
    flex-direction: column;
    gap: 18px;
    flex-shrink: 0;
  }}
  .meta-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }}
  .badge-group {{
    display: flex;
    align-items: center;
    gap: 14px;
    flex-wrap: nowrap;
    min-width: 0;
  }}
  .role-badge {{
    display: inline-flex;
    align-items: center;
    padding: 8px 22px;
    border-radius: 999px;
    background: {palette["accent_soft"]};
    border: 2.5px solid {palette["accent"]};
    color: {palette["accent_bright"]};
    font-size: 25px;
    font-weight: 900;
    letter-spacing: 0.04em;
    white-space: nowrap;
  }}
  .cat-label {{
    font-size: 24px;
    font-weight: 800;
    color: {sc["dim"]};
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .slide-counter {{
    font-size: 26px;
    font-weight: 900;
    color: {sc["gold_text"]};
    letter-spacing: 0.06em;
    white-space: nowrap;
    flex-shrink: 0;
  }}
  .title {{
    font-size: {title_px}px;
    font-weight: 900;
    line-height: 1.24;
    color: {sc["white"]};
    letter-spacing: -0.015em;
    text-shadow: 0 4px 18px rgba(0, 0, 0, 0.35);
  }}
  .lead {{
    font-size: 28px;
    font-weight: 700;
    line-height: 1.45;
    color: {sc["muted"]};
  }}
  .cards-stack {{
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: center;
    min-height: 0;
  }}
  .compare-stack {{
    gap: 28px;
  }}
  .steps-stack {{
    gap: 10px;
  }}
  .summary-stack {{
    gap: 24px;
  }}
  .card {{
    border-radius: 26px;
    border: 3px solid {sc["border"]};
    box-shadow: 0 14px 32px rgba(0, 0, 0, 0.28);
  }}
  .compare-card {{
    padding: 32px 36px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .card-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }}
  .item-tag {{
    display: inline-flex;
    align-items: center;
    padding: 6px 20px;
    border-radius: 999px;
    font-size: 24px;
    font-weight: 900;
    letter-spacing: 0.04em;
  }}
  .item-icon {{
    width: 44px;
    height: 44px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }}
  .item-icon svg, .summary-icon-box svg {{
    width: 34px;
    height: 34px;
  }}
  .item-heading {{
    font-size: 38px;
    font-weight: 900;
    line-height: 1.28;
    letter-spacing: -0.01em;
  }}
  .item-body {{
    font-size: 29px;
    font-weight: 700;
    line-height: 1.48;
    color: {sc["muted"]};
  }}
  .step-card {{
    padding: 28px 34px;
    display: flex;
    align-items: center;
    gap: 28px;
  }}
  .step-num-col {{
    width: 112px;
    height: 112px;
    border-radius: 22px;
    border: 2.5px solid {palette["accent"]};
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    line-height: 1.0;
  }}
  .step-prefix {{
    font-size: 18px;
    font-weight: 900;
    letter-spacing: 0.1em;
    opacity: 0.9;
  }}
  .step-digit {{
    font-size: 46px;
    font-weight: 900;
    margin-top: 4px;
  }}
  .step-content {{
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-width: 0;
  }}
  .step-tag {{
    font-size: 22px;
    font-weight: 900;
    letter-spacing: 0.04em;
  }}
  .step-arrow {{
    display: flex;
    justify-content: center;
    align-items: center;
    height: 28px;
    flex-shrink: 0;
  }}
  .summary-card {{
    padding: 28px 32px;
    display: flex;
    align-items: flex-start;
    gap: 24px;
  }}
  .summary-icon-box {{
    width: 68px;
    height: 68px;
    border-radius: 18px;
    border: 2.5px solid {palette["accent"]};
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    margin-top: 4px;
  }}
  .summary-content {{
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-width: 0;
  }}
  .summary-heading {{
    font-size: 35px;
    font-weight: 900;
    line-height: 1.3;
  }}
  .summary-body {{
    font-size: 27px;
    font-weight: 700;
    line-height: 1.46;
    color: {sc["muted"]};
  }}
  .plain-note-hint {{
    margin-top: 16px;
    padding: 0 8px;
    font-size: 26px;
    font-weight: 800;
    line-height: 1.55;
    color: {sc["gold_text"]};
    text-align: center;
  }}
</style>
</head>
<body>
  <div class="top-bar"></div>
  <div class="canvas">
    <header class="header">
      <div class="meta-row">
        <div class="badge-group">
          <span class="role-badge">{_esc(spec.role_badge)}</span>
          <span class="cat-label">{_esc(spec.category_badge)}</span>
        </div>
        <span class="slide-counter">{slide_counter}</span>
      </div>
      <h1 class="title">{title_html}</h1>
      {lead_html}
    </header>
    {body_html}
  </div>
</body>
</html>
"""


def render_ig_slide_png(html_path: Path, png_path: Path) -> None:
    chrome = find_chrome()
    is_mac = sys.platform == "darwin"
    # macOS Chrome --headless=new adds invisible chrome height; render taller and crop clean 1080x1350.
    win_h = IG_HEIGHT + 125 if is_mac else IG_HEIGHT
    cmd = [
        chrome,
        "--headless=new",
        "--no-sandbox",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--ignore-certificate-errors",
        "--hide-scrollbars",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=1000",
        f"--window-size={IG_WIDTH},{win_h}",
        "--force-device-scale-factor=1",
        f"--screenshot={png_path}",
    ]
    png_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as user_data_dir:
        subprocess.run(
            [*cmd, f"--user-data-dir={user_data_dir}", f"file://{html_path.resolve()}"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    if is_mac and shutil.which("sips"):
        subprocess.run(
            [
                "sips",
                "--cropOffset",
                "1",
                "1",
                "-c",
                str(IG_HEIGHT),
                str(IG_WIDTH),
                str(png_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def generate_ig_slide_files(
    spec: InstagramSlideSpec,
    html_path: Path,
    png_path: Path,
    *,
    render: bool = True,
) -> dict[str, Any]:
    html_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(build_ig_slide_html(spec), encoding="utf-8")
    if render:
        render_ig_slide_png(html_path, png_path)
    return {
        "slide_number": spec.slide_number,
        "layout_type": spec.layout_type,
        "palette_id": spec.palette_id,
        "title": spec.title,
        "html_path": str(html_path),
        "png_path": str(png_path),
    }


def resolve_palette_for_article(article: dict[str, Any]) -> str:
    text = " ".join(
        str(article.get(k) or "")
        for k in ("title", "badge", "header_title", "header_msg", "post")
    )
    return detect_palette_id(text, domain=str(article.get("badge") or ""))
