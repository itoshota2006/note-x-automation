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

X_FREE_PLAN_MAX_WEIGHTED_LEN = 280  # X無料版の上限（280ウェイト＝全角140文字）
MAX_X_POST_WEIGHTED_LEN = 260       # 安全マージン込み上限（260ウェイト＝全角130文字／目標115〜130文字＝230〜260ウェイト）
MIN_X_POST_TARGET_WEIGHTED_LEN = 230  # 推奨下限目安（230ウェイト＝全角115文字）

MAX_TITLE_CHARS = 15           # 上段タイトルは1行（15文字以内）
MAX_FOCUS_CHARS = 14           # 各カード見出し：10〜14文字以内（名詞・数値・記号）
MAX_INTERP_CHARS = 15          # 超短い補足：10〜15文字以内（情報量の引き算）
MAX_HEADER_CHARS = 10
MAX_LABEL_CHARS = 7            # カードラベル：省略（…）防止のため6〜7文字以内
MAX_BADGE_CHARS = 24
MAX_TOP_RIGHT_BADGE_CHARS = 10
MAX_LOWER_POINT_CHARS = 22     # 廃止済み下段ボックス用（後方互換定数）
MAX_ELEMENTS = 3
MATRIX_ELEMENTS = 4

SLOT_ALLOWED_LAYOUTS: dict[str, tuple[str, ...]] = {
    "next_morning": ("layout_hero", "layout_flow", "layout_matrix", "layout_timeline"),
    "next_noon": (),  # 昼枠はテキストのみ（図解なし）
    "evening": ("layout_cards", "layout_hero", "layout_flow"),
}

VALID_LAYOUT_IDS: tuple[str, ...] = (
    "layout_matrix",    # 昼・型B: 2カラム対比型（左：赤系NG × ／ 右：シアン系OK ◎）
    "layout_cards",     # 夜: 3要素サマリーカード（読むと解決する3つのポイントをアイコン＋短文並列）
    "layout_flow",      # 朝・型A: ステップ・矢印分岐フロー図（最重要1箇所をゴールド/ホワイトで1.5〜2倍強調）
    "layout_grid",      # 昼・型D: 矢印1本「誤解→修正」構造図（左：赤系× 誤解 → 右：シアン系◎ 修正）
    "layout_hero",      # 朝・型C: 数値・基準メーター／テーブル型（最重要数値・カットオフ値をゴールド/ホワイトで1.5〜2倍強調）
    "layout_timeline",  # 動作遷移メカニズム限定（原因→代償→正解）
)

VALID_VISUAL_MOTIFS: tuple[str, ...] = (
    "posture",          # layout_timeline: 人の立位・歩行・代償・正中位のピクトグラム
    "joint",            # layout_timeline: 関節軸・角度・荷重ベクトルの図解
    "emg",              # layout_timeline: 筋活動・筋電図波形・協調活動
    "flow_eval",        # layout_flow: スクリーニング→鑑別フィルタ→判定ターゲット
    "cluster_test",     # layout_flow: 複数テスト項目統合→組み合わせ判定→確度UP
    "compare_chart",    # layout_matrix: 比較・鑑別（曲線/推移対比）
    "compare_load",     # layout_matrix: 比較・鑑別（負荷/設定対比）
    "compare_posture",  # layout_matrix: 比較・鑑別（姿勢/動作対比）
    "cards_evidence",   # layout_cards: 文献・根拠の要点カード並列
    "cards_mechanism",  # layout_cards: 病態・メカニズムの要点カード並列
    "metric",           # layout_hero: 割合ドーナツ/棒グラフ または カットオフ曲線ゲージ
    "alert",            # layout_grid: 危険サイン・確認サインチェックリスト
)

VISUAL_MOTIF_LABELS: dict[str, str] = {
    "posture": "立位・代償・正中位ピクトグラム",
    "joint": "関節軸・荷重ベクトル図",
    "emg": "筋活動・EMG波形図",
    "flow_eval": "診断・評価フローアイコン",
    "cluster_test": "テストクラスター統合アイコン",
    "compare_chart": "左右対称 比較・鑑別（曲線/指標）",
    "compare_load": "左右対称 比較・鑑別（負荷/設定）",
    "compare_posture": "左右対称 比較・鑑別（姿勢/動作）",
    "cards_evidence": "文献・根拠 横並び小カード並列",
    "cards_mechanism": "病態・メカニズム 横並び小カード並列",
    "metric": "割合・カットオフゲージ図",
    "alert": "危険サイン・確認サインチェックリスト",
}

LAYOUT_COMPATIBLE_MOTIFS: dict[str, tuple[str, ...]] = {
    "layout_timeline": ("posture", "joint", "emg"),
    "layout_flow": ("flow_eval", "cluster_test"),
    "layout_matrix": ("compare_chart", "compare_load", "compare_posture"),
    "layout_cards": ("cards_evidence", "cards_mechanism"),
    "layout_hero": ("metric",),
    "layout_grid": ("alert",),
}

# Internal labels for logs/email metadata ONLY — NEVER rendered inside the PNG image.
LAYOUT_LABELS: dict[str, str] = {
    "layout_matrix": "昼・型B：2カラム対比型（左：赤系NG × ／ 右：シアン系OK ◎）",
    "layout_cards": "夜：3要素サマリーカード（アイコン＋短文3並列）",
    "layout_hero": "朝・型C：数値・基準メーター／テーブル型（最重要数値1.5〜2倍強調）",
    "layout_flow": "朝・型A：ステップ・矢印分岐フロー図（決定的分岐/数値1.5〜2倍強調）",
    "layout_grid": "昼・型D：矢印1本「誤解→修正」構造図（赤系× → シアン系◎）",
    "layout_timeline": "動作遷移メカニズム（原因→代償→正解ステップ図）",
}

# Fixed semantic color roles on Dark Navy (#0F172A):
#   - Cyan/Blue : Normal / Recommended (OK) / Evaluation steps / Clinical reasoning
#   - Red/Orange: Stop criteria / Caution / NG
#   - Gold/White: Conclusion / Key numbers / Cutoff values
SEMANTIC_COLORS: dict[str, str] = {
    "bg": "#0F172A",
    "surface": "#1E293B",
    "surface_alt": "#162033",
    "border": "#334155",
    "ok_main": "#06B6D4",
    "ok_bright": "#38BDF8",
    "ok_deep": "#0284C7",
    "ok_soft": "rgba(6, 182, 212, 0.16)",
    "ok_text": "#67E8F9",
    "ng_main": "#EF4444",
    "ng_bright": "#F97316",
    "ng_soft": "rgba(239, 68, 68, 0.18)",
    "ng_text": "#FCA5A5",
    "gold_main": "#FBBF24",
    "gold_deep": "#F59E0B",
    "gold_soft": "rgba(251, 191, 36, 0.18)",
    "gold_text": "#FDE68A",
    "white": "#FFFFFF",
    "text": "#F8FAFC",
    "muted": "#CBD5E1",
    "dim": "#94A3B8",
}

VALID_CARD_ICONS: tuple[str, ...] = (
    "chart",
    "target",
    "check",
    "muscle",
    "bone",
    "brain",
    "shield",
    "clock",
    "activity",
    "book",
)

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
# Slot-Specific X Post Prompt Rules (Human-Tone Clinical PT, 115-130 JP chars / X Free Plan <= 260/280w)
# ---------------------------------------------------------------------------

X_POST_COMMON_RULES = """【X投稿本文の共通絶対ルール（全時間帯共通・X無料版対応／脱テンプレ・人間味重視）】
- **ペルソナ・トーン**：臨床10年目の理学療法士が、現場でふと思った違和感・本音・経験則を同僚にボソッと共有するような自然で飾らないトーンで書くこと（※ただし「10年目」「若手」「新人」「初心者」「新卒」「中堅」「ベテラン」「〇年目」などの経験年数ラベル自体は本文に絶対に書かないこと）。
- **文字数・段落構成（X無料版・厳守）**：
  - 1行目（20〜30文字）は、具体的な現場の場面やよくある誤解・違和感からスッと入ること。
  - 2〜3行ごとに空行を入れ、スマホのタイムラインで息苦しくなく読めるリズムで **115〜130文字（X換算 230〜260/280ウェイト以内）** に収めること。
  - **凝縮・引き締め**：要点は削らず、冗長な接続詞（「そして」「また」「したがって」「さらに」等）や重複表現・回りくどい前置きを削って密度高く引き締めること。
- **機械的な定型表現の完全禁止（違反即NG）**：
  - 冒頭の `【〇〇：△△】` や `【〇〇】` のような見出し括弧を1行目に置かないこと。
  - `NG：〜` / `OK：〜`、`NG:〜` / `OK:〜` のようなテンプレ対比形式を使わないこと。
  - 末尾の `次の〇〇のカンペに👇`、`明日の評価前に1回だけ確認を👇`、`保存推奨`、`〜のカンペに👇` のような機械的定型CTAを絶対に使わないこと。
- 英数字・記号（TKA, LSS, 90°, 13.5秒, 28kg など）は半角で統一すること。
- **簡体字・文字化け厳禁**：必ず日本の常用漢字・標準日本語を使用し、中国語の簡体字（例：动→動、发→発、进→進、评→評、关节→関節、恢复→回復、训练→訓練、强度→強度、检查→検査、压→圧、软→軟、韧带→靭帯 など）を一切混入させないこと。
- **文体の統一（厳守）**：1つの投稿内で「です・ます調（敬体）」と「だ・である調（常体）」を不自然に混在させず、自然な話し言葉・臨床メモの文体に統一すること。
- **自然な臨床日本語**：「必ず統合評価して判断に迷いをなくす」「〜を担保する」「〜に資する」のような硬い直訳調・翻訳調や、論文調の硬い文末（〜不適切です／〜示唆されています等）、指示口調（〜してください／〜しましょう／〜すべきです）は禁止。
- 箇条書きや文中で助詞の「や」を2回以上連続させない（中黒「・」や読点「、」を使う）。
"""

X_POST_MORNING_RULES = """【朝枠（臨床知見＋図解カード付き・リンクなし）の構成ルール】
- 目的：現場で「たしかに」「これ見落としがちだよな」と腑に落ちて見返したくなる臨床メモ。
- note誘導リンク：なし（URL・note・ノート・記事・リンク・リプ欄は絶対禁止）。
- 1行目（20〜30文字）：冒頭に `【〜】` は置かず、具体的な臨床場面やよくある見落としから自然に入る。
  ・NG例：`【人工膝関節全置換術：TKA】屈曲ばかり追うと歩行で詰まる。`
  ・OK例：`TKA術後、屈曲角度ばかり追ってた時期がありました。`
- 中段：2〜3行ごとに空行を入れつつ、経験則や文献の基準値・評価の急所を自分の言葉で噛み砕いて **115〜130文字（X換算 230〜260/280ウェイト以内）** に引き締めて伝える（`NG：〜 / OK：〜` 形式は禁止）。
- 結び：`次の〇〇のカンペに👇` のようなテンプレCTAは禁止。現場での実感や余韻の残る自然なひとことで締める。
"""

X_POST_NOON_RULES = """【昼枠（テキストのみ・画像なし・リンクなし）の構成ルール】
- 目的：タイムラインでふと手が止まる、現場の違和感・本音・気づきの短文投稿（図解画像は添付しない）。
- note誘導リンク：なし（URL・note・ノート・記事・リンク・リプ欄は絶対禁止）。
- 1行目（20〜30文字）：冒頭に `【〜】` は置かず、現場のリアルな場面・ヒヤリ・ちょっとした思い込みから入る。
  ・NG例：`術後9か月なら安全、という思い込みはリスキーです。` / `NG：〜 OK：〜`
  ・OK例：`痛いまま筋トレを続けて、翌日に腫れが引かない患者さん。`
- 中段：2〜3行ごとに空行を入れ、`NG：〜 / OK：〜` のようなテンプレ対比は使わず、普通の会話や臨床の気づきとして「なぜズレるのか」「どこを見直すか」を **115〜130文字（X換算 230〜260/280ウェイト以内）** で語る。要点は削らず冗長な接続詞や重複表現を削ること。
- 結び：画像への誘導（「下の図解」等）やテンプレCTA（「カンペに👇」等）は絶対に入れず、テキスト単体で自然に言い切る。
"""

X_POST_NIGHT_RULES = """【夜枠（note誘導型・URLは本文から完全分離）の構成ルール】
- 目的：公開済みnote記事への自然な誘導（本文にURLを置かず、リプ欄へ案内する）。
- **URL完全分離（絶対厳守）**：
  - 本文中に `https://` `http://` `note.com` などのURLを**一切含めないこと**。
  - `続きはこちら` のような定型フレーズや押し売り表現（`noteへ👇` `今すぐチェック` `必見` 等）も禁止。
- 1行目（20〜30文字）：冒頭に `【〜】` は置かず、記事テーマにまつわる現場の迷い・違和感から自然に入る。
- 中段：2〜3行ごとに空行を入れ、現場で判断がブレやすいポイントや、押さえておくと楽になる視点を **115〜130文字（X換算 230〜260/280ウェイト以内）** で引き締めて語る。要点は削らず冗長な接続詞や重複表現を削ること。
- 結び：「整理したやつリプ欄に置いときます」「細かい判断軸はリプ欄に置いておきます」のように、押しつけがましくない自然なひとことで締める（URLはメール内の別欄『【リプライ欄用URL】』に記載される）。
"""

# Backward-compatible alias
X_POST_HYBRID_STYLE_RULES = X_POST_COMMON_RULES

# ---------------------------------------------------------------------------
# LLM Summarization Prompt (High-Readability Mobile-First Dark-Navy Card JSON)
# ---------------------------------------------------------------------------

X_CARD_SUMMARY_SYSTEM_PROMPT = """あなたは理学療法の臨床インフォグラフィック・アートディレクターです。
スマホのXタイムライン上で「拡大せずに一瞬で読める」【引き算デザイン・大文字・1点集中】の16:9（1200×675px）図解カード専用JSONを設計してください。

【スマホ即読・情報引き算の絶対ルール】
- 背景：ダークネイビー（#0F172A）固定。
- **下段ボックス廃止**：下段の「臨床のコツ」「根拠・補足」ボックスは廃止したため、`clinical_points` / `right_column_points` は出力しないこと（空配列にする）。補足は投稿本文側で語る。
- **極限の文字数引き算**：
  - `conclusion_title`：1行・全角15文字以内（疑問形・途中切れ禁止）。
  - 各要素の `label`（カードラベル）：**6〜7文字以内**の短い名詞タグ（「…」による途中省略を防ぐため厳守。例：`ROM制限`, `評価の差`, `運動選択`, `歩行統合`）。
  - 各要素の `focus`（見出し）：**10〜14文字以内**（名詞・数値・記号で短く言い切る。助詞が孤立しない自然な文節構成にすること）。
  - 各要素の `interpretation`（超短い補足）：**10〜15文字以内**（余白を広げてスマホ縮小でも潰れない長さにする）。
- **視覚的な1点集中（メリハリ）**：
  - 1枚の中で「一番最初に目が行く主役要素」を1つに絞る。
  - 明確な数字（例：`50%`, `5回`, `80°`, `13.5秒`）があるテーマは積極的に `layout_hero` を選び、特大数字を主役にする。
  - 比較・対比が核のテーマは `layout_matrix`（赤系NG × vs シアン/エメラルドOK ◎）を選ぶ。
  - 評価手順・3ステップが核のテーマは `layout_flow`（最重要1ステップを `spotlight_index` で強調）または `layout_cards`（夜用・右端の結論カードを強調）を選ぶ。
- 本文の丸コピペ・言い換えは禁止。本文を補完する数値・基準・対比を短い単語で構造化すること。

【構造タイプ別の指定】
- **数字強調型 (`layout_hero`)**：`big_number`（特大数値：例 `50%`, `5回`, `13.5秒`）、`big_number_label`（10文字以内）、`hero_metric_type`（`ratio` または `cutoff`）、`elements` 3項目（各 `focus` 10〜14字、`interpretation` 10〜15字）。※単なる項目数「3原則」等は `big_number` 禁止。
- **NG/OK比較型 (`layout_matrix`, `matrix_mode: "ng_ok"`)**：左NG `×` 2項目＋右OK `◎` 2項目の計4要素。`elements[0].label == elements[2].label`、`elements[1].label == elements[3].label` で対称見出しを揃え、`left_header` に `NG`/`×`、`right_header` に `OK`/`◎` を含めないこと。
- **3ステップ・評価フロー型 (`layout_flow`)**：`elements` 3項目。最重要1箇所を `spotlight_index`（1〜3）で指定。
- **動作連鎖メカニズム型 (`layout_timeline`)**：動作・姿勢の因果遷移のみ（原因→代償→正解の3項目）。
- **夜用・3要素サマリー型 (`layout_cards`)**：`elements` 3項目（各要素に `icon` 指定。3番目を最重要の結論カードとして強調表示）。

【visual_motif の選択（レイアウト整合厳守）】
  - `layout_flow`：`"flow_eval"` / `"cluster_test"`
  - `layout_hero`：`"metric"`
  - `layout_matrix`：`"compare_chart"` / `"compare_load"` / `"compare_posture"`
  - `layout_cards`：`"cards_evidence"` / `"cards_mechanism"`
  - `layout_timeline`：`"posture"` / `"joint"` / `"emg"`（動作遷移のみ）

【出力JSONスキーマ（厳守）】
{
  "article_type": "A | B | C | D",
  "layout_id": "layout_hero | layout_flow | layout_matrix | layout_cards | layout_timeline",
  "visual_motif": "metric | flow_eval | cluster_test | compare_chart | compare_load | compare_posture | cards_evidence | cards_mechanism | posture | joint | emg",
  "badge": "全角24文字以内の左上バッジ（疾患名・評価名を記載）",
  "top_right_badge": "全角10文字以内の右上バッジ（例: '数値基準', '評価フロー', 'NG/OK対比', '記事要点'）",
  "conclusion_title": "1行・全角15文字以内の強い結論タイトル（疑問形・途中切れ禁止）",
  "title_highlight": "conclusion_title内の強調語句（部分文字列）",
  "spotlight_index": 2,
  "relation_type": "contrast または flow",
  "matrix_mode": "ng_ok（layout_matrix時。他は空文字）",
  "hero_metric_type": "ratio または cutoff（layout_hero時。他は空文字）",
  "left_header": "layout_matrix時の左見出し（8字以内。NG/×は含めない。他は空文字）",
  "right_header": "layout_matrix時の右見出し（8字以内。OK/◎は含めない。他は空文字）",
  "big_number": "layout_hero時の特大数値（例: '50%', '5回', '80°'。他は空文字）",
  "big_number_label": "big_numberの短い補足（10字以内。他は空文字）",
  "gauge_pct": 65,
  "elements": [
    {"symbol": "①|②|③|×|◎", "icon": "layout_cards時のみ（chart|target|check|muscle|bone|brain|shield|clock|activity|book）", "label": "6〜7字以内の短い名詞タグ（省略防止）", "focus": "10〜14文字以内の見出し（名詞・数値・記号）", "interpretation": "10〜15文字以内の超短い補足"}
  ]
}

【絶対禁止事項】
- 中国語の簡体字（例：动→動、发→発、进→進、关节→関節 等）や文字化け文字の混入。
- layout_matrixの `left_header` に `NG`/`×`、`right_header` に `OK`/`◎` を含めること。
- 助詞の「や」を2回以上連続させること。
- 「若手」「新人」「初心者」「新卒」「中堅」「ベテラン」「1〜5年目」「〇年目」などの経験年数表記。
- 固定プレースホルダー文言・英語メタラベル・根拠なき数値の捏造・単語の途中切れ。
- JSONオブジェクトのみを出力すること（コードフェンスや解説文なし）。
"""

# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass
class XCardElement:
    focus: str           # 8-12 chars noun/number/symbol phrase
    interpretation: str  # Short number/condition/symbol note
    symbol: str = ""     # "×", "◎", "A", "B", "①", "②", "③", "☑", "⚠"
    label: str = ""      # Short tag (<= 10 chars; symmetric row header in layout_matrix)
    icon: str = ""       # Icon key for layout_cards ("chart", "target", "check", etc.)


@dataclass
class XCardSpec:
    badge: str
    conclusion_title: str                # 1 line, <= 15 chars
    elements: list[XCardElement]         # 4 for layout_matrix, 2 for layout_grid (noon D), 3 for others
    takeaway: str = ""                   # Deprecated for visual footer (no footer bar)
    title_highlight: str = ""            # Substring of conclusion_title highlighted in gold/cyan
    relation_type: str = "flow"          # "flow" | "contrast"
    mode: str = "note_intro"             # "note_intro" | "noon_pearl"
    slot: str = ""                       # "next_morning" | "next_noon" | "evening"
    spotlight_index: int = 0             # 1-based index of 1.5-2x gold/white spotlight item in layout_flow
    footer_right: str = DEFAULT_X_HANDLE
    layout_id: str = "layout_flow"
    palette_id: str = "eval_reasoning"
    visual_motif: str = "metric"
    hero_metric_type: str = "cutoff"     # "ratio" | "cutoff" (for layout_hero)
    left_header: str = ""                # Topic-specific left panel header for layout_matrix
    right_header: str = ""               # Topic-specific right panel header for layout_matrix
    section_header: str = ""             # Optional topic-specific sub-header
    big_number: str = ""                 # Highlight stat for layout_hero (e.g. "90°", "13.5秒")
    big_number_label: str = ""           # Short label under big_number (<= 10 chars)
    gauge_pct: int = 65                  # 5..95 gauge / ratio percentage for layout_hero
    article_type: str = ""               # "A" | "B" | "C" | "D"
    top_right_badge: str = ""            # Top-right compact badge (<= 10 chars)
    matrix_mode: str = "ng_ok"           # "ng_ok" (default for noon B) | "compare"
    clinical_points: list[str] = field(default_factory=list)      # Lower-left: 💡臨床のコツ (1-2 lines)
    right_column_mode: str = "caution"   # "caution" (⚠中止基準・注意) | "evidence" (📌根拠・補足)
    right_column_title: str = ""         # Lower-right heading
    right_column_points: list[str] = field(default_factory=list)  # Lower-right bullets (1-2 lines)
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
        "比較・鑑別の整理は図解にまとめました",
        "左右対比の全体像は添付図解で確認できます",
    ),
    "layout_cards": (
        "文献要点と根拠の整理は図解にまとめました",
        "要点と補足は添付図解で確認できます",
    ),
    "layout_flow": (
        "評価ステップの全体像は図解にまとめました",
        "確認手順と判断基準は添付図解で確認できます",
    ),
    "layout_timeline": (
        "原因から介入までの運動連鎖は図解にまとめました",
        "代償のメカニズムと評価軸は添付図解で確認できます",
    ),
    "layout_hero": (
        "基準値と判断ラインの全体像は図解にまとめました",
        "カットオフ値と臨床判断は添付図解で確認できます",
    ),
    "layout_grid": (
        "現場で使える確認サインは図解にまとめました",
        "リスク管理のチェック項目は添付図解で確認できます",
    ),
}

NIGHT_LAYOUT_DIAGRAM_CTAS: dict[str, tuple[str, ...]] = {
    "layout_matrix": (
        "比較の整理は添付図解、詳細はリプ欄にまとめました",
        "鑑別の対比は図解、具体策はリプ欄に整理しています",
    ),
    "layout_cards": (
        "要点の整理は添付図解、詳細はリプ欄にまとめました",
        "根拠と臨床応用は図解・リプ欄に整理しています",
    ),
    "layout_flow": (
        "評価手順の全体像は添付図解、詳細はリプ欄にまとめました",
        "確認ステップと判断基準は図解・リプ欄に整理しています",
    ),
    "layout_timeline": (
        "運動連鎖の整理は添付図解、詳細はリプ欄にまとめました",
        "原因から介入までの流れは図解・リプ欄に整理しています",
    ),
    "layout_hero": (
        "基準値と臨床判断は添付図解、詳細はリプ欄にまとめました",
    ),
    "layout_grid": (
        "確認サインの整理は添付図解、詳細はリプ欄にまとめました",
        "安全管理のチェック項目は図解・リプ欄に整理しています",
    ),
}

# Mismatch cues: words that must NOT appear in a CTA for the given layout_id
_LAYOUT_CTA_FORBIDDEN_WORDS: dict[str, tuple[str, ...]] = {
    "layout_flow": ("NGと正解", "NG例", "比較図", "比較しました", "比較できます", "対比"),
    "layout_cards": ("NGと正解", "NG例", "鑑別フロー", "評価フロー"),
    "layout_timeline": ("NGと正解", "NG例", "比較図", "比較しました", "比較できます", "対比"),
    "layout_hero": ("NGと正解", "NG例", "比較図", "比較しました", "比較できます", "対比"),
    "layout_grid": ("NGと正解", "NG例", "比較図", "比較しました", "比較できます", "対比"),
    "layout_matrix": ("鑑別フロー", "評価フロー", "ステップ図", "運動連鎖"),
}


_FULLWIDTH_ALNUM_TRANS = str.maketrans(
    "０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ％＋－／",
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz%+-/",
)


def normalize_halfwidth_alnum(text: str) -> str:
    """Convert full-width alphanumerics and common clinical symbols (%, +, -, /) to half-width."""
    if not text:
        return ""
    return text.translate(_FULLWIDTH_ALNUM_TRANS)


# Common Simplified Chinese phrases/characters that LLMs occasionally leak into Japanese clinical text.
# All single-character keys are strictly non-CP932 (never valid standard Japanese Joyo/JIS kanji).
_SIMPLIFIED_CN_PHRASES: tuple[tuple[str, str], ...] = (
    ("恢复", "回復"),
    ("关节", "関節"),
    ("训练", "訓練"),
    ("评估", "評価"),
    ("检查", "検査"),
    ("康复", "リハビリ"),
    ("运动", "運動"),
    ("动作", "動作"),
    ("活动", "活動"),
    ("肌力", "筋力"),
    ("韧带", "靭帯"),
    ("软骨", "軟骨"),
    ("椎间盘", "椎間板"),
    ("髋关节", "股関節"),
    ("踝关节", "足関節"),
    ("并发症", "合併症"),
    ("营养", "栄養"),
    ("异化", "異化"),
    ("负荷", "負荷"),
    ("强度", "強度"),
    ("稳定", "安定"),
    ("姿势", "姿勢"),
    ("临床", "臨床"),
    ("治疗", "治療"),
    ("标准", "基準"),
    ("范围", "範囲"),
    ("影响", "影響"),
    ("预防", "予防"),
    ("持续", "継続"),
    ("继续", "継続"),
    ("明显", "明確"),
    ("观察", "観察"),
    ("确认", "確認"),
    ("选择", "選択"),
    ("改变", "変化"),
    ("实际", "実際"),
    ("过程", "過程"),
    ("结构", "構造"),
    ("组织", "組織"),
    ("机能", "機能"),
    ("状态", "状態"),
    ("单独", "単独"),
    ("对应", "対応"),
    ("异常", "異常"),
    ("轻度", "軽度"),
    ("缓慢", "緩徐"),
    ("减少", "減少"),
    ("增加", "増加"),
    ("综合", "総合"),
    ("补充", "補足"),
    ("问题", "問題"),
    ("简单", "簡単"),
    ("复杂", "複雑"),
    ("详细", "詳細"),
    ("报告", "報告"),
    ("专业", "専門"),
    ("频率", "頻度"),
    ("数值", "数値"),
    ("统计", "統計"),
    ("关键", "重要"),
)

_SIMPLIFIED_CN_CHAR_MAP: dict[str, str] = {
    "动": "動", "发": "発", "进": "進", "评": "評", "关": "関", "节": "節",
    "复": "復", "训": "訓", "练": "練", "强": "強", "检": "検", "查": "査",
    "压": "圧", "张": "張", "觉": "覚", "软": "軟", "韧": "靭", "带": "帯",
    "疗": "療", "诊": "診", "伤": "傷", "损": "損", "肿": "腫", "胀": "脹",
    "缩": "縮", "转": "転", "轴": "軸", "稳": "穏", "质": "質", "标": "標",
    "确": "確", "认": "認", "证": "証", "验": "験", "测": "測", "试": "試",
    "图": "図", "释": "釈", "说": "説", "话": "話", "语": "語", "记": "記",
    "录": "録", "选": "選", "择": "択", "变": "変", "现": "現", "实": "実",
    "际": "際", "临": "臨", "护": "護", "药": "薬", "术": "術", "间": "間",
    "时": "時", "阶": "階", "过": "過", "结": "結", "构": "構", "组": "組",
    "织": "織", "运": "運", "负": "負", "态": "態", "势": "勢", "侧": "側",
    "单": "単", "对": "対", "应": "応", "导": "導", "异": "異", "显": "顕",
    "轻": "軽", "缓": "緩", "剧": "劇", "观": "観", "视": "視", "响": "響",
    "风": "風", "险": "険", "预": "予", "减": "減", "长": "長", "宽": "寛",
    "闭": "閉", "开": "開", "启": "啓", "续": "続", "继": "継", "维": "維",
    "错": "錯", "误": "誤", "别": "別", "类": "類", "样": "様", "种": "種",
    "项": "項", "线": "線", "围": "囲", "约": "約", "锁": "鎖", "链": "鎖",
    "连": "連", "离": "離", "卧": "臥", "颈": "頸", "髋": "股", "头": "頭",
    "脑": "脳", "盘": "板", "经": "経", "脏": "臓", "肾": "腎", "营": "営",
    "养": "養", "摄": "摂", "饮": "飲", "总": "総", "综": "総", "齐": "斉",
    "补": "補", "给": "給", "帮": "助", "让": "譲", "为": "為", "仅": "僅",
    "该": "該", "还": "還", "问": "問", "题": "題", "难": "難", "简": "簡",
    "杂": "雑", "详": "詳", "细": "細", "报": "報", "专": "専", "业": "業",
    "页": "頁", "频": "頻", "值": "値", "计": "計", "统": "統", "键": "鍵",
    "铁": "鉄", "劳": "労", "产": "産", "处": "処", "击": "撃", "办": "弁",
    "务": "務", "协": "協", "卫": "衛", "历": "歴", "员": "員", "严": "厳",
    "圆": "円", "块": "塊", "坚": "堅", "备": "備", "层": "層", "岁": "歳",
    "师": "師", "庆": "慶", "库": "庫", "废": "廃", "弹": "弾", "归": "帰",
    "彻": "徹", "忆": "憶", "忧": "憂", "恶": "悪", "悬": "懸", "惊": "驚",
    "惯": "慣", "战": "戦", "户": "戸", "执": "執", "扩": "拡", "扫": "掃",
    "扬": "揚", "扰": "擾", "拥": "擁", "挥": "揮", "换": "換", "摇": "揺",
    "敌": "敵", "极": "極", "权": "権", "步": "歩", "毕": "畢", "汉": "漢",
    "汤": "湯", "沟": "溝", "泽": "沢", "洁": "潔", "浊": "濁", "济": "済",
    "浓": "濃", "涂": "塗", "涉": "渉", "润": "潤", "涩": "渋", "满": "満",
    "滤": "濾", "灭": "滅", "灵": "霊", "灾": "災", "热": "熱", "烧": "焼",
    "爱": "愛", "牵": "牽", "环": "環", "畅": "暢", "痉": "痙", "瘫": "癱",
    "监": "監", "矫": "矯", "码": "碼", "矿": "鉱", "积": "積", "竞": "競",
    "笔": "筆", "筛": "篩", "紧": "緊", "红": "紅", "纤": "繊", "级": "級",
    "纪": "紀", "纯": "純", "纲": "綱", "纳": "納", "纵": "縦", "纷": "紛",
    "纸": "紙", "纹": "紋", "纺": "紡", "终": "終", "绕": "繞", "绘": "絵",
    "绝": "絶", "绩": "績", "绪": "緒", "绿": "緑", "缝": "縫", "缠": "纏",
    "罗": "羅", "罚": "罰", "义": "義", "习": "習", "联": "連", "聪": "聡",
    "肃": "粛", "肠": "腸", "肤": "膚", "胁": "脅", "胜": "勝", "胫": "脛",
    "胶": "膠", "脸": "顔", "腾": "騰", "举": "挙", "舰": "艦", "艰": "艱",
    "茧": "繭", "荣": "栄", "获": "獲", "蓝": "藍", "艺": "芸", "虑": "慮",
    "蚀": "蝕", "见": "見", "规": "規", "览": "覧", "订": "訂", "讨": "討",
    "议": "議", "讯": "訊", "讲": "講", "许": "許", "论": "論", "设": "設",
    "访": "訪", "识": "識", "诉": "訴", "词": "詞", "译": "訳", "诗": "詩",
    "诚": "誠", "诞": "誕", "询": "詢", "诱": "誘", "请": "請", "诸": "諸",
    "诺": "諾", "读": "読", "课": "課", "谁": "誰", "调": "調", "谈": "談",
    "谋": "謀", "谐": "諧", "谓": "謂", "谢": "謝", "谨": "謹", "贝": "貝",
    "责": "責", "败": "敗", "账": "帳", "货": "貨", "贫": "貧", "购": "購",
    "贯": "貫", "贴": "貼", "贵": "貴", "贷": "貸", "贸": "貿", "费": "費",
    "贺": "賀", "资": "資", "赏": "賞", "赖": "頼", "赛": "賽", "赞": "賛",
    "赠": "贈", "趋": "趨", "跃": "躍", "车": "車", "轨": "軌", "轮": "輪",
    "轰": "轟", "载": "載", "较": "較", "辅": "輔", "辆": "両", "辈": "輩",
    "辉": "輝", "辑": "輯", "输": "輸", "辖": "轄", "边": "辺", "达": "達",
    "迁": "遷", "远": "遠", "违": "違", "迟": "遅", "适": "適", "递": "逓",
    "逻": "邏", "遗": "遺", "邻": "隣", "鉴": "鑑", "针": "針", "钝": "鈍",
    "钢": "鋼", "钩": "鉤", "钱": "銭", "钳": "鉗", "钻": "鑽", "铃": "鈴",
    "铅": "鉛", "铜": "銅", "铭": "銘", "银": "銀", "铺": "舗", "销": "銷",
    "锅": "鍋", "锋": "鋒", "锡": "錫", "锦": "錦", "锤": "錘", "锻": "鍛",
    "镇": "鎮", "镜": "鏡", "门": "門", "闪": "閃", "闲": "閑", "闷": "悶",
    "闸": "閘", "闹": "鬧", "闻": "聞", "阀": "弁", "阁": "閣", "阅": "閲",
    "队": "隊", "阳": "陽", "阴": "陰", "阵": "陣", "陆": "陸", "陈": "陳",
    "隐": "隠", "雾": "霧", "顶": "頂", "顺": "順", "须": "須", "顽": "頑",
    "顾": "顧", "顿": "頓", "颁": "頒", "颂": "頌", "领": "領", "颇": "頗",
    "颗": "顆", "颜": "顔", "额": "額", "颠": "顛", "颤": "振", "飞": "飛",
    "饥": "飢", "饭": "飯", "饰": "飾", "饱": "飽", "饲": "飼", "饼": "餅",
    "饿": "餓", "馆": "館", "马": "馬", "驱": "駆", "驳": "駁", "驻": "駐",
    "驾": "駕", "骑": "騎", "骗": "騙", "骚": "騒", "骤": "驟", "鱼": "魚",
    "鲁": "魯", "鲜": "鮮", "鸟": "鳥", "鸣": "鳴", "鸭": "鴨", "齿": "歯",
    "龄": "齢", "龙": "竜", "龟": "亀",
}
_SIMPLIFIED_CN_TRANS = str.maketrans(_SIMPLIFIED_CN_CHAR_MAP)


