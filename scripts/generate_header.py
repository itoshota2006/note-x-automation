#!/usr/bin/env python3
"""
note 見出し画像（header.png / 1280x670px）生成パイプライン
YouTube医療系サムネイル風・高インパクト高密度デザイン（rules.md 第5章準拠）

【新仕様の3本柱】
1. 3層ビジュアル構成（フラット2Dイラスト・棒人間・余白多めレイアウトは禁止）:
   - 左  : 骨格・筋膜・関節運動軸を示す半透明3D解剖CG＋発光立体矢印（黄・オレンジ）
   - 右  : 紺色スクラブ着用の理学療法士によるベッドサイド介助・評価のリアル写真風ビジュアル＋動きの立体矢印（背景はリハビリ室のボケ感）
   - 右下: 動作シークエンスを示すブルー系ピクトグラム図解
2. 文字装飾・レイアウト（記事タイトルと完全一致・クレジット表記禁止）:
   - 上部バッジ      : 【〇〇編】濃紺ブラシストローク帯＋白〜黄グラデ極太ゴシック＋左上黄色集中線
   - メインコピー    : 超極太ゴシック（微斜体・白フチ・強シャドウ）
                       最重要語は「濃紺の斜め座布団＋黄色〜ゴールドのグラデ文字」で1.4〜1.6倍に特大強調
                       「？」は鮮やかなブルーで強調
   - 下部サブタイトル: 白〜クリーム色の斜め帯（黄アンダーライン付き）に濃紺極太文字（キーワードのみ黄＋黒フチ）
3. 生成方式:
   - --mode ai          : 画像生成AI（Gemini Image / Nano Banana / Imagen 3）で3層ビジュアル＋日本語タイトル装飾を一括高精細生成
   - --mode hybrid      : 画像生成AIで文字なし3層ビジュアル背景を高精細生成（または --bg-image 指定）＋ Headless Chrome HTML/CSS高度合成（日本語文字崩れゼロ保証）
   - --mode prompt-only : Nano Banana / Imagen 3 / エージェント内蔵画像生成ツール向けの構造化プロンプトを出力・保存

使用例:
  # 1) プロンプトのみ生成（Nano Banana / image-generator 等へそのまま渡す）
  python3 scripts/generate_header.py \
    --title "【寝返り編】なぜ体幹回旋だけでは起き上がれないのか？臨床で見落とす胸椎と骨盤の連動評価" \
    --mode prompt-only

  # 2) 画像生成AIで一括高精細生成（GEMINI_API_KEY が必要）
  python3 scripts/generate_header.py \
    --title "【寝返り編】なぜ体幹回旋だけでは起き上がれないのか？臨床で見落とす胸椎と骨盤の連動評価" \
    --mode ai \
    --out drafts/2026-12-06_example/header.png

  # 3) 高精細AI背景生成（または既存背景画像）＋ CSS高度合成で文字崩れゼロの1280x670px生成
  python3 scripts/generate_header.py \
    --article drafts/2026-12-06_example/article.md \
    --mode hybrid \
    --bg-image drafts/2026-12-06_example/header_bg.png \
    --out drafts/2026-12-06_example/header.png
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HEADER_WIDTH = 1280
HEADER_HEIGHT = 670

DEFAULT_AI_MODEL = os.environ.get("HEADER_IMAGE_MODEL", "gemini-2.5-flash-image").strip() or "gemini-2.5-flash-image"
DEFAULT_IMAGEN_MODEL = "imagen-3.0-generate-002"

FORBIDDEN_CREDIT_PATTERNS = (
    r"@pt110pt",
    r"#[ぁ-んァ-ヶ一-龥A-Za-z0-9_]+",
)


@dataclass
class TitleParts:
    full_title: str
    badge: str
    main_copy: str
    highlight: str
    subtitle: str
    sub_keyword: str


@dataclass
class VisualCues:
    anatomy_cg: str
    clinical_scene: str
    sequence_steps: tuple[str, str, str]
    sequence_kind: str  # rolling | rising | gait | knee | shoulder | spine | balance | general


# ---------------------------------------------------------------------------
# 1. Title Extraction, Smart Decomposition & Exact-Match Validation
# ---------------------------------------------------------------------------


def extract_title_from_markdown(md_path: Path) -> str:
    text = md_path.read_text(encoding="utf-8")
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    raise ValueError(f"Markdownファイル内に H1 タイトル（# ...）が見つかりません: {md_path}")


def _pick_hero_keyword(main_copy: str) -> str:
    """メインコピーから最重要語（1.4〜1.6倍強調対象）を自動抽出する。"""
    clean = main_copy.strip()
    if not clean:
        return ""

    # 1. 「…」や『…』で囲まれた語があれば最優先
    m = re.search(r"[「『]([^」』]{2,12})[」』]", clean)
    if m:
        return m.group(1)

    # 2. 臨床・解剖の重要複合語（漢字・カタカナ連続語 3〜9文字）を優先抽出
    candidates = re.findall(r"[一-龥ァ-ヶーA-Za-z0-9]{3,9}", clean)
    stop_prefixes = ("なぜ", "どうして", "本当", "臨床", "現場", "理由", "方法", "評価")
    scored: list[tuple[int, str]] = []
    for cand in candidates:
        if any(cand.startswith(sp) for sp in stop_prefixes):
            score = len(cand) - 4
        else:
            score = len(cand) + (3 if re.search(r"[一-龥]{2,}", cand) else 0)
        scored.append((score, cand))
    if scored:
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1]

    return clean[: min(6, len(clean))]


def _pick_sub_keyword(subtitle: str) -> str:
    """下部サブタイトルから黄色＋黒フチ強調キーワードを自動抽出する。"""
    clean = subtitle.strip()
    if not clean:
        return ""
    m = re.search(r"[「『]([^」』]{2,10})[」』]", clean)
    if m:
        return m.group(1)
    candidates = re.findall(r"[一-龥ァ-ヶーA-Za-z0-9]{3,10}", clean)
    if candidates:
        candidates.sort(key=len, reverse=True)
        return candidates[0]
    return ""


def parse_title_parts(
    full_title: str,
    *,
    badge: str = "",
    main_copy: str = "",
    highlight: str = "",
    subtitle: str = "",
    sub_keyword: str = "",
) -> TitleParts:
    """記事タイトルをバッジ・メインコピー・下部サブタイトルへ厳密に分解する（記事タイトル完全一致）。"""
    raw = re.sub(r"\s+", " ", full_title).strip()
    if not raw:
        raise ValueError("記事タイトルが空です。")

    for pat in FORBIDDEN_CREDIT_PATTERNS:
        if re.search(pat, raw):
            raise ValueError(f"クレジット表記・ハッシュタグはタイトルに含められません: {raw}")

    if main_copy:
        parsed_badge = badge.strip()
        parsed_main = main_copy.strip()
        parsed_sub = subtitle.strip()
    else:
        rest = raw
        parsed_badge = badge.strip()
        if not parsed_badge:
            m_badge = re.match(r"^(【[^】]+】)\s*(.*)$", rest)
            if m_badge:
                parsed_badge = m_badge.group(1).strip()
                rest = m_badge.group(2).strip()

        # 「？」または「｜」「—」「：」でメインコピーと下部サブタイトルを分割
        parsed_main = rest
        parsed_sub = subtitle.strip()
        if not parsed_sub:
            m_q = re.match(r"^(.+?[？?])\s*(.+)$", rest)
            if m_q:
                parsed_main = m_q.group(1).strip()
                parsed_sub = m_q.group(2).strip()
            else:
                m_sep = re.match(r"^(.+?)\s*[｜|—―：:]\s*(.+)$", rest)
                if m_sep:
                    parsed_main = m_sep.group(1).strip()
                    parsed_sub = m_sep.group(2).strip()
                elif len(rest) > 22:
                    # 句読点や助詞付近で自然に2段分割
                    split_idx = len(rest) // 2 + 2
                    for sep in ("の", "を", "と", "で", "に", "が", "は"):
                        idx = rest.find(sep, max(8, len(rest) // 2 - 4), min(len(rest) - 4, len(rest) // 2 + 6))
                        if idx != -1:
                            split_idx = idx + 1
                            break
                    parsed_main = rest[:split_idx].strip()
                    parsed_sub = rest[split_idx:].strip()

    parsed_highlight = highlight.strip() or _pick_hero_keyword(parsed_main)
    if parsed_highlight and parsed_highlight not in parsed_main:
        # 指定語がメインコピーにない場合は安全に再抽出
        parsed_highlight = _pick_hero_keyword(parsed_main)

    parsed_sub_kw = sub_keyword.strip() or _pick_sub_keyword(parsed_sub)
    if parsed_sub_kw and parsed_sub_kw not in parsed_sub:
        parsed_sub_kw = _pick_sub_keyword(parsed_sub)

    return TitleParts(
        full_title=raw,
        badge=parsed_badge,
        main_copy=parsed_main,
        highlight=parsed_highlight,
        subtitle=parsed_sub,
        sub_keyword=parsed_sub_kw,
    )


# ---------------------------------------------------------------------------
# 2. Clinical Domain Visual Inference (3-Layer Composition)
# ---------------------------------------------------------------------------


def infer_visual_cues(
    title: str,
    *,
    anatomy_override: str = "",
    scene_override: str = "",
    sequence_override: str = "",
) -> VisualCues:
    """記事タイトルから3層ビジュアル（3D解剖CG・臨床実写・右下動作シークエンス）を自動推論する。"""
    t = title

    if any(k in t for k in ("寝返り", "起き上がり", "背臥位", "側臥位", "胸椎", "回旋")):
        anatomy = (
            "semi-transparent 3D anatomical CG of the human torso showing thoracic spine, ribcage, "
            "pelvis, and oblique abdominal fascia with glowing yellow and orange 3D rotational torque arrows "
            "around the spinal motion axis"
        )
        scene = (
            "photorealistic Japanese physical therapist wearing navy blue scrubs performing bedside "
            "rolling and trunk-rotation facilitation on a patient lying on a hospital mat table, "
            "with luminous 3D directional motion arrows showing segmental shoulder-to-pelvis rotation"
        )
        steps = ("背臥位・準備", "胸椎・骨盤回旋", "側臥位・安定")
        kind = "rolling"
    elif any(k in t for k in ("立ち上がり", "起立", "離殿", "坐位", "座位", "重心移動")):
        anatomy = (
            "semi-transparent 3D anatomical CG of the lower torso, pelvis, hip, knee, and ankle joints "
            "showing quadriceps, gluteal fascia, and center-of-mass anterior-upward shift axis with "
            "glowing yellow and orange 3D force vector arrows"
        )
        scene = (
            "photorealistic Japanese physical therapist wearing navy blue scrubs guiding a seated patient "
            "through sit-to-stand weight shift and seat-off at bedside, with luminous 3D arrows showing "
            "anterior trunk lean and vertical extension trajectory"
        )
        steps = ("体幹前傾", "離殿・重心移動", "立位伸展")
        kind = "rising"
    elif any(k in t for k in ("歩行", "立脚", "遊脚", "トレンデレンブルグ", "中殿筋", "大腿骨", "股関節")):
        anatomy = (
            "semi-transparent 3D anatomical CG of the pelvis, hip joint, femur, gluteus medius, and "
            "thoracolumbar fascia showing coronal pelvic stability and ground-reaction force axis with "
            "glowing yellow and orange 3D directional arrows"
        )
        scene = (
            "photorealistic Japanese physical therapist wearing navy blue scrubs evaluating and assisting "
            "a patient walking beside parallel bars in a bright rehabilitation room, with dynamic 3D "
            "motion arrows indicating pelvic stability and forward propulsion"
        )
        steps = ("初期接地", "立脚中期安定", "蹴り出し推進")
        kind = "gait"
    elif any(k in t for k in ("膝", "TKA", "膝OA", "屈曲", "伸展")):
        anatomy = (
            "semi-transparent 3D anatomical CG of the knee joint, femur, tibia, patella, and surrounding "
            "quadriceps-hamstring myofascial lines showing joint flexion-extension axis and screw-home "
            "mechanism with glowing yellow and orange 3D arrows"
        )
        scene = (
            "photorealistic Japanese physical therapist wearing navy blue scrubs performing bedside "
            "knee joint mobility assessment and patellar tracking evaluation on a treatment plinth, "
            "with glowing 3D joint-motion arrows"
        )
        steps = ("可動域確認", "関節運動誘導", "荷重下制御")
        kind = "knee"
    elif any(k in t for k in ("肩", "投球", "肩甲骨", "腱板", "上肢")):
        anatomy = (
            "semi-transparent 3D anatomical CG of the shoulder girdle, scapula, glenohumeral joint, "
            "rotator cuff fascia, and thoracic spine showing scapulohumeral rhythm axis with glowing "
            "yellow and orange 3D rotational arrows"
        )
        scene = (
            "photorealistic Japanese physical therapist wearing navy blue scrubs assessing scapular "
            "upward rotation and shoulder elevation at bedside, with dynamic 3D movement vector arrows"
        )
        steps = ("胸椎伸展", "肩甲骨上方回旋", "上肢挙上")
        kind = "shoulder"
    elif any(k in t for k in ("頸椎", "脊髄", "神経", "しびれ", "レッドフラッグ")):
        anatomy = (
            "semi-transparent 3D anatomical CG of the cervical spine, spinal cord, nerve roots, and "
            "deep cervical fascia showing neural pathway and segmental motion axis with glowing yellow "
            "and orange 3D directional arrows"
        )
        scene = (
            "photorealistic Japanese physical therapist wearing navy blue scrubs conducting careful "
            "bedside neurological screening and cervical movement evaluation, with clean 3D diagnostic "
            "vector arrows"
        )
        steps = ("危険徴候除外", "神経所見確認", "安全域介入")
        kind = "spine"
    elif any(k in t for k in ("バランス", "BBS", "Mini-BESTest", "転倒", "片脚立位", "ライトタッチ")):
        anatomy = (
            "semi-transparent 3D anatomical CG of the full spine, pelvis, ankle strategy musculature, "
            "and postural alignment vertical axis with glowing yellow and orange 3D balance-correction arrows"
        )
        scene = (
            "photorealistic Japanese physical therapist wearing navy blue scrubs guarding and assessing "
            "a patient's standing balance and postural perturbation response in a rehabilitation room, "
            "with dynamic 3D stability arrows"
        )
        steps = ("姿勢予測制御", "重心変位対応", "立位再安定")
        kind = "balance"
    else:
        anatomy = (
            "semi-transparent 3D anatomical CG of the human musculoskeletal system showing spine, "
            "pelvis, myofascial chains, and joint motion axes with glowing yellow and orange 3D "
            "biomechanical force arrows"
        )
        scene = (
            "photorealistic Japanese physical therapist wearing navy blue scrubs performing hands-on "
            "bedside clinical movement assessment and facilitation on a patient, with dynamic 3D motion "
            "arrows showing joint kinematics"
        )
        steps = ("動作観察", "運動軸評価", "臨床介入")
        kind = "general"

    if anatomy_override.strip():
        anatomy = anatomy_override.strip()
    if scene_override.strip():
        scene = scene_override.strip()
    if sequence_override.strip():
        raw_steps = [s.strip() for s in sequence_override.split(",") if s.strip()]
        if len(raw_steps) >= 3:
            steps = (raw_steps[0], raw_steps[1], raw_steps[2])
        elif len(raw_steps) == 2:
            steps = (raw_steps[0], raw_steps[1], "再評価")

    return VisualCues(
        anatomy_cg=anatomy,
        clinical_scene=scene,
        sequence_steps=steps,
        sequence_kind=kind,
    )


# ---------------------------------------------------------------------------
# 3. Structured Prompt Builders (AI One-Shot & Hybrid Background)
# ---------------------------------------------------------------------------


def build_one_shot_prompt(parts: TitleParts, cues: VisualCues) -> str:
    """Imagen 3 / Nano Banana / Gemini Image 向けの一括高精細生成プロンプトを構築する。"""
    badge_line = (
        f'- TOP-LEFT BADGE: A bold dark-navy rough Japanese brush-stroke banner containing the exact '
        f'text "{parts.badge}" in ultra-bold Gothic typography with a crisp white-to-yellow vertical '
        f'gradient, accented by sharp yellow comic-style speed/concentration lines radiating from the '
        f'top-left corner.'
        if parts.badge
        else "- TOP-LEFT ACCENT: Sharp yellow speed/concentration lines radiating from the top-left corner."
    )

    subtitle_line = (
        f'- BOTTOM SUBTITLE BANNER: A sleek white-to-cream slanted ribbon banner spanning the lower '
        f'center-left with a bold bright-yellow bottom underline, displaying the exact text '
        f'"{parts.subtitle}" in dark-navy ultra-bold Japanese Gothic lettering, with the keyword '
        f'"{parts.sub_keyword}" emphasized in bright yellow fill with a thick black outline.'
        if parts.subtitle
        else ""
    )

    return f"""Create a high-impact, ultra-dense Japanese medical & physical therapy YouTube-style thumbnail banner (16:9 widescreen, 1280x670px composition).

