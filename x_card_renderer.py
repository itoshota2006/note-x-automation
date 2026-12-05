#!/usr/bin/env python3
"""
X (Twitter) 16:9 (1200x675px) Clinical Diagram Card Renderer
High-Impact 5-Archetype Standalone Clinical Diagram Architecture:
  1. layout_matrix   : 誤解 vs 正解（左右スプリット型）
  2. layout_hero     : 数値・カットオフ値（ビッグナンバー＋ゲージ型）
  3. layout_flow     : 評価手順・鑑別フロー（☑＋YES/NO診断フローチャート型）
  4. layout_grid     : 危険サイン・リスク管理（⚠ 3大アラート型）
  5. layout_timeline : 運動連鎖・メカニズム（原因→現象→結果 因果ステップ図）

Design Principles:
  - Ultra-concise copy (<= 15-18 chars per block; keywords + numbers only, zero truncation)
  - Subtle dot-grid & geometric editorial background texture (no flat solid slides)
  - Extreme typographic hierarchy (40-46px title, 72-86px big numbers, 24-28px headings, 15-17px micro-tags)

Shared by:
- run_daily_x.py (Night note-intro card & Next Morning / Next Noon clinical pearl cards)
- noon_post_generator.py (Clinical pearl cards + layout history tracking)
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Constants: 5 Distinct Visual Archetypes & 3 Theme Color Palettes (1200x675px)
# ---------------------------------------------------------------------------

CARD_WIDTH = 1200
CARD_HEIGHT = 675
DEFAULT_X_HANDLE = "@pt110pt"

MAX_TITLE_CHARS = 28
MAX_FOCUS_CHARS = 16
MAX_INTERP_CHARS = 22
MAX_TAKEAWAY_CHARS = 28
MAX_ELEMENTS = 3

VALID_LAYOUT_IDS: tuple[str, ...] = (
    "layout_matrix",    # 誤解 vs 正解（左右スプリット型）
    "layout_hero",      # 数値・カットオフ値（ビッグナンバー型）
    "layout_flow",      # 評価手順・鑑別フロー（診断フローチャート型）
    "layout_grid",      # 危険サイン・リスク管理（アラート型）
    "layout_timeline",  # 運動連鎖・メカニズム（因果ステップ図）
)

# Internal labels for logs/email metadata ONLY — NEVER rendered inside the PNG image.
LAYOUT_LABELS: dict[str, str] = {
    "layout_matrix": "誤解 vs 正解（左右スプリット型）",
    "layout_hero": "数値・カットオフ値（ビッグナンバー型）",
    "layout_flow": "評価手順・鑑別フロー（診断フローチャート型）",
    "layout_grid": "危険サイン・リスク管理（アラート型）",
    "layout_timeline": "運動連鎖・メカニズム（因果ステップ図）",
}

PALETTES: dict[str, dict[str, str]] = {
    "musculoskeletal": {
        "id": "musculoskeletal",
        "label": "運動器・バイオメカニクス（ネイビー×オレンジ）",
        "bg": "#F4F6FB",
        "bg_dot": "rgba(16, 42, 76, 0.085)",
        "surface": "#FFFFFF",
        "surface_alt": "#EEF2F9",
        "primary": "#0F294A",
        "primary_mid": "#1D4473",
        "primary_soft": "#E6EEF8",
        "accent": "#EA580C",
        "accent_dark": "#9A3412",
        "accent_soft": "#FFF2E8",
        "accent_text_on_dark": "#FDBA74",
        "badge_bg": "#EA580C",
        "badge_text": "#FFFFFF",
        "neg_bg": "#FEF2F2",
        "neg_border": "#EF4444",
        "neg_strong": "#DC2626",
        "neg_text": "#991B1B",
        "pos_bg": "#ECFDF5",
        "pos_border": "#059669",
        "pos_strong": "#059669",
        "pos_text": "#065F46",
        "warn_bg": "#FFFBEB",
        "warn_border": "#D97706",
        "warn_strong": "#B45309",
        "border": "#CBD5E1",
        "text": "#0F172A",
        "muted": "#475569",
    },
    "pain_neuro": {
        "id": "pain_neuro",
        "label": "疼痛・神経系（ディープグリーン×アンバー）",
        "bg": "#F2F8F5",
        "bg_dot": "rgba(15, 61, 51, 0.085)",
        "surface": "#FFFFFF",
        "surface_alt": "#E9F4EF",
        "primary": "#0D3B31",
        "primary_mid": "#17594A",
        "primary_soft": "#E1F2EC",
        "accent": "#D97706",
        "accent_dark": "#92400E",
        "accent_soft": "#FEF3C7",
        "accent_text_on_dark": "#FDE047",
        "badge_bg": "#D97706",
        "badge_text": "#FFFFFF",
        "neg_bg": "#FEF2F2",
        "neg_border": "#DC2626",
        "neg_strong": "#DC2626",
        "neg_text": "#991B1B",
        "pos_bg": "#ECFDF5",
        "pos_border": "#059669",
        "pos_strong": "#047857",
        "pos_text": "#065F46",
        "warn_bg": "#FFFBEB",
        "warn_border": "#D97706",
        "warn_strong": "#B45309",
        "border": "#C2DBD2",
        "text": "#0F172A",
        "muted": "#475569",
    },
    "eval_reasoning": {
        "id": "eval_reasoning",
        "label": "評価・臨床推論（スレートネイビー×シアン）",
        "bg": "#F3F6FA",
        "bg_dot": "rgba(30, 41, 59, 0.085)",
        "surface": "#FFFFFF",
        "surface_alt": "#EBF0F6",
        "primary": "#162438",
        "primary_mid": "#2A3E59",
        "primary_soft": "#E2EAF4",
        "accent": "#0284C7",
        "accent_dark": "#075985",
        "accent_soft": "#E0F2FE",
        "accent_text_on_dark": "#7DD3FC",
        "badge_bg": "#0284C7",
        "badge_text": "#FFFFFF",
        "neg_bg": "#FEF2F2",
        "neg_border": "#DC2626",
        "neg_strong": "#DC2626",
        "neg_text": "#991B1B",
        "pos_bg": "#ECFDF5",
        "pos_border": "#059669",
        "pos_strong": "#059669",
        "pos_text": "#065F46",
        "warn_bg": "#FFFBEB",
        "warn_border": "#D97706",
        "warn_strong": "#B45309",
        "border": "#CBD5E1",
        "text": "#0F172A",
        "muted": "#475569",
    },
}

# ---------------------------------------------------------------------------
# LLM Summarization Prompt (Ultra-Concise 5-Archetype Clinical Infographic)
# ---------------------------------------------------------------------------

X_CARD_SUMMARY_SYSTEM_PROMPT = """あなたは理学療法の臨床図解アートディレクターです。
提供された臨床記事・知見から、Xのタイムラインで「0.5秒で目が止まる」極限まで文字数を絞ったインフォグラフィック設計JSONを作成してください。

【最重要デザインルール（文字数は従来の半分以下！）】
- 長い説明文は絶対禁止。1ブロックあたり「見出し（15字以内）＋キーワード/数値（18字以内）」の体言止めだけに絞る。
- テキストの途中切れ（「〜で」「〜を」「〜に」「〜し」「〜に対」「…」等）は絶対禁止。
- テーマの性質に最も合うレイアウト `layout_id` を以下5種から1つ選ぶ：
  1. "layout_matrix"   : 誤解 vs 正解（NG行動 vs OK行動の左右スプリット対比）
  2. "layout_hero"     : 数値・カットオフ値（45点、38%、10秒 vs 15秒 等を特大表示するビッグナンバー型）
  3. "layout_flow"     : 評価手順・鑑別フロー（☑チェック＋YES/NO分岐の診断フローチャート型）
  4. "layout_grid"     : 危険サイン・リスク管理（⚠見逃せない3大サインのアラート型）
  5. "layout_timeline" : 運動連鎖・メカニズム（原因→現象→結果の因果ステップ図）

【出力JSONスキーマ（厳守）】
{
  "layout_id": "layout_matrix | layout_hero | layout_flow | layout_grid | layout_timeline",
  "conclusion_title": "24字以内の言い切り見出し（疑問形禁止）",
  "relation_type": "contrast または flow",
  "big_number": "layout_hero時のみ特大表示する数値・基準（例: '45点', '38%', '<60°', '3/4項目'。該当なしは空文字）",
  "big_number_label": "big_numberの短い補足（14字以内。例: '転倒カットオフの目安'）",
  "gauge_pct": 65,
  "elements": [
    {"symbol": "× または ① または ☑", "focus": "15字以内の超短見出し", "interpretation": "18字以内のキーワード/数値/分岐"},
    {"symbol": "◎ または ② または ☑", "focus": "15字以内の超短見出し", "interpretation": "18字以内のキーワード/数値/分岐"},
    {"symbol": "◎ または ③ または ☑", "focus": "15字以内の超短見出し", "interpretation": "18字以内のキーワード/数値/分岐"}
  ],
  "takeaway": "26字以内の現場アクション1文"
}