def sanitize_simplified_chinese(text: str) -> str:
    """Replace leaked Simplified Chinese phrases/characters and strip U+FFFD mojibake."""
    if not text:
        return ""
    s = text.replace("\ufffd", "")
    for src, dst in _SIMPLIFIED_CN_PHRASES:
        if src in s:
            s = s.replace(src, dst)
    return s.translate(_SIMPLIFIED_CN_TRANS)


def find_simplified_chinese(text: str) -> list[str]:
    """Return any remaining Simplified Chinese or U+FFFD mojibake characters found in text."""
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for ch in text:
        if (ch == "\ufffd" or ch in _SIMPLIFIED_CN_CHAR_MAP) and ch not in seen:
            seen.add(ch)
            found.append(ch)
    return found


_POLITE_ENDING_RE = re.compile(r"(?:です|ます|ません|でした|ました|ましょう)[。！？!?]?$")
_PLAIN_PROSE_ENDING_RE = re.compile(
    r"(?:である|であった|のだ|からだ|べきだ|ではない|しない|できない|なくなる|防ぐ|なくす|変わる|起こる|招く|減る|増える|詰まる|落ちる)[。！？!?]?$"
)
_STIFF_TRANSLATION_PHRASES: tuple[str, ...] = (
    "判断に迷いをなくす",
    "判断の迷いをなくす",
    "必ず統合評価して",
    "に資する",
    "を惹起",
    "を担保する",
    "を企図",
    "を享受する",
)


def has_mixed_tone(text: str) -> bool:
    """
    Detect unnatural mixing of polite ('です・ます') and plain prose ('だ・である・〜する。')
    within the same post (ignoring bullets, headers, URLs, and short CTA lines).
    """
    has_polite = False
    has_plain = False
    for raw_ln in (text or "").splitlines():
        ln = raw_ln.strip()
        if not ln or URL_RE.search(ln):
            continue
        if ln.startswith(("・", "-", "●", "①", "②", "③", "④", "☑", "⚠", "NG:", "NG：", "OK:", "OK：", "×", "◎", "💡", "▼")):
            continue
        if ln.startswith("【") and ln.endswith("】"):
            continue
        # Strip leading 【...】 prefix on morning line 1 when checking sentence ending
        check_ln = re.sub(r"^【[^】]+】\s*", "", ln).strip()
        if not check_ln or "👇" in check_ln:
            continue
        if _POLITE_ENDING_RE.search(check_ln):
            has_polite = True
        elif _PLAIN_PROSE_ENDING_RE.search(check_ln):
            has_plain = True
    return has_polite and has_plain


def find_stiff_phrases(text: str) -> list[str]:
    """Return stiff/translation-ese phrases that read unnaturally to clinical PTs."""
    if not text:
        return []
    return [p for p in _STIFF_TRANSLATION_PHRASES if p in text]


def clean_matrix_header(header: str, *, is_ng: bool) -> str:
    """
    Strip redundant 'NG'/'OK'/'×'/'◎' markers from layout_matrix panel headers
    so the UI renders cleanly as '× NG：期間依存' / '◎ OK：多面的評価' without duplication.
    """
    h = sanitize_simplified_chinese(normalize_halfwidth_alnum((header or "").strip()))
    if not h:
        return "従来対応" if is_ng else "推奨対応"
    # Strip leading symbols / NG / OK / colons
    h = re.sub(r"^[×✕✖◎○◯\s]+", "", h)
    h = re.sub(r"^(?:NG|OK)\s*[:：・\-\s]*", "", h, flags=re.IGNORECASE)
    # Strip trailing 'のNG', 'なOK', 'NG対応', 'OK対応', 'NG', 'OK', symbols
    h = re.sub(r"(?:の|な)?(?:NG|OK)(?:対応|パターン|例|評価)?\s*[×✕✖◎○◯]*$", "", h, flags=re.IGNORECASE)
    h = re.sub(r"[\s:：・×✕✖◎○◯]+$", "", h)
    h = h.strip()
    if not h or h.upper() in ("NG", "OK", "対応"):
        return "従来対応" if is_ng else "推奨対応"
    return h


def x_weighted_length(text: str) -> int:
    """Compute X character weight (ASCII = 1, non-ASCII / CJK = 2; X free plan limit = 280, safe ceiling = 260)."""
    return sum(1 if ord(ch) <= 0x7F else 2 for ch in (text or ""))