[3-LAYER VISUAL COMPOSITION — HIGH DENSITY, PHOTOREALISTIC + 3D MEDICAL CG]
1. LEFT LAYER (3D Anatomy CG):
   - {cues.anatomy_cg}.
   - Dramatic medical visualization lighting with semi-transparent cyan/blue anatomical glass shading, crisp skeletal/fascial detail, and emissive glowing yellow and orange 3D curved/straight biomechanical arrows.
2. RIGHT LAYER (Photorealistic Bedside Clinical Visual):
   - {cues.clinical_scene}.
   - Shallow depth-of-field background showing a bright, modern Japanese hospital rehabilitation room (parallel bars, treatment mat, sunlit window softly blurred in creamy bokeh).
   - Crisp photorealistic skin, fabric texture on the navy-blue scrubs, natural clinical lighting, and sleek 3D directional arrows illustrating joint movement.
3. BOTTOM-RIGHT LAYER (Blue Motion Sequence Pictogram):
   - A compact, high-clarity blue-toned clinical motion sequence infographic strip in the bottom-right corner showing 3 sequential movement pictograms connected by glowing blue arrows: "{cues.sequence_steps[0]} -> {cues.sequence_steps[1]} -> {cues.sequence_steps[2]}".

[JAPANESE TYPOGRAPHY & DECORATION — EXACT ARTICLE TITLE MATCH, ZERO CREDITS]
{badge_line}
- MAIN COPY (Center to Left-Center, maximum visual punch):
  - Display the exact Japanese text "{parts.main_copy}" in ultra-bold slightly italicized Japanese Gothic font (weight 900) with thick white outline and heavy dark drop shadow for instant mobile readability.
  - HERO KEYWORD EMPHASIS: Make the exact phrase "{parts.highlight}" 1.5x larger than surrounding text, placed inside a tilted dark-navy slanted cushion/ribbon with a bright yellow-to-gold metallic gradient fill.
  - QUESTION MARK EMPHASIS: Render every "？" in vivid electric sky-blue with a crisp white outline and deep shadow.
{subtitle_line}

