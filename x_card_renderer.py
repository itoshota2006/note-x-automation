#!/usr/bin/env python3
"""
X (Twitter) 16:9 (1200x675px) High-Impact Clinical Diagram Card Renderer
Thumb-Stopping Dark-Navy Editorial Architecture (5 Visual Archetypes):
  1. layout_matrix   : 誤解 vs 正解（左右2対2スプリット＋大型SVG対比＋右側アクセント全塗り）
  2. layout_hero     : ビッグナンバー型（割合ドーナツ/棒グラフSVG vs カットオフ曲線ゲージSVG）
  3. layout_flow     : 評価手順・鑑別フロー（大型診断ルートSVG＋右端ゴール塗りつぶし）
  4. layout_grid     : 危険サイン・リスク管理（大型アラート波形SVG＋最重要カード強調）
  5. layout_timeline : 運動連鎖・メカニズム（STEP1原因→STEP2問題/代償→STEP3正解＋大型メカニズムSVG）

Design Principles:
  - High-contrast dark navy canvas (#0F172A), NO bottom takeaway footer bar (maximized breathing room)
  - Thumbnail-grade bold hook title (12-16 chars, 52-58px extra-bold gothic, accent-highlighted keyword)
  - Hero inline SVG diagram occupying 25-35% of card area in every layout
  - Visual hierarchy via selective full-color fill: neutral dark-slate cards vs vivid accent-filled goal/correct card
  - Extreme text economy (focus <= 9 fullwidth chars @ 28-32px, interp <= 18 fullwidth chars @ 22-24px+)
  - Zero fixed fallback boilerplate; strict structured JSON validation & auto-regeneration

Shared by:
- run_daily_x.py (Night note-intro card & Next Morning / Next Noon clinical pearl cards)
- noon_post_generator.py (Clinical pearl cards + layout history tracking)
"""

from __future__ import annotations

import argparse
import html
import json
import math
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
# Constants: 5 Distinct Visual Archetypes & 3 Dark-Mode High-Contrast Palettes
# ---------------------------------------------------------------------------

CARD_WIDTH = 1200
CARD_HEIGHT = 675
DEFAULT_X_HANDLE = "@pt110pt"

MAX_TITLE_CHARS = 16
MAX_FOCUS_CHARS = 9
MAX_INTERP_CHARS = 18
MAX_HEADER_CHARS = 10
MAX_LABEL_CHARS = 7
MAX_ELEMENTS = 3
MATRIX_ELEMENTS = 4

VALID_LAYOUT_IDS: tuple[str, ...] = (
    "layout_matrix",    # 誤解 vs 正解（左右2対2スプリット型）
    "layout_hero",      # 数値・割合／カットオフ値（ビッグナンバー型）
    "layout_flow",      # 評価手順・鑑別フロー（診断フローチャート型）
    "layout_grid",      # 危険サイン・リスク管理（アラート型）
    "layout_timeline",  # 運動連鎖・メカニズム（原因→代償→正解 因果ステップ図）
)

VALID_VISUAL_MOTIFS: tuple[str, ...] = (
    "posture",
    "emg",
    "joint",
    "balance",
    "alert",
    "metric",
)

# Internal labels for logs/email metadata ONLY — NEVER rendered inside the PNG image.
LAYOUT_LABELS: dict[str, str] = {
    "layout_matrix": "誤解 vs 正解（左右2対2スプリット型）",
    "layout_hero": "数値・割合／カットオフ（ビッグナンバー型）",
    "layout_flow": "評価手順・鑑別フロー（診断フローチャート型）",
    "layout_grid": "危険サイン・リスク管理（アラート型）",
    "layout_timeline": "運動連鎖・メカニズム（原因→代償→正解ステップ図）",
}

PALETTES: dict[str, dict[str, str]] = {
    "musculoskeletal": {
        "id": "musculoskeletal",
        "label": "運動器・バイオメカニクス（ダークネイビー×ビビッドオレンジ）",
        "bg": "#0F172A",
        "bg_glow_1": "rgba(249, 115, 22, 0.14)",
        "bg_glow_2": "rgba(56, 189, 248, 0.08)",
        "surface": "#1E293B",
        "surface_alt": "#162033",
        "border": "#334155",
        "accent": "#F97316",
        "accent_bright": "#FB923C",
        "accent_deep": "#EA580C",
        "accent_soft": "rgba(249, 115, 22, 0.16)",
        "hero_grad": "linear-gradient(145deg, #EA580C 0%, #F97316 55%, #FB923C 100%)",
        "hero_shadow": "rgba(249, 115, 22, 0.36)",
        "secondary": "#38BDF8",
        "neg_bg": "#1F1726",
        "neg_border": "#EF4444",
        "neg_strong": "#EF4444",
        "neg_text": "#FCA5A5",
        "neg_soft": "rgba(239, 68, 68, 0.16)",
        "pos_strong": "#10B981",
        "pos_soft": "rgba(16, 185, 129, 0.18)",
        "text": "#F8FAFC",
        "muted": "#CBD5E1",
        "dim": "#94A3B8",
    },
    "pain_neuro": {
        "id": "pain_neuro",
        "label": "疼痛・神経系（ダークネイビー×アンバーオレンジ）",
        "bg": "#0F172A",
        "bg_glow_1": "rgba(245, 158, 11, 0.14)",
        "bg_glow_2": "rgba(20, 184, 166, 0.09)",
        "surface": "#1E293B",
        "surface_alt": "#162033",
        "border": "#334155",
        "accent": "#F59E0B",
        "accent_bright": "#FBBF24",
        "accent_deep": "#D97706",
        "accent_soft": "rgba(245, 158, 11, 0.16)",
        "hero_grad": "linear-gradient(145deg, #D97706 0%, #EA580C 100%)",
        "hero_shadow": "rgba(245, 158, 11, 0.34)",
        "secondary": "#2DD4BF",
        "neg_bg": "#1F1726",
        "neg_border": "#EF4444",
        "neg_strong": "#EF4444",
        "neg_text": "#FCA5A5",
        "neg_soft": "rgba(239, 68, 68, 0.16)",
        "pos_strong": "#10B981",
        "pos_soft": "rgba(16, 185, 129, 0.18)",
        "text": "#F8FAFC",
        "muted": "#CBD5E1",
        "dim": "#94A3B8",
    },
    "eval_reasoning": {
        "id": "eval_reasoning",
        "label": "評価・臨床推論（ダークネイビー×ビビッドシアン）",
        "bg": "#0F172A",
        "bg_glow_1": "rgba(6, 182, 212, 0.15)",
        "bg_glow_2": "rgba(59, 130, 246, 0.10)",
        "surface": "#1E293B",
        "surface_alt": "#162033",
        "border": "#334155",
        "accent": "#06B6D4",
        "accent_bright": "#38BDF8",
        "accent_deep": "#0284C7",
        "accent_soft": "rgba(6, 182, 212, 0.16)",
        "hero_grad": "linear-gradient(145deg, #0284C7 0%, #06B6D4 100%)",
        "hero_shadow": "rgba(6, 182, 212, 0.36)",
        "secondary": "#F97316",
        "neg_bg": "#1F1726",
        "neg_border": "#EF4444",
        "neg_strong": "#EF4444",
        "neg_text": "#FCA5A5",
        "neg_soft": "rgba(239, 68, 68, 0.16)",
        "pos_strong": "#10B981",
        "pos_soft": "rgba(16, 185, 129, 0.18)",
        "text": "#F8FAFC",
        "muted": "#CBD5E1",
        "dim": "#94A3B8",
    },
}

# ---------------------------------------------------------------------------
# LLM Summarization Prompt (Thumbnail-Grade High-Impact Infographic JSON)
# ---------------------------------------------------------------------------

X_CARD_SUMMARY_SYSTEM_PROMPT = """あなたは理学療法の臨床インフォグラフィック・アートディレクターです。
提供された臨床記事・知見から、Xのタイムラインで「一目で指が止まる」サムネ級の図解カード専用JSONを設計してください。

【最重要デザインルール（極限までの文字削減）】
- 説明文・文章は絶対禁止。すべて単語・体言止め・数値レベルまで削ること。
- `conclusion_title`：記事タイトルのコピペ禁止。**12〜16文字以内**のサムネ級キャッチコピー（例：「大きく動かすほど体幹はサボる」「TCT『100点満点』の罠」「筋トレだけでは不安は消えない」）。
- `title_highlight`：`conclusion_title` の中でアクセント色で強調する最重要語句（例：「体幹はサボる」「『100点満点』の罠」）。必ず `conclusion_title` の部分文字列にすること。
- 各要素の `focus`：**全角9文字以内**の超簡潔見出し（1文字だけの改行が起きない短さ）。
- 各要素の `interpretation`：**全角18文字以内**の要点・数値・具体語（途中切れ禁止）。
- スロット間での文言重複は絶対禁止（同じ単語やフレーズを別カードで繰り返さない）。
- **X投稿文とのコピペ重複禁止**：入力に含まれるX投稿文の箇条書き文言をそのままコピー＆ペーストしないこと。投稿文は「なぜ重要か・どこで迷うか」、図解は「具体的な数値・分岐・判断基準・手順」という役割分担を徹底すること。

【レイアウト選択（5種）】
  1. "layout_matrix"   : 誤解 vs 正解／A vs B／限界 vs 対策（左右2項目ずつ・計4項目の完全対称スプリット）
  2. "layout_hero"     : 数値・割合・カットオフ値（53%、45点、13.5秒、28kg、5回 等の明確な基準数値・割合データが存在する場合のみ使用可。単なる項目数「3原則の3」等は絶対禁止）
  3. "layout_flow"     : 評価手順・鑑別フロー・負荷設定サイクル（3ステップの診断・運用ルート）
  4. "layout_grid"     : 危険サイン・リスク管理（レッドフラッグ・禁忌・中止基準のトピックに限定）
  5. "layout_timeline" : 運動連鎖・メカニズム・段階フロー（STEP1原因・確認 → STEP2起きる問題・鑑別 → STEP3評価・介入の正解）

【レイアウト別の厳守ルール】
1. `layout_matrix`：
   - `elements` は必ず**ちょうど4項目**（先頭2つが左側NG用 `symbol: "×"`、後ろ2つが右側OK用 `symbol: "◎"`）。左右の項目数を必ず2対2で対称にする。
   - `left_header`（10字以内）と `right_header`（10字以内）をトピック固有語で必ず設定する（例：「大振幅のNG」「脱力・小振幅のOK」）。
2. `layout_timeline`：
   - `elements` は必ず**ちょうど3項目**とし、以下の因果関係を厳守する：
     - elements[0]（STEP1）：**原因・引き金**（例：大振幅で腕を振る、骨盤後傾のまま起立）
     - elements[1]（STEP2）：**起きる問題・代償現象**（例：三角筋が過剰活動、上肢支持で体幹が休む）※STEP2に解決策・介入策・改善方法を混ぜることは絶対禁止！
     - elements[2]（STEP3）：**評価・介入の正解**（例：脱力・小振幅で揺らす、座骨荷重で分離誘導）
   - `visual_motif` にテーマに最も合うSVG図解タイプを指定する："posture"（姿勢・体幹・骨盤・歩行・起立）| "emg"（筋活動・筋電図・サボり・過活動）| "joint"（関節・角度・荷重・靭帯）。
3. `layout_hero`：
   - `big_number` に根拠のある実数値（例："53%", "45点", "13.5秒"）を必ず設定する。
   - `hero_metric_type` を必ず判定して設定する：
     - 割合データ（%・割・天井効果・満点到達率・発生率など）→ `"ratio"`（割合グラフSVGを描画）
     - 閾値・カットオフデータ（点数・秒数・角度・距離など）→ `"cutoff"`（カットオフ曲線SVGを描画）
   - `gauge_pct` には、ratioならそのパーセント数値（例：53%→53）、cutoffなら0〜100での目安位置（15〜85）を設定する。
   - `elements` はちょうど3項目。3番目（elements[2]）に一番伝えたい結論・臨床アクションを置く。
4. `layout_flow` / `layout_grid`：
   - `elements` はちょうど3項目。3番目（elements[2]）に最重要の最終判断・対応を置く。

【出力JSONスキーマ（厳守）】
{
  "layout_id": "layout_matrix | layout_hero | layout_flow | layout_grid | layout_timeline",
  "conclusion_title": "12〜16文字以内の極太キャッチコピー（疑問形・途中切れ禁止）",
  "title_highlight": "conclusion_title内の強調語句（部分文字列）",
  "relation_type": "contrast または flow",
  "visual_motif": "posture | emg | joint | balance | alert | metric",
  "hero_metric_type": "ratio または cutoff（layout_hero時のみ。他は空文字）",
  "left_header": "layout_matrix時の左見出し（10字以内。他は空文字）",
  "right_header": "layout_matrix時の右見出し（10字以内。他は空文字）",
  "big_number": "layout_hero時の特大数値（例: '53%', '45点'。他は空文字）",
  "big_number_label": "big_numberの短い補足（12字以内。例: '満点に達する割合'）",
  "gauge_pct": 53,
  "elements": [
    {"symbol": "× または ◎ または ① または ☑ または ⚠", "label": "6字以内の固有タグ（任意）", "focus": "全角9字以内の見出し", "interpretation": "全角18字以内の要点"}
  ]
}

【絶対禁止事項】
- 固定フォールバック・汎用テンプレート文言の全面禁止：
  「条件を揃え反応確認」「測定条件を揃えて記録」「臨床判断の重要ポイント」「局所と動作を統合」「前後変化を記録」「見逃せないサイン」「即確認すべき項目」「前提チェック」「鑑別ポイント」「確認ポイント」「よくある誤解」「現場の正解」「原因・起点」「起きる現象」「結果・介入」などは一切禁止。
- 「若手」「新人」「初心者」「新卒」「中堅」「ベテラン」「〇年目」などの経験年数表記は禁止。
- 英語メタラベル（「STEP 1」「KEY NUMBER」「CONCLUSION FIRST」等）禁止。
- 根拠にない数値や研究結果の捏造禁止。
- JSONオブジェクトのみを出力すること（コードフェンスや解説文なし）。
"""

# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass
class XCardElement:
    focus: str           # トピック専用見出し (<= 9 fullwidth chars, complete phrase)
    interpretation: str  # キーワード/数値/要点 (<= 18 fullwidth chars, complete phrase)
    symbol: str = ""     # "×", "◎", "①", "②", "③", "☑", "⚠"
    label: str = ""      # トピック専用の短いタグ (<= 7 chars, optional; empty = hidden)


@dataclass
class XCardSpec:
    badge: str
    conclusion_title: str                # 12-16 chars, thumbnail-grade bold hook
    elements: list[XCardElement]         # 4 elements for layout_matrix (2 left + 2 right); 3 for others
    takeaway: str = ""                   # Deprecated for visual footer (kept optional for metadata compatibility)
    title_highlight: str = ""            # Substring of conclusion_title highlighted in accent color
    relation_type: str = "flow"          # "flow" | "contrast"
    mode: str = "note_intro"             # "note_intro" | "noon_pearl"
    footer_right: str = DEFAULT_X_HANDLE
    layout_id: str = "layout_flow"
    palette_id: str = "eval_reasoning"
    visual_motif: str = "metric"         # "posture" | "emg" | "joint" | "balance" | "alert" | "metric"
    hero_metric_type: str = "cutoff"     # "ratio" | "cutoff" (for layout_hero)
    left_header: str = ""                # Topic-specific left panel header for layout_matrix
    right_header: str = ""               # Topic-specific right panel header for layout_matrix
    section_header: str = ""             # Optional topic-specific sub-header (never fixed dummy)
    big_number: str = ""                 # Highlight stat for layout_hero (e.g. "53%", "45点")
    big_number_label: str = ""           # Short label under big_number (<= 12 chars)
    gauge_pct: int = 65                  # 5..95 gauge / ratio percentage for layout_hero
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

EXPERIENCE_YEAR_RE = re.compile(r"[0-9０-９一二三四五六七八九十]+\s*[〜～\-－]?\s*[0-9０-９一二三四五六七八九十]*\s*年目")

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