def normalize_post_punctuation(text: str, *, slot: str = "") -> str:
    """
    Normalize punctuation and half-width alphanumerics across all 3 daily X post slots:
    - Sanitizes leaked Simplified Chinese characters / mojibake to standard Japanese kanji.
    - Converts full-width ASCII alphanumerics (TKA, LSS, 90°, NG/OK) to half-width.
    - Preserves URL lines untouched.
    - Bullet lines (starting with ・, -, ●, ①..③, ☑, ⚠) have no trailing '。'.
    - Morning line 1 ('【正式名称：略語】...') keeps trailing '。'.
    - Closing lines containing '👇' strip awkward punctuation right around '👇'.
    """
    if not text:
        return ""
    text = sanitize_simplified_chinese(normalize_halfwidth_alnum(text))
    out_lines: list[str] = []
    intro_seen = False
    for raw_ln in text.splitlines():
        ln = raw_ln.rstrip()
        stripped = ln.strip()
        if not stripped:
            out_lines.append("")
            continue
        if URL_RE.search(stripped):
            out_lines.append(ln)
            intro_seen = True
            continue
        if stripped.startswith("【") and stripped.endswith("】"):
            out_lines.append(ln)
            continue
        if stripped.startswith(("・", "-", "●", "①", "②", "③", "④", "☑", "⚠")):
            ln = re.sub(r"[。．]+$", "", ln)
            intro_seen = True
        elif stripped.startswith(("NG:", "NG：", "OK:", "OK：", "×", "◎")):
            ln = re.sub(r"[。．]+$", "", ln)
            intro_seen = True
        elif stripped.startswith("💡"):
            ln = re.sub(r"[。．]+$", "", ln)
            intro_seen = True
        elif "👇" in stripped:
            ln = re.sub(r"[。．]+(?=👇)", "", ln)
            ln = re.sub(r"(?<=👇)[。．]+$", "", ln)
            intro_seen = True
        elif not intro_seen:
            if not stripped.endswith(("。", "？", "！", "?", "!", "▼", "👇", "】")):
                ln = ln + "。"
            intro_seen = True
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
    Ensure any closing image lead-in CTA matches the actual rendered layout_id
    and that trailing punctuation ('。') is unified.
    In the hybrid format, standalone morning/noon posts ending with a '💡' insight line
    stay self-contained without forcing a boilerplate CTA line.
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
    is_insight_close = last_line.startswith("💡")

    if is_cta_line:
        if has_layout_cta_mismatch(s, layout_id):
            lines[last_idx] = chosen_cta
            cand = normalize_post_punctuation("\n".join(lines))
            if x_weighted_length(cand) <= max_weighted_len:
                return cand
    elif is_night:
        cand = normalize_post_punctuation(f"{s}\n\n{chosen_cta}")
        if x_weighted_length(cand) <= max_weighted_len:
            return cand
    elif not is_insight_close:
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
    max_weighted_len: int = MAX_X_POST_WEIGHTED_LEN,
    layout_id: str = "",
    is_night: bool = False,
    is_clinical_standalone: bool = False,
    seed_key: str = "",
    slot: str = "",
) -> str:
    """
    Enforce the X free-plan character ceiling with safety margin
    (default 260 = 130 full-width chars <= 280 X free-plan limit; target 115-130 JP chars / 230-260w).
    For Night posts, URLs are strictly stripped from the body (separated into the email's reply-URL section).
    """
    current = normalize_post_punctuation((post_text or "").strip(), slot=slot)
    if is_night:
        clean_lines = [URL_RE.sub("", ln).strip() for ln in current.splitlines()]
        current = normalize_post_punctuation("\n".join(clean_lines), slot=slot)
    if x_weighted_length(current) <= max_weighted_len:
        return current

    effective_slot = slot or ("evening" if is_night else "next_noon")

    slot_structure_hint = {
        "next_morning": "朝枠（図解付き・リンクなし）：1行目20〜30字の現場場面/誤解→2〜3行ごとに空行→115〜130字の自然な臨床メモ",
        "next_noon": "昼枠（テキストのみ・リンクなし）：1行目20〜30字の現場の違和感→2〜3行ごとに空行→115〜130字の短文投稿",
        "evening": "夜枠（note誘導・URL分離）：1行目20〜30字の現場の迷い→2〜3行ごとに空行→115〜130字→結びは『整理したやつリプ欄に置いときます』等（URL禁止）",
    }.get(effective_slot, "")

    standalone_rule = (
        "- 『note』『ノート』『記事』『URL』『リンク』『リプ欄』は絶対に使用しないこと。\n"
        if is_clinical_standalone
        else "- 本文中にURL（https://note.com/ 等）は絶対に含めないこと。押し売り文言（今すぐチェック・必見・続きはこちら等）は禁止。\n"
    )
    sys_prompt = (
        "あなたは臨床現場の理学療法士として、X投稿を自然な日本語に引き締める編集者です。"
        f"与えられたX投稿文の要点と構成（{slot_structure_hint}）を保ったまま、"
        f"**115〜130文字（X換算 230〜{max_weighted_len}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内・2〜3行ごとに空行）**に収めてリライトしてください。\n"
        "【厳守ルール】\n"
        "- 要点は削らず、冗長な接続詞（「そして」「また」「したがって」「さらに」等）や重複表現・回りくどい言い回しを削って引き締めること。\n"
        "- 冒頭の『【〇〇：△△】』『【〇〇】』、中段の『NG：〜 / OK：〜』、末尾の『次の〇〇のカンペに👇』のような機械的テンプレ表現は絶対禁止。\n"
        "- 必ず日本の常用漢字を使用し、中国語の簡体字（例：动→動 等）を混入させないこと。\n"
        "- 1つの投稿内で「です・ます調」と「だ・である調」を不自然に混在させず、現場の本音・経験則トーンに統一すること。\n"
        "- 英数字・記号（TKA, LSS, 90° 等）は半角で統一すること。\n"
        f"{standalone_rule}"
        "- 「若手」「新人」「初心者」「新卒」「中堅」「ベテラン」「10年目」「〇年目」などの経験年数ラベルや助詞「や」の連続は絶対に使わないこと。\n"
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
        if is_night:
            clean_lines = [URL_RE.sub("", ln).strip() for ln in rewritten.splitlines()]
            rewritten = "\n".join(clean_lines)
        rewritten = normalize_post_punctuation(rewritten, slot=effective_slot)
        if x_weighted_length(rewritten) <= max_weighted_len:
            print(
                f"[x_post][rewrite] Auto-rewrote post from {x_weighted_length(current)} "
                f"-> {x_weighted_length(rewritten)}/{max_weighted_len} weighted chars."
            )
            return rewritten
        candidate = rewritten

    # Offline / API-unavailable safety net: condense parentheticals or trim excess lines/sentences while keeping paragraph structure
    lines = [ln.strip() for ln in candidate.splitlines() if ln.strip()]
    if len(lines) >= 2:
        cta = lines[-1]
        body_lines = [re.sub(r"（[^）]{2,}）|\([^)]{2,}\)", "", ln).strip() for ln in lines[:-1]]
        body_lines = [ln for ln in body_lines if ln]
        if body_lines:
            rebuilt = normalize_post_punctuation(
                body_lines[0] + ("\n\n" + "\n".join(body_lines[1:]) if len(body_lines) > 1 else "") + "\n\n" + cta,
                slot=effective_slot,
            )
            if x_weighted_length(rebuilt) <= max_weighted_len:
                print(
                    f"[x_post][rewrite] Offline-condensed post from {x_weighted_length(current)} "
                    f"-> {x_weighted_length(rebuilt)}/{max_weighted_len} weighted chars."
                )
                return rebuilt
            while len(body_lines) > 1:
                body_lines.pop()
                rebuilt = normalize_post_punctuation(
                    body_lines[0] + ("\n\n" + "\n".join(body_lines[1:]) if len(body_lines) > 1 else "") + "\n\n" + cta,
                    slot=effective_slot,
                )
                if x_weighted_length(rebuilt) <= max_weighted_len:
                    print(
                        f"[x_post][rewrite] Offline-trimmed lines from {x_weighted_length(current)} "
                        f"-> {x_weighted_length(rebuilt)}/{max_weighted_len} weighted chars."
                    )
                    return rebuilt
            candidate = rebuilt

    # Sentence-level safety trim if still over max_weighted_len
    if x_weighted_length(candidate) > max_weighted_len:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", candidate) if p.strip()]
        sentences: list[tuple[int, str]] = []
        for p_idx, para in enumerate(paragraphs):
            parts = [s.strip() for s in re.split(r"(?<=[。！？])", para) if s.strip()]
            for part in parts:
                sentences.append((p_idx, part))
        while len(sentences) > 1:
            # Drop the second-to-last sentence first to preserve opening hook and closing sentence
            drop_idx = len(sentences) - 2 if len(sentences) >= 3 else len(sentences) - 1
            sentences.pop(drop_idx)
            grouped: dict[int, list[str]] = {}
            for p_idx, part in sentences:
                grouped.setdefault(p_idx, []).append(part)
            rebuilt_sent = normalize_post_punctuation(
                "\n\n".join("".join(grouped[k]) for k in sorted(grouped)),
                slot=effective_slot,
            )
            if x_weighted_length(rebuilt_sent) <= max_weighted_len:
                print(
                    f"[x_post][rewrite] Offline-trimmed sentences from {x_weighted_length(current)} "
                    f"-> {x_weighted_length(rebuilt_sent)}/{max_weighted_len} weighted chars."
                )
                return rebuilt_sent
            candidate = rebuilt_sent

    final_w = x_weighted_length(candidate)
    if final_w > X_FREE_PLAN_MAX_WEIGHTED_LEN:
        print(
            f"[x_post][WARNING] Post still exceeds X free-plan limit after rewrite "
            f"({final_w}/{X_FREE_PLAN_MAX_WEIGHTED_LEN} weighted chars; target <= {max_weighted_len})."
        )
    elif final_w > max_weighted_len:
        print(
            f"[x_post][WARNING] Post exceeds safe target after rewrite "
            f"({final_w}/{X_FREE_PLAN_MAX_WEIGHTED_LEN} weighted chars; target <= {max_weighted_len})."
        )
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
    "layout_cards",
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
    if layout_id == "layout_cards":
        if any(k in t for k in ("メカニズム", "病態", "機序", "連鎖", "筋活動", "組織", "神経")):
            return "cards_mechanism"
        return "cards_evidence"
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
    require_lower_section: bool = False,
    slot: str = "",
) -> list[str]:
    """
    Strict validator for LLM-generated 3-tier subtraction-design card JSON.
    Any error triggers automatic regeneration with explicit feedback.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["JSONオブジェクトではありません"]

    layout_id = str(data.get("layout_id") or "").strip()
    visual_motif = str(data.get("visual_motif") or "").strip().lower()
    badge_val = str(data.get("badge") or "").strip()
    top_right_badge = str(data.get("top_right_badge") or "").strip()
    title = str(data.get("conclusion_title") or "").strip()
    title_highlight = str(data.get("title_highlight") or "").strip()
    takeaway = str(data.get("takeaway") or "").strip()
    matrix_mode = str(data.get("matrix_mode") or "").strip().lower()
    left_header = str(data.get("left_header") or "").strip()
    right_header = str(data.get("right_header") or "").strip()
    section_header = str(data.get("section_header") or "").strip()
    big_number = str(data.get("big_number") or "").strip()
    big_number_label = str(data.get("big_number_label") or "").strip()
    hero_metric_type = str(data.get("hero_metric_type") or "").strip().lower()
    elements = data.get("elements")
    clinical_points = data.get("clinical_points")
    right_column_mode = str(data.get("right_column_mode") or "").strip().lower()
    right_column_title = str(data.get("right_column_title") or "").strip()
    right_column_points = data.get("right_column_points")

    allowed_for_slot = SLOT_ALLOWED_LAYOUTS.get(slot) if slot else None
    if layout_id not in VALID_LAYOUT_IDS:
        errors.append(f"layout_idが未指定または不正です（有効値: {', '.join(VALID_LAYOUT_IDS)}）: {layout_id}")
    elif allowed_for_slot and layout_id not in allowed_for_slot:
        errors.append(
            f"時間帯({slot})に対してlayout_id（{layout_id}）が不整合です。"
            f"許可レイアウト（{', '.join(allowed_for_slot)}）から選択してください"
        )
    elif avoid_layouts and layout_id in set(avoid_layouts):
        pool = list(allowed_for_slot) if allowed_for_slot else list(VALID_LAYOUT_IDS)
        allowed = [lid for lid in pool if lid not in set(avoid_layouts)]
        if allowed:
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

    if slot in ("next_morning", "evening") and not badge_val:
        errors.append("朝・夜のバッジ(badge)には疾患名・評価名を必ず記載してください")
    elif badge_val and _visual_len(badge_val) > MAX_BADGE_CHARS + 1.0:
        errors.append(f"badgeが長すぎます（全角{MAX_BADGE_CHARS}文字以内にしてください: {badge_val}）")

    if top_right_badge:
        if _visual_len(top_right_badge) > MAX_TOP_RIGHT_BADGE_CHARS + 0.5 or _has_incomplete_ending(top_right_badge):
            errors.append(
                f"top_right_badge不正（全角{MAX_TOP_RIGHT_BADGE_CHARS}文字以内・途中切れ禁止）: {top_right_badge}"
            )
    elif require_lower_section:
        errors.append(f"top_right_badge（全角{MAX_TOP_RIGHT_BADGE_CHARS}文字以内の右上バッジ）が未指定です")

    if not title:
        errors.append("conclusion_titleが空です")
    elif _visual_len(title) > MAX_TITLE_CHARS + 1.5:
        errors.append(f"conclusion_titleが長すぎます（1行・全角{MAX_TITLE_CHARS}文字以内にしてください: {title}）")
    elif _visual_len(title) < 5:
        errors.append(f"conclusion_titleが短すぎます: {title}")
    elif _has_incomplete_ending(title):
        errors.append(f"conclusion_titleが途中切れです: {title}")

    if title_highlight and title and title_highlight not in title:
        errors.append(f"title_highlight（{title_highlight}）はconclusion_titleの部分文字列にしてください")

    is_matrix = layout_id == "layout_matrix"
    is_noon_shift = layout_id == "layout_grid" and (slot == "next_noon" or (isinstance(elements, list) and len(elements) == 2))
    if not isinstance(elements, list):
        errors.append("elementsは配列である必要があります")
    elif is_matrix and len(elements) != MATRIX_ELEMENTS:
        errors.append(
            f"layout_matrixのelementsは左右2項目ずつ計{MATRIX_ELEMENTS}要素である必要があります（現在{len(elements)}要素）"
        )
    elif is_noon_shift and len(elements) != 2:
        errors.append(
            f"昼・型D(layout_grid「誤解→修正」)のelementsは左(×)と右(◎)のちょうど2要素にしてください（現在{len(elements)}要素）"
        )
    elif not is_matrix and not is_noon_shift and len(elements) != MAX_ELEMENTS:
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
            eff_matrix_mode = matrix_mode if matrix_mode in ("compare", "ng_ok") else (
                "ng_ok" if (neg_count > 0 or pos_count > 0) else "compare"
            )
            if eff_matrix_mode == "ng_ok":
                if re.search(r"(?:NG|×|✕|✖)", left_header, re.IGNORECASE):
                    errors.append(
                        f"layout_matrixのleft_header（'{left_header}'）に'NG'や'×'を含めないでください（コード側で『× NG：』を自動付与します）"
                    )
                if re.search(r"(?:OK|◎|○|◯)", right_header, re.IGNORECASE):
                    errors.append(
                        f"layout_matrixのright_header（'{right_header}'）に'OK'や'◎'を含めないでください（コード側で『◎ OK：』を自動付与します）"
                    )
                if neg_count != 2 or pos_count != 2:
                    errors.append(
                        f"layout_matrix（ng_ok）では左(×)ちょうど2項目・右(◎)ちょうど2項目に厳密に揃えてください（現在×={neg_count}, ◎={pos_count}）"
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

            # Enforce symmetric row-header order across left (0, 1) and right (2, 3)
            if all(isinstance(e, dict) for e in elements):
                l0 = str(elements[0].get("label") or "").strip()
                l1 = str(elements[1].get("label") or "").strip()
                r0 = str(elements[2].get("label") or "").strip()
                r1 = str(elements[3].get("label") or "").strip()
                if require_lower_section and (not l0 or not l1 or not r0 or not r1):
                    errors.append(
                        "layout_matrixでは左右の対称比較見出し（elements[0].label==elements[2].label, elements[1].label==elements[3].label）を必ず設定してください"
                    )
                elif (l0 or r0) and l0 != r0:
                    errors.append(
                        f"layout_matrixの1行目見出しが左右で不一致です（左='{l0}' vs 右='{r0}'）。左右完全に同じ見出し順に揃えてください"
                    )
                elif (l1 or r1) and l1 != r1:
                    errors.append(
                        f"layout_matrixの2行目見出しが左右で不一致です（左='{l1}' vs 右='{r1}'）。左右完全に同じ見出し順に揃えてください"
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
        focus_limit = 10.5 if slot == "next_noon" else (MAX_FOCUS_CHARS + 0.5)
        focuses: list[str] = []
        interps: list[str] = []
        for i, el in enumerate(elements, start=1):
            if not isinstance(el, dict):
                errors.append(f"elements[{i}]がオブジェクトではありません")
                continue
            focus = str(el.get("focus") or "").strip()
            interp = str(el.get("interpretation") or "").strip()
            label = str(el.get("label") or "").strip()
            if label and (_visual_len(label) > MAX_LABEL_CHARS + 0.2 or _has_incomplete_ending(label)):
                errors.append(f"elements[{i}].label不正（全角{MAX_LABEL_CHARS}字以内・省略防止・途中切れ禁止）: {label}")
            if not focus:
                errors.append(f"elements[{i}].focusが空です")
            elif _visual_len(focus) > focus_limit or _has_incomplete_ending(focus):
                lim_disp = "8〜10" if slot == "next_noon" else f"8〜{MAX_FOCUS_CHARS}"
                errors.append(f"elements[{i}].focus不正（{lim_disp}文字以内・名詞/数値/記号・途中切れ禁止）: {focus}")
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

    # Lower 2-column box is abolished to maximize readability & vertical whitespace.
    lower_texts: list[str] = []

    joined = " ".join(
        [badge_val, top_right_badge, title, takeaway, left_header, right_header, section_header, big_number_label, right_column_title]
        + [
            f"{e.get('label', '')} {e.get('focus', '')} {e.get('interpretation', '')}"
            for e in (elements or [])
            if isinstance(e, dict)
        ]
        + lower_texts
    )
    if _has_repeated_ya_particle(joined):
        errors.append("助詞「や」の連続（例：AやBやC）を検出しました。中黒「・」または読点「、」に書き換えてください")
    cn_hits = find_simplified_chinese(joined)
    if cn_hits:
        errors.append(f"簡体字または文字化けを検出しました（日本の常用漢字を使用してください）: {''.join(cn_hits)}")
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
    slot: str = "",
) -> dict[str, Any] | None:
    extra_rules = ""
    if mode == "noon_pearl":
        extra_rules += (
            "\n※これはURLなしの単体完結ポスト画像です。"
            "『note』『ノート』『記事』『URL』『リンク』の語句は絶対に使用しないでください。\n"
        )
    if slot == "next_morning":
        extra_rules += (
            "\n【時間帯指定：朝枠（スマホ即読・情報引き算カード）】\n"
            "- 明確な数字（50%、5回、80°、13.5秒等）があるテーマは layout_hero（特大数字主役）、対比なら layout_matrix、手順なら layout_flow を選択すること。\n"
            "- バッジ(badge)には疾患名・評価名を必ず記載すること。\n"
            "- 下段の補足ボックス（clinical_points / right_column_points）は廃止済みのため出力しないこと。\n"
        )
    elif slot == "evening":
        extra_rules += (
            "\n【時間帯指定：夜枠（note誘導・スマホ即読カード）】\n"
            "- 明確な数字が主役なら layout_hero、3要点まとめなら layout_cards、手順なら layout_flow を選択すること。\n"
            "- バッジ(badge)には疾患名・評価名を必ず記載すること。\n"
            "- 下段の補足ボックス（clinical_points / right_column_points）は廃止済みのため出力しないこと。\n"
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
        pool = list(SLOT_ALLOWED_LAYOUTS.get(slot, VALID_LAYOUT_IDS)) if slot else list(VALID_LAYOUT_IDS)
        clean_avoid = [lid for lid in avoid_layouts if lid in pool]
        allowed = [lid for lid in pool if lid not in set(clean_avoid)]
        if clean_avoid and allowed:
            extra_rules += (
                f"\n【レイアウト連続回避（厳守）】\n"
                f"- 直近の配信で使用済みのレイアウト（{', '.join(clean_avoid)}）は今回は使用しないでください。\n"
                f"- 候補（{', '.join(allowed)}）の中から、このテーマの内容に最も直感的に合う `layout_id` と `visual_motif` を選んでください。\n"
            )

    post_section = f"\n【参考：生成済みのX投稿文（切り貼り禁止・テーマ整合のみ確認）】\n{linked_post}\n" if linked_post else ""
    base_user_prompt = (
        "以下の臨床記事・知見データから、スマホのXタイムラインで拡大せず一瞬で読める図解カード専用JSONを作成してください。\n"
        f"※文字数上限（全角換算・厳守）：conclusion_titleは1行・{MAX_TITLE_CHARS}字以内、labelは{MAX_LABEL_CHARS}字以内、"
        f"focusは10〜{MAX_FOCUS_CHARS}字以内、interpretationは10〜{MAX_INTERP_CHARS}字以内。\n"
        "※下段補足ボックスは廃止のため clinical_points / right_column_points は出力しないでください。\n"
        "※単語や文節の途中切れ・単語割れ・プレースホルダー・空文字・重複を一切含めないこと。\n"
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
            require_lower_section=False,
            slot=slot,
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
    raw = sanitize_simplified_chinese(text or "")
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
        return "大きく動かす", "小振幅・分離"
    return "従来の捉え方", "臨床の正解軸"


def _elements_from_validated_dict(
    data: dict[str, Any],
    relation_type: str,
    layout_id: str = "layout_flow",
) -> list[XCardElement]:
    is_matrix = layout_id == "layout_matrix"
    raw_elems = data.get("elements") or []
    is_noon_shift = layout_id == "layout_grid" and len(raw_elems) == 2
    target_count = MATRIX_ELEMENTS if is_matrix else (2 if is_noon_shift else MAX_ELEMENTS)
    matrix_mode = str(data.get("matrix_mode") or "").strip().lower()
    if is_matrix:
        if matrix_mode == "compare":
            default_syms: tuple[str, ...] = ("A", "A", "B", "B")
        else:
            default_syms = ("×", "×", "◎", "◎")
    elif is_noon_shift:
        default_syms = ("×", "◎")
    elif layout_id == "layout_grid":
        default_syms = ("×", "◎", "⚠")
    elif layout_id == "layout_flow":
        default_syms = ("①", "②", "③")
    elif layout_id == "layout_cards":
        default_syms = ("①", "②", "③")
    elif relation_type == "contrast":
        default_syms = ("×", "◎", "◎")
    else:
        default_syms = ("①", "②", "③")

    default_icons = ("chart", "target", "check")
    out: list[XCardElement] = []
    for idx, item in enumerate(raw_elems[:target_count]):
        if not isinstance(item, dict):
            continue
        sym = str(item.get("symbol") or default_syms[idx]).strip()
        if sym not in ("×", "◎", "A", "B", "①", "②", "③", "④", "☑", "⚠"):
            sym = default_syms[idx]
        focus = normalize_halfwidth_alnum(_sanitize_placeholder(str(item.get("focus") or ""), preserve_newlines=True)).strip()
        interp = normalize_halfwidth_alnum(_sanitize_placeholder(str(item.get("interpretation") or ""), preserve_newlines=True)).strip()
        lbl = normalize_halfwidth_alnum(_sanitize_placeholder(str(item.get("label") or ""))).strip()
        icon_key = str(item.get("icon") or "").strip().lower()
        if icon_key not in VALID_CARD_ICONS:
            icon_key = default_icons[idx % len(default_icons)] if layout_id == "layout_cards" else ""
        if focus and interp:
            out.append(XCardElement(focus=focus, interpretation=interp, symbol=sym, label=lbl, icon=icon_key))
    return out


def build_x_card_spec_from_structured(
    data: dict[str, Any],
    *,
    badge: str,
    mode: str = "note_intro",
    slot: str = "",
    footer_right: str = DEFAULT_X_HANDLE,
    layout_id: str | None = None,
    palette_id: str | None = None,
    avoid_layouts: list[str] | None = None,
    extra_meta: dict[str, Any] | None = None,
) -> XCardSpec:
    relation_type = str(data.get("relation_type") or "flow").strip().lower()
    if relation_type not in ("flow", "contrast"):
        relation_type = "flow"

    title = normalize_halfwidth_alnum(_sanitize_placeholder(str(data.get("conclusion_title") or ""))).strip()
    title_highlight = normalize_halfwidth_alnum(str(data.get("title_highlight") or "")).strip()
    if title_highlight and title_highlight not in title:
        title_highlight = ""

    llm_layout = str(data.get("layout_id") or "").strip()
    if layout_id in VALID_LAYOUT_IDS:
        chosen_layout = layout_id
    elif llm_layout in VALID_LAYOUT_IDS:
        chosen_layout = llm_layout
    else:
        avoid_set = set(avoid_layouts or [])
        fallback_order = SLOT_ALLOWED_LAYOUTS.get(slot) or (
            ("layout_matrix", "layout_grid") if relation_type == "contrast" else ("layout_flow", "layout_hero", "layout_cards")
        )
        chosen_layout = next((lid for lid in fallback_order if lid not in avoid_set), fallback_order[0])

    elements = _elements_from_validated_dict(data, relation_type, layout_id=chosen_layout)

    try:
        spotlight_index = int(data.get("spotlight_index") or 0)
    except (TypeError, ValueError):
        spotlight_index = 0
    if not (1 <= spotlight_index <= len(elements)):
        spotlight_index = 0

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

    article_type = str(data.get("article_type") or "").strip().upper()
    if article_type not in ("A", "B", "C", "D"):
        article_type = {
            "layout_flow": "A",
            "layout_matrix": "B",
            "layout_cards": "C",
            "layout_grid": "D",
        }.get(chosen_layout, "")

    top_right_badge = _sanitize_placeholder(str(data.get("top_right_badge") or "")).strip()
    if mode == "noon_pearl" and top_right_badge:
        top_right_badge = _strip_forbidden_noon_words(top_right_badge)
    if _visual_len(top_right_badge) > MAX_TOP_RIGHT_BADGE_CHARS + 0.5:
        top_right_badge = ""

    raw_matrix_mode = str(data.get("matrix_mode") or "").strip().lower()
    if raw_matrix_mode in ("compare", "ng_ok"):
        matrix_mode = raw_matrix_mode
    elif chosen_layout == "layout_matrix":
        has_ng_ok = slot == "next_noon" or any(e.symbol in ("×", "✕", "✖", "◎") for e in elements)
        matrix_mode = "ng_ok" if has_ng_ok else "compare"
    else:
        matrix_mode = "ng_ok"

    raw_clin = data.get("clinical_points") if isinstance(data.get("clinical_points"), list) else []
    clinical_points = [
        normalize_halfwidth_alnum(_sanitize_placeholder(str(pt or ""))).strip().rstrip("。")
        for pt in raw_clin[:2]
        if _sanitize_placeholder(str(pt or "")).strip()
    ]
    if mode == "noon_pearl":
        clinical_points = [_strip_forbidden_noon_words(pt) for pt in clinical_points if _strip_forbidden_noon_words(pt)]

    right_column_mode = str(data.get("right_column_mode") or "").strip().lower()
    if right_column_mode not in ("caution", "evidence"):
        right_column_mode = "evidence" if chosen_layout == "layout_cards" else "caution"

    right_column_title = _sanitize_placeholder(str(data.get("right_column_title") or "")).strip()
    if not right_column_title:
        right_column_title = "中止基準・注意" if right_column_mode == "caution" else "根拠・補足"

    raw_right = data.get("right_column_points") if isinstance(data.get("right_column_points"), list) else []
    right_column_points = [
        normalize_halfwidth_alnum(_sanitize_placeholder(str(pt or ""))).strip().rstrip("。")
        for pt in raw_right[:2]
        if _sanitize_placeholder(str(pt or "")).strip()
    ]
    if mode == "noon_pearl":
        right_column_points = [_strip_forbidden_noon_words(pt) for pt in right_column_points if _strip_forbidden_noon_words(pt)]

    return XCardSpec(
        badge=clean_badge,
        conclusion_title=title,
        title_highlight=title_highlight,
        elements=elements,
        takeaway="",
        relation_type="contrast" if chosen_layout in ("layout_matrix", "layout_grid") else relation_type,
        mode=mode,
        slot=slot,
        spotlight_index=spotlight_index,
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
        article_type=article_type,
        top_right_badge=top_right_badge,
        matrix_mode=matrix_mode,
        clinical_points=clinical_points,
        right_column_mode=right_column_mode,
        right_column_title=right_column_title,
        right_column_points=right_column_points,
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
        errs = validate_x_card_dict(
            structured_card,
            mode="note_intro",
            avoid_layouts=None if forced_layout else avoid_layouts,
            slot="evening",
        )
        if errs:
            raise ValueError(f"structured_card バリデーションエラー: {'; '.join(errs)}")
        return build_x_card_spec_from_structured(
            structured_card,
            badge=badge,
            mode="note_intro",
            slot="evening",
            layout_id=forced_layout or "layout_cards",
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

    # 2. Dedicated LLM structured JSON generation (Night = 3-element summary card: layout_cards)
    if use_llm:
        llm_data = summarize_for_x_card_via_llm(
            combined,
            mode="note_intro",
            avoid_layouts=None,
            forced_layout=forced_layout or "layout_cards",
            linked_post=effective_night_post,
            enforce_night_sync=bool(effective_night_post),
            slot="evening",
        )
        if llm_data:
            return build_x_card_spec_from_structured(
                llm_data,
                badge=badge,
                mode="note_intro",
                slot="evening",
                layout_id=forced_layout or "layout_cards",
                palette_id=palette_id,
                avoid_layouts=None,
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
    slot: str = "next_noon",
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
        errs = validate_x_card_dict(
            structured_card,
            mode="noon_pearl",
            avoid_layouts=None if forced_layout else avoid_layouts,
            slot=slot,
        )
        if errs:
            raise ValueError(f"structured_card バリデーションエラー: {'; '.join(errs)}")
        return build_x_card_spec_from_structured(
            structured_card,
            badge=clean_badge,
            mode="noon_pearl",
            slot=slot,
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
            slot=slot,
        )
        if llm_data:
            return build_x_card_spec_from_structured(
                llm_data,
                badge=clean_badge,
                mode="noon_pearl",
                slot=slot,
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


_JP_PARTICLES_AFTER: frozenset[str] = frozenset("はがをにへでとものや")
_JP_NO_BREAK_BEFORE: frozenset[str] = frozenset(
    "はがをにへでとものやかてただな・、。）)」』】%％°℃秒回週日点"
)
_JP_NO_BREAK_AFTER: frozenset[str] = frozenset("（(「『【[")
_JP_BREAK_AFTER_PUNCT: frozenset[str] = frozenset("、・／/：:）)」』】")
_JP_MULTI_PARTICLES: tuple[str, ...] = (
    "による",
    "から",
    "まで",
    "より",
    "のみ",
    "だけ",
    "など",
    "での",
    "への",
    "とは",
    "以下",
    "以上",
    "未満",
    "以内",
)


def _char_script(ch: str) -> str:
    if not ch:
        return "other"
    if ch.isascii() and (ch.isalnum() or ch in ".+-/"):
        return "ascii"
    cp = ord(ch)
    if 0x3040 <= cp <= 0x309F:
        return "hiragana"
    if 0x30A0 <= cp <= 0x30FF:
        return "katakana"
    if 0x4E00 <= cp <= 0x9FFF:
        return "kanji"
    return "other"


def _wrap_japanese_bunsetsu(text: str, max_chars: float) -> list[str]:
    """
    Break a Japanese card phrase into natural bunsetsu (文節) lines without ever
    isolating a particle (e.g. '歩行補助具は / 原則不使用', never '歩行補助具 / は / 原則不使用').
    """
    txt = (text or "").strip()
    if not txt:
        return []
    if "\n" in txt:
        out: list[str] = []
        for ln in txt.splitlines():
            s = ln.strip()
            if s:
                out.extend(_wrap_japanese_bunsetsu(s, max_chars))
        return out
    if " ／ " in txt:
        parts = [p.strip() for p in txt.split(" ／ ") if p.strip()]
        if len(parts) == 2:
            return [f"{parts[0]} ／", parts[1]]
    if _visual_len(txt) <= max_chars:
        return [txt]

    def _split_once(seg: str, limit: float) -> tuple[str, str] | None:
        n = len(seg)
        if n < 4:
            return None
        total_v = _visual_len(seg)
        target = min(limit, total_v / 2.0 + 0.4)
        best_i: int | None = None
        best_score = -1e9
        for i in range(2, n - 1):
            left = seg[:i]
            right = seg[i:]
            lv = _visual_len(left)
            rv = _visual_len(right)
            if lv < 1.5 or rv < 1.5:
                continue
            ch_prev = seg[i - 1]
            ch_next = seg[i]
            # Never split inside ASCII/numeric runs or before unit/particle/closing punct
            if ch_prev in _JP_NO_BREAK_AFTER or ch_next in _JP_NO_BREAK_BEFORE:
                continue
            if _char_script(ch_prev) == "ascii" and _char_script(ch_next) == "ascii":
                continue
            if any(right.startswith(mp) for mp in _JP_MULTI_PARTICLES):
                continue

            score = -abs(lv - target) * 4.5
            if lv > limit:
                score -= (lv - limit) * 28.0
            if rv > limit + 0.6:
                score -= (rv - limit) * 10.0

            prev_sc = _char_script(ch_prev)
            next_sc = _char_script(ch_next)
            prev2 = seg[i - 2] if i >= 2 else ""

            if ch_prev in _JP_BREAK_AFTER_PUNCT:
                score += 32.0
            elif any(left.endswith(mp) for mp in _JP_MULTI_PARTICLES):
                score += 28.0
            elif ch_prev in _JP_PARTICLES_AFTER and prev2 not in _JP_PARTICLES_AFTER and prev2 not in _JP_NO_BREAK_AFTER:
                # Classic bunsetsu boundary right after particle (e.g. 歩行補助具は | 原則不使用)
                score += 36.0 if next_sc in ("kanji", "katakana", "ascii") else 16.0
            elif prev_sc == "hiragana" and next_sc in ("kanji", "katakana", "ascii"):
                score += 12.0
            elif prev_sc != next_sc and next_sc in ("kanji", "katakana"):
                score += 8.0

            if score > best_score:
                best_score = score
                best_i = i

        if best_i is None:
            return None
        return seg[:best_i].strip(), seg[best_i:].strip()

    first_split = _split_once(txt, max_chars)
    if not first_split:
        return [txt]
    left, right = first_split
    lines = [left]
    if _visual_len(right) > max_chars + 1.0:
        second_split = _split_once(right, max_chars)
        if second_split:
            lines.extend(second_split)
        else:
            lines.append(right)
    else:
        lines.append(right)
    return lines


def _format_card_text_html(s: str, *, max_chars: float = 0.0) -> str:
    """
    Escape card text while honoring explicit breaks ('\\n' or ' ／ ') and,
    when `max_chars > 0`, applying natural Japanese bunsetsu wrapping so
    particles like 'は' never appear isolated on their own line.
    """
    txt = (s or "").strip()
    if max_chars > 0:
        lines = _wrap_japanese_bunsetsu(txt, max_chars)
        if len(lines) >= 2:
            return "<br>".join(_esc(ln) for ln in lines)
        return _esc(lines[0]) if lines else ""
    if "\n" in txt:
        lines = [_esc(ln.strip()) for ln in txt.splitlines() if ln.strip()]
        return "<br>".join(lines)
    if " ／ " in txt:
        parts = [p.strip() for p in txt.split(" ／ ") if p.strip()]
        if len(parts) == 2:
            return f"{_esc(parts[0])} ／<br>{_esc(parts[1])}"
    return _esc(txt)


def _format_card_interp_html(s: str, *, max_chars: float = 0.0) -> str:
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
    return _format_card_text_html(txt, max_chars=max_chars)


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


def _title_font_size(title: str, *, has_lower: bool = False) -> int:
    """Enlarged single-line bold title auto-fitted to canvas width so it never clips."""
    n = max(1.0, _visual_len(title))
    if n <= 10:
        base = 56
    elif n <= 12:
        base = 52
    elif n <= 14:
        base = 48
    elif n <= 16:
        base = 44
    else:
        base = 40
    # Canvas inner width is 1128px; guarantee single-line fit with zero ellipsis
    fitted = int((1128 * 0.96) / n)
    return max(30, min(base, fitted))


def _card_tag_font_size(
    label: str,
    *,
    available_px: int = 190,
    base_px: int = 23,
    min_px: int = 14,
) -> int:
    """Auto-scale card label font size so labels NEVER clip or show ellipsis ('…')."""
    vlen = max(1.0, _visual_len(label))
    fitted = int((available_px * 0.94) / vlen)
    return max(min_px, min(base_px, fitted))


def _card_focus_font_size(
    focus: str,
    *,
    is_matrix: bool = False,
    compact: bool = False,
    is_spotlight: bool = False,
    max_chars_per_line: float = 0.0,
    inner_width_px: int = 0,
) -> int:
    """Enlarged mobile-first point heading auto-fitted to bunsetsu-wrapped lines & container width."""
    if max_chars_per_line > 0:
        lines = _wrap_japanese_bunsetsu(focus, max_chars_per_line) or [focus or ""]
    else:
        lines = [ln.strip() for ln in (focus or "").splitlines() if ln.strip()] or [focus or ""]
    max_line = max(1.0, max(_visual_len(ln) for ln in lines))
    n = _visual_len(focus)
    if is_spotlight:
        if max_line <= 7 and n <= 9:
            base = 52
        elif max_line <= 10 and n <= 12:
            base = 46
        else:
            base = 40
    elif is_matrix:
        if max_line <= 8 and n <= 10:
            base = 38
        elif max_line <= 11 and n <= 13:
            base = 34
        else:
            base = 30
    elif compact:
        if max_line <= 8 and n <= 10:
            base = 36
        elif max_line <= 11 and n <= 13:
            base = 33
        else:
            base = 30
    else:
        if max_line <= 8 and n <= 10:
            base = 40
        elif max_line <= 11 and n <= 13:
            base = 36
        else:
            base = 32

    if inner_width_px > 0:
        fitted = int((inner_width_px * 0.93) / max_line)
        return max(24, min(base, fitted))
    return base


def _card_interp_font_size(
    interp: str,
    *,
    is_matrix: bool = False,
    compact: bool = False,
    max_chars_per_line: float = 0.0,
    inner_width_px: int = 0,
    base_override: int = 0,
) -> int:
    """Enlarged concise supplement auto-fitted to bunsetsu-wrapped lines & container width."""
    if max_chars_per_line > 0 and "\n" not in (interp or ""):
        lines = _wrap_japanese_bunsetsu(interp, max_chars_per_line) or [interp or ""]
    else:
        lines = [ln.strip() for ln in (interp or "").splitlines() if ln.strip()] or [interp or ""]
    max_line = max(1.0, max(_visual_len(ln) for ln in lines))
    n = _visual_len(interp)
    if base_override > 0:
        base = base_override
    elif is_matrix:
        base = 28 if n <= 11 else 25
    elif compact:
        base = 28 if n <= 12 else 25
    elif n <= 11:
        base = 30
    elif n <= 14:
        base = 28
    else:
        base = 26

    if inner_width_px > 0:
        fitted = int((inner_width_px * 0.93) / max_line)
        return max(20, min(base, fitted))
    return base


def _big_num_font_size(num_str: str) -> int:
    n = len(num_str)
    if n <= 3:
        return 116
    if n <= 5:
        return 96
    if n <= 7:
        return 80
    return 64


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
    """Large Gold/White Donut Ring + Proportion Bar SVG for ratio data (Morning Type C)."""
    r = 98
    cx, cy = 140, 134
    circ = 2.0 * math.pi * r
    fill_len = circ * (pct / 100.0)
    rem_len = max(0.0, circ - fill_len)
    angle_rad = math.radians((pct / 100.0) * 360.0 - 90.0)
    dot_x = cx + r * math.cos(angle_rad)
    dot_y = cy + r * math.sin(angle_rad)
    num_px = min(_big_num_font_size(big_num or f"{pct}%"), 72)
    rem_pct = max(0, 100 - pct)

    return f"""
    <div class="hero-ratio-box">
      <svg class="hero-donut-svg" viewBox="0 0 280 268" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="#FDE68A"/>
            <stop offset="50%" stop-color="#FBBF24"/>
            <stop offset="100%" stop-color="#F59E0B"/>
          </linearGradient>
        </defs>
        <circle cx="{cx}" cy="{cy}" r="118" stroke="#FBBF24" stroke-opacity="0.22" stroke-width="2" stroke-dasharray="6 8"/>
        <circle cx="{cx}" cy="{cy}" r="{r}" stroke="#334155" stroke-width="22"/>
        <circle cx="{cx}" cy="{cy}" r="{r}" stroke="url(#ringGrad)" stroke-width="22"
                stroke-linecap="round"
                stroke-dasharray="{fill_len:.1f} {rem_len:.1f}"
                transform="rotate(-90 {cx} {cy})"/>
        <circle cx="{dot_x:.1f}" cy="{dot_y:.1f}" r="10" fill="#FFFFFF" stroke="#FBBF24" stroke-width="4"/>
        <text x="{cx}" y="{cy + 14}" text-anchor="middle" fill="#FBBF24"
              font-size="{num_px}" font-weight="900" letter-spacing="-2">{_esc(big_num)}</text>
        <text x="{cx}" y="{cy + 48}" text-anchor="middle" fill="#FFFFFF"
              font-size="22" font-weight="900">{_esc(big_lbl)}</text>
      </svg>

      <div class="ratio-bar-wrap">
        <div class="ratio-bar-track">
          <div class="ratio-bar-fill" style="width:{pct}%;"><span>{pct}%</span></div>
          <div class="ratio-bar-rest" style="width:{rem_pct}%;"><span>{rem_pct}%</span></div>
        </div>
      </div>
    </div>
    """


def _parse_angle_metric(big_num: str, big_lbl: str = "") -> tuple[bool, float, float | None]:
    """
    Detect if a layout_hero metric represents a joint ROM / angle value (e.g. '90°', '0°〜90°', '120度').
    Returns (is_angle, target_deg, range_start_deg_or_None).
    """
    num_s = normalize_halfwidth_alnum(big_num or "").strip()
    lbl_s = big_lbl or ""
    has_deg_unit = ("°" in num_s) or ("度" in num_s)
    has_rom_kw = any(k in lbl_s for k in ("ROM", "可動域", "角度", "屈曲", "伸展", "背屈", "底屈", "外転", "内転", "回旋", "外旋", "内旋"))
    if not has_deg_unit and not has_rom_kw:
        return False, 0.0, None
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", num_s)]
    if not nums:
        return False, 0.0, None
    if len(nums) >= 2 and any(sep in num_s for sep in ("〜", "~", "-", "–", "—")):
        start_d, end_d = min(nums[0], nums[1]), max(nums[0], nums[1])
        return True, min(180.0, end_d), max(0.0, start_d)
    return True, min(180.0, nums[0]), None


def _svg_hero_angle(
    big_num: str,
    big_lbl: str,
    target_deg: float,
    range_start: float | None,
    p: dict[str, str],
) -> str:
    """Protractor-style semi-circular arc gauge for ROM / joint angle targets (Morning Type C)."""
    num_px = _big_num_font_size(big_num or "90°")
    lbl_html = f'<div class="stat-label">{_esc(big_lbl)}</div>' if big_lbl else ""

    # Choose a clinically intuitive protractor scale
    if target_deg <= 25:
        max_deg = 30
        tick_step = 10
    elif target_deg <= 45:
        max_deg = 60
        tick_step = 15
    elif target_deg <= 90:
        max_deg = 120
        tick_step = 30
    elif target_deg <= 135:
        max_deg = 150
        tick_step = 30
    else:
        max_deg = 180
        tick_step = 45

    cx, cy, r = 210.0, 152.0, 92.0

    def _pt(deg_val: float, radius: float = r) -> tuple[float, float]:
        # 0 deg -> left (180 deg in SVG), max_deg -> right (0 deg in SVG)
        ratio = max(0.0, min(1.0, deg_val / float(max_deg)))
        rad = math.radians(180.0 - 180.0 * ratio)
        return cx + radius * math.cos(rad), cy - radius * math.sin(rad)

    x_start_bg, y_start_bg = _pt(0.0)
    x_end_bg, y_end_bg = _pt(float(max_deg))

    start_val = range_start if range_start is not None else 0.0
    x_f1, y_f1 = _pt(start_val)
    x_f2, y_f2 = _pt(target_deg)
    # In a semicircle (<= 180 deg), large-arc-flag is always 0, sweep-flag is 1 (clockwise from left to right)
    is_lt_risk = "<" in (big_num or "") or "未満" in (big_num or "") or "制限" in (big_lbl or "")
    arc_grad_id = "angleRiskGrad" if is_lt_risk else "angleOkGrad"

    # Build tick marks and scale labels (placed cleanly outside arc & baseline)
    ticks_svg: list[str] = []
    deg_t = 0
    while deg_t <= max_deg:
        tx1, ty1 = _pt(float(deg_t), r - 13)
        tx2, ty2 = _pt(float(deg_t), r + 13)
        ticks_svg.append(
            f'<line x1="{tx1:.1f}" y1="{ty1:.1f}" x2="{tx2:.1f}" y2="{ty2:.1f}" '
            f'stroke="#64748B" stroke-width="2" stroke-linecap="round"/>'
        )
        if deg_t == 0:
            ticks_svg.append(
                f'<text x="{cx - r - 28:.1f}" y="{cy + 5:.1f}" text-anchor="end" '
                f'fill="#94A3B8" font-size="16" font-weight="800">0°</text>'
            )
        elif deg_t == max_deg:
            ticks_svg.append(
                f'<text x="{cx + r + 28:.1f}" y="{cy + 5:.1f}" text-anchor="start" '
                f'fill="#94A3B8" font-size="16" font-weight="800">{max_deg}°</text>'
            )
        elif deg_t == max_deg // 2 and abs(deg_t - target_deg) >= tick_step * 0.6:
            lx, ly = _pt(float(deg_t), r + 24)
            ticks_svg.append(
                f'<text x="{lx:.1f}" y="{ly + 2:.1f}" text-anchor="middle" '
                f'fill="#94A3B8" font-size="15" font-weight="800">{deg_t}°</text>'
            )
        deg_t += tick_step

    nx, ny = _pt(target_deg, r + 5)
    nx_dot, ny_dot = _pt(target_deg, r)
    # Position gold target badge cleanly outside the arc with zero overlap
    target_disp = f"{int(target_deg)}°" if target_deg == int(target_deg) else f"{target_deg:.1f}°"
    tag_text = f"目標 {target_disp}" if not is_lt_risk else f"基準 {target_disp}"
    bx_raw, by_raw = _pt(target_deg, r + 42)
    badge_x = max(72.0, min(348.0, bx_raw + (26.0 if target_deg > max_deg * 0.55 else (-26.0 if target_deg < max_deg * 0.45 else 0.0))))
    badge_y = max(20.0, min(88.0, by_raw))

    return f"""
    <div class="hero-cutoff-box">
      <div class="stat-value" style="font-size:{num_px}px;">{_esc(big_num)}</div>
      {lbl_html}
      <svg class="hero-cutoff-svg" viewBox="0 0 420 175" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <linearGradient id="angleOkGrad" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stop-color="#06B6D4"/>
            <stop offset="100%" stop-color="#38BDF8"/>
          </linearGradient>
          <linearGradient id="angleRiskGrad" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stop-color="#EF4444"/>
            <stop offset="100%" stop-color="#F97316"/>
          </linearGradient>
        </defs>
        <line x1="{cx - r - 18:.1f}" y1="{cy:.1f}" x2="{cx + r + 18:.1f}" y2="{cy:.1f}" stroke="#334155" stroke-width="2.5" stroke-linecap="round"/>
        <path d="M {x_start_bg:.1f} {y_start_bg:.1f} A {r:.1f} {r:.1f} 0 0 1 {x_end_bg:.1f} {y_end_bg:.1f}"
              stroke="#1E293B" stroke-width="20" stroke-linecap="round"/>
        <path d="M {x_f1:.1f} {y_f1:.1f} A {r:.1f} {r:.1f} 0 0 1 {x_f2:.1f} {y_f2:.1f}"
              stroke="url(#{arc_grad_id})" stroke-width="20" stroke-linecap="round"/>
        {"".join(ticks_svg)}
        <line x1="{cx:.1f}" y1="{cy:.1f}" x2="{nx:.1f}" y2="{ny:.1f}"
              stroke="#FBBF24" stroke-width="4.5" stroke-dasharray="6 4" stroke-linecap="round"/>
        <circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="#94A3B8"/>
        <circle cx="{nx_dot:.1f}" cy="{ny_dot:.1f}" r="9.5" fill="#FBBF24" stroke="#FFFFFF" stroke-width="3.5"/>
        <rect x="{badge_x - 54:.1f}" y="{badge_y - 14:.1f}" width="108" height="28" rx="14"
              fill="rgba(251,191,36,0.22)" stroke="#FBBF24" stroke-width="1.8"/>
        <text x="{badge_x:.1f}" y="{badge_y + 6:.1f}" text-anchor="middle"
              fill="#FDE68A" font-size="18" font-weight="900">{_esc(tag_text)}</text>
      </svg>
    </div>
    """


def _svg_hero_cutoff(big_num: str, big_lbl: str, pct: int, p: dict[str, str]) -> str:
    """
    Linear Horizontal Threshold Bar Gauge (or Protractor Gauge for ROM angles) for Morning Type C.
    Never draws an unrelated bell curve / normal distribution.
    """
    is_angle, target_deg, range_start = _parse_angle_metric(big_num, big_lbl)
    if is_angle:
        return _svg_hero_angle(big_num, big_lbl, target_deg, range_start, p)

    num_px = _big_num_font_size(big_num or "0")
    lbl_html = f'<div class="stat-label">{_esc(big_lbl)}</div>' if big_lbl else ""
    bar_x, bar_w, bar_y, bar_h = 28, 364, 72, 30
    x_cut = int(bar_x + bar_w * (max(18, min(82, pct)) / 100.0))

    # Determine whether lower values are better (e.g. TUG / 5xSTS / FSST / VAS / NRS)
    ctx = f"{big_num} {big_lbl}".lower()
    lower_is_ok = (
        ("秒" in ctx and any(k in ctx for k in ("tug", "歩行", "立ち上がり", "fsst", "10m", "タイム")))
        or any(k in ctx for k in ("vas", "nrs", "疼痛", "痛み"))
    )
    if lower_is_ok:
        left_grad, right_grad = "barOkGrad", "barRiskGrad"
        left_bg, left_fg, left_txt = "rgba(6,182,212,0.24)", "#67E8F9", "推奨・目安内"
        right_bg, right_fg, right_txt = "rgba(239,68,68,0.24)", "#FCA5A5", "注意・要確認"
    else:
        left_grad, right_grad = "barRiskGrad", "barOkGrad"
        left_bg, left_fg, left_txt = "rgba(239,68,68,0.24)", "#FCA5A5", "基準未満"
        right_bg, right_fg, right_txt = "rgba(6,182,212,0.24)", "#67E8F9", "基準達成"

    pill_x = max(76, min(344, x_cut))
    pill_txt = f"基準 {big_num}" if big_num and len(big_num) <= 7 else "カットオフ"

    ticks_svg = "".join(
        f'<line x1="{bar_x + int(bar_w * f)}" y1="{bar_y + bar_h + 4}" '
        f'x2="{bar_x + int(bar_w * f)}" y2="{bar_y + bar_h + 12}" stroke="#475569" stroke-width="2"/>'
        for f in (0.0, 0.25, 0.5, 0.75, 1.0)
    )

    return f"""
    <div class="hero-cutoff-box">
      <div class="stat-value" style="font-size:{num_px}px;">{_esc(big_num)}</div>
      {lbl_html}
      <svg class="hero-cutoff-svg" viewBox="0 0 420 175" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <linearGradient id="barRiskGrad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="#EF4444" stop-opacity="0.88"/>
            <stop offset="100%" stop-color="#F97316" stop-opacity="0.72"/>
          </linearGradient>
          <linearGradient id="barOkGrad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="#06B6D4" stop-opacity="0.72"/>
            <stop offset="100%" stop-color="#38BDF8" stop-opacity="0.92"/>
          </linearGradient>
          <clipPath id="barTrackClip">
            <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="15"/>
          </clipPath>
        </defs>
        <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="15"
              fill="#0F172A" stroke="#334155" stroke-width="2"/>
        <g clip-path="url(#barTrackClip)">
          <rect x="{bar_x}" y="{bar_y}" width="{x_cut - bar_x}" height="{bar_h}" fill="url(#{left_grad})"/>
          <rect x="{x_cut}" y="{bar_y}" width="{bar_x + bar_w - x_cut}" height="{bar_h}" fill="url(#{right_grad})"/>
        </g>
        {ticks_svg}
        <line x1="{x_cut}" y1="42" x2="{x_cut}" y2="122" stroke="#FBBF24" stroke-width="5" stroke-dasharray="6 4"/>
        <circle cx="{x_cut}" cy="{bar_y + bar_h // 2}" r="9" fill="#FBBF24" stroke="#FFFFFF" stroke-width="3.5"/>
        <rect x="{pill_x - 62}" y="12" width="124" height="30" rx="15"
              fill="rgba(251,191,36,0.22)" stroke="#FBBF24" stroke-width="1.8"/>
        <text x="{pill_x}" y="33" text-anchor="middle" fill="#FDE68A" font-size="18" font-weight="900">{_esc(pill_txt)}</text>
        <rect x="28" y="136" width="144" height="30" rx="15" fill="{left_bg}"/>
        <text x="100" y="157" text-anchor="middle" fill="{left_fg}" font-size="19" font-weight="900">{left_txt}</text>
        <rect x="248" y="136" width="144" height="30" rx="15" fill="{right_bg}"/>
        <text x="320" y="157" text-anchor="middle" fill="{right_fg}" font-size="19" font-weight="900">{right_txt}</text>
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