【絶対禁止事項】
- 「若手」「新人」「初心者」「〇年目」などの経験年数表記は禁止。
- 「〜してください」「〜すべきです」などの強い指示口調は禁止。
- 「CONCLUSION FIRST」「STEP 1」「POINT 1」「1メッセージ強調」等のテンプレート名・英語メタラベル禁止。
- 根拠にない数値や研究結果の捏造禁止。
- JSONオブジェクトのみを出力すること（コードフェンスや解説文なし）。
"""

# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass
class XCardElement:
    focus: str           # 超短見出し (<= 15 chars, complete phrase)
    interpretation: str  # キーワード/数値/分岐 (<= 18 chars, complete phrase)
    symbol: str = ""     # "×", "◎", "①", "②", "③", "☑", "⚠"


@dataclass
class XCardSpec:
    badge: str
    conclusion_title: str                # <= 24 chars, punchy declarative
    elements: list[XCardElement]         # 3 concise elements
    takeaway: str                        # <= 26 chars, 1 crisp line
    relation_type: str = "flow"          # "flow" | "contrast"
    mode: str = "note_intro"             # "note_intro" | "noon_pearl"
    footer_right: str = DEFAULT_X_HANDLE
    layout_id: str = "layout_flow"
    palette_id: str = "eval_reasoning"
    big_number: str = ""                 # Highlight stat for layout_hero (e.g. "45点", "38%")
    big_number_label: str = ""           # Short label under big_number (<= 14 chars)
    gauge_pct: int = 65                  # 10..95 gauge fill for layout_hero
    extra_meta: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Text Cleaning, Validation & Non-Truncating Helpers
# ---------------------------------------------------------------------------

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
URL_RE = re.compile(r"https?://\S+")

# Endings that indicate a broken / mid-sentence fragment
INCOMPLETE_END_RE = re.compile(
    r"(?:[のをにがはでとしやへ、・…,.(\[（【]|"
    r"して|から|ため|ので|つつ|ながら|および|または|により|に対し|に対|において|における|による|について)$"
)

FORBIDDEN_DEV_LABELS: tuple[str, ...] = (
    "CONCLUSION FIRST",
    "1メッセージ強調",
    "結論ファースト型",
    "2軸マトリクス",
    "3ステップ・フロー型",
    "4象限・チェックリスト型",
    "タイムライン・経過型",
    "layout_hero",
    "layout_flow",
    "layout_matrix",
    "layout_grid",
    "layout_timeline",
)

FORBIDDEN_NOON_WORDS: tuple[str, ...] = (
    "note",
    "ノート",
    "記事",
    "リンク",
    "URL",
    "http",
    "続きは",
    "詳しくは",
)


def strip_html(text: str) -> str:
    cleaned = TAG_RE.sub("", text or "")
    cleaned = html.unescape(cleaned)
    return WS_RE.sub(" ", cleaned).strip()


def _strip_prefixes(text: str) -> str:
    s = strip_html(text)
    s = re.sub(r"^[①②③④⑤⑥⑦⑧⑨⑩\d]+[\.．、\)\s]+", "", s)
    s = re.sub(r"^(?:POINT|STEP|Check|CHECK)\s*\d*[:：.\s]*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^[■●▲▼▶▷◆◇・\-]+\s*", "", s)
    s = re.sub(r"^【[^】]{1,14}】\s*", "", s)
    s = re.sub(r"^(?:実は|まず|まずは|なお|一方、|一方で、)\s*", "", s)
    return s.strip()


def _has_incomplete_ending(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return True
    if s.endswith(("...", "…")):
        return True
    return bool(INCOMPLETE_END_RE.search(s))


def _visual_len(text: str) -> float:
    """Visual CJK-equivalent width (ASCII=0.55, full-width=1.0) for accurate Japanese+English sizing."""
    return sum(0.55 if ord(ch) <= 0x7F else 1.0 for ch in (text or ""))


def complete_clinical_phrase(text: str, max_chars: int, fallback: str) -> str:
    """
    Condense text into a crisp, self-contained clinical phrase <= max_chars (visual CJK width)
    without EVER producing mid-sentence truncation or dangling particles.
    """
    s = _strip_prefixes(text)
    s = re.sub(r"[。．!?！？]+$", "", s).strip()
    if not s:
        return fallback

    # Strip parenthetical glosses if over limit
    if _visual_len(s) > max_chars:
        s_no_paren = re.sub(r"（[^）]{2,}）|\([^)]{2,}\)", "", s).strip()
        if 3 <= _visual_len(s_no_paren) <= max_chars and not _has_incomplete_ending(s_no_paren):
            return s_no_paren
        if s_no_paren:
            s = s_no_paren

    # Try splitting into clauses / sentences and pick the cleanest self-contained chunk
    if _visual_len(s) > max_chars:
        chunks = [
            c.strip(" 、，,。．・：:｜|「」『』")
            for c in re.split(r"[。！？!?｜|／/\n]+", s)
            if c.strip()
        ]
        for chunk in chunks:
            if 4 <= _visual_len(chunk) <= max_chars and not _has_incomplete_ending(chunk):
                return chunk

        # Split on comma / colon / middot
        sub_chunks = [
            c.strip(" 、，,：:「」『』")
            for c in re.split(r"[、，,：:]+", s)
            if c.strip()
        ]
        # Prefer the longest clean sub-chunk within budget
        valid_subs = [
            c for c in sub_chunks
            if 4 <= _visual_len(c) <= max_chars and not _has_incomplete_ending(c)
        ]
        if valid_subs:
            return max(valid_subs, key=_visual_len)

        # Try stripping common verbose predicate endings to make it a crisp noun phrase
        compact = re.sub(
            r"(?:することが重要です|することが大切です|が判断の軸になります|が重要です|が有効です|につながります|を確認します|を見極めます|を意識します|を切り分けます|を評価します|を避けます|を防ぎます)$",
            "",
            s,
        ).strip(" 、，,をにがはでと")
        if 4 <= _visual_len(compact) <= max_chars and not _has_incomplete_ending(compact):
            return compact

        # Try stripping common leading context prefixes (e.g. "〇〇における", "〇〇に対する")
        short_lead = re.sub(r"^[^、，,]{2,14}(?:における|に対する|での|による)", "", s).strip()
        if 4 <= _visual_len(short_lead) <= max_chars and not _has_incomplete_ending(short_lead):
            return short_lead

        # Try extracting a clean quoted phrase if present
        quoted = re.findall(r"「([^」]{4,})」", s)
        for q in quoted:
            if _visual_len(q) <= max_chars and not _has_incomplete_ending(q):
                return q

        return fallback

    if _has_incomplete_ending(s):
        trimmed = re.sub(INCOMPLETE_END_RE, "", s).strip(" 、，,")
        if 4 <= _visual_len(trimmed) <= max_chars and not _has_incomplete_ending(trimmed):
            return trimmed
        return fallback

    return s


def _extract_big_number(text: str) -> tuple[str, str, int]:
    """
    Extract a real, prominent clinical number / cutoff / ratio from text
    for the Big Number layout (`layout_hero`), returning (big_number, label, gauge_pct).
    """
    clean = strip_html(URL_RE.sub("", text or ""))
    patterns: list[tuple[re.Pattern[str], str, int]] = [
        # e.g. 45点, 56点満点
        (re.compile(r"(\d{1,3}\s*点)"), "臨床カットオフ目安", 76),
        # e.g. 38%, 90%以上
        (re.compile(r"(\d{1,3}(?:\.\d+)?\s*%)"), "臨床データの指標", 62),
        # e.g. 10秒, 13.5秒, 5秒
        (re.compile(r"(\d{1,2}(?:\.\d+)?\s*秒)"), "時間カットオフ目安", 68),
        # e.g. <60°, 90°, 120度
        (re.compile(r"([<＜>＞]?\s*\d{1,3}\s*[°度])"), "関節角度の目安", 60),
        # e.g. 3/4項目, 4項目, 14項目, 7項目
        (re.compile(r"(\d{1,2}(?:/\d{1,2})?\s*項目)"), "評価・鑑別項目数", 72),
        # e.g. 3か月, 12週, 7日間, 5日目
        (re.compile(r"(\d{1,2}\s*(?:か月|ヶ月|週間?|日間?|日目))"), "経過・再評価の目安", 58),
        # e.g. 1RM, 5回
        (re.compile(r"(\d{1,2}\s*(?:RM|回))"), "負荷・試技の基準", 64),
    ]
    for pat, default_lbl, pct in patterns:
        m = pat.search(clean)
        if m:
            num_str = re.sub(r"\s+", "", m.group(1))
            if len(num_str) <= 8:
                return num_str, default_lbl, pct
    return "3軸", "現場で見るべき指標", 70


def validate_x_card_dict(data: dict[str, Any], *, mode: str = "note_intro") -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["JSONオブジェクトではありません"]

    title = str(data.get("conclusion_title") or "").strip()
    takeaway = str(data.get("takeaway") or "").strip()
    elements = data.get("elements")

    if not title:
        errors.append("conclusion_titleが空です")
    elif len(title) > MAX_TITLE_CHARS + 4:
        errors.append(f"conclusion_titleが長すぎます({len(title)}字)")
    elif _has_incomplete_ending(title):
        errors.append(f"conclusion_titleが途中切れです: {title}")

    if not isinstance(elements, list) or not (2 <= len(elements) <= MAX_ELEMENTS):
        errors.append("elementsは2〜3要素の配列である必要があります")
    else:
        for i, el in enumerate(elements, start=1):
            if not isinstance(el, dict):
                errors.append(f"elements[{i}]がオブジェクトではありません")
                continue
            focus = str(el.get("focus") or "").strip()
            interp = str(el.get("interpretation") or "").strip()
            if not focus or len(focus) > MAX_FOCUS_CHARS + 3 or _has_incomplete_ending(focus):
                errors.append(f"elements[{i}].focus不正: {focus}")
            if not interp or len(interp) > MAX_INTERP_CHARS + 4 or _has_incomplete_ending(interp):
                errors.append(f"elements[{i}].interpretation不正: {interp}")

    if not takeaway:
        errors.append("takeawayが空です")
    elif len(takeaway) > MAX_TAKEAWAY_CHARS + 4:
        errors.append(f"takeawayが長すぎます({len(takeaway)}字)")
    elif _has_incomplete_ending(takeaway):
        errors.append(f"takeawayが途中切れです: {takeaway}")

    joined = " ".join(
        [title, takeaway]
        + [
            f"{e.get('focus', '')} {e.get('interpretation', '')}"
            for e in (elements or [])
            if isinstance(e, dict)
        ]
    )
    for bad in FORBIDDEN_DEV_LABELS:
        if bad.lower() in joined.lower():
            errors.append(f"禁止メタラベル混入: {bad}")
    for exp_word in ("若手", "新人", "初心者", "新卒"):
        if exp_word in joined:
            errors.append(f"経験年数表記混入: {exp_word}")
    if mode == "noon_pearl":
        for bad in FORBIDDEN_NOON_WORDS:
            if bad.lower() in joined.lower():
                errors.append(f"昼用禁止語混入: {bad}")

    return errors


# ---------------------------------------------------------------------------
# Optional LLM Summarizer (Gemini / OpenAI, stdlib only)
# ---------------------------------------------------------------------------


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    if not text:
        return None
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _call_llm_text(system_prompt: str, user_prompt: str) -> str | None:
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not gemini_key and not openai_key:
        return None

    try:
        if gemini_key:
            model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{urllib.parse.quote(model, safe='')}:generateContent"
                f"?key={urllib.parse.quote(gemini_key, safe='')}"
            )
            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.2,
                    "maxOutputTokens": 2048,
                    "responseMimeType": "application/json",
                },
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            return "".join(
                p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")
            ).strip()

        if openai_key:
            model = os.environ.get("OPENAI_MODEL", "gpt-4o").strip() or "gpt-4o"
            url = "https://api.openai.com/v1/chat/completions"
            payload = {
                "model": model,
                "temperature": 0.2,
                "max_tokens": 1024,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {openai_key}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return str(data["choices"][0]["message"]["content"]).strip()
    except Exception as exc:
        print(f"[x_card][llm] Summarization API failed, using offline fallback: {exc}")
        return None
    return None


def summarize_for_x_card_via_llm(
    source_text: str,
    *,
    mode: str = "note_intro",
    preferred_relation: str = "",
    preferred_layout: str = "",
) -> dict[str, Any] | None:
    extra_rules = ""
    if mode == "noon_pearl":
        extra_rules += (
            "\n※これはURLなしの単体完結ポスト画像です。"
            "『note』『ノート』『記事』『URL』『リンク』の語句は絶対に使用しないでください。\n"
        )
    if preferred_layout in VALID_LAYOUT_IDS:
        extra_rules += f'\n※layout_id は可能なら "{preferred_layout}" を採用してください。\n'
    if preferred_relation in ("flow", "contrast"):
        extra_rules += f'\n※relation_type は可能なら "{preferred_relation}" を選んでください。\n'

    base_user_prompt = (
        f"以下の臨床記事・知見データから、文字数を極限まで絞ったインフォグラフィックJSONを作成してください。\n"
        f"{extra_rules}\n"
        f"【元データ】\n{source_text[:6000]}"
    )

    feedback = ""
    for _attempt in range(2):
        prompt = (
            f"{base_user_prompt}\n\n【前回の修正点（必ず解消すること）】\n{feedback}"
            if feedback
            else base_user_prompt
        )
        raw = _call_llm_text(X_CARD_SUMMARY_SYSTEM_PROMPT, prompt)
        if not raw:
            return None
        parsed = _extract_json_object(raw)
        if not parsed:
            feedback = "有効なJSONオブジェクトのみを返してください。"
            continue
        errs = validate_x_card_dict(parsed, mode=mode)
        if not errs:
            return parsed
        feedback = "\n".join(f"- {e}" for e in errs)
    return None


# ---------------------------------------------------------------------------
# Automatic Palette & 5-Archetype Layout Selection + Duplicate Avoidance
# ---------------------------------------------------------------------------


def detect_palette_id(text: str, domain: str = "") -> str:
    clean_domain = re.sub(r"運動器・?NotebookLM文献|NotebookLM文献", "", domain or "").strip()
    combined = f"{clean_domain} {text}".lower()

    pain_neuro_kw = (
        "神経", "脊髄", "脊髄症", "狭窄症", "lss", "csm", "疼痛", "痛み", "しびれ",
        "麻痺", "反射", "レッドフラッグ", "中枢", "脳卒中", "感覚", "神経性", "慢性痛",
        "腰痛", "圧迫骨折", "間欠跛行", "頚椎", "頸椎",
    )
    msk_kw = (
        "バイオメカニクス", "運動器", "骨盤", "股関節", "膝", "tka", "oa", "骨折",
        "大腿骨", "筋力", "筋活動", "重心", "起立", "座位", "回旋", "rom",
        "可動域", "荷重", "離床", "体幹", "筋電図", "床反力", "アライメント", "肩",
        "足関節", "伸展", "屈曲", "後傾", "前傾", "中臀筋", "中殿筋", "腹圧", "tfl",
        "アキレス", "足底", "半月板", "acl", "ハムストリング", "外側上顆", "手根管",
    )
    eval_kw = (
        "評価", "臨床推論", "カットオフ", "mcid", "mdc", "bbs", "tug", "spwt",
        "片脚立位", "検査値", "アルブミン", "crp", "hb", "貧血", "栄養", "glim",
        "測定", "再評価", "質問票", "指標", "スケール", "鑑別", "チェック", "中止基準",
        "測定条件", "テスト",
    )

    dom_l = clean_domain.lower()
    scores = {
        "pain_neuro": sum(2 if k in dom_l else 1 for k in pain_neuro_kw if k in combined),
        "musculoskeletal": sum(2 if k in dom_l else 1 for k in msk_kw if k in combined),
        "eval_reasoning": sum(2 if k in dom_l else 1 for k in eval_kw if k in combined),
    }

    best = max(
        ("eval_reasoning", "pain_neuro", "musculoskeletal"),
        key=lambda k: scores[k],
    )
    if scores[best] == 0:
        return "eval_reasoning"
    return best


def get_recent_layout_ids(*states: dict[str, Any] | None, window: int = 2) -> list[str]:
    collected: list[tuple[str, int, str]] = []
    seq = 0
    for st in states:
        if not st or not isinstance(st, dict):
            continue
        for entry in st.get("history", []):
            lid = entry.get("layout_id")
            if lid in VALID_LAYOUT_IDS:
                date_key = str(entry.get("date") or "")
                collected.append((date_key, seq, str(lid)))
                seq += 1
    collected.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in collected[-window:]]


def select_layout_id(
    text: str,
    *,
    avoid_layouts: list[str] | None = None,
    preferred_layout: str | None = None,
) -> str:
    """
    Match the clinical theme to one of the 5 visually distinct archetypes:
      - layout_matrix   : Misconception vs Correct (NG vs OK split)
      - layout_hero     : Numbers / Cutoffs / Ratios (Big Number + Gauge)
      - layout_flow     : Assessment / Differential Flow (Checkboxes + YES/NO)
      - layout_grid     : Red Flags / Risk Management (Alert 3-sign banner)
      - layout_timeline : Kinetic Chain / Biomechanics / Mechanism (Cause -> Effect)
    """
    avoid_set = {lid for lid in (avoid_layouts or []) if lid in VALID_LAYOUT_IDS}
    if preferred_layout in VALID_LAYOUT_IDS and preferred_layout not in avoid_set:
        return preferred_layout

    t = (text or "").lower()
    scores: dict[str, int] = {lid: 0 for lid in VALID_LAYOUT_IDS}

    # 1. Misconception vs Correct -> layout_matrix (Split NG vs OK)
    for kw in (
        "vs", "誤解", "別物", "違う", "違い", "ではなく", "≠", "使い分け",
        "対比", "決めつけ", "逆効果", "落とし穴", "避ける", "サボる",
    ):
        if kw in t:
            scores["layout_matrix"] += 2

    # 2. Numbers / Cutoffs / Stats -> layout_hero (ONLY when real clinical numbers exist)
    has_real_num = bool(re.search(r"\d{1,3}(?:\.\d+)?\s*(?:点|%|秒|°|度|cm|項目|週|か月|ヶ月|RM|回)", t, re.I))
    if has_real_num:
        scores["layout_hero"] += 4
        for kw in ("カットオフ", "mcid", "mdc", "感度", "特異度", "合格率", "割合", "満点", "基準値", "lsi"):
            if kw in t:
                scores["layout_hero"] += 2
    else:
        scores["layout_hero"] = -5

    # 3. Assessment / Differential Flow -> layout_flow (Diagnostic Flowchart)
    for kw in (
        "鑑別", "手順", "フロー", "クラスター", "テスト", "チェック",
        "slr", "wainner", "wblt", "start back", "spurling", "確認順", "切り分け",
    ):
        if kw in t:
            scores["layout_flow"] += 2

    # 4. Danger Signs / Risk Management -> layout_grid (Alert 3-sign)
    for kw in (
        "危険", "レッドフラッグ", "リスク", "見逃", "悪化", "中止基準", "安全管理",
        "禁忌", "要注意", "crps", "脊髄症", "貧血", "hb低値", "疲労骨折", "圧迫骨折",
        "夜間痛", "高刺激",
    ):
        if kw in t:
            scores["layout_grid"] += 3

    # 5. Biomechanics / Kinetic Chain / Mechanism -> layout_timeline (Causal Step)
    for kw in (
        "運動連鎖", "メカニズム", "動態", "重心", "回旋", "伸展", "屈曲",
        "筋活動", "歩行", "起立", "荷重", "離床", "段階", "windlass", "遠心性",
        "挟み込み", "圧迫ストレス", "代償",
    ):
        if kw in t:
            scores["layout_timeline"] += 2

    ranked = sorted(
        VALID_LAYOUT_IDS,
        key=lambda lid: (scores[lid], -VALID_LAYOUT_IDS.index(lid)),
        reverse=True,
    )
    for lid in ranked:
        if lid not in avoid_set:
            return lid
    return ranked[0]


# ---------------------------------------------------------------------------
# Spec Builders (Structured, Article, & Clinical Pearl)
# ---------------------------------------------------------------------------


def _elements_from_validated_dict(data: dict[str, Any], relation_type: str) -> list[XCardElement]:
    default_syms = ("×", "◎", "◎") if relation_type == "contrast" else ("①", "②", "③")
    out: list[XCardElement] = []
    for idx, item in enumerate((data.get("elements") or [])[:MAX_ELEMENTS]):
        sym = str(item.get("symbol") or default_syms[idx]).strip()
        if sym not in ("×", "◎", "①", "②", "③", "☑", "⚠"):
            sym = default_syms[idx]
        focus = complete_clinical_phrase(
            str(item.get("focus") or ""),
            max_chars=MAX_FOCUS_CHARS,
            fallback=f"確認ポイント{idx + 1}",
        )
        interp = complete_clinical_phrase(
            str(item.get("interpretation") or ""),
            max_chars=MAX_INTERP_CHARS,
            fallback="動作反応を再評価",
        )
        out.append(XCardElement(focus=focus, interpretation=interp, symbol=sym))
    while len(out) < 3:
        idx = len(out)
        out.append(
            XCardElement(
                focus=f"確認軸{idx + 1}",
                interpretation="前後反応で再評価",
                symbol=default_syms[idx],
            )
        )
    return out


def build_x_card_spec_from_structured(
    data: dict[str, Any],
    *,
    badge: str,
    mode: str = "note_intro",
    footer_right: str = DEFAULT_X_HANDLE,
    layout_id: str | None = None,
    palette_id: str | None = None,
    avoid_layouts: list[str] | None = None,
    extra_meta: dict[str, Any] | None = None,
) -> XCardSpec:
    relation_type = str(data.get("relation_type") or "flow").strip().lower()
    if relation_type not in ("flow", "contrast"):
        relation_type = "flow"

    title = complete_clinical_phrase(
        str(data.get("conclusion_title") or ""),
        max_chars=MAX_TITLE_CHARS,
        fallback="臨床判断の3つの確認軸",
    )
    takeaway = complete_clinical_phrase(
        str(data.get("takeaway") or ""),
        max_chars=MAX_TAKEAWAY_CHARS,
        fallback="評価と動作反応をセットで確認",
    )
    elements = _elements_from_validated_dict(data, relation_type)

    combined_text = " ".join([badge, title, takeaway] + [f"{e.focus} {e.interpretation}" for e in elements])
    llm_layout = str(data.get("layout_id") or "").strip()
    preferred = (
        layout_id
        if layout_id in VALID_LAYOUT_IDS
        else (llm_layout if llm_layout in VALID_LAYOUT_IDS else ("layout_matrix" if relation_type == "contrast" else None))
    )
    chosen_layout = select_layout_id(
        combined_text,
        avoid_layouts=avoid_layouts,
        preferred_layout=preferred,
    )
    chosen_palette = (
        palette_id
        if palette_id in PALETTES
        else detect_palette_id(combined_text, domain=badge)
    )

    big_num = str(data.get("big_number") or "").strip()
    big_lbl = str(data.get("big_number_label") or "").strip()
    try:
        gauge_pct = max(12, min(92, int(data.get("gauge_pct") or 65)))
    except (TypeError, ValueError):
        gauge_pct = 65

    if chosen_layout == "layout_hero" and not big_num:
        big_num, big_lbl, gauge_pct = _extract_big_number(combined_text)

    return XCardSpec(
        badge=complete_clinical_phrase(badge, max_chars=14, fallback="臨床メモ"),
        conclusion_title=title,
        elements=elements,
        takeaway=takeaway,
        relation_type="contrast" if chosen_layout == "layout_matrix" else relation_type,
        mode=mode,
        footer_right=footer_right or DEFAULT_X_HANDLE,
        layout_id=chosen_layout,
        palette_id=chosen_palette,
        big_number=big_num[:10],
        big_number_label=complete_clinical_phrase(big_lbl, max_chars=14, fallback="臨床の目安") if big_lbl else "",
        gauge_pct=gauge_pct,
        extra_meta=extra_meta or {},
    )


def build_x_card_spec_from_article(
    art: dict[str, Any],
    *,
    avoid_layouts: list[str] | None = None,
    forced_layout: str | None = None,
    forced_palette: str | None = None,
    use_llm: bool = True,
) -> XCardSpec:
    badge_raw = str(art.get("badge") or "臨床メモ").split("｜")[0]
    badge = complete_clinical_phrase(badge_raw, max_chars=14, fallback="臨床メモ")

    # 1. Pre-curated structured x_card in article dict
    curated = art.get("x_card")
    if isinstance(curated, dict) and not validate_x_card_dict(curated, mode="note_intro"):
        return build_x_card_spec_from_structured(
            curated,
            badge=badge,
            mode="note_intro",
            layout_id=forced_layout,
            palette_id=forced_palette,
            avoid_layouts=avoid_layouts,
            extra_meta={"article_key": art.get("key", ""), "source": "curated"},
        )

    combined = "\n".join(
        filter(
            None,
            [
                f"記事タイトル: {art.get('title', '')}",
                f"核心メッセージ: {strip_html(art.get('header_msg', ''))}",
                f"投稿文: {art.get('post', '')}",
                f"要点1: {strip_html(art.get('box1_title', ''))} / {strip_html(art.get('box1_tag', ''))}",
                f"要点2: {strip_html(art.get('box2_title', ''))} / {strip_html(art.get('box2_tag', ''))}",
                f"臨床推論: {strip_html(art.get('mid_text', ''))}",
                "ステップ:\n"
                + "\n".join(
                    f"- {strip_html(st[1])}: {strip_html(st[2])}"
                    for st in art.get("steps", [])
                    if len(st) >= 3
                ),
            ],
        )
    )

    layout_id = (
        forced_layout
        if forced_layout in VALID_LAYOUT_IDS
        else select_layout_id(combined, avoid_layouts=avoid_layouts)
    )
    palette_id = (
        forced_palette
        if forced_palette in PALETTES
        else detect_palette_id(combined, domain=badge_raw)
    )
    pref_rel = "contrast" if layout_id == "layout_matrix" else "flow"

    # 2. LLM summarization
    if use_llm:
        llm_data = summarize_for_x_card_via_llm(
            combined,
            mode="note_intro",
            preferred_relation=pref_rel,
            preferred_layout=layout_id,
        )
        if llm_data:
            return build_x_card_spec_from_structured(
                llm_data,
                badge=badge,
                mode="note_intro",
                layout_id=forced_layout or layout_id,
                palette_id=palette_id,
                avoid_layouts=avoid_layouts,
                extra_meta={"article_key": art.get("key", ""), "source": "llm"},
            )

    # 3. Deterministic ultra-concise fallback (zero truncation)
    conclusion_title = complete_clinical_phrase(
        art.get("header_msg") or art.get("header_title") or art.get("title", ""),
        max_chars=MAX_TITLE_CHARS,
        fallback="局所と動作を統合して判断する",
    )

    elements: list[XCardElement] = []
    default_syms = ("×", "◎", "◎") if pref_rel == "contrast" else ("①", "②", "③")

    for idx, step in enumerate(art.get("steps", [])[:MAX_ELEMENTS]):
        lbl = complete_clinical_phrase(
            step[1] if len(step) > 1 else "",
            max_chars=MAX_FOCUS_CHARS,
            fallback=f"確認軸{idx + 1}",
        )
        interp = complete_clinical_phrase(
            step[2] if len(step) > 2 else "",
            max_chars=MAX_INTERP_CHARS,
            fallback="動作反応で再評価",
        )
        elements.append(XCardElement(focus=lbl, interpretation=interp, symbol=default_syms[idx]))

    if len(elements) < 3:
        fallback_pairs = [
            (art.get("box1_title", ""), art.get("box1_tag") or art.get("box1_desc", "")),
            (art.get("box2_title", ""), art.get("box2_tag") or art.get("box2_desc", "")),
            ("再評価の軸", art.get("mid_text", "")),
        ]
        for idx, (f_raw, i_raw) in enumerate(fallback_pairs):
            if len(elements) >= 3:
                break
            elements.append(
                XCardElement(
                    focus=complete_clinical_phrase(f_raw, MAX_FOCUS_CHARS, f"確認軸{idx + 1}"),
                    interpretation=complete_clinical_phrase(i_raw, MAX_INTERP_CHARS, "反応を見て負荷調整"),
                    symbol=default_syms[len(elements)],
                )
            )

    takeaway = complete_clinical_phrase(
        art.get("mid_text") or art.get("header_msg") or "局所所見と動作反応をセットで確認",
        max_chars=MAX_TAKEAWAY_CHARS,
        fallback="局所所見と動作反応をセットで確認",
    )

    big_num, big_lbl, gauge_pct = ("", "", 65)
    if layout_id == "layout_hero":
        big_num, big_lbl, gauge_pct = _extract_big_number(combined)

    return XCardSpec(
        badge=badge,
        conclusion_title=conclusion_title,
        elements=elements[:MAX_ELEMENTS],
        takeaway=takeaway,
        relation_type=pref_rel,
        mode="note_intro",
        footer_right=DEFAULT_X_HANDLE,
        layout_id=layout_id,
        palette_id=palette_id,
        big_number=big_num,
        big_number_label=big_lbl,
        gauge_pct=gauge_pct,
        extra_meta={"article_key": art.get("key", ""), "source": "fallback"},
    )


def build_x_card_spec_from_noon(
    *,
    topic: str,
    post: str,
    domain: str = "運動器",
    reference: str = "",
    summary: str = "",
    avoid_layouts: list[str] | None = None,
    forced_layout: str | None = None,
    forced_palette: str | None = None,
    use_llm: bool = True,
) -> XCardSpec:
    """
    Build a standalone ultra-concise 16:9 X card spec for a clinical pearl post.
    Strictly link-free & zero-promotion (no 'note' or URL text anywhere on the card).
    """
    combined = f"領域: {domain}\nトピック: {topic}\n要約: {summary}\n投稿文:\n{post}\n参考: {reference}"
    layout_id = (
        forced_layout
        if forced_layout in VALID_LAYOUT_IDS
        else select_layout_id(combined, avoid_layouts=avoid_layouts)
    )
    palette_id = (
        forced_palette
        if forced_palette in PALETTES
        else detect_palette_id(combined, domain=domain)
    )
    pref_rel = "contrast" if layout_id == "layout_matrix" else "flow"

    clean_badge = complete_clinical_phrase(domain or "臨床メモ", max_chars=14, fallback="臨床メモ")
    for bad in FORBIDDEN_NOON_WORDS:
        clean_badge = re.sub(re.escape(bad), "", clean_badge, flags=re.IGNORECASE).strip()
    if not clean_badge:
        clean_badge = "臨床メモ"

    if use_llm:
        llm_data = summarize_for_x_card_via_llm(
            combined,
            mode="noon_pearl",
            preferred_relation=pref_rel,
            preferred_layout=layout_id,
        )
        if llm_data:
            return build_x_card_spec_from_structured(
                llm_data,
                badge=clean_badge,
                mode="noon_pearl",
                footer_right=DEFAULT_X_HANDLE,
                layout_id=forced_layout or layout_id,
                palette_id=palette_id,
                avoid_layouts=avoid_layouts,
                extra_meta={"source": "llm"},
            )

    # Deterministic ultra-concise fallback (split raw lines BEFORE strip_html so bullets are preserved!)
    raw_post_no_url = URL_RE.sub("", post or "")
    clean_summary = strip_html(summary or "")
    if clean_summary.startswith("記事テーマ『"):
        clean_summary = ""

    bullet_lines = [
        _strip_prefixes(ln)
        for ln in raw_post_no_url.splitlines()
        if ln.strip().startswith(("・", "-", "●", "①", "②", "③"))
    ]
    raw_lines = [
        _strip_prefixes(s)
        for ln in raw_post_no_url.splitlines()
        for s in re.split(r"[。！？!?]+", ln)
        if len(s.strip()) >= 5 and "図解" not in s and "画像" not in s
    ]
    summary_chunks = [
        _strip_prefixes(s)
        for s in re.split(r"[\n。！？!?]+", clean_summary)
        if len(s.strip()) >= 5
    ]

    candidate_phrases = bullet_lines + summary_chunks + raw_lines

    conclusion_title = complete_clinical_phrase(
        topic,
        max_chars=MAX_TITLE_CHARS,
        fallback="臨床で見るべき3つの判断軸",
    )

    if layout_id == "layout_matrix":
        default_syms = ("×", "◎", "◎")
        default_focuses = ("よくある誤解", "現場の正解", "次の一手")
    elif layout_id == "layout_grid":
        default_syms = ("⚠", "⚠", "⚠")
        default_focuses = ("見逃せないサイン①", "見逃せないサイン②", "即確認すべき項目")
    elif layout_id == "layout_flow":
        default_syms = ("☑", "☑", "☑")
        default_focuses = ("確認① 前提チェック", "確認② 鑑別ポイント", "確認③ 負荷・介入")
    elif layout_id == "layout_timeline":
        default_syms = ("①", "②", "③")
        default_focuses = ("原因・起点", "起きる現象", "現場の介入")
    else:
        default_syms = ("①", "②", "③")
        default_focuses = ("見るべき指標", "臨床での意味", "明日の一手")

    elements: list[XCardElement] = []
    for idx in range(MAX_ELEMENTS):
        raw_item = candidate_phrases[idx] if idx < len(candidate_phrases) else topic
        # If bullet has "見出し：内容" or "見出し→内容", split cleanly into focus & interpretation!
        split_m = re.split(r"[：:→]+", raw_item, maxsplit=1)
        if len(split_m) == 2 and len(split_m[0].strip()) >= 3 and len(split_m[1].strip()) >= 3:
            f_txt = complete_clinical_phrase(split_m[0], MAX_FOCUS_CHARS, default_focuses[idx])
            i_txt = complete_clinical_phrase(split_m[1], MAX_INTERP_CHARS, "反応を確認し調整")
        else:
            f_txt = default_focuses[idx]
            i_txt = complete_clinical_phrase(raw_item, MAX_INTERP_CHARS, "条件を揃え反応確認")

        for bad in FORBIDDEN_NOON_WORDS:
            f_txt = re.sub(re.escape(bad), "", f_txt, flags=re.IGNORECASE).strip()
            i_txt = re.sub(re.escape(bad), "", i_txt, flags=re.IGNORECASE).strip()

        elements.append(
            XCardElement(
                focus=f_txt or default_focuses[idx],
                interpretation=i_txt or "条件を揃え反応確認",
                symbol=default_syms[idx],
            )
        )

    takeaway_src = (
        bullet_lines[-1]
        if bullet_lines
        else (summary_chunks[-1] if summary_chunks else (raw_lines[-1] if raw_lines else topic))
    )
    takeaway = complete_clinical_phrase(
        takeaway_src,
        max_chars=MAX_TAKEAWAY_CHARS,
        fallback="評価条件を揃えて反応を再評価",
    )
    for bad in FORBIDDEN_NOON_WORDS:
        takeaway = re.sub(re.escape(bad), "", takeaway, flags=re.IGNORECASE).strip()

    big_num, big_lbl, gauge_pct = ("", "", 65)
    if layout_id == "layout_hero":
        big_num, big_lbl, gauge_pct = _extract_big_number(combined)

    return XCardSpec(
        badge=clean_badge,
        conclusion_title=conclusion_title,
        elements=elements,
        takeaway=takeaway or "評価条件を揃えて反応を再評価",
        relation_type=pref_rel,
        mode="noon_pearl",
        footer_right=DEFAULT_X_HANDLE,
        layout_id=layout_id,
        palette_id=palette_id,
        big_number=big_num,
        big_number_label=big_lbl,
        gauge_pct=gauge_pct,
        extra_meta={"source": "fallback"},
    )


# ---------------------------------------------------------------------------
# 5 Distinct High-Impact 1200x675px (16:9) HTML/CSS Templates
# ---------------------------------------------------------------------------


def _esc(s: str) -> str:
    return html.escape(s or "", quote=True)


def _title_font_size(title: str) -> int:
    n = _visual_len(title)
    if n <= 16:
        return 46
    if n <= 20:
        return 43
    if n <= 24:
        return 39
    return 35


def _big_num_font_size(num_str: str) -> int:
    n = len(num_str)
    if n <= 3:
        return 84
    if n <= 5:
        return 72
    if n <= 7:
        return 60
    return 50


def _render_body_matrix(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    1. 誤解 vs 正解（左右スプリット型）
    Left: Red-accented NG panel | Center: Giant VS/→ circle | Right: Green-accented OK panel
    """
    elems = spec.elements[:MAX_ELEMENTS]
    neg_items = [e for e in elems if e.symbol in ("×", "✕", "✖")]
    pos_items = [e for e in elems if e.symbol not in ("×", "✕", "✖")]
    if not neg_items and elems:
        neg_items = [elems[0]]
        pos_items = elems[1:]
    if not pos_items and len(elems) >= 2:
        pos_items = [elems[-1]]
        neg_items = elems[:-1]

    ng_html = "".join(
        f"""
        <div class="split-item is-ng">
          <div class="split-icon is-ng">×</div>
          <div class="split-txt">
            <div class="split-head">{_esc(el.focus)}</div>
            <div class="split-sub">{_esc(el.interpretation)}</div>
          </div>
        </div>
        """
        for el in neg_items
    )
    ok_html = "".join(
        f"""
        <div class="split-item is-ok">
          <div class="split-icon is-ok">◎</div>
          <div class="split-txt">
            <div class="split-head">{_esc(el.focus)}</div>
            <div class="split-sub">{_esc(el.interpretation)}</div>
          </div>
        </div>
        """
        for el in pos_items
    )

    return f"""
    <div class="split-stage">
      <div class="split-panel panel-ng">
        <div class="panel-header ng-head">
          <span class="pill-tag ng-pill">NG</span>
          <span>よくある誤解・落とし穴</span>
        </div>
        <div class="split-list">{ng_html}</div>
      </div>

      <div class="vs-bridge">
        <div class="vs-circle">VS</div>
        <div class="vs-arrow">→</div>
      </div>

      <div class="split-panel panel-ok">
        <div class="panel-header ok-head">
          <span class="pill-tag ok-pill">OK</span>
          <span>現場で押さえる正解</span>
        </div>
        <div class="split-list">{ok_html}</div>
      </div>
    </div>
    """