[STRICT PROHIBITIONS — MUST OBEY]
- NO flat 2D vector illustrations, NO stick figures, NO cartoon/anime/chibi characters, NO minimalist empty white slide layouts.
- NO author name, NO handle (e.g. @pt110pt), NO hashtags, NO watermarks, NO extra invented Japanese or English text outside the exact title strings specified above.
- Keep all Japanese kanji and kana razor-sharp, properly proportioned, and 100% faithful to the exact characters given."""


def build_hybrid_bg_prompt(cues: VisualCues) -> str:
    """ハイブリッド方式（AI高精細背景＋HTML/CSS文字合成）用の文字なし3層ビジュアル背景プロンプト。"""
    return f"""Create a high-impact, ultra-dense medical & physical therapy widescreen background visual (16:9, 1280x670px composition) for a Japanese clinical YouTube thumbnail, WITH STRICTLY ZERO TEXT.

[3-LAYER VISUAL COMPOSITION — HIGH DENSITY, ZERO TEXT]
1. LEFT SIDE (0% to 42% width — 3D Medical Anatomy CG):
   - {cues.anatomy_cg}.
   - Rich translucent medical 3D CG rendering with deep navy-blue studio depth, glowing cyan anatomical highlights, and vibrant luminous yellow & orange 3D biomechanical arrows.
