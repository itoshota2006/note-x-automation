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
import http.client
import json
import math
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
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

MAX_TITLE_CHARS = 22
MAX_FOCUS_CHARS = 18
MAX_INTERP_CHARS = 38
MAX_HEADER_CHARS = 12
MAX_LABEL_CHARS = 8
MAX_BADGE_CHARS = 26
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
    "posture",          # layout_timeline: 人の立位・歩行・代償・正中位のピクトグラム
    "joint",            # layout_timeline: 関節軸・角度・荷重ベクトルの図解
    "emg",              # layout_timeline: 筋活動・筋電図波形・協調活動
    "flow_eval",        # layout_flow: スクリーニング→鑑別フィルタ→判定ターゲット
    "cluster_test",     # layout_flow: 複数テスト項目統合→組み合わせ判定→確度UP
    "compare_chart",    # layout_matrix: NG低下曲線 vs OK回復曲線の比較グラフ
    "compare_load",     # layout_matrix: NG過負荷/不足バー vs OK適正漸増バーの比較グラフ
    "compare_posture",  # layout_matrix: NG代償姿勢ピクトグラム vs OK正中位ピクトグラム
    "metric",           # layout_hero: 割合ドーナツ/棒グラフ または カットオフ曲線ゲージ
    "alert",            # layout_grid: 危険サイン・パルス警告波形
)

VISUAL_MOTIF_LABELS: dict[str, str] = {
    "posture": "立位・代償・正中位ピクトグラム",
    "joint": "関節軸・荷重ベクトル図",
    "emg": "筋活動・EMG波形図",
    "flow_eval": "診断・評価フローアイコン",
    "cluster_test": "テストクラスター統合アイコン",
    "compare_chart": "NG低下 vs OK回復 比較グラフ",
    "compare_load": "NG負荷ミス vs OK適正漸増 比較バー",
    "compare_posture": "NG代償姿勢 vs OK正中位 ピクトグラム",
    "metric": "割合・カットオフゲージ図",
    "alert": "危険サイン・パルス警告波形",
}

LAYOUT_COMPATIBLE_MOTIFS: dict[str, tuple[str, ...]] = {
    "layout_timeline": ("posture", "joint", "emg"),
    "layout_flow": ("flow_eval", "cluster_test"),
    "layout_matrix": ("compare_chart", "compare_load", "compare_posture"),
    "layout_hero": ("metric",),
    "layout_grid": ("alert",),
}