def _svg_card_icon(icon_key: str, stroke: str) -> str:
    """Clean minimal inline SVG icon (28x28) for layout_cards (Pattern C)."""
    key = (icon_key or "chart").strip().lower()
    paths: dict[str, str] = {
        "chart": (
            '<path d="M4 19h16" stroke-linecap="round"/>'
            '<rect x="6" y="11" width="3" height="8" rx="1"/>'
            '<rect x="11" y="7" width="3" height="12" rx="1"/>'
            '<rect x="16" y="4" width="3" height="15" rx="1"/>'
        ),
        "target": (
            '<circle cx="12" cy="12" r="8"/>'
            '<circle cx="12" cy="12" r="4"/>'
            '<circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none"/>'
        ),
        "check": (
            '<circle cx="12" cy="12" r="8.5"/>'
            '<path d="M8.5 12.2l2.4 2.4 4.8-5.2" stroke-linecap="round" stroke-linejoin="round"/>'
        ),
        "muscle": (
            '<path d="M5 16c2-5 5-8 9-8 2.5 0 4.5 1.5 5 4-2 0-3.5.8-4.5 2.5-.8 1.5-2.5 2.5-5 2.5H5z" stroke-linejoin="round"/>'
            '<path d="M9 12.5c1.5-1 3.2-1 4.5 0" stroke-linecap="round"/>'
        ),
        "bone": (
            '<path d="M7 5a2 2 0 1 1 3 1.7l4 4a2 2 0 1 1 3 3 2 2 0 1 1-1.7-3l-4-4A2 2 0 1 1 7 5z" stroke-linejoin="round"/>'
            '<path d="M9 9l6 6" stroke-linecap="round"/>'
        ),
        "brain": (
            '<path d="M9.5 5A3.5 3.5 0 0 0 6 8.5c0 .7.2 1.3.5 1.8A3 3 0 0 0 7 16a3 3 0 0 0 5 1V6.5A2.5 2.5 0 0 0 9.5 5z"/>'
            '<path d="M14.5 5A3.5 3.5 0 0 1 18 8.5c0 .7-.2 1.3-.5 1.8A3 3 0 0 1 17 16a3 3 0 0 1-5 1V6.5A2.5 2.5 0 0 1 14.5 5z"/>'
        ),
        "shield": (
            '<path d="M12 3l7 3v5c0 4.8-3 8.3-7 10-4-1.7-7-5.2-7-10V6l7-3z" stroke-linejoin="round"/>'
            '<path d="M9.5 12l2 2 3.5-3.8" stroke-linecap="round" stroke-linejoin="round"/>'
        ),
        "clock": (
            '<circle cx="12" cy="12" r="8.5"/>'
            '<path d="M12 7.5V12l3 2" stroke-linecap="round" stroke-linejoin="round"/>'
        ),
        "activity": (
            '<path d="M3 12h4l2.5-6 4 12 2.5-6H21" stroke-linecap="round" stroke-linejoin="round"/>'
        ),
        "book": (
            '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H12v17H6.5A2.5 2.5 0 0 1 4 17.5v-12z" stroke-linejoin="round"/>'
            '<path d="M20 5.5A2.5 2.5 0 0 0 17.5 3H12v17h5.5a2.5 2.5 0 0 0 2.5-2.5v-12z" stroke-linejoin="round"/>'
        ),
    }
    body = paths.get(key, paths["chart"])
    return (
        f'<svg width="26" height="26" viewBox="0 0 24 24" fill="none" '
        f'stroke="{stroke}" stroke-width="2.1" style="color:{stroke};flex-shrink:0">'
        f"{body}</svg>"
    )