2. RIGHT SIDE (52% to 100% width — Photorealistic Clinical Bedside Photo):
   - {cues.clinical_scene}.
   - Bright modern rehabilitation room background with parallel bars and treatment plinth softly blurred in realistic bokeh.
   - Crisp photorealistic lighting on the Japanese physical therapist in navy-blue scrubs, plus sleek glowing 3D movement arrows.
3. CENTER COMPOSITING ZONE & BOTTOM-RIGHT BALANCE:
   - Seamlessly blend the left 3D anatomical CG into the right photorealistic rehabilitation scene with subtle cinematic dark-navy vignette and energetic yellow/cyan light streaks so bold foreground Japanese typography placed across the upper-left, center, and bottom-left will have maximum contrast.
   - Keep the bottom-right corner slightly darker and uncluttered so a blue clinical sequence pictogram overlay fits cleanly.

[STRICT PROHIBITIONS]
- STRICTLY NO TEXT, NO LETTERS, NO NUMBERS, NO KANJI, NO LABELS, NO WATERMARKS, NO LOGOS anywhere in the image.
- NO flat 2D illustrations, NO stick figures, NO cartoon style, NO empty white background."""


# ---------------------------------------------------------------------------
# 4. Image Generation API Backends (Gemini Image / Nano Banana & Imagen 3)
# ---------------------------------------------------------------------------


def _call_gemini_image_api(prompt: str, api_key: str, model: str) -> bytes:
    """Gemini Native Image Generation (Nano Banana / gemini-2.5-flash-image 等) で画像を生成する。"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {
                "aspectRatio": "16:9",
            },
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini Image API エラー ({exc.code}): {body[:500]}") from exc

    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])

    raise RuntimeError(f"Gemini Image API から画像データが返されませんでした (model={model})")


def _call_imagen_api(prompt: str, api_key: str, model: str) -> bytes:
    """Imagen 3 (:predict) で画像を生成する。"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:predict?key={api_key}"
    payload: dict[str, Any] = {
        "instances": [{"prompt": prompt}],
        "parameters": {
            "sampleCount": 1,
            "aspectRatio": "16:9",
            "personGeneration": "allow_adult",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Imagen API エラー ({exc.code}): {body[:500]}") from exc

    preds = data.get("predictions", [])
    if preds and preds[0].get("bytesBase64Encoded"):
        return base64.b64decode(preds[0]["bytesBase64Encoded"])

    raise RuntimeError(f"Imagen API から画像データが返されませんでした (model={model})")


def generate_ai_image(prompt: str, out_path: Path, *, model: str = DEFAULT_AI_MODEL) -> Path:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY が未設定です。環境変数 GEMINI_API_KEY を設定するか、"
            "--mode prompt-only または --mode hybrid --bg-image <画像パス> を使用してください。"
        )
    if model.startswith("imagen-"):
        img_bytes = _call_imagen_api(prompt, api_key, model)
    else:
        img_bytes = _call_gemini_image_api(prompt, api_key, model)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(img_bytes)
    return out_path


# ---------------------------------------------------------------------------
# 5. Exact 1280x670px Resizer & Headless Chrome HTML/CSS Compositor
# ---------------------------------------------------------------------------


def find_chrome() -> str:
    for b in ("google-chrome", "google-chrome-stable", "chromium-browser", "chromium"):
        p = shutil.which(b)
        if p:
            return p
    for mac_path in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ):
        if Path(mac_path).exists():
            return mac_path
    raise RuntimeError("Chrome / Chromium が見つかりません。")


def render_html_to_png(html_path: Path, png_path: Path, *, scale: int = 1) -> None:
    chrome = find_chrome()
    png_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as user_data_dir:
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                "--ignore-certificate-errors",
                "--hide-scrollbars",
                f"--user-data-dir={user_data_dir}",
                f"--window-size={HEADER_WIDTH},{HEADER_HEIGHT}",
                f"--force-device-scale-factor={scale}",
                f"--screenshot={png_path.resolve()}",
                f"file://{html_path.resolve()}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def normalize_to_exact_header_size(src_path: Path, dst_path: Path) -> None:
    """AI生成画像（16:9等）をアスペクト比維持の中央クロップで厳密な 1280x670px PNG に変換する。"""
    raw = src_path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    mime = "image/jpeg" if src_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
    html_doc = f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  html, body {{ width: {HEADER_WIDTH}px; height: {HEADER_HEIGHT}px; overflow: hidden; background: #07162E; }}
  img {{ width: 100%; height: 100%; object-fit: cover; object-position: center center; display: block; }}
</style>
</head>
<body><img src="data:{mime};base64,{b64}" alt=""></body>
</html>
"""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_html = Path(tmpdir) / "crop.html"
        tmp_html.write_text(html_doc, encoding="utf-8")
        render_html_to_png(tmp_html, dst_path, scale=1)