# Internal labels for logs/email metadata ONLY — NEVER rendered inside the PNG image.
LAYOUT_LABELS: dict[str, str] = {
    "layout_matrix": "NG例 vs OK例（左右対比スプリット型）",
    "layout_hero": "数値・割合／カットオフ（ビッグナンバー型）",
    "layout_flow": "分岐・判断フロー（評価手順・判定フロー型）",
    "layout_grid": "現場チェックリスト・リスク管理（チェック型）",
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
        "alert_bg": "#1F1726",
        "alert_border": "#EF4444",
        "alert_strong": "#EF4444",
        "alert_bright": "#FCA5A5",
        "alert_text": "#FCA5A5",
        "alert_soft": "rgba(239, 68, 68, 0.22)",
        "alert_beacon_fill": "rgba(234, 88, 12, 0.32)",
        "alert_beacon_stroke": "#FB923C",
        "alert_critical_grad": "linear-gradient(145deg, #DC2626 0%, #EA580C 100%)",
        "alert_critical_shadow": "rgba(220, 38, 38, 0.38)",
        "alert_critical_num": "#DC2626",
        "alert_bar": "#EF4444",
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
        "alert_bg": "#1F1726",
        "alert_border": "#EF4444",
        "alert_strong": "#EF4444",
        "alert_bright": "#FCA5A5",
        "alert_text": "#FCA5A5",
        "alert_soft": "rgba(239, 68, 68, 0.22)",
        "alert_beacon_fill": "rgba(234, 88, 12, 0.32)",
        "alert_beacon_stroke": "#FB923C",
        "alert_critical_grad": "linear-gradient(145deg, #DC2626 0%, #EA580C 100%)",
        "alert_critical_shadow": "rgba(220, 38, 38, 0.38)",
        "alert_critical_num": "#DC2626",
        "alert_bar": "#EF4444",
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
        "secondary": "#3B82F6",
        "neg_bg": "#1F1726",
        "neg_border": "#EF4444",
        "neg_strong": "#EF4444",
        "neg_text": "#FCA5A5",
        "neg_soft": "rgba(239, 68, 68, 0.16)",
        "alert_bg": "#0F2537",
        "alert_border": "#06B6D4",
        "alert_strong": "#06B6D4",
        "alert_bright": "#38BDF8",
        "alert_text": "#67E8F9",
        "alert_soft": "rgba(6, 182, 212, 0.22)",
        "alert_beacon_fill": "rgba(56, 189, 248, 0.28)",
        "alert_beacon_stroke": "#38BDF8",
        "alert_critical_grad": "linear-gradient(145deg, #0284C7 0%, #06B6D4 100%)",
        "alert_critical_shadow": "rgba(6, 182, 212, 0.38)",
        "alert_critical_num": "#0284C7",
        "alert_bar": "#06B6D4",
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
提供された臨床記事・知見から、「投稿本文の要約」ではなく**「画像単体でインプット・保存できる視覚的な図解」**となるサムネ級カード専用JSONを設計してください。

【最重要デザインルール（本文との役割分離＆スキャン性最優先＆文字切れ・単語割れ完全禁止）】
- **本文と画像の役割分離（厳守）**：
  - 投稿本文で書いた箇条書きをそのまま画像に要約・転記することは**絶対禁止**。
  - 投稿本文では「課題・結論・要点」を伝え、画像（図解カード）には本文に書ききれなかった**「現場ですぐ使える具体例・記録項目・判断基準」**を入れること。
  - X投稿文の機械的抜粋・ぶつ切りではなく、臨床元データから図解専用に独立して構造化すること。
- **1要素内は極力削る（10〜15文字程度の体言止め・スキャン重視）**：
  - 「箱に長い説明文を並べるだけ」の図解は禁止。ぱっと見て一瞬でスキャンできる情報密度にすること。
  - 冗長な説明文・作文を省き、**10〜15文字程度の短い体言止め**（複数項目を並べる場合は `\\n` で改行した短いリスト）で具体例・数値・記録項目・判断基準を示すこと。
- **単語・文節の途中切れ絶対禁止**：文字数超過による途中切断（例：「陽」「立脚初期〜中」「A陽性・患側回旋」など助詞・単語の途中で切れる表現）は厳禁。必ず各スロットの文字数上限内に収まる、意味が完結した自然な日本語フレーズで書くこと。
- **単語割れ（例：「骨 / 盤回旋」「歩 / 幅」）防止**：可能な限り1行で収まる簡潔な表現、または自然な文節の区切りで改行（`\\n`）を入れても読みやすい短文設計にすること。
- 【スロット別 文字数上限（全角換算・厳守）】
  - `badge`（左上バッジ・任意〜推奨）：**全角24文字以内**。元データ・本文で具体的な疾患名・術式名・評価名（例：腰部脊柱管狭窄症（LSS）、TKA術後、変性半月板断裂など）を扱っている場合、`conclusion_title` に含めないときは**必ず `badge` に含める**（例：`臨床評価｜腰部脊柱管狭窄症（LSS）`）。
  - `conclusion_title`：記事タイトルの丸コピペ禁止。**全角12〜20文字以内**のサムネ級タイトル（疑問形・途中切れ禁止）。画像単体で保存・引用されたときに文脈が分かるよう、対象疾患名・術式名・評価名は `conclusion_title` または `badge` のいずれかに**必ず**含めること。
  - `title_highlight`：`conclusion_title` 内でアクセント色で強調する最重要語句（必ず部分文字列）。
  - 各要素の `label`：**全角8文字以内**の短い項目タグ（例：「観察ポイント」「基準値・症状」「即中止基準」「測定条件」「記録項目」「NG設定」「OK設定」）。
  - 各要素の `focus`：**全角10〜15文字以内**（上限16文字、`layout_matrix` は**全角10〜12文字以内**推奨）の完結した短い体言止め見出し。
  - 各要素の `interpretation`：**10〜15文字程度の体言止めフレーズ**を基本とし（最大でも全角28文字以内目安、2項目を箇条書き風に並べる場合は `\\n` で改行）、現場ですぐ使える具体例・記録項目・判断基準のみを短く記載すること（句点「。」不要）。
    - **具体化ルール（厳守）**：中止基準や評価ポイントで「明確な閾値を設ける」「安全に配慮する」「適切に管理する」等の抽象表現だけで終わらせず、臨床で使える具体例（例：`下肢痛・しびれ増悪で即中止\\n脱力・ふらつき出現時も中断`）を必ず入れること。
    - **日本語表記ルール（厳守）**：箇条書きやカード文言で助詞の「や」を2回以上連続させない（NG例：「腫脹や熱感やAMI」→ OK例：「腫脹・熱感・AMI」のように中黒「・」や読点「、」を使う）。
  - `left_header` / `right_header`（`layout_matrix` 時のみ）：**全角10文字以内**。
- スロット間での文言重複は絶対禁止（同じ単語やフレーズを別カードで繰り返さない）。

【図解タイプの優先使い分け（箱に文章を並べるだけからの脱却）】
テーマに応じて以下の**優先3パターン（A・B・C）**を積極的に使い分けること：
  - **(A) NG例 vs OK例の左右対比 → `"layout_matrix"`**（優先）：間違いやすい設定・やり方 vs 正しい設定・臨床の正解軸を左右2項目ずつ（計4項目）で対比する。
  - **(B) 分岐・フロー型 → `"layout_flow"`**（優先）：`観察ポイント → 基準値・症状 → 即中止 or 継続` などの判断手順・評価フロー・時期別フェーズ管理を矢印でつなぐ。
  - **(C) 現場チェックリスト型 → `"layout_grid"`**（優先）：説明文を省き、そのまま現場で使える確認・記録項目や安全管理・中止基準を短く並べる。
  - 補助レイアウト（該当テーマ時のみ使用）：
    - `"layout_hero"` : 明確な臨床基準数値・割合・カットオフ値（53%、45点、13.5秒、28kg、5回 等）がある場合のみ（単なる項目数「3原則の3」等は絶対禁止）。
    - `"layout_timeline"` : **動作・姿勢・関節・筋活動の因果メカニズム**（STEP1原因 → STEP2代償・問題 → STEP3評価・介入の正解）に限定。時期別フェーズ管理や術後プロトコルでは使用禁止（代わりに `layout_flow` を選ぶこと）。
  ※「直近で使用済み（回避指定）」のレイアウトが指示された場合は、それ以外からテーマに最も合うレイアウトを選ぶこと。

【visual_motif の選択（レイアウトとの整合性厳守）】
  - `layout_matrix` 時：`"compare_chart"` / `"compare_load"` / `"compare_posture"`
  - `layout_flow` 時：`"flow_eval"` / `"cluster_test"`
  - `layout_grid` 時：`"alert"`
  - `layout_hero` 時：`"metric"`
  - `layout_timeline` 時：`"posture"`（歩行・姿勢・体幹・骨盤・起立・バランスなど「動作・アライメントの遷移」を直接扱うトピックのみ。時期別フェーズ管理では使用禁止） / `"joint"` / `"emg"`

【レイアウト別の厳守ルール】
1. `layout_matrix`（NG例 vs OK例の左右対比）：
   - `elements` は必ず**ちょうど4項目**（先頭2つが左側NG用 `symbol: "×"`、後ろ2つが右側OK用 `symbol: "◎"`）。左右2対2で対称にする。
   - **厳守（NG側への解決策混入禁止）**：左側（`symbol: "×"` の2項目）には**間違いやすい設定・問題点・誤解のみ**を短く書くこと。解決策（OK側の内容・推奨設定・正解基準）を左側（NG側）に絶対に混入させないこと。
   - 右側（`symbol: "◎"` の2項目）には**正しい設定・臨床の正解軸・具体的な判定基準のみ**を短く書くこと。
   - `left_header`（10字以内、例：「間違いやすい設定」）と `right_header`（10字以内、例：「正しい測定設定」）を必ず設定する。
2. `layout_flow`（分岐・フロー型）：
   - `elements` は必ず**ちょうど3項目**（例：`01 観察ポイント → 02 基準値・症状 → 03 即中止 or 継続`）。
   - 評価項目やカットオフ値（例：`60度未満`、`3項目以上`、`13.5秒` 等）が元データにある場合は**絶対に欠落させず明記**すること。
   - 3番目（elements[2]）に最終的な分岐判断・即中止/継続・臨床アクションを置く。
3. `layout_grid`（現場チェックリスト型・リスク管理）：
   - `elements` は3項目。説明文を省き、そのまま使える確認・記録項目や具体的基準を短く並べる（各要素内で2項目並べる場合は `\\n` で改行）。
   - 中止基準や危険サインを含むテーマでは、3番目（elements[2]）に具体的な中止基準・危険サインを1か所に集約して配置する。
4. `layout_hero`：
   - `big_number` に根拠のある実数値（例："53%", "45点", "13.5秒"）を必ず設定し、`hero_metric_type`（割合なら `"ratio"`、閾値・カットオフなら `"cutoff"`）と `gauge_pct`（5〜98）を設定する。`elements` は3項目。
5. `layout_timeline`：
   - `elements` は必ず**ちょうど3項目**とし、因果関係を厳守する：
     - elements[0]（STEP1）：`label: "原因"` など、**原因・引き金**
     - elements[1]（STEP2）：`label: "代償"` など、**起きる問題・代償現象**（※STEP2に解決策・介入策・改善方法を混ぜることは絶対禁止！）
     - elements[2]（STEP3）：`label: "評価・介入"` など、**評価・介入の正解**

【出力JSONスキーマ（厳守）】
{
  "layout_id": "layout_matrix | layout_flow | layout_grid | layout_hero | layout_timeline",
  "visual_motif": "compare_chart | compare_load | compare_posture | flow_eval | cluster_test | alert | metric | posture | joint | emg",
  "badge": "全角24文字以内の左上バッジ（疾患名・評価名をタイトルに含めない場合は必ずここへ記載。例: '臨床評価｜腰部脊柱管狭窄症（LSS）'）",
  "conclusion_title": "全角12〜20文字以内の完結したキャッチコピー（疑問形・途中切れ禁止）",
  "title_highlight": "conclusion_title内の強調語句（部分文字列）",
  "relation_type": "contrast または flow",
  "hero_metric_type": "ratio または cutoff（layout_hero時のみ。他は空文字）",
  "left_header": "layout_matrix時の左見出し（10字以内。他は空文字）",
  "right_header": "layout_matrix時の右見出し（10字以内。他は空文字）",
  "big_number": "layout_hero時の特大数値（例: '53%', '45点'。他は空文字）",
  "big_number_label": "big_numberの短い補足（12字以内。例: '満点に達する割合'）",
  "gauge_pct": 53,
  "elements": [
    {"symbol": "× または ◎ または ① または ☑ または ⚠", "label": "8字以内の固有タグ", "focus": "全角10〜15字以内の体言止め見出し", "interpretation": "10〜15字程度の体言止め具体項目（2項目は\\n区切り・最大28字目安）"}
  ]
}

【絶対禁止事項】
- 投稿本文の箇条書きをそのまま要約・転記することの全面禁止。
- 固定フォールバック・汎用テンプレート文言の全面禁止：
  「条件を揃え反応確認」「測定条件を揃えて記録」「臨床判断の重要ポイント」「局所と動作を統合」「前後変化を記録」「見逃せないサイン」「即確認すべき項目」「前提チェック」「鑑別ポイント」「確認ポイント」「よくある誤解」「現場の正解」「原因・起点」「起きる現象」「結果・介入」などは一切禁止。
- 「若手」「新人」「初心者」「新卒」「中堅」「ベテラン」「1〜5年目」「〇年目」などの経験年数表記は禁止。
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

# Endings that indicate a broken / mid-sentence or mid-word fragment
INCOMPLETE_END_RE = re.compile(
    r"(?:[のをにがはでとしやへ、・…,.(\[（【／/〜～\-－]|"
    r"して|から|ため|ので|つつ|ながら|および|または|により|に対し|に対|において|における|による|について|"
    r"[A-Za-z0-9]陽|[A-Za-z0-9]陰|[〜～]中|[〜～]初|[〜～]後)$"
)

# Phrases indicating an OK-side solution/recommendation leaked into layout_matrix left (NG) panel
MATRIX_NG_FORBIDDEN_SOLUTION_PHRASES: tuple[str, ...] = (
    "切り札",
    "正解",
    "推奨",
    "が優位",
    "で優位",
    "が有効",
    "で有効",
    "を敷き",
    "で実施",
    "で判定",
    "ベスト",
    "上回る",
    "が鍵",
    "◎",
    "高負荷カーフレイズ",
    "翌朝の痛みで",
)

# Layout-matched diagram lead-in CTAs (shared by noon_post_generator.py & run_daily_x.py)
LAYOUT_DIAGRAM_CTAS: dict[str, tuple[str, ...]] = {
    "layout_matrix": (
        "NG例と臨床の正解軸は図解で整理しました👇",
        "NGと正解の分かれ目は図解で比較できます👇",
        "従来の捉え方と正解軸の違いは下の図解で確認👇",
    ),
    "layout_flow": (
        "評価の流れと判定基準は図解にまとめました👇",
        "テストの組み合わせと判定基準は図解で確認👇",
        "評価ステップの全体像は下の図解を参照👇",
    ),
    "layout_timeline": (
        "原因から介入までの運動連鎖は図解で確認👇",
        "代償のメカニズムと評価軸は下の図解で整理しました👇",
        "原因→代償→評価の流れは図解にまとめました👇",
    ),
    "layout_hero": (
        "基準値と判断ラインの全体像は図解で確認👇",
        "カットオフ値と臨床判断は下の図解を参照👇",
    ),
    "layout_grid": (
        "現場で使える確認・記録項目は図解にまとめました👇",
        "リスク管理のチェック項目は下の図解へ👇",
        "見逃せない危険サインと対応は図解で確認👇",
    ),
}

NIGHT_LAYOUT_DIAGRAM_CTAS: dict[str, tuple[str, ...]] = {
    "layout_matrix": (
        "NG例と臨床の正解軸は図解、詳細はリプ欄へ👇",
        "NGと正解の比較は図解、具体策はリプ欄へ👇",
    ),
    "layout_flow": (
        "評価フローの全体像は図解、詳細はリプ欄へ👇",
        "鑑別の手順と判定基準は図解、詳細はリプ欄へ👇",
    ),
    "layout_timeline": (
        "運動連鎖の整理は図解、詳細はリプ欄へ👇",
        "原因から介入までの流れは図解、詳細はリプ欄へ👇",
    ),
    "layout_hero": (
        "基準値と臨床判断は図解、詳細はリプ欄へ👇",
    ),
    "layout_grid": (
        "現場チェック項目は図解、詳細はリプ欄へ👇",
        "危険サインの整理は図解、詳細はリプ欄へ👇",
    ),
}

# Mismatch cues: words that must NOT appear in a CTA for the given layout_id
_LAYOUT_CTA_FORBIDDEN_WORDS: dict[str, tuple[str, ...]] = {
    "layout_flow": ("NGと正解", "NG例", "比較図", "比較しました", "比較できます", "対比"),
    "layout_timeline": ("NGと正解", "NG例", "比較図", "比較しました", "比較できます", "対比"),
    "layout_hero": ("NGと正解", "NG例", "比較図", "比較しました", "比較できます", "対比"),
    "layout_grid": ("NGと正解", "NG例", "比較図", "比較しました", "比較できます", "対比"),
    "layout_matrix": ("鑑別フロー", "評価フロー", "ステップ図", "運動連鎖"),
}


def x_weighted_length(text: str) -> int:
    """Compute X character weight (ASCII = 1, non-ASCII / CJK = 2; target limit = 240)."""
    return sum(1 if ord(ch) <= 0x7F else 2 for ch in (text or ""))


def normalize_post_punctuation(text: str) -> str:
    """
    Unify trailing '。' punctuation across all 3 daily X posts:
    - Opening hook line (1st non-empty line): always ends with '。', '？', '！', '?', or '!' (appends '。' if missing)
    - Bullet lines (starting with ・, -, ●, ①..③): NEVER end with '。'
    - Closing CTA lines containing '👇': NEVER have '。' right before or after '👇'
    """
    if not text:
        return ""
    out_lines: list[str] = []
    first_non_empty_seen = False
    for raw_ln in text.splitlines():
        ln = raw_ln.rstrip()
        stripped = ln.strip()
        if not stripped:
            out_lines.append("")
            continue
        if stripped.startswith(("・", "-", "●", "①", "②", "③")):
            ln = re.sub(r"[。．]+$", "", ln)
        elif "👇" in stripped:
            ln = re.sub(r"[。．]+(?=👇)", "", ln)
            ln = re.sub(r"(?<=👇)[。．]+$", "", ln)
        elif not first_non_empty_seen:
            if not stripped.endswith(("。", "？", "！", "?", "!", "▼", "👇")):
                ln = ln + "。"
        first_non_empty_seen = True
        out_lines.append(ln)
    return "\n".join(out_lines).strip()


def has_layout_cta_mismatch(post_text: str, layout_id: str) -> str | None:
    """Return the mismatched cue word if the closing CTA contradicts layout_id, else None."""
    if layout_id not in VALID_LAYOUT_IDS:
        return None
    non_empty = [ln.strip() for ln in (post_text or "").splitlines() if ln.strip()]
    if not non_empty:
        return None
    last_line = non_empty[-1]
    for bad in _LAYOUT_CTA_FORBIDDEN_WORDS.get(layout_id, ()):
        if bad in last_line:
            return bad
    return None


def sync_post_cta_with_layout(
    post_text: str,
    layout_id: str,
    *,
    is_night: bool = False,
    seed_key: str = "",
    max_weighted_len: int = 240,
) -> str:
    """
    Ensure the post's closing image lead-in CTA matches the actual rendered layout_id
    and that trailing punctuation ('。') is unified across hook, bullets, and CTA.
    """
    s = normalize_post_punctuation(post_text)
    if not s or layout_id not in VALID_LAYOUT_IDS:
        return s

    cta_map = NIGHT_LAYOUT_DIAGRAM_CTAS if is_night else LAYOUT_DIAGRAM_CTAS
    pool = cta_map.get(layout_id) or LAYOUT_DIAGRAM_CTAS["layout_flow"]
    idx = sum(ord(c) * (i + 1) for i, c in enumerate(seed_key or s[:24])) % len(pool)
    chosen_cta = pool[idx]

    lines = s.splitlines()
    last_idx = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].strip()), -1)
    if last_idx < 0:
        return s

    last_line = lines[last_idx].strip()
    is_cta_line = any(k in last_line for k in ("図解", "画像", "下の図", "👇", "リプ欄"))

    if is_cta_line:
        if has_layout_cta_mismatch(s, layout_id):
            lines[last_idx] = chosen_cta
            cand = normalize_post_punctuation("\n".join(lines))
            if x_weighted_length(cand) <= max_weighted_len:
                return cand
    else:
        cand = normalize_post_punctuation(f"{s}\n\n{chosen_cta}")
        if x_weighted_length(cand) <= max_weighted_len:
            return cand

    return s


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
    "gemini-flash-latest",
)
RETRYABLE_HTTP_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
PRIMARY_RETRY_BACKOFF_SECONDS: tuple[float, ...] = (5.0, 15.0, 30.0)
FALLBACK_RETRY_BACKOFF_SECONDS: tuple[float, ...] = (5.0, 15.0)
TRANSIENT_CONNECTION_ERRORS: tuple[type[BaseException], ...] = (
    urllib.error.URLError,
    TimeoutError,
    socket.timeout,
    http.client.HTTPException,
    ConnectionError,
)
_RESOLVED_GEMINI_MODEL: str | None = None
_LAST_LLM_ERROR: str | None = None


def get_last_llm_error() -> str | None:
    """Return the most recent LLM API/validation failure summary, if any."""
    return _LAST_LLM_ERROR


def _classify_http_error(code: int) -> str:
    if code in (401, 403):
        return "認証・APIキー権限エラー"
    if code == 404:
        return "モデル未検出"
    if code == 429:
        return "レート制限・クォータ超過"
    if code == 503:
        return "一時的な混雑・サービス利用不可 (UNAVAILABLE)"
    if code in (500, 502, 504):
        return "一時的なサーバーエラー"
    if code == 400:
        return "リクエスト不正"
    return "HTTPエラー"


def _read_http_error_body(exc: urllib.error.HTTPError, max_len: int = 300) -> str:
    try:
        return exc.read().decode("utf-8", errors="ignore").strip().replace("\n", " ")[:max_len]
    except Exception:
        return ""


def _compute_retry_wait(base_wait: float, exc: Exception) -> float:
    if isinstance(exc, urllib.error.HTTPError) and exc.headers:
        retry_after = exc.headers.get("Retry-After")
        if retry_after:
            try:
                parsed = float(str(retry_after).strip())
                if parsed > 0:
                    return min(max(base_wait, parsed), 60.0)
            except ValueError:
                pass
    return base_wait


def _summarize_error_list(errors: list[str], max_items: int = 3) -> str:
    unique: list[str] = []
    for err in errors:
        if err and err not in unique:
            unique.append(err)
    if not unique:
        return "LLM APIから有効な応答を取得できませんでした"
    return " / ".join(unique[-max_items:])


def _normalize_gemini_model_name(model: str) -> str:
    """Strip whitespace and any leading 'models/' prefix so URL encoding never creates 404s."""
    cleaned = (model or "").strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/") :].strip()
    return cleaned or DEFAULT_GEMINI_MODEL


