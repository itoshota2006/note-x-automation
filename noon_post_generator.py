#!/usr/bin/env python3
"""
Noon X Post Generator (No URL / No Promotion / Standalone Clinical Pearl for Junior-to-Mid-Career PTs)

Extraction priority:
  1. Live `nlm` CLI (NotebookLM) when installed & authenticated (`nlm login --check` or `nlm auth refresh`)
  2. Repository Markdown Knowledge Base (`knowledge/*.md`, including `nlm_exported_kb.md` & `noon_clinical_kb.md`)
     plus any non-overlapping NotebookLM exports under `drafts/`

Deduplication & Rotation:
  - Tracks used `source_id` and `topic` in `x_noon_history.json`.
  - Automatically excludes topics overlapping `past_articles.md` and `note-themes.txt`.
  - Automatically resets cycle history and enters Cycle N+1 when all eligible sources are exhausted.

Post Content Rules:
  - Strictly forbids URLs and note/promotional CTAs.
  - Self-contained musculoskeletal clinical pearl actionable in tomorrow's clinic (<= 280 X weighted chars / 140 JP chars).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from x_card_renderer import (
    LAYOUT_COMPATIBLE_MOTIFS,
    LAYOUT_LABELS,
    MAX_X_POST_WEIGHTED_LEN,
    SLOT_ALLOWED_LAYOUTS,
    VALID_LAYOUT_IDS,
    VISUAL_MOTIF_LABELS,
    X_CARD_SUMMARY_SYSTEM_PROMPT,
    X_FREE_PLAN_MAX_WEIGHTED_LEN,
    X_POST_COMMON_RULES,
    X_POST_HYBRID_STYLE_RULES,
    X_POST_MORNING_RULES,
    X_POST_NOON_RULES,
    GoogleFlowRecommendation,
    _call_llm_plain_text,
    _call_llm_text,
    _extract_json_object,
    _has_repeated_ya_particle,
    build_x_card_spec_from_noon,
    evaluate_google_flow_recommendation,
    find_simplified_chinese,
    find_stiff_phrases,
    format_google_flow_section,
    generate_x_card_files,
    get_recent_layout_ids,
    has_layout_cta_mismatch,
    has_mixed_tone,
    normalize_halfwidth_alnum,
    normalize_post_punctuation,
    rewrite_post_to_x_limit,
    sanitize_simplified_chinese,
    sync_post_cta_with_layout,
    validate_x_card_dict,
    x_weighted_length,
)
from theme_cooldown import (
    DEFAULT_COOLDOWN_DAYS,
    collect_recent_theme_tags,
    extract_theme_tags,
)

JST = timezone(timedelta(hours=9))
UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
DONE_PREFIX_RE = re.compile(r"^\s*[\[［]済[\]］]\s*")

# Strictly forbidden patterns in noon posts (no URLs, no note/promo CTAs)
URL_PATTERNS = [
    re.compile(r"https?://\S+", re.IGNORECASE),
    re.compile(r"\bwww\.\S+", re.IGNORECASE),
    re.compile(r"note\.com", re.IGNORECASE),
    re.compile(r"\b[a-z0-9-]+\.(?:com|jp|net|org|io|co)\b", re.IGNORECASE),
]

FORBIDDEN_CTA_PHRASES = [
    "note",
    "ノート",
    "詳しくは",
    "続きは",
    "記事はこちら",
    "ブログ",
    "プロフ",
    "プロフィール",
    "固定ポスト",
    "固定ツイート",
    "リンク",
    "url",
    "有料",
    "無料記事",
    "本編",
    "メルマガ",
    "公式line",
    "line登録",
    "▼",
    "➡",
    "こちらから",
    "チェックして",
    "noteへ👇",
    "今すぐチェック",
    "必見",
]

# Experience-level target wording is forbidden in all public posts (readers of every career stage)
EXPERIENCE_LEVEL_TERMS = ["若手", "新人", "初心者", "新卒", "ルーキー", "中堅", "ベテラン"]
EXPERIENCE_YEAR_RE = re.compile(r"[0-9０-９一二三四五六七八九十]+\s*[〜～\-－]?\s*[0-9０-９一二三四五六七八九十]*\s*年目")

# Top-down / directive phrasing forbidden in flat peer-clinician tone
FORBIDDEN_DIRECTIVE_PHRASES = [
    "してください",
    "してみてください",
    "すべきです",
    "ましょう",
    "するように",
]

# Stiff academic / paper-style endings forbidden in peer-clinician X posts
FORBIDDEN_ACADEMIC_ENDINGS = [
    "不適切です",
    "示唆されています",
    "示唆されます",
    "報告されています",
    "報告されました",
    "認められました",
    "認められています",
    "と考えられます",
    "と言えます",
    "推奨されます",
    "推奨されています",
]

# Refusal / error phrases emitted by NotebookLM or LLMs when a source lacks clinical PT content
FORBIDDEN_REFUSAL_PHRASES = [
    "作成できません",
    "作成はできません",
    "回答できません",
    "お答えできません",
    "生成できません",
    "記載されていません",
    "記載がないため",
    "含まれていないため",
    "情報がありません",
    "見当たりません",
    "確認できません",
    "資料を追加",
    "資料の追加",
    "文献等の登録",
    "登録をご検討",
    "追加をご検討",
    "ご検討ください",
    "ご指定の資料",
    "指定された資料",
    "登録されている資料",
    "クレジットカード",
    "還元率",
]

# Default/placeholder NotebookLM titles that must be rejected unless clearly medical/PT
DEFAULT_UNTITLED_TITLES = {
    "テキストを貼り付けました",
    "無題のノートブック",
    "無題",
    "新しいノートブック",
    "pasted text",
    "untitled notebook",
    "copied text",
}

# Personal / non-medical keywords that immediately disqualify a notebook or source
NON_MEDICAL_BLOCK_TERMS = (
    "クレジットカード",
    "クレジット",
    "還元率",
    "olive",
    "フレキシブルペイ",
    "ポイント還元",
    "vポイント",
    "楽天カード",
    "三井住友",
    "投資",
    "nisa",
    "ideco",
    "株式",
    "銘柄",
    "配当",
    "家計",
    "家計簿",
    "節約",
    "ポイ活",
    "ふるさと納税",
    "確定申告",
    "住宅ローン",
    "保険見直し",
    "銀行口座",
    "旅行計画",
    "レシピ",
    "献立",
    "買い物リスト",
)

# Medical / physical therapy / rehabilitation keywords required for NotebookLM extraction
MEDICAL_PT_KEYWORDS = (
    # Japanese medical & PT domain
    "理学療法",
    "リハビリ",
    "運動器",
    "整形",
    "評価",
    "治療",
    "臨床",
    "患者",
    "疾患",
    "症候群",
    "骨折",
    "術後",
    "関節",
    "筋力",
    "筋電図",
    "筋活動",
    "可動域",
    "歩行",
    "動作",
    "姿勢",
    "座位",
    "立位",
    "起立",
    "バランス",
    "転倒",
    "疼痛",
    "痛み",
    "しびれ",
    "麻痺",
    "神経",
    "脊髄",
    "脊椎",
    "頚椎",
    "頸椎",
    "胸椎",
    "腰椎",
    "骨盤",
    "体幹",
    "股関節",
    "膝",
    "足関節",
    "足底",
    "肩",
    "肘",
    "手関節",
    "手根管",
    "腱",
    "靭帯",
    "半月板",
    "軟骨",
    "脳卒中",
    "片麻痺",
    "脊髄損傷",
    "栄養",
    "検査値",
    "ガイドライン",
    "文献",
    "症例",
    "介入",
    "トレーニング",
    "ストレッチ",
    "装具",
    "電気刺激",
    "スプリント",
    "モビライゼーション",
    "免荷",
    "荷重",
    "離床",
    "肉離れ",
    "捻挫",
    "拘縮",
    "凍結肩",
    "オスグッド",
    "シンスプリント",
    "腰痛",
    "ヘルニア",
    # English medical & PT domain
    "physical therapy",
    "physiotherapy",
    "rehab",
    "rehabilitation",
    "orthop",
    "musculoskeletal",
    "clinical",
    "patient",
    "gait",
    "balance",
    "postur",
    "trunk",
    "spine",
    "spinal",
    "cervical",
    "lumbar",
    "thoracic",
    "shoulder",
    "knee",
    "hip",
    "ankle",
    "elbow",
    "wrist",
    "fracture",
    "tendon",
    "tendinopathy",
    "ligament",
    "meniscus",
    "arthroplast",
    "tka",
    "tha",
    "acl",
    "stroke",
    "myelopath",
    "radiculopath",
    "emg",
    "electromyograph",
    "biomechanic",
    "kinematic",
    "guideline",
    "systematic review",
    "meta-analysis",
    "randomized",
    "rct",
    "pubmed",
    "pmc",
    "jospt",
    "apta",
    "mcid",
    "mdc",
    "cut-off",
    "cutoff",
    "fist",
    "tis",
    "bbs",
    "tug",
    "oss",
    "joa",
    "mjoa",
    "nurick",
    "sitting",
    "standing",
    "walking",
    "muscle",
    "joint",
    "pain",
)

# Generic PT words that must NOT trigger false-positive overlap between distinct clinical conditions
GENERIC_PT_STOPWORDS = {
    "理学療法",
    "理学療法士",
    "若手",
    "新人",
    "中堅",
    "評価",
    "基本",
    "臨床",
    "臨床推論",
    "臨床判断",
    "治療",
    "アプローチ",
    "介入",
    "リハビリ",
    "リハビリテーション",
    "リハ",
    "運動",
    "運動療法",
    "運動器",
    "運動器疾患",
    "整形",
    "整形術後",
    "脊椎",
    "脊椎疾患",
    "神経",
    "筋力",
    "筋力低下",
    "筋活動",
    "可動域",
    "関節",
    "関節可動域",
    "歩行",
    "歩行評価",
    "歩行分析",
    "動作",
    "動作観察",
    "動作分析",
    "基本動作",
    "基本動作分析",
    "姿勢",
    "姿勢制御",
    "疼痛",
    "痛み",
    "バランス",
    "バランス評価",
    "バランス能力",
    "転倒",
    "転倒リスク",
    "指導",
    "視点",
    "考え方",
    "実践",
    "実践編",
    "実践指針",
    "方法",
    "機能",
    "機能評価",
    "機能仮説",
    "患者",
    "術後",
    "保存療法",
    "改善",
    "予防",
    "効果",
    "研究",
    "文献",
    "ガイドライン",
    "エビデンス",
    "測定",
    "測定方法",
    "解釈",
    "基準",
    "限界",
    "無料",
    "有料",
    "下書き",
    "公開済み",
    "まとめ",
    "確認",
    "原因",
    "負荷",
    "負荷設定",
    "負荷調整",
    "再評価",
    "安全管理",
    "悪化徴候",
    "身体所見",
    "画像",
    "検査値",
    "読み方",
    "結果",
    "問題",
    "問題点",
    "整理",
    "具体",
    "具体的",
    "段階",
    "対象",
    "制限",
    "制限因子",
    "早期",
    "重要",
    "活用",
    "作成",
    "最新",
    "旧版",
    "構成",
    "区切り線",
    "移動",
    "体幹",
    "体幹機能",
    "骨盤",
    "骨盤動態",
    "股関節",
    "膝関節",
    "足関節",
    "肩関節",
    "肘関節",
    "手関節",
    "腰椎",
    "頚椎",
    "胸椎",
    "下肢",
    "上肢",
    "筋肉",
    "中殿筋",
    "大腿四頭筋",
    "pt",
    "adl",
    "rom",
    "mmt",
    "nrs",
    "qol",
    "mdc",
    "mcid",
    "rct",
    "cpg",
    "emg",
    "cop",
    "grf",
    "jospt",
    "apta",
    "pdf",
    "pmc",
    "mdpi",
    "html",
    "http",
    "https",
}

MUSCULOSKELETAL_BOOST_TERMS = (
    "運動器",
    "肩",
    "膝",
    "股関節",
    "足関節",
    "足底",
    "アキレス",
    "肘",
    "手関節",
    "手根管",
    "腰",
    "頚椎",
    "骨折",
    "捻挫",
    "腱板",
    "腱障害",
    "半月板",
    "acl",
    "pfps",
    "gtps",
    "fai",
    "mtss",
    "ハムストリングス",
    "オスグッド",
    "肉離れ",
    "凍結肩",
    "orthop",
    "musculoskeletal",
    "tendinopathy",
    "shoulder",
    "knee",
    "ankle",
    "hip",
    "lumbar",
    "cervical",
    "fracture",
    "ligament",
    "meniscus",
)

# Slot-specific theme scoring keywords for Morning (assessment pitfalls / misconception fixes / 1 action)
# vs Noon (evidence-based treatment approaches / exercise therapy / clinical decision criteria)
MORNING_THEME_KEYWORDS = (
    "評価",
    "落とし穴",
    "勘違い",
    "見落とし",
    "限界",
    "鑑別",
    "テスト",
    "検査",
    "測定",
    "徴候",
    "スクリーニング",
    "クラスター",
    "採点",
    "条件",
    "主観",
    "判定",
    "解釈",
    "確認",
    "wblt",
    "slr",
    "wainner",
    "askling",
    "crps",
    "pain-free grip",
    "codman",
    "振り子",
)

NOON_THEME_KEYWORDS = (
    "治療",
    "アプローチ",
    "運動療法",
    "トレーニング",
    "筋トレ",
    "筋力",
    "強化",
    "負荷",
    "遠心性",
    "高負荷",
    "ストレッチ",
    "スプリント",
    "介入",
    "調整",
    "基準",
    "判断軸",
    "復帰",
    "rts",
    "層別化",
    "圧迫回避",
    "動作修正",
    "協調",
    "バランス訓練",
    "保存",
    "刺激性",
    "windlass",
    "1rm",
    "１ｒｍ",
)

MAX_NOON_WEIGHTED_LEN = MAX_X_POST_WEIGHTED_LEN  # 260 = 全角130文字以内（X無料版上限280ウェイトに安全マージン確保）

SLOT_PROMPT_DIRECTIVES: dict[str, str] = {
    "next_morning": X_POST_MORNING_RULES,
    "next_noon": X_POST_NOON_RULES,
}


@dataclass
class NoonCandidate:
    source_id: str
    origin: str  # "nlm" | "nlm_spinoff" | "knowledge_base" | "drafts_nlm_export"
    topic: str
    domain: str = "運動器"
    keywords: list[str] = field(default_factory=list)
    reference: str = ""
    summary: str = ""
    post: str = ""
    notebook_id: str | None = None
    notebook_title: str | None = None
    parent_theme: str = ""


@dataclass
class NoonResult:
    candidate: NoonCandidate
    post: str
    cycle: int
    was_reset: bool
    source_origin_label: str
    generation_method: str
    slot: str = "next_noon"
    layout_id: str = ""
    visual_motif: str = ""
    palette_id: str = ""
    card_file: str = ""
    flow_recommendation: GoogleFlowRecommendation | None = None


# ---------------------------------------------------------------------------
# Text normalization & X length / validation / auto-trimming helpers
# ---------------------------------------------------------------------------

META_OPENER_PATTERNS = [
    re.compile(r"^(?:はい、?|承知しました[。！]?\s*)"),
    re.compile(r"^(?:提供された|投入された|この)?(?:ソース|文献|資料|ノートブック|ノート)(?:に基づき|をもとに|によると|では|から)[^。\n]*[。：:]\s*"),
    re.compile(r"^(?:以下(?:に|は|が))[^。\n]*(?:投稿文|ポスト|解説文|まとめ)[^。\n]*[。：:]\s*"),
    re.compile(r"^【(?:翌朝用|翌日昼用|朝用|昼用|夜用|X投稿|投稿案|投稿本文|回答|出力)[^】]{0,24}】\s*"),
]

# Meta phrases that NotebookLM occasionally emits referencing itself ("このノート", "ノートブック")
NLM_META_REPLACEMENTS = [
    (re.compile(r"このノートブック(?:内)?(?:の|では|によると)(?:文献|研究|資料)"), "文献"),
    (re.compile(r"このノート(?:内)?(?:の|では|によると)(?:文献|研究|資料)"), "文献"),
    (re.compile(r"ノートブック(?:内)?(?:の|に|から)(?:文献|研究|資料)"), "文献"),
    (re.compile(r"ノート内(?:の|に|から)(?:文献|研究|資料)"), "文献"),
    (re.compile(r"このノートブック(?:内)?(?:の|では|によると)"), "文献では"),
    (re.compile(r"このノート(?:内)?(?:の|では|によると)"), "文献では"),
    (re.compile(r"ノートブック(?:内)?(?:の|に|から)"), "文献の"),
    (re.compile(r"ノート内(?:の|に|から)"), "文献の"),
]


def normalize_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").strip()


def clean_generated_post(raw: str) -> str:
    text = (raw or "").strip()
    # Remove fenced code blocks if LLM wrapped response
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    # Strip surrounding quotes
    if len(text) >= 2 and text[0] in ('"', "'", "「") and text[-1] in ('"', "'", "」"):
        text = text[1:-1].strip()
    # Remove NotebookLM inline citations like [1], [2, 3], [1-4]
    text = re.sub(r"\s*\[\d+(?:\s*[-,、]\s*\d+)*\]", "", text)
    # Remove markdown bold/italic/heading markers
    text = text.replace("**", "").replace("__", "")
    text = re.sub(r"(?m)^#+\s*", "", text)
    # Remove accidental NotebookLM meta-openers
    for _ in range(3):
        before = text
        for pat in META_OPENER_PATTERNS:
            text = pat.sub("", text).strip()
        if text == before:
            break
    # Neutralize accidental NotebookLM self-references ("このノートでは", "ノートブック内")
    for pat, repl in NLM_META_REPLACEMENTS:
        text = pat.sub(repl, text)
    # Collapse excessive blank lines while preserving intentional single blank lines (\n\n)
    lines = [line.strip() for line in text.splitlines()]
    normalized: list[str] = []
    prev_blank = False
    for ln in lines:
        if not ln:
            if normalized and not prev_blank:
                normalized.append("")
            prev_blank = True
        else:
            normalized.append(ln)
            prev_blank = False
    return normalize_post_punctuation("\n".join(normalized).strip())


def has_refusal_phrase(text: str) -> list[str]:
    lower = normalize_text(text).lower()
    hits = [p for p in FORBIDDEN_REFUSAL_PHRASES if p.lower() in lower]
    return hits


def check_medical_pt_relevance(
    *,
    notebook_title: str = "",
    source_title: str = "",
    summary: str = "",
    domain: str = "",
) -> tuple[bool, str]:
    """
    Ensure a NotebookLM notebook/source is actually related to physical therapy / medicine /
    rehabilitation and NOT a personal/untitled note (e.g., credit cards, finance, pasted text).
    """
    nb_norm = normalize_text(notebook_title).lower()
    src_norm = normalize_text(source_title).lower()
    combined = normalize_text(f"{notebook_title} {source_title} {summary}").lower()

    # 1. Explicit personal / non-medical blocklist (checked on notebook title, source title, and summary)
    for term in NON_MEDICAL_BLOCK_TERMS:
        if term in combined:
            return False, f"医療・理学療法以外の私用キーワード検出: {term}"

    # 2. Reject default/placeholder titles like "テキストを貼り付けました" / "無題のノートブック"
    nb_is_default = nb_norm in DEFAULT_UNTITLED_TITLES
    src_is_default = src_norm in DEFAULT_UNTITLED_TITLES
    if nb_is_default and not any(kw in src_norm for kw in MEDICAL_PT_KEYWORDS):
        return False, f"デフォルト名のノートブック（{notebook_title}）かつ医療関連語なし"
    if src_is_default and not any(kw in nb_norm for kw in MEDICAL_PT_KEYWORDS):
        return False, f"デフォルト名のソース（{source_title}）かつノートブック名に医療関連語なし"

    # 3. Require at least one medical / PT / clinical keyword in notebook title, source title, or summary
    #    (Note: intentionally ignore generic domain label like "運動器・NotebookLM文献" so personal notes can't sneak in)
    if not any(kw in combined for kw in MEDICAL_PT_KEYWORDS):
        # Allow curated static KB entries whose domain explicitly starts with "運動器" and have a real clinical topic
        if domain.startswith("運動器・") and "notebooklm" not in domain.lower() and not src_is_default:
            return True, ""
        return False, "理学療法・リハビリ・運動器・評価・治療・臨床等の医療関連キーワードなし"

    return True, ""


def is_excluded_by_history(
    *,
    source_id: str = "",
    notebook_id: str | None = None,
    title: str = "",
    notebook_title: str | None = None,
    history_state: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    if not history_state:
        return False, ""
    excl_sids = set(history_state.get("excluded_source_ids", []))
    if source_id and source_id in excl_sids:
        return True, f"除外リスト登録済みsource_id: {source_id}"
    excl_nids = set(history_state.get("excluded_notebook_ids", []))
    if notebook_id and notebook_id in excl_nids:
        return True, f"除外リスト登録済みnotebook_id: {notebook_id}"
    excl_titles = {normalize_text(t).lower() for t in history_state.get("excluded_titles", []) if t}
    if title and normalize_text(title).lower() in excl_titles:
        return True, f"除外リスト登録済みタイトル: {title}"
    if notebook_title and normalize_text(notebook_title).lower() in excl_titles:
        return True, f"除外リスト登録済みノートブック名: {notebook_title}"
    return False, ""


def validate_noon_post(
    text: str,
    max_weighted_len: int = MAX_NOON_WEIGHTED_LEN,
    *,
    layout_id: str = "",
    slot: str = "",
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    cleaned = text.strip()
    if not cleaned:
        return False, ["投稿本文が空です"]

    wlen = x_weighted_length(cleaned)
    if wlen < 40:
        errors.append(f"本文が短すぎます（weighted={wlen}）")
    if wlen > max_weighted_len:
        errors.append(
            f"X文字数上限超過（weighted={wlen} > {max_weighted_len} / "
            f"X無料版上限{X_FREE_PLAN_MAX_WEIGHTED_LEN}・目標115〜130字）"
        )

    for pat in URL_PATTERNS:
        if pat.search(cleaned):
            errors.append(f"禁止URLパターン検出: {pat.pattern}")

    lower = cleaned.lower()
    for phrase in FORBIDDEN_CTA_PHRASES:
        if phrase in ("note", "url"):
            # Match standalone ASCII token (avoid false positives like 'Spurling' or 'denote')
            if re.search(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", lower):
                errors.append(f"禁止誘導語検出: {phrase}")
        elif phrase in lower:
            errors.append(f"禁止誘導語検出: {phrase}")

    for refusal in has_refusal_phrase(cleaned):
        errors.append(f"拒否・エラー文言検出: {refusal}")

    for kw in EXPERIENCE_LEVEL_TERMS:
        if kw in cleaned:
            errors.append(f"経験年数を限定する表記検出: {kw}")
    if EXPERIENCE_YEAR_RE.search(cleaned):
        errors.append("経験年数を限定する表記検出: 〇年目")

    for directive in FORBIDDEN_DIRECTIVE_PHRASES:
        if directive in cleaned:
            errors.append(f"指示的・指導的な言い回し検出: {directive}")

    for acad in FORBIDDEN_ACADEMIC_ENDINGS:
        if acad in cleaned:
            errors.append(f"論文調の硬い文末を検出: {acad}")

    non_empty_lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    if non_empty_lines:
        first_ln = non_empty_lines[0]
        if first_ln.startswith("【"):
            errors.append("冒頭に機械的な【見出し】括弧を置かないでください（具体的な現場場面や違和感から自然に入ってください）")
        if re.search(r"(?:していませんか|いませんか[？?]?)$", first_ln):
            errors.append("導入行に禁止フック『〜していませんか？』を検出")
        if re.search(r"ケースがあります[。.]?$", first_ln):
            errors.append("導入行に禁止フック『〜ケースがあります』を検出")

    # Forbid mechanical template phrases across all slots
    if re.search(r"(?:^|\n)\s*(?:NG|OK)\s*[:：]", cleaned, re.IGNORECASE):
        errors.append("機械的な『NG：〜 / OK：〜』形式は禁止です（自然な文章で語ってください）")
    for tpl_phrase in ("カンペに👇", "カンペに", "保存推奨", "明日の評価前に1回だけ確認を👇"):
        if tpl_phrase in cleaned:
            errors.append(f"機械的な定型CTAを検出しました（{tpl_phrase}）。自然なひとことで締めてください")

    if slot == "next_noon":
        for img_ref in ("下の図解", "図解にまとめ", "図解参照", "図解をチェック"):
            if img_ref in cleaned:
                errors.append(f"昼枠はテキストのみ（画像なし）のため図解への言及（{img_ref}）は禁止です")

    if _has_repeated_ya_particle(cleaned):
        errors.append("箇条書き等で助詞「や」が連続しています（中黒「・」や読点「、」を使ってください）")

    cn_hits = find_simplified_chinese(cleaned)
    if cn_hits:
        errors.append(f"簡体字または文字化けを検出しました（日本の常用漢字を使用してください）: {''.join(cn_hits)}")

    if has_mixed_tone(cleaned):
        errors.append("1投稿内で「です・ます調」と「だ・である調」が混在しています（文体を統一してください）")

    stiff_hits = find_stiff_phrases(cleaned)
    if stiff_hits:
        errors.append(f"硬い直訳調の表現を検出: {', '.join(stiff_hits)}")

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Deduplication against past_articles.md & note-themes.txt
# ---------------------------------------------------------------------------

def _extract_tokens(text: str) -> set[str]:
    norm = normalize_text(text)
    tokens: set[str] = set()

    # 1. Alphanumeric clinical acronyms / terms (len >= 2)
    for m in re.findall(r"[A-Za-z][A-Za-z0-9-]{1,}", norm):
        low = m.lower()
        if low not in GENERIC_PT_STOPWORDS and len(low) >= 2:
            tokens.add(low)

    # 2. Japanese Kanji / Katakana runs (len >= 2)
    for m in re.findall(r"[\u4E00-\u9FFF\u30A1-\u30FAー]{2,}", norm):
        if m in GENERIC_PT_STOPWORDS:
            continue
        # Strip common generic suffixes when checking root disease/test term
        cleaned = m
        for suffix in ("術後リハ", "術後", "評価", "臨床推論", "実践編", "運動療法", "アプローチ", "の基本", "の限界"):
            if cleaned.endswith(suffix) and len(cleaned) - len(suffix) >= 2:
                sub = cleaned[: -len(suffix)]
                if sub not in GENERIC_PT_STOPWORDS:
                    tokens.add(sub)
        if cleaned not in GENERIC_PT_STOPWORDS and len(cleaned) >= 2:
            tokens.add(cleaned)

    return tokens


def _char_trigrams(text: str) -> set[str]:
    s = re.sub(r"[\s\|｜・、。！？「」『』（）()【】\[\]:：/／\-－_]+", "", normalize_text(text).lower())
    if len(s) < 3:
        return {s} if s else set()
    return {s[i : i + 3] for i in range(len(s) - 2)}


def extract_existing_note_context(
    past_articles_path: Path,
    note_themes_path: Path,
) -> dict[str, Any]:
    """Extract existing note titles, categories, and topic tokens from past_articles.md and note-themes.txt."""
    entries: list[dict[str, Any]] = []

    if past_articles_path.exists():
        content = past_articles_path.read_text(encoding="utf-8")
        for line in content.splitlines():
            stripped = line.strip()
            # Table row in past_articles.md:
            # | No. | `key` | status | free/paid | theme_category | title |
            if stripped.startswith("|") and "`n" in stripped:
                cols = [c.strip() for c in stripped.strip("|").split("|")]
                if len(cols) >= 6:
                    category = cols[4]
                    title = cols[5]
                    combined = f"{category} {title}"
                    entries.append(
                        {
                            "source": "past_articles.md",
                            "label": title,
                            "category": category,
                            "tokens": _extract_tokens(combined),
                            "trigrams": _char_trigrams(title),
                        }
                    )
            elif stripped.startswith("### "):
                heading = re.sub(r"^###\s*\d+\.\s*", "", stripped).strip()
                if heading:
                    entries.append(
                        {
                            "source": "past_articles.md",
                            "label": heading,
                            "category": "",
                            "tokens": _extract_tokens(heading),
                            "trigrams": _char_trigrams(heading),
                        }
                    )

    if note_themes_path.exists():
        for raw_line in note_themes_path.read_text(encoding="utf-8").splitlines():
            theme = DONE_PREFIX_RE.sub("", raw_line.strip()).strip()
            if not theme or theme.startswith("#"):
                continue
            entries.append(
                {
                    "source": "note-themes.txt",
                    "label": theme,
                    "category": theme,
                    "tokens": _extract_tokens(theme),
                    "trigrams": _char_trigrams(theme),
                }
            )

    # Deduplicate entries by label
    seen_labels: set[str] = set()
    unique_entries: list[dict[str, Any]] = []
    for e in entries:
        if e["label"] not in seen_labels:
            seen_labels.add(e["label"])
            unique_entries.append(e)

    # Specific disease / clinical assessment anchor terms derived dynamically from existing entries
    all_tokens: set[str] = set()
    for e in unique_entries:
        all_tokens.update(e["tokens"])

    return {"entries": unique_entries, "all_tokens": all_tokens}


def _check_topic_overlap_against_entries(
    topic_text: str,
    keywords: list[str],
    entries: list[dict[str, Any]],
) -> tuple[bool, str]:
    cand_text = f"{topic_text} {' '.join(keywords)}"
    cand_tokens = _extract_tokens(cand_text)
    cand_norm_lower = normalize_text(cand_text).lower()
    cand_trigrams = _char_trigrams(topic_text)

    # Strong distinct disease/scale tokens where even 1 exact match indicates topic overlap
    # (e.g. TKA, BBS, TUG, LSS, CSM, 変形性膝関節症, 腰椎圧迫骨折, 片脚立位, etc.)
    for entry in entries:
        shared = cand_tokens & entry["tokens"]
        if not shared:
            # Also check substring containment for long specific Japanese terms (>= 4 chars)
            for tok in entry["tokens"]:
                if len(tok) >= 4 and tok in cand_norm_lower:
                    shared.add(tok)

        if shared:
            # Distinguish strong specific concepts (length >= 3 or known acronym) vs weak single short words
            strong_shared = [
                t
                for t in shared
                if len(t) >= 4
                or t in {"tka", "lss", "csm", "bbs", "tug", "alb", "crp", "hb", "glim", "tis", "fist", "oss", "膝oa", "貧血", "栄養", "座位", "起立"}
            ]
            if strong_shared or len(shared) >= 2:
                return True, f"{entry['source']}『{entry['label'][:40]}』と重複（一致語: {', '.join(sorted(strong_shared or shared))}）"

        # Character trigram similarity check on topic vs existing note title
        if cand_trigrams and entry["trigrams"]:
            inter = len(cand_trigrams & entry["trigrams"])
            min_len = min(len(cand_trigrams), len(entry["trigrams"]))
            if min_len >= 6 and (inter / min_len) >= 0.45:
                return True, f"{entry['source']}『{entry['label'][:40]}』とトピック類似（重複率 {inter/min_len:.0%}）"

    return False, ""


def is_overlapping_with_existing_notes(
    candidate: NoonCandidate,
    existing_ctx: dict[str, Any],
) -> tuple[bool, str]:
    # Spin-off entries are explicitly extracted as distinct sub-angle clinical pearls
    # from a note article's primary literature notebook. Only exclude them if their
    # sub-topic title itself is practically identical to an existing note title.
    if candidate.origin == "nlm_spinoff":
        cand_tri = _char_trigrams(candidate.topic)
        for entry in existing_ctx.get("entries", []):
            if normalize_text(candidate.topic).lower() == normalize_text(entry["label"]).lower():
                return True, f"{entry['source']}『{entry['label'][:40]}』と完全一致"
            if cand_tri and entry["trigrams"]:
                inter = len(cand_tri & entry["trigrams"])
                min_len = min(len(cand_tri), len(entry["trigrams"]))
                if min_len >= 8 and (inter / min_len) >= 0.70:
                    return True, f"{entry['source']}『{entry['label'][:40]}』とトピック酷似（{inter/min_len:.0%}）"
        return False, ""

    check_text = candidate.topic
    if candidate.notebook_title and candidate.origin != "knowledge_base":
        check_text = f"{candidate.notebook_title} {candidate.topic}"
    return _check_topic_overlap_against_entries(
        check_text,
        candidate.keywords,
        existing_ctx.get("entries", []),
    )


def is_used_in_current_cycle(
    candidate: NoonCandidate,
    history_state: dict[str, Any],
) -> tuple[bool, str]:
    used_ids = set(history_state.get("used_source_ids", []))
    if candidate.source_id in used_ids:
        return True, f"今周回で使用済みsource_id: {candidate.source_id}"

    used_topics = history_state.get("used_topics", [])
    cand_norm = normalize_text(candidate.topic).lower()
    cand_trigrams = _char_trigrams(candidate.topic)
    for ut in used_topics:
        ut_norm = normalize_text(ut).lower()
        if cand_norm == ut_norm:
            return True, f"今周回で使用済みトピック: {ut}"
        ut_tri = _char_trigrams(ut)
        if cand_trigrams and ut_tri:
            inter = len(cand_trigrams & ut_tri)
            min_len = min(len(cand_trigrams), len(ut_tri))
            if min_len >= 6 and (inter / min_len) >= 0.65:
                return True, f"今周回で使用済み類似トピック: {ut}"

    return False, ""


# ---------------------------------------------------------------------------
# Knowledge Base Markdown Parser (`knowledge/*.md`)
# ---------------------------------------------------------------------------

def parse_knowledge_markdown(md_path: Path) -> list[NoonCandidate]:
    """Parse structured Markdown knowledge base entries."""
    if not md_path.exists():
        return []

    text = md_path.read_text(encoding="utf-8")
    sections = re.split(r"(?m)^##\s+", text)
    candidates: list[NoonCandidate] = []

    for sec in sections[1:]:
        lines = sec.splitlines()
        if not lines:
            continue
        heading = lines[0].strip()
        meta: dict[str, str] = {}
        post_lines: list[str] = []
        in_post_block = False

        for line in lines[1:]:
            if in_post_block:
                if line.startswith("  ") or line.startswith("\t"):
                    post_lines.append(line.strip())
                    continue
                elif line.strip() == "":
                    if post_lines:
                        post_lines.append("")
                    continue
                else:
                    in_post_block = False

            m = re.match(r"^\s*-\s*([a-zA-Z0-9_]+)\s*:\s*(.*)$", line)
            if m:
                k = m.group(1).strip().lower()
                v = m.group(2).strip()
                if k == "post" and v in ("|", ">", "|-", ">-"):
                    in_post_block = True
                    post_lines = []
                else:
                    meta[k] = v

        # Extract [source_id] from heading if not explicit in bullets
        id_match = re.match(r"^\[([^\]]+)\]\s*(.*)$", heading)
        heading_id = id_match.group(1).strip() if id_match else ""
        heading_title = id_match.group(2).strip() if id_match else heading

        source_id = meta.get("source_id") or heading_id
        topic = meta.get("topic") or heading_title
        if not source_id or not topic:
            continue

        keywords = [kw.strip() for kw in re.split(r"[,、/]", meta.get("keywords", "")) if kw.strip()]
        post_text = "\n".join(post_lines).strip() if post_lines else meta.get("post", "").strip()

        candidates.append(
            NoonCandidate(
                source_id=source_id,
                origin=meta.get("origin") or "knowledge_base",
                topic=topic,
                domain=meta.get("domain") or "運動器",
                keywords=keywords,
                reference=meta.get("reference", ""),
                summary=meta.get("summary", ""),
                post=post_text,
                notebook_id=meta.get("notebook_id") or None,
                notebook_title=meta.get("notebook_title") or None,
                parent_theme=meta.get("parent_theme", ""),
            )
        )

    return candidates


def load_repository_candidates(base_dir: Path) -> list[NoonCandidate]:
    """Load candidates from `knowledge/*.md` (nlm exports prioritized) and non-overlapping `drafts/`."""
    candidates: list[NoonCandidate] = []
    seen_ids: set[str] = set()

    kb_dir = base_dir / "knowledge"
    if kb_dir.exists():
        # Prioritize nlm_exported_kb.md before static noon_clinical_kb.md
        md_files = sorted(
            kb_dir.glob("*.md"),
            key=lambda p: (0 if "nlm" in p.name.lower() else 1, p.name),
        )
        for md_file in md_files:
            for c in parse_knowledge_markdown(md_file):
                if c.source_id not in seen_ids:
                    seen_ids.add(c.source_id)
                    candidates.append(c)

    # Also inspect NotebookLM exports saved inside drafts/*/notebooklm_sources.txt
    drafts_dir = base_dir / "drafts"
    if drafts_dir.exists():
        for meta_file in sorted(drafts_dir.glob("*/notebooklm_meta.json")):
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            nb_id = meta.get("notebook_id")
            nb_title = meta.get("notebook_title") or meta.get("theme") or meta_file.parent.name
            sources_file = meta_file.parent / "notebooklm_sources.txt"
            summary_file = meta_file.parent / "notebooklm_summary.md"
            summary_excerpt = ""
            if summary_file.exists():
                raw_sum = summary_file.read_text(encoding="utf-8")
                # Extract answer field if JSON embedded
                m_ans = re.search(r'"answer"\s*:\s*"((?:\\.|[^"\\])*)"', raw_sum)
                if m_ans:
                    try:
                        summary_excerpt = json.loads(f'"{m_ans.group(1)}"')[:2500]
                    except Exception:
                        summary_excerpt = raw_sum[:2500]
                else:
                    summary_excerpt = raw_sum[:2500]

            if sources_file.exists():
                try:
                    sources_data = json.loads(sources_file.read_text(encoding="utf-8"))
                except Exception:
                    sources_data = []
                if isinstance(sources_data, list):
                    for src in sources_data:
                        if not isinstance(src, dict):
                            continue
                        sid = str(src.get("id") or "").strip()
                        stitle = str(src.get("title") or "").strip()
                        if not sid or not stitle or sid in seen_ids:
                            continue
                        if src.get("status") not in (None, 2):
                            continue
                        seen_ids.add(sid)
                        candidates.append(
                            NoonCandidate(
                                source_id=sid,
                                origin="drafts_nlm_export",
                                topic=stitle,
                                domain="NotebookLM文献",
                                keywords=[],
                                reference=stitle,
                                summary=summary_excerpt,
                                post="",
                                notebook_id=nb_id,
                                notebook_title=nb_title,
                            )
                        )

    return candidates


# ---------------------------------------------------------------------------
# Live `nlm` CLI Integration
# ---------------------------------------------------------------------------

def find_nlm_binary() -> str | None:
    found = shutil.which("nlm")
    if found:
        return found
    for extra in (
        Path.home() / ".local" / "bin" / "nlm",
        Path("/opt/homebrew/bin/nlm"),
        Path("/usr/local/bin/nlm"),
    ):
        try:
            if extra.exists() and os.access(extra, os.X_OK):
                return str(extra)
        except OSError:
            continue
    return None


def check_nlm_auth(nlm_bin: str) -> bool:
    try:
        res = subprocess.run(
            [nlm_bin, "login", "--check"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if res.returncode == 0:
            return True
        refresh = subprocess.run(
            [nlm_bin, "auth", "refresh"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return refresh.returncode == 0
    except Exception:
        return False


def _parse_nlm_json_or_lines(stdout: str) -> Any:
    raw = stdout.strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Try finding JSON array/object inside mixed output
    for open_ch, close_ch in (("[", "]"), ("{", "}")):
        start = raw.find(open_ch)
        end = raw.rfind(close_ch)
        if start != -1 and end > start:
            try:
                return json.loads(raw[start : end + 1])
            except json.JSONDecodeError:
                continue
    return None


def list_nlm_notebooks(nlm_bin: str) -> list[dict[str, str]]:
    """Return list of {'id': uuid, 'title': title} from nlm CLI."""
    pinned = os.environ.get("NLM_NOTEBOOK_ID", "").strip()
    if pinned:
        return [
            {"id": nid.strip(), "title": f"Pinned Notebook ({nid.strip()[:8]})"}
            for nid in pinned.split(",")
            if nid.strip()
        ]

    for cmd in ([nlm_bin, "notebook", "list", "--json"], [nlm_bin, "notebook", "list"]):
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if res.returncode != 0:
                continue
            parsed = _parse_nlm_json_or_lines(res.stdout)
            if isinstance(parsed, list):
                out = []
                for item in parsed:
                    if isinstance(item, dict) and item.get("id"):
                        out.append(
                            {
                                "id": str(item["id"]),
                                "title": str(item.get("title") or item.get("name") or ""),
                            }
                        )
                if out:
                    return out
            # Fallback regex extraction from table text
            out = []
            seen: set[str] = set()
            for line in res.stdout.splitlines():
                m = UUID_RE.search(line)
                if m and m.group(0) not in seen:
                    uid = m.group(0)
                    seen.add(uid)
                    title = line.replace(uid, "").strip(" |-\t")
                    out.append({"id": uid, "title": title})
            if out:
                return out
        except Exception:
            continue
    return []


def fetch_live_nlm_candidates(
    nlm_bin: str,
    existing_ctx: dict[str, Any],
    max_notebooks: int = 12,
    *,
    allow_overlap_notebooks: bool = False,
    history_state: dict[str, Any] | None = None,
) -> list[NoonCandidate]:
    """Query `nlm` CLI for sources across authenticated NotebookLM notebooks."""
    notebooks = list_nlm_notebooks(nlm_bin)
    candidates: list[NoonCandidate] = []
    seen_ids: set[str] = set()

    for nb in notebooks[:max_notebooks]:
        nb_id = nb["id"]
        nb_title = nb.get("title", "")

        # 1. Check explicit exclusion list (excluded_notebook_ids / excluded_titles)
        excl, excl_reason = is_excluded_by_history(
            notebook_id=nb_id,
            notebook_title=nb_title,
            history_state=history_state,
        )
        if excl:
            print(f"[noon][nlm] Skip notebook '{nb_title}' ({nb_id[:8]}): {excl_reason}")
            continue

        # 2. Check medical/PT relevance of notebook title (skip personal/default notebooks immediately)
        if nb_title and not nb_title.startswith("Pinned Notebook ("):
            is_rel, rel_reason = check_medical_pt_relevance(notebook_title=nb_title)
            if not is_rel:
                print(f"[noon][nlm] Skip non-medical notebook '{nb_title}' ({nb_id[:8]}): {rel_reason}")
                continue

        # 3. Skip entire notebook if its title explicitly matches an existing note article theme
        # (unless allow_overlap_notebooks=True for spin-off extraction from a newly drafted article's notebook)
        if nb_title and not allow_overlap_notebooks:
            overlaps, reason = _check_topic_overlap_against_entries(
                nb_title, [], existing_ctx.get("entries", [])
            )
            if overlaps:
                print(f"[noon][nlm] Skip notebook '{nb_title}' ({nb_id[:8]}): {reason}")
                continue

        try:
            res = subprocess.run(
                [nlm_bin, "source", "list", nb_id],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if res.returncode != 0:
                continue
            parsed = _parse_nlm_json_or_lines(res.stdout)
            if isinstance(parsed, list):
                for src in parsed:
                    if not isinstance(src, dict):
                        continue
                    sid = str(src.get("id") or "").strip()
                    stitle = str(src.get("title") or "").strip()
                    if not sid or not stitle or sid in seen_ids:
                        continue
                    if src.get("status") not in (None, 2):
                        continue
                    excl_src, excl_src_reason = is_excluded_by_history(
                        source_id=sid,
                        notebook_id=nb_id,
                        title=stitle,
                        notebook_title=nb_title,
                        history_state=history_state,
                    )
                    if excl_src:
                        print(f"[noon][nlm] Skip source '{stitle}' ({sid[:8]}): {excl_src_reason}")
                        continue
                    is_src_rel, src_rel_reason = check_medical_pt_relevance(
                        notebook_title=nb_title if not nb_title.startswith("Pinned Notebook (") else "",
                        source_title=stitle,
                    )
                    if not is_src_rel:
                        print(f"[noon][nlm] Skip non-medical source '{stitle}' ({sid[:8]}): {src_rel_reason}")
                        continue
                    seen_ids.add(sid)
                    candidates.append(
                        NoonCandidate(
                            source_id=sid,
                            origin="nlm",
                            topic=stitle,
                            domain="NotebookLM文献",
                            keywords=[],
                            reference=stitle,
                            summary="",
                            post="",
                            notebook_id=nb_id,
                            notebook_title=nb_title,
                        )
                    )
            time.sleep(0.5)
        except Exception as e:
            print(f"[noon][nlm] Warning listing sources for {nb_id}: {e}")
            continue

    return candidates


def _run_nlm_query(nlm_bin: str, notebook_id: str, prompt: str) -> str:
    res = subprocess.run(
        [nlm_bin, "notebook", "query", notebook_id, prompt],
        capture_output=True,
        text=True,
        timeout=90,
    )
    if res.returncode != 0:
        raise RuntimeError(f"nlm notebook query failed (code {res.returncode}): {res.stderr[:300]}")
    parsed = _parse_nlm_json_or_lines(res.stdout)
    if isinstance(parsed, dict) and parsed.get("answer"):
        return str(parsed["answer"])
    return res.stdout


def query_nlm_for_noon_post(
    nlm_bin: str,
    candidate: NoonCandidate,
    *,
    slot: str = "next_noon",
    avoid_theme: str = "",
    correction_feedback: str = "",
    previous_draft: str = "",
) -> str:
    """Use `nlm notebook query` to generate a strict standalone clinical X post from one source."""
    assert candidate.notebook_id is not None
    slot_directive = SLOT_PROMPT_DIRECTIVES.get(slot, SLOT_PROMPT_DIRECTIVES["next_noon"])
    spinoff_instruction = ""
    if avoid_theme:
        spinoff_instruction = (
            f"【重要：切り口の差別化】\n"
            f"- 元の記事テーマ『{avoid_theme}』そのものの要約や結論の繰り返しは禁止。\n"
            "- ソースの中に含まれる**別の臨床ポイント・評価のコツ・測定条件の注意点・鑑別の視点・負荷設定のワンポイント**を1つだけ独立して切り出すこと。\n\n"
        )

    retry_instruction = ""
    if correction_feedback:
        retry_instruction = (
            f"【前回のNG理由（必ず修正すること）】\n"
            f"- 理由: {correction_feedback}\n"
            f"- 前回出力:\n{previous_draft}\n"
            f"- 上記を必ず115〜130文字（X換算 230〜{MAX_NOON_WEIGHTED_LEN}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内・要点は削らず冗長な接続詞や重複表現を削って引き締める）、『note』『ノート』完全不使用、冒頭【見出し】・NG：/OK：・カンペに👇不使用で自然に書き直してください。\n\n"
        )

    prompt = (
        f"以下の特定ソース（文献名: {candidate.topic} / ID: {candidate.source_id}）の記載内容のみを根拠に、"
        "臨床現場の理学療法士がふと思った違和感・本音・経験則のトーンで、"
        "X（旧Twitter）単体で完結する投稿文を1つだけ作成してください。\n\n"
        f"{slot_directive}\n\n"
        f"{X_POST_HYBRID_STYLE_RULES}\n"
        f"{spinoff_instruction}"
        f"{retry_instruction}"
        "【厳守ルール（違反不可）】\n"
        f"1. 1行目（20〜30文字）は具体的な現場の場面や誤解から入り、2〜3行ごとに空行を入れて**115〜130文字（X換算 230〜{MAX_NOON_WEIGHTED_LEN}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内）**に収めること（要点は削らず、冗長な接続詞や重複表現を削って引き締めること）。\n"
        "2. 冒頭の『【〇〇：△△】』、中段の『NG：〜 / OK：〜』、末尾の『次の〇〇のカンペに👇』のような機械的テンプレは禁止。\n"
        "3. 『note』『ノート』『ノートブック』『記事』『リンク』『URL』『詳しくは』『続きは』『プロフ』『リプ欄』は理由を問わず絶対に使わないこと。\n"
        "4. 『このノートでは』『提供されたソースによると』『以下は〜』などの前置きは禁止。ソースに記載された事実・数値・基準のみを使い、捏造しないこと。\n"
        "5. 引用番号（[1]など）やMarkdown記号（**、#など）は出力せず、投稿本文のみを出力すること。\n"
        "6. 『若手』『新人』『初心者』『新卒』『中堅』『ベテラン』『10年目』『〇年目』など経験年数ラベルや指示口調・論文調は一切使わないこと。"
    )
    raw = _run_nlm_query(nlm_bin, candidate.notebook_id, prompt)
    return clean_generated_post(raw)


def query_nlm_for_spinoff_pair(
    nlm_bin: str,
    candidate: NoonCandidate,
    *,
    avoid_theme: str,
) -> tuple[str, str]:
    """
    Ask NotebookLM for a distinct sub-angle clinical pearl (both concise sub-topic title and X post)
    so it doesn't repeat the parent note article's main theme.
    """
    assert candidate.notebook_id is not None
    prompt = (
        f"以下の特定ソース（文献名: {candidate.topic} / ID: {candidate.source_id}）の記載内容のみを根拠に、"
        f"元の解説テーマ『{avoid_theme}』そのものではなく、文献内に含まれる**別の臨床ポイント・評価のコツ・測定時の注意点**を1つ切り出してください。\n\n"
        "必ず以下の2行フォーマットのみで出力してください（前置き・解説・Markdown記号・引用番号[1]は一切不要）：\n"
        "TOPIC: <元のテーマと重複しない具体的な臨床ポイント名（20〜35文字）>\n"
        f"POST: <X単体で完結する投稿本文（改行可、必ず115〜130文字・X換算 230〜{MAX_NOON_WEIGHTED_LEN}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内）>\n\n"
        f"{X_POST_HYBRID_STYLE_RULES}\n"
        "【絶対禁止ルール】\n"
        f"- POSTは必ず115〜130文字（X換算 230〜{MAX_NOON_WEIGHTED_LEN}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内）に厳守すること（要点は削らず冗長な接続詞や重複表現を削ること）。\n"
        "- 論文調の硬い文末（『〜不適切です』『〜示唆されています』『〜報告されています』『〜と考えられます』等）は禁止。対等な臨床家同士のトーンで書くこと。\n"
        "- 『note』『ノート』『ノートブック』『記事』『リンク』『URL』『詳しくは』『続きは』『プロフ』『リプ欄』は絶対に使わないこと。\n"
        "- 『提供されたソースでは』などの前置き禁止。『若手』『新人』『初心者』『中堅』『ベテラン』『1〜5年目』『〇年目』などの経験年数表記と、『〜してください』『〜しましょう』『〜すべきです』などの指示口調は一切使わないこと。"
    )
    raw = _run_nlm_query(nlm_bin, candidate.notebook_id, prompt)
    sub_topic = ""
    post_lines: list[str] = []
    in_post = False
    for line in raw.splitlines():
        s = line.strip()
        if not in_post and s.upper().startswith("TOPIC:"):
            sub_topic = clean_generated_post(s.split(":", 1)[1]).replace("\n", " ")
        elif s.upper().startswith("POST:"):
            in_post = True
            rest = s.split(":", 1)[1].strip()
            if rest:
                post_lines.append(rest)
        elif in_post:
            if s:
                post_lines.append(s)

    post_raw = "\n".join(post_lines).strip() if post_lines else raw
    post_clean = clean_generated_post(post_raw)
    if not sub_topic:
        first_line = post_clean.splitlines()[0] if post_clean else candidate.topic
        sub_topic = f"【臨床ポイント】{first_line[:32]}"
    return sub_topic, post_clean


# ---------------------------------------------------------------------------
# Optional LLM API Helper (Gemini / OpenAI, zero external dependencies)
# ---------------------------------------------------------------------------

def generate_clinical_post_and_card_via_llm(
    candidate: NoonCandidate,
    *,
    slot: str = "next_noon",
    avoid_layouts: list[str] | None = None,
    previous_post_preview: str = "",
    avoid_theme: str = "",
    generate_card: bool = True,
) -> tuple[str, dict[str, Any] | None] | None:
    """
    Generate a standalone clinical X post (115-130 JP chars / X free-plan <= 260/280w, human-tone, no URL/note)
    and, when `generate_card=True` (Morning slot), an independent structured 16:9 card JSON.
    For Noon slot (`generate_card=False`), generates text-only post with no card JSON.
    """
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not gemini_key and not openai_key:
        return None

    need_card = bool(generate_card and slot != "next_noon")
    slot_directive = SLOT_PROMPT_DIRECTIVES.get(slot, SLOT_PROMPT_DIRECTIVES["next_noon"])
    slot_pool = list(SLOT_ALLOWED_LAYOUTS.get(slot, VALID_LAYOUT_IDS)) if need_card else []
    clean_avoid = [lid for lid in (avoid_layouts or []) if lid in slot_pool]
    allowed_after_avoid = [lid for lid in slot_pool if lid not in set(clean_avoid)]
    if need_card and not allowed_after_avoid:
        clean_avoid = []
        allowed_after_avoid = slot_pool

    extra_note = ""
    if avoid_theme:
        extra_note += (
            f"\n※元のテーマ『{avoid_theme}』そのものの要約は避け、文献内の別の臨床ポイント・評価のコツを切り出すこと。\n"
        )
    if previous_post_preview:
        extra_note += f"\n※前回投稿（表現・切り口を変えて新しく作成すること）:\n{previous_post_preview}\n"

    if not need_card:
        # Text-only Noon post generation
        system_prompt = (
            "あなたは臨床現場で働く理学療法士として、X（旧Twitter）に自然な臨床の気づきを投稿します。\n"
            f"提供された一次文献・知見メモのみを根拠に、**図解なし・テキストのみ**の短文投稿（115〜130文字・X換算 230〜{MAX_NOON_WEIGHTED_LEN}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内）をJSONオブジェクトで生成してください。\n\n"
            f"{X_POST_COMMON_RULES}\n"
            f"{slot_directive}\n"
            "【追加厳守ルール】\n"
            "- 図解画像は添付しないため、『下の図解』『図解参照』等の画像言及は禁止。\n"
            "- 単体完結のため、『note』『ノート』『ノートブック』『記事』『リンク』『URL』『詳しくは』『続きは』『プロフ』『リプ欄』は絶対禁止。\n\n"
            "【出力JSON形式（このスキーマのみを返すこと）】\n"
            '{"post": "X投稿本文（2〜3行ごとに空行・改行は\\n）"}'
        )
        base_user_prompt = (
            f"時間帯スロット: {slot}（テキストのみ・画像なし）\n"
            f"トピック: {candidate.topic}\n"
            f"領域: {candidate.domain}\n"
            f"参考根拠: {candidate.reference or '一次文献ソース'}\n"
            f"知見メモ:\n{candidate.summary or candidate.post}\n"
            f"{extra_note}\n"
            f"上記のみを根拠に、115〜130文字（X換算 230〜{MAX_NOON_WEIGHTED_LEN}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内・要点は削らず冗長な接続詞や重複表現を削って引き締める）の自然な短文投稿をJSON（キー: post）で出力してください。"
        )
        feedback = ""
        for _attempt in range(4):
            prompt = (
                f"{base_user_prompt}\n\n【前回のバリデーションNG（すべて必ず修正して再生成すること）】\n{feedback}"
                if feedback
                else base_user_prompt
            )
            raw = _call_llm_text(system_prompt, prompt)
            if not raw:
                break
            parsed = _extract_json_object(raw)
            if not parsed or not str(parsed.get("post") or "").strip():
                feedback = "有効なJSONオブジェクト（キー: post）のみを返してください。"
                continue
            post_text = clean_generated_post(str(parsed.get("post") or ""))
            post_text = normalize_halfwidth_alnum(post_text)
            if x_weighted_length(post_text) > MAX_NOON_WEIGHTED_LEN:
                post_text = rewrite_post_to_x_limit(
                    post_text,
                    max_weighted_len=MAX_NOON_WEIGHTED_LEN,
                    is_night=False,
                    is_clinical_standalone=True,
                    seed_key=f"{slot}:{candidate.source_id}:{candidate.topic}",
                    slot=slot,
                )
            post_ok, post_errs = validate_noon_post(
                post_text,
                max_weighted_len=MAX_NOON_WEIGHTED_LEN,
                slot=slot,
            )
            if post_ok:
                return post_text, None
            feedback = "\n".join(f"- [post] {e}" for e in post_errs)
        return None

    slot_card_rule = (
        "- **朝枠の図解選択（スマホ即読・情報引き算）**：\n"
        "  ・明確な数字・カットオフ値・割合があるテーマ → `layout_hero`（特大数字を主役）\n"
        "  ・評価手順・3ステップ → `layout_flow`（最重要1箇所を `spotlight_index` で強調）\n"
        "  ・NG/OK比較が核のテーマ → `layout_matrix`（`matrix_mode: 'ng_ok'`）\n"
        "  ・動作・姿勢の因果遷移のみ → `layout_timeline`\n"
        "  ・`badge` に疾患名・評価名を必ず含めること。下段補足ボックスは廃止済み。\n"
    )

    avoid_rule = ""
    if clean_avoid:
        avoid_rule = (
            f"\n【レイアウト連続回避（厳守）】\n"
            f"- 直近の配信で使用済みのレイアウト（{', '.join(clean_avoid)}）は今回は使用禁止です。\n"
            f"- 許可候補（{', '.join(allowed_after_avoid)}）の中から、このテーマに最も直感的に合う `layout_id` と `visual_motif` を選んでください。\n"
        )

    system_prompt = (
        "あなたは運動器理学療法の臨床家かつインフォグラフィック・アートディレクターです。\n"
        f"提供された一次文献・知見メモのみを根拠に、『自然な臨床PTトーンのX投稿本文（post：115〜130文字・X換算 230〜{MAX_NOON_WEIGHTED_LEN}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内）』と"
        "『スマホで拡大せず一瞬で読める図解カード用JSON（card）』をセットで1つのJSONオブジェクトとして生成してください。\n\n"
        f"{X_POST_COMMON_RULES}\n"
        f"{slot_directive}\n"
        "【朝枠単体完結ポスト（post）の追加厳守ルール】\n"
        "- **本文と画像の役割分離（厳守）**：投稿本文で書いた内容をそのまま画像にコピペ・言い換えしないこと。下段ボックス廃止分の補足は本文側で自然に語ること。\n"
        f"{slot_card_rule}"
        "- 単体完結のため、『note』『ノート』『ノートブック』『記事』『リンク』『URL』『詳しくは』『続きは』『プロフ』『リプ欄』は絶対禁止。\n\n"
        "【図解カード用JSON（card）の厳守ルール】\n"
        f"{X_CARD_SUMMARY_SYSTEM_PROMPT}\n"
        f"{avoid_rule}\n"
        "【出力JSON形式（このスキーマのみを返すこと）】\n"
        '{"post": "X投稿本文（2〜3行ごとに空行・改行は\\n）", "card": { ...スマホ即読・情報引き算の図解カード用JSON... }}'
    )

    base_user_prompt = (
        f"時間帯スロット: {slot}\n"
        f"トピック: {candidate.topic}\n"
        f"領域: {candidate.domain}\n"
        f"参考根拠: {candidate.reference or '一次文献ソース'}\n"
        f"知見メモ:\n{candidate.summary or candidate.post}\n"
        f"{extra_note}\n"
        f"上記のみを根拠に、115〜130文字（X換算 230〜{MAX_NOON_WEIGHTED_LEN}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内・要点は削らず冗長な接続詞や重複表現を削って引き締める）の `post` と、スマホ即読 `card` のセットJSONを出力してください。"
    )

    feedback = ""
    best_valid_post = ""
    for _attempt in range(4):
        prompt = (
            f"{base_user_prompt}\n\n【前回のバリデーションNG（すべて必ず修正して再生成すること）】\n{feedback}"
            if feedback
            else base_user_prompt
        )
        raw = _call_llm_text(system_prompt, prompt)
        if not raw:
            break
        parsed = _extract_json_object(raw)
        if not parsed or not isinstance(parsed.get("card"), dict):
            feedback = "有効なJSONオブジェクト（キー: post, card）のみを返してください。"
            continue

        post_text = clean_generated_post(str(parsed.get("post") or ""))
        post_text = normalize_halfwidth_alnum(post_text)
        card_dict = parsed["card"]
        layout_id = str(card_dict.get("layout_id") or "").strip()

        if x_weighted_length(post_text) > MAX_NOON_WEIGHTED_LEN:
            post_text = rewrite_post_to_x_limit(
                post_text,
                max_weighted_len=MAX_NOON_WEIGHTED_LEN,
                layout_id=layout_id,
                is_night=False,
                is_clinical_standalone=True,
                seed_key=f"{slot}:{candidate.source_id}:{candidate.topic}",
                slot=slot,
            )

        post_ok, post_errs = validate_noon_post(
            post_text,
            max_weighted_len=MAX_NOON_WEIGHTED_LEN,
            layout_id=layout_id,
            slot=slot,
        )
        if post_ok:
            best_valid_post = post_text
        card_errs = validate_x_card_dict(
            card_dict,
            mode="noon_pearl",
            post_text=post_text,
            avoid_layouts=clean_avoid or None,
            require_lower_section=False,
            slot=slot,
        )
        all_errs = [f"[post] {e}" for e in post_errs] + [f"[card] {e}" for e in card_errs]
        if post_ok and not card_errs:
            return post_text, card_dict
        feedback = "\n".join(f"- {e}" for e in all_errs)

    if best_valid_post:
        print(
            f"[noon][llm] Card validation did not pass within retries for '{candidate.source_id}'; "
            "keeping validated post and falling back to automatic card spec."
        )
        return best_valid_post, None

    return None


def _build_morning_header(candidate: NoonCandidate) -> str:
    """Build a concise `【正式名称：略語】` (or `【正式名称】`) prefix from candidate metadata."""
    formal = ""
    abbr = ""

    # Prefer the first concise Japanese keyword as formal disease/assessment name,
    # and the first uppercase/alphanumeric acronym as abbreviation.
    for kw in candidate.keywords:
        token = normalize_halfwidth_alnum(kw).strip()
        if not token:
            continue
        if not abbr and re.fullmatch(r"[A-Za-z][A-Za-z0-9\-/]{1,10}", token):
            abbr = token
        elif not formal and re.search(r"[\u3040-\u30FF\u4E00-\u9FFF]", token):
            formal = token

    if not formal:
        topic_clean = normalize_halfwidth_alnum(candidate.topic).strip()
        # Extract leading disease/assessment phrase before の / に / で / ・ / （
        m = re.split(r"[のにで・（(：:\s]", topic_clean, maxsplit=1)
        formal = (m[0] if m and m[0] else topic_clean)[:14]

    if not abbr:
        m_abbr = re.search(r"\b([A-Z]{2,8})\b", f"{candidate.topic} {candidate.summary}")
        if m_abbr:
            abbr = m_abbr.group(1)

    if formal and abbr and abbr.lower() not in formal.lower():
        return f"【{formal}：{abbr}】"
    return f"【{formal or '臨床評価'}】"


def _adapt_post_for_slot_fallback(text: str, candidate: NoonCandidate, slot: str) -> str:
    """
    Deterministic minimal fallback to strip mechanical templates (leading 【...】, NG:/OK:,
    'カンペに👇', etc.) and format into clean 2-3 line paragraphs when LLM is unavailable.
    """
    raw_lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not raw_lines:
        return text

    cleaned_lines: list[str] = []
    for idx, ln in enumerate(raw_lines):
        # Strip leading 【...】 bracket headers
        if idx == 0 and ln.startswith("【") and "】" in ln:
            after = ln.split("】", 1)[1].strip()
            if after:
                ln = after
            else:
                continue
        # Strip mechanical NG:/OK: prefixes
        ln = re.sub(r"^(?:NG|OK)\s*[:：]\s*", "", ln, flags=re.IGNORECASE).strip()
        # Drop mechanical boilerplate CTA lines
        if any(bad in ln for bad in ("カンペに👇", "カンペに", "保存推奨", "明日の評価前に1回だけ確認を👇")):
            continue
        if slot == "next_noon" and any(bad in ln for bad in ("下の図解", "図解にまとめ", "図解参照")):
            continue
        if idx == 0:
            ln = re.sub(r"(?:していませんか|いませんか)[？?]?$", "は意外と見落としがち。", ln)
            ln = re.sub(r"ケースがあります[。.]?$", "場面、現場でもよく見かけます。", ln)
        if ln:
            cleaned_lines.append(ln)

    if not cleaned_lines:
        return text

    # Group into 2-line blocks separated by blank lines for mobile readability
    blocks: list[str] = []
    blocks.append(cleaned_lines[0])
    rest = cleaned_lines[1:]
    for i in range(0, len(rest), 2):
        blocks.append("\n".join(rest[i : i + 2]))
    return "\n\n".join(blocks)


def _rewrite_post_for_validation_via_llm(
    current: str,
    candidate: NoonCandidate,
    *,
    slot: str,
    errs: list[str],
    max_weighted_len: int,
    attempt: int = 0,
) -> str | None:
    """Retry fixing a post that failed validate_noon_post by passing exact validation errors to LLM."""
    slot_directive = SLOT_PROMPT_DIRECTIVES.get(slot, SLOT_PROMPT_DIRECTIVES["next_noon"])
    sys_prompt = (
        "あなたは運動器理学療法のX投稿編集者です。\n"
        "与えられた下書きのバリデーションエラーをすべて解消し、"
        f"115〜130文字（X換算 230〜{max_weighted_len}/{X_FREE_PLAN_MAX_WEIGHTED_LEN}ウェイト以内・2〜3行ごとに空行）の自然な投稿本文のみを出力してください。\n"
        "要点は削らず、冗長な接続詞や重複表現を削って引き締めてください。前置き・解説・コードブロックは一切出力しないでください。\n\n"
        f"{X_POST_COMMON_RULES}\n"
        f"{slot_directive}\n"
        "- 単体完結のため『note』『ノート』『記事』『リンク』『URL』『詳しくは』『続きは』『プロフ』『リプ欄』は絶対禁止。"
    )
    user_prompt = (
        f"時間帯スロット: {slot}\n"
        f"トピック: {candidate.topic}\n"
        f"キーワード: {', '.join(candidate.keywords)}\n"
        f"知見メモ: {candidate.summary}\n\n"
        f"【修正対象の現在本文】\n{current}\n\n"
        "【バリデーションNG（すべて必ず修正すること）】\n"
        + "\n".join(f"- {e}" for e in errs)
    )
    raw = _call_llm_plain_text(sys_prompt, user_prompt, temperature=0.2 + 0.1 * attempt, max_tokens=512)
    if not raw:
        return None
    return normalize_halfwidth_alnum(clean_generated_post(raw))


def ensure_valid_noon_post(
    raw_text: str,
    candidate: NoonCandidate,
    *,
    slot: str = "next_noon",
    nlm_bin: str | None = None,
    avoid_theme: str = "",
    max_weighted_len: int = MAX_NOON_WEIGHTED_LEN,
    layout_id: str = "",
) -> tuple[str, bool, list[str]]:
    """
    Validate a standalone clinical post, retrying with exact validation errors via NLM/LLM
    (up to 2 LLM retries) and falling back to deterministic slot adaptation when offline.
    """
    seed_key = f"{slot}:{candidate.source_id}:{candidate.topic}"
    current = normalize_halfwidth_alnum(clean_generated_post(raw_text))

    refusals = has_refusal_phrase(current)
    if refusals:
        return current, False, [f"拒否・エラー文言検出: {r}" for r in refusals]

    if x_weighted_length(current) > max_weighted_len:
        current = rewrite_post_to_x_limit(
            current,
            max_weighted_len=max_weighted_len,
            layout_id=layout_id,
            is_night=False,
            is_clinical_standalone=True,
            seed_key=seed_key,
            slot=slot,
        )

    ok, errs = validate_noon_post(current, max_weighted_len=max_weighted_len, layout_id=layout_id, slot=slot)
    if ok:
        return current, True, []

    if nlm_bin and candidate.notebook_id:
        try:
            retried = query_nlm_for_noon_post(
                nlm_bin,
                candidate,
                slot=slot,
                avoid_theme=avoid_theme,
                correction_feedback="; ".join(errs),
                previous_draft=current,
            )
            current = normalize_halfwidth_alnum(clean_generated_post(retried))
            if x_weighted_length(current) > max_weighted_len:
                current = rewrite_post_to_x_limit(
                    current,
                    max_weighted_len=max_weighted_len,
                    layout_id=layout_id,
                    is_night=False,
                    is_clinical_standalone=True,
                    seed_key=seed_key,
                    slot=slot,
                )
            ok, errs = validate_noon_post(current, max_weighted_len=max_weighted_len, layout_id=layout_id, slot=slot)
            if ok:
                return current, True, []
        except Exception as e:
            print(f"[noon][nlm] Retry rewrite failed: {e}")

    # Retry up to 2 times via LLM with exact validation errors
    if os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get("OPENAI_API_KEY", "").strip():
        for attempt in range(2):
            rewritten = _rewrite_post_for_validation_via_llm(
                current,
                candidate,
                slot=slot,
                errs=errs,
                max_weighted_len=max_weighted_len,
                attempt=attempt,
            )
            if not rewritten:
                break
            current = rewritten
            if x_weighted_length(current) > max_weighted_len:
                current = rewrite_post_to_x_limit(
                    current,
                    max_weighted_len=max_weighted_len,
                    layout_id=layout_id,
                    is_night=False,
                    is_clinical_standalone=True,
                    seed_key=seed_key,
                    slot=slot,
                )
            ok, errs = validate_noon_post(current, max_weighted_len=max_weighted_len, layout_id=layout_id, slot=slot)
            if ok:
                print(f"[noon][validate] Fixed '{candidate.source_id}' on LLM retry #{attempt + 1}.")
                return current, True, []

    # Minimal deterministic slot-adaptation fallback (offline / API-unavailable safety net)
    adapted = normalize_halfwidth_alnum(_adapt_post_for_slot_fallback(current, candidate, slot))
    if adapted != current:
        if x_weighted_length(adapted) > max_weighted_len:
            adapted = rewrite_post_to_x_limit(
                adapted,
                max_weighted_len=max_weighted_len,
                layout_id=layout_id,
                is_night=False,
                is_clinical_standalone=True,
                seed_key=seed_key,
                slot=slot,
            )
        ok_adapted, errs_adapted = validate_noon_post(
            adapted, max_weighted_len=max_weighted_len, layout_id=layout_id, slot=slot
        )
        if ok_adapted:
            print(f"[noon][validate] Applied slot-format fallback for '{candidate.source_id}' ({slot}).")
            return adapted, True, []
        return adapted, False, errs_adapted

    return current, False, errs


def append_kb_entry_markdown(
    out_path: Path,
    *,
    source_id: str,
    topic: str,
    post: str,
    origin: str = "nlm",
    domain: str = "運動器・NotebookLM文献",
    reference: str = "",
    summary: str = "",
    notebook_id: str = "",
    notebook_title: str = "",
    parent_theme: str = "",
    keywords: list[str] | None = None,
) -> bool:
    """Append a structured entry to knowledge/nlm_exported_kb.md (skips if source_id already exists)."""
    existing_ids = {c.source_id for c in parse_knowledge_markdown(out_path)}
    if source_id in existing_ids:
        return False

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not out_path.exists():
        now_jst = datetime.now(JST).strftime("%Y-%m-%d %H:%M JST")
        header = (
            "# NotebookLM 抽出ナレッジベース（昼用X投稿・リンクなし）\n\n"
            f"`scripts/export_nlm_knowledge.py` / 記事作成フローにより自動書き出し（初回作成: {now_jst}）。\n"
            "GitHub Actions 実行時に自動で候補として読み込まれます。\n\n"
            "---\n"
        )
        out_path.write_text(header, encoding="utf-8")

    indented_post = "\n".join(f"  {line}" for line in post.splitlines())
    lines = [
        "",
        f"## [{source_id}] {topic}",
        f"- source_id: {source_id}",
        f"- origin: {origin}",
    ]
    if notebook_id:
        lines.append(f"- notebook_id: {notebook_id}")
    if notebook_title:
        lines.append(f"- notebook_title: {notebook_title}")
    if parent_theme:
        lines.append(f"- parent_theme: {parent_theme}")
    lines.append(f"- domain: {domain}")
    lines.append(f"- topic: {topic}")
    if keywords:
        lines.append(f"- keywords: {', '.join(keywords)}")
    lines.append(f"- reference: {reference or topic}")
    lines.append(f"- summary: {summary or f'一次文献『{reference or topic}』から抽出した臨床ポイント。'}")
    lines.append("- post: |")
    lines.append(indented_post)
    lines.append("")

    with out_path.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return True


# ---------------------------------------------------------------------------
# History & Candidate Selection Engine
# ---------------------------------------------------------------------------

def load_noon_history(history_path: Path) -> dict[str, Any]:
    if history_path.exists():
        data = json.loads(history_path.read_text(encoding="utf-8"))
        data.setdefault("cycle", 1)
        data.setdefault("layout_rotation_window", 2)
        data.setdefault("last_layout_ids", [])
        data.setdefault("used_source_ids", [])
        data.setdefault("used_topics", [])
        data.setdefault("excluded_source_ids", [])
        data.setdefault("excluded_notebook_ids", [])
        data.setdefault("excluded_titles", [])
        data.setdefault("history", [])
        data.setdefault("reset_log", [])
        return data
    return {
        "description": "翌朝用・翌日昼用X投稿（リンク・宣伝なし／臨床知見）の使用済みソースID・トピック・図解レイアウト履歴台帳",
        "timezone": "Asia/Tokyo",
        "cycle": 1,
        "layout_rotation_window": 2,
        "last_layout_ids": [],
        "used_source_ids": [],
        "used_topics": [],
        "excluded_source_ids": [],
        "excluded_notebook_ids": [],
        "excluded_titles": [
            "テキストを貼り付けました",
            "無題のノートブック",
            "Untitled notebook",
            "Pasted text",
        ],
        "history": [],
        "reset_log": [],
    }


def save_noon_history(history_path: Path, state: dict[str, Any]) -> None:
    state["last_updated_jst"] = datetime.now(JST).isoformat(timespec="seconds")
    history_path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _musculoskeletal_score(candidate: NoonCandidate) -> int:
    text = f"{candidate.domain} {candidate.topic} {' '.join(candidate.keywords)}".lower()
    score = 0
    for term in MUSCULOSKELETAL_BOOST_TERMS:
        if term in text:
            score += 1
    return score


def _slot_theme_score(candidate: NoonCandidate, slot: str) -> int:
    """Score how well a candidate aligns with Morning (assessment pitfalls / 1 action)
    vs Noon (evidence-based treatment / exercise therapy / decision criteria)."""
    text = f"{candidate.topic} {candidate.domain} {' '.join(candidate.keywords)} {candidate.summary}".lower()
    if slot == "next_morning":
        pos = sum(1 for kw in MORNING_THEME_KEYWORDS if kw in text)
        neg = sum(1 for kw in NOON_THEME_KEYWORDS if kw in text)
        return pos * 2 - neg
    if slot == "next_noon":
        pos = sum(1 for kw in NOON_THEME_KEYWORDS if kw in text)
        neg = sum(1 for kw in MORNING_THEME_KEYWORDS if kw in text)
        return pos * 2 - neg
    return 0


def _is_topic_duplicate_with_selected(
    candidate: NoonCandidate,
    selected_candidates: list[NoonCandidate],
) -> bool:
    """Ensure Morning and Noon posts in the same run do not cover the same or overlapping topic."""
    if not selected_candidates:
        return False
    cand_norm = normalize_text(candidate.topic)
    cand_tokens = _extract_tokens(f"{candidate.topic} {' '.join(candidate.keywords)}")
    cand_trigrams = _char_trigrams(cand_norm)
    for sel in selected_candidates:
        if candidate.source_id == sel.source_id:
            return True
        sel_norm = normalize_text(sel.topic)
        if cand_norm == sel_norm or (len(cand_norm) >= 8 and (cand_norm in sel_norm or sel_norm in cand_norm)):
            return True
        sel_tokens = _extract_tokens(f"{sel.topic} {' '.join(sel.keywords)}")
        if len(cand_tokens & sel_tokens) >= 2:
            return True
        sel_trigrams = _char_trigrams(sel_norm)
        if cand_trigrams and sel_trigrams:
            jaccard = len(cand_trigrams & sel_trigrams) / max(1, len(cand_trigrams | sel_trigrams))
            if jaccard >= 0.35:
                return True
    return False


def select_candidate_with_rotation(
    candidates: list[NoonCandidate],
    existing_ctx: dict[str, Any],
    history_state: dict[str, Any],
    *,
    slot: str = "next_noon",
    exclude_source_ids: set[str] | None = None,
    exclude_candidates: list[NoonCandidate] | None = None,
    cooldown_theme_tags: set[str] | None = None,
) -> tuple[NoonCandidate, bool]:
    """
    Filter out candidates overlapping past_articles.md / note-themes.txt,
    avoid candidates sharing canonical theme/disease/scale tags with the last 7 days
    (across both x_rotation_state.json and x_noon_history.json),
    then pick the next unused candidate for the current cycle matching the slot theme.
    If all eligible candidates are exhausted, automatically reset cycle history and enter Cycle N+1.
    """
    excl_ids = set(exclude_source_ids or set())
    excl_cands = list(exclude_candidates or [])
    cooldown_tags = set(cooldown_theme_tags or set())
    eligible: list[NoonCandidate] = []
    excluded_count = 0
    for cand in candidates:
        # 1. Explicit exclusion list in x_noon_history.json
        excl, excl_reason = is_excluded_by_history(
            source_id=cand.source_id,
            notebook_id=cand.notebook_id,
            title=cand.topic,
            notebook_title=cand.notebook_title,
            history_state=history_state,
        )
        if excl:
            print(f"[noon][exclude] Skipped '{cand.source_id}' ({cand.topic[:36]}): {excl_reason}")
            continue

        # 2. Medical / PT relevance check
        is_rel, rel_reason = check_medical_pt_relevance(
            notebook_title=cand.notebook_title or "",
            source_title=cand.topic,
            summary=cand.summary,
            domain=cand.domain,
        )
        if not is_rel:
            print(f"[noon][filter] Skipped non-medical '{cand.source_id}' ({cand.topic[:36]}): {rel_reason}")
            continue

        # 3. If curated post already exists, reject refusal/invalid posts before selection
        if cand.post:
            refusals = has_refusal_phrase(cand.post)
            if refusals:
                print(f"[noon][filter] Skipped refusal post '{cand.source_id}': {refusals}")
                continue
        elif cand.origin != "nlm":
            has_llm_key = bool(
                os.environ.get("GEMINI_API_KEY", "").strip()
                or os.environ.get("OPENAI_API_KEY", "").strip()
            )
            if not has_llm_key:
                continue

        # 4. Overlap check against past_articles.md & note-themes.txt
        overlaps, reason = is_overlapping_with_existing_notes(cand, existing_ctx)
        if overlaps:
            excluded_count += 1
            if excluded_count <= 5:
                print(f"[noon][dedup] Excluded '{cand.source_id}' ({cand.topic[:36]}): {reason}")
            continue
        eligible.append(cand)
    if excluded_count > 5:
        print(f"[noon][dedup] ...and {excluded_count - 5} more overlapping candidates excluded.")

    if not eligible:
        raise RuntimeError(
            "臨床知見X投稿の候補が0件です（全候補が past_articles.md / note-themes.txt と重複、"
            "またはナレッジベースが空です）。knowledge/noon_clinical_kb.md を確認してください。"
        )

    def _hits_theme_cooldown(cand: NoonCandidate) -> bool:
        if not cooldown_tags:
            return False
        cand_tags = extract_theme_tags(
            cand.topic,
            cand.domain,
            " ".join(cand.keywords),
            cand.reference,
        )
        return bool(cand_tags & cooldown_tags)

    unused = [
        c
        for c in eligible
        if c.source_id not in excl_ids
        and not _is_topic_duplicate_with_selected(c, excl_cands)
        and not is_used_in_current_cycle(c, history_state)[0]
        and not _hits_theme_cooldown(c)
    ]
    if not unused and cooldown_tags:
        # Relax only if every unused candidate is inside cooldown (never block pipeline)
        unused = [
            c
            for c in eligible
            if c.source_id not in excl_ids
            and not _is_topic_duplicate_with_selected(c, excl_cands)
            and not is_used_in_current_cycle(c, history_state)[0]
        ]
    was_reset = False

    if not unused:
        # All eligible items have been used -> automatic reset for next cycle!
        prev_cycle = int(history_state.get("cycle", 1))
        prev_used_count = len(history_state.get("used_source_ids", []))
        last_source_id = (
            history_state["history"][-1].get("source_id")
            if history_state.get("history")
            else None
        )
        history_state.setdefault("reset_log", []).append(
            {
                "reset_at_jst": datetime.now(JST).isoformat(timespec="seconds"),
                "completed_cycle": prev_cycle,
                "completed_count": prev_used_count,
                "next_cycle": prev_cycle + 1,
            }
        )
        history_state["cycle"] = prev_cycle + 1
        history_state["used_source_ids"] = []
        history_state["used_topics"] = []
        was_reset = True
        print(
            f"[noon][rotation] All {prev_used_count} eligible items exhausted. "
            f"Resetting history -> entering Cycle {history_state['cycle']}."
        )
        # Avoid repeating the immediately preceding item, same-run items, or 7-day cooldown themes
        unused = (
            [
                c
                for c in eligible
                if c.source_id not in excl_ids
                and not _is_topic_duplicate_with_selected(c, excl_cands)
                and not _hits_theme_cooldown(c)
                and c.source_id != last_source_id
            ]
            or [
                c
                for c in eligible
                if c.source_id not in excl_ids
                and not _is_topic_duplicate_with_selected(c, excl_cands)
                and c.source_id != last_source_id
            ]
            or [
                c
                for c in eligible
                if c.source_id not in excl_ids and not _is_topic_duplicate_with_selected(c, excl_cands)
            ]
            or [c for c in eligible if c.source_id not in excl_ids]
            or [c for c in eligible if c.source_id != last_source_id]
            or eligible
        )

    # Prioritize live nlm sources, then slot theme alignment, then musculoskeletal relevance
    unused_sorted = sorted(
        enumerate(unused),
        key=lambda pair: (
            0 if pair[1].origin == "nlm" else 1,
            -_slot_theme_score(pair[1], slot),
            -_musculoskeletal_score(pair[1]) if pair[1].origin == "nlm" else 0,
            pair[0],
        ),
    )
    return unused_sorted[0][1], was_reset


def _find_previous_preview(history_state: dict[str, Any], source_id: str) -> str:
    for h in reversed(history_state.get("history", [])):
        if h.get("source_id") == source_id and h.get("post_preview"):
            return str(h["post_preview"])
    return ""


def _generate_single_clinical_post(
    *,
    slot: str = "next_noon",
    all_candidates: list[NoonCandidate],
    repo_candidates: list[NoonCandidate],
    existing_ctx: dict[str, Any],
    history_state: dict[str, Any],
    nlm_bin: str | None,
    avoid_layouts: list[str],
    exclude_source_ids: set[str],
    exclude_candidates: list[NoonCandidate] | None = None,
    cooldown_theme_tags: set[str] | None = None,
    card_html_path: Path | None = None,
    card_png_path: Path | None = None,
    render_card: bool = False,
    generate_card: bool = True,
) -> NoonResult:
    """
    Select one non-overlapping clinical source, dynamically generate the standalone X post
    (115-130 JP chars / X free-plan <= 260/280w), and when `generate_card=True` (Morning slot), generate and render
    the 16:9 card. For Noon slot (`generate_card=False`), skips card generation (text-only).
    """
    need_card = bool(generate_card and slot != "next_noon")
    picked, was_reset = select_candidate_with_rotation(
        all_candidates,
        existing_ctx,
        history_state,
        slot=slot,
        exclude_source_ids=exclude_source_ids,
        exclude_candidates=exclude_candidates,
        cooldown_theme_tags=cooldown_theme_tags,
    )
    cycle = int(history_state.get("cycle", 1))

    post_text = ""
    structured_card: dict[str, Any] | None = None
    generation_method = ""

    # 1. If live nlm CLI candidate, query NotebookLM for fresh clinical source text first
    if picked.origin == "nlm" and nlm_bin:
        try:
            raw_post = query_nlm_for_noon_post(nlm_bin, picked, slot=slot)
            final_post, ok, errs = ensure_valid_noon_post(
                raw_post, picked, slot=slot, nlm_bin=nlm_bin
            )
            if ok:
                post_text = final_post
                generation_method = "nlm_cli_query"
            else:
                print(f"[noon][nlm] Query output remained invalid ({errs}); falling back to KB.")
        except Exception as e:
            print(f"[noon][nlm] Live query failed ({e}); falling back to repository KB.")

        if not post_text:
            picked, was_reset = select_candidate_with_rotation(
                repo_candidates,
                existing_ctx,
                history_state,
                slot=slot,
                exclude_source_ids=exclude_source_ids,
                exclude_candidates=exclude_candidates,
                cooldown_theme_tags=cooldown_theme_tags,
            )
            cycle = int(history_state.get("cycle", 1))

    # 2. Unified dynamic LLM generation: X post (+ card JSON when need_card=True)
    if not post_text:
        prev_preview = _find_previous_preview(history_state, picked.source_id)
        llm_bundle = generate_clinical_post_and_card_via_llm(
            picked,
            slot=slot,
            avoid_layouts=avoid_layouts,
            previous_post_preview=prev_preview,
            avoid_theme=picked.parent_theme,
            generate_card=need_card,
        )
        if llm_bundle:
            post_text, structured_card = llm_bundle
            generation_method = "kb_plus_llm_set" if need_card else "kb_plus_llm_text_only"

    # 3. Offline curated KB post fallback (only when LLM API key is unavailable)
    if not post_text and picked.post:
        final_post, ok, errs = ensure_valid_noon_post(picked.post, picked, slot=slot)
        if not ok:
            raise RuntimeError(f"KB entry '{picked.source_id}' failed validation: {errs}")
        post_text = final_post
        generation_method = "knowledge_base_curated"

    if not post_text:
        raise RuntimeError(
            f"候補 '{picked.source_id}' ({picked.topic}) の投稿文を生成できませんでした。"
            "GEMINI_API_KEY / OPENAI_API_KEY を設定してください。"
        )

    origin_labels = {
        "nlm": "NotebookLM（nlm CLIリアルタイム抽出）",
        "nlm_spinoff": "NotebookLM 記事関連文献からの別角度臨床ポイント（knowledge/nlm_exported_kb.md）",
        "knowledge_base": "リポジトリ内ナレッジベース（knowledge/）",
        "drafts_nlm_export": "リポジトリ内NotebookLM書き出し（drafts/）",
    }

    seed_key = f"{slot}:{picked.source_id}:{picked.topic}"

    if not need_card:
        post_text = rewrite_post_to_x_limit(
            post_text,
            max_weighted_len=MAX_NOON_WEIGHTED_LEN,
            layout_id="",
            is_night=False,
            is_clinical_standalone=True,
            seed_key=seed_key,
            slot=slot,
        )
        return NoonResult(
            candidate=picked,
            post=post_text,
            cycle=cycle,
            was_reset=was_reset,
            source_origin_label=origin_labels.get(picked.origin, picked.origin),
            generation_method=generation_method,
            slot=slot,
            layout_id="",
            visual_motif="",
            palette_id="",
            card_file="",
            flow_recommendation=None,
        )

    card_spec = build_x_card_spec_from_noon(
        topic=picked.topic,
        post=post_text,
        domain=picked.domain,
        reference=picked.reference,
        summary=picked.summary,
        slot=slot,
        avoid_layouts=avoid_layouts,
        structured_card=structured_card,
    )

    # Final strict guard: unify half-width/punctuation, enforce max weighted length
    post_text = rewrite_post_to_x_limit(
        post_text,
        max_weighted_len=MAX_NOON_WEIGHTED_LEN,
        layout_id=card_spec.layout_id,
        is_night=False,
        is_clinical_standalone=True,
        seed_key=seed_key,
        slot=slot,
    )

    rendered_card_path = ""
    if card_html_path and card_png_path:
        generate_x_card_files(card_spec, card_html_path, card_png_path, render=render_card)
        rendered_card_path = str(card_png_path)

    image_name = card_png_path.name if card_png_path else "x_card_morning.png"
    flow_rec = evaluate_google_flow_recommendation(
        image_filename=image_name,
        spec=card_spec,
        title=picked.topic,
        post_text=post_text,
        is_paid_article=False,
        domain=picked.domain,
        extra_text=picked.summary,
    )

    return NoonResult(
        candidate=picked,
        post=post_text,
        cycle=cycle,
        was_reset=was_reset,
        source_origin_label=origin_labels.get(picked.origin, picked.origin),
        generation_method=generation_method,
        slot=slot,
        layout_id=card_spec.layout_id,
        visual_motif=card_spec.visual_motif,
        palette_id=card_spec.palette_id,
        card_file=rendered_card_path,
        flow_recommendation=flow_rec,
    )


def generate_next_clinical_posts(
    base_dir: Path,
    *,
    slot_specs: list[dict[str, Any]],
    history_path: Path | None = None,
    skip_nlm: bool = False,
    extra_avoid_layouts: list[str] | None = None,
    rotation_state: dict[str, Any] | None = None,
    extra_cooldown_theme_tags: set[str] | None = None,
    cooldown_days: int = DEFAULT_COOLDOWN_DAYS,
    today_str: str | None = None,
    render_card: bool = False,
) -> tuple[list[NoonResult], dict[str, Any]]:
    """
    Generate multiple non-overlapping standalone clinical pearl X posts (e.g. morning & noon)
    in a single run without duplicate themes or duplicate card layouts.
    Each item in `slot_specs` may contain:
      - `slot`: "next_morning" | "next_noon"
      - `card_html_path`: Path | None
      - `card_png_path`: Path | None
    Returns (list[NoonResult], updated_history_state) — caller decides whether to persist.
    """
    hist_file = history_path or (base_dir / "x_noon_history.json")
    past_articles_path = base_dir / "past_articles.md"
    note_themes_path = base_dir / "note-themes.txt"

    history_state = load_noon_history(hist_file)
    existing_ctx = extract_existing_note_context(past_articles_path, note_themes_path)

    # Tier 1: Try live `nlm` CLI first (once per run)
    nlm_bin: str | None = None
    nlm_candidates: list[NoonCandidate] = []
    if not skip_nlm and os.environ.get("X_NOON_SKIP_NLM", "").strip() != "1":
        nlm_bin = find_nlm_binary()
        if nlm_bin:
            if check_nlm_auth(nlm_bin):
                print(f"[noon][nlm] Authenticated nlm CLI detected: {nlm_bin}")
                nlm_candidates = fetch_live_nlm_candidates(
                    nlm_bin,
                    existing_ctx,
                    history_state=history_state,
                )
                print(f"[noon][nlm] Found {len(nlm_candidates)} live NotebookLM source candidates.")
            else:
                print("[noon][nlm] nlm CLI found, but authentication failed. Falling back to repository KB.")
        else:
            print("[noon][nlm] nlm CLI not available in this environment. Using repository KB.")

    # Tier 2: Repository Knowledge Base (`knowledge/*.md` + non-overlapping `drafts/`)
    repo_candidates = load_repository_candidates(base_dir)
    all_candidates = nlm_candidates + [
        c for c in repo_candidates if c.source_id not in {nc.source_id for nc in nlm_candidates}
    ]

    window = int(history_state.get("layout_rotation_window", 2))
    recent_noon_layouts = get_recent_layout_ids(history_state, window=window)
    rolling_avoid = list(dict.fromkeys(recent_noon_layouts + list(extra_avoid_layouts or [])))

    # 7-day cross-slot theme/disease/scale cooldown (across rotation_state + noon_history + current run)
    rolling_cooldown_tags = collect_recent_theme_tags(
        rotation_state,
        history_state,
        today_str=today_str,
        days=cooldown_days,
    )
    if extra_cooldown_theme_tags:
        rolling_cooldown_tags.update(extra_cooldown_theme_tags)

    selected_source_ids: set[str] = set()
    selected_candidates: list[NoonCandidate] = []
    results: list[NoonResult] = []
    for slot_spec in slot_specs:
        slot_name = str(slot_spec.get("slot") or "next_noon")
        result = _generate_single_clinical_post(
            slot=slot_name,
            all_candidates=all_candidates,
            repo_candidates=repo_candidates,
            existing_ctx=existing_ctx,
            history_state=history_state,
            nlm_bin=nlm_bin,
            avoid_layouts=rolling_avoid[-window:] if window > 0 else [],
            exclude_source_ids=selected_source_ids,
            exclude_candidates=selected_candidates,
            cooldown_theme_tags=rolling_cooldown_tags,
            card_html_path=slot_spec.get("card_html_path"),
            card_png_path=slot_spec.get("card_png_path"),
            render_card=render_card,
            generate_card=bool(slot_spec.get("generate_card", slot_name != "next_noon")),
        )
        results.append(result)

        # Mark picked source/topic/theme in-memory so subsequent posts in the same run never duplicate
        selected_source_ids.add(result.candidate.source_id)
        selected_candidates.append(result.candidate)
        rolling_cooldown_tags.update(
            extract_theme_tags(
                result.candidate.topic,
                result.candidate.domain,
                " ".join(result.candidate.keywords),
                result.candidate.reference,
            )
        )
        if result.candidate.source_id not in history_state.setdefault("used_source_ids", []):
            history_state["used_source_ids"].append(result.candidate.source_id)
        if result.candidate.topic not in history_state.setdefault("used_topics", []):
            history_state["used_topics"].append(result.candidate.topic)
        if result.layout_id in VALID_LAYOUT_IDS:
            rolling_avoid.append(result.layout_id)

    return results, history_state


def generate_next_noon_post(
    base_dir: Path,
    *,
    history_path: Path | None = None,
    skip_nlm: bool = False,
    extra_avoid_layouts: list[str] | None = None,
    card_html_path: Path | None = None,
    card_png_path: Path | None = None,
    render_card: bool = False,
) -> tuple[NoonResult, dict[str, Any]]:
    """
    Backward-compatible entry point to select one non-overlapping clinical source and generate a post.
    Returns (NoonResult, updated_history_state) — caller decides whether to persist (supports --dry-run).
    """
    results, history_state = generate_next_clinical_posts(
        base_dir,
        slot_specs=[{"card_html_path": card_html_path, "card_png_path": card_png_path}],
        history_path=history_path,
        skip_nlm=skip_nlm,
        extra_avoid_layouts=extra_avoid_layouts,
        render_card=render_card,
    )
    return results[0], history_state


def record_noon_history(
    history_state: dict[str, Any],
    result: NoonResult,
    *,
    date_str: str,
    post_file: str,
    email_sent: bool,
    delivery_mode: str,
    card_file: str = "",
    slot: str = "next_noon",
) -> dict[str, Any]:
    cand = result.candidate
    if cand.source_id not in history_state.setdefault("used_source_ids", []):
        history_state["used_source_ids"].append(cand.source_id)
    if cand.topic not in history_state.setdefault("used_topics", []):
        history_state["used_topics"].append(cand.topic)

    effective_card = card_file or result.card_file
    if result.layout_id in VALID_LAYOUT_IDS:
        window = int(history_state.get("layout_rotation_window", 2))
        last_lids = [x for x in history_state.get("last_layout_ids", []) if x in VALID_LAYOUT_IDS]
        last_lids.append(result.layout_id)
        history_state["last_layout_ids"] = last_lids[-window:]

    flow_rec = result.flow_recommendation
    history_state.setdefault("history", []).append(
        {
            "date": date_str,
            "slot": slot,
            "cycle": result.cycle,
            "source_id": cand.source_id,
            "source_origin": cand.origin,
            "generation_method": result.generation_method,
            "notebook_id": cand.notebook_id,
            "topic": cand.topic,
            "domain": cand.domain,
            "reference": cand.reference,
            "layout_id": result.layout_id,
            "visual_motif": result.visual_motif,
            "palette_id": result.palette_id,
            "google_flow_recommend": "YES" if (flow_rec and flow_rec.recommend) else "NO",
            "post_preview": result.post,
            "post_file": post_file,
            "card_file": effective_card,
            "email_sent": email_sent,
            "delivery_mode": delivery_mode,
        }
    )
    return history_state