def _format_main_copy_html(main_copy: str, highlight: str) -> str:
    """メインコピーをHTML装飾化する（最重要語: 濃紺斜め座布団＋黄〜金グラデ1.5倍 / 「？」: 鮮やかブルー）。"""

    def style_qmarks(text: str) -> str:
        escaped = html.escape(text)
        return re.sub(
            r"([？?])",
            r'<span class="q-mark" data-text="\1">\1</span>',
            escaped,
        )

    if highlight and highlight in main_copy:
        idx = main_copy.index(highlight)
        before = main_copy[:idx]
        after = main_copy[idx + len(highlight) :]
        hero_html = (
            f'<span class="hero-cushion">'
            f'<span class="hero-text" data-text="{html.escape(highlight)}">{html.escape(highlight)}</span>'
            f"</span>"
        )
        return f"{style_qmarks(before)}{hero_html}{style_qmarks(after)}"

    return style_qmarks(main_copy)


def _format_subtitle_html(subtitle: str, sub_keyword: str) -> str:
    """下部サブタイトルをHTML装飾化する（濃紺極太文字＋キーワードのみ黄文字・黒フチ）。"""
    if sub_keyword and sub_keyword in subtitle:
        idx = subtitle.index(sub_keyword)
        before = html.escape(subtitle[:idx])
        kw = html.escape(sub_keyword)
        after = html.escape(subtitle[idx + len(sub_keyword) :])
        return f'{before}<span class="sub-kw" data-text="{kw}">{kw}</span>{after}'
    return html.escape(subtitle)


def _build_sequence_pictogram_svg(kind: str, step_idx: int) -> str:
    """右下動作シークエンス用のブルー系ピクトグラムSVGアイコン（3ステップ遷移）を返す。"""
    # Clean geometric clinical posture icons in luminous sky-blue & white (not stick figures)
    icons: dict[str, tuple[str, str, str]] = {
        "rolling": (
            # Step 1: Supine preparation
            '<rect x="8" y="36" width="44" height="5" rx="2.5" fill="#38BDF8" opacity="0.45"/>'
            '<circle cx="16" cy="27" r="4.5" fill="#E0F2FE"/>'
            '<path d="M22 29 L39 29 L48 33" stroke="#7DD3FC" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
            '<path d="M28 21 C32 16, 38 16, 41 21" stroke="#FACC15" stroke-width="2.5" fill="none" stroke-linecap="round"/>',
            # Step 2: Thoracic-pelvic rotation
            '<rect x="8" y="36" width="44" height="5" rx="2.5" fill="#38BDF8" opacity="0.45"/>'
            '<circle cx="20" cy="22" r="4.5" fill="#E0F2FE"/>'
            '<path d="M24 25 L36 30 L47 26" stroke="#38BDF8" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
            '<path d="M22 14 A12 12 0 0 1 40 18" stroke="#FACC15" stroke-width="2.8" fill="none" stroke-linecap="round"/>'
            '<polygon points="42,20 36,19 40,14" fill="#FACC15"/>',
            # Step 3: Side-lying stabilized
            '<rect x="8" y="36" width="44" height="5" rx="2.5" fill="#38BDF8" opacity="0.45"/>'
            '<circle cx="25" cy="17" r="4.5" fill="#E0F2FE"/>'
            '<path d="M26 22 L33 32 L45 31" stroke="#0EA5E9" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
            '<circle cx="33" cy="31" r="3" fill="#FDE047"/>',
        ),
        "rising": (
            # Step 1: Forward trunk lean
            '<rect x="10" y="34" width="16" height="8" rx="2" fill="#38BDF8" opacity="0.4"/>'
            '<circle cx="28" cy="14" r="4.5" fill="#E0F2FE"/>'
            '<path d="M26 19 L20 31 L33 31 L34 42" stroke="#7DD3FC" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
            '<path d="M35 16 L44 21" stroke="#FACC15" stroke-width="2.6" stroke-linecap="round"/>',
            # Step 2: Seat-off
            '<rect x="10" y="34" width="14" height="8" rx="2" fill="#38BDF8" opacity="0.35"/>'
            '<circle cx="31" cy="12" r="4.5" fill="#E0F2FE"/>'
            '<path d="M30 17 L26 27 L35 30 L34 42" stroke="#38BDF8" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
            '<path d="M40 28 L40 14" stroke="#FACC15" stroke-width="2.8" stroke-linecap="round"/>'
            '<polygon points="40,10 36,16 44,16" fill="#FACC15"/>',
            # Step 3: Upright stance
            '<circle cx="30" cy="10" r="4.5" fill="#E0F2FE"/>'
            '<path d="M30 15 L30 28 L27 42 M30 28 L34 42" stroke="#0EA5E9" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
            '<circle cx="30" cy="27" r="3" fill="#FDE047"/>',
        ),
    }
    default_triplet = (
        '<circle cx="24" cy="14" r="4.5" fill="#E0F2FE"/>'
        '<path d="M24 19 L22 31 L16 41 M22 31 L32 39" stroke="#7DD3FC" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<path d="M34 22 L44 22" stroke="#FACC15" stroke-width="2.6" stroke-linecap="round"/>',
        '<circle cx="28" cy="13" r="4.5" fill="#E0F2FE"/>'
        '<path d="M28 18 L28 30 L24 41 M28 30 L35 40" stroke="#38BDF8" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<circle cx="28" cy="29" r="3.2" fill="#FACC15"/>',
        '<circle cx="32" cy="12" r="4.5" fill="#E0F2FE"/>'
        '<path d="M32 17 L30 29 L22 40 M30 29 L39 40" stroke="#0EA5E9" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<path d="M16 18 L24 14" stroke="#FACC15" stroke-width="2.6" stroke-linecap="round"/>',
    )
    triplet = icons.get(kind, default_triplet)
    body = triplet[step_idx % 3]
    return f'<svg viewBox="0 0 60 48" width="54" height="44" xmlns="http://www.w3.org/2000/svg">{body}</svg>'