def _discover_gemini_models(gemini_key: str) -> list[str]:
    """Query the Gemini ListModels endpoint to find generateContent-capable Flash models for this key."""
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models"
        f"?key={urllib.parse.quote(gemini_key, safe='')}"
    )
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"[x_card][llm] Gemini ListModels discovery failed: {exc}")
        return []

    excluded_tokens = ("embedding", "tts", "image", "imagen", "veo", "audio", "aqa", "robotics", "lyria", "bisection")
    discovered: list[tuple[int, str]] = []
    for item in data.get("models", []):
        if not isinstance(item, dict):
            continue
        methods = item.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        name = _normalize_gemini_model_name(str(item.get("name") or ""))
        low = name.lower()
        if not low.startswith("gemini-"):
            continue
        if any(tok in low for tok in excluded_tokens):
            continue
        # Prioritize stable flash-lite / flash models (highest version first)
        score = 0
        if "flash-lite" in low:
            score += 300
        elif "flash" in low:
            score += 200
        if "preview" not in low and "exp" not in low:
            score += 50
        m_ver = re.search(r"gemini-(\d+)(?:\.(\d+))?", low)
        if m_ver:
            major = int(m_ver.group(1))
            minor = int(m_ver.group(2) or 0)
            score += major * 20 + minor
        discovered.append((score, name))

    discovered.sort(key=lambda pair: (-pair[0], pair[1]))
    return [name for _, name in discovered]