def _render_body_matrix(spec: XCardSpec, p: dict[str, str], *, compact: bool = False) -> str:
    """
    Noon Type B (layout_matrix): High-Contrast 2-Column NG (Red ×) vs OK (Cyan ◎).
    Prioritizes visual contrast: oversized × / ◎ symbols + ultra-short 8-10 char labels.
    """
    elems = spec.elements[:MATRIX_ELEMENTS]
    is_ng_ok = spec.matrix_mode != "compare"

    if is_ng_ok:
        left_items = [e for e in elems if e.symbol in ("×", "✕", "✖")]
        right_items = [e for e in elems if e.symbol not in ("×", "✕", "✖")]
        if len(left_items) != 2 or len(right_items) != 2:
            left_items = elems[:2]
            right_items = elems[2:4]
    else:
        left_items = elems[:2]
        right_items = elems[2:4]

    left_items = left_items[:2]
    right_items = right_items[:2]

    left_h = clean_matrix_header(spec.left_header, is_ng=True) if is_ng_ok else (spec.left_header or "比較A")
    right_h = clean_matrix_header(spec.right_header, is_ng=False) if is_ng_ok else (spec.right_header or "比較B")
    left_chip = "× NG" if is_ng_ok else "A"
    right_chip = "◎ OK" if is_ng_ok else "B"
    sep_left = f'<span class="head-sep {("is-ng" if is_ng_ok else "is-side-a")}">：</span>' if is_ng_ok else ""
    sep_right = f'<span class="head-sep {("is-ok" if is_ng_ok else "is-side-b")}">：</span>' if is_ng_ok else ""
    left_hdr_px = _card_tag_font_size(left_h, available_px=340, base_px=26, min_px=17)
    right_hdr_px = _card_tag_font_size(right_h, available_px=370, base_px=26, min_px=17)
    left_cls = "is-ng" if is_ng_ok else "is-side-a"
    right_cls = "is-ok" if is_ng_ok else "is-side-b"
    panel_left_cls = "panel-ng" if is_ng_ok else "panel-side-a"
    panel_right_cls = "panel-ok" if is_ng_ok else "panel-side-b"

    def _build_side_rows(items: list[XCardElement], side_cls: str, is_left: bool) -> str:
        rows: list[str] = []
        inner_w = 365 if is_left else 415
        focus_max_c = 10.0 if is_left else 11.5
        interp_max_c = 13.0 if is_left else 14.5
        for idx, el in enumerate(items):
            peer = (right_items[idx] if is_left else left_items[idx]) if idx < min(len(left_items), len(right_items)) else None
            row_label = el.label or (peer.label if peer else "")
            lbl_px = _card_tag_font_size(row_label, available_px=inner_w, base_px=22, min_px=15) if row_label else 22
            label_bar = (
                f'<div class="sym-row-label {side_cls}" style="font-size:{lbl_px}px">{_esc(row_label)}</div>'
                if row_label
                else ""
            )
            icon_txt = ("×" if is_left else "◎") if is_ng_ok else ("A" if is_left else "B")
            focus_px = _card_focus_font_size(
                el.focus,
                is_matrix=True,
                compact=compact,
                max_chars_per_line=focus_max_c,
                inner_width_px=inner_w,
            )
            interp_px = _card_interp_font_size(
                el.interpretation,
                is_matrix=True,
                compact=compact,
                max_chars_per_line=interp_max_c,
                inner_width_px=inner_w,
            )
            rows.append(
                f"""
                <div class="split-item {side_cls} {'is-compact' if compact else ''}">
                  <div class="split-item-main">
                    <div class="split-icon {side_cls} {'is-compact' if compact else ''}">{icon_txt}</div>
                    <div class="split-txt">
                      {label_bar}
                      <div class="split-head {side_cls}" style="font-size:{focus_px}px">{_format_card_text_html(el.focus, max_chars=focus_max_c)}</div>
                      <div class="split-sub {side_cls}" style="font-size:{interp_px}px">{_format_card_interp_html(el.interpretation, max_chars=interp_max_c)}</div>
                    </div>
                  </div>
                </div>
                """
            )
        return "".join(rows)

    left_html = _build_side_rows(left_items, left_cls, is_left=True)
    right_html = _build_side_rows(right_items, right_cls, is_left=False)

    return f"""
    <div class="split-stage {'is-compact' if compact else ''}">
      <div class="split-panel {panel_left_cls} {'is-compact' if compact else ''}">
        <div class="panel-header {left_cls} {'is-compact' if compact else ''}">
          <span class="head-chip {left_cls}">{left_chip}</span>{sep_left}<span class="head-title" style="font-size:{left_hdr_px}px;">{_esc(left_h)}</span>
        </div>
        <div class="split-list {'is-compact' if compact else ''}">{left_html}</div>
      </div>

      <div class="vs-bridge">
        <div class="vs-circle {'is-compact' if compact else ''}">VS</div>
      </div>

      <div class="split-panel {panel_right_cls} {'is-compact' if compact else ''}">
        <div class="panel-header {right_cls} {'is-compact' if compact else ''}">
          <span class="head-chip {right_cls}">{right_chip}</span>{sep_right}<span class="head-title" style="font-size:{right_hdr_px}px;">{_esc(right_h)}</span>
        </div>
        <div class="split-list {'is-compact' if compact else ''}">{right_html}</div>
      </div>
    </div>
    """


def _render_body_cards(spec: XCardSpec, p: dict[str, str], *, compact: bool = False) -> str:
    """
    Night (layout_cards): 3-Element Summary Cards (Icon + Short Text x3 in parallel).
    Cyan for clinical steps/points, Gold/White highlight on the key conclusion card.
    """
    elems = spec.elements[:MAX_ELEMENTS]
    default_icons = ("chart", "target", "check")
    cards_html: list[str] = []
    for idx, el in enumerate(elems, start=1):
        is_key = idx == len(elems)
        cls = "is-key" if is_key else ""
        icon_key = el.icon or default_icons[(idx - 1) % len(default_icons)]
        stroke_col = "#0F172A" if is_key else "#38BDF8"
        inner_w = 365 if is_key else 285
        tag_avail_w = 265 if is_key else 192
        focus_max_c = 9.5 if is_key else 8.0
        interp_max_c = 12.5 if is_key else 10.5
        tag_px = _card_tag_font_size(el.label, available_px=tag_avail_w, base_px=24 if is_key else 23, min_px=15) if el.label else 23
        tag_html = f'<span class="mini-card-tag {cls}" style="font-size:{tag_px}px">{_esc(el.label)}</span>' if el.label else ""
        focus_px = _card_focus_font_size(
            el.focus,
            compact=compact,
            max_chars_per_line=focus_max_c,
            inner_width_px=inner_w,
        )
        interp_px = _card_interp_font_size(
            el.interpretation,
            compact=compact,
            max_chars_per_line=interp_max_c,
            inner_width_px=inner_w,
        )
        cards_html.append(
            f"""
            <div class="mini-card {cls} {'is-compact' if compact else ''}">
              <div class="mini-card-top">
                <div class="mini-icon-box {cls}">{_svg_card_icon(icon_key, stroke_col)}</div>
                <div class="mini-card-meta">
                  <span class="mini-card-num {cls}">0{idx}</span>
                  {tag_html}
                </div>
              </div>
              <div class="mini-card-focus {cls}" style="font-size:{focus_px}px">{_format_card_text_html(el.focus, max_chars=focus_max_c)}</div>
              <div class="card-divider {'is-goal' if is_key else ''}"></div>
              <div class="mini-card-interp {cls}" style="font-size:{interp_px}px">{_format_card_interp_html(el.interpretation, max_chars=interp_max_c)}</div>
            </div>
            """
        )
    return f"""
    <div class="cards-stage">
      <div class="mini-cards-row">{"".join(cards_html)}</div>
    </div>
    """