def build_hybrid_html(parts: TitleParts, cues: VisualCues, bg_image_path: Path | None) -> str:
    """高精細AI背景＋YouTube医療系サムネイル風CSS高度合成HTMLを構築する（1280x670px）。"""
    if bg_image_path and bg_image_path.exists():
        b64 = base64.b64encode(bg_image_path.read_bytes()).decode("ascii")
        mime = "image/jpeg" if bg_image_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
        bg_layer = f'<img class="bg-photo" src="data:{mime};base64,{b64}" alt="">'
    else:
        # 背景画像未指定時のフォールバック（高密度グラデーション＋医療グリッド）
        bg_layer = '<div class="bg-fallback"></div>'

    badge_html = ""
    if parts.badge:
        badge_html = f"""
        <div class="badge-wrap">
          <svg class="brush-svg" viewBox="0 0 420 96" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">
            <defs>
              <linearGradient id="brushGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#06142E"/>
                <stop offset="55%" stop-color="#0D2754"/>
                <stop offset="100%" stop-color="#143A78"/>
              </linearGradient>
            </defs>
            <path d="M14,16 C65,6 195,10 388,6 L414,22 L398,74 C315,82 140,86 18,82 L4,54 Z"
                  fill="url(#brushGrad)" stroke="#FACC15" stroke-width="3.5"/>
            <path d="M24,84 C140,89 290,85 395,78" stroke="#38BDF8" stroke-width="3" fill="none" opacity="0.85"/>
          </svg>
          <span class="badge-text">{html.escape(parts.badge)}</span>
        </div>
        """

    main_html = _format_main_copy_html(parts.main_copy, parts.highlight)
    sub_html = ""
    if parts.subtitle:
        sub_html = f"""
        <div class="subtitle-wrap">
          <div class="subtitle-ribbon">
            <span class="subtitle-text">{_format_subtitle_html(parts.subtitle, parts.sub_keyword)}</span>
          </div>
        </div>
        """

    seq_items = []
    for i, label in enumerate(cues.sequence_steps):
        svg = _build_sequence_pictogram_svg(cues.sequence_kind, i)
        seq_items.append(
            f'<div class="seq-step">'
            f'  <div class="seq-icon">{svg}</div>'
            f'  <div class="seq-label">{html.escape(label)}</div>'
            f"</div>"
        )
        if i < 2:
            seq_items.append('<div class="seq-arrow">▶</div>')
    seq_html = "".join(seq_items)

    return f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<style>
  * {{
    margin: 0;
    padding: 0;
    box-sizing: border-box;
  }}
  html, body {{
    width: {HEADER_WIDTH}px;
    height: {HEADER_HEIGHT}px;
    overflow: hidden;
    font-family: "Hiragino Kaku Gothic StdN", "Hiragino Sans", "Noto Sans JP", "YuGothic", "Yu Gothic", sans-serif;
    background: #07162E;
    -webkit-font-smoothing: antialiased;
  }}
  .canvas {{
    position: relative;
    width: {HEADER_WIDTH}px;
    height: {HEADER_HEIGHT}px;
    overflow: hidden;
  }}
  .bg-photo {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center center;
    z-index: 1;
  }}
  .bg-fallback {{
    position: absolute;
    inset: 0;
    background:
      radial-gradient(circle at 22% 52%, rgba(14, 165, 233, 0.38) 0%, rgba(7, 22, 46, 0.92) 55%),
      linear-gradient(115deg, #06142B 0%, #0F2D5E 52%, #1D4E89 100%);
    z-index: 1;
  }}
  /* High-impact readability scrim without dulling the 3D CG or clinical photo */
  .scrim {{
    position: absolute;
    inset: 0;
    background:
      linear-gradient(90deg, rgba(5, 16, 36, 0.56) 0%, rgba(5, 16, 36, 0.36) 54%, rgba(5, 16, 36, 0.10) 100%),
      radial-gradient(ellipse at 34% 48%, rgba(4, 14, 34, 0.42) 0%, rgba(4, 14, 34, 0) 68%);
    z-index: 2;
  }}
  /* Top-left yellow speed / concentration lines */
  .speed-lines {{
    position: absolute;
    top: -12px;
    left: -12px;
    width: 440px;
    height: 290px;
    z-index: 3;
    pointer-events: none;
  }}
  /* Subtle frame glow */
  .frame-accent {{
    position: absolute;
    inset: 0;
    box-shadow: inset 0 0 0 6px rgba(10, 29, 61, 0.85), inset 0 0 0 9px rgba(250, 204, 21, 0.55);
    z-index: 9;
    pointer-events: none;
  }}
  /* Main typography container */
  .content {{
    position: relative;
    z-index: 5;
    width: 100%;
    height: 100%;
    padding: 26px 40px 28px 42px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  /* 1. Top Badge: Dark navy brush-stroke + White-to-Yellow gradient bold Gothic */
  .badge-wrap {{
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: fit-content;
    padding: 12px 42px 14px 32px;
    margin-left: 16px;
    transform: rotate(-1.5deg);
    filter: drop-shadow(0 8px 14px rgba(0, 0, 0, 0.55));
  }}
  .brush-svg {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    z-index: 0;
  }}
  .badge-text {{
    position: relative;
    z-index: 1;
    font-size: 40px;
    font-weight: 900;
    letter-spacing: 0.04em;
    line-height: 1.1;
    background: linear-gradient(180deg, #FFFFFF 12%, #FFF394 58%, #FACC15 100%);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
    filter: drop-shadow(0 3px 0 #040E22) drop-shadow(0 6px 10px rgba(0, 0, 0, 0.65));
  }}
  /* 2. Main Copy: Ultra-bold Gothic, slight italic, thick white outline, strong shadow */
  .main-copy-zone {{
    max-width: 820px;
    margin-top: 8px;
    margin-bottom: 10px;
    transform: skewX(-6deg);
  }}
  .main-copy {{
    font-size: 62px;
    font-weight: 900;
    line-height: 1.32;
    letter-spacing: -0.01em;
    color: #0B1F42;
    -webkit-text-stroke: 12px #FFFFFF;
    paint-order: stroke fill;
    filter: drop-shadow(0 8px 0 rgba(5, 16, 36, 0.88)) drop-shadow(0 14px 22px rgba(0, 0, 0, 0.65));
    word-break: keep-all;
  }}
  /* Hero Keyword: Dark navy slanted cushion + 1.45x Yellow-to-Gold gradient text */
  .hero-cushion {{
    display: inline-block;
    vertical-align: middle;
    margin: 2px 10px 6px 6px;
    padding: 4px 24px 8px 22px;
    background: linear-gradient(135deg, #06142E 0%, #0E2B5C 60%, #163E80 100%);
    border: 4px solid #FACC15;
    border-radius: 10px;
    transform: skewX(-6deg) rotate(-1.5deg);
    box-shadow:
      0 10px 0 rgba(4, 12, 28, 0.92),
      0 16px 28px rgba(0, 0, 0, 0.65),
      inset 0 2px 0 rgba(255, 255, 255, 0.35);
    -webkit-text-stroke: 0;
    filter: none;
  }}
  .hero-text {{
    display: inline-block;
    font-size: 90px; /* ~1.45x of 62px */
    font-weight: 900;
    line-height: 1.08;
    letter-spacing: 0.01em;
    background: linear-gradient(180deg, #FFFCE0 0%, #FFE033 42%, #F59E0B 95%);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
    -webkit-text-stroke: 0;
    filter: drop-shadow(0 4px 0 #040E22) drop-shadow(0 8px 12px rgba(0, 0, 0, 0.6));
  }}
  /* Question mark in vivid blue */
  .q-mark {{
    display: inline-block;
    font-size: 1.18em;
    color: #00A8FF;
    -webkit-text-stroke: 12px #FFFFFF;
    paint-order: stroke fill;
    margin-left: 2px;
  }}
  /* 3. Bottom Subtitle: White-to-cream slanted banner + yellow underline + navy bold + yellow/black-stroke keyword */
  .bottom-row {{
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 18px;
  }}
  .subtitle-wrap {{
    flex: 1 1 auto;
    max-width: 810px;
    padding-bottom: 4px;
  }}
  .subtitle-ribbon {{
    display: inline-block;
    background: linear-gradient(95deg, #FFFFFF 0%, #FFFDF2 65%, #FEF9C3 100%);
    padding: 13px 32px 13px 28px;
    transform: skewX(-8deg);
    border-bottom: 8px solid #FACC15;
    border-left: 8px solid #0B2552;
    border-radius: 4px 10px 10px 4px;
    box-shadow: 0 10px 22px rgba(0, 0, 0, 0.52);
  }}
  .subtitle-text {{
    display: inline-block;
    transform: skewX(8deg);
    font-size: 33px;
    font-weight: 900;
    line-height: 1.25;
    color: #0B1F42;
    letter-spacing: 0.01em;
  }}
  .sub-kw {{
    display: inline-block;
    margin: 0 3px;
    color: #FFE135;
    -webkit-text-stroke: 6px #0A0F1C;
    paint-order: stroke fill;
    font-size: 1.08em;
    filter: drop-shadow(0 3px 3px rgba(0, 0, 0, 0.38));
  }}
  /* 4. Bottom-Right Blue Pictogram Motion Sequence Diagram */
  .seq-card {{
    flex: 0 0 auto;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 10px 14px;
    background: linear-gradient(135deg, rgba(6, 22, 50, 0.90) 0%, rgba(12, 42, 88, 0.88) 100%);
    border: 2.5px solid #38BDF8;
    border-radius: 14px;
    box-shadow: 0 10px 24px rgba(0, 0, 0, 0.55), inset 0 1px 0 rgba(186, 230, 253, 0.35);
  }}
  .seq-step {{
    display: flex;
    flex-direction: column;
    align-items: center;
    min-width: 82px;
  }}
  .seq-icon {{
    width: 58px;
    height: 46px;
    display: flex;
    align-items: center;
    justify-content: center;
    background: rgba(14, 165, 233, 0.16);
    border: 1.5px solid rgba(125, 211, 252, 0.45);
    border-radius: 10px;
    margin-bottom: 5px;
  }}
  .seq-label {{
    font-size: 13px;
    font-weight: 800;
    color: #E0F2FE;
    letter-spacing: 0.02em;
    white-space: nowrap;
  }}
  .seq-arrow {{
    font-size: 16px;
    font-weight: 900;
    color: #38BDF8;
    margin-bottom: 16px;
    text-shadow: 0 0 8px rgba(56, 189, 248, 0.8);
  }}
</style>
</head>
<body>
  <div class="canvas">
    {bg_layer}
    <div class="scrim"></div>
    <!-- Top-Left Yellow Speed Lines -->
    <svg class="speed-lines" viewBox="0 0 440 290" xmlns="http://www.w3.org/2000/svg">
      <g fill="#FACC15" opacity="0.92">
        <polygon points="0,0 130,0 18,34"/>
        <polygon points="0,0 215,12 24,52"/>
        <polygon points="0,0 175,68 14,76"/>
        <polygon points="0,0 120,124 8,108"/>
        <polygon points="0,0 74,175 0,148"/>
        <polygon points="0,0 32,225 0,190"/>
      </g>
      <g fill="#FEF08A" opacity="0.85">
        <polygon points="0,0 260,0 110,22"/>
        <polygon points="0,0 230,44 92,48"/>
        <polygon points="0,0 148,96 46,88"/>
      </g>
    </svg>
    <div class="content">
      <div>{badge_html}</div>
      <div class="main-copy-zone">
        <div class="main-copy">{main_html}</div>
      </div>
      <div class="bottom-row">
        {sub_html}
        <div class="seq-card">{seq_html}</div>
      </div>
    </div>
    <div class="frame-accent"></div>
  </div>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# 6. CLI Entry Point
# ---------------------------------------------------------------------------


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="note見出し画像（header.png / 1280x670px）YouTube医療系サムネイル風生成パイプライン",
    )
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--title", help="記事タイトル（記事タイトルと完全一致させること）")
    src.add_argument("--article", type=Path, help="記事Markdownファイルパス（H1タイトルを自動抽出）")

    parser.add_argument(
        "--mode",
        choices=("ai", "hybrid", "prompt-only"),
        default="ai",
        help="生成モード: ai（一括高精細生成）/ hybrid（AI背景＋CSS高度合成）/ prompt-only（プロンプト出力のみ）",
    )
    parser.add_argument("--out", type=Path, default=Path("header.png"), help="出力PNGパス（既定: header.png）")
    parser.add_argument("--bg-image", type=Path, default=None, help="hybridモードで使用する既存の高精細背景画像パス")
    parser.add_argument("--save-prompt", type=Path, default=None, help="生成プロンプトを保存するテキストファイルパス")
    parser.add_argument("--save-html", type=Path, default=None, help="hybridモードのHTMLソース保存パス")
    parser.add_argument(
        "--model",
        default=DEFAULT_AI_MODEL,
        help=f"画像生成AIモデル名（既定: {DEFAULT_AI_MODEL} / 例: {DEFAULT_IMAGEN_MODEL}）",
    )

    # Optional manual overrides
    parser.add_argument("--badge", default="", help="上部バッジ文字列の上書き（例: 【寝返り編】）")
    parser.add_argument("--main", default="", help="メインコピー文字列の上書き")
    parser.add_argument("--highlight", default="", help="1.4〜1.6倍に特大強調する最重要語の上書き")
    parser.add_argument("--subtitle", default="", help="下部サブタイトル文字列の上書き")
    parser.add_argument("--sub-keyword", default="", help="下部サブタイトル内で黄＋黒フチ強調する語の上書き")
    parser.add_argument("--anatomy", default="", help="左3D解剖CGの英語描写の上書き")
    parser.add_argument("--scene", default="", help="右臨床実写（紺色スクラブPT）の英語描写の上書き")
    parser.add_argument("--sequence", default="", help="右下ピクトグラム3ステップ（カンマ区切り、例: 背臥位,回旋,側臥位）")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    full_title = args.title.strip() if args.title else extract_title_from_markdown(args.article)

    parts = parse_title_parts(
        full_title,
        badge=args.badge,
        main_copy=args.main,
        highlight=args.highlight,
        subtitle=args.subtitle,
        sub_keyword=args.sub_keyword,
    )
    cues = infer_visual_cues(
        full_title,
        anatomy_override=args.anatomy,
        scene_override=args.scene,
        sequence_override=args.sequence,
    )

    one_shot_prompt = build_one_shot_prompt(parts, cues)
    hybrid_bg_prompt = build_hybrid_bg_prompt(cues)

    if args.save_prompt:
        args.save_prompt.parent.mkdir(parents=True, exist_ok=True)
        args.save_prompt.write_text(
            "=== ONE-SHOT AI PROMPT (--mode ai / Nano Banana / Imagen 3) ===\n"
            + one_shot_prompt
            + "\n\n=== HYBRID BACKGROUND-ONLY PROMPT (--mode hybrid) ===\n"
            + hybrid_bg_prompt
            + "\n",
            encoding="utf-8",
        )

    if args.mode == "prompt-only":
        print("=== PARSED TITLE STRUCTURE ===")
        print(f"  Full Title : {parts.full_title}")
        print(f"  Badge      : {parts.badge or '(なし)'}")
        print(f"  Main Copy  : {parts.main_copy}")
        print(f"  Hero Word  : {parts.highlight}")
        print(f"  Subtitle   : {parts.subtitle or '(なし)'}")
        print(f"  Sub Keyword: {parts.sub_keyword or '(なし)'}")
        print(f"  Sequence   : {' -> '.join(cues.sequence_steps)}")
        print("\n=== ONE-SHOT AI PROMPT (Imagen 3 / Nano Banana) ===\n")
        print(one_shot_prompt)
        print("\n=== HYBRID BACKGROUND-ONLY PROMPT (ZERO TEXT) ===\n")
        print(hybrid_bg_prompt)
        return 0

    if args.mode == "ai":
        with tempfile.TemporaryDirectory() as tmpdir:
            raw_path = Path(tmpdir) / "raw_ai.png"
            generate_ai_image(one_shot_prompt, raw_path, model=args.model)
            normalize_to_exact_header_size(raw_path, args.out)
        print(f"[OK] AI一括生成 header.png ({HEADER_WIDTH}x{HEADER_HEIGHT}px) を保存しました: {args.out}")
        return 0

    # args.mode == "hybrid"
    bg_path = args.bg_image
    tmp_dir_obj: tempfile.TemporaryDirectory[str] | None = None
    try:
        if bg_path is None:
            tmp_dir_obj = tempfile.TemporaryDirectory()
            bg_path = Path(tmp_dir_obj.name) / "header_bg.png"
            generate_ai_image(hybrid_bg_prompt, bg_path, model=args.model)
        elif not bg_path.exists():
            raise FileNotFoundError(f"指定された背景画像が見つかりません: {bg_path}")

        html_doc = build_hybrid_html(parts, cues, bg_path)
        if args.save_html:
            args.save_html.parent.mkdir(parents=True, exist_ok=True)
            args.save_html.write_text(html_doc, encoding="utf-8")
            render_html_to_png(args.save_html, args.out, scale=1)
        else:
            with tempfile.TemporaryDirectory() as htmp:
                tmp_html = Path(htmp) / "header.html"
                tmp_html.write_text(html_doc, encoding="utf-8")
                render_html_to_png(tmp_html, args.out, scale=1)
        print(f"[OK] ハイブリッド合成 header.png ({HEADER_WIDTH}x{HEADER_HEIGHT}px) を保存しました: {args.out}")
        return 0
    finally:
        if tmp_dir_obj is not None:
            tmp_dir_obj.cleanup()


if __name__ == "__main__":
    sys.exit(main())