def _call_gemini_generate_content(
    gemini_key: str,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.25,
    max_tokens: int = 2048,
    response_mime_type: str | None = None,
    log_tag: str = "[x_card][llm]",
    error_collector: list[str] | None = None,
) -> str | None:
    """Call Gemini v1beta generateContent with exponential backoff retries, model fallback, and dynamic discovery."""
    global _RESOLVED_GEMINI_MODEL, _LAST_LLM_ERROR

    requested = _normalize_gemini_model_name(
        os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    )
    candidates: list[str] = []
    for m in (_RESOLVED_GEMINI_MODEL, requested, *GEMINI_FALLBACK_MODELS):
        if m:
            norm = _normalize_gemini_model_name(m)
            if norm not in candidates:
                candidates.append(norm)

    generation_config: dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_tokens,
    }
    if response_mime_type:
        generation_config["responseMimeType"] = response_mime_type

    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": generation_config,
    }
    encoded_payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    tried: set[str] = set()
    errors: list[str] = []
    discovered_once = False
    idx = 0
    while idx < len(candidates):
        model = candidates[idx]
        idx += 1
        if model in tried:
            continue
        tried.add(model)

        backoff_schedule = (
            PRIMARY_RETRY_BACKOFF_SECONDS
            if len(tried) == 1
            else FALLBACK_RETRY_BACKOFF_SECONDS
        )
        max_attempts = len(backoff_schedule) + 1

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{urllib.parse.quote(model, safe='')}:generateContent"
            f"?key={urllib.parse.quote(gemini_key, safe='')}"
        )

        for attempt in range(max_attempts):
            req = urllib.request.Request(
                url,
                data=encoded_payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                text = "".join(
                    p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")
                ).strip()
                if _RESOLVED_GEMINI_MODEL != model:
                    if model != requested:
                        print(f"{log_tag} Gemini model fallback succeeded: {requested} -> {model}")
                    _RESOLVED_GEMINI_MODEL = model
                _LAST_LLM_ERROR = None
                return text
            except urllib.error.HTTPError as exc:
                err_body = _read_http_error_body(exc)
                category = _classify_http_error(exc.code)
                err_msg = (
                    f"Gemini HTTP {exc.code} ({category}) model={model}: "
                    f"{err_body or exc.reason}"
                )
                print(f"{log_tag} {err_msg} [attempt {attempt + 1}/{max_attempts}]")
                errors.append(err_msg)
                if error_collector is not None:
                    error_collector.append(err_msg)

                if exc.code == 404:
                    if _RESOLVED_GEMINI_MODEL == model:
                        _RESOLVED_GEMINI_MODEL = None
                    if idx >= len(candidates) and not discovered_once:
                        discovered_once = True
                        for dm in _discover_gemini_models(gemini_key)[:6]:
                            if dm not in tried and dm not in candidates:
                                candidates.append(dm)
                    break

                if exc.code in RETRYABLE_HTTP_CODES:
                    if attempt < len(backoff_schedule):
                        wait_sec = _compute_retry_wait(backoff_schedule[attempt], exc)
                        print(
                            f"{log_tag} Retrying Gemini model={model} in {wait_sec:.0f}s "
                            f"(HTTP {exc.code})..."
                        )
                        time.sleep(wait_sec)
                        continue
                    if _RESOLVED_GEMINI_MODEL == model:
                        _RESOLVED_GEMINI_MODEL = None
                    if idx >= len(candidates) and not discovered_once:
                        discovered_once = True
                        for dm in _discover_gemini_models(gemini_key)[:6]:
                            if dm not in tried and dm not in candidates:
                                candidates.append(dm)
                    print(
                        f"{log_tag} Gemini model={model} failed after {max_attempts} attempts "
                        f"(HTTP {exc.code}); trying fallback model if available."
                    )
                    break

                # Non-retryable HTTP error (e.g., 400, 401, 403): fail fast for Gemini
                _LAST_LLM_ERROR = err_msg
                raise
            except TRANSIENT_CONNECTION_ERRORS as exc:
                err_msg = f"Gemini 接続エラー ({type(exc).__name__}) model={model}: {exc}"
                print(f"{log_tag} {err_msg} [attempt {attempt + 1}/{max_attempts}]")
                errors.append(err_msg)
                if error_collector is not None:
                    error_collector.append(err_msg)

                if attempt < len(backoff_schedule):
                    wait_sec = backoff_schedule[attempt]
                    print(
                        f"{log_tag} Retrying Gemini model={model} in {wait_sec:.0f}s "
                        f"({type(exc).__name__})..."
                    )
                    time.sleep(wait_sec)
                    continue
                if _RESOLVED_GEMINI_MODEL == model:
                    _RESOLVED_GEMINI_MODEL = None
                if idx >= len(candidates) and not discovered_once:
                    discovered_once = True
                    for dm in _discover_gemini_models(gemini_key)[:6]:
                        if dm not in tried and dm not in candidates:
                            candidates.append(dm)
                print(
                    f"{log_tag} Gemini model={model} connection failed after {max_attempts} attempts; "
                    "trying fallback model if available."
                )
                break

    if errors:
        _LAST_LLM_ERROR = _summarize_error_list(errors)
    return None


def _call_openai_chat_completions(
    openai_key: str,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.25,
    max_tokens: int = 1024,
    json_object: bool = False,
    log_tag: str = "[x_card][llm]",
    error_collector: list[str] | None = None,
) -> str | None:
    """Call OpenAI Chat Completions API with exponential backoff on retryable HTTP/connection errors."""
    global _LAST_LLM_ERROR

    model = os.environ.get("OPENAI_MODEL", "gpt-4o").strip() or "gpt-4o"
    payload: dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if json_object:
        payload["response_format"] = {"type": "json_object"}
    encoded_payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    backoff_schedule = FALLBACK_RETRY_BACKOFF_SECONDS
    max_attempts = len(backoff_schedule) + 1
    for attempt in range(max_attempts):
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=encoded_payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {openai_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            _LAST_LLM_ERROR = None
            return str(data["choices"][0]["message"]["content"]).strip()
        except urllib.error.HTTPError as exc:
            err_body = _read_http_error_body(exc)
            category = _classify_http_error(exc.code)
            err_msg = (
                f"OpenAI HTTP {exc.code} ({category}) model={model}: "
                f"{err_body or exc.reason}"
            )
            print(f"{log_tag} {err_msg} [attempt {attempt + 1}/{max_attempts}]")
            if error_collector is not None:
                error_collector.append(err_msg)
            if exc.code in RETRYABLE_HTTP_CODES and attempt < len(backoff_schedule):
                wait_sec = _compute_retry_wait(backoff_schedule[attempt], exc)
                print(f"{log_tag} Retrying OpenAI model={model} in {wait_sec:.0f}s (HTTP {exc.code})...")
                time.sleep(wait_sec)
                continue
            _LAST_LLM_ERROR = err_msg
            return None
        except TRANSIENT_CONNECTION_ERRORS as exc:
            err_msg = f"OpenAI 接続エラー ({type(exc).__name__}) model={model}: {exc}"
            print(f"{log_tag} {err_msg} [attempt {attempt + 1}/{max_attempts}]")
            if error_collector is not None:
                error_collector.append(err_msg)
            if attempt < len(backoff_schedule):
                wait_sec = backoff_schedule[attempt]
                print(f"{log_tag} Retrying OpenAI model={model} in {wait_sec:.0f}s ({type(exc).__name__})...")
                time.sleep(wait_sec)
                continue
            _LAST_LLM_ERROR = err_msg
            return None
    return None


def _call_llm_plain_text(system_prompt: str, user_prompt: str, *, temperature: float = 0.25, max_tokens: int = 1024) -> str | None:
    """Call Gemini or OpenAI for plain-text output (used for 240-char auto-rewrite)."""
    global _LAST_LLM_ERROR
    _LAST_LLM_ERROR = None

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not gemini_key and not openai_key:
        _LAST_LLM_ERROR = "APIキー未設定（GEMINI_API_KEY / OPENAI_API_KEY が未設定）"
        return None

    errors: list[str] = []
    if gemini_key:
        try:
            text = _call_gemini_generate_content(
                gemini_key,
                system_prompt,
                user_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                log_tag="[x_post][rewrite]",
                error_collector=errors,
            )
            if text is not None:
                _LAST_LLM_ERROR = None
                return text
        except Exception as exc:
            err_msg = _LAST_LLM_ERROR or f"Gemini エラー ({type(exc).__name__}): {exc}"
            print(f"[x_post][rewrite] Gemini rewrite failed: {err_msg}")
            if err_msg not in errors:
                errors.append(err_msg)

    if openai_key:
        if gemini_key:
            print("[x_post][rewrite] Gemini unavailable; falling back to OpenAI.")
        try:
            text = _call_openai_chat_completions(
                openai_key,
                system_prompt,
                user_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                json_object=False,
                log_tag="[x_post][rewrite]",
                error_collector=errors,
            )
            if text is not None:
                _LAST_LLM_ERROR = None
                return text
        except Exception as exc:
            err_msg = f"OpenAI エラー ({type(exc).__name__}): {exc}"
            print(f"[x_post][rewrite] OpenAI rewrite failed: {err_msg}")
            errors.append(err_msg)

    _LAST_LLM_ERROR = _summarize_error_list(errors)
    return None


def rewrite_post_to_x_limit(
    post_text: str,
    *,
    max_weighted_len: int = 240,
    layout_id: str = "",
    is_night: bool = False,
    is_clinical_standalone: bool = False,
    seed_key: str = "",
) -> str:
    """
    Strictly enforce the 240 X-weighted character limit.
    If post_text exceeds max_weighted_len, automatically rewrites it via LLM
    (preserving hook, bullets, layout-matched CTA, unified punctuation, and forbidden-word rules)
    so the final text ALWAYS fits <= max_weighted_len before email generation.
    """
    current = normalize_post_punctuation((post_text or "").strip())
    if layout_id in VALID_LAYOUT_IDS:
        current = sync_post_cta_with_layout(
            current,
            layout_id,
            is_night=is_night,
            seed_key=seed_key,
            max_weighted_len=max_weighted_len,
        )
    if x_weighted_length(current) <= max_weighted_len:
        return current

    layout_desc = f"{layout_id}（{LAYOUT_LABELS[layout_id]}）" if layout_id in LAYOUT_LABELS else "添付図解"
    standalone_rule = (
        "- 『note』『ノート』『記事』『URL』『リンク』『リプ欄』は絶対に使用しないこと。\n"
        if is_clinical_standalone
        else "- URLやnote.comは含めないこと。リプ欄への誘導（末尾👇）は維持すること。\n"
    )
    sys_prompt = (
        "あなたは理学療法士のX投稿編集者です。"
        f"与えられたX投稿文の意味・構成（1行目フック→空行→箇条書き→空行→画像誘導文👇）を保ったまま、"
        f"**必ずX換算{max_weighted_len}文字以内（全角約{max_weighted_len // 2 - 6}字以内目安）**に簡潔にリライトしてください。\n"
        "【厳守ルール】\n"
        f"- 1行目フックの文末は「。」または「？」、箇条書き（・〜）の各行末は句点「。」なし、結びの画像誘導文（末尾👇）は句点なしに統一すること。\n"
        f"- 結びの画像誘導文は実際の図解レイアウト（{layout_desc}）と矛盾しないこと。\n"
        f"{standalone_rule}"
        "- 「若手」「新人」「初心者」「新卒」「中堅」「ベテラン」「1〜5年目」「〇年目」などの経験年数ラベルは絶対に使わないこと。\n"
        "- 単語の途中切れや意味の欠落を起こさず、自然な日本語で本文のみ出力すること（前置き・コードブロック禁止）。"
    )

    candidate = current
    for attempt in range(3):
        cur_w = x_weighted_length(candidate)
        over = cur_w - max_weighted_len
        user_prompt = (
            f"現在のX換算文字数: {cur_w}/{max_weighted_len}（{over}ウェイト超過・全角約{(over + 1) // 2 + 4}字分以上削ってください）\n\n"
            f"【リライト対象】\n{candidate}"
        )
        rewritten = _call_llm_plain_text(sys_prompt, user_prompt, temperature=0.2 + 0.1 * attempt)
        if not rewritten:
            break
        rewritten = re.sub(r"^```[a-zA-Z0-9_-]*\s*|\s*```$", "", rewritten).strip()
        rewritten = normalize_post_punctuation(rewritten)
        if layout_id in VALID_LAYOUT_IDS:
            rewritten = sync_post_cta_with_layout(
                rewritten,
                layout_id,
                is_night=is_night,
                seed_key=seed_key,
                max_weighted_len=max_weighted_len,
            )
        if x_weighted_length(rewritten) <= max_weighted_len and not has_layout_cta_mismatch(rewritten, layout_id):
            print(
                f"[x_post][rewrite] Auto-rewrote post from {x_weighted_length(current)} "
                f"-> {x_weighted_length(rewritten)}/{max_weighted_len} weighted chars."
            )
            return rewritten
        candidate = rewritten

    # Offline / API-unavailable safety net: drop parentheticals or condense bullet lines cleanly while keeping CTA
    lines = [ln.strip() for ln in candidate.splitlines() if ln.strip()]
    if len(lines) >= 2 and any(k in lines[-1] for k in ("図解", "画像", "👇", "リプ欄")):
        cta = lines[-1]
        body_lines = [re.sub(r"（[^）]{2,}）|\([^)]{2,}\)", "", ln).strip() for ln in lines[:-1]]
        rebuilt = normalize_post_punctuation(body_lines[0] + "\n\n" + "\n".join(body_lines[1:]) + "\n\n" + cta)
        if x_weighted_length(rebuilt) <= max_weighted_len:
            return rebuilt
        # Drop least-essential trailing bullet if still over budget offline
        while len(body_lines) > 2:
            body_lines.pop()
            rebuilt = normalize_post_punctuation(body_lines[0] + "\n\n" + "\n".join(body_lines[1:]) + "\n\n" + cta)
            if x_weighted_length(rebuilt) <= max_weighted_len:
                return rebuilt
    return candidate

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
    # Detect unclosed Japanese or ASCII brackets (strong signal of mid-phrase slicing)
    for open_b, close_b in (("（", "）"), ("(", ")"), ("「", "」"), ("『", "』"), ("【", "】")):
        if s.count(open_b) != s.count(close_b):
            return True
    return bool(INCOMPLETE_END_RE.search(s))


def _visual_len(text: str) -> float:
    """Visual CJK-equivalent width (ASCII=0.55, full-width=1.0; ignores explicit newlines)."""
    return sum(0.55 if ord(ch) <= 0x7F else 1.0 for ch in (text or "").replace("\n", ""))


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
    """Default visual_motif if a curated dict omits it; LLM-generated JSON always specifies visual_motif explicitly."""
    t = (text or "").lower()
    if layout_id == "layout_hero":
        return "metric"
    if layout_id == "layout_grid":
        return "alert"
    if layout_id == "layout_flow":
        if any(k in t for k in ("クラスター", "wainner", "4項目", "3項目", "複数テスト", "組み合わせ")):
            return "cluster_test"
        return "flow_eval"
    if layout_id == "layout_matrix":
        if any(k in t for k in ("高負荷", "カーフレイズ", "筋トレ", "遠心性", "windlass", "負荷", "レジスタンス")):
            return "compare_load"
        if any(k in t for k in ("姿勢", "体幹", "骨盤", "歩行", "起立", "座位", "立位", "代償")):
            return "compare_posture"
        return "compare_chart"
    # layout_timeline
    if any(k in t for k in ("筋電図", "emg", "筋活動", "サボる", "過活動", "過剰", "三角筋", "棘上筋", "腹横筋", "多裂筋", "中殿筋", "中臀筋", "筋出力")):
        return "emg"
    if any(k in t for k in ("姿勢", "体幹", "骨盤", "重心", "歩行", "起立", "立ち上がり", "離殿", "座位", "立位", "バランス", "転倒", "リーチ")):
        return "posture"
    if any(k in t for k in ("関節", "可動域", "rom", "背屈", "底屈", "屈曲", "伸展", "回旋", "靭帯", "半月板", "軟骨", "膝", "足首", "足関節", "肩", "股関節")):
        return "joint"
    return "posture"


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
            if jaccard >= 0.85:
                return True
    return False


def _has_repeated_ya_particle(text: str) -> bool:
    """Detect repeated 'や' particle in the same phrase/line (e.g., '腫脹や熱感やAMI')."""
    if not text:
        return False
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        # Match 'XやYやZ' pattern within a single clause (excluding punctuation breaks)
        for clause in re.split(r"[。、！？!?]", s):
            if re.search(r"[^\sや・、。]{1,12}や[^\sや・、。]{1,12}や[^\s・、。]{1,12}", clause):
                return True
    return False


def validate_x_card_dict(
    data: dict[str, Any],
    *,
    mode: str = "note_intro",
    post_text: str = "",
    avoid_layouts: list[str] | None = None,
) -> list[str]:
    """
    Strict validator for LLM-generated card JSON.
    Any error triggers automatic regeneration with explicit feedback.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["JSONオブジェクトではありません"]

    layout_id = str(data.get("layout_id") or "").strip()
    visual_motif = str(data.get("visual_motif") or "").strip().lower()
    badge_val = str(data.get("badge") or "").strip()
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

    if layout_id not in VALID_LAYOUT_IDS:
        errors.append(f"layout_idが未指定または不正です（有効値: {', '.join(VALID_LAYOUT_IDS)}）: {layout_id}")
    elif avoid_layouts and layout_id in set(avoid_layouts):
        allowed = [lid for lid in VALID_LAYOUT_IDS if lid not in set(avoid_layouts)]
        errors.append(
            f"layout_id（{layout_id}）は直近の配信と重複するため回避対象です。"
            f"別のレイアウト（{', '.join(allowed)}）からテーマに合うものを選んでください"
        )

    if layout_id in LAYOUT_COMPATIBLE_MOTIFS:
        compat = LAYOUT_COMPATIBLE_MOTIFS[layout_id]
        if visual_motif and visual_motif not in compat:
            errors.append(
                f"visual_motif（{visual_motif}）は{layout_id}と不整合です。"
                f"許可値（{', '.join(compat)}）からテーマに最も合うものを選んでください"
            )

    if badge_val and _visual_len(badge_val) > MAX_BADGE_CHARS + 1.0:
        errors.append(f"badgeが長すぎます（全角{MAX_BADGE_CHARS}文字以内にしてください: {badge_val}）")

    if not title:
        errors.append("conclusion_titleが空です")
    elif _visual_len(title) > MAX_TITLE_CHARS + 2.0:
        errors.append(f"conclusion_titleが長すぎます（12〜20文字以内にしてください: {title}）")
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
            else:
                # Strictly forbid OK-side solutions/recommendations leaking into Left (NG) items
                for ng_idx, e in enumerate(elements, start=1):
                    if not isinstance(e, dict):
                        continue
                    sym = str(e.get("symbol") or "").strip()
                    if sym not in ("×", "✕", "✖"):
                        continue
                    ng_text = f"{e.get('focus', '')} {e.get('interpretation', '')}"
                    for sol_phrase in MATRIX_NG_FORBIDDEN_SOLUTION_PHRASES:
                        if sol_phrase in ng_text:
                            errors.append(
                                f"layout_matrixの左側NG（elements[{ng_idx}]）に解決策・OK側の表現（『{sol_phrase}』）が混入しています。"
                                "左(×)には問題点・誤解・従来アプローチの限界のみを記載してください"
                            )
                            break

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
            if visual_motif == "posture":
                timeline_all = " ".join(
                    [title]
                    + [
                        f"{e.get('label', '')} {e.get('focus', '')} {e.get('interpretation', '')}"
                        for e in elements
                        if isinstance(e, dict)
                    ]
                )
                phase_hits = sum(
                    1
                    for kw in ("時期別", "フェーズ", "炎症管理", "時期切替", "急性期", "回復期", "生活期", "優先順位", "移行判断", "術後早期")
                    if kw in timeline_all
                )
                posture_hits = sum(
                    1
                    for kw in ("代償", "アライメント", "体幹", "骨盤", "重心", "正中位", "立位", "座位", "起立", "前傾", "後傾", "側屈")
                    if kw in timeline_all
                )
                if phase_hits >= 2 and posture_hits <= 1:
                    errors.append(
                        "時期別フェーズ管理のトピックに layout_timeline + posture（棒人間ピクトグラム）は不整合です。"
                        "layout_flow（visual_motif: 'flow_eval'）等の段階フロー型レイアウトを選択してください"
                    )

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
            label = str(el.get("label") or "").strip()
            if label and (_visual_len(label) > MAX_LABEL_CHARS + 0.5 or _has_incomplete_ending(label)):
                errors.append(f"elements[{i}].label不正（全角{MAX_LABEL_CHARS}字以内・途中切れ禁止）: {label}")
            if not focus:
                errors.append(f"elements[{i}].focusが空です")
            elif _visual_len(focus) > MAX_FOCUS_CHARS + 0.5 or _has_incomplete_ending(focus):
                errors.append(f"elements[{i}].focus不正（全角{MAX_FOCUS_CHARS}字以内・途中切れ禁止）: {focus}")
            if not interp:
                errors.append(f"elements[{i}].interpretationが空です")
            elif _visual_len(interp) > MAX_INTERP_CHARS + 1.0 or _has_incomplete_ending(interp):
                errors.append(f"elements[{i}].interpretation不正（全角{MAX_INTERP_CHARS}字以内・途中切れ禁止）: {interp}")
            if focus and interp and _is_duplicate_text(focus, interp):
                errors.append(f"elements[{i}]内でfocusとinterpretationが重複しています")
            if focus and title and _is_duplicate_text(focus, title):
                errors.append(f"elements[{i}].focusがタイトルと重複しています")
            if post_bullets and focus and _is_post_copy_paste(focus, post_bullets):
                errors.append(
                    f"elements[{i}].focusがX投稿文の箇条書きと重複しています（{focus}）。"
                    "本文の要約・転記ではなく、現場ですぐ使える具体例・記録項目・判断基準の見出しにしてください"
                )
            if post_bullets and interp and _is_post_copy_paste(interp, post_bullets):
                errors.append(
                    f"elements[{i}].interpretationがX投稿文の箇条書きとコピペ重複しています（{interp}）。"
                    "図解では投稿文の言い換えではなく、具体的な数値・記録項目・分岐・判断基準を書いてください"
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
        [badge_val, title, takeaway, left_header, right_header, section_header, big_number_label]
        + [
            f"{e.get('label', '')} {e.get('focus', '')} {e.get('interpretation', '')}"
            for e in (elements or [])
            if isinstance(e, dict)
        ]
    )
    if _has_repeated_ya_particle(joined):
        errors.append("助詞「や」の連続（例：AやBやC）を検出しました。中黒「・」または読点「、」に書き換えてください")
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
    global _LAST_LLM_ERROR
    _LAST_LLM_ERROR = None

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not gemini_key and not openai_key:
        _LAST_LLM_ERROR = "APIキー未設定（GEMINI_API_KEY / OPENAI_API_KEY が未設定）"
        return None

    errors: list[str] = []
    if gemini_key:
        try:
            text = _call_gemini_generate_content(
                gemini_key,
                system_prompt,
                user_prompt,
                temperature=0.25,
                max_tokens=4096,
                response_mime_type="application/json",
                log_tag="[x_card][llm]",
                error_collector=errors,
            )
            if text is not None:
                _LAST_LLM_ERROR = None
                return text
        except Exception as exc:
            err_msg = _LAST_LLM_ERROR or f"Gemini エラー ({type(exc).__name__}): {exc}"
            print(f"[x_card][llm] Gemini call failed: {err_msg}")
            if err_msg not in errors:
                errors.append(err_msg)

    if openai_key:
        if gemini_key:
            print("[x_card][llm] Gemini unavailable; falling back to OpenAI.")
        try:
            text = _call_openai_chat_completions(
                openai_key,
                system_prompt,
                user_prompt,
                temperature=0.25,
                max_tokens=1024,
                json_object=True,
                log_tag="[x_card][llm]",
                error_collector=errors,
            )
            if text is not None:
                _LAST_LLM_ERROR = None
                return text
        except Exception as exc:
            err_msg = f"OpenAI エラー ({type(exc).__name__}): {exc}"
            print(f"[x_card][llm] OpenAI call failed: {err_msg}")
            errors.append(err_msg)

    _LAST_LLM_ERROR = _summarize_error_list(errors)
    print(f"[x_card][llm] Summarization API failed: {_LAST_LLM_ERROR}")
    return None


def summarize_for_x_card_via_llm(
    source_text: str,
    *,
    mode: str = "note_intro",
    avoid_layouts: list[str] | None = None,
    forced_layout: str = "",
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
                "以下の夜用X投稿文で提示した視点と、図解内の要素を必ず対応させ、テーマがズレないよう厳密に連動させてください：\n"
                f"{bullet_list}\n"
            )
    if forced_layout in VALID_LAYOUT_IDS:
        extra_rules += f'\n※layout_id は必ず "{forced_layout}" を採用してください。\n'
    elif avoid_layouts:
        clean_avoid = [lid for lid in avoid_layouts if lid in VALID_LAYOUT_IDS]
        if clean_avoid:
            allowed = [lid for lid in VALID_LAYOUT_IDS if lid not in set(clean_avoid)]
            extra_rules += (
                f"\n【レイアウト連続回避（厳守）】\n"
                f"- 直近の配信で使用済みのレイアウト（{', '.join(clean_avoid)}）は今回は使用しないでください。\n"
                f"- 候補（{', '.join(allowed)}）の中から、このテーマの内容に最も直感的に合う `layout_id` と `visual_motif` を選んでください。\n"
            )

    post_section = f"\n【参考：生成済みのX投稿文（切り貼り禁止・テーマ整合のみ確認）】\n{linked_post}\n" if linked_post else ""
    base_user_prompt = (
        "以下の臨床記事・知見データから、X投稿文とは独立した図解カード専用の構造化JSONを作成してください。\n"
        f"※文字数上限（全角換算・厳守）：conclusion_titleは12〜20字以内、labelは{MAX_LABEL_CHARS}字以内、"
        f"focusは{MAX_FOCUS_CHARS}字以内、interpretationは{MAX_INTERP_CHARS}字以内。\n"
        "※単語や文節の途中切れ（例：『陽』『立脚初期〜中』など）・単語割れ・プレースホルダー・空文字・重複を一切含めないこと。\n"
        f"{extra_rules}"
        f"{post_section}\n"
        f"【元データ】\n{source_text[:6000]}"
    )

    effective_avoid = None if forced_layout in VALID_LAYOUT_IDS else avoid_layouts
    feedback = ""
    for _attempt in range(5):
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
        errs = validate_x_card_dict(
            parsed,
            mode=mode,
            post_text=linked_post,
            avoid_layouts=effective_avoid,
        )
        if not errs:
            return parsed
        feedback = "\n".join(f"- {e}" for e in errs)
    global _LAST_LLM_ERROR
    if feedback:
        _LAST_LLM_ERROR = (
            f"LLM出力JSONのバリデーションNG（5回試行）: "
            f"{feedback.replace(chr(10), ' ')[:300]}"
        )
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
        "評価", "臨床推論", "推論", "カットオフ", "mcid", "mdc", "bbs", "tug", "spwt", "tct",
        "片脚立位", "検査値", "アルブミン", "crp", "hb", "貧血", "栄養", "glim",
        "測定", "再評価", "質問票", "指標", "スケール", "鑑別", "チェック", "中止基準",
        "測定条件", "テスト", "クラスター", "wainner", "spurling", "ultt", "陽性", "陰性",
        "感度", "特異度", "判定", "判定基準", "聴診", "観察", "主観", "客観", "精度",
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


# ---------------------------------------------------------------------------
# Spec Builders (Structured, Article, & Clinical Pearl — Zero Boilerplate)
# ---------------------------------------------------------------------------


def _sanitize_placeholder(text: str, *, preserve_newlines: bool = False) -> str:
    raw = text or ""
    if preserve_newlines:
        lines = [strip_html(ln) for ln in raw.splitlines()]
        s = "\n".join(ln for ln in lines if ln)
    else:
        s = strip_html(raw)
    for ph in FORBIDDEN_PLACEHOLDER_PHRASES:
        if ph.lower() in s.lower():
            return ""
    return s


def _derive_matrix_headers(topic: str, post: str) -> tuple[str, str]:
    t = f"{topic} {post}"
    if "主観" in t and ("客観" in t or "継続" in t or "限界" in t):
        return "主観判定の限界", "精度を高める運用"
    if "筋トレ" in t and "バランス" in t:
        return "筋トレのみ", "バランス訓練"
    if "大振幅" in t or "大きく" in t:
        return "大きく動かすNG", "小振幅・分離OK"
    return "従来の捉え方", "臨床の正解軸"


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
        focus = _sanitize_placeholder(str(item.get("focus") or ""), preserve_newlines=True).strip()
        interp = _sanitize_placeholder(str(item.get("interpretation") or ""), preserve_newlines=True).strip()
        lbl = _sanitize_placeholder(str(item.get("label") or "")).strip()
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

    title = _sanitize_placeholder(str(data.get("conclusion_title") or "")).strip()
    title_highlight = str(data.get("title_highlight") or "").strip()
    if title_highlight and title_highlight not in title:
        title_highlight = ""

    llm_layout = str(data.get("layout_id") or "").strip()
    if layout_id in VALID_LAYOUT_IDS:
        chosen_layout = layout_id
    elif llm_layout in VALID_LAYOUT_IDS:
        chosen_layout = llm_layout
    else:
        avoid_set = set(avoid_layouts or [])
        fallback_order = ("layout_matrix", "layout_flow", "layout_timeline") if relation_type == "contrast" else ("layout_timeline", "layout_flow", "layout_matrix")
        chosen_layout = next((lid for lid in fallback_order if lid not in avoid_set), fallback_order[0])

    elements = _elements_from_validated_dict(data, relation_type, layout_id=chosen_layout)

    combined_text = " ".join([badge, title] + [f"{e.focus} {e.interpretation}" for e in elements])
    chosen_palette = (
        palette_id
        if palette_id in PALETTES
        else detect_palette_id(combined_text, domain=badge)
    )

    left_header = _sanitize_placeholder(str(data.get("left_header") or "")).strip()
    right_header = _sanitize_placeholder(str(data.get("right_header") or "")).strip()
    if chosen_layout == "layout_matrix" and (not left_header or not right_header):
        fb_l, fb_r = _derive_matrix_headers(title, combined_text)
        left_header = left_header or fb_l
        right_header = right_header or fb_r

    section_header = _sanitize_placeholder(str(data.get("section_header") or "")).strip()

    big_num = str(data.get("big_number") or "").strip()
    big_lbl = _sanitize_placeholder(str(data.get("big_number_label") or "")).strip()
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
        m_pct = re.search(r"(\d{1,3}(?:\.\d+)?)\s*[%％]", big_num)
        if m_pct:
            hero_metric_type = "ratio"
            gauge_pct = max(5, min(98, int(round(float(m_pct.group(1))))))
    else:
        hero_metric_type = "cutoff"

    visual_motif = str(data.get("visual_motif") or "").strip().lower()
    compat_motifs = LAYOUT_COMPATIBLE_MOTIFS.get(chosen_layout, VALID_VISUAL_MOTIFS)
    if visual_motif not in compat_motifs:
        visual_motif = _detect_visual_motif(combined_text, chosen_layout)

    data_badge = _sanitize_placeholder(str(data.get("badge") or "")).strip()
    if mode == "noon_pearl" and data_badge:
        data_badge = _strip_forbidden_noon_words(data_badge)
    if data_badge and _visual_len(data_badge) <= MAX_BADGE_CHARS + 1.0:
        clean_badge = data_badge
    else:
        clean_badge = _sanitize_placeholder(badge).strip() or "臨床視点"

    return XCardSpec(
        badge=clean_badge,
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
        big_number=big_num,
        big_number_label=big_lbl,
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
    structured_card: dict[str, Any] | None = None,
) -> XCardSpec:
    """
    Build a 16:9 X card spec for a night note-intro post using dedicated LLM-generated
    (or explicitly provided) structured JSON. The LLM selects layout_id and visual_motif
    dynamically for the theme while avoiding recent layouts.
    """
    badge_raw = str(art.get("badge") or "臨床視点").split("｜")[0].strip()
    badge = _sanitize_placeholder(badge_raw) or "臨床視点"
    effective_night_post = (night_post or str(art.get("post") or "")).strip()

    # 1. Explicitly passed structured card JSON (validated)
    if isinstance(structured_card, dict):
        errs = validate_x_card_dict(structured_card, mode="note_intro", avoid_layouts=None if forced_layout else avoid_layouts)
        if errs:
            raise ValueError(f"structured_card バリデーションエラー: {'; '.join(errs)}")
        return build_x_card_spec_from_structured(
            structured_card,
            badge=badge,
            mode="note_intro",
            layout_id=forced_layout,
            palette_id=forced_palette,
            avoid_layouts=avoid_layouts,
            extra_meta={"article_key": art.get("key", ""), "source": "structured_arg"},
        )

    art_title = str(art.get("title") or "")
    combined = "\n".join(
        filter(
            None,
            [
                f"記事タイトル: {art_title}",
                f"核心メッセージ: {strip_html(art.get('header_msg', ''))}",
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

    palette_id = (
        forced_palette
        if forced_palette in PALETTES
        else detect_palette_id(combined, domain=badge_raw)
    )

    # 2. Dedicated LLM structured JSON generation (LLM dynamically selects layout_id & visual_motif)
    if use_llm:
        llm_data = summarize_for_x_card_via_llm(
            combined,
            mode="note_intro",
            avoid_layouts=avoid_layouts,
            forced_layout=forced_layout or "",
            linked_post=effective_night_post,
            enforce_night_sync=bool(effective_night_post),
        )
        if llm_data:
            return build_x_card_spec_from_structured(
                llm_data,
                badge=badge,
                mode="note_intro",
                layout_id=forced_layout,
                palette_id=palette_id,
                avoid_layouts=avoid_layouts,
                extra_meta={"article_key": art.get("key", ""), "source": "llm"},
            )

    # 3. Pre-curated structured x_card on article if available & valid
    curated = art.get("x_card")
    if isinstance(curated, dict) and not validate_x_card_dict(curated, mode="note_intro"):
        return build_x_card_spec_from_structured(
            curated,
            badge=badge,
            mode="note_intro",
            layout_id=forced_layout,
            palette_id=forced_palette or palette_id,
            avoid_layouts=avoid_layouts,
            extra_meta={"article_key": art.get("key", ""), "source": "curated"},
        )

    detail = _LAST_LLM_ERROR or ("use_llm=False のためLLM生成スキップ" if not use_llm else "詳細不明")
    raise RuntimeError(
        f"夜用X図解カード用JSONのLLM生成に失敗しました。原因: {detail}。"
        "（一時的なAPI混雑・接続エラーか、GEMINI_API_KEY / OPENAI_API_KEY の認証・設定、"
        "または記事データの構造化 x_card JSON を確認してください）"
    )


def _clean_noon_badge(domain: str, palette_id: str) -> str:
    cleaned = re.sub(
        r"運動器・?NotebookLM(?:文献|スピンオフ)|NotebookLM(?:文献|スピンオフ)",
        "",
        domain or "",
    ).strip(" ・｜|")
    cleaned = _strip_forbidden_noon_words(cleaned)
    if cleaned:
        return _sanitize_placeholder(cleaned).strip() or "臨床評価"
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
    structured_card: dict[str, Any] | None = None,
) -> XCardSpec:
    """
    Build a standalone ultra-concise 16:9 X card spec for a clinical pearl post
    using dedicated LLM-generated (or explicitly provided) structured JSON.
    """
    combined = f"領域: {domain}\nトピック: {topic}\n要約: {summary}\n参考: {reference}"
    palette_id = (
        forced_palette
        if forced_palette in PALETTES
        else detect_palette_id(combined, domain=domain)
    )
    clean_badge = _clean_noon_badge(domain, palette_id)

    if isinstance(structured_card, dict):
        errs = validate_x_card_dict(structured_card, mode="noon_pearl", avoid_layouts=None if forced_layout else avoid_layouts)
        if errs:
            raise ValueError(f"structured_card バリデーションエラー: {'; '.join(errs)}")
        return build_x_card_spec_from_structured(
            structured_card,
            badge=clean_badge,
            mode="noon_pearl",
            footer_right=DEFAULT_X_HANDLE,
            layout_id=forced_layout,
            palette_id=forced_palette or palette_id,
            avoid_layouts=avoid_layouts,
            extra_meta={"source": "structured_arg"},
        )

    if use_llm:
        llm_data = summarize_for_x_card_via_llm(
            combined,
            mode="noon_pearl",
            avoid_layouts=avoid_layouts,
            forced_layout=forced_layout or "",
            linked_post=post,
            enforce_night_sync=False,
        )
        if llm_data:
            return build_x_card_spec_from_structured(
                llm_data,
                badge=clean_badge,
                mode="noon_pearl",
                footer_right=DEFAULT_X_HANDLE,
                layout_id=forced_layout,
                palette_id=palette_id,
                avoid_layouts=avoid_layouts,
                extra_meta={"source": "llm"},
            )

    detail = _LAST_LLM_ERROR or ("use_llm=False のためLLM生成スキップ" if not use_llm else "詳細不明")
    raise RuntimeError(
        f"臨床知見X図解カード用JSONのLLM生成に失敗しました（トピック: {topic}）。原因: {detail}。"
        "（一時的なAPI混雑・接続エラーか、GEMINI_API_KEY / OPENAI_API_KEY の認証・設定、"
        "または構造化カードJSONを確認してください）"
    )


# ---------------------------------------------------------------------------
# Hero Inline SVG Diagrams (25-35% of Card Area)
# ---------------------------------------------------------------------------


def _esc(s: str) -> str:
    return html.escape(s or "", quote=True)


def _format_card_text_html(s: str) -> str:
    """Escape card text while honoring explicit natural phrase breaks ('\\n' or ' ／ ')."""
    txt = (s or "").strip()
    if "\n" in txt:
        lines = [_esc(ln.strip()) for ln in txt.splitlines() if ln.strip()]
        return "<br>".join(lines)
    if " ／ " in txt:
        parts = [p.strip() for p in txt.split(" ／ ") if p.strip()]
        if len(parts) == 2:
            return f"{_esc(parts[0])} ／<br>{_esc(parts[1])}"
    return _esc(txt)


def _format_card_interp_html(s: str) -> str:
    """Render interpretation cleanly; multi-line strings become scannable item rows."""
    txt = (s or "").strip()
    if "\n" in txt:
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        if len(lines) >= 2:
            rows = []
            for ln in lines:
                cleaned = ln.lstrip("・•▪▸- ").strip()
                rows.append(
                    f'<div class="interp-item"><span class="interp-dot"></span><span>{_esc(cleaned)}</span></div>'
                )
            return f'<div class="interp-list">{"".join(rows)}</div>'
    return _format_card_text_html(txt)


_WARNING_CRITERIA_KEYWORDS: tuple[str, ...] = (
    "中止",
    "中断",
    "即中止",
    "危険",
    "禁忌",
    "レッドフラッグ",
    "赤旗",
    "悪化",
    "急増",
    "脱力",
    "麻痺",
    "限界",
    "受診",
    "連携",
    "緊急",
)


def _select_single_warning_index(elems: list[XCardElement]) -> int | None:
    """Return 1-based index of the SINGLE card representing stop criteria / danger signs (or None)."""
    for idx in range(len(elems), 0, -1):
        el = elems[idx - 1]
        combined = f"{el.label} {el.focus} {el.interpretation}"
        if any(kw in combined for kw in _WARNING_CRITERIA_KEYWORDS):
            return idx
    for idx in range(len(elems), 0, -1):
        if elems[idx - 1].symbol == "⚠":
            return idx
    return None


def _title_font_size(title: str) -> int:
    n = _visual_len(title)
    if n <= 13:
        return 58
    if n <= 15.5:
        return 54
    if n <= 18.5:
        return 49
    if n <= 21:
        return 44
    return 40


def _card_focus_font_size(focus: str, *, is_matrix: bool = False) -> int:
    lines = [ln.strip() for ln in (focus or "").splitlines() if ln.strip()] or [focus or ""]
    max_line = max(_visual_len(ln) for ln in lines)
    n = _visual_len(focus)
    if is_matrix:
        if max_line <= 10 and n <= 12:
            return 31
        if max_line <= 13 and n <= 16:
            return 28
        return 25
    # 3-column cards (timeline / flow / grid) — expanded canvas without decorative top banner
    if max_line <= 9 and n <= 11:
        return 34
    if max_line <= 12.5 and n <= 15:
        return 30
    if max_line <= 15.5 and n <= 18:
        return 27
    return 24


def _card_interp_font_size(interp: str, *, is_matrix: bool = False) -> int:
    lines = [ln.strip() for ln in (interp or "").splitlines() if ln.strip()] or [interp or ""]
    max_line = max(_visual_len(ln) for ln in lines)
    n = _visual_len(interp)
    if is_matrix:
        if len(lines) >= 2:
            if max_line <= 13 and len(lines) <= 2:
                return 24
            return 21
        if n <= 16:
            return 25
        if n <= 22:
            return 22
        return 20
    # 3-column cards — generous vertical room for scannable copy
    if len(lines) >= 2:
        if max_line <= 13 and len(lines) <= 2:
            return 26
        if max_line <= 16 and len(lines) <= 3:
            return 23
        return 21
    if n <= 16:
        return 27
    if n <= 22:
        return 24
    if n <= 28:
        return 22
    return 20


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


def _svg_matrix_ng(p: dict[str, str], motif: str = "compare_chart") -> str:
    """Large inline SVG for NG side of layout_matrix, driven by JSON visual_motif."""
    if motif == "compare_load":
        # Insufficient / Erratic Load Bars + Warning Triangle
        return """
        <svg class="matrix-svg" viewBox="0 0 460 148" fill="none" xmlns="http://www.w3.org/2000/svg">
          <line x1="28" y1="34" x2="432" y2="34" stroke="#334155" stroke-width="1.5" stroke-dasharray="5 6"/>
          <line x1="28" y1="78" x2="432" y2="78" stroke="#334155" stroke-width="1.5" stroke-dasharray="5 6"/>
          <line x1="28" y1="122" x2="432" y2="122" stroke="#475569" stroke-width="2.5"/>
          <!-- Flat low-load bars + sudden uncontrolled spike -->
          <rect x="52" y="96" width="44" height="26" rx="7" fill="#EF4444" fill-opacity="0.38" stroke="#EF4444" stroke-width="2.5"/>
          <rect x="118" y="94" width="44" height="28" rx="7" fill="#EF4444" fill-opacity="0.38" stroke="#EF4444" stroke-width="2.5"/>
          <rect x="184" y="28" width="44" height="94" rx="7" fill="#EF4444" fill-opacity="0.58" stroke="#FCA5A5" stroke-width="2.5"/>
          <rect x="250" y="102" width="44" height="20" rx="7" fill="#EF4444" fill-opacity="0.32" stroke="#EF4444" stroke-width="2.5"/>
          <!-- Warning Emblem -->
          <g transform="translate(344, 34)">
            <polygon points="34,4 66,58 2,58" fill="#EF4444" fill-opacity="0.22" stroke="#EF4444" stroke-width="4" stroke-linejoin="round"/>
            <line x1="34" y1="22" x2="34" y2="40" stroke="#FCA5A5" stroke-width="4.5" stroke-linecap="round"/>
            <circle cx="34" cy="49" r="3" fill="#FCA5A5"/>
          </g>
        </svg>
        """
    if motif == "compare_posture":
        # Compensated / Tilted Human Pictogram + Red Stress Ring
        return """
        <svg class="matrix-svg" viewBox="0 0 460 148" fill="none" xmlns="http://www.w3.org/2000/svg">
          <line x1="230" y1="18" x2="230" y2="134" stroke="#4C1D2A" stroke-width="2.5" stroke-dasharray="5 5"/>
          <line x1="120" y1="134" x2="340" y2="134" stroke="#475569" stroke-width="2.5"/>
          <circle cx="266" cy="40" r="14" fill="#FCA5A5"/>
          <path d="M 262 56 L 234 94 L 210 132 M 234 94 L 258 132 M 252 66 L 296 88" stroke="#EF4444" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>
          <path d="M 230 30 A 44 44 0 0 1 264 40" stroke="#EF4444" stroke-width="4" stroke-dasharray="5 4"/>
          <circle cx="234" cy="94" r="18" fill="rgba(239,68,68,0.28)" stroke="#EF4444" stroke-width="3"/>
          <g transform="translate(352, 24)">
            <polygon points="30,4 58,52 2,52" fill="#EF4444" fill-opacity="0.22" stroke="#EF4444" stroke-width="3.5" stroke-linejoin="round"/>
            <line x1="30" y1="20" x2="30" y2="36" stroke="#FCA5A5" stroke-width="4" stroke-linecap="round"/>
            <circle cx="30" cy="44" r="2.8" fill="#FCA5A5"/>
          </g>
        </svg>
        """
    # Default compare_chart: downward trend + warning emblem
    return f"""
    <svg class="matrix-svg" viewBox="0 0 460 148" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="ngArea" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#EF4444" stop-opacity="0.34"/>
          <stop offset="100%" stop-color="#EF4444" stop-opacity="0.02"/>
        </linearGradient>
      </defs>
      <line x1="24" y1="30" x2="436" y2="30" stroke="#334155" stroke-width="1.5" stroke-dasharray="5 6"/>
      <line x1="24" y1="76" x2="436" y2="76" stroke="#334155" stroke-width="1.5" stroke-dasharray="5 6"/>
      <line x1="24" y1="122" x2="436" y2="122" stroke="#475569" stroke-width="2"/>
      <path d="M 38 42 C 110 38, 155 72, 225 68 C 285 65, 330 105, 412 116 L 412 122 L 38 122 Z" fill="url(#ngArea)"/>
      <path d="M 38 42 C 110 38, 155 72, 225 68 C 285 65, 330 105, 412 116" stroke="#EF4444" stroke-width="5.5" stroke-linecap="round"/>
      <circle cx="135" cy="58" r="7" fill="#1F1726" stroke="#FCA5A5" stroke-width="3.5"/>
      <circle cx="268" cy="79" r="7" fill="#1F1726" stroke="#EF4444" stroke-width="3.5"/>
      <g transform="translate(358, 22)">
        <polygon points="34,4 66,58 2,58" fill="#EF4444" fill-opacity="0.22" stroke="#EF4444" stroke-width="4" stroke-linejoin="round"/>
        <line x1="34" y1="22" x2="34" y2="40" stroke="#FCA5A5" stroke-width="4.5" stroke-linecap="round"/>
        <circle cx="34" cy="49" r="3" fill="#FCA5A5"/>
      </g>
      <polygon points="424,118 405,107 408,125" fill="#EF4444"/>
    </svg>
    """


def _svg_matrix_ok(p: dict[str, str], motif: str = "compare_chart") -> str:
    """Large inline SVG for OK side of layout_matrix, driven by JSON visual_motif."""
    if motif == "compare_load":
        # Progressive Optimal Load Bars + Upward Trend Arrow + Check Crest
        return """
        <svg class="matrix-svg" viewBox="0 0 460 148" fill="none" xmlns="http://www.w3.org/2000/svg">
          <line x1="28" y1="34" x2="432" y2="34" stroke="rgba(255,255,255,0.22)" stroke-width="1.5" stroke-dasharray="5 6"/>
          <line x1="28" y1="78" x2="432" y2="78" stroke="rgba(255,255,255,0.22)" stroke-width="1.5" stroke-dasharray="5 6"/>
          <line x1="28" y1="122" x2="432" y2="122" stroke="rgba(255,255,255,0.48)" stroke-width="2.5"/>
          <!-- Progressive ascending bars -->
          <rect x="134" y="88" width="46" height="34" rx="8" fill="rgba(255,255,255,0.34)" stroke="#FFFFFF" stroke-width="2.5"/>
          <rect x="202" y="68" width="46" height="54" rx="8" fill="rgba(255,255,255,0.52)" stroke="#FFFFFF" stroke-width="2.5"/>
          <rect x="270" y="48" width="46" height="74" rx="8" fill="rgba(255,255,255,0.72)" stroke="#FFFFFF" stroke-width="2.5"/>
          <rect x="338" y="28" width="46" height="94" rx="8" fill="#FFFFFF" stroke="#FFFFFF" stroke-width="2.5"/>
          <!-- Smooth upward trajectory -->
          <path d="M 156 76 L 225 56 L 293 36 L 361 18" stroke="#FFFFFF" stroke-width="4" stroke-dasharray="6 4" stroke-linecap="round"/>
          <!-- Check Crest on Left -->
          <g transform="translate(36, 36)">
            <circle cx="30" cy="30" r="28" fill="rgba(255,255,255,0.22)" stroke="#FFFFFF" stroke-width="3.5"/>
            <path d="M 17 31 L 26 40 L 44 21" stroke="#FFFFFF" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>
          </g>
        </svg>
        """
    if motif == "compare_posture":
        # Upright Centered Human Pictogram + Vertical Axis + Check Crest
        return """
        <svg class="matrix-svg" viewBox="0 0 460 148" fill="none" xmlns="http://www.w3.org/2000/svg">
          <line x1="230" y1="14" x2="230" y2="136" stroke="rgba(255,255,255,0.65)" stroke-width="3" stroke-dasharray="6 4"/>
          <line x1="120" y1="134" x2="340" y2="134" stroke="rgba(255,255,255,0.45)" stroke-width="2.5"/>
          <circle cx="230" cy="34" r="14" fill="#FFFFFF"/>
          <path d="M 230 50 L 230 94 L 212 132 M 230 94 L 248 132 M 230 62 L 204 86 M 230 62 L 256 86" stroke="#FFFFFF" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>
          <circle cx="230" cy="92" r="18" fill="rgba(255,255,255,0.24)" stroke="#FFFFFF" stroke-width="3"/>
          <g transform="translate(36, 20)">
            <circle cx="28" cy="28" r="26" fill="rgba(255,255,255,0.22)" stroke="#FFFFFF" stroke-width="3.5"/>
            <path d="M 16 29 L 25 38 L 41 20" stroke="#FFFFFF" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
          </g>
        </svg>
        """
    # Default compare_chart: upward recovery curve + check crest
    return """
    <svg class="matrix-svg" viewBox="0 0 460 148" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="okArea" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.35"/>
          <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.02"/>
        </linearGradient>
      </defs>
      <line x1="24" y1="30" x2="436" y2="30" stroke="rgba(255,255,255,0.22)" stroke-width="1.5" stroke-dasharray="5 6"/>
      <line x1="24" y1="76" x2="436" y2="76" stroke="rgba(255,255,255,0.22)" stroke-width="1.5" stroke-dasharray="5 6"/>
      <line x1="24" y1="122" x2="436" y2="122" stroke="rgba(255,255,255,0.45)" stroke-width="2"/>
      <path d="M 38 112 C 115 108, 175 84, 248 56 C 312 32, 360 28, 412 24 L 412 122 L 38 122 Z" fill="url(#okArea)"/>
      <path d="M 38 112 C 115 108, 175 84, 248 56 C 312 32, 360 28, 412 24" stroke="#FFFFFF" stroke-width="6" stroke-linecap="round"/>
      <circle cx="152" cy="92" r="7.5" fill="#FFFFFF" fill-opacity="0.9"/>
      <circle cx="282" cy="44" r="8.5" fill="#FFFFFF"/>
      <circle cx="412" cy="24" r="14" fill="rgba(255,255,255,0.28)"/>
      <circle cx="412" cy="24" r="8" fill="#FFFFFF"/>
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


def _svg_flow_pipeline(p: dict[str, str], motif: str = "flow_eval") -> str:
    """Large full-width diagnostic flowchart pipeline SVG for layout_flow, driven by JSON visual_motif."""
    accent = p["accent"]
    accent_b = p["accent_bright"]
    if motif == "cluster_test":
        # Multi-test cluster integration: 2x2 check grid -> Cluster Plus/Filter -> High-Confidence Target
        return f"""
        <svg class="stage-banner-svg" viewBox="0 0 1120 148" fill="none" xmlns="http://www.w3.org/2000/svg">
          <line x1="172" y1="74" x2="948" y2="74" stroke="#334155" stroke-width="6"/>
          <line x1="560" y1="74" x2="948" y2="74" stroke="{accent}" stroke-width="6"/>
          <!-- Node 1: Test Cluster 1 & 2 (Stacked Check Badges) -->
          <rect x="114" y="28" width="116" height="92" rx="22" fill="#1E293B" stroke="#64748B" stroke-width="3.5"/>
          <rect x="134" y="46" width="24" height="24" rx="6" fill="{accent_b}" fill-opacity="0.22" stroke="{accent_b}" stroke-width="2.5"/>
          <path d="M 140 58 L 145 63 L 153 53" stroke="{accent_b}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
          <line x1="168" y1="58" x2="212" y2="58" stroke="#CBD5E1" stroke-width="4" stroke-linecap="round"/>
          <rect x="134" y="80" width="24" height="24" rx="6" fill="{accent_b}" fill-opacity="0.22" stroke="{accent_b}" stroke-width="2.5"/>
          <path d="M 140 92 L 145 97 L 153 87" stroke="{accent_b}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
          <line x1="168" y1="92" x2="212" y2="92" stroke="#CBD5E1" stroke-width="4" stroke-linecap="round"/>
          <!-- Arrow 1 -> 2 -->
          <polygon points="376,74 356,62 356,86" fill="#64748B"/>
          <!-- Node 2: Test Cluster 3 & 4 + Integration -->
          <rect x="502" y="28" width="116" height="92" rx="22" fill="#1E293B" stroke="{accent_b}" stroke-width="4"/>
          <rect x="522" y="46" width="24" height="24" rx="6" fill="{accent}" fill-opacity="0.28" stroke="{accent_b}" stroke-width="2.5"/>
          <path d="M 528 58 L 533 63 L 541 53" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
          <line x1="556" y1="58" x2="600" y2="58" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
          <rect x="522" y="80" width="24" height="24" rx="6" fill="{accent}" fill-opacity="0.28" stroke="{accent_b}" stroke-width="2.5"/>
          <path d="M 528 92 L 533 97 L 541 87" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
          <line x1="556" y1="92" x2="600" y2="92" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
          <!-- Arrow 2 -> 3 -->
          <polygon points="764,74 744,62 744,86" fill="{accent}"/>
          <!-- Node 3: Combined High-Confidence Criterion -->
          <circle cx="948" cy="74" r="54" fill="{accent}" fill-opacity="0.22"/>
          <circle cx="948" cy="74" r="42" fill="{accent}" stroke="#FFFFFF" stroke-width="4"/>
          <path d="M 928 74 L 942 88 L 970 58" stroke="#FFFFFF" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>
        """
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
    """Large full-width clinical alert radar / pulse wave SVG for layout_grid, honoring palette colors."""
    alert_bg = p.get("alert_bg", p["neg_bg"])
    alert_strong = p.get("alert_strong", p["neg_strong"])
    alert_bright = p.get("alert_bright", p["neg_text"])
    alert_soft = p.get("alert_soft", "rgba(239,68,68,0.22)")
    beacon_fill = p.get("alert_beacon_fill", "rgba(234,88,12,0.32)")
    beacon_stroke = p.get("alert_beacon_stroke", "#FB923C")
    return f"""
    <svg class="stage-banner-svg" viewBox="0 0 1120 144" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="4" y="8" width="1112" height="128" rx="18" fill="{alert_bg}" stroke="{alert_strong}" stroke-opacity="0.65" stroke-width="2.5"/>
      <!-- Pulse Wave across banner -->
      <path d="M 28 74 L 220 74 L 244 74 L 262 30 L 282 114 L 304 42 L 322 74 L 510 74 L 532 74 L 552 24 L 572 118 L 594 38 L 614 74 L 810 74 L 832 74 L 852 28 L 872 114 L 892 44 L 912 74 L 1092 74"
            stroke="{alert_strong}" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>
      <!-- 3 Alert Beacons aligned above cards -->
      <g transform="translate(152, 42)">
        <polygon points="30,4 58,54 2,54" fill="{alert_strong}" fill-opacity="0.25" stroke="{alert_bright}" stroke-width="3.5" stroke-linejoin="round"/>
        <line x1="30" y1="20" x2="30" y2="36" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
        <circle cx="30" cy="45" r="2.8" fill="#FFFFFF"/>
      </g>
      <circle cx="560" cy="74" r="22" fill="{alert_soft}" stroke="{alert_strong}" stroke-width="3"/>
      <circle cx="560" cy="74" r="9" fill="{alert_bright}"/>
      <circle cx="948" cy="74" r="26" fill="{beacon_fill}" stroke="{beacon_stroke}" stroke-width="3.5"/>
      <circle cx="948" cy="74" r="11" fill="#FFFFFF"/>
    </svg>
    """


# ---------------------------------------------------------------------------
# 5 High-Impact Dark-Mode HTML Body Renderers
# ---------------------------------------------------------------------------


def _render_body_matrix(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    1. layout_matrix: Symmetric 2 NG (Left dark navy + red accent) vs 2 OK (Right dark navy + vivid accent border).
       Decorative top SVG boxes removed to maximize typography and scanability.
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
            <div class="split-head" style="font-size:{_card_focus_font_size(el.focus, is_matrix=True)}px">{_format_card_text_html(el.focus)}</div>
            <div class="split-sub" style="font-size:{_card_interp_font_size(el.interpretation, is_matrix=True)}px">{_format_card_interp_html(el.interpretation)}</div>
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
            <div class="split-head is-ok" style="font-size:{_card_focus_font_size(el.focus, is_matrix=True)}px">{_format_card_text_html(el.focus)}</div>
            <div class="split-sub is-ok" style="font-size:{_card_interp_font_size(el.interpretation, is_matrix=True)}px">{_format_card_interp_html(el.interpretation)}</div>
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
        <div class="split-list">{ok_html}</div>
      </div>
    </div>
    """


def _render_body_hero(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    2. layout_hero: Giant Ratio Donut/Bar SVG (ratio) OR Cutoff Curve SVG (cutoff)
       + 3 right-hand insight cards on unified dark navy with accent border emphasis.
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
            <div class="hero-row-focus {'is-goal' if idx == len(elems) else ''}">{_format_card_text_html(el.focus)}</div>
            <div class="hero-row-interp {'is-goal' if idx == len(elems) else ''}">{_format_card_interp_html(el.interpretation)}</div>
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
    5. layout_timeline: 3 strict causal cards on full-height dark-navy stage
       (STEP1 Cause -> STEP2 Problem/Compensation -> STEP3 Accent-Bordered Goal).
    """
    elems = spec.elements[:MAX_ELEMENTS]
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
              <div class="chain-focus {cls}" style="font-size:{_card_focus_font_size(el.focus)}px">{_format_card_text_html(el.focus)}</div>
              <div class="card-divider {cls}"></div>
              <div class="chain-interp {cls}" style="font-size:{_card_interp_font_size(el.interpretation)}px">{_format_card_interp_html(el.interpretation)}</div>
            </div>
            """
        )
        if not is_goal:
            cards.append(f'<div class="chain-arrow {"is-hot" if is_problem else ""}">▶</div>')

    return f"""
    <div class="timeline-stage">
      <div class="chain-row">{"".join(cards)}</div>
    </div>
    """


def _render_body_flow(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    3. layout_flow: Full-height 3-step decision/branching flow cards with accent-bordered final step.
       Decorative top banner removed for maximum readability and whitespace.
    """
    elems = spec.elements[:MAX_ELEMENTS]
    warning_idx = _select_single_warning_index(elems)
    nodes: list[str] = []
    for idx, el in enumerate(elems, start=1):
        is_goal = idx == len(elems)
        cls = "is-goal" if is_goal else ""
        warn_prefix = '<span class="warn-glyph">⚠</span>' if idx == warning_idx else ""
        label_html = (
            f'<span class="flow-tag {cls}">{warn_prefix}{_esc(el.label)}</span>'
            if el.label
            else (f'<span class="flow-tag {cls}">{warn_prefix}</span>' if warn_prefix else "")
        )
        nodes.append(
            f"""
            <div class="flow-card {cls}">
              <div class="flow-top">
                <span class="flow-num {cls}">0{idx}</span>
                {label_html}
              </div>
              <div class="flow-focus {cls}" style="font-size:{_card_focus_font_size(el.focus)}px">{_format_card_text_html(el.focus)}</div>
              <div class="card-divider {cls}"></div>
              <div class="flow-interp {cls}" style="font-size:{_card_interp_font_size(el.interpretation)}px">{_format_card_interp_html(el.interpretation)}</div>
            </div>
            """
        )
        if not is_goal:
            nodes.append('<div class="chain-arrow is-hot">▶</div>')

    return f"""
    <div class="timeline-stage">
      <div class="chain-row">{"".join(nodes)}</div>
    </div>
    """


def _render_body_grid(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    4. layout_grid: Full-height 3-column clinical checklist / risk-management cards.
       - No decorative top pulse wave / icon banner.
       - Plain card numbers '01', '02', '03' (no repeated warning triangles).
       - Single '⚠' mark restricted strictly to the ONE card indicating stop criteria / danger signs.
       - Dark navy card background with accent border/label emphasis (no full gradient fills).
    """
    elems = spec.elements[:MAX_ELEMENTS]
    warning_idx = _select_single_warning_index(elems)
    highlight_idx = warning_idx if warning_idx is not None else len(elems)

    cards_list: list[str] = []
    for idx, el in enumerate(elems, start=1):
        is_crit = idx == highlight_idx
        cls = "is-critical" if is_crit else ""
        warn_prefix = '<span class="warn-glyph">⚠</span>' if idx == warning_idx else ""
        tag_html = (
            f'<span class="alert-tag {cls}">{warn_prefix}{_esc(el.label)}</span>'
            if el.label
            else (f'<span class="alert-tag {cls}">{warn_prefix}</span>' if warn_prefix else "")
        )
        cards_list.append(
            f"""
            <div class="alert-card {cls}">
              <div class="alert-top">
                <span class="alert-num {cls}">0{idx}</span>
                {tag_html}
              </div>
              <div class="alert-focus {cls}" style="font-size:{_card_focus_font_size(el.focus)}px">{_format_card_text_html(el.focus)}</div>
              <div class="card-divider {cls}"></div>
              <div class="alert-interp {cls}" style="font-size:{_card_interp_font_size(el.interpretation)}px">{_format_card_interp_html(el.interpretation)}</div>
            </div>
            """
        )
    return f"""
    <div class="timeline-stage">
      <div class="alert-row">{"".join(cards_list)}</div>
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
    accent_bar_color = p.get("alert_bar", p["neg_strong"]) if is_alert else p["accent"]
    alert_crit_num_color = "#0F172A" if spec.palette_id == "eval_reasoning" else "#FFFFFF"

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
    padding: 24px 36px 28px;
    display: flex;
    flex-direction: column;
    gap: 20px;
    overflow: hidden;
  }}

  /* Header: Compact meta + Thumbnail-Grade 52-58px Bold Title */
  .header {{
    display: flex;
    flex-direction: column;
    gap: 8px;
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
    font-size: 18px;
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
    line-height: 1.15;
    color: #FFFFFF;
    letter-spacing: -0.025em;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
    text-wrap: balance;
    text-shadow: 0 4px 18px rgba(0, 0, 0, 0.35);
  }}
  .title-accent {{
    color: {p["accent_bright"]};
  }}

  /* Main Stage (Full vertical canvas without decorative top banner!) */
  .main-stage {{
    flex: 1;
    display: flex;
    min-height: 0;
    min-width: 0;
    overflow: hidden;
  }}

  /* Shared scannable divider & multi-line list styles */
  .card-divider {{
    width: 100%;
    height: 1.5px;
    background: rgba(148, 163, 184, 0.22);
    flex-shrink: 0;
  }}
  .card-divider.is-goal, .card-divider.is-critical {{
    background: {accent_bar_color};
    opacity: 0.45;
  }}
  .card-divider.is-problem {{
    background: {p["neg_border"]};
    opacity: 0.45;
  }}
  .interp-list {{
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .interp-item {{
    display: flex;
    align-items: flex-start;
    gap: 10px;
    line-height: 1.38;
    min-width: 0;
  }}
  .interp-item > span:last-child {{
    min-width: 0;
    flex: 1;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .interp-dot {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: {accent_bar_color};
    margin-top: 0.48em;
    flex-shrink: 0;
  }}
  .split-item.is-ng .interp-dot {{
    background: {p["neg_strong"]};
  }}
  .warn-glyph {{
    margin-right: 5px;
    font-size: 1.05em;
  }}

  /* =========================================================
     1. layout_matrix: Symmetric 2 NG vs 2 OK (Dark Navy Unified)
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
    border-radius: 24px;
    padding: 24px 26px 26px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }}
  .panel-ng {{
    background: {p["surface_alt"]};
    border: 2.5px solid {p["neg_border"]};
    border-top: 8px solid {p["neg_strong"]};
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.34);
  }}
  .panel-ok {{
    background: #132238;
    border: 2.5px solid {p["accent"]};
    border-top: 8px solid {p["accent_bright"]};
    box-shadow: 0 14px 34px rgba(0, 0, 0, 0.38);
  }}
  .panel-header {{
    display: flex;
    align-items: center;
    gap: 14px;
    font-size: 30px;
    font-weight: 900;
    line-height: 1.15;
    flex-shrink: 0;
  }}
  .ng-head {{ color: {p["neg_text"]}; }}
  .ok-head {{ color: {p["accent_bright"]}; }}
  .head-chip {{
    font-size: 18px;
    font-weight: 900;
    padding: 5px 14px;
    border-radius: 9px;
    letter-spacing: 0.06em;
  }}
  .head-chip.is-ng {{ background: {p["neg_strong"]}; color: #FFFFFF; }}
  .head-chip.is-ok {{ background: {p["accent"]}; color: #0F172A; }}

  .split-list {{
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 16px;
  }}
  .split-item {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    display: flex;
    align-items: center;
    gap: 18px;
    padding: 18px 20px;
    border-radius: 16px;
  }}
  .split-txt {{
    min-width: 0;
    flex: 1;
  }}
  .split-item.is-ng {{
    background: rgba(15, 23, 42, 0.65);
    border: 1.5px solid rgba(239, 68, 68, 0.35);
    border-left: 6px solid {p["neg_strong"]};
  }}
  .split-item.is-ok {{
    background: rgba(15, 23, 42, 0.72);
    border: 1.5px solid {p["accent"]};
    border-left: 6px solid {p["accent_bright"]};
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
    flex-shrink: 0;
  }}
  .split-icon.is-ng {{ background: {p["neg_strong"]}; color: #FFFFFF; }}
  .split-icon.is-ok {{ background: {p["accent"]}; color: #0F172A; }}
  .split-head {{
    font-size: 30px;
    font-weight: 900;
    color: #FFFFFF;
    line-height: 1.22;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
    text-wrap: balance;
  }}
  .split-sub {{
    font-size: 23px;
    font-weight: 700;
    color: {p["muted"]};
    margin-top: 8px;
    line-height: 1.32;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
    text-wrap: balance;
  }}
  .split-sub.is-ok {{
    color: #F1F5F9;
    font-weight: 700;
  }}

  .vs-bridge {{
    align-self: center;
    margin: 0 -22px;
    z-index: 10;
    flex-shrink: 0;
  }}
  .vs-circle {{
    width: 74px;
    height: 74px;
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
    background: {p["accent"]};
    color: #0F172A;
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
    padding: 18px 24px;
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
    background: #132238;
    border: 2.5px solid {p["accent"]};
    border-left: 8px solid {p["accent_bright"]};
    box-shadow: 0 12px 30px rgba(0, 0, 0, 0.36);
  }}
  .hero-idx {{
    font-size: 36px;
    font-weight: 900;
    color: {p["accent_bright"]};
    line-height: 1;
    min-width: 52px;
    flex-shrink: 0;
  }}
  .hero-idx.is-goal {{ color: {p["accent_bright"]}; }}
  .hero-row-focus {{
    font-size: 31px;
    font-weight: 900;
    color: #FFFFFF;
    line-height: 1.2;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
    text-wrap: balance;
  }}
  .hero-row-interp {{
    font-size: 24px;
    font-weight: 700;
    color: {p["muted"]};
    margin-top: 6px;
    line-height: 1.3;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
    text-wrap: balance;
  }}
  .hero-row-interp.is-goal {{
    color: #F1F5F9;
    font-weight: 700;
  }}

  /* =========================================================
     3/4/5. layout_timeline, layout_flow, layout_grid Shared Stage
     (No decorative top banner — full vertical height for cards!)
     ========================================================= */
  .timeline-stage {{
    width: 100%;
    height: 100%;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    display: flex;
    flex-direction: column;
  }}
  .chain-row {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    display: flex;
    align-items: stretch;
    gap: 14px;
  }}
  .chain-card, .flow-card {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    border-radius: 24px;
    padding: 30px 28px;
    display: flex;
    flex-direction: column;
    justify-content: flex-start;
    gap: 18px;
    background: {p["surface_alt"]};
    border: 2px solid {p["border"]};
    border-top: 7px solid {p["border"]};
    box-shadow: 0 10px 24px rgba(0, 0, 0, 0.28);
  }}
  .chain-card.is-problem {{
    background: {p["neg_bg"]};
    border: 2.5px solid {p["neg_border"]};
    border-top: 7px solid {p["neg_strong"]};
  }}
  .chain-card.is-goal, .flow-card.is-goal {{
    background: #132238;
    border: 2.5px solid {p["accent"]};
    border-top: 8px solid {p["accent_bright"]};
    box-shadow: 0 14px 34px rgba(0, 0, 0, 0.38);
  }}
  .chain-top, .flow-top, .alert-top {{
    display: flex;
    align-items: center;
    gap: 12px;
    flex-shrink: 0;
  }}
  .chain-num, .flow-num {{
    font-size: 22px;
    font-weight: 900;
    padding: 6px 15px;
    border-radius: 10px;
    background: rgba(148, 163, 184, 0.14);
    border: 1.5px solid {p["border"]};
    color: {p["text"]};
    flex-shrink: 0;
  }}
  .chain-num.is-problem {{
    background: {p["neg_strong"]};
    border-color: {p["neg_strong"]};
    color: #FFFFFF;
  }}
  .chain-num.is-goal, .flow-num.is-goal {{
    background: {p["accent"]};
    border-color: {p["accent"]};
    color: #0F172A;
  }}

  .chain-tag, .flow-tag {{
    font-size: 20px;
    font-weight: 900;
    color: {p["muted"]};
    letter-spacing: 0.02em;
  }}
  .chain-tag.is-problem {{ color: {p["neg_text"]}; }}
  .chain-tag.is-goal, .flow-tag.is-goal {{ color: {p["accent_bright"]}; }}

  .chain-focus, .flow-focus {{
    font-size: 32px;
    font-weight: 900;
    color: #FFFFFF;
    line-height: 1.24;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
    text-wrap: balance;
  }}
  .chain-focus.is-problem {{ color: {p["neg_text"]}; }}
  .chain-focus.is-goal, .flow-focus.is-goal {{ color: #FFFFFF; }}

  .chain-interp, .flow-interp {{
    font-size: 24px;
    font-weight: 700;
    color: {p["muted"]};
    line-height: 1.4;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
    text-wrap: balance;
  }}
  .chain-interp.is-goal, .flow-interp.is-goal {{
    font-weight: 700;
    color: #F1F5F9;
  }}
  .chain-arrow {{
    align-self: center;
    font-size: 32px;
    font-weight: 900;
    color: #64748B;
    flex-shrink: 0;
  }}
  .chain-arrow.is-hot {{
    color: {p["accent_bright"]};
  }}

  /* Checklist / Risk-Management Grid Cards (Dark Navy + Accent Border Emphasis) */
  .alert-row {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    display: flex;
    gap: 20px;
  }}
  .alert-card {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    background: {p["surface_alt"]};
    border: 2px solid {p["border"]};
    border-top: 7px solid {p.get("alert_strong", p["accent"])};
    border-radius: 24px;
    padding: 30px 28px;
    display: flex;
    flex-direction: column;
    justify-content: flex-start;
    gap: 18px;
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.30);
  }}
  .alert-card.is-critical {{
    background: #132238;
    border: 2.5px solid {p.get("alert_strong", p["neg_strong"])};
    border-top: 8px solid {p.get("alert_bright", p["neg_strong"])};
    box-shadow: 0 14px 34px rgba(0, 0, 0, 0.40);
  }}
  .alert-num {{
    background: {p.get("alert_soft", p["accent_soft"])};
    border: 1.5px solid {p.get("alert_strong", p["accent"])};
    color: {p.get("alert_bright", p["accent_bright"])};
    font-size: 22px;
    font-weight: 900;
    padding: 6px 15px;
    border-radius: 10px;
    flex-shrink: 0;
    letter-spacing: 0.03em;
  }}
  .alert-num.is-critical {{
    background: {p.get("alert_strong", p["neg_strong"])};
    border-color: {p.get("alert_strong", p["neg_strong"])};
    color: {alert_crit_num_color};
  }}
  .alert-tag {{
    font-size: 20px;
    font-weight: 900;
    color: {p.get("alert_text", p["muted"])};
    letter-spacing: 0.02em;
  }}
  .alert-tag.is-critical {{
    color: {p.get("alert_bright", p["neg_text"])};
  }}
  .alert-focus {{
    font-size: 32px;
    font-weight: 900;
    color: #FFFFFF;
    line-height: 1.24;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
    text-wrap: balance;
  }}
  .alert-interp {{
    font-size: 24px;
    font-weight: 700;
    color: {p["muted"]};
    line-height: 1.42;
    word-break: auto-phrase;
    overflow-wrap: break-word;
    line-break: strict;
    text-wrap: balance;
  }}
  .alert-interp.is-critical {{
    color: #F1F5F9;
    font-weight: 700;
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
    import sys as _sys
    is_mac = _sys.platform == "darwin"
    # On macOS, Chrome --headless=new includes ~87px of invisible window chrome in --window-size,
    # which causes a bottom tile wrap at exact 675px; render taller and crop the clean top 2400x1350.
    win_h = CARD_HEIGHT + 125 if is_mac else CARD_HEIGHT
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
        f"--window-size={CARD_WIDTH},{win_h}",
        "--force-device-scale-factor=2",
        f"--screenshot={png_path}",
    ]
    with tempfile.TemporaryDirectory() as user_data_dir:
        subprocess.run(
            [*cmd, f"--user-data-dir={user_data_dir}", f"file://{html_path.resolve()}"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    if is_mac and shutil.which("sips"):
        # Note: macOS sips treats --cropOffset 0 0 as center; 1 1 anchors cleanly to top-left
        subprocess.run(
            [
                "sips",
                "--cropOffset",
                "1",
                "1",
                "-c",
                str(CARD_HEIGHT * 2),
                str(CARD_WIDTH * 2),
                str(png_path),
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
        "visual_motif": spec.visual_motif,
        "visual_motif_label": VISUAL_MOTIF_LABELS.get(spec.visual_motif, spec.visual_motif),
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