# Generic template placeholder & fixed fallback phrases that must NEVER appear in generated cards
FORBIDDEN_PLACEHOLDER_PHRASES: tuple[str, ...] = (
    "臨床メモ",
    "明日の一手",
    "条件を揃え反応確認",
    "条件を揃えて反応確認",
    "条件を揃えて記録",
    "測定条件を揃え",
    "評価条件を揃え",
    "臨床判断の重要ポイント",
    "局所と動作を統合して判断",
    "前後変化を記録",
    "前後変化を客観指標",
    "見逃せないサイン①",
    "見逃せないサイン②",
    "見逃せないサイン",
    "即確認すべき項目",
    "見逃し注意",
    "3大チェックサイン",
    "絶対に見逃せない",
    "前提チェック",
    "鑑別ポイント",
    "負荷・介入",
    "次へ進む",
    "原因を絞る",
    "介入・再評価",
    "確認ポイント",
    "確認軸",
    "よくある誤解",
    "現場で押さえる正解",
    "現場の正解",
    "見るべき指標",
    "臨床での意味",
    "原因・起点",
    "起きる現象",
    "結果・介入",
    "KEY NUMBER",
    "基準ライン",
)

# Words indicating a solution/intervention leaked into STEP2 of layout_timeline
TIMELINE_STEP2_FORBIDDEN_SOLUTION_WORDS: tuple[str, ...] = (
    "正解",
    "介入",
    "改善",
    "対策",
    "推奨",
    "修正",
    "トレーニング",
    "訓練",
    "エクササイズ",
    "解消",
    "予防",
    "アプローチ",
    "誘導",
    "克服",
    "解決",
    "リハの鍵",
    "有効",
    "ベスト",
    "再評価",
)