def _render_body_hero(spec: XCardSpec, p: dict[str, str], *, compact: bool = False) -> str:
    """
    Morning Type C (layout_hero): Giant Gold/White Key Number / Cutoff Meter
    + Right-hand criteria / stop-condition table rows (Cyan for OK, Red for Stop).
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
    warning_idx = _select_single_warning_index(elems)
    rows_html_parts: list[str] = []
    for idx, el in enumerate(elems, start=1):
        is_warn = idx == warning_idx
        is_goal = (idx == len(elems)) and not is_warn
        row_cls = "is-warn" if is_warn else ("is-goal" if is_goal else "")
        idx_txt = "⚠" if is_warn else f"0{idx}"
        hero_focus_px = _card_focus_font_size(
            el.focus,
            compact=True,
            max_chars_per_line=12.5,
            inner_width_px=425,
        )
        hero_interp_px = _card_interp_font_size(
            el.interpretation,
            compact=True,
            max_chars_per_line=15.5,
            inner_width_px=425,
            base_override=25,
        )
        rows_html_parts.append(
            f"""
            <div class="hero-row {row_cls} {'is-compact' if compact else ''}">
              <div class="hero-idx {row_cls}">{idx_txt}</div>
              <div class="hero-row-body">
                <div class="hero-row-focus {row_cls}" style="font-size:{min(32, hero_focus_px)}px">{_format_card_text_html(el.focus, max_chars=12.5)}</div>
                <div class="hero-row-interp {row_cls}" style="font-size:{hero_interp_px}px">{_format_card_interp_html(el.interpretation, max_chars=15.5)}</div>
              </div>
            </div>
            """
        )
    rows_html = "".join(rows_html_parts)

    return f"""
    <div class="hero-stage {'is-compact' if compact else ''}">
      <div class="stat-spotlight">
        {left_visual}
      </div>
      <div class="hero-insights">
        {rows_html}
      </div>
    </div>
    """


def _render_body_timeline(spec: XCardSpec, p: dict[str, str], *, compact: bool = False) -> str:
    """
    Motion/mechanism ONLY (layout_timeline): 3 strict causal cards
    (STEP1 Cause -> STEP2 Problem/Compensation [Red] -> STEP3 Correct Goal [Gold/Cyan]).
    """
    elems = spec.elements[:MAX_ELEMENTS]
    role_defaults = ("原因", "代償・問題", "評価・介入")

    cards: list[str] = []
    for idx, el in enumerate(elems, start=1):
        is_problem = idx == 2
        is_goal = idx == len(elems)
        cls = "is-goal" if is_goal else ("is-problem" if is_problem else "is-cause")
        pill_tag = el.label if el.label else role_defaults[min(idx - 1, 2)]
        inner_w = 278
        tag_px = _card_tag_font_size(pill_tag, available_px=200, base_px=22, min_px=15)
        focus_px = _card_focus_font_size(
            el.focus,
            compact=compact,
            max_chars_per_line=8.0,
            inner_width_px=inner_w,
        )
        interp_px = _card_interp_font_size(
            el.interpretation,
            compact=compact,
            max_chars_per_line=10.5,
            inner_width_px=inner_w,
        )
        cards.append(
            f"""
            <div class="chain-card {cls} {'is-compact' if compact else ''}">
              <div class="chain-top">
                <span class="chain-num {cls}">0{idx}</span>
                <span class="chain-tag {cls}" style="font-size:{tag_px}px">{_esc(pill_tag)}</span>
              </div>
              <div class="chain-focus {cls}" style="font-size:{focus_px}px">{_format_card_text_html(el.focus, max_chars=8.0)}</div>
              <div class="card-divider {cls}"></div>
              <div class="chain-interp {cls}" style="font-size:{interp_px}px">{_format_card_interp_html(el.interpretation, max_chars=10.5)}</div>
            </div>
            """
        )
        if not is_goal:
            cards.append(f'<div class="chain-arrow {"is-hot" if is_problem else ""}">→</div>')

    return f"""
    <div class="timeline-stage">
      <div class="chain-row">{"".join(cards)}</div>
    </div>
    """


def _select_flow_spotlight_index(spec: XCardSpec, elems: list[XCardElement]) -> int:
    """Pick the single 1.5-2x Gold/White spotlight step in Morning layout_flow."""
    if 1 <= spec.spotlight_index <= len(elems):
        return spec.spotlight_index
    # Prefer the first element containing a clinical number/cutoff (e.g. 90°, 13.5秒, 2週)
    for idx, el in enumerate(elems, start=1):
        if re.search(r"\d+(?:\.\d+)?\s*(?:°|度|秒|点|kg|cm|mm|%|週|日|回|m|N)", f"{el.focus} {el.interpretation}"):
            return idx
    return len(elems)


def _render_body_flow(spec: XCardSpec, p: dict[str, str], *, compact: bool = False) -> str:
    """
    Morning Type A (layout_flow): Step & Branch Flow Diagram.
    Spotlighted decisive branch / key cutoff (1 item) is enlarged 1.5-2x in Gold/White!
    """
    elems = spec.elements[:MAX_ELEMENTS]
    warning_idx = _select_single_warning_index(elems)
    spotlight_idx = _select_flow_spotlight_index(spec, elems)
    nodes: list[str] = []
    for idx, el in enumerate(elems, start=1):
        is_spot = idx == spotlight_idx
        is_warn = (idx == warning_idx) and not is_spot
        cls = "is-spotlight" if is_spot else ("is-warn" if is_warn else "")
        warn_prefix = '<span class="warn-glyph">⚠</span>' if is_warn else ""
        spot_badge = "★ 最重要" if is_spot and not el.label else el.label
        inner_w = 385 if is_spot else 236
        tag_avail_w = 325 if is_spot else 178
        focus_max_c = 9.0 if is_spot else 7.0
        interp_max_c = 13.0 if is_spot else 9.0
        tag_px = _card_tag_font_size(spot_badge, available_px=tag_avail_w, base_px=22, min_px=14) if spot_badge else 22
        label_html = (
            f'<span class="flow-tag {cls}" style="font-size:{tag_px}px">{warn_prefix}{_esc(spot_badge)}</span>'
            if spot_badge
            else (f'<span class="flow-tag {cls}">{warn_prefix}</span>' if warn_prefix else "")
        )
        focus_px = _card_focus_font_size(
            el.focus,
            compact=compact,
            is_spotlight=is_spot,
            max_chars_per_line=focus_max_c,
            inner_width_px=inner_w,
        )
        interp_px = _card_interp_font_size(
            el.interpretation,
            compact=compact,
            max_chars_per_line=interp_max_c,
            inner_width_px=inner_w,
            base_override=26 if is_spot else 0,
        )
        nodes.append(
            f"""
            <div class="flow-card {cls} {'is-compact' if compact else ''}">
              <div class="flow-top">
                <span class="flow-num {cls}">{idx}</span>
                {label_html}
              </div>
              <div class="flow-focus {cls}" style="font-size:{focus_px}px">{_format_card_text_html(el.focus, max_chars=focus_max_c)}</div>
              <div class="card-divider {cls}"></div>
              <div class="flow-interp {cls}" style="font-size:{interp_px}px">{_format_card_interp_html(el.interpretation, max_chars=interp_max_c)}</div>
            </div>
            """
        )
        if idx < len(elems):
            nodes.append('<div class="chain-arrow is-hot">→</div>')

    return f"""
    <div class="timeline-stage">
      <div class="chain-row">{"".join(nodes)}</div>
    </div>
    """


def _render_body_grid(spec: XCardSpec, p: dict[str, str], *, compact: bool = False) -> str:
    """
    Noon Type D (layout_grid): Single-Arrow '誤解(×) → 修正(◎)' Contrast Diagram.
    Huge Red × on the left, giant → arrow in the center, huge Cyan ◎ on the right.
    Ultra-short 8-10 char labels for 0.5-second comprehension.
    """
    elems = spec.elements[:MAX_ELEMENTS]
    if len(elems) >= 2:
        ng_el = elems[0]
        ok_el = elems[1] if len(elems) == 2 else elems[-1]
        ng_tag = ng_el.label or "NG対応"
        ok_tag = ok_el.label or "OK修正"
        ng_focus_px = _card_focus_font_size(ng_el.focus, max_chars_per_line=11.0, inner_width_px=430)
        ok_focus_px = _card_focus_font_size(ok_el.focus, max_chars_per_line=11.0, inner_width_px=430)
        ng_interp_px = _card_interp_font_size(ng_el.interpretation, max_chars_per_line=14.0, inner_width_px=430, base_override=24)
        ok_interp_px = _card_interp_font_size(ok_el.interpretation, max_chars_per_line=14.0, inner_width_px=430, base_override=24)
        return f"""
        <div class="shift-stage {'is-compact' if compact else ''}">
          <div class="shift-card is-ng">
            <div class="shift-top">
              <div class="shift-giant-sym is-ng">×</div>
              <div class="shift-tag is-ng">{_esc(ng_tag)}</div>
            </div>
            <div class="shift-focus is-ng" style="font-size:{min(36, ng_focus_px)}px">{_format_card_text_html(ng_el.focus, max_chars=11.0)}</div>
            <div class="card-divider is-problem"></div>
            <div class="shift-interp is-ng" style="font-size:{ng_interp_px}px">{_format_card_interp_html(ng_el.interpretation, max_chars=14.0)}</div>
          </div>

          <div class="shift-arrow-wrap">
            <div class="shift-arrow">→</div>
          </div>

          <div class="shift-card is-ok">
            <div class="shift-top">
              <div class="shift-giant-sym is-ok">◎</div>
              <div class="shift-tag is-ok">{_esc(ok_tag)}</div>
            </div>
            <div class="shift-focus is-ok" style="font-size:{min(36, ok_focus_px)}px">{_format_card_text_html(ok_el.focus, max_chars=11.0)}</div>
            <div class="card-divider is-goal"></div>
            <div class="shift-interp is-ok" style="font-size:{ok_interp_px}px">{_format_card_interp_html(ok_el.interpretation, max_chars=14.0)}</div>
          </div>
        </div>
        """

    # Fallback if somehow fewer than 2 elements
    return _render_body_flow(spec, p, compact=compact)


def _render_lower_section(spec: XCardSpec, p: dict[str, str]) -> str:
    """
    Abolished lower 2-column supplement boxes ('臨床のコツ' / '根拠・補足').
    Vertical space is reallocated to enlarged typography and breathing room for mobile scannability.
    """
    return ""


def build_x_card_html(spec: XCardSpec) -> str:
    p = PALETTES.get(spec.palette_id, PALETTES["eval_reasoning"])
    sc = SEMANTIC_COLORS
    layout_id = spec.layout_id if spec.layout_id in VALID_LAYOUT_IDS else "layout_flow"

    lower_html = _render_lower_section(spec, p)
    has_lower = bool(lower_html)

    if layout_id == "layout_matrix":
        body_html = _render_body_matrix(spec, p, compact=has_lower)
    elif layout_id == "layout_cards":
        body_html = _render_body_cards(spec, p, compact=has_lower)
    elif layout_id == "layout_hero":
        body_html = _render_body_hero(spec, p, compact=has_lower)
    elif layout_id == "layout_grid":
        body_html = _render_body_grid(spec, p, compact=has_lower)
    elif layout_id == "layout_timeline":
        body_html = _render_body_timeline(spec, p, compact=has_lower)
    else:
        body_html = _render_body_flow(spec, p, compact=has_lower)

    title_px = _title_font_size(spec.conclusion_title, has_lower=has_lower)
    title_html = _render_highlighted_title(spec.conclusion_title, spec.title_highlight)

    right_meta_parts: list[str] = []
    if spec.top_right_badge:
        right_meta_parts.append(f'<span class="top-right-badge">{_esc(spec.top_right_badge)}</span>')
    if spec.footer_right:
        right_meta_parts.append(f'<span class="handle">{_esc(spec.footer_right)}</span>')
    right_meta_html = "".join(right_meta_parts)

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
    background-color: {sc["bg"]};
    background-image:
      radial-gradient(rgba(148, 163, 184, 0.10) 1.2px, transparent 1.2px),
      radial-gradient(circle at 86% 12%, {p["bg_glow_1"]} 0%, transparent 48%),
      radial-gradient(circle at 14% 88%, {p["bg_glow_2"]} 0%, transparent 48%);
    background-size: 24px 24px, 100% 100%, 100% 100%;
    font-family: "Hiragino Kaku Gothic ProN", "Hiragino Sans", "Noto Sans CJK JP", "Noto Sans JP", "Yu Gothic", sans-serif;
    color: {sc["text"]};
    position: relative;
    line-break: strict;
    overflow-wrap: break-word;
  }}

  /* Top semantic accent bar (Theme Accent -> Gold) */
  .top-bar {{
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 8px;
    background: linear-gradient(90deg, {p["accent"]} 0%, {p["accent_bright"]} 55%, {sc["gold_main"]} 100%);
  }}

  .canvas {{
    width: {CARD_WIDTH}px;
    height: {CARD_HEIGHT}px;
    padding: 24px 36px 28px;
    display: flex;
    flex-direction: column;
    gap: 18px;
    overflow: hidden;
  }}

  /* Header: Single-line 44-56px Title + 24px Disease/Eval Badge */
  .header {{
    display: flex;
    flex-direction: column;
    gap: 10px;
    flex-shrink: 0;
  }}
  .header-meta {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
  }}
  .header-right-meta {{
    display: flex;
    align-items: center;
    gap: 14px;
    flex-shrink: 0;
  }}
  .cat-badge {{
    display: inline-flex;
    align-items: center;
    padding: 5px 18px;
    border-radius: 999px;
    background: {p["accent_soft"]};
    border: 2px solid {p["accent"]};
    color: {p["accent_bright"]};
    font-size: 24px;
    font-weight: 900;
    letter-spacing: 0.03em;
    white-space: nowrap;
  }}
  .top-right-badge {{
    display: inline-flex;
    align-items: center;
    padding: 5px 16px;
    border-radius: 999px;
    background: {sc["gold_soft"]};
    border: 2px solid {sc["gold_main"]};
    color: {sc["gold_text"]};
    font-size: 24px;
    font-weight: 900;
    letter-spacing: 0.03em;
    white-space: nowrap;
  }}
  .handle {{
    font-size: 23px;
    font-weight: 800;
    color: {sc["dim"]};
    letter-spacing: 0.02em;
    white-space: nowrap;
  }}
  .title {{
    font-size: {title_px}px;
    font-weight: 900;
    line-height: 1.16;
    color: {sc["white"]};
    letter-spacing: -0.02em;
    white-space: nowrap;
    overflow: hidden;
    text-shadow: 0 4px 18px rgba(0, 0, 0, 0.40);
  }}
  .title-accent {{
    color: {p["accent_bright"] if layout_id in ("layout_flow", "layout_timeline") else sc["gold_main"]};
  }}

  /* Main Stage */
  .main-stage {{
    flex: 1;
    display: flex;
    min-height: 0;
    min-width: 0;
    overflow: hidden;
  }}

  /* Shared scannable divider & list styles */
  .card-divider {{
    width: 100%;
    height: 1.5px;
    background: rgba(148, 163, 184, 0.24);
    flex-shrink: 0;
  }}
  .card-divider.is-spotlight, .card-divider.is-goal {{
    background: {sc["gold_main"]};
    opacity: 0.55;
  }}
  .card-divider.is-problem, .card-divider.is-warn {{
    background: {sc["ng_main"]};
    opacity: 0.55;
  }}
  .interp-list {{
    display: flex;
    flex-direction: column;
    gap: 6px;
  }}
  .interp-item {{
    display: flex;
    align-items: flex-start;
    gap: 8px;
    line-height: 1.3;
    min-width: 0;
  }}
  .interp-item > span:last-child {{
    min-width: 0;
    flex: 1;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .interp-dot {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: {sc["ok_bright"]};
    margin-top: 0.48em;
    flex-shrink: 0;
  }}
  .split-item.is-ng .interp-dot, .shift-card.is-ng .interp-dot {{
    background: {sc["ng_main"]};
  }}
  .warn-glyph {{
    margin-right: 4px;
    font-size: 1.05em;
  }}

  /* =========================================================
     Noon Type B (layout_matrix): Red NG (×) vs Cyan OK (◎)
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
    padding: 18px 22px 20px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .panel-ng {{
    flex: 0.92;
    background: #1B1523;
    border: 2.5px solid rgba(239, 68, 68, 0.78);
    border-top: 8px solid {sc["ng_main"]};
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.36);
  }}
  .panel-ok, .panel-side-b {{
    flex: 1.08;
    background: linear-gradient(160deg, #0D2938 0%, #102438 100%);
    border: 3px solid {p["pos_strong"]};
    border-top: 9px solid {p["pos_strong"]};
    box-shadow: 0 16px 36px rgba(16, 185, 129, 0.18);
  }}
  .panel-side-a {{
    background: #132034;
    border: 2.5px solid {sc["ok_bright"]};
    border-top: 7px solid {sc["ok_bright"]};
  }}
  .panel-header {{
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 26px;
    font-weight: 900;
    line-height: 1.15;
    flex-shrink: 0;
    min-width: 0;
    white-space: nowrap;
    overflow: hidden;
  }}
  .head-sep {{
    font-size: 24px;
    font-weight: 900;
    margin-left: -2px;
    margin-right: -2px;
    flex-shrink: 0;
  }}
  .head-title {{
    min-width: 0;
    overflow: hidden;
    white-space: nowrap;
  }}
  .panel-header.is-ng {{ color: {sc["ng_text"]}; }}
  .panel-header.is-ok, .panel-header.is-side-b {{ color: {sc["ok_text"]}; }}
  .panel-header.is-side-a {{ color: #7DD3FC; }}
  .head-chip {{
    font-size: 21px;
    font-weight: 900;
    padding: 3px 12px;
    border-radius: 10px;
    letter-spacing: 0.03em;
    flex-shrink: 0;
  }}
  .head-chip.is-ng {{ background: {sc["ng_main"]}; color: #FFFFFF; }}
  .head-chip.is-ok, .head-chip.is-side-b {{ background: {sc["ok_main"]}; color: #0F172A; }}
  .head-chip.is-side-a {{ background: {sc["ok_bright"]}; color: #0F172A; }}

  .split-list {{
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-rows: 1fr 1fr;
    gap: 10px;
  }}
  .split-item {{
    min-width: 0;
    min-height: 0;
    display: flex;
    align-items: center;
    padding: 12px 16px;
    border-radius: 16px;
  }}
  .split-item.is-ng {{
    background: rgba(15, 23, 42, 0.70);
    border: 1.5px solid rgba(239, 68, 68, 0.45);
    border-left: 6px solid {sc["ng_main"]};
  }}
  .split-item.is-ok, .split-item.is-side-b {{
    background: rgba(15, 23, 42, 0.76);
    border: 1.5px solid rgba(6, 182, 212, 0.55);
    border-left: 6px solid {sc["ok_bright"]};
  }}
  .split-item.is-side-a {{
    background: rgba(56, 189, 248, 0.08);
    border: 1.5px solid rgba(56, 189, 248, 0.35);
  }}
  .split-item-main {{
    display: flex;
    align-items: center;
    gap: 16px;
    min-width: 0;
    width: 100%;
  }}
  .split-icon {{
    width: 60px;
    height: 60px;
    border-radius: 16px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 40px;
    font-weight: 900;
    flex-shrink: 0;
    line-height: 1;
  }}
  .split-icon.is-ng {{ background: {sc["ng_main"]}; color: #FFFFFF; box-shadow: 0 6px 18px rgba(239, 68, 68, 0.38); }}
  .split-icon.is-ok, .split-icon.is-side-b {{ background: {sc["ok_main"]}; color: #0F172A; box-shadow: 0 6px 18px rgba(6, 182, 212, 0.38); }}
  .split-icon.is-side-a {{ background: {sc["ok_bright"]}; color: #0F172A; }}
  .split-txt {{
    min-width: 0;
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 3px;
  }}
  .sym-row-label {{
    display: inline-flex;
    align-self: flex-start;
    font-size: 22px;
    font-weight: 900;
    line-height: 1.1;
    letter-spacing: 0.02em;
  }}
  .sym-row-label.is-ng {{ color: {sc["ng_text"]}; }}
  .sym-row-label.is-ok, .sym-row-label.is-side-b {{ color: {sc["ok_text"]}; }}
  .sym-row-label.is-side-a {{ color: #7DD3FC; }}
  .split-head {{
    font-weight: 900;
    color: {sc["white"]};
    line-height: 1.2;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .split-sub {{
    font-weight: 700;
    color: {sc["muted"]};
    line-height: 1.26;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .split-sub.is-ok {{ color: #E2E8F0; }}

  .vs-bridge {{
    align-self: center;
    margin: 0 -18px;
    z-index: 10;
    flex-shrink: 0;
  }}
  .vs-circle {{
    width: 58px;
    height: 58px;
    border-radius: 50%;
    background: {sc["bg"]};
    color: {sc["gold_main"]};
    border: 3.5px solid {sc["gold_main"]};
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 22px;
    font-weight: 900;
    box-shadow: 0 8px 22px rgba(0, 0, 0, 0.50);
  }}

  /* =========================================================
     Noon Type D (layout_grid): Single-Arrow 誤解(×) → 修正(◎)
     ========================================================= */
  .shift-stage {{
    width: 100%;
    height: 100%;
    display: flex;
    align-items: stretch;
    gap: 14px;
    min-height: 0;
    min-width: 0;
  }}
  .shift-card {{
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    border-radius: 24px;
    padding: 24px 28px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 16px;
  }}
  .shift-card.is-ng {{
    background: #1B1523;
    border: 3px solid {sc["ng_main"]};
    border-top: 9px solid {sc["ng_main"]};
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.38);
  }}
  .shift-card.is-ok {{
    background: #102438;
    border: 3px solid {sc["ok_main"]};
    border-top: 9px solid {sc["ok_bright"]};
    box-shadow: 0 14px 34px rgba(6, 182, 212, 0.20);
  }}
  .shift-top {{
    display: flex;
    align-items: center;
    gap: 18px;
    flex-shrink: 0;
  }}
  .shift-giant-sym {{
    width: 76px;
    height: 76px;
    border-radius: 20px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 52px;
    font-weight: 900;
    line-height: 1;
    flex-shrink: 0;
  }}
  .shift-giant-sym.is-ng {{
    background: {sc["ng_main"]};
    color: #FFFFFF;
    box-shadow: 0 8px 22px rgba(239, 68, 68, 0.42);
  }}
  .shift-giant-sym.is-ok {{
    background: {sc["ok_main"]};
    color: #0F172A;
    box-shadow: 0 8px 22px rgba(6, 182, 212, 0.42);
  }}
  .shift-tag {{
    font-size: 26px;
    font-weight: 900;
    letter-spacing: 0.03em;
  }}
  .shift-tag.is-ng {{ color: {sc["ng_text"]}; }}
  .shift-tag.is-ok {{ color: {sc["ok_text"]}; }}
  .shift-focus {{
    font-weight: 900;
    color: {sc["white"]};
    line-height: 1.22;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .shift-interp {{
    font-size: 24px;
    font-weight: 700;
    color: {sc["muted"]};
    line-height: 1.35;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .shift-interp.is-ok {{ color: #F1F5F9; }}
  .shift-arrow-wrap {{
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    padding: 0 4px;
  }}
  .shift-arrow {{
    width: 78px;
    height: 78px;
    border-radius: 50%;
    background: linear-gradient(135deg, {sc["gold_main"]} 0%, {sc["ok_bright"]} 100%);
    color: #0F172A;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 48px;
    font-weight: 900;
    line-height: 1;
    box-shadow: 0 10px 26px rgba(251, 191, 36, 0.35);
  }}

  /* =========================================================
     Morning Type C (layout_hero): Giant Gold Number + Criteria Table
     ========================================================= */
  .hero-stage {{
    width: 100%;
    height: 100%;
    display: flex;
    gap: 20px;
    align-items: stretch;
    min-height: 0;
    min-width: 0;
  }}
  .stat-spotlight {{
    width: 49%;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    background: linear-gradient(155deg, #16243B 0%, #101B2E 100%);
    border: 3.5px solid {sc["gold_main"]};
    border-radius: 26px;
    padding: 22px 24px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    box-shadow: 0 18px 42px rgba(251, 191, 36, 0.20);
  }}
  .hero-ratio-box {{
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
  }}
  .hero-donut-svg {{
    width: 320px;
    height: 306px;
  }}
  .ratio-bar-wrap {{
    width: 100%;
    padding: 0 6px;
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
    background: {sc["gold_main"]};
    color: #0F172A;
    font-size: 22px;
    font-weight: 900;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .ratio-bar-rest {{
    background: #1E293B;
    color: #CBD5E1;
    font-size: 22px;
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
    gap: 6px;
  }}
  .stat-value {{
    font-weight: 900;
    line-height: 1.02;
    color: {sc["gold_main"]};
    letter-spacing: -0.03em;
    text-shadow: 0 6px 24px rgba(251, 191, 36, 0.34);
  }}
  .stat-label {{
    font-size: 28px;
    font-weight: 900;
    color: {sc["white"]};
  }}
  .hero-cutoff-svg {{
    width: 100%;
    height: 195px;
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
    background: {sc["surface_alt"]};
    border: 2px solid {sc["border"]};
    border-left: 8px solid {p["accent"]};
    border-radius: 20px;
    padding: 16px 24px;
    display: flex;
    align-items: center;
    gap: 18px;
  }}
  .hero-row.is-goal {{
    background: #13253D;
    border: 2.5px solid {p["accent_bright"]};
    border-left: 8px solid {p["accent_bright"]};
  }}
  .hero-row.is-warn {{
    background: #1B1523;
    border: 2.5px solid {sc["ng_main"]};
    border-left: 8px solid {sc["ng_main"]};
  }}
  .hero-row-body {{
    min-width: 0;
    flex: 1;
  }}
  .hero-idx {{
    font-size: 36px;
    font-weight: 900;
    color: {p["accent_bright"]};
    line-height: 1;
    min-width: 52px;
    flex-shrink: 0;
  }}
  .hero-idx.is-warn {{ color: {sc["ng_text"]}; }}
  .hero-row-focus {{
    font-size: 32px;
    font-weight: 900;
    color: {sc["white"]};
    line-height: 1.2;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .hero-row-interp {{
    font-size: 25px;
    font-weight: 700;
    color: {sc["muted"]};
    margin-top: 6px;
    line-height: 1.28;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}

  /* =========================================================
     Morning Type A (layout_flow) & layout_timeline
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
    gap: 12px;
  }}
  .chain-card, .flow-card {{
    flex: 1.0;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    border-radius: 24px;
    padding: 24px 22px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 18px;
    background: {sc["surface_alt"]};
    border: 2px solid {sc["border"]};
    border-top: 7px solid {p["accent"]};
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.28);
  }}
  /* Spotlight: Single focal point enlarged ~1.55x in Theme Accent / Gold */
  .flow-card.is-spotlight {{
    flex: 1.55;
    background: linear-gradient(155deg, #1E293B 0%, #152136 100%);
    border: 3.5px solid {p["accent_bright"]};
    border-top: 10px solid {p["accent"]};
    box-shadow: 0 18px 42px {p["hero_shadow"]};
  }}
  .flow-card.is-warn, .chain-card.is-problem {{
    background: #1B1523;
    border: 2.5px solid {sc["ng_main"]};
    border-top: 7px solid {sc["ng_main"]};
  }}
  .chain-card.is-goal {{
    background: #102438;
    border: 2.5px solid {sc["ok_main"]};
    border-top: 8px solid {sc["ok_bright"]};
  }}
  .chain-top, .flow-top {{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
  }}
  .chain-num, .flow-num {{
    font-size: 22px;
    font-weight: 900;
    padding: 4px 14px;
    border-radius: 10px;
    background: {sc["ok_soft"]};
    border: 1.5px solid {sc["ok_main"]};
    color: {sc["ok_text"]};
    flex-shrink: 0;
  }}
  .flow-num.is-spotlight {{
    background: {sc["gold_main"]};
    border-color: {sc["gold_main"]};
    color: #0F172A;
  }}
  .flow-num.is-warn, .chain-num.is-problem {{
    background: {sc["ng_main"]};
    border-color: {sc["ng_main"]};
    color: #FFFFFF;
  }}
  .chain-num.is-goal {{
    background: {sc["ok_main"]};
    border-color: {sc["ok_main"]};
    color: #0F172A;
  }}
  .chain-tag, .flow-tag {{
    font-size: 22px;
    font-weight: 900;
    color: {sc["ok_text"]};
    white-space: nowrap;
    min-width: 0;
  }}
  .flow-tag.is-spotlight {{ color: {sc["gold_main"]}; }}
  .flow-tag.is-warn, .chain-tag.is-problem {{ color: {sc["ng_text"]}; }}
  .chain-focus, .flow-focus {{
    font-weight: 900;
    color: {sc["white"]};
    line-height: 1.2;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .flow-focus.is-spotlight {{
    color: {sc["gold_main"]};
    text-shadow: 0 4px 18px rgba(251, 191, 36, 0.28);
  }}
  .chain-focus.is-problem, .flow-focus.is-warn {{ color: {sc["ng_text"]}; }}
  .chain-interp, .flow-interp {{
    font-weight: 700;
    color: {sc["muted"]};
    line-height: 1.35;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .flow-interp.is-spotlight {{
    color: {sc["white"]};
    font-weight: 800;
  }}
  .chain-arrow {{
    align-self: center;
    font-size: 34px;
    font-weight: 900;
    color: {sc["ok_bright"]};
    flex-shrink: 0;
  }}
  .chain-arrow.is-hot {{
    color: {sc["gold_main"]};
  }}

  /* =========================================================
     Night (layout_cards): 3-Element Summary Cards
     ========================================================= */
  .cards-stage {{
    width: 100%;
    height: 100%;
    display: flex;
    min-height: 0;
    min-width: 0;
  }}
  .mini-cards-row {{
    width: 100%;
    height: 100%;
    display: grid;
    grid-template-columns: 1fr 1fr 1.24fr;
    gap: 18px;
    min-height: 0;
    min-width: 0;
  }}
  .mini-card {{
    background: {sc["surface_alt"]};
    border: 2px solid {sc["border"]};
    border-top: 7px solid {sc["ok_main"]};
    border-radius: 24px;
    padding: 24px 22px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 18px;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.30);
  }}
  .mini-card.is-key {{
    background: linear-gradient(160deg, #172742 0%, #121E33 100%);
    border: 3.5px solid {p["accent_bright"]};
    border-top: 10px solid {p["accent"]};
    box-shadow: 0 18px 40px {p["hero_shadow"]};
  }}
  .mini-card-top {{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
    min-width: 0;
  }}
  .mini-icon-box {{
    width: 50px;
    height: 50px;
    border-radius: 13px;
    background: {sc["ok_soft"]};
    border: 2px solid {sc["ok_bright"]};
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }}
  .mini-icon-box.is-key {{
    background: {p["accent"]};
    border-color: {p["accent_bright"]};
  }}
  .mini-card-meta {{
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
    flex: 1;
  }}
  .mini-card-num {{
    font-size: 24px;
    font-weight: 900;
    color: {sc["ok_bright"]};
    flex-shrink: 0;
  }}
  .mini-card-num.is-key {{
    color: {p["accent_bright"]};
  }}
  .mini-card-tag {{
    font-size: 23px;
    font-weight: 900;
    color: {sc["ok_text"]};
    white-space: nowrap;
    min-width: 0;
  }}
  .mini-card-tag.is-key {{
    color: {sc["gold_text"]};
  }}
  .mini-card-focus {{
    font-weight: 900;
    color: {sc["white"]};
    line-height: 1.22;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .mini-card-focus.is-key {{
    color: {sc["gold_main"]};
  }}
  .mini-card-interp {{
    font-weight: 700;
    color: {sc["muted"]};
    line-height: 1.34;
    word-break: keep-all;
    overflow-wrap: break-word;
    line-break: strict;
  }}
  .mini-card-interp.is-key {{
    color: {sc["white"]};
  }}

  /* =========================================================
     Lower Tier: 2-Column Concise Supplement (>= 22px, NO footer bar)
     ========================================================= */
  .lower-stage {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
    flex-shrink: 0;
    min-height: 108px;
    max-height: 136px;
  }}
  .lower-col {{
    background: rgba(15, 28, 46, 0.94);
    border: 1.5px solid {sc["border"]};
    border-radius: 16px;
    padding: 10px 18px 12px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 5px;
    min-width: 0;
    overflow: hidden;
  }}
  .lower-col.is-clinical {{
    border-top: 4px solid {sc["ok_main"]};
    border-color: rgba(6, 182, 212, 0.45);
  }}
  .lower-col.is-caution {{
    border-top: 4px solid {sc["ng_main"]};
    border-color: rgba(239, 68, 68, 0.45);
  }}
  .lower-col.is-evidence {{
    border-top: 4px solid {sc["gold_main"]};
    border-color: rgba(251, 191, 36, 0.45);
  }}
  .lower-head {{
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 22px;
    font-weight: 900;
    line-height: 1.15;
    flex-shrink: 0;
  }}
  .lower-head.is-clinical {{ color: {sc["ok_text"]}; }}
  .lower-head.is-caution {{ color: {sc["ng_text"]}; }}
  .lower-head.is-evidence {{ color: {sc["gold_text"]}; }}
  .lower-ico {{ font-size: 22px; line-height: 1; }}
  .lower-list {{
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }}
  .lower-bullet {{
    display: flex;
    align-items: center;
    gap: 9px;
    font-size: 22px;
    font-weight: 700;
    line-height: 1.25;
    color: {sc["text"]};
    min-width: 0;
  }}
  .lower-bullet > span:last-child {{
    flex: 1;
    min-width: 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .lower-dot {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
  }}
  .lower-dot.is-clinical {{ background: {sc["ok_main"]}; }}
  .lower-dot.is-caution {{ background: {sc["ng_main"]}; }}
  .lower-dot.is-evidence {{ background: {sc["gold_main"]}; }}
</style>
</head>
<body>
  <div class="top-bar"></div>
  <div class="canvas {'has-lower' if has_lower else ''}">
    <div class="header">
      <div class="header-meta">
        <span class="cat-badge">{_esc(spec.badge)}</span>
        <div class="header-right-meta">{right_meta_html}</div>
      </div>
      <div class="title">{title_html}</div>
    </div>

    <div class="main-stage">
      {body_html}
    </div>
    {lower_html}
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