def _render_body_hero(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    2. 数値・カットオフ値（ビッグナンバー＋ゲージ型）
    Left ~39%: Giant 72-84px stat + threshold gauge bar
    Right ~61%: 3 concise high-contrast insight rows
    """
    big_num = spec.big_number or "3軸"
    big_lbl = spec.big_number_label or "臨床の目安ライン"
    num_px = _big_num_font_size(big_num)
    pct = max(12, min(92, int(spec.gauge_pct or 65)))

    rows_html = "".join(
        f"""
        <div class="hero-row">
          <div class="hero-idx">0{idx}</div>
          <div class="hero-row-body">
            <div class="hero-row-focus">{_esc(el.focus)}</div>
            <div class="hero-row-interp">{_esc(el.interpretation)}</div>
          </div>
        </div>
        """
        for idx, el in enumerate(spec.elements[:MAX_ELEMENTS], start=1)
    )

    return f"""
    <div class="hero-stage">
      <div class="stat-spotlight">
        <div class="stat-kicker">KEY NUMBER</div>
        <div class="stat-value" style="font-size:{num_px}px;">{_esc(big_num)}</div>
        <div class="stat-label">{_esc(big_lbl)}</div>
        <div class="gauge-wrap">
          <div class="gauge-track">
            <div class="gauge-fill" style="width:{pct}%;"></div>
            <div class="gauge-marker" style="left:{pct}%;"></div>
          </div>
          <div class="gauge-scale">
            <span>LOW</span>
            <span>基準ライン</span>
            <span>HIGH</span>
          </div>
        </div>
      </div>
      <div class="hero-insights">
        {rows_html}
      </div>
    </div>
    """


def _render_body_flow(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    3. 評価手順・鑑別フロー（☑＋YES/NO診断フローチャート型）
    3 structured decision cards connected by bold arrows with ☑ checkboxes and YES/NO pills.
    """
    elems = spec.elements[:MAX_ELEMENTS]
    branch_tags = (
        ("YES", "次へ進む"),
        ("YES", "原因を絞る"),
        ("CHECK", "介入・再評価"),
    )
    nodes: list[str] = []
    for idx, el in enumerate(elems, start=1):
        b_pill, b_hint = branch_tags[idx - 1]
        nodes.append(
            f"""
            <div class="diag-node">
              <div class="diag-top">
                <span class="diag-check">☑</span>
                <span class="diag-num">0{idx}</span>
              </div>
              <div class="diag-focus">{_esc(el.focus)}</div>
              <div class="diag-branch-row">
                <span class="diag-yn {'is-final' if idx == len(elems) else ''}">{b_pill}</span>
                <span class="diag-yn-arrow">↓</span>
                <span class="diag-hint">{b_hint}</span>
              </div>
              <div class="diag-action">{_esc(el.interpretation)}</div>
            </div>
            """
        )
        if idx < len(elems):
            nodes.append('<div class="diag-connector">→</div>')
    return f'<div class="diag-stage">{"".join(nodes)}</div>'


def _render_body_grid(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    4. 危険サイン・リスク管理（⚠ 3大アラート型）
    Top hazard strip + 3 bold alert cards with ⚠ 01/02/03 badges.
    """
    elems = spec.elements[:MAX_ELEMENTS]
    cards = "".join(
        f"""
        <div class="alert-card">
          <div class="alert-badge-row">
            <span class="alert-badge">⚠ 0{idx}</span>
            <span class="alert-tag">見逃し注意</span>
          </div>
          <div class="alert-focus">{_esc(el.focus)}</div>
          <div class="alert-divider"></div>
          <div class="alert-interp">{_esc(el.interpretation)}</div>
        </div>
        """
        for idx, el in enumerate(elems, start=1)
    )
    return f"""
    <div class="alert-stage">
      <div class="alert-ribbon">
        <span class="ribbon-icon">⚠</span>
        <span>臨床で絶対に見逃せない3大チェックサイン</span>
      </div>
      <div class="alert-grid">{cards}</div>
    </div>
    """


def _render_body_timeline(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    5. 運動連鎖・メカニズム（原因 → 現象 → 結果 因果ステップ図）
    Minimal boxes; bold horizontal kinetic track with large directional chevrons.
    """
    elems = spec.elements[:MAX_ELEMENTS]
    stage_labels = ("原因・起点", "起きる現象", "結果・介入")
    parts: list[str] = []
    for idx, el in enumerate(elems, start=1):
        lbl = stage_labels[idx - 1]
        is_last = idx == len(elems)
        parts.append(
            f"""
            <div class="chain-step {'is-result' if is_last else ''}">
              <div class="chain-pill {'is-result' if is_last else ''}">{lbl}</div>
              <div class="chain-focus">{_esc(el.focus)}</div>
              <div class="chain-bar {'is-result' if is_last else ''}"></div>
              <div class="chain-interp">{_esc(el.interpretation)}</div>
            </div>
            """
        )
        if not is_last:
            parts.append('<div class="chain-chevron">▶</div>')
    return f'<div class="chain-stage">{"".join(parts)}</div>'


def build_x_card_html(spec: XCardSpec) -> str:
    p = PALETTES.get(spec.palette_id, PALETTES["eval_reasoning"])
    layout_id = spec.layout_id if spec.layout_id in VALID_LAYOUT_IDS else "layout_flow"

    if layout_id == "layout_matrix":
        body_html = _render_body_matrix(spec, p)
    elif layout_id == "layout_hero":
        body_html = _render_body_hero(spec, p)
    elif layout_id == "layout_grid":
        body_html = _render_body_grid(spec, p)
    elif layout_id == "layout_timeline":
        body_html = _render_body_timeline(spec, p)
    else:
        body_html = _render_body_flow(spec, p)

    title_px = _title_font_size(spec.conclusion_title)
    is_alert = layout_id == "layout_grid"
    top_bar_color = p["neg_strong"] if is_alert else p["accent"]

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {CARD_WIDTH}px;
    height: {CARD_HEIGHT}px;
    overflow: hidden;
  }}
  body {{
    background-color: {p["bg"]};
    background-image:
      radial-gradient({p["bg_dot"]} 1.4px, transparent 1.4px),
      radial-gradient(circle at 92% 10%, {p["accent_soft"]} 0%, transparent 42%),
      radial-gradient(circle at 6% 92%, {p["primary_soft"]} 0%, transparent 44%);
    background-size: 22px 22px, 100% 100%, 100% 100%;
    font-family: "Hiragino Kaku Gothic ProN", "Hiragino Sans", "Noto Sans CJK JP", "Noto Sans JP", "Yu Gothic", sans-serif;
    color: {p["text"]};
    position: relative;
  }}

  /* Top bold editorial accent stripe */
  .top-accent-bar {{
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 9px;
    background: linear-gradient(90deg, {p["primary"]} 0%, {top_bar_color} 100%);
  }}

  .canvas {{
    width: {CARD_WIDTH}px;
    height: {CARD_HEIGHT}px;
    padding: 24px 34px 20px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}

  /* Header */
  .header {{
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .header-meta {{
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .cat-badge {{
    display: inline-flex;
    align-items: center;
    padding: 6px 18px;
    border-radius: 999px;
    background: {top_bar_color};
    color: #FFFFFF;
    font-size: 19px;
    font-weight: 900;
    letter-spacing: 0.04em;
    box-shadow: 0 3px 10px rgba(15, 23, 42, 0.12);
  }}
  .handle {{
    font-size: 20px;
    font-weight: 800;
    color: {p["primary_mid"]};
    letter-spacing: 0.02em;
  }}
  .title {{
    font-size: {title_px}px;
    font-weight: 900;
    line-height: 1.18;
    color: {p["primary"]};
    letter-spacing: -0.02em;
  }}

  /* Main Stage */
  .main-stage {{
    flex: 1;
    display: flex;
    min-height: 0;
  }}

  /* Footer Takeaway Bar */
  .footer-bar {{
    background: {p["primary"]};
    color: #FFFFFF;
    border-radius: 14px;
    padding: 13px 22px;
    display: flex;
    align-items: center;
    gap: 16px;
    box-shadow: 0 6px 18px rgba(15, 23, 42, 0.14);
  }}
  .footer-pill {{
    flex-shrink: 0;
    background: {p["accent"]};
    color: #FFFFFF;
    font-size: 17px;
    font-weight: 900;
    padding: 5px 14px;
    border-radius: 8px;
    letter-spacing: 0.04em;
  }}
  .footer-text {{
    font-size: 23px;
    font-weight: 800;
    color: #FFFFFF;
    line-height: 1.25;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}

  /* =========================================================
     1. layout_matrix: 誤解 vs 正解（左右スプリット型）
     ========================================================= */
  .split-stage {{
    width: 100%;
    display: flex;
    align-items: stretch;
    gap: 0;
  }}
  .split-panel {{
    flex: 1;
    border-radius: 20px;
    padding: 18px 22px;
    display: flex;
    flex-direction: column;
    gap: 14px;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.07);
  }}
  .panel-ng {{
    background: #FFFFFF;
    border: 3px solid {p["neg_border"]};
    background-image: linear-gradient(180deg, {p["neg_bg"]} 0%, #FFFFFF 34%);
  }}
  .panel-ok {{
    background: #FFFFFF;
    border: 3px solid {p["pos_border"]};
    background-image: linear-gradient(180deg, {p["pos_bg"]} 0%, #FFFFFF 34%);
  }}
  .panel-header {{
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 22px;
    font-weight: 900;
  }}
  .ng-head {{ color: {p["neg_text"]}; }}
  .ok-head {{ color: {p["pos_text"]}; }}
  .pill-tag {{
    padding: 4px 14px;
    border-radius: 999px;
    color: #FFFFFF;
    font-size: 18px;
    font-weight: 900;
    letter-spacing: 0.06em;
  }}
  .ng-pill {{ background: {p["neg_strong"]}; }}
  .ok-pill {{ background: {p["pos_strong"]}; }}

  .split-list {{
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 16px;
  }}
  .split-item {{
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 16px 18px;
    border-radius: 14px;
  }}
  .split-item.is-ng {{
    background: {p["neg_bg"]};
    border-left: 6px solid {p["neg_strong"]};
  }}
  .split-item.is-ok {{
    background: {p["pos_bg"]};
    border-left: 6px solid {p["pos_strong"]};
  }}
  .split-icon {{
    width: 48px;
    height: 48px;
    border-radius: 12px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 28px;
    font-weight: 900;
    color: #FFFFFF;
    flex-shrink: 0;
  }}
  .split-icon.is-ng {{ background: {p["neg_strong"]}; }}
  .split-icon.is-ok {{ background: {p["pos_strong"]}; }}
  .split-head {{
    font-size: 24px;
    font-weight: 900;
    color: {p["text"]};
    line-height: 1.25;
  }}
  .split-sub {{
    font-size: 21px;
    font-weight: 700;
    color: {p["muted"]};
    margin-top: 4px;
    line-height: 1.25;
  }}
  .vs-bridge {{
    align-self: center;
    margin: 0 -22px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 4px;
    z-index: 5;
    flex-shrink: 0;
  }}
  .vs-circle {{
    width: 74px;
    height: 74px;
    border-radius: 50%;
    background: {p["primary"]};
    color: #FFFFFF;
    border: 5px solid {p["bg"]};
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 27px;
    font-weight: 900;
    letter-spacing: 0.04em;
    box-shadow: 0 8px 20px rgba(15, 23, 42, 0.25);
  }}
  .vs-arrow {{
    font-size: 26px;
    font-weight: 900;
    color: {p["primary"]};
    background: {p["bg"]};
    border-radius: 999px;
    padding: 0 8px;
    line-height: 1;
  }}

  /* =========================================================
     2. layout_hero: 数値・カットオフ値（ビッグナンバー型）
     ========================================================= */
  .hero-stage {{
    width: 100%;
    display: flex;
    gap: 22px;
    align-items: stretch;
  }}
  .stat-spotlight {{
    width: 39%;
    background: linear-gradient(155deg, {p["primary"]} 0%, {p["primary_mid"]} 100%);
    border-radius: 22px;
    padding: 26px 24px;
    color: #FFFFFF;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    box-shadow: 0 12px 28px rgba(15, 23, 42, 0.22);
    position: relative;
    overflow: hidden;
  }}
  .stat-spotlight::after {{
    content: "";
    position: absolute;
    right: -40px;
    top: -40px;
    width: 150px;
    height: 150px;
    border-radius: 50%;
    background: rgba(255, 255, 255, 0.07);
  }}
  .stat-kicker {{
    font-size: 16px;
    font-weight: 900;
    letter-spacing: 0.14em;
    color: {p["accent_text_on_dark"]};
  }}
  .stat-value {{
    font-weight: 900;
    line-height: 1.05;
    letter-spacing: -0.03em;
    color: #FFFFFF;
    text-shadow: 0 4px 16px rgba(0, 0, 0, 0.22);
  }}
  .stat-label {{
    font-size: 23px;
    font-weight: 800;
    color: rgba(255, 255, 255, 0.92);
  }}
  .gauge-wrap {{
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .gauge-track {{
    height: 16px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.18);
    position: relative;
  }}
  .gauge-fill {{
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, {p["accent_text_on_dark"]} 0%, {p["accent"]} 100%);
  }}
  .gauge-marker {{
    position: absolute;
    top: -5px;
    width: 6px;
    height: 26px;
    border-radius: 3px;
    background: #FFFFFF;
    transform: translateX(-50%);
    box-shadow: 0 2px 6px rgba(0,0,0,0.35);
  }}
  .gauge-scale {{
    display: flex;
    justify-content: space-between;
    font-size: 14px;
    font-weight: 800;
    color: rgba(255, 255, 255, 0.72);
  }}

  .hero-insights {{
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 14px;
  }}
  .hero-row {{
    flex: 1;
    background: #FFFFFF;
    border: 2px solid {p["border"]};
    border-left: 8px solid {p["accent"]};
    border-radius: 16px;
    padding: 16px 22px;
    display: flex;
    align-items: center;
    gap: 18px;
    box-shadow: 0 6px 16px rgba(15, 23, 42, 0.06);
  }}
  .hero-idx {{
    font-size: 32px;
    font-weight: 900;
    color: {p["accent"]};
    line-height: 1;
    min-width: 48px;
  }}
  .hero-row-focus {{
    font-size: 25px;
    font-weight: 900;
    color: {p["primary"]};
    line-height: 1.2;
  }}
  .hero-row-interp {{
    font-size: 21px;
    font-weight: 700;
    color: {p["muted"]};
    margin-top: 4px;
    line-height: 1.25;
  }}

  /* =========================================================
     3. layout_flow: 評価手順・鑑別フロー（診断フローチャート型）
     ========================================================= */
  .diag-stage {{
    width: 100%;
    display: flex;
    align-items: stretch;
    gap: 12px;
  }}
  .diag-node {{
    flex: 1;
    background: #FFFFFF;
    border: 2.5px solid {p["border"]};
    border-top: 8px solid {p["primary"]};
    border-radius: 18px;
    padding: 20px 20px 18px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    box-shadow: 0 8px 20px rgba(15, 23, 42, 0.07);
  }}
  .diag-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .diag-check {{
    font-size: 34px;
    font-weight: 900;
    color: {p["accent"]};
    line-height: 1;
  }}
  .diag-num {{
    font-size: 20px;
    font-weight: 900;
    color: {p["primary_mid"]};
    background: {p["primary_soft"]};
    padding: 4px 12px;
    border-radius: 999px;
  }}
  .diag-focus {{
    font-size: 26px;
    font-weight: 900;
    color: {p["primary"]};
    line-height: 1.25;
    margin: 10px 0;
  }}
  .diag-branch-row {{
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 8px;
  }}
  .diag-yn {{
    background: {p["pos_strong"]};
    color: #FFFFFF;
    font-size: 15px;
    font-weight: 900;
    padding: 4px 11px;
    border-radius: 6px;
    letter-spacing: 0.05em;
  }}
  .diag-yn.is-final {{
    background: {p["accent"]};
  }}
  .diag-yn-arrow {{
    font-size: 20px;
    font-weight: 900;
    color: {p["accent"]};
  }}
  .diag-hint {{
    font-size: 16px;
    font-weight: 800;
    color: {p["muted"]};
  }}
  .diag-action {{
    background: {p["surface_alt"]};
    border-radius: 12px;
    padding: 14px 14px;
    font-size: 22px;
    font-weight: 800;
    color: {p["text"]};
    line-height: 1.28;
  }}
  .diag-connector {{
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 36px;
    font-weight: 900;
    color: {p["accent"]};
    flex-shrink: 0;
  }}

  /* =========================================================
     4. layout_grid: 危険サイン・リスク管理（⚠ 3大アラート型）
     ========================================================= */
  .alert-stage {{
    width: 100%;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .alert-ribbon {{
    background: linear-gradient(90deg, {p["neg_strong"]} 0%, {p["warn_strong"]} 100%);
    color: #FFFFFF;
    border-radius: 12px;
    padding: 10px 20px;
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 21px;
    font-weight: 900;
    letter-spacing: 0.03em;
    box-shadow: 0 5px 14px rgba(220, 38, 38, 0.22);
  }}
  .ribbon-icon {{
    font-size: 24px;
  }}
  .alert-grid {{
    flex: 1;
    display: flex;
    gap: 18px;
  }}
  .alert-card {{
    flex: 1;
    background: #FFFFFF;
    border: 2.5px solid {p["neg_border"]};
    border-top: 8px solid {p["neg_strong"]};
    border-radius: 18px;
    padding: 20px 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    box-shadow: 0 8px 20px rgba(220, 38, 38, 0.08);
  }}
  .alert-badge-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .alert-badge {{
    background: {p["neg_strong"]};
    color: #FFFFFF;
    font-size: 20px;
    font-weight: 900;
    padding: 5px 14px;
    border-radius: 10px;
  }}
  .alert-tag {{
    background: {p["warn_bg"]};
    color: {p["warn_strong"]};
    border: 1.5px solid {p["warn_border"]};
    font-size: 15px;
    font-weight: 900;
    padding: 4px 10px;
    border-radius: 999px;
  }}
  .alert-focus {{
    font-size: 27px;
    font-weight: 900;
    color: {p["neg_text"]};
    line-height: 1.25;
  }}
  .alert-divider {{
    height: 2px;
    background: {p["neg_bg"]};
  }}
  .alert-interp {{
    font-size: 22px;
    font-weight: 800;
    color: {p["text"]};
    background: {p["neg_bg"]};
    padding: 12px 14px;
    border-radius: 10px;
    line-height: 1.28;
  }}

  /* =========================================================
     5. layout_timeline: 運動連鎖・メカニズム（因果ステップ図）
     ========================================================= */
  .chain-stage {{
    width: 100%;
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 12px 6px;
  }}
  .chain-step {{
    flex: 1;
    height: 100%;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: flex-start;
    padding: 24px 22px;
    border-radius: 20px;
    background: rgba(255, 255, 255, 0.86);
    border-left: 8px solid {p["primary"]};
    box-shadow: 0 6px 18px rgba(15, 23, 42, 0.05);
    gap: 16px;
  }}
  .chain-step.is-result {{
    background: linear-gradient(155deg, {p["accent_soft"]} 0%, #FFFFFF 100%);
    border-left: 8px solid {p["accent"]};
    box-shadow: 0 10px 24px rgba(234, 88, 12, 0.12);
  }}
  .chain-pill {{
    background: {p["primary"]};
    color: #FFFFFF;
    font-size: 17px;
    font-weight: 900;
    padding: 6px 16px;
    border-radius: 999px;
    letter-spacing: 0.05em;
  }}
  .chain-pill.is-result {{
    background: {p["accent"]};
  }}
  .chain-focus {{
    font-size: 30px;
    font-weight: 900;
    color: {p["primary"]};
    line-height: 1.22;
  }}
  .chain-bar {{
    width: 56px;
    height: 6px;
    border-radius: 999px;
    background: {p["primary_mid"]};
  }}
  .chain-bar.is-result {{
    background: {p["accent"]};
  }}
  .chain-interp {{
    font-size: 22px;
    font-weight: 800;
    color: {p["muted"]};
    line-height: 1.3;
  }}
  .chain-chevron {{
    font-size: 46px;
    font-weight: 900;
    color: {p["accent"]};
    flex-shrink: 0;
    text-shadow: 0 3px 8px rgba(15, 23, 42, 0.12);
  }}
</style>
</head>
<body>
  <div class="top-accent-bar"></div>
  <div class="canvas">
    <div class="header">
      <div class="header-meta">
        <span class="cat-badge">{_esc(spec.badge)}</span>
        <span class="handle">{_esc(spec.footer_right)}</span>
      </div>
      <div class="title">{_esc(spec.conclusion_title)}</div>
    </div>

    <div class="main-stage">
      {body_html}
    </div>

    <div class="footer-bar">
      <span class="footer-pill">明日の一手</span>
      <span class="footer-text">{_esc(spec.takeaway)}</span>
    </div>
  </div>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Headless Chrome Renderer (1200x675px @ 2x)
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
    raise RuntimeError("Chrome binary not found")


def render_x_card_png(html_path: Path, png_path: Path) -> None:
    chrome = find_chrome()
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
                f"--window-size={CARD_WIDTH},{CARD_HEIGHT}",
                "--force-device-scale-factor=2",
                f"--screenshot={png_path}",
                f"file://{html_path.resolve()}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def generate_x_card_files(
    spec: XCardSpec,
    html_path: Path,
    png_path: Path,
    *,
    render: bool = True,
) -> dict[str, str]:
    html_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(build_x_card_html(spec), encoding="utf-8")
    if render:
        render_x_card_png(html_path, png_path)
    return {
        "layout_id": spec.layout_id,
        "layout_label": LAYOUT_LABELS[spec.layout_id],
        "palette_id": spec.palette_id,
        "palette_label": PALETTES[spec.palette_id]["label"],
        "html_path": str(html_path),
        "png_path": str(png_path),
    }


# ---------------------------------------------------------------------------
# Google Flow (Image-to-Video / Veo 3.1 Lite) Recommendation & Prompt Builder
# ---------------------------------------------------------------------------

GOOGLE_FLOW_VERDICT_YES = "🎬 動画化おすすめ：YES（優先度：高）"
GOOGLE_FLOW_VERDICT_NO = "NO（静止画推奨）"
GOOGLE_FLOW_SETTINGS_RECOMMENDED = "Veo 3.1 Lite / 720p / 8秒 / 同時生成x1（10クレジット）"
GOOGLE_FLOW_TEXT_LOCK_SUFFIX = (
    "Keep all text sharp, static, and completely readable. No dialogue. No music."
)

_NON_MSK_STATIC_THEMES = (
    "検査値", "栄養評価", "低栄養", "アルブミン", "alb", "crp", "hb低値", "貧血",
    "心エコー", "血液検査", "バイオマーカー",
)

_MSK_MOTION_KEYWORDS_JP = (
    "関節運動", "関節モーメント", "運動連鎖", "キネマティクス", "バイオメカニクス",
    "筋収縮", "遠心性", "求心性", "等尺性", "筋活動", "筋電図", "同時収縮",
    "モーターコントロール", "筋出力", "腱板", "外転筋", "大腿四頭筋", "体幹筋",
    "重心", "重心移動", "床反力", "ベクトル", "荷重", "体重移動",
    "歩行", "歩容", "立脚", "遊脚", "踵接地", "蹴り出し", "歩幅",
    "起立動作", "立ち上がり", "離殿", "着座", "階段", "スクワット", "片脚立位",
    "リーチ", "姿勢制御", "骨盤動態", "骨盤前傾", "骨盤後傾",
    "屈曲", "伸展", "外転", "内転", "内旋", "外旋", "回旋", "背屈", "底屈",
    "内反", "外反", "挙上", "下制", "上方回旋", "下方回旋", "滑り", "転がり",
    "代償動作", "症状修正", "肩甲骨", "胸椎伸展", "可動域",
)

_MSK_MOTION_ABBREV_RE = re.compile(
    r"\b(?:com|cop|grf|emg|rom|ssmp|tug)\b",
    re.IGNORECASE,
)

_CAUSAL_COMPARE_KEYWORDS = (
    "×", "◎", "before", "after", "ビフォー", "アフター", "比較", "対比",
    "代償", "悪循環", "改善", "修正", "変化", "移行", "推移", "前後反応",
    "負荷調整", "増やす", "減らす", "因果",
)

_GOOGLE_FLOW_PROMPT_SYSTEM = """You write ultra-concise Image-to-Video motion prompts for Google Flow (Veo 3.1 Lite) where a 16:9 Japanese clinical diagram PNG is already loaded as the Start Frame.

STRICT RULES:
1. Do NOT describe the image, layout, background, colors, or Japanese text content. The image is already given as the Start Frame.
2. Write ONLY 1 to 2 short English sentences describing subtle, clean motion-graphics animation (e.g., gentle glow along directional arrows, sequential card highlights, smooth pulse on contrast markers, soft light sweep across the bottom takeaway bar).
3. Keep the camera locked-off and static (no zooming, panning, or rotating) so text never warps.
4. Output ONLY the 1-2 English motion sentences (do NOT include the fixed ending sentence; it will be appended automatically)."""


@dataclass
class GoogleFlowRecommendation:
    recommend: bool
    verdict_label: str
    reasons: list[str]
    matched_criteria: list[int]
    image_filename: str
    settings_recommended: str = GOOGLE_FLOW_SETTINGS_RECOMMENDED
    english_prompt: str = ""


def _collect_spec_text(spec: XCardSpec | None) -> str:
    if spec is None:
        return ""
    parts = [spec.badge, spec.conclusion_title, spec.takeaway, spec.big_number, spec.big_number_label]
    for el in spec.elements:
        parts.extend([el.symbol, el.focus, el.interpretation])
    return " ".join(p for p in parts if p)


def _fallback_google_flow_motion(
    layout_id: str,
    relation_type: str,
    has_msk_motion: bool,
) -> str:
    if layout_id == "layout_matrix" or relation_type == "contrast":
        return (
            "Clean locked-off motion graphics animation: gently pulse the left NG panel, "
            "glide a subtle glow across the central VS badge from left to right to illuminate "
            "the right OK panel, and finish with a soft light sweep along the bottom bar."
        )
    if layout_id == "layout_hero":
        return (
            "Subtle locked-off motion graphics animation: softly illuminate the left spotlight number "
            "and smoothly sweep light along the gauge bar, then highlight the three right insight rows "
            "in sequence, ending with a gentle glow on the bottom bar."
        )
    if layout_id == "layout_grid":
        return (
            "Calm locked-off alert motion graphics animation: gently shimmer the top warning ribbon, "
            "then subtly pulse the three alert badges from left to right, finishing with a soft highlight "
            "across the bottom bar."
        )
    if layout_id in ("layout_flow", "layout_timeline"):
        if has_msk_motion:
            return (
                "Smooth locked-off sequential motion graphics animation: gently illuminate each stage "
                "from left to right as subtle directional light pulses travel along the connecting "
                "arrows, ending with a soft highlight sweep across the bottom bar."
            )
        return (
            "Calm locked-off step-by-step motion graphics animation: softly highlight each diagnostic "
            "card in order from left to right while subtle glowing cues flow across the connecting "
            "arrows, finishing with a gentle pulse on the bottom bar."
        )
    return (
        "Subtle locked-off editorial motion graphics animation: gently illuminate the cards "
        "in sequence from left to right with soft border glows, finishing with a smooth shimmer "
        "across the bottom bar."
    )


def _normalize_flow_english_prompt(motion_text: str) -> str:
    cleaned = WS_RE.sub(" ", (motion_text or "").strip().strip("\"'`"))
    cleaned = re.sub(
        r"Keep all text sharp,?\s*static,?\s*and completely readable\.?\s*No dialogue\.?\s*No music\.?",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()
    if cleaned and cleaned[-1] not in ".!?":
        cleaned += "."
    if not cleaned:
        return GOOGLE_FLOW_TEXT_LOCK_SUFFIX
    return f"{cleaned} {GOOGLE_FLOW_TEXT_LOCK_SUFFIX}"


def _generate_google_flow_english_prompt(
    *,
    spec: XCardSpec | None,
    title: str,
    reasons: list[str],
    has_msk_motion: bool,
    use_llm: bool = True,
) -> str:
    layout_id = spec.layout_id if spec else "layout_flow"
    relation_type = spec.relation_type if spec else "flow"

    if use_llm:
        user_prompt = (
            f"Layout pattern: {layout_id} (relation: {relation_type})\n"
            f"Clinical theme (for motion pacing context only — do NOT describe text or image): {title}\n"
            f"Animation focus reasons: {', '.join(reasons)}\n"
            "Write 1-2 short English sentences giving ONLY subtle motion-graphics movement instructions "
            "from the static Start Frame."
        )
        raw = _call_llm_text(_GOOGLE_FLOW_PROMPT_SYSTEM, user_prompt)
        if raw:
            candidate = WS_RE.sub(" ", raw.strip().strip("\"'`"))
            has_jp = bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", candidate))
            starts_descriptive = bool(
                re.match(r"^(?:a|an|the|this)\s+(?:diagram|infographic|image|card|chart|slide)\b", candidate, re.I)
            )
            if candidate and not has_jp and not starts_descriptive and 25 <= len(candidate) <= 320:
                return _normalize_flow_english_prompt(candidate)

    fallback = _fallback_google_flow_motion(layout_id, relation_type, has_msk_motion)
    return _normalize_flow_english_prompt(fallback)


def evaluate_google_flow_recommendation(
    *,
    image_filename: str,
    spec: XCardSpec | None = None,
    title: str = "",
    post_text: str = "",
    is_paid_article: bool = False,
    domain: str = "",
    extra_text: str = "",
    use_llm: bool = True,
) -> GoogleFlowRecommendation:
    spec_text = _collect_spec_text(spec)
    combined_raw = " ".join(p for p in (title, post_text, domain, extra_text, spec_text) if p)
    combined = URL_RE.sub("", combined_raw)
    combined_lower = combined.lower()

    matched_criteria: list[int] = []
    reasons: list[str] = []

    if is_paid_article:
        matched_criteria.append(1)
        reasons.append("有料note記事（または有料エリア誘導メイン記事）")

    theme_head = URL_RE.sub(
        "",
        " ".join(p for p in (title, domain, spec.conclusion_title if spec else "") if p),
    ).lower()
    is_non_msk_static = any(kw in theme_head for kw in _NON_MSK_STATIC_THEMES)
    has_msk_motion = (not is_non_msk_static) and (
        any(kw in combined_lower for kw in _MSK_MOTION_KEYWORDS_JP)
        or bool(_MSK_MOTION_ABBREV_RE.search(combined))
    )
    if has_msk_motion:
        matched_criteria.append(2)
        reasons.append("関節運動・筋収縮・重心移動など動きや変化が鍵の運動器テーマ")

    has_contrast_diagram = False
    if spec is not None:
        symbols = {el.symbol for el in spec.elements}
        if spec.layout_id == "layout_matrix" or spec.relation_type == "contrast":
            has_contrast_diagram = True
        elif "×" in symbols and "◎" in symbols:
            has_contrast_diagram = True
        elif spec.layout_id in ("layout_flow", "layout_timeline"):
            causal_hits = sum(1 for kw in _CAUSAL_COMPARE_KEYWORDS if kw in spec_text.lower())
            if causal_hits >= 1 or spec_text.count("→") >= 1:
                has_contrast_diagram = True

    if has_contrast_diagram:
        matched_criteria.append(3)
        reasons.append("3層図解（×・◎・→）で因果関係・ビフォーアフター比較を提示")

    recommend = bool(matched_criteria)
    if recommend:
        prompt = _generate_google_flow_english_prompt(
            spec=spec,
            title=title or (spec.conclusion_title if spec else ""),
            reasons=reasons,
            has_msk_motion=has_msk_motion,
            use_llm=use_llm,
        )
        return GoogleFlowRecommendation(
            recommend=True,
            verdict_label=GOOGLE_FLOW_VERDICT_YES,
            reasons=reasons,
            matched_criteria=matched_criteria,
            image_filename=image_filename,
            settings_recommended=GOOGLE_FLOW_SETTINGS_RECOMMENDED,
            english_prompt=prompt,
        )

    return GoogleFlowRecommendation(
        recommend=False,
        verdict_label=GOOGLE_FLOW_VERDICT_NO,
        reasons=["無料・静的知識整理が中心のため静止画での視認性を優先"],
        matched_criteria=[],
        image_filename=image_filename,
        settings_recommended=GOOGLE_FLOW_SETTINGS_RECOMMENDED,
        english_prompt="",
    )


def format_google_flow_section(
    slot_items: list[tuple[str, GoogleFlowRecommendation]],
) -> str:
    lines = [
        "============================================================",
        "【Google Flow動画化判定】",
        "============================================================",
    ]
    for slot_label, rec in slot_items:
        lines.append(f"■ {slot_label}（{rec.image_filename}）")
        lines.append(f"判定：{rec.verdict_label}")
        if rec.reasons:
            lines.append(f"根拠：{' ／ '.join(rec.reasons)}")
        if rec.recommend:
            lines.append(f"- 対象画像ファイル名：{rec.image_filename}")
            lines.append(f"- Google Flow設定推奨：{rec.settings_recommended}")
            lines.append("- コピペ用英語プロンプト：")
            lines.append(rec.english_prompt)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a 16:9 X clinical diagram card.")
    parser.add_argument("--layout", choices=VALID_LAYOUT_IDS, default=None, help="Force a specific layout_id")
    parser.add_argument("--palette", choices=tuple(PALETTES.keys()), default=None, help="Force a specific palette_id")
    parser.add_argument("--mode", choices=("note_intro", "noon_pearl"), default="note_intro")
    parser.add_argument("--spec-json", default=None, help="Path to a structured JSON spec file")
    parser.add_argument("--badge", default="臨床の視点")
    parser.add_argument("--topic", default="LSS歩行評価：歩ける距離と日常歩数のズレ")
    parser.add_argument(
        "--post",
        default=(
            "リハ室で500m歩けても、自宅の歩数が伸びないケースは珍しくありません。\n\n"
            "・SPWTの条件を統一\n"
            "・歩行直後の脚痛と回復時間\n"
            "・7日間の歩数ログで生活障壁を特定\n\n"
            "切り分けの全体像は図解にまとめました。"
        ),
    )
    parser.add_argument("--domain", default="疼痛・神経系")
    parser.add_argument("--out-html", default="x_card_test.html")
    parser.add_argument("--out-png", default="x_card_test.png")
    args = parser.parse_args()

    if args.spec_json:
        raw = json.loads(Path(args.spec_json).read_text(encoding="utf-8"))
        spec = build_x_card_spec_from_structured(
            raw,
            badge=raw.get("badge") or args.badge,
            mode=args.mode,
            layout_id=args.layout,
            palette_id=args.palette,
        )
    else:
        spec = build_x_card_spec_from_noon(
            topic=args.topic,
            post=args.post,
            domain=args.domain,
            forced_layout=args.layout,
            forced_palette=args.palette,
        )
        spec.mode = args.mode

    info = generate_x_card_files(spec, Path(args.out_html), Path(args.out_png), render=True)
    print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