RATIO_SIGNAL_RE = re.compile(
    r"(?:%|％|割|天井効果|床効果|満点|達成率|合格率|出現率|発生率|有病率|割合|比率|一致率)",
    re.IGNORECASE,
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


def _strip_forbidden_noon_words(text: str) -> str:
    """Remove forbidden noon words using word boundaries for ASCII tokens (prevents 'Spurling' -> 'Sping')."""
    out = text or ""
    for bad in FORBIDDEN_NOON_WORDS:
        if bad.isascii():
            out = re.sub(rf"(?<![A-Za-z]){re.escape(bad)}(?![A-Za-z])", "", out, flags=re.IGNORECASE)
        else:
            out = re.sub(re.escape(bad), "", out, flags=re.IGNORECASE)
    return out.strip(" ・｜|")


def _find_forbidden_noon_words(text: str) -> list[str]:
    found: list[str] = []
    s = text or ""
    for bad in FORBIDDEN_NOON_WORDS:
        if bad.isascii():
            if re.search(rf"(?<![A-Za-z]){re.escape(bad)}(?![A-Za-z])", s, flags=re.IGNORECASE):
                found.append(bad)
        elif bad.lower() in s.lower():
            found.append(bad)
    return found


def complete_clinical_phrase(text: str, max_chars: int, fallback: str = "") -> str:
    """
    Condense text into a crisp, self-contained clinical phrase <= max_chars (visual CJK width)
    without EVER producing mid-sentence truncation, dangling particles, or generic boilerplate.
    """
    s = _strip_prefixes(text)
    s = re.sub(r"[。．!?！？]+$", "", s).strip()
    if not s:
        return fallback

    min_pref = 6 if max_chars >= 12 else 2

    # Strip parenthetical glosses if over limit
    if _visual_len(s) > max_chars:
        s_no_paren = re.sub(r"（[^）]{2,}）|\([^)]{2,}\)", "", s).strip()
        if min_pref <= _visual_len(s_no_paren) <= max_chars and not _has_incomplete_ending(s_no_paren):
            return s_no_paren
        if s_no_paren and _visual_len(s_no_paren) >= min_pref:
            s = s_no_paren

    # Try splitting into clauses / sentences and pick the richest self-contained chunk
    if _visual_len(s) > max_chars:
        chunks = [
            c.strip(" 、，,。．・：:｜|「」『』")
            for c in re.split(r"[。！？!?｜|／/\n]+", s)
            if c.strip()
        ]
        valid_chunks = [
            c for c in chunks
            if 2 <= _visual_len(c) <= max_chars and not _has_incomplete_ending(c)
        ]
        if valid_chunks:
            return max(valid_chunks, key=_visual_len)

        sub_chunks = [
            c.strip(" 、，,：:「」『』")
            for c in re.split(r"[、，,：:・]+", s)
            if c.strip()
        ]
        valid_subs = [
            c for c in sub_chunks
            if 2 <= _visual_len(c) <= max_chars and not _has_incomplete_ending(c)
        ]
        if valid_subs:
            best_sub = max(valid_subs, key=_visual_len)
            if _visual_len(best_sub) >= min_pref:
                return best_sub

        # Try stripping verbose predicate endings
        compact = re.sub(
            r"(?:することが重要です|することが大切です|が判断の軸になります|が重要です|が有効です|"
            r"につながります|を確認します|を見極めます|を意識します|を切り分けます|を評価します|"
            r"を避けます|を防ぎます|になりがち|になりやすい|が多いです|が少なくありません|"
            r"で説明できますか|から考える|と臨床推論)$",
            "",
            s,
        ).strip(" 、，,をにがはでと")
        if min_pref <= _visual_len(compact) <= max_chars and not _has_incomplete_ending(compact):
            return compact

        # Try stripping leading context prefixes
        short_lead = re.sub(r"^[^、，,]{2,14}(?:における|に対する|での|による)", "", s).strip()
        if min_pref <= _visual_len(short_lead) <= max_chars and not _has_incomplete_ending(short_lead):
            return short_lead

        # Try extracting a clean quoted phrase
        quoted = re.findall(r"[「『]([^」』]{2,})[」』]", s)
        for q in quoted:
            if _visual_len(q) <= max_chars and not _has_incomplete_ending(q):
                return q

        # Combine top 2 topic-specific nouns if single noun is too short for a title
        nouns = re.findall(r"[一-龥ァ-ヴーA-Za-z0-9％%°・\-]{2,}", s)
        if max_chars >= 12 and len(nouns) >= 2:
            combined_nouns = f"{nouns[0]}と{nouns[1]}"
            if _visual_len(combined_nouns) <= max_chars and not _has_incomplete_ending(combined_nouns):
                return combined_nouns
        for cand in sorted(nouns, key=_visual_len, reverse=True):
            if 2 <= _visual_len(cand) <= max_chars and not _has_incomplete_ending(cand):
                return cand

        return fallback

    if _has_incomplete_ending(s):
        trimmed = re.sub(INCOMPLETE_END_RE, "", s).strip(" 、，,")
        if 2 <= _visual_len(trimmed) <= max_chars and not _has_incomplete_ending(trimmed):
            return trimmed
        return fallback

    return s


def _detect_hero_metric_type(big_num: str, big_lbl: str = "", context: str = "") -> str:
    """
    Determine whether a hero metric is a 'ratio' (percentage / ceiling effect / proportion)
    or a 'cutoff' (score / time / angle threshold).
    """
    if "%" in (big_num or "") or "％" in (big_num or "") or "割" in (big_num or ""):
        return "ratio"
    if RATIO_SIGNAL_RE.search(f"{big_num} {big_lbl}"):
        return "ratio"
    # If big_num is a score/time/angle, it's a cutoff unless context explicitly says ceiling/ratio for it
    if re.search(r"(?:点|秒|°|度|cm|m/s|回|RM)", big_num or "", re.IGNORECASE):
        return "cutoff"
    if RATIO_SIGNAL_RE.search(context or "") and re.search(r"\d+\s*[%％]", context or ""):
        return "ratio"
    return "cutoff"


_NON_METRIC_COUNT_RE = re.compile(
    r"^\s*\d+\s*(?:原則|項目|ステップ|段階|つ|個|種|パターン|大|本|件|視点|軸|ポイント)?\s*$"
)
_REAL_CLINICAL_METRIC_RE = re.compile(
    r"(?:\d{1,3}(?:\.\d+)?\s*(?:%|％|点|秒|kg|ｋｇ|m/s|cm|mm|°|度|RM|回|g/dL|mg/dL|mmHg|拍/分|割))",
    re.IGNORECASE,
)


def _is_non_metric_count(big_num: str, big_lbl: str = "") -> bool:
    """Return True if big_num is merely an item count (e.g. '3', '3原則', '3項目') rather than a clinical cutoff/ratio."""
    s = (big_num or "").strip()
    if not s:
        return True
    if _NON_METRIC_COUNT_RE.match(s):
        return True
    if re.search(r"(?:原則|項目|ステップ|段階|視点|チェック軸|大サイン|つの)", f"{s} {big_lbl}"):
        if not re.search(r"(?:%|％|秒|kg|m/s|cm|mm|°|度|RM|点)", s, re.IGNORECASE):
            return True
    return not bool(_REAL_CLINICAL_METRIC_RE.search(s))


def _extract_big_number(text: str) -> tuple[str, str, int, str]:
    """
    Extract a real, prominent clinical cutoff/benchmark number or ratio from text
    for `layout_hero`, returning (big_number, label, gauge_pct, hero_metric_type).
    Strictly excludes plain item counts like '3原則', '3項目', '3点(箇条書き)'.
    """
    clean = strip_html(URL_RE.sub("", text or ""))
    # Strip plain item-count phrases before scanning for clinical numbers
    clean_no_counts = re.sub(
        r"\d+\s*(?:原則|項目|ステップ|段階|つの|大サイン|大チェック|パターン|視点|軸|ポイント|選)",
        "",
        clean,
    )
    # Prioritize ratio/percentage if present
    m_pct = re.search(r"(\d{1,3}(?:\.\d+)?)\s*[%％]", clean_no_counts)
    if m_pct:
        val = float(m_pct.group(1))
        pct_int = max(5, min(98, int(round(val))))
        num_str = f"{m_pct.group(1)}%"
        if "天井" in clean or "満点" in clean:
            lbl = "満点に達する割合"
        elif "合格" in clean or "達成" in clean:
            lbl = "基準達成の割合"
        else:
            lbl = "該当データの割合"
        return num_str, lbl, pct_int, "ratio"

    patterns: list[tuple[re.Pattern[str], str, int]] = [
        (re.compile(r"(\d{1,2}(?:\.\d+)?\s*秒)"), "時間カットオフ", 66),
        (re.compile(r"(\d{1,3}(?:\.\d+)?\s*(?:kg|ｋｇ))", re.IGNORECASE), "筋力・握力基準", 64),
        (re.compile(r"(\d(?:\.\d+)?\s*m/s)", re.IGNORECASE), "歩行速度基準", 62),
        (re.compile(r"(\d{2,3}\s*点)"), "臨床カットオフ", 72),
        (re.compile(r"([<＜>＞]?\s*\d{1,3}\s*[°度])"), "関節角度の目安", 60),
        (re.compile(r"(\d{1,3}(?:\.\d+)?\s*(?:cm|mm))", re.IGNORECASE), "距離・可動基準", 62),
        (re.compile(r"(\d{1,2}\s*(?:RM|回))", re.IGNORECASE), "負荷・試技基準", 64),
        (re.compile(r"(\d{1,2}(?:\.\d+)?\s*(?:g/dL|mg/dL|mmHg))", re.IGNORECASE), "検査・安全基準", 65),
    ]
    for pat, default_lbl, pct in patterns:
        m = pat.search(clean_no_counts)
        if m:
            num_str = re.sub(r"\s+", "", m.group(1))
            if len(num_str) <= 9 and not _is_non_metric_count(num_str, default_lbl):
                return num_str, default_lbl, pct, "cutoff"
    return "", "", 65, "cutoff"


def _detect_visual_motif(text: str, layout_id: str = "") -> str:
    t = (text or "").lower()
    if layout_id == "layout_grid" or any(k in t for k in ("レッドフラッグ", "危険", "禁忌", "中止基準", "脊髄症", "圧迫骨折")):
        return "alert"
    if any(k in t for k in ("筋電図", "emg", "筋活動", "サボる", "過活動", "過剰", "三角筋", "棘上筋", "腹横筋", "多裂筋", "中殿筋", "中臀筋", "筋出力")):
        return "emg"
    if any(k in t for k in ("姿勢", "体幹", "骨盤", "重心", "歩行", "起立", "立ち上がり", "離殿", "座位", "立位", "バランス", "転倒", "リーチ", "振り子")):
        return "posture"
    if any(k in t for k in ("関節", "可動域", "rom", "背屈", "底屈", "屈曲", "伸展", "回旋", "靭帯", "半月板", "軟骨", "膝", "足首", "足関節", "肩", "股関節")):
        return "joint"
    return "metric"


def _normalize_for_dup(text: str) -> str:
    s = strip_html(text or "").lower()
    s = re.sub(r"[\s・、。,.!！?？:：;；「」『』()（）\[\]【】×◎①②③④☑⚠→\-/／]+", "", s)
    return s


def _is_duplicate_text(a: str, b: str) -> bool:
    """Detect whether two clinical phrases are identical or near-duplicates."""
    na = _normalize_for_dup(a)
    nb = _normalize_for_dup(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    shorter, longer = (na, nb) if len(na) <= len(nb) else (nb, na)
    if len(shorter) >= 4 and shorter in longer:
        return True
    if len(shorter) >= 4:
        bi_a = {na[i : i + 2] for i in range(len(na) - 1)}
        bi_b = {nb[i : i + 2] for i in range(len(nb) - 1)}
        if bi_a and bi_b:
            overlap = len(bi_a & bi_b) / min(len(bi_a), len(bi_b))
            if overlap >= 0.62:
                return True
    return False


def _extract_post_bullets(post_text: str) -> list[str]:
    """Extract bullet lines from an X post for anti-copy-paste and 1-to-1 sync checks."""
    bullets: list[str] = []
    for raw_ln in (post_text or "").splitlines():
        s = raw_ln.strip()
        if s.startswith(("・", "-", "●", "①", "②", "③", "1.", "2.", "3.")):
            cleaned = _strip_prefixes(s)
            if cleaned:
                bullets.append(cleaned)
    return bullets


def _is_post_copy_paste(card_text: str, post_bullets: list[str]) -> bool:
    """Return True if card_text is an almost verbatim copy-paste of any X post bullet."""
    nc = _normalize_for_dup(card_text)
    if len(nc) < 6:
        return False
    for b in post_bullets:
        nb = _normalize_for_dup(b)
        if len(nb) < 6:
            continue
        if nc == nb:
            return True
        shorter, longer = (nc, nb) if len(nc) <= len(nb) else (nb, nc)
        if len(shorter) >= 8 and shorter in longer and (len(shorter) / max(len(longer), 1)) >= 0.72:
            return True
        bi_c = {nc[i : i + 2] for i in range(len(nc) - 1)}
        bi_b = {nb[i : i + 2] for i in range(len(nb) - 1)}
        if bi_c and bi_b:
            jaccard = len(bi_c & bi_b) / len(bi_c | bi_b)
            if jaccard >= 0.72:
                return True
    return False


def validate_x_card_dict(
    data: dict[str, Any],
    *,
    mode: str = "note_intro",
    post_text: str = "",
) -> list[str]:
    """
    Strict validator for LLM-generated card JSON.
    Any error triggers automatic regeneration with explicit feedback.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["JSONオブジェクトではありません"]

    layout_id = str(data.get("layout_id") or "").strip()
    title = str(data.get("conclusion_title") or "").strip()
    title_highlight = str(data.get("title_highlight") or "").strip()
    takeaway = str(data.get("takeaway") or "").strip()
    left_header = str(data.get("left_header") or "").strip()
    right_header = str(data.get("right_header") or "").strip()
    section_header = str(data.get("section_header") or "").strip()
    big_number = str(data.get("big_number") or "").strip()
    big_number_label = str(data.get("big_number_label") or "").strip()
    hero_metric_type = str(data.get("hero_metric_type") or "").strip().lower()
    elements = data.get("elements")

    if layout_id and layout_id not in VALID_LAYOUT_IDS:
        errors.append(f"layout_id不正: {layout_id}")

    if not title:
        errors.append("conclusion_titleが空です")
    elif _visual_len(title) > MAX_TITLE_CHARS + 2.0:
        errors.append(f"conclusion_titleが長すぎます（12〜16文字以内にしてください: {title}）")
    elif _visual_len(title) < 6:
        errors.append(f"conclusion_titleが短すぎます: {title}")
    elif _has_incomplete_ending(title):
        errors.append(f"conclusion_titleが途中切れです: {title}")

    if title_highlight and title and title_highlight not in title:
        errors.append(f"title_highlight（{title_highlight}）はconclusion_titleの部分文字列にしてください")

    is_matrix = layout_id == "layout_matrix"
    if not isinstance(elements, list):
        errors.append("elementsは配列である必要があります")
    elif is_matrix and len(elements) != MATRIX_ELEMENTS:
        errors.append(
            f"layout_matrixのelementsは左右2項目ずつ計{MATRIX_ELEMENTS}要素である必要があります（現在{len(elements)}要素）"
        )
    elif not is_matrix and len(elements) != MAX_ELEMENTS:
        errors.append(f"elementsは{MAX_ELEMENTS}要素の配列である必要があります（現在{len(elements)}要素）")
    else:
        if is_matrix:
            if not left_header or not right_header:
                errors.append("layout_matrixではトピック専用のleft_headerとright_headerが必須です")
            elif _is_duplicate_text(left_header, right_header):
                errors.append("layout_matrixのleft_headerとright_headerが重複しています")
            neg_count = sum(
                1 for e in elements if isinstance(e, dict) and str(e.get("symbol") or "").strip() in ("×", "✕", "✖")
            )
            pos_count = sum(
                1 for e in elements if isinstance(e, dict) and str(e.get("symbol") or "").strip() in ("◎", "○", "◯")
            )
            if neg_count != 2 or pos_count != 2:
                errors.append(
                    f"layout_matrixでは左(×)ちょうど2項目・右(◎)ちょうど2項目に厳密に揃えてください（現在×={neg_count}, ◎={pos_count}）"
                )

        if layout_id == "layout_timeline" and len(elements) == 3:
            step2 = elements[1] if isinstance(elements[1], dict) else {}
            step2_text = f"{step2.get('label', '')} {step2.get('focus', '')} {step2.get('interpretation', '')}"
            for sol_word in TIMELINE_STEP2_FORBIDDEN_SOLUTION_WORDS:
                if sol_word in step2_text:
                    errors.append(
                        f"layout_timelineのSTEP2（起きる問題・代償現象）に解決策・介入語（『{sol_word}』）が混入しています。"
                        "STEP1=原因 → STEP2=起きる問題・代償現象 → STEP3=評価・介入の正解 を厳守してください"
                    )
                    break

        if layout_id == "layout_hero":
            if not big_number:
                errors.append("layout_heroではbig_numberが必須です")
            elif _is_non_metric_count(big_number, big_number_label):
                errors.append(
                    f"layout_heroのbig_number（{big_number}）に単なる項目数は使用禁止です。"
                    "明確なカットオフ値（例: 13.5秒, 28kg, 45点, 5回）または割合（例: 53%）を指定してください"
                )
            expected_type = _detect_hero_metric_type(big_number, big_number_label)
            if hero_metric_type not in ("ratio", "cutoff"):
                errors.append("layout_heroではhero_metric_typeを'ratio'または'cutoff'で指定してください")
            elif expected_type == "ratio" and hero_metric_type != "ratio":
                errors.append(
                    f"割合データ（{big_number} {big_number_label}）のためhero_metric_typeは'ratio'にしてください"
                )

        # Element-level checks & cross-slot duplication detection
        post_bullets = _extract_post_bullets(post_text)
        focuses: list[str] = []
        interps: list[str] = []
        for i, el in enumerate(elements, start=1):
            if not isinstance(el, dict):
                errors.append(f"elements[{i}]がオブジェクトではありません")
                continue
            focus = str(el.get("focus") or "").strip()
            interp = str(el.get("interpretation") or "").strip()
            if not focus:
                errors.append(f"elements[{i}].focusが空です")
            elif _visual_len(focus) > MAX_FOCUS_CHARS + 1.5 or _has_incomplete_ending(focus):
                errors.append(f"elements[{i}].focus不正（全角9字以内・途中切れ禁止）: {focus}")
            if not interp:
                errors.append(f"elements[{i}].interpretationが空です")
            elif _visual_len(interp) > MAX_INTERP_CHARS + 2.0 or _has_incomplete_ending(interp):
                errors.append(f"elements[{i}].interpretation不正（全角18字以内・途中切れ禁止）: {interp}")
            if focus and interp and _is_duplicate_text(focus, interp):
                errors.append(f"elements[{i}]内でfocusとinterpretationが重複しています")
            if focus and title and _is_duplicate_text(focus, title):
                errors.append(f"elements[{i}].focusがタイトルと重複しています")
            if post_bullets and interp and _is_post_copy_paste(interp, post_bullets):
                errors.append(
                    f"elements[{i}].interpretationがX投稿文の箇条書きとコピペ重複しています（{interp}）。"
                    "図解では投稿文の言い換えではなく、具体的な数値・分岐・判断基準を書いてください"
                )
            focuses.append(focus)
            interps.append(interp)

        # Cross-element duplicate check across all pairs
        for i in range(len(focuses)):
            for j in range(i + 1, len(focuses)):
                if focuses[i] and focuses[j] and _is_duplicate_text(focuses[i], focuses[j]):
                    errors.append(f"elements[{i+1}]とelements[{j+1}]のfocusが重複しています")
                if interps[i] and interps[j] and _is_duplicate_text(interps[i], interps[j]):
                    errors.append(f"elements[{i+1}]とelements[{j+1}]のinterpretationが重複しています")

        # If legacy takeaway was provided, also ensure no duplication
        if takeaway:
            for i, (f_txt, i_txt) in enumerate(zip(focuses, interps), start=1):
                if _is_duplicate_text(takeaway, f_txt) or _is_duplicate_text(takeaway, i_txt):
                    errors.append(f"takeawayがelements[{i}]と重複しています")
                    break

    joined = " ".join(
        [title, takeaway, left_header, right_header, section_header, big_number_label]
        + [
            f"{e.get('label', '')} {e.get('focus', '')} {e.get('interpretation', '')}"
            for e in (elements or [])
            if isinstance(e, dict)
        ]
    )
    for bad in FORBIDDEN_DEV_LABELS:
        if bad.lower() in joined.lower():
            errors.append(f"禁止メタラベル混入: {bad}")
    for ph in FORBIDDEN_PLACEHOLDER_PHRASES:
        if ph.lower() in joined.lower():
            errors.append(f"固定プレースホルダー/フォールバック文言混入: {ph}")
    for exp_word in ("若手", "新人", "初心者", "新卒", "ルーキー", "中堅", "ベテラン"):
        if exp_word in joined:
            errors.append(f"経験年数表記混入: {exp_word}")
    if EXPERIENCE_YEAR_RE.search(joined):
        errors.append("経験年数表記混入: 〇年目")
    if mode == "noon_pearl":
        for bad in _find_forbidden_noon_words(joined):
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
                    "temperature": 0.25,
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
                "temperature": 0.25,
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
        print(f"[x_card][llm] Summarization API failed, using offline structured extractor: {exc}")
        return None
    return None


def summarize_for_x_card_via_llm(
    source_text: str,
    *,
    mode: str = "note_intro",
    preferred_relation: str = "",
    preferred_layout: str = "",
    linked_post: str = "",
    enforce_night_sync: bool = False,
) -> dict[str, Any] | None:
    extra_rules = ""
    if mode == "noon_pearl":
        extra_rules += (
            "\n※これはURLなしの単体完結ポスト画像です。"
            "『note』『ノート』『記事』『URL』『リンク』の語句は絶対に使用しないでください。\n"
        )
    if linked_post:
        post_bullets = _extract_post_bullets(linked_post)
        extra_rules += (
            "\n【X投稿文との役割分担（コピペ重複の完全禁止）】\n"
            "- 下記のX投稿文の箇条書き文言をそのまま図解にコピー＆ペーストしないでください。\n"
            "- 図解では、投稿文で触れきれなかった『具体的な数値・分岐条件・判断基準・評価アクション』を短い単語・数値で補完してください。\n"
        )
        if enforce_night_sync and post_bullets:
            bullet_list = "\n".join(f"  {idx}. {b}" for idx, b in enumerate(post_bullets[:3], start=1))
            extra_rules += (
                "\n【厳守：夜用ポスト本文と図解カードの1対1完全連動】\n"
                "以下の夜用X投稿文で提示した3つの視点と、図解内の要素（elements[0]〜[2]、layout_matrixの場合は左右の対比テーマ）を必ず1対1で対応させ、テーマがズレないよう厳密に連動させてください：\n"
                f"{bullet_list}\n"
            )
    if preferred_layout in VALID_LAYOUT_IDS:
        extra_rules += f'\n※layout_id は必ず "{preferred_layout}" を採用してください。\n'
        if preferred_layout == "layout_matrix":
            extra_rules += (
                "※layout_matrix のため、elements は必ず左右2項目ずつ（左×が2つ・右◎が2つ）の計4項目とし、"
                "トピック専用の left_header と right_header を必ず設定してください。\n"
            )
        elif preferred_layout == "layout_timeline":
            extra_rules += (
                "※layout_timeline のため、STEP1(原因・確認)→STEP2(起きる問題・鑑別)→STEP3(評価・介入の正解)の因果関係を厳守し、"
                "STEP2に解決策や介入語を絶対に混ぜないでください。\n"
            )
        elif preferred_layout == "layout_hero":
            extra_rules += (
                "※layout_hero のため、数値が割合(%・天井効果・達成率)なら hero_metric_type='ratio'、"
                "カットオフ値(点数・秒数・角度・kg・回)なら hero_metric_type='cutoff' を必ず設定してください。"
                "単なる項目数（3原則の3等）はbig_numberに絶対使わないでください。\n"
            )
    if preferred_relation in ("flow", "contrast"):
        extra_rules += f'\n※relation_type は可能なら "{preferred_relation}" を選んでください。\n'

    post_section = f"\n【生成済みのX投稿文（連動＆コピペ回避対象）】\n{linked_post}\n" if linked_post else ""
    base_user_prompt = (
        "以下の臨床記事・知見データから、図解カード専用の構造化JSONを作成してください。\n"
        "※タイトルは12〜16文字以内の強いフック、見出しは全角9字以内、本文は全角18字以内で、"
        "プレースホルダー・空文字・重複・投稿文の丸コピペを一切含めないこと。\n"
        f"{extra_rules}"
        f"{post_section}\n"
        f"【元データ】\n{source_text[:6000]}"
    )

    feedback = ""
    for _attempt in range(4):
        prompt = (
            f"{base_user_prompt}\n\n【前回のバリデーションNG（すべて必ず修正して再生成すること）】\n{feedback}"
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
        errs = validate_x_card_dict(parsed, mode=mode, post_text=linked_post)
        if not errs:
            return parsed
        feedback = "\n".join(f"- {e}" for e in errs)
    return None


# ---------------------------------------------------------------------------
# Automatic Palette & 5-Archetype Layout Selection + Duplicate Avoidance
# ---------------------------------------------------------------------------


def detect_palette_id(text: str, domain: str = "") -> str:
    clean_domain = re.sub(
        r"運動器・?NotebookLM(?:文献|スピンオフ)|NotebookLM(?:文献|スピンオフ)",
        "",
        domain or "",
    ).strip()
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
        "評価", "臨床推論", "カットオフ", "mcid", "mdc", "bbs", "tug", "spwt", "tct",
        "片脚立位", "検査値", "アルブミン", "crp", "hb", "貧血", "栄養", "glim",
        "測定", "再評価", "質問票", "指標", "スケール", "鑑別", "チェック", "中止基準",
        "測定条件", "テスト", "判定", "聴診", "観察", "主観", "客観", "精度",
        "再現性", "信頼性", "検者間", "気道クリアランス", "咳嗽", "評価者", "採点", "天井効果",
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


_COMPARISON_TITLE_RE = re.compile(
    r"(?:と|vs\.?|対|か).{1,24}(?:違い|比較|差|優位|使い分け|対比|別物)|"
    r"違い|比較|対比|使い分け|限界と対策|主観.{0,10}限界|誤解.{0,10}正解|vs\.?",
    re.IGNORECASE,
)

_TRUE_ALERT_TITLE_RE = re.compile(
    r"レッドフラッグ|禁忌|中止基準|危険サイン|見逃せない危険|脊髄症|圧迫骨折|疲労骨折|夜間痛|crps|重篤",
    re.IGNORECASE,
)


def _extract_topic_head(text: str, title: str = "") -> str:
    if title.strip():
        return title.strip()
    for line in (text or "").splitlines():
        m = re.match(r"^(?:トピック|記事タイトル)\s*[:：]\s*(.+)$", line.strip())
        if m:
            return m.group(1).strip()
    return (text or "").splitlines()[0].strip() if (text or "").strip() else ""


def select_layout_id(
    text: str,
    *,
    title: str = "",
    avoid_layouts: list[str] | None = None,
    preferred_layout: str | None = None,
) -> str:
    avoid_set = {lid for lid in (avoid_layouts or []) if lid in VALID_LAYOUT_IDS}
    if preferred_layout in VALID_LAYOUT_IDS and preferred_layout not in avoid_set:
        return preferred_layout

    t = (text or "").lower()
    topic_head = _extract_topic_head(text, title).lower()
    scores: dict[str, int] = {lid: 0 for lid in VALID_LAYOUT_IDS}

    is_comparison_topic = bool(_COMPARISON_TITLE_RE.search(topic_head))
    if is_comparison_topic:
        scores["layout_matrix"] += 8

    for kw in (
        "vs", "比較", "誤解", "別物", "違う", "違い", "ではなく", "≠", "使い分け",
        "対比", "決めつけ", "逆効果", "落とし穴", "サボる",
        "限界と対策", "よくある誤解", "ng", "間違い",
    ):
        if kw in t:
            scores["layout_matrix"] += 2
    if not is_comparison_topic and scores["layout_matrix"] < 4:
        scores["layout_matrix"] = min(scores["layout_matrix"], -1)

    if re.search(r"「[^」]{2,12}か[^」]{2,12}か」", text or ""):
        scores["layout_matrix"] += 4

    extracted_num, extracted_lbl, _, _ = _extract_big_number(text or "")
    has_real_num = bool(extracted_num) and not _is_non_metric_count(extracted_num, extracted_lbl)
    if has_real_num:
        scores["layout_hero"] += 5
        for kw in ("カットオフ", "mcid", "mdc", "感度", "特異度", "合格率", "割合", "満点", "天井効果", "基準値", "lsi", "握力", "歩行速度"):
            if kw in t:
                scores["layout_hero"] += 2
    else:
        scores["layout_hero"] = -10

    for kw in (
        "鑑別", "手順", "フロー", "クラスター", "テスト", "チェック",
        "slr", "wainner", "wblt", "start back", "spurling", "確認順", "切り分け",
        "採点", "継続判定", "負荷設定", "負荷更新", "サイクル", "評価順", "ステップ", "再評価",
    ):
        if kw in t:
            scores["layout_flow"] += 2

    is_true_alert_topic = bool(_TRUE_ALERT_TITLE_RE.search(topic_head))
    if is_true_alert_topic:
        scores["layout_grid"] += 8
    alert_kw_hits = 0
    for kw in (
        "危険", "レッドフラッグ", "リスク", "見逃", "悪化", "中止基準", "安全管理",
        "禁忌", "要注意", "crps", "脊髄症", "貧血", "hb低値", "疲労骨折", "圧迫骨折",
        "夜間痛", "高刺激", "脱臼リスク",
    ):
        if kw in t:
            alert_kw_hits += 1
            scores["layout_grid"] += 2
    # Restrict layout_grid to genuine contraindication / red-flag / safety-management topics
    if not is_true_alert_topic and alert_kw_hits < 2:
        scores["layout_grid"] = min(scores["layout_grid"], -2)

    if is_comparison_topic and not is_true_alert_topic:
        scores["layout_grid"] = min(scores["layout_grid"], scores["layout_matrix"] - 4)

    for kw in (
        "運動連鎖", "メカニズム", "動態", "重心", "回旋", "伸展", "屈曲",
        "筋活動", "歩行", "起立", "荷重", "離床", "段階", "windlass", "遠心性",
        "挟み込み", "圧迫ストレス", "代償", "防御性収縮", "負荷設定", "サイクル",
    ):
        if kw in t:
            scores["layout_timeline"] += 2

    ranked = sorted(
        VALID_LAYOUT_IDS,
        key=lambda lid: (scores[lid], -VALID_LAYOUT_IDS.index(lid)),
        reverse=True,
    )
    if not has_real_num:
        ranked = [lid for lid in ranked if lid != "layout_hero"]
    if not is_true_alert_topic and alert_kw_hits < 2:
        non_grid = [lid for lid in ranked if lid != "layout_grid"]
        if non_grid:
            ranked = non_grid

    if is_comparison_topic and not is_true_alert_topic:
        if "layout_matrix" not in avoid_set:
            return "layout_matrix"
        for lid in ranked:
            if lid not in avoid_set and lid != "layout_grid":
                return lid
        return "layout_matrix"

    for lid in ranked:
        if lid not in avoid_set:
            return lid
    return ranked[0]


# ---------------------------------------------------------------------------
# Spec Builders (Structured, Article, & Clinical Pearl — Zero Boilerplate)
# ---------------------------------------------------------------------------


def _sanitize_placeholder(text: str) -> str:
    s = strip_html(text or "")
    for ph in FORBIDDEN_PLACEHOLDER_PHRASES:
        if ph.lower() in s.lower():
            return ""
    return s


def _split_sentence_to_focus_interp(sentence: str, topic: str) -> tuple[str, str]:
    """
    Split a raw Japanese clinical bullet/sentence into a topic-specific
    (focus <= 9 chars, interpretation <= 18 chars) pair without EVER using generic boilerplate.
    """
    s = _strip_prefixes(sentence)
    s = re.sub(r"[。．!?！？]+$", "", s).strip()
    if not s:
        t = complete_clinical_phrase(topic, MAX_FOCUS_CHARS, "")
        return t, complete_clinical_phrase(topic, MAX_INTERP_CHARS, t)

    split_m = re.split(r"[：:→⇔]+", s, maxsplit=1)
    if len(split_m) == 2 and len(split_m[0].strip()) >= 2 and len(split_m[1].strip()) >= 2:
        f_txt = complete_clinical_phrase(split_m[0], MAX_FOCUS_CHARS, "")
        i_txt = complete_clinical_phrase(split_m[1], MAX_INTERP_CHARS, "")
        if f_txt and i_txt and not _is_duplicate_text(f_txt, i_txt):
            return f_txt, i_txt

    clause_patterns = (
        r"^(.{2,12}?)(?:には|では|とは)\s*(.{3,})$",
        r"^(.{2,14}?)、\s*(.{3,})$",
        r"^(.{2,12}?)(?:すると|すれば|して)\s*(.{3,})$",
        r"^(.{2,12}?)(?:は|が)\s*(.{3,})$",
    )
    for pat in clause_patterns:
        m = re.match(pat, s)
        if m:
            left_raw = re.sub(r"^「[^」]{6,}」の", "", m.group(1).strip(" 、，,")).strip(" 、，,「」")
            right_raw = _strip_prefixes(m.group(2).strip(" 、，,"))
            f_txt = complete_clinical_phrase(left_raw, MAX_FOCUS_CHARS, "")
            i_txt = complete_clinical_phrase(right_raw, MAX_INTERP_CHARS, "")
            if f_txt and i_txt and not _is_duplicate_text(f_txt, i_txt):
                return f_txt, i_txt

    nouns = re.findall(r"[一-龥ァ-ヴーA-Za-z0-9％%]{2,9}", s)
    lead = nouns[0] if nouns else complete_clinical_phrase(topic, MAX_FOCUS_CHARS, "")
    f_txt = complete_clinical_phrase(lead, MAX_FOCUS_CHARS, lead[:MAX_FOCUS_CHARS])
    i_txt = complete_clinical_phrase(s, MAX_INTERP_CHARS, s[:MAX_INTERP_CHARS])
    if _is_duplicate_text(f_txt, i_txt) and len(nouns) >= 2:
        f_txt = complete_clinical_phrase(nouns[0], MAX_FOCUS_CHARS, nouns[0][:MAX_FOCUS_CHARS])
        i_txt = complete_clinical_phrase("・".join(nouns[1:3]), MAX_INTERP_CHARS, nouns[1][:MAX_INTERP_CHARS])
    return f_txt, i_txt


def _derive_matrix_headers(topic: str, post: str) -> tuple[str, str]:
    t = f"{topic} {post}"
    m_ab = re.search(r"([一-龥ァ-ヴーA-Za-z0-9]{2,8})と([一-龥ァ-ヴーA-Za-z0-9]{2,8})の", topic or "")
    if m_ab:
        return (
            complete_clinical_phrase(m_ab.group(1), MAX_HEADER_CHARS, m_ab.group(1)[:MAX_HEADER_CHARS]),
            complete_clinical_phrase(m_ab.group(2), MAX_HEADER_CHARS, m_ab.group(2)[:MAX_HEADER_CHARS]),
        )
    if "主観" in t and ("客観" in t or "継続" in t or "限界" in t):
        return "主観判定の限界", "精度を高める運用"
    if "筋トレ" in t and "バランス" in t:
        return "筋トレのみ", "バランス訓練"
    if "大振幅" in t or "大きく" in t:
        return "大きく動かすNG", "小振幅・分離OK"
    return "従来の捉え方", "臨床の正解軸"


def _ensure_matrix_four_elements(
    elements: list[XCardElement],
    topic: str,
    candidate_pool: list[str],
) -> list[XCardElement]:
    """Guarantee strict 2 NG (×) + 2 OK (◎) symmetry for layout_matrix without boilerplate."""
    neg = [e for e in elements if e.symbol in ("×", "✕", "✖")]
    pos = [e for e in elements if e.symbol not in ("×", "✕", "✖")]

    # Add distinct items from candidate_pool if fewer than 4 total
    used_texts = [f"{e.focus} {e.interpretation}" for e in elements]
    for raw in candidate_pool:
        if len(neg) >= 2 and len(pos) >= 2:
            break
        f_txt, i_txt = _split_sentence_to_focus_interp(raw, topic)
        if not f_txt or not i_txt:
            continue
        if any(_is_duplicate_text(f_txt, u) or _is_duplicate_text(i_txt, u) for u in used_texts):
            continue
        if len(neg) < 2:
            neg.append(XCardElement(focus=f_txt, interpretation=i_txt, symbol="×"))
        else:
            pos.append(XCardElement(focus=f_txt, interpretation=i_txt, symbol="◎"))
        used_texts.append(f"{f_txt} {i_txt}")

    # Rebalance to exact 2 vs 2 if one side has >2
    while len(neg) < 2 and len(pos) > 2:
        moved = pos.pop(0)
        moved.symbol = "×"
        neg.append(moved)
    while len(pos) < 2 and len(neg) > 2:
        moved = neg.pop()
        moved.symbol = "◎"
        pos.append(moved)

    for e in neg:
        e.symbol = "×"
    for e in pos:
        e.symbol = "◎"
    return neg[:2] + pos[:2]


def _elements_from_validated_dict(
    data: dict[str, Any],
    relation_type: str,
    layout_id: str = "layout_flow",
) -> list[XCardElement]:
    is_matrix = layout_id == "layout_matrix"
    target_count = MATRIX_ELEMENTS if is_matrix else MAX_ELEMENTS
    if is_matrix:
        default_syms: tuple[str, ...] = ("×", "×", "◎", "◎")
    elif layout_id == "layout_grid":
        default_syms = ("⚠", "⚠", "⚠")
    elif layout_id == "layout_flow":
        default_syms = ("☑", "☑", "☑")
    elif relation_type == "contrast":
        default_syms = ("×", "◎", "◎")
    else:
        default_syms = ("①", "②", "③")

    out: list[XCardElement] = []
    for idx, item in enumerate((data.get("elements") or [])[:target_count]):
        if not isinstance(item, dict):
            continue
        sym = str(item.get("symbol") or default_syms[idx]).strip()
        if sym not in ("×", "◎", "①", "②", "③", "④", "☑", "⚠"):
            sym = default_syms[idx]
        focus = complete_clinical_phrase(
            _sanitize_placeholder(str(item.get("focus") or "")),
            max_chars=MAX_FOCUS_CHARS,
            fallback="",
        )
        interp = complete_clinical_phrase(
            _sanitize_placeholder(str(item.get("interpretation") or "")),
            max_chars=MAX_INTERP_CHARS,
            fallback="",
        )
        raw_label = _sanitize_placeholder(str(item.get("label") or ""))
        lbl = complete_clinical_phrase(raw_label, max_chars=MAX_LABEL_CHARS, fallback="") if raw_label else ""
        if focus and interp:
            out.append(XCardElement(focus=focus, interpretation=interp, symbol=sym, label=lbl))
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

    raw_title = _sanitize_placeholder(str(data.get("conclusion_title") or ""))
    title = complete_clinical_phrase(raw_title, max_chars=MAX_TITLE_CHARS, fallback=raw_title[:MAX_TITLE_CHARS])
    title_highlight = str(data.get("title_highlight") or "").strip()
    if title_highlight and title_highlight not in title:
        title_highlight = ""

    llm_layout = str(data.get("layout_id") or "").strip()
    raw_elems = data.get("elements") or []
    raw_text_for_layout = " ".join(
        [badge, title]
        + [
            f"{e.get('focus', '')} {e.get('interpretation', '')}"
            for e in raw_elems
            if isinstance(e, dict)
        ]
    )
    preferred = (
        layout_id
        if layout_id in VALID_LAYOUT_IDS
        else (llm_layout if llm_layout in VALID_LAYOUT_IDS else ("layout_matrix" if relation_type == "contrast" else None))
    )
    chosen_layout = select_layout_id(
        raw_text_for_layout,
        title=title,
        avoid_layouts=avoid_layouts,
        preferred_layout=preferred,
    )
    elements = _elements_from_validated_dict(data, relation_type, layout_id=chosen_layout)

    combined_text = " ".join([badge, title] + [f"{e.focus} {e.interpretation}" for e in elements])
    chosen_palette = (
        palette_id
        if palette_id in PALETTES
        else detect_palette_id(combined_text, domain=badge)
    )

    left_header = complete_clinical_phrase(
        _sanitize_placeholder(str(data.get("left_header") or "")),
        max_chars=MAX_HEADER_CHARS,
        fallback="",
    )
    right_header = complete_clinical_phrase(
        _sanitize_placeholder(str(data.get("right_header") or "")),
        max_chars=MAX_HEADER_CHARS,
        fallback="",
    )
    if chosen_layout == "layout_matrix" and (not left_header or not right_header):
        fb_l, fb_r = _derive_matrix_headers(title, combined_text)
        left_header = left_header or fb_l
        right_header = right_header or fb_r

    section_header = complete_clinical_phrase(
        _sanitize_placeholder(str(data.get("section_header") or "")),
        max_chars=20,
        fallback="",
    )

    big_num = str(data.get("big_number") or "").strip()
    big_lbl = _sanitize_placeholder(str(data.get("big_number_label") or "").strip())
    hero_metric_type = str(data.get("hero_metric_type") or "").strip().lower()
    try:
        gauge_pct = max(5, min(98, int(round(float(data.get("gauge_pct") or 65)))))
    except (TypeError, ValueError):
        gauge_pct = 65

    if chosen_layout == "layout_hero":
        if not big_num:
            big_num, big_lbl, gauge_pct, hero_metric_type = _extract_big_number(combined_text)
        if hero_metric_type not in ("ratio", "cutoff"):
            hero_metric_type = _detect_hero_metric_type(big_num, big_lbl, combined_text)
        # Sync gauge_pct to exact percentage if big_number is a percentage
        m_pct = re.search(r"(\d{1,3}(?:\.\d+)?)\s*[%％]", big_num)
        if m_pct:
            hero_metric_type = "ratio"
            gauge_pct = max(5, min(98, int(round(float(m_pct.group(1))))))
    else:
        hero_metric_type = "cutoff"

    visual_motif = str(data.get("visual_motif") or "").strip().lower()
    if visual_motif not in VALID_VISUAL_MOTIFS:
        visual_motif = _detect_visual_motif(combined_text, chosen_layout)

    return XCardSpec(
        badge=complete_clinical_phrase(badge, max_chars=12, fallback="臨床視点"),
        conclusion_title=title,
        title_highlight=title_highlight,
        elements=elements,
        takeaway="",
        relation_type="contrast" if chosen_layout == "layout_matrix" else relation_type,
        mode=mode,
        footer_right=footer_right or DEFAULT_X_HANDLE,
        layout_id=chosen_layout,
        palette_id=chosen_palette,
        visual_motif=visual_motif,
        hero_metric_type=hero_metric_type,
        left_header=left_header,
        right_header=right_header,
        section_header=section_header,
        big_number=big_num[:10],
        big_number_label=complete_clinical_phrase(big_lbl, max_chars=12, fallback="") if big_lbl else "",
        gauge_pct=gauge_pct,
        extra_meta=extra_meta or {},
    )


def build_x_card_spec_from_article(
    art: dict[str, Any],
    *,
    night_post: str = "",
    avoid_layouts: list[str] | None = None,
    forced_layout: str | None = None,
    forced_palette: str | None = None,
    use_llm: bool = True,
) -> XCardSpec:
    badge_raw = str(art.get("badge") or "臨床視点").split("｜")[0]
    badge = complete_clinical_phrase(badge_raw, max_chars=12, fallback="臨床視点")
    effective_night_post = (night_post or str(art.get("post") or "")).strip()

    # 1. Pre-curated structured x_card ONLY when no custom night_post sync is needed
    curated = art.get("x_card")
    if (
        not effective_night_post
        and isinstance(curated, dict)
        and not validate_x_card_dict(curated, mode="note_intro")
    ):
        return build_x_card_spec_from_structured(
            curated,
            badge=badge,
            mode="note_intro",
            layout_id=forced_layout,
            palette_id=forced_palette,
            avoid_layouts=avoid_layouts,
            extra_meta={"article_key": art.get("key", ""), "source": "curated"},
        )

    art_title = str(art.get("title") or "")
    combined = "\n".join(
        filter(
            None,
            [
                f"記事タイトル: {art_title}",
                f"核心メッセージ: {strip_html(art.get('header_msg', ''))}",
                f"夜用X投稿文: {effective_night_post}",
                f"要点1: {strip_html(art.get('box1_title', ''))} / {strip_html(art.get('box1_tag', ''))} / {strip_html(art.get('box1_desc', ''))}",
                f"要点2: {strip_html(art.get('box2_title', ''))} / {strip_html(art.get('box2_tag', ''))} / {strip_html(art.get('box2_desc', ''))}",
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
        else select_layout_id(combined, title=art_title, avoid_layouts=avoid_layouts)
    )
    palette_id = (
        forced_palette
        if forced_palette in PALETTES
        else detect_palette_id(combined, domain=badge_raw)
    )
    pref_rel = "contrast" if layout_id == "layout_matrix" else "flow"

    # 2. Dedicated LLM structured JSON generation synced 1-to-1 with the generated night X post
    if use_llm:
        llm_data = summarize_for_x_card_via_llm(
            combined,
            mode="note_intro",
            preferred_relation=pref_rel,
            preferred_layout=layout_id,
            linked_post=effective_night_post,
            enforce_night_sync=bool(effective_night_post),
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

    # 3. Deterministic offline extractor synced with night_post bullets (zero fixed boilerplate)
    raw_head = strip_html(art.get("header_msg") or art.get("header_title") or art_title)
    conclusion_title = complete_clinical_phrase(raw_head, max_chars=MAX_TITLE_CHARS, fallback=raw_head[:MAX_TITLE_CHARS])

    target_count = MATRIX_ELEMENTS if layout_id == "layout_matrix" else MAX_ELEMENTS
    default_syms = ("×", "×", "◎", "◎") if layout_id == "layout_matrix" else ("①", "②", "③")
    elements: list[XCardElement] = []

    raw_pairs: list[tuple[str, str]] = []
    for step in art.get("steps", []):
        if len(step) >= 3:
            raw_pairs.append((strip_html(step[1]), strip_html(step[2])))
    raw_pairs.extend([
        (strip_html(art.get("box1_title", "")), strip_html(art.get('box1_tag') or art.get('box1_desc', ''))),
        (strip_html(art.get("box2_title", "")), strip_html(art.get('box2_tag') or art.get('box2_desc', ''))),
    ])

    # When night_post has bullet points, align elements 1-to-1 with each bullet's theme
    night_bullets = _extract_post_bullets(effective_night_post)
    used_pair_indices: set[int] = set()
    if night_bullets and layout_id != "layout_matrix":
        for b_idx, bullet in enumerate(night_bullets[:target_count]):
            b_nouns = re.findall(r"[一-龥ァ-ヴーA-Za-z0-9％%]{2,8}", bullet)
            best_p_idx = -1
            best_score = -1
            for p_idx, (pf, pi) in enumerate(raw_pairs):
                if p_idx in used_pair_indices:
                    continue
                score = sum(1 for n in b_nouns if n in pf or n in pi)
                if score > best_score:
                    best_score = score
                    best_p_idx = p_idx
            b_focus, b_interp = _split_sentence_to_focus_interp(bullet, conclusion_title)
            if best_p_idx >= 0 and best_score > 0:
                used_pair_indices.add(best_p_idx)
                pf, pi = raw_pairs[best_p_idx]
                f_txt = complete_clinical_phrase(_sanitize_placeholder(b_focus or pf), MAX_FOCUS_CHARS, "")
                # Prefer concrete detail from article step/box so we don't copy-paste the post bullet
                i_cand = complete_clinical_phrase(_sanitize_placeholder(pi or pf), MAX_INTERP_CHARS, "")
                if not i_cand or _is_post_copy_paste(i_cand, night_bullets):
                    i_cand = complete_clinical_phrase(_sanitize_placeholder(pf), MAX_INTERP_CHARS, b_interp)
                i_txt = i_cand or b_interp
            elif b_idx < len(raw_pairs) and b_idx not in used_pair_indices:
                used_pair_indices.add(b_idx)
                pf, pi = raw_pairs[b_idx]
                f_txt = complete_clinical_phrase(_sanitize_placeholder(b_focus or pf), MAX_FOCUS_CHARS, "")
                i_txt = complete_clinical_phrase(_sanitize_placeholder(pi or pf), MAX_INTERP_CHARS, b_interp)
            else:
                f_txt, i_txt = b_focus, b_interp
            if f_txt and i_txt and not any(_is_duplicate_text(f_txt, e.focus) for e in elements):
                elements.append(XCardElement(focus=f_txt, interpretation=i_txt, symbol=default_syms[len(elements)]))

    for p_idx, (f_raw, i_raw) in enumerate(raw_pairs):
        if len(elements) >= target_count:
            break
        if p_idx in used_pair_indices or (not f_raw and not i_raw):
            continue
        f_txt = complete_clinical_phrase(_sanitize_placeholder(f_raw), MAX_FOCUS_CHARS, "")
        i_txt = complete_clinical_phrase(_sanitize_placeholder(i_raw), MAX_INTERP_CHARS, "")
        if not f_txt or not i_txt or _is_duplicate_text(f_txt, i_txt):
            f_txt, i_txt = _split_sentence_to_focus_interp(f_raw or i_raw, conclusion_title)
        if f_txt and i_txt and not any(_is_duplicate_text(f_txt, e.focus) or _is_duplicate_text(i_txt, e.interpretation) for e in elements):
            elements.append(XCardElement(focus=f_txt, interpretation=i_txt, symbol=default_syms[len(elements)]))

    post_lines = [
        _strip_prefixes(s)
        for s in re.split(r"[\n。！？!?]+", URL_RE.sub("", effective_night_post))
        if len(s.strip()) >= 5 and "図解" not in s and "リプ" not in s
    ]
    for line in post_lines:
        if len(elements) >= target_count:
            break
        f_txt, i_txt = _split_sentence_to_focus_interp(line, conclusion_title)
        if f_txt and i_txt and not any(_is_duplicate_text(f_txt, e.focus) or _is_duplicate_text(i_txt, e.interpretation) for e in elements):
            elements.append(XCardElement(focus=f_txt, interpretation=i_txt, symbol=default_syms[len(elements)]))

    if layout_id == "layout_matrix":
        elements = _ensure_matrix_four_elements(elements, conclusion_title, post_lines)

    left_header, right_header = ("", "")
    if layout_id == "layout_matrix":
        left_header, right_header = _derive_matrix_headers(conclusion_title, combined)

    big_num, big_lbl, gauge_pct, hero_metric_type = ("", "", 65, "cutoff")
    if layout_id == "layout_hero":
        big_num, big_lbl, gauge_pct, hero_metric_type = _extract_big_number(combined)
        if not big_num:
            layout_id = "layout_flow"
        if not big_num:
            layout_id = "layout_flow"

    return XCardSpec(
        badge=badge,
        conclusion_title=conclusion_title,
        elements=elements[:target_count],
        takeaway="",
        relation_type=pref_rel,
        mode="note_intro",
        footer_right=DEFAULT_X_HANDLE,
        layout_id=layout_id,
        palette_id=palette_id,
        visual_motif=_detect_visual_motif(combined, layout_id),
        hero_metric_type=hero_metric_type,
        left_header=left_header,
        right_header=right_header,
        big_number=big_num,
        big_number_label=big_lbl,
        gauge_pct=gauge_pct,
        extra_meta={"article_key": art.get("key", ""), "source": "offline_extractor"},
    )


def _clean_noon_badge(domain: str, palette_id: str) -> str:
    cleaned = re.sub(
        r"運動器・?NotebookLM(?:文献|スピンオフ)|NotebookLM(?:文献|スピンオフ)",
        "",
        domain or "",
    ).strip(" ・｜|")
    cleaned = _strip_forbidden_noon_words(cleaned)
    if cleaned:
        return complete_clinical_phrase(cleaned, max_chars=12, fallback="臨床評価")
    if palette_id == "eval_reasoning":
        return "臨床評価"
    if palette_id == "pain_neuro":
        return "疼痛・神経"
    return "運動器リハ"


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
        else select_layout_id(combined, title=topic, avoid_layouts=avoid_layouts)
    )
    palette_id = (
        forced_palette
        if forced_palette in PALETTES
        else detect_palette_id(combined, domain=domain)
    )
    pref_rel = "contrast" if layout_id == "layout_matrix" else "flow"
    clean_badge = _clean_noon_badge(domain, palette_id)

    if use_llm:
        llm_data = summarize_for_x_card_via_llm(
            combined,
            mode="noon_pearl",
            preferred_relation=pref_rel,
            preferred_layout=layout_id,
            linked_post=post,
            enforce_night_sync=False,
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

    # Deterministic offline extractor (zero fixed boilerplate, strict symmetry for matrix)
    raw_post_no_url = URL_RE.sub("", post or "")
    clean_summary = strip_html(summary or "")
    if clean_summary.startswith("記事テーマ『"):
        clean_summary = ""

    bullet_lines = [
        _strip_prefixes(ln)
        for ln in raw_post_no_url.splitlines()
        if ln.strip().startswith(("・", "-", "●", "①", "②", "③"))
    ]
    non_bullet_lines = [
        _strip_prefixes(s)
        for ln in raw_post_no_url.splitlines()
        if not ln.strip().startswith(("・", "-", "●", "①", "②", "③"))
        for s in re.split(r"[。！？!?]+", ln)
        if len(s.strip()) >= 5 and "図解" not in s and "画像" not in s
    ]
    summary_chunks = [
        _strip_prefixes(s)
        for s in re.split(r"[\n。！？!?]+", clean_summary)
        if len(s.strip()) >= 5
    ]

    conclusion_title = complete_clinical_phrase(topic, max_chars=MAX_TITLE_CHARS, fallback=topic[:MAX_TITLE_CHARS])

    target_count = MATRIX_ELEMENTS if layout_id == "layout_matrix" else MAX_ELEMENTS
    if layout_id == "layout_matrix":
        default_syms: tuple[str, ...] = ("×", "×", "◎", "◎")
    elif layout_id == "layout_grid":
        default_syms = ("⚠", "⚠", "⚠")
    elif layout_id == "layout_flow":
        default_syms = ("☑", "☑", "☑")
    else:
        default_syms = ("①", "②", "③")

    ordered_raw = (
        (non_bullet_lines[:1] + bullet_lines + non_bullet_lines[1:] + summary_chunks)
        if layout_id == "layout_matrix"
        else (bullet_lines + non_bullet_lines + summary_chunks)
    )
    unique_candidates: list[str] = []
    for cand in ordered_raw:
        if cand and not any(_is_duplicate_text(cand, u) for u in unique_candidates):
            unique_candidates.append(cand)

    if layout_id == "layout_matrix":
        neg_kw = ("限界", "ブレ", "誤解", "課題", "単発", "有意差なし", "低下", "不足", "リスク", "頼る", "だけ", "変わる", "サボる", "NG")
        pos_kw = ("抑制", "継続", "統一", "捉える", "優位", "上回る", "改善", "客観", "経過", "対策", "推奨", "併用", "正解", "OK")
        neg_pool = [c for c in unique_candidates if any(k in c for k in neg_kw) and not any(k in c for k in ("抑制", "優位", "上回る", "捉える", "正解"))]
        pos_pool = [c for c in unique_candidates if c not in neg_pool and any(k in c for k in pos_kw)]
        rest_pool = [c for c in unique_candidates if c not in neg_pool and c not in pos_pool]
        for r in rest_pool:
            if len(neg_pool) < 2:
                neg_pool.append(r)
            elif len(pos_pool) < 2:
                pos_pool.append(r)
        while len(neg_pool) < 2 and len(pos_pool) > 2:
            neg_pool.append(pos_pool.pop(0))
        while len(pos_pool) < 2 and len(neg_pool) > 2:
            pos_pool.append(neg_pool.pop())
        selected_lines = neg_pool[:2] + pos_pool[:2]
    else:
        selected_lines = unique_candidates[:target_count]

    elements: list[XCardElement] = []
    for idx, raw_item in enumerate(selected_lines[:target_count]):
        f_txt, i_txt = _split_sentence_to_focus_interp(raw_item, topic)
        f_txt = _strip_forbidden_noon_words(f_txt)
        i_txt = _strip_forbidden_noon_words(i_txt)
        if f_txt and i_txt:
            elements.append(XCardElement(focus=f_txt, interpretation=i_txt, symbol=default_syms[idx]))

    if layout_id == "layout_matrix":
        elements = _ensure_matrix_four_elements(elements, topic, unique_candidates)

    left_header, right_header = ("", "")
    if layout_id == "layout_matrix":
        left_header, right_header = _derive_matrix_headers(topic, post)

    big_num, big_lbl, gauge_pct, hero_metric_type = ("", "", 65, "cutoff")
    if layout_id == "layout_hero":
        big_num, big_lbl, gauge_pct, hero_metric_type = _extract_big_number(combined)
        if not big_num:
            layout_id = "layout_flow"

    return XCardSpec(
        badge=clean_badge,
        conclusion_title=conclusion_title,
        elements=elements,
        takeaway="",
        relation_type=pref_rel,
        mode="noon_pearl",
        footer_right=DEFAULT_X_HANDLE,
        layout_id=layout_id,
        palette_id=palette_id,
        visual_motif=_detect_visual_motif(combined, layout_id),
        hero_metric_type=hero_metric_type,
        left_header=left_header,
        right_header=right_header,
        big_number=big_num,
        big_number_label=big_lbl,
        gauge_pct=gauge_pct,
        extra_meta={"source": "offline_extractor"},
    )


# ---------------------------------------------------------------------------
# Hero Inline SVG Diagrams (25-35% of Card Area)
# ---------------------------------------------------------------------------


def _esc(s: str) -> str:
    return html.escape(s or "", quote=True)


def _title_font_size(title: str) -> int:
    n = _visual_len(title)
    if n <= 13:
        return 58
    if n <= 15:
        return 55
    if n <= 17.5:
        return 52
    return 46


def _big_num_font_size(num_str: str) -> int:
    n = len(num_str)
    if n <= 3:
        return 84
    if n <= 5:
        return 74
    if n <= 7:
        return 60
    return 48


def _render_highlighted_title(title: str, highlight: str = "") -> str:
    """Highlight the key phrase in the thumbnail title with the vivid accent color."""
    if not title:
        return ""
    target = (highlight or "").strip()
    if target and target in title:
        idx = title.index(target)
        before = _esc(title[:idx])
        mid = _esc(target)
        after = _esc(title[idx + len(target):])
        return f'{before}<span class="title-accent">{mid}</span>{after}'

    # Auto-detect quoted phrase (『...』 or 「...」)
    m_q = re.search(r"([『「][^』」]{2,10}[』」](?:の罠|の盲点|の正体)?)", title)
    if m_q:
        t_str = m_q.group(1)
        idx = title.index(t_str)
        return (
            f'{_esc(title[:idx])}'
            f'<span class="title-accent">{_esc(t_str)}</span>'
            f'{_esc(title[idx + len(t_str):])}'
        )

    # Auto-detect prominent number + unit
    m_num = re.search(r"(\d+(?:\.\d+)?(?:%|％|点|秒|°|度|回|倍))", title)
    if m_num:
        t_str = m_num.group(1)
        idx = title.index(t_str)
        return (
            f'{_esc(title[:idx])}'
            f'<span class="title-accent">{_esc(t_str)}</span>'
            f'{_esc(title[idx + len(t_str):])}'
        )

    # Auto-highlight punchy trailing predicate/keyword after は / ほど / より / で
    m_tail = re.search(r"(?:ほど|より|は|が)([^はが]{3,8})$", title)
    if m_tail:
        t_str = m_tail.group(1)
        idx = title.rfind(t_str)
        return (
            f'{_esc(title[:idx])}'
            f'<span class="title-accent">{_esc(t_str)}</span>'
            f'{_esc(title[idx + len(t_str):])}'
        )

    return _esc(title)


def _svg_matrix_ng(p: dict[str, str]) -> str:
    """Large inline SVG for NG side of layout_matrix (downward trend + warning emblem)."""
    return f"""
    <svg class="matrix-svg" viewBox="0 0 460 148" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="ngArea" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#EF4444" stop-opacity="0.34"/>
          <stop offset="100%" stop-color="#EF4444" stop-opacity="0.02"/>
        </linearGradient>
      </defs>
      <!-- Subtle chart grid -->
      <line x1="24" y1="30" x2="436" y2="30" stroke="#334155" stroke-width="1.5" stroke-dasharray="5 6"/>
      <line x1="24" y1="76" x2="436" y2="76" stroke="#334155" stroke-width="1.5" stroke-dasharray="5 6"/>
      <line x1="24" y1="122" x2="436" y2="122" stroke="#475569" stroke-width="2"/>
      <!-- Downward unstable curve -->
      <path d="M 38 42 C 110 38, 155 72, 225 68 C 285 65, 330 105, 412 116 L 412 122 L 38 122 Z" fill="url(#ngArea)"/>
      <path d="M 38 42 C 110 38, 155 72, 225 68 C 285 65, 330 105, 412 116" stroke="#EF4444" stroke-width="5.5" stroke-linecap="round"/>
      <!-- Unstable oscillation markers -->
      <circle cx="135" cy="58" r="7" fill="#1F1726" stroke="#FCA5A5" stroke-width="3.5"/>
      <circle cx="268" cy="79" r="7" fill="#1F1726" stroke="#EF4444" stroke-width="3.5"/>
      <!-- Red Warning Badge on Right -->
      <g transform="translate(358, 22)">
        <polygon points="34,4 66,58 2,58" fill="#EF4444" fill-opacity="0.22" stroke="#EF4444" stroke-width="4" stroke-linejoin="round"/>
        <line x1="34" y1="22" x2="34" y2="40" stroke="#FCA5A5" stroke-width="4.5" stroke-linecap="round"/>
        <circle cx="34" cy="49" r="3" fill="#FCA5A5"/>
      </g>
      <!-- Down arrow head -->
      <polygon points="424,118 405,107 408,125" fill="#EF4444"/>
    </svg>
    """


def _svg_matrix_ok(p: dict[str, str]) -> str:
    """Large inline SVG for OK side of layout_matrix (upward recovery curve + shield check)."""
    return """
    <svg class="matrix-svg" viewBox="0 0 460 148" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="okArea" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.35"/>
          <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.02"/>
        </linearGradient>
      </defs>
      <!-- Subtle chart grid -->
      <line x1="24" y1="30" x2="436" y2="30" stroke="rgba(255,255,255,0.22)" stroke-width="1.5" stroke-dasharray="5 6"/>
      <line x1="24" y1="76" x2="436" y2="76" stroke="rgba(255,255,255,0.22)" stroke-width="1.5" stroke-dasharray="5 6"/>
      <line x1="24" y1="122" x2="436" y2="122" stroke="rgba(255,255,255,0.45)" stroke-width="2"/>
      <!-- Upward recovery curve -->
      <path d="M 38 112 C 115 108, 175 84, 248 56 C 312 32, 360 28, 412 24 L 412 122 L 38 122 Z" fill="url(#okArea)"/>
      <path d="M 38 112 C 115 108, 175 84, 248 56 C 312 32, 360 28, 412 24" stroke="#FFFFFF" stroke-width="6" stroke-linecap="round"/>
      <!-- Glowing milestone nodes -->
      <circle cx="152" cy="92" r="7.5" fill="#FFFFFF" fill-opacity="0.9"/>
      <circle cx="282" cy="44" r="8.5" fill="#FFFFFF"/>
      <circle cx="412" cy="24" r="14" fill="rgba(255,255,255,0.28)"/>
      <circle cx="412" cy="24" r="8" fill="#FFFFFF"/>
      <!-- Check Crest on Top-Left -->
      <g transform="translate(36, 16)">
        <circle cx="30" cy="30" r="28" fill="rgba(255,255,255,0.22)" stroke="#FFFFFF" stroke-width="3.5"/>
        <path d="M 17 31 L 26 40 L 44 21" stroke="#FFFFFF" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>
      </g>
    </svg>
    """


def _svg_hero_ratio(big_num: str, big_lbl: str, pct: int, p: dict[str, str]) -> str:
    """Large Donut Ring + Stacked Ceiling/Ratio Bar SVG for ratio data (e.g. 53% ceiling effect)."""
    r = 104
    cx, cy = 140, 140
    circ = 2.0 * math.pi * r
    fill_len = circ * (pct / 100.0)
    rem_len = max(0.0, circ - fill_len)
    angle_rad = math.radians((pct / 100.0) * 360.0 - 90.0)
    dot_x = cx + r * math.cos(angle_rad)
    dot_y = cy + r * math.sin(angle_rad)
    num_px = _big_num_font_size(big_num or f"{pct}%")
    rem_pct = max(0, 100 - pct)

    return f"""
    <div class="hero-ratio-box">
      <svg class="hero-donut-svg" viewBox="0 0 280 280" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="{p['accent_bright']}"/>
            <stop offset="100%" stop-color="{p['accent_deep']}"/>
          </linearGradient>
        </defs>
        <!-- Outer subtle aura ring -->
        <circle cx="{cx}" cy="{cy}" r="126" stroke="{p['accent']}" stroke-opacity="0.18" stroke-width="2" stroke-dasharray="6 8"/>
        <!-- Base track -->
        <circle cx="{cx}" cy="{cy}" r="{r}" stroke="#334155" stroke-width="24"/>
        <!-- Active ratio arc -->
        <circle cx="{cx}" cy="{cy}" r="{r}" stroke="url(#ringGrad)" stroke-width="24"
                stroke-linecap="round"
                stroke-dasharray="{fill_len:.1f} {rem_len:.1f}"
                transform="rotate(-90 {cx} {cy})"/>
        <!-- Endpoint glowing marker -->
        <circle cx="{dot_x:.1f}" cy="{dot_y:.1f}" r="10" fill="#FFFFFF" stroke="{p['accent']}" stroke-width="4"/>
        <!-- Center big number -->
        <text x="{cx}" y="{cy + 14}" text-anchor="middle" fill="#FFFFFF"
              font-size="{num_px}" font-weight="900" letter-spacing="-2">{_esc(big_num)}</text>
        <text x="{cx}" y="{cy + 48}" text-anchor="middle" fill="{p['accent_bright']}"
              font-size="21" font-weight="800">{_esc(big_lbl)}</text>
      </svg>

      <!-- Intuitive 100% Proportion Bar -->
      <div class="ratio-bar-wrap">
        <div class="ratio-bar-track">
          <div class="ratio-bar-fill" style="width:{pct}%;"><span>{pct}%</span></div>
          <div class="ratio-bar-rest" style="width:{rem_pct}%;"><span>{rem_pct}%</span></div>
        </div>
      </div>
    </div>
    """


def _svg_hero_cutoff(big_num: str, big_lbl: str, pct: int, p: dict[str, str]) -> str:
    """Large Threshold / Risk Curve SVG for cutoff values (e.g. 45点, 13.5秒, <60°)."""
    num_px = _big_num_font_size(big_num or "0")
    x_cut = int(40 + (340 * (pct / 100.0)))
    lbl_html = f'<div class="stat-label">{_esc(big_lbl)}</div>' if big_lbl else ""

    return f"""
    <div class="hero-cutoff-box">
      <div class="stat-value" style="font-size:{num_px}px;">{_esc(big_num)}</div>
      {lbl_html}
      <svg class="hero-cutoff-svg" viewBox="0 0 420 185" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <linearGradient id="riskFill" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="#EF4444" stop-opacity="0.45"/>
            <stop offset="100%" stop-color="{p['accent']}" stop-opacity="0.18"/>
          </linearGradient>
          <linearGradient id="safeFill" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="{p['accent']}" stop-opacity="0.18"/>
            <stop offset="100%" stop-color="#10B981" stop-opacity="0.38"/>
          </linearGradient>
          <clipPath id="leftClip">
            <rect x="24" y="10" width="{x_cut - 24}" height="145"/>
          </clipPath>
          <clipPath id="rightClip">
            <rect x="{x_cut}" y="10" width="{396 - x_cut}" height="145"/>
          </clipPath>
        </defs>
        <!-- Baseline -->
        <line x1="24" y1="150" x2="396" y2="150" stroke="#475569" stroke-width="2.5"/>
        <!-- Distribution Curve (Risk Left / Safe Right) -->
        <path d="M 30 148 C 95 145, 145 36, 210 36 C 275 36, 325 145, 390 148 Z"
              fill="url(#riskFill)" clip-path="url(#leftClip)"/>
        <path d="M 30 148 C 95 145, 145 36, 210 36 C 275 36, 325 145, 390 148 Z"
              fill="url(#safeFill)" clip-path="url(#rightClip)"/>
        <path d="M 30 148 C 95 145, 145 36, 210 36 C 275 36, 325 145, 390 148"
              stroke="#E2E8F0" stroke-width="4" stroke-linecap="round"/>
        <!-- Vertical Cutoff Threshold Line -->
        <line x1="{x_cut}" y1="22" x2="{x_cut}" y2="156" stroke="{p['accent_bright']}" stroke-width="4.5" stroke-dasharray="7 5"/>
        <circle cx="{x_cut}" cy="22" r="10" fill="{p['accent']}" stroke="#FFFFFF" stroke-width="3.5"/>
        <!-- Zone badges -->
        <rect x="30" y="158" width="94" height="24" rx="12" fill="rgba(239,68,68,0.22)"/>
        <text x="77" y="175" text-anchor="middle" fill="#FCA5A5" font-size="14" font-weight="900">要注意域</text>
        <rect x="296" y="158" width="94" height="24" rx="12" fill="rgba(16,185,129,0.22)"/>
        <text x="343" y="175" text-anchor="middle" fill="#6EE7B7" font-size="14" font-weight="900">安定目安</text>
      </svg>
    </div>
    """


def _svg_timeline_mechanism(motif: str, p: dict[str, str]) -> str:
    """
    Large full-width (1128x165) biomechanical mechanism SVG aligned with
    STEP 1 (Cause) -> STEP 2 (Problem/Compensation) -> STEP 3 (Correct Goal).
    """
    accent = p["accent"]
    accent_b = p["accent_bright"]

    if motif == "emg":
        # 3-stage EMG waveform progression: Input -> Abnormal/Flatline EMG -> Balanced Optimal EMG
        return f"""
        <svg class="stage-banner-svg" viewBox="0 0 1120 164" fill="none" xmlns="http://www.w3.org/2000/svg">
          <!-- Stage 1 Box: Trigger Input -->
          <rect x="6" y="8" width="332" height="148" rx="18" fill="#162033" stroke="#334155" stroke-width="2"/>
          <line x1="26" y1="86" x2="318" y2="86" stroke="#334155" stroke-width="1.5" stroke-dasharray="4 5"/>
          <path d="M 30 86 L 78 86 L 94 52 L 110 116 L 128 38 L 146 124 L 164 62 L 182 96 L 210 86 L 310 86"
                stroke="#94A3B8" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
          <circle cx="128" cy="38" r="6" fill="#38BDF8"/>
          <text x="26" y="34" fill="#94A3B8" font-size="16" font-weight="900">入力・動作トリガー</text>

          <!-- Arrow 1 -> 2 -->
          <path d="M 352 82 L 382 82" stroke="#64748B" stroke-width="5" stroke-linecap="round"/>
          <polygon points="392,82 374,71 374,93" fill="#64748B"/>

          <!-- Stage 2 Box: Compensation / Overactivity or Inhibition -->
          <rect x="394" y="8" width="332" height="148" rx="18" fill="#1F1726" stroke="#EF4444" stroke-width="2.5"/>
          <line x1="414" y1="86" x2="706" y2="86" stroke="#4C1D2A" stroke-width="1.5" stroke-dasharray="4 5"/>
          <!-- Red chaotic spike + inhibited flat zone -->
          <path d="M 418 86 L 444 86 L 456 26 L 468 136 L 480 22 L 494 134 L 508 42 L 520 120 L 534 86 L 698 86"
                stroke="#EF4444" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>
          <rect x="546" y="68" width="146" height="36" rx="9" fill="#1F1726" stroke="#EF4444" stroke-width="2" stroke-dasharray="4 3"/>
          <text x="619" y="92" text-anchor="middle" fill="#FCA5A5" font-size="16" font-weight="900">代償・出力低下</text>
          <text x="414" y="34" fill="#FCA5A5" font-size="16" font-weight="900">筋活動の偏り</text>

          <!-- Arrow 2 -> 3 -->
          <path d="M 740 82 L 770 82" stroke="{accent}" stroke-width="5.5" stroke-linecap="round"/>
          <polygon points="780,82 762,70 762,94" fill="{accent}"/>

          <!-- Stage 3 Box: Optimal Balanced EMG -->
          <rect x="782" y="8" width="332" height="148" rx="18" fill="{p['accent_soft']}" stroke="{accent}" stroke-width="3"/>
          <line x1="802" y1="86" x2="1094" y2="86" stroke="{accent}" stroke-opacity="0.3" stroke-width="1.5" stroke-dasharray="4 5"/>
          <path d="M 806 86 Q 842 42, 878 86 T 950 86 T 1022 86 T 1094 86"
                stroke="{accent_b}" stroke-width="5.5" stroke-linecap="round"/>
          <circle cx="878" cy="86" r="7" fill="#FFFFFF" stroke="{accent}" stroke-width="3"/>
          <circle cx="950" cy="86" r="7" fill="#FFFFFF" stroke="{accent}" stroke-width="3"/>
          <circle cx="1022" cy="86" r="7" fill="#FFFFFF" stroke="{accent}" stroke-width="3"/>
          <text x="802" y="34" fill="#FFFFFF" font-size="16" font-weight="900">適正な協調活動</text>
        </svg>
        """

    if motif == "joint":
        # 3-stage Joint Lever & Load Vector Progression
        return f"""
        <svg class="stage-banner-svg" viewBox="0 0 1120 164" fill="none" xmlns="http://www.w3.org/2000/svg">
          <!-- Stage 1: Trigger Load / Angle -->
          <rect x="6" y="8" width="332" height="148" rx="18" fill="#162033" stroke="#334155" stroke-width="2"/>
          <line x1="115" y1="126" x2="178" y2="74" stroke="#94A3B8" stroke-width="10" stroke-linecap="round"/>
          <line x1="178" y1="74" x2="255" y2="112" stroke="#CBD5E1" stroke-width="10" stroke-linecap="round"/>
          <circle cx="178" cy="74" r="14" fill="#0F172A" stroke="#38BDF8" stroke-width="4.5"/>
          <path d="M 218 40 L 194 60" stroke="#38BDF8" stroke-width="4.5" stroke-linecap="round"/>
          <polygon points="187,66 203,62 195,50" fill="#38BDF8"/>
          <text x="26" y="34" fill="#94A3B8" font-size="16" font-weight="900">負荷・角度変化</text>

          <!-- Arrow 1 -> 2 -->
          <path d="M 352 82 L 382 82" stroke="#64748B" stroke-width="5" stroke-linecap="round"/>
          <polygon points="392,82 374,71 374,93" fill="#64748B"/>

          <!-- Stage 2: Joint Shear / Impingement Stress -->
          <rect x="394" y="8" width="332" height="148" rx="18" fill="#1F1726" stroke="#EF4444" stroke-width="2.5"/>
          <line x1="495" y1="132" x2="558" y2="86" stroke="#94A3B8" stroke-width="10" stroke-linecap="round"/>
          <line x1="558" y1="86" x2="642" y2="62" stroke="#FCA5A5" stroke-width="10" stroke-linecap="round"/>
          <circle cx="558" cy="86" r="24" fill="rgba(239,68,68,0.28)" stroke="#EF4444" stroke-width="3" stroke-dasharray="4 3"/>
          <circle cx="558" cy="86" r="11" fill="#EF4444"/>
          <path d="M 558 32 L 558 60" stroke="#EF4444" stroke-width="5" stroke-linecap="round"/>
          <polygon points="558,68 549,54 567,54" fill="#EF4444"/>
          <text x="414" y="34" fill="#FCA5A5" font-size="16" font-weight="900">せん断・代償ストレス</text>

          <!-- Arrow 2 -> 3 -->
          <path d="M 740 82 L 770 82" stroke="{accent}" stroke-width="5.5" stroke-linecap="round"/>
          <polygon points="780,82 762,70 762,94" fill="{accent}"/>

          <!-- Stage 3: Centered Axis & Clean Vector -->
          <rect x="782" y="8" width="332" height="148" rx="18" fill="{p['accent_soft']}" stroke="{accent}" stroke-width="3"/>
          <line x1="888" y1="130" x2="948" y2="82" stroke="#FFFFFF" stroke-width="10" stroke-linecap="round"/>
          <line x1="948" y1="82" x2="1032" y2="82" stroke="{accent_b}" stroke-width="10" stroke-linecap="round"/>
          <circle cx="948" cy="82" r="15" fill="#0F172A" stroke="#FFFFFF" stroke-width="4.5"/>
          <circle cx="948" cy="82" r="6" fill="{accent_b}"/>
          <path d="M 948 34 A 48 48 0 0 1 996 76" stroke="#FFFFFF" stroke-width="4" stroke-dasharray="5 4" fill="none"/>
          <text x="802" y="34" fill="#FFFFFF" font-size="16" font-weight="900">求心位・適正制御</text>
        </svg>
        """

    # Default 'posture' / 'balance' / 'metric': Human Posture Silhouette & Center-of-Mass Progression
    return f"""
    <svg class="stage-banner-svg" viewBox="0 0 1120 164" fill="none" xmlns="http://www.w3.org/2000/svg">
      <!-- Stage 1: Initial Alignment / Trigger -->
      <rect x="6" y="8" width="332" height="148" rx="18" fill="#162033" stroke="#334155" stroke-width="2"/>
      <line x1="172" y1="24" x2="172" y2="144" stroke="#334155" stroke-width="2" stroke-dasharray="4 5"/>
      <!-- Figure 1 (slight forward/start trigger) -->
      <circle cx="176" cy="40" r="13" fill="#94A3B8"/>
      <path d="M 176 55 L 172 98 L 154 138 M 172 98 L 190 138 M 174 66 L 204 82" stroke="#CBD5E1" stroke-width="7.5" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M 218 52 L 246 52" stroke="#38BDF8" stroke-width="4" stroke-linecap="round"/>
      <polygon points="254,52 241,45 241,59" fill="#38BDF8"/>
      <text x="24" y="34" fill="#94A3B8" font-size="16" font-weight="900">起点・動作開始</text>

      <!-- Arrow 1 -> 2 -->
      <path d="M 352 82 L 382 82" stroke="#64748B" stroke-width="5" stroke-linecap="round"/>
      <polygon points="392,82 374,71 374,93" fill="#64748B"/>

      <!-- Stage 2: Compensated / Collapsed Posture -->
      <rect x="394" y="8" width="332" height="148" rx="18" fill="#1F1726" stroke="#EF4444" stroke-width="2.5"/>
      <line x1="560" y1="24" x2="560" y2="144" stroke="#4C1D2A" stroke-width="2" stroke-dasharray="4 5"/>
      <!-- Tilted figure with red deviation arc -->
      <circle cx="596" cy="48" r="13" fill="#FCA5A5"/>
      <path d="M 592 63 L 564 100 L 542 138 M 564 100 L 584 138 M 582 72 L 624 94" stroke="#EF4444" stroke-width="7.5" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M 560 40 A 42 42 0 0 1 592 48" stroke="#EF4444" stroke-width="3.5" stroke-dasharray="4 3"/>
      <circle cx="564" cy="100" r="14" fill="rgba(239,68,68,0.28)" stroke="#EF4444" stroke-width="2.5"/>
      <text x="412" y="34" fill="#FCA5A5" font-size="16" font-weight="900">代償・軸の崩れ</text>

      <!-- Arrow 2 -> 3 -->
      <path d="M 740 82 L 770 82" stroke="{accent}" stroke-width="5.5" stroke-linecap="round"/>
      <polygon points="780,82 762,70 762,94" fill="{accent}"/>

      <!-- Stage 3: Corrected Upright Aligned Posture -->
      <rect x="782" y="8" width="332" height="148" rx="18" fill="{p['accent_soft']}" stroke="{accent}" stroke-width="3"/>
      <!-- Glowing vertical stability axis -->
      <line x1="948" y1="20" x2="948" y2="146" stroke="{accent_b}" stroke-width="3" stroke-dasharray="6 4"/>
      <circle cx="948" cy="38" r="13" fill="#FFFFFF"/>
      <path d="M 948 53 L 948 98 L 932 138 M 948 98 L 964 138 M 948 64 L 926 88 M 948 64 L 970 88" stroke="#FFFFFF" stroke-width="7.5" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="948" cy="96" r="15" fill="{accent}" fill-opacity="0.32" stroke="#FFFFFF" stroke-width="3"/>
      <text x="800" y="34" fill="#FFFFFF" font-size="16" font-weight="900">正中位・適正制御</text>
    </svg>
    """


def _svg_flow_pipeline(p: dict[str, str]) -> str:
    """Large full-width diagnostic flowchart pipeline SVG for layout_flow."""
    accent = p["accent"]
    accent_b = p["accent_bright"]
    return f"""
    <svg class="stage-banner-svg" viewBox="0 0 1120 148" fill="none" xmlns="http://www.w3.org/2000/svg">
      <!-- Connecting spine -->
      <line x1="172" y1="74" x2="948" y2="74" stroke="#334155" stroke-width="6"/>
      <line x1="560" y1="74" x2="948" y2="74" stroke="{accent}" stroke-width="6"/>
      <!-- Node 1: Screen / Check -->
      <circle cx="172" cy="74" r="46" fill="#1E293B" stroke="#64748B" stroke-width="4"/>
      <path d="M 154 74 L 167 87 L 192 60" stroke="#CBD5E1" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>
      <!-- Branch Arrow 1 -> 2 -->
      <polygon points="376,74 356,62 356,86" fill="#64748B"/>
      <!-- Node 2: Filter / Differentiate -->
      <circle cx="560" cy="74" r="46" fill="#1E293B" stroke="{accent_b}" stroke-width="4.5"/>
      <polygon points="538,56 582,56 566,76 566,94 554,90 554,76" fill="{accent_b}" fill-opacity="0.25" stroke="{accent_b}" stroke-width="3.5" stroke-linejoin="round"/>
      <!-- Branch Arrow 2 -> 3 -->
      <polygon points="764,74 744,62 744,86" fill="{accent}"/>
      <!-- Node 3: Target Decision Goal -->
      <circle cx="948" cy="74" r="54" fill="{accent}" fill-opacity="0.22"/>
      <circle cx="948" cy="74" r="42" fill="{accent}" stroke="#FFFFFF" stroke-width="4"/>
      <circle cx="948" cy="74" r="18" stroke="#FFFFFF" stroke-width="4"/>
      <circle cx="948" cy="74" r="6" fill="#FFFFFF"/>
    </svg>
    """


def _svg_grid_alert(p: dict[str, str]) -> str:
    """Large full-width clinical alert radar / pulse wave SVG for layout_grid."""
    return """
    <svg class="stage-banner-svg" viewBox="0 0 1120 144" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="4" y="8" width="1112" height="128" rx="18" fill="#1F1726" stroke="#EF4444" stroke-opacity="0.65" stroke-width="2.5"/>
      <!-- Pulse Wave across banner -->
      <path d="M 28 74 L 220 74 L 244 74 L 262 30 L 282 114 L 304 42 L 322 74 L 510 74 L 532 74 L 552 24 L 572 118 L 594 38 L 614 74 L 810 74 L 832 74 L 852 28 L 872 114 L 892 44 L 912 74 L 1092 74"
            stroke="#EF4444" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>
      <!-- 3 Alert Beacons aligned above cards -->
      <g transform="translate(152, 42)">
        <polygon points="30,4 58,54 2,54" fill="#EF4444" fill-opacity="0.25" stroke="#FCA5A5" stroke-width="3.5" stroke-linejoin="round"/>
        <line x1="30" y1="20" x2="30" y2="36" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
        <circle cx="30" cy="45" r="2.8" fill="#FFFFFF"/>
      </g>
      <circle cx="560" cy="74" r="22" fill="rgba(239,68,68,0.22)" stroke="#EF4444" stroke-width="3"/>
      <circle cx="560" cy="74" r="9" fill="#FCA5A5"/>
      <circle cx="948" cy="74" r="26" fill="rgba(234,88,12,0.32)" stroke="#FB923C" stroke-width="3.5"/>
      <circle cx="948" cy="74" r="11" fill="#FFFFFF"/>
    </svg>
    """


# ---------------------------------------------------------------------------
# 5 High-Impact Dark-Mode HTML Body Renderers
# ---------------------------------------------------------------------------


def _render_body_matrix(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    1. layout_matrix: Symmetric 2 NG (Left dark slate) vs 2 OK (Right vivid accent fill)
       + Large comparative inline SVGs on both panels.
    """
    elems = spec.elements[:MATRIX_ELEMENTS]
    neg_items = [e for e in elems if e.symbol in ("×", "✕", "✖")]
    pos_items = [e for e in elems if e.symbol not in ("×", "✕", "✖")]
    if len(neg_items) != 2 or len(pos_items) != 2:
        half = len(elems) // 2
        neg_items = elems[:half] if half else elems[:2]
        pos_items = elems[half:] if half else elems[2:]
    neg_items = neg_items[:2]
    pos_items = pos_items[:2]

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
            <div class="split-head is-ok">{_esc(el.focus)}</div>
            <div class="split-sub is-ok">{_esc(el.interpretation)}</div>
          </div>
        </div>
        """
        for el in pos_items
    )

    left_h = spec.left_header or "NGパターン"
    right_h = spec.right_header or "正解パターン"

    return f"""
    <div class="split-stage">
      <div class="split-panel panel-ng">
        <div class="panel-header ng-head">
          <span class="head-chip is-ng">NG</span>
          <span>{_esc(left_h)}</span>
        </div>
        <div class="matrix-svg-wrap">{_svg_matrix_ng(p)}</div>
        <div class="split-list">{ng_html}</div>
      </div>

      <div class="vs-bridge">
        <div class="vs-circle">VS</div>
      </div>

      <div class="split-panel panel-ok">
        <div class="panel-header ok-head">
          <span class="head-chip is-ok">OK</span>
          <span>{_esc(right_h)}</span>
        </div>
        <div class="matrix-svg-wrap is-ok">{_svg_matrix_ok(p)}</div>
        <div class="split-list">{ok_html}</div>
      </div>
    </div>
    """


def _render_body_hero(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    2. layout_hero: Giant Ratio Donut/Bar SVG (ratio) OR Cutoff Curve SVG (cutoff)
       + 3 right-hand insight cards with the final conclusion card filled in vivid accent.
    """
    big_num = spec.big_number or ""
    big_lbl = spec.big_number_label or ""
    pct = max(5, min(98, int(spec.gauge_pct or 65)))
    metric_type = spec.hero_metric_type or _detect_hero_metric_type(big_num, big_lbl)

    if metric_type == "ratio":
        left_visual = _svg_hero_ratio(big_num or f"{pct}%", big_lbl, pct, p)
    else:
        left_visual = _svg_hero_cutoff(big_num, big_lbl, pct, p)

    elems = spec.elements[:MAX_ELEMENTS]
    rows_html = "".join(
        f"""
        <div class="hero-row {'is-goal' if idx == len(elems) else ''}">
          <div class="hero-idx {'is-goal' if idx == len(elems) else ''}">0{idx}</div>
          <div class="hero-row-body">
            <div class="hero-row-focus {'is-goal' if idx == len(elems) else ''}">{_esc(el.focus)}</div>
            <div class="hero-row-interp {'is-goal' if idx == len(elems) else ''}">{_esc(el.interpretation)}</div>
          </div>
        </div>
        """
        for idx, el in enumerate(elems, start=1)
    )

    return f"""
    <div class="hero-stage">
      <div class="stat-spotlight">
        {left_visual}
      </div>
      <div class="hero-insights">
        {rows_html}
      </div>
    </div>
    """


def _render_body_timeline(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    5. layout_timeline: Large top Biomechanical SVG Banner (25-30% area)
       + 3 strict causal cards: STEP1 (Cause) -> STEP2 (Problem/Compensation) -> STEP3 (Accent-Filled Goal).
    """
    elems = spec.elements[:MAX_ELEMENTS]
    banner_svg = _svg_timeline_mechanism(spec.visual_motif, p)
    role_defaults = ("原因", "代償・問題", "評価・介入")

    cards: list[str] = []
    for idx, el in enumerate(elems, start=1):
        is_problem = idx == 2
        is_goal = idx == len(elems)
        cls = "is-goal" if is_goal else ("is-problem" if is_problem else "is-cause")
        pill_tag = el.label if el.label else role_defaults[min(idx - 1, 2)]
        cards.append(
            f"""
            <div class="chain-card {cls}">
              <div class="chain-top">
                <span class="chain-num {cls}">0{idx}</span>
                <span class="chain-tag {cls}">{_esc(pill_tag)}</span>
              </div>
              <div class="chain-focus {cls}">{_esc(el.focus)}</div>
              <div class="chain-interp {cls}">{_esc(el.interpretation)}</div>
            </div>
            """
        )
        if not is_goal:
            cards.append(f'<div class="chain-arrow {"is-hot" if is_problem else ""}">▶</div>')

    return f"""
    <div class="timeline-stage">
      <div class="banner-svg-wrap">{banner_svg}</div>
      <div class="chain-row">{"".join(cards)}</div>
    </div>
    """


def _render_body_flow(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    3. layout_flow: Large Diagnostic Pipeline SVG + 3 step cards with right-end vivid accent goal card.
    """
    elems = spec.elements[:MAX_ELEMENTS]
    banner_svg = _svg_flow_pipeline(p)
    nodes: list[str] = []
    for idx, el in enumerate(elems, start=1):
        is_goal = idx == len(elems)
        cls = "is-goal" if is_goal else ""
        label_html = f'<span class="flow-tag {cls}">{_esc(el.label)}</span>' if el.label else ""
        nodes.append(
            f"""
            <div class="flow-card {cls}">
              <div class="flow-top">
                <span class="flow-num {cls}">0{idx}</span>
                {label_html}
              </div>
              <div class="flow-focus {cls}">{_esc(el.focus)}</div>
              <div class="flow-interp {cls}">{_esc(el.interpretation)}</div>
            </div>
            """
        )
        if not is_goal:
            nodes.append('<div class="chain-arrow is-hot">▶</div>')

    return f"""
    <div class="timeline-stage">
      <div class="banner-svg-wrap">{banner_svg}</div>
      <div class="chain-row">{"".join(nodes)}</div>
    </div>
    """


def _render_body_grid(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    4. layout_grid: Large Clinical Alert Pulse SVG + 3 alert cards with critical action card filled.
    """
    elems = spec.elements[:MAX_ELEMENTS]
    banner_svg = _svg_grid_alert(p)
    cards = "".join(
        f"""
        <div class="alert-card {'is-critical' if idx == len(elems) else ''}">
          <div class="alert-top">
            <span class="alert-num {'is-critical' if idx == len(elems) else ''}">⚠ 0{idx}</span>
            {f'<span class="alert-tag {"is-critical" if idx == len(elems) else ""}">{_esc(el.label)}</span>' if el.label else ''}
          </div>
          <div class="alert-focus {'is-critical' if idx == len(elems) else ''}">{_esc(el.focus)}</div>
          <div class="alert-interp {'is-critical' if idx == len(elems) else ''}">{_esc(el.interpretation)}</div>
        </div>
        """
        for idx, el in enumerate(elems, start=1)
    )
    return f"""
    <div class="timeline-stage">
      <div class="banner-svg-wrap">{banner_svg}</div>
      <div class="alert-row">{cards}</div>
    </div>
    """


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
    title_html = _render_highlighted_title(spec.conclusion_title, spec.title_highlight)
    is_alert = layout_id == "layout_grid"
    accent_bar_color = p["neg_strong"] if is_alert else p["accent"]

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
      radial-gradient(rgba(148, 163, 184, 0.11) 1.3px, transparent 1.3px),
      radial-gradient(circle at 86% 14%, {p["bg_glow_1"]} 0%, transparent 46%),
      radial-gradient(circle at 12% 88%, {p["bg_glow_2"]} 0%, transparent 46%);
    background-size: 24px 24px, 100% 100%, 100% 100%;
    font-family: "Hiragino Kaku Gothic ProN", "Hiragino Sans", "Noto Sans CJK JP", "Noto Sans JP", "Yu Gothic", sans-serif;
    color: {p["text"]};
    position: relative;
  }}

  /* Top high-contrast accent bar */
  .top-bar {{
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 8px;
    background: linear-gradient(90deg, {accent_bar_color} 0%, {p["accent_bright"]} 60%, {p["secondary"]} 100%);
  }}

  .canvas {{
    width: {CARD_WIDTH}px;
    height: {CARD_HEIGHT}px;
    padding: 20px 34px 22px;
    display: flex;
    flex-direction: column;
    gap: 14px;
    overflow: hidden;
  }}

  /* Header: Compact meta + Thumbnail-Grade 52-58px Bold Title */
  .header {{
    display: flex;
    flex-direction: column;
    gap: 6px;
    flex-shrink: 0;
  }}
  .header-meta {{
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .cat-badge {{
    display: inline-flex;
    align-items: center;
    padding: 5px 16px;
    border-radius: 999px;
    background: {p["accent_soft"]};
    border: 1.5px solid {accent_bar_color};
    color: {p["accent_bright"]};
    font-size: 17px;
    font-weight: 900;
    letter-spacing: 0.05em;
  }}
  .handle {{
    font-size: 18px;
    font-weight: 800;
    color: {p["dim"]};
    letter-spacing: 0.03em;
  }}
  .title {{
    font-size: {title_px}px;
    font-weight: 900;
    line-height: 1.14;
    color: #FFFFFF;
    letter-spacing: -0.025em;
    word-break: normal;
    overflow-wrap: anywhere;
    line-break: strict;
    text-wrap: balance;
    text-shadow: 0 4px 18px rgba(0, 0, 0, 0.35);
  }}
  .title-accent {{
    color: {p["accent_bright"]};
  }}

  /* Main Stage (No bottom footer bar — full vertical canvas!) */
  .main-stage {{
    flex: 1;
    display: flex;
    min-height: 0;
    min-width: 0;
    overflow: hidden;
  }}

  /* =========================================================
     1. layout_matrix: Symmetric 2 NG vs 2 OK + Hero SVGs
     ========================================================= */
  .split-stage {{
    width: 100%;
    height: 100%;
    display: flex;
    align-items: stretch;
    gap: 0;
    min-height: 0;
    min-width: 0;
  }}
  .split-panel {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    border-radius: 22px;
    padding: 18px 22px 18px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .panel-ng {{
    background: {p["surface"]};
    border: 2.5px solid {p["neg_border"]};
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.32);
  }}
  .panel-ok {{
    background: {p["hero_grad"]};
    border: 2.5px solid rgba(255, 255, 255, 0.35);
    box-shadow: 0 14px 36px {p["hero_shadow"]};
  }}
  .panel-header {{
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 27px;
    font-weight: 900;
    line-height: 1.15;
    flex-shrink: 0;
  }}
  .ng-head {{ color: {p["neg_text"]}; }}
  .ok-head {{ color: #FFFFFF; }}
  .head-chip {{
    font-size: 16px;
    font-weight: 900;
    padding: 4px 12px;
    border-radius: 8px;
    letter-spacing: 0.06em;
  }}
  .head-chip.is-ng {{ background: {p["neg_strong"]}; color: #FFFFFF; }}
  .head-chip.is-ok {{ background: rgba(15, 23, 42, 0.28); color: #FFFFFF; border: 1.5px solid rgba(255,255,255,0.5); }}

  .matrix-svg-wrap {{
    height: 142px;
    flex-shrink: 0;
    background: rgba(15, 23, 42, 0.55);
    border-radius: 16px;
    padding: 4px 8px;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .matrix-svg-wrap.is-ok {{
    background: rgba(15, 23, 42, 0.18);
  }}
  .matrix-svg {{
    width: 100%;
    height: 100%;
  }}

  .split-list {{
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 10px;
  }}
  .split-item {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 12px 16px;
    border-radius: 14px;
  }}
  .split-txt {{
    min-width: 0;
    flex: 1;
  }}
  .split-item.is-ng {{
    background: rgba(15, 23, 42, 0.55);
    border-left: 6px solid {p["neg_strong"]};
  }}
  .split-item.is-ok {{
    background: rgba(255, 255, 255, 0.16);
    border: 1.5px solid rgba(255, 255, 255, 0.28);
  }}
  .split-icon {{
    width: 44px;
    height: 44px;
    border-radius: 12px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 26px;
    font-weight: 900;
    flex-shrink: 0;
  }}
  .split-icon.is-ng {{ background: {p["neg_strong"]}; color: #FFFFFF; }}
  .split-icon.is-ok {{ background: #FFFFFF; color: {p["accent_deep"]}; }}
  .split-head {{
    font-size: 28px;
    font-weight: 900;
    color: #FFFFFF;
    line-height: 1.2;
    word-break: normal;
    overflow-wrap: anywhere;
    line-break: strict;
    text-wrap: balance;
  }}
  .split-sub {{
    font-size: 22px;
    font-weight: 700;
    color: {p["muted"]};
    margin-top: 4px;
    line-height: 1.25;
    word-break: normal;
    overflow-wrap: anywhere;
    line-break: strict;
    text-wrap: balance;
  }}
  .split-sub.is-ok {{
    color: rgba(255, 255, 255, 0.94);
    font-weight: 800;
  }}

  .vs-bridge {{
    align-self: center;
    margin: 0 -22px;
    z-index: 10;
    flex-shrink: 0;
  }}
  .vs-circle {{
    width: 72px;
    height: 72px;
    border-radius: 50%;
    background: {p["bg"]};
    color: #FFFFFF;
    border: 4px solid {p["accent_bright"]};
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 26px;
    font-weight: 900;
    letter-spacing: 0.04em;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.48);
  }}

  /* =========================================================
     2. layout_hero: Ratio Donut / Cutoff Curve SVG + 3 Cards
     ========================================================= */
  .hero-stage {{
    width: 100%;
    height: 100%;
    display: flex;
    gap: 22px;
    align-items: stretch;
    min-height: 0;
    min-width: 0;
  }}
  .stat-spotlight {{
    width: 44%;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    background: {p["surface"]};
    border: 2.5px solid {p["border"]};
    border-radius: 24px;
    padding: 20px 22px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    box-shadow: 0 14px 32px rgba(0, 0, 0, 0.34);
  }}
  .hero-ratio-box {{
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}
  .hero-donut-svg {{
    width: 330px;
    height: 330px;
  }}
  .ratio-bar-wrap {{
    width: 100%;
    padding: 0 8px;
  }}
  .ratio-bar-track {{
    width: 100%;
    height: 36px;
    border-radius: 12px;
    overflow: hidden;
    display: flex;
    background: #0F172A;
    border: 2px solid #334155;
  }}
  .ratio-bar-fill {{
    background: {p["hero_grad"]};
    color: #FFFFFF;
    font-size: 19px;
    font-weight: 900;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .ratio-bar-rest {{
    background: #1E293B;
    color: #94A3B8;
    font-size: 17px;
    font-weight: 800;
    display: flex;
    align-items: center;
    justify-content: center;
  }}

  .hero-cutoff-box {{
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
  }}
  .stat-value {{
    font-weight: 900;
    line-height: 1.02;
    color: {p["accent_bright"]};
    letter-spacing: -0.03em;
    text-shadow: 0 6px 24px {p["hero_shadow"]};
  }}
  .stat-label {{
    font-size: 24px;
    font-weight: 900;
    color: #FFFFFF;
  }}
  .hero-cutoff-svg {{
    width: 100%;
    height: 190px;
    margin-top: 4px;
  }}

  .hero-insights {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 14px;
  }}
  .hero-row {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    background: {p["surface"]};
    border: 2px solid {p["border"]};
    border-left: 8px solid {p["accent"]};
    border-radius: 18px;
    padding: 16px 22px;
    display: flex;
    align-items: center;
    gap: 18px;
    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.25);
  }}
  .hero-row-body {{
    min-width: 0;
    flex: 1;
  }}
  .hero-row.is-goal {{
    background: {p["hero_grad"]};
    border: 2.5px solid rgba(255, 255, 255, 0.35);
    box-shadow: 0 12px 30px {p["hero_shadow"]};
  }}
  .hero-idx {{
    font-size: 36px;
    font-weight: 900;
    color: {p["accent_bright"]};
    line-height: 1;
    min-width: 52px;
    flex-shrink: 0;
  }}
  .hero-idx.is-goal {{ color: rgba(255, 255, 255, 0.92); }}
  .hero-row-focus {{
    font-size: 30px;
    font-weight: 900;
    color: #FFFFFF;
    line-height: 1.2;
    word-break: normal;
    overflow-wrap: anywhere;
    line-break: strict;
    text-wrap: balance;
  }}
  .hero-row-interp {{
    font-size: 23px;
    font-weight: 700;
    color: {p["muted"]};
    margin-top: 6px;
    line-height: 1.28;
    word-break: normal;
    overflow-wrap: anywhere;
    line-break: strict;
    text-wrap: balance;
  }}
  .hero-row-interp.is-goal {{
    color: rgba(255, 255, 255, 0.96);
    font-weight: 800;
  }}

  /* =========================================================
     3/4/5. layout_timeline, layout_flow, layout_grid Shared Stage
     ========================================================= */
  .timeline-stage {{
    width: 100%;
    height: 100%;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }}
  .banner-svg-wrap {{
    height: 158px;
    flex-shrink: 0;
    width: 100%;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .stage-banner-svg {{
    width: 100%;
    height: 100%;
  }}
  .chain-row {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    display: flex;
    align-items: stretch;
    gap: 12px;
  }}
  .chain-card, .flow-card {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    border-radius: 22px;
    padding: 20px 22px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 12px;
    background: {p["surface"]};
    border: 2.5px solid {p["border"]};
    box-shadow: 0 10px 24px rgba(0, 0, 0, 0.28);
  }}
  .chain-card.is-problem {{
    background: {p["neg_bg"]};
    border: 2.5px solid {p["neg_border"]};
  }}
  .chain-card.is-goal, .flow-card.is-goal {{
    background: {p["hero_grad"]};
    border: 2.5px solid rgba(255, 255, 255, 0.35);
    box-shadow: 0 14px 34px {p["hero_shadow"]};
  }}
  .chain-top, .flow-top, .alert-top {{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
  }}
  .chain-num, .flow-num {{
    font-size: 20px;
    font-weight: 900;
    padding: 5px 14px;
    border-radius: 999px;
    background: #334155;
    color: #F8FAFC;
    flex-shrink: 0;
  }}
  .chain-num.is-problem {{ background: {p["neg_strong"]}; color: #FFFFFF; }}
  .chain-num.is-goal, .flow-num.is-goal {{ background: #FFFFFF; color: {p["accent_deep"]}; }}

  .chain-tag, .flow-tag {{
    font-size: 18px;
    font-weight: 900;
    color: {p["dim"]};
  }}
  .chain-tag.is-problem {{ color: {p["neg_text"]}; }}
  .chain-tag.is-goal, .flow-tag.is-goal {{ color: rgba(255, 255, 255, 0.94); }}

  .chain-focus, .flow-focus {{
    font-size: 30px;
    font-weight: 900;
    color: #FFFFFF;
    line-height: 1.2;
    word-break: normal;
    overflow-wrap: anywhere;
    line-break: strict;
    text-wrap: balance;
  }}
  .chain-focus.is-problem {{ color: {p["neg_text"]}; }}
  .chain-focus.is-goal, .flow-focus.is-goal {{ font-size: 31px; color: #FFFFFF; }}

  .chain-interp, .flow-interp {{
    font-size: 23px;
    font-weight: 700;
    color: {p["muted"]};
    line-height: 1.32;
    word-break: normal;
    overflow-wrap: anywhere;
    line-break: strict;
    text-wrap: balance;
  }}
  .chain-interp.is-goal, .flow-interp.is-goal {{
    font-size: 23px;
    font-weight: 800;
    color: rgba(255, 255, 255, 0.96);
  }}
  .chain-arrow {{
    align-self: center;
    font-size: 30px;
    font-weight: 900;
    color: #64748B;
    flex-shrink: 0;
  }}
  .chain-arrow.is-hot {{
    color: {p["accent_bright"]};
  }}

  /* Alert Grid Cards */
  .alert-row {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    display: flex;
    gap: 16px;
  }}
  .alert-card {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    background: {p["surface"]};
    border: 2.5px solid {p["neg_border"]};
    border-top: 8px solid {p["neg_strong"]};
    border-radius: 22px;
    padding: 20px 22px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 12px;
    box-shadow: 0 10px 24px rgba(0, 0, 0, 0.28);
  }}
  .alert-card.is-critical {{
    background: linear-gradient(145deg, #DC2626 0%, #EA580C 100%);
    border: 2.5px solid rgba(255, 255, 255, 0.35);
    box-shadow: 0 14px 34px rgba(220, 38, 38, 0.38);
  }}
  .alert-num {{
    background: {p["neg_strong"]};
    color: #FFFFFF;
    font-size: 19px;
    font-weight: 900;
    padding: 5px 14px;
    border-radius: 10px;
    flex-shrink: 0;
  }}
  .alert-num.is-critical {{
    background: #FFFFFF;
    color: #DC2626;
  }}
  .alert-tag {{
    font-size: 17px;
    font-weight: 900;
    color: {p["neg_text"]};
  }}
  .alert-tag.is-critical {{ color: rgba(255, 255, 255, 0.95); }}
  .alert-focus {{
    font-size: 30px;
    font-weight: 900;
    color: #FFFFFF;
    line-height: 1.22;
    word-break: normal;
    overflow-wrap: anywhere;
    line-break: strict;
    text-wrap: balance;
  }}
  .alert-interp {{
    font-size: 23px;
    font-weight: 700;
    color: {p["muted"]};
    line-height: 1.32;
    word-break: normal;
    overflow-wrap: anywhere;
    line-break: strict;
    text-wrap: balance;
  }}
  .alert-interp.is-critical {{
    color: rgba(255, 255, 255, 0.96);
    font-weight: 800;
  }}
</style>
</head>
<body>
  <div class="top-bar"></div>
  <div class="canvas">
    <div class="header">
      <div class="header-meta">
        <span class="cat-badge">{_esc(spec.badge)}</span>
        <span class="handle">{_esc(spec.footer_right)}</span>
      </div>
      <div class="title">{title_html}</div>
    </div>

    <div class="main-stage">
      {body_html}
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
2. Write ONLY 1 to 2 short English sentences describing subtle, clean motion-graphics animation (e.g., gentle glow along directional arrows, smooth pulse on the highlighted SVG diagram, sequential card highlights leading to the bright accent goal card).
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
    parts = [spec.badge, spec.conclusion_title, spec.big_number, spec.big_number_label]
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
            "Clean locked-off motion graphics animation: gently pulse the left NG graphic, "
            "glide a bright light pulse across the central VS badge from left to right, "
            "and softly illuminate the highlighted right OK panel."
        )
    if layout_id == "layout_hero":
        return (
            "Subtle locked-off motion graphics animation: smoothly trace light along the left hero SVG chart, "
            "then sequentially highlight the right cards from top to bottom, finishing with a warm glow on the bottom accent card."
        )
    if layout_id == "layout_grid":
        return (
            "Calm locked-off alert motion graphics animation: send a subtle pulse wave across the top alert graphic, "
            "then highlight the three warning cards from left to right, emphasizing the right critical card."
        )
    if layout_id in ("layout_flow", "layout_timeline"):
        if has_msk_motion:
            return (
                "Smooth locked-off sequential motion graphics animation: glide subtle glowing energy along the top mechanism diagram "
                "and directional arrows from left to right, culminating in a warm highlight on the right accent goal card."
            )
        return (
            "Calm locked-off step-by-step motion graphics animation: softly illuminate the top flowchart nodes "
            "and cards in sequence from left to right, finishing with a clean glow on the right accent goal card."
        )
    return (
        "Subtle locked-off editorial motion graphics animation: gently illuminate the visual diagram "
        "and cards from left to right, finishing with a soft glow on the accent goal card."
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
        reasons.append("因果関係・NG vs OK対比を視覚化した図解")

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
    parser.add_argument("--topic", default="大きく動かすほど体幹はサボる")
    parser.add_argument(
        "--post",
        default=(
            "座位で体幹を大きく傾けさせているのに、実は体幹筋がサボっている場面があります。\n\n"
            "・大振幅ほど上肢支持や受動組織に逃げやすい\n"
            "・狙うべきは骨盤と胸郭の分離\n"
            "・座骨荷重が崩れる境界を先に押さえる\n\n"
            "NGと正解の分かれ目は下の図で確認できます👇"
        ),
    )
    parser.add_argument("--domain", default="運動器リハ")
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
