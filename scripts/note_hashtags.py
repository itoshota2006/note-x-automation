#!/usr/bin/env python3
"""
note.com ハッシュタグ自動抽出・正規化・Playwright下書き入力モジュール

仕様（rules.md 準拠）:
- 合計 7〜8 個（最大 8 個）
  - 固定タグ（3個）: 理学療法士, 作業療法士, リハビリテーション
  - 可変タグ（4〜5個）: 本文の主題に直結する「疾患名・評価名・部位・動作名・介入内容」のみを抽出
- 除外・正規化:
  - 抽象語（勉強・解説・臨床・まとめ・知識・重要 等）や経験年数表記を除外
  - 先頭 '#' / '＃' を除去し、重複・表記揺れを統一
  - 略語単体（TUG, LSS 等）は正式名称または文脈上通じる表記へ変換
  - 本文にない要素・関連が薄い語は無理に補完しない
- Playwright 下書き入力セーフガード:
  - 「下書き保存」のみ実行し、「公開する」「投稿する」「公開を確定」は絶対に押下しない
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# ハッシュタグ選定・正規化ルール定数
# ---------------------------------------------------------------------------

FIXED_NOTE_HASHTAGS: tuple[str, ...] = (
    "理学療法士",
    "作業療法士",
    "リハビリテーション",
)

DEFAULT_MIN_TAGS = 7
DEFAULT_MAX_TAGS = 8

# 略語単体 → 正式名称または文脈上通じる表記
HASHTAG_ABBREVIATION_MAP: dict[str, str] = {
    # 職種・総称
    "pt": "理学療法士",
    "ot": "作業療法士",
    "st": "言語聴覚士",
    "リハ": "リハビリテーション",
    "リハビリ": "リハビリテーション",
    # 疾患・術式
    "lss": "腰部脊柱管狭窄症",
    "tka": "人工膝関節全置換術",
    "tha": "人工股関節全置換術",
    "koa": "変形性膝関節症",
    "hoa": "変形性股関節症",
    "oa": "変形性関節症",
    "acl": "前十字靭帯損傷",
    "aclr": "前十字靭帯再建術",
    "lbp": "腰痛",
    "clbp": "慢性腰痛",
    "csm": "頸椎症性脊髄症",
    "drf": "橈骨遠位端骨折",
    "crps": "複合性局所疼痛症候群",
    "pfps": "膝蓋大腿関節痛",
    "cva": "脳卒中",
    "sci": "脊髄損傷",
    "pd": "パーキンソン病",
    "copd": "慢性閉塞性肺疾患",
    "chf": "心不全",
    # 評価・テスト・指標
    "tug": "TUGテスト",
    "bbs": "バーグバランススケール",
    "5xsts": "5回立ち上がりテスト",
    "5tsts": "5回立ち上がりテスト",
    "ftsts": "5回立ち上がりテスト",
    "fsst": "4スクエアステップテスト",
    "mini-bestest": "ミニベステスト",
    "minibestest": "ミニベステスト",
    "sppb": "SPPB評価",
    "sls": "片脚立位テスト",
    "6mwt": "6分間歩行試験",
    "10mwt": "10m歩行テスト",
    "rom": "関節可動域",
    "mmt": "徒手筋力検査",
    "adl": "日常生活動作",
    "iadl": "手段的日常生活動作",
    "qol": "生活の質",
    "fim": "FIM評価",
    "frids": "転倒リスク薬剤",
    # 解剖・筋
    "tfl": "大腿筋膜張筋",
    "ql": "腰方形筋",
}

# 表記揺れ統一マップ（一般的・検索されやすい表記へ統一）
HASHTAG_VARIANT_MAP: dict[str, str] = {
    "中臀筋": "中殿筋",
    "大臀筋": "大殿筋",
    "小臀筋": "小殿筋",
    "頚椎": "頸椎",
    "頚部": "頸部",
    "靱帯": "靭帯",
    "人工膝関節置換術": "人工膝関節全置換術",
    "人工股関節置換術": "人工股関節全置換術",
    "大腿骨頚部骨折": "大腿骨頸部骨折",
    "TimedUpAndGo": "TUGテスト",
    "Timed Up and Go": "TUGテスト",
    "Four Square Step Test": "4スクエアステップテスト",
    "Berg Balance Scale": "バーグバランススケール",
    "Mini-BESTest": "ミニベステスト",
}

# 経験年数限定・禁止部分文字列（rules.md 最優先ルール準拠）
HASHTAG_FORBIDDEN_SUBSTRINGS: tuple[str, ...] = (
    "若手",
    "新人",
    "初心者",
    "年目",
    "中堅",
    "ベテラン",
)

# 抽象語・汎用ストップワード（検索・分類に寄与しないため除外）
HASHTAG_STOPWORDS: frozenset[str] = frozenset(
    {
        "勉強",
        "解説",
        "臨床",
        "まとめ",
        "知識",
        "重要",
        "記事",
        "note",
        "結論",
        "方法",
        "ポイント",
        "注意点",
        "今回",
        "現場",
        "論文",
        "研究",
        "エビデンス",
        "理学療法",
        "作業療法",
        "評価",
        "介入",
        "評価法",
        "介入法",
        "基礎",
        "応用",
        "実践",
        "基本",
        "考え方",
        "視点",
        "コツ",
        "手順",
        "確認",
        "判断",
        "基準",
        "目安",
        "対策",
        "改善",
        "予防",
        "管理",
        "理解",
        "学習",
        "復習",
        "整理",
        "共有",
        "紹介",
        "比較",
        "使い分け",
        "特徴",
        "原因",
        "理由",
        "意味",
        "目的",
        "効果",
        "結果",
        "変化",
        "影響",
        "関係",
        "問題",
        "課題",
        "限界",
        "最新",
        "ガイドライン",
        "ベッドサイド",
        "アプローチ",
        "トレーニング",
        "エクササイズ",
        "臨床思考",
        "臨床推論",
        "治療",
        "施術",
        "看護",
        "医療",
        "健康",
        "医学",
        "運動",
        "機能",
        "障害",
        "症状",
        "痛み",
        "疼痛",
        "筋力",
        "可動域",
        "バランス",
        "歩行",
        "動作",
        "姿勢",
    }
)

# 文脈上通じる複合略語タグとして例外許可する正規化済みタグ
ALLOWED_MIXED_ASCII_TAGS: frozenset[str] = frozenset(
    {
        "TUGテスト",
        "SPPB評価",
        "FIM評価",
        "10m歩行テスト",
        "6分間歩行試験",
        "5回立ち上がりテスト",
        "4スクエアステップテスト",
    }
)

# カテゴリ別の臨床キーワードカタログ（長い語を優先して照合）
# (キーワード, カテゴリ)
CLINICAL_KEYWORD_CATALOG: tuple[tuple[str, str], ...] = (
    # --- 疾患名・術式 ---
    ("人工膝関節全置換術", "disease"),
    ("人工股関節全置換術", "disease"),
    ("複合性局所疼痛症候群", "disease"),
    ("大腿骨近位部骨折", "disease"),
    ("大腿骨転子部骨折", "disease"),
    ("大腿骨頸部骨折", "disease"),
    ("腰椎椎間板ヘルニア", "disease"),
    ("腰部脊柱管狭窄症", "disease"),
    ("頸椎症性脊髄症", "disease"),
    ("橈骨遠位端骨折", "disease"),
    ("腰椎圧迫骨折", "disease"),
    ("慢性閉塞性肺疾患", "disease"),
    ("変形性膝関節症", "disease"),
    ("変形性股関節症", "disease"),
    ("前十字靭帯再建術", "disease"),
    ("前十字靭帯損傷", "disease"),
    ("膝蓋大腿関節痛", "disease"),
    ("肩関節周囲炎", "disease"),
    ("非特異的腰痛", "disease"),
    ("パーキンソン病", "disease"),
    ("変形性関節症", "disease"),
    ("半月板損傷", "disease"),
    ("足関節捻挫", "disease"),
    ("足底腱膜炎", "disease"),
    ("サルコペニア", "disease"),
    ("中枢性感作", "disease"),
    ("腱板断裂", "disease"),
    ("脊髄損傷", "disease"),
    ("慢性疼痛", "disease"),
    ("慢性腰痛", "disease"),
    ("嚥下障害", "disease"),
    ("フレイル", "disease"),
    ("関節拘縮", "disease"),
    ("間欠性跛行", "disease"),
    ("脳卒中", "disease"),
    ("片麻痺", "disease"),
    ("心不全", "disease"),
    ("腰痛", "disease"),
    # --- 評価名・テスト ---
    ("4スクエアステップテスト", "assessment"),
    ("バーグバランススケール", "assessment"),
    ("5回立ち上がりテスト", "assessment"),
    ("ミニベステスト", "assessment"),
    ("片脚立位テスト", "assessment"),
    ("6分間歩行試験", "assessment"),
    ("10m歩行テスト", "assessment"),
    ("徒手筋力検査", "assessment"),
    ("関節可動域", "assessment"),
    ("TUGテスト", "assessment"),
    ("SPPB評価", "assessment"),
    ("FIM評価", "assessment"),
    ("バランス評価", "assessment"),
    ("歩行分析", "assessment"),
    ("動作分析", "assessment"),
    ("姿勢評価", "assessment"),
    ("疼痛評価", "assessment"),
    ("筋力評価", "assessment"),
    ("リスク管理", "assessment"),
    ("レッドフラッグ", "assessment"),
    ("転倒リスク薬剤", "assessment"),
    ("胸部X線", "assessment"),
    ("心エコー", "assessment"),
    ("電解質異常", "assessment"),
    # --- 動作名・現象 ---
    ("トレンデレンブルグ歩行", "movement"),
    ("デュシェンヌ歩行", "movement"),
    ("ライトタッチ効果", "movement"),
    ("立ち上がり動作", "movement"),
    ("日常生活動作", "movement"),
    ("手段的日常生活動作", "movement"),
    ("固有受容感覚", "movement"),
    ("バイオメカニクス", "movement"),
    ("寝返り動作", "movement"),
    ("移乗動作", "movement"),
    ("階段昇降", "movement"),
    ("屈曲制限", "movement"),
    ("伸展制限", "movement"),
    ("骨盤後傾", "movement"),
    ("骨盤前傾", "movement"),
    ("重心移動", "movement"),
    ("姿勢制御", "movement"),
    ("歩行障害", "movement"),
    ("代償動作", "movement"),
    ("体幹機能", "movement"),
    ("運動制御", "movement"),
    ("体性感覚", "movement"),
    ("感覚入力", "movement"),
    ("視覚情報", "movement"),
    ("前庭覚", "movement"),
    ("床反力", "movement"),
    ("遠心性収縮", "movement"),
    ("運動学", "movement"),
    # --- 介入内容 ---
    ("呼吸リハビリテーション", "intervention"),
    ("心臓リハビリテーション", "intervention"),
    ("体幹トレーニング", "intervention"),
    ("筋力トレーニング", "intervention"),
    ("バランス訓練", "intervention"),
    ("可動域訓練", "intervention"),
    ("歩行訓練", "intervention"),
    ("荷重訓練", "intervention"),
    ("早期離床", "intervention"),
    ("運動療法", "intervention"),
    ("徒手療法", "intervention"),
    ("物理療法", "intervention"),
    ("装具療法", "intervention"),
    ("疼痛管理", "intervention"),
    ("転倒予防", "intervention"),
    ("運動学習", "intervention"),
    ("負荷設定", "intervention"),
    ("ストレッチ", "intervention"),
    # --- 部位・筋・関節 ---
    ("ハムストリングス", "anatomy"),
    ("大腿筋膜張筋", "anatomy"),
    ("大腿四頭筋", "anatomy"),
    ("下腿三頭筋", "anatomy"),
    ("前十字靭帯", "anatomy"),
    ("前脛骨筋", "anatomy"),
    ("後脛骨筋", "anatomy"),
    ("骨盤底筋", "anatomy"),
    ("肩甲下筋", "anatomy"),
    ("腰方形筋", "anatomy"),
    ("中殿筋", "anatomy"),
    ("大殿筋", "anatomy"),
    ("小殿筋", "anatomy"),
    ("腸腰筋", "anatomy"),
    ("腹横筋", "anatomy"),
    ("多裂筋", "anatomy"),
    ("棘上筋", "anatomy"),
    ("前鋸筋", "anatomy"),
    ("僧帽筋", "anatomy"),
    ("胸郭", "anatomy"),
    ("股関節", "anatomy"),
    ("膝関節", "anatomy"),
    ("足関節", "anatomy"),
    ("肩関節", "anatomy"),
    ("肘関節", "anatomy"),
    ("手関節", "anatomy"),
    ("頸椎", "anatomy"),
    ("胸椎", "anatomy"),
    ("腰椎", "anatomy"),
    ("骨盤", "anatomy"),
    ("体幹", "anatomy"),
    ("足部", "anatomy"),
)

_ASCII_ABBREV_RE = re.compile(r"^[A-Za-z0-9_.\-/]{1,12}$")
_ABBREV_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z0-9][A-Za-z0-9\-]{1,13})(?![A-Za-z0-9])")


def _apply_variant_normalization(text: str) -> str:
    out = str(text or "")
    for old, new in HASHTAG_VARIANT_MAP.items():
        if old in out:
            out = out.replace(old, new)
    return out


def extract_headings(article_md: str) -> list[str]:
    headings: list[str] = []
    for line in (article_md or "").splitlines():
        m = re.match(r"^\s*#{1,3}\s+(.+?)\s*$", line)
        if m:
            headings.append(m.group(1).strip())
    return headings


def normalize_hashtag(raw_tag: str) -> str:
    """
    ハッシュタグ文字列を正規化し、先頭 '#' なしのクリーンなタグ文字列を返す。
    条件を満たさない語（抽象語・禁止語・単体略語・長すぎる語等）は空文字を返す。
    """
    tag = str(raw_tag or "").strip()
    tag = re.sub(r"^[#＃\s「『\"'（(【\[]+", "", tag)
    tag = re.sub(r"[\s」』\"'）)】\]。、,.!！?？]+$", "", tag)
    tag = re.sub(r"[\s　]+", "", tag)
    if not tag:
        return ""

    # 略語マップ変換
    lower = tag.lower()
    if lower in HASHTAG_ABBREVIATION_MAP:
        tag = HASHTAG_ABBREVIATION_MAP[lower]
    elif tag in HASHTAG_ABBREVIATION_MAP:
        tag = HASHTAG_ABBREVIATION_MAP[tag]

    # 表記揺れ統一
    tag = _apply_variant_normalization(tag)

    # 変換後にもう一度略語マップ確認
    if tag.lower() in HASHTAG_ABBREVIATION_MAP:
        tag = HASHTAG_ABBREVIATION_MAP[tag.lower()]

    # 許可済み複合タグ以外の純ASCII略語・英大文字略語混入を除外
    if tag not in ALLOWED_MIXED_ASCII_TAGS:
        if _ASCII_ABBREV_RE.fullmatch(tag):
            return ""
        if re.search(r"[A-Z]{2,}", tag):
            return ""

    # 長さチェック
    if len(tag) < 2 or len(tag) > 20:
        return ""

    # 抽象語・ストップワード除外
    if tag.lower() in HASHTAG_STOPWORDS or tag in HASHTAG_STOPWORDS:
        return ""

    # 経験年数限定語など禁止部分文字列チェック
    if any(ng in tag for ng in HASHTAG_FORBIDDEN_SUBSTRINGS):
        return ""

    return tag


def _build_reverse_abbrev_map() -> dict[str, list[str]]:
    rev: dict[str, list[str]] = {}
    for abbrev, canonical in HASHTAG_ABBREVIATION_MAP.items():
        rev.setdefault(canonical, []).append(abbrev)
    return rev


_REVERSE_ABBREV_MAP = _build_reverse_abbrev_map()


def _is_grounded_in_text(tag: str, combined_norm_text: str, combined_lower_text: str) -> bool:
    """タグ（またはその対応略語）がテーマ・タイトル・本文に実在するかを判定する。"""
    if not tag:
        return False
    if tag in combined_norm_text:
        return True
    # 対応する略語が本文中に単語として出現していれば根拠ありとみなす
    for abbrev in _REVERSE_ABBREV_MAP.get(tag, ()):
        if re.fullmatch(r"[a-z0-9\-]+", abbrev):
            if re.search(rf"(?<![a-z0-9]){re.escape(abbrev)}(?![a-z0-9])", combined_lower_text):
                return True
        elif abbrev in combined_norm_text:
            return True
    return False


def _is_redundant_overlap(candidate: str, existing_tags: list[str]) -> bool:
    """既存の可変タグと部分一致・包含関係で重複していないか判定する。"""
    for existing in existing_tags:
        if candidate == existing:
            return True
        if candidate in existing or existing in candidate:
            return True
    return False


def extract_variable_hashtags_from_text(
    theme: str,
    article_title: str,
    article_md: str,
    *,
    exclude: set[str] | None = None,
    max_count: int = 5,
) -> list[str]:
    """
    テーマ・タイトル・見出し・本文から、主題に直結する可変ハッシュタグを
    スコアリング＋カテゴリバランスを考慮して最大 max_count 個抽出する。
    """
    excluded = set(exclude or set())
    headings_text = "\n".join(extract_headings(article_md))

    norm_theme = _apply_variant_normalization(theme)
    norm_title = _apply_variant_normalization(article_title)
    norm_headings = _apply_variant_normalization(headings_text)
    norm_body = _apply_variant_normalization(article_md)

    # テキスト内の略語（TUG, LSS, TKA 等）も正規化キーワードとしてスコア集計
    scores: dict[str, int] = {}
    categories: dict[str, str] = {}

    def _add_score(kw: str, pts: int, cat: str) -> None:
        norm_kw = normalize_hashtag(kw)
        if not norm_kw or norm_kw in excluded:
            return
        scores[norm_kw] = scores.get(norm_kw, 0) + pts
        categories.setdefault(norm_kw, cat)

    # 1. カタログ語の直接照合
    for kw, cat in CLINICAL_KEYWORD_CATALOG:
        norm_kw = normalize_hashtag(kw)
        if not norm_kw or norm_kw in excluded:
            continue
        pts = 0
        if norm_kw in norm_theme:
            pts += 14
        if norm_kw in norm_title:
            pts += 11
        if norm_kw in norm_headings:
            pts += 7
        body_hits = norm_body.count(norm_kw)
        if body_hits > 0:
            pts += min(body_hits * 2, 8)
        if pts > 0:
            _add_score(norm_kw, pts, cat)

    # 2. 略語トークンの照合（例: 本文に TUG / LSS / TKA / ROM 等がある場合）
    catalog_cat_map = {normalize_hashtag(k): c for k, c in CLINICAL_KEYWORD_CATALOG}
    sections = (
        (norm_theme, 14),
        (norm_title, 11),
        (norm_headings, 7),
        (norm_body, 2),
    )
    for text_part, weight in sections:
        if not text_part:
            continue
        hits_in_section: dict[str, int] = {}
        for m in _ABBREV_TOKEN_RE.finditer(text_part):
            tok = m.group(1).lower()
            if tok in HASHTAG_ABBREVIATION_MAP:
                canonical = normalize_hashtag(HASHTAG_ABBREVIATION_MAP[tok])
                if canonical and canonical not in excluded:
                    hits_in_section[canonical] = hits_in_section.get(canonical, 0) + 1
        for canonical, cnt in hits_in_section.items():
            pts = weight if weight >= 7 else min(cnt * weight, 6)
            _add_score(canonical, pts, catalog_cat_map.get(canonical, "other"))

    # スコア順 → 文字数（具体性）順でソート
    ranked = sorted(
        scores.items(),
        key=lambda item: (-item[1], -len(item[0]), item[0]),
    )

    # カテゴリ多様性を緩やかに考慮しつつ、高スコアから最大 max_count 個を選定
    selected: list[str] = []
    cat_counts: dict[str, int] = {}

    # 1パス目: 同カテゴリ最大2個までで上位から選定
    for kw, _ in ranked:
        if len(selected) >= max_count:
            break
        if _is_redundant_overlap(kw, selected):
            continue
        cat = categories.get(kw, "other")
        if cat_counts.get(cat, 0) >= 2:
            continue
        selected.append(kw)
        cat_counts[cat] = cat_counts.get(cat, 0) + 1

    # 2パス目: まだ max_count 未満ならカテゴリ制限を外して上位から補完（本文実在語のみ）
    if len(selected) < max_count:
        for kw, _ in ranked:
            if len(selected) >= max_count:
                break
            if _is_redundant_overlap(kw, selected):
                continue
            selected.append(kw)

    return selected


def generate_note_hashtags(
    theme: str,
    article_title: str,
    article_md: str,
    llm_hashtags: list[str] | None = None,
    *,
    min_tags: int = DEFAULT_MIN_TAGS,
    max_tags: int = DEFAULT_MAX_TAGS,
) -> list[str]:
    """
    note.com 下書き用のハッシュタグ（先頭 '#' なし）を最大 max_tags（既定8）個生成する。
    - 固定タグ（3個）: 理学療法士, 作業療法士, リハビリテーション
    - 可変タグ（4〜5個）: LLM候補（本文根拠あり・正規化済み）＋本文からの決定的抽出
    - 本文にない語や抽象語は無理に追加しない
    """
    tags: list[str] = []
    seen: set[str] = set()

    # 1. 固定タグ（3個）
    for fixed in FIXED_NOTE_HASHTAGS:
        norm = normalize_hashtag(fixed)
        if norm and norm not in seen:
            tags.append(norm)
            seen.add(norm)

    fixed_count = len(tags)

    combined_norm = _apply_variant_normalization(
        "\n".join([theme or "", article_title or "", article_md or ""])
    )
    combined_lower = combined_norm.lower()

    # 2. LLM候補の検証・正規化（本文根拠チェック付き）
    for raw in (llm_hashtags or []):
        if len(tags) >= max_tags:
            break
        norm = normalize_hashtag(raw)
        if not norm or norm in seen:
            continue
        if not _is_grounded_in_text(norm, combined_norm, combined_lower):
            continue
        if _is_redundant_overlap(norm, tags[fixed_count:]):
            continue
        tags.append(norm)
        seen.add(norm)

    # 3. 決定的抽出で可変タグを補完（最大 max_tags 個まで、本文根拠ありのみ）
    if len(tags) < max_tags:
        need = max_tags - len(tags)
        extracted = extract_variable_hashtags_from_text(
            theme,
            article_title,
            article_md,
            exclude=seen,
            max_count=need + 4,  # 重複除外を見込んで少し多めに取得
        )
        for kw in extracted:
            if len(tags) >= max_tags:
                break
            if kw in seen or _is_redundant_overlap(kw, tags[fixed_count:]):
                continue
            tags.append(kw)
            seen.add(kw)

    # ※ 本文にない語や抽象語の無理なフォールバック補完は行わない
    _ = min_tags  # バリデーション側で推奨下限(7)として参照
    return tags[:max_tags]


def format_hashtags_for_display(hashtags: list[str]) -> list[str]:
    """レポート・ログ表示用に先頭 '#' を1つだけ付与したリストを返す。"""
    formatted: list[str] = []
    for raw in hashtags:
        clean = re.sub(r"^[#＃\s]+", "", str(raw or "")).strip()
        if clean:
            formatted.append(f"#{clean}")
    return formatted


def validate_hashtags(
    hashtags: list[str],
    *,
    min_tags: int = DEFAULT_MIN_TAGS,
    max_tags: int = DEFAULT_MAX_TAGS,
) -> dict[str, Any]:
    """抽出結果がルール（7〜8個・固定3個・#なし・重複なし・禁止語なし）を満たすか検証する。"""
    errors: list[str] = []
    warnings: list[str] = []

    if len(hashtags) > max_tags:
        errors.append(f"タグ数が上限({max_tags})を超過しています: {len(hashtags)}個")
    if len(hashtags) < min_tags:
        warnings.append(f"タグ数が推奨下限({min_tags})未満です: {len(hashtags)}個（本文の具体語が少ない可能性）")

    for fixed in FIXED_NOTE_HASHTAGS:
        if fixed not in hashtags:
            errors.append(f"固定タグが欠落しています: {fixed}")

    seen: set[str] = set()
    for tag in hashtags:
        if tag.startswith("#") or tag.startswith("＃"):
            errors.append(f"先頭に '#' が残っています: {tag}")
        if tag in seen:
            errors.append(f"重複タグがあります: {tag}")
        seen.add(tag)
        if tag in HASHTAG_STOPWORDS or tag.lower() in HASHTAG_STOPWORDS:
            errors.append(f"抽象語/ストップワードが含まれています: {tag}")
        if any(ng in tag for ng in HASHTAG_FORBIDDEN_SUBSTRINGS):
            errors.append(f"禁止語が含まれています: {tag}")

    return {
        "ok": len(errors) == 0,
        "count": len(hashtags),
        "in_target_range": min_tags <= len(hashtags) <= max_tags,
        "fixed_count": sum(1 for t in hashtags if t in FIXED_NOTE_HASHTAGS),
        "variable_count": sum(1 for t in hashtags if t not in FIXED_NOTE_HASHTAGS),
        "errors": errors,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# note.com Playwright 下書きタグ入力・下書き保存（公開厳禁）
# ---------------------------------------------------------------------------

NOTE_HASHTAG_INPUT_SELECTORS: tuple[str, ...] = (
    'input[placeholder*="ハッシュタグ"]',
    'input[placeholder*="タグを追加"]',
    'input[placeholder*="タグを入力"]',
    'input[placeholder*="タグ"]',
    'input[aria-label*="ハッシュタグ"]',
    'input[aria-label*="タグ"]',
    '[data-testid*="hashtag"] input',
    '[class*="hashtag" i] input',
    '[class*="tagInput" i] input',
    '[role="dialog"] input[role="combobox"]',
)

NOTE_SETTINGS_OPEN_SELECTORS: tuple[str, ...] = (
    'button:has-text("公開に進む")',
    'button:has-text("公開設定")',
    'button:has-text("投稿設定")',
)

NOTE_DRAFT_SAVE_SELECTORS: tuple[str, ...] = (
    'button:has-text("下書き保存")',
    'button:has-text("一時保存")',
)

NOTE_SETTINGS_CLOSE_SELECTORS: tuple[str, ...] = (
    'button:has-text("編集に戻る")',
    'button:has-text("閉じる")',
    'button[aria-label="閉じる"]',
)

FORBIDDEN_PUBLISH_LABELS: tuple[str, ...] = (
    "公開する",
    "投稿する",
    "公開を確定",
    "今すぐ公開",
    "予約投稿",
)


def _find_first_visible_locator(page: Any, selectors: tuple[str, ...], timeout_ms: int = 2500) -> Any | None:
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            loc.wait_for(state="visible", timeout=timeout_ms)
            return loc
        except Exception:
            continue
    return None


def _get_registered_hashtag_texts(page: Any) -> set[str]:
    """現在画面上にチップとして登録されているハッシュタグ文字列を収集する。"""
    try:
        texts = page.evaluate(
            """() => {
                const results = [];
                const nodes = document.querySelectorAll(
                    '[class*="hashtag" i], [class*="tag" i], [data-testid*="hashtag"], [data-testid*="tag"]'
                );
                for (const el of nodes) {
                    const t = (el.innerText || el.textContent || '').trim();
                    if (t && t.length <= 40) results.push(t);
                }
                return results;
            }"""
        )
    except Exception:
        return set()

    found: set[str] = set()
    for raw in texts or []:
        for line in str(raw).splitlines():
            clean = re.sub(r"^[#＃\s]+", "", line).strip()
            clean = re.sub(r"[×✕xX]$", "", clean).strip()
            if clean:
                found.add(clean)
    return found


def input_note_hashtags_playwright(page: Any, hashtags: list[str]) -> dict[str, Any]:
    """
    note.com の公開設定/投稿設定画面内のハッシュタグ入力欄へ、
    先頭 '#' を除去したタグを1つずつ確実に入力・DOM登録確認する。
    公開系ボタン（「公開する」「投稿する」等）は絶対に押下しない。
    """
    clean_tags: list[str] = []
    seen: set[str] = set()
    for raw in hashtags:
        bare = re.sub(r"^[#＃\s]+", "", str(raw or "")).strip()
        if bare and bare not in seen:
            clean_tags.append(bare)
            seen.add(bare)
    if not clean_tags:
        return {"entered": [], "verified": [], "skipped_existing": [], "failed": []}

    tag_input = _find_first_visible_locator(page, NOTE_HASHTAG_INPUT_SELECTORS, timeout_ms=1500)
    if tag_input is None:
        settings_btn = _find_first_visible_locator(page, NOTE_SETTINGS_OPEN_SELECTORS, timeout_ms=5000)
        if settings_btn is None:
            raise RuntimeError("note.com の公開設定ボタン（ハッシュタグ入力欄を開くボタン）が見つかりませんでした。")
        settings_btn.click()
        page.wait_for_timeout(1500)
        tag_input = _find_first_visible_locator(page, NOTE_HASHTAG_INPUT_SELECTORS, timeout_ms=6000)
        if tag_input is None:
            raise RuntimeError("note.com の公開設定画面内にハッシュタグ入力欄が見つかりませんでした。")

    existing = _get_registered_hashtag_texts(page)
    entered: list[str] = []
    verified: list[str] = []
    skipped_existing: list[str] = []
    failed: list[str] = []

    for bare_tag in clean_tags:
        if bare_tag in existing:
            skipped_existing.append(bare_tag)
            verified.append(bare_tag)
            continue

        committed = False
        # 最大2回試行（1回目: fill + Enter / 2回目: type + Enter）
        for attempt in range(2):
            tag_input.click()
            tag_input.fill("")
            page.wait_for_timeout(120)
            if attempt == 0:
                tag_input.fill(bare_tag)
            else:
                tag_input.type(bare_tag, delay=35)
            page.wait_for_timeout(300)
            tag_input.press("Enter")
            page.wait_for_timeout(450)

            try:
                remaining_val = (tag_input.input_value() or "").strip()
            except Exception:
                remaining_val = ""

            current_chips = _get_registered_hashtag_texts(page)
            if bare_tag in current_chips or remaining_val == "":
                committed = True
                existing = current_chips
                break

        if committed:
            entered.append(bare_tag)
            verified.append(bare_tag)
        else:
            failed.append(bare_tag)

    return {
        "entered": entered,
        "verified": verified,
        "skipped_existing": skipped_existing,
        "failed": failed,
    }


def _click_draft_save_safely(page: Any) -> dict[str, Any]:
    """
    既存のセーフガードを厳守し、「下書き保存」ボタンのみをクリックする。
    公開設定モーダル内に「下書き保存」がある場合はモーダルを閉じずに優先押下する（タグ保持のため）。
    """
    saved_in_modal = True
    draft_btn = _find_first_visible_locator(page, NOTE_DRAFT_SAVE_SELECTORS, timeout_ms=2500)
    if draft_btn is None:
        saved_in_modal = False
        close_btn = _find_first_visible_locator(page, NOTE_SETTINGS_CLOSE_SELECTORS, timeout_ms=2500)
        if close_btn is not None:
            close_btn.click()
        else:
            page.keyboard.press("Escape")
        page.wait_for_timeout(800)
        draft_btn = _find_first_visible_locator(page, NOTE_DRAFT_SAVE_SELECTORS, timeout_ms=5000)
        if draft_btn is None:
            raise RuntimeError("note.com の「下書き保存」ボタンが見つかりませんでした。")

    btn_label = (draft_btn.inner_text() or "").strip()
    if any(forbidden in btn_label for forbidden in FORBIDDEN_PUBLISH_LABELS):
        raise RuntimeError(f"安全停止: 公開系ボタン（{btn_label}）は絶対に押下しません。")

    draft_btn.click()
    page.wait_for_timeout(2500)
    return {
        "saved": True,
        "button_label": btn_label,
        "saved_in_settings_modal": saved_in_modal,
    }


def save_draft_to_note_playwright(
    *,
    title: str,
    body_markdown: str,
    hashtags: list[str],
    note_editor_url: str = "https://note.com/notes/new",
    cdp_url: str = "",
    user_data_dir: str = "",
    storage_state_path: str = "",
    headless: bool = False,
) -> dict[str, Any]:
    """
    Playwright で note.com に下書き（タイトル・本文・ハッシュタグ7〜8個）を保存する。
    厳格に「下書き保存」のみを実行し、「公開する」「投稿する」は絶対に押下しない。
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright がインストールされていません。"
            "ローカルで note 自動下書き保存を使う場合は `pip install playwright && playwright install chromium` を実行してください。"
        ) from exc

    body_text = re.sub(r"^\s*#\s+[^\n]+\n*", "", body_markdown or "").strip()

    with sync_playwright() as p:
        browser = None
        context = None
        close_browser = True

        if cdp_url:
            browser = p.chromium.connect_over_cdp(cdp_url)
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            close_browser = False
        elif user_data_dir:
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(Path(user_data_dir).expanduser()),
                headless=headless,
            )
        else:
            browser = p.chromium.launch(headless=headless)
            ctx_kwargs: dict[str, Any] = {}
            if storage_state_path and Path(storage_state_path).expanduser().exists():
                ctx_kwargs["storage_state"] = str(Path(storage_state_path).expanduser())
            context = browser.new_context(**ctx_kwargs)

        try:
            page = context.new_page()
            page.goto(note_editor_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(2000)

            if "login" in page.url.lower():
                raise RuntimeError(
                    "note.com にログインされていません。--note-cdp-url / --note-user-data-dir / "
                    "--note-storage-state でログイン済みセッションを指定してください。"
                )

            # 1. タイトル入力
            if title:
                title_input = _find_first_visible_locator(
                    page,
                    (
                        'textarea[placeholder*="タイトル"]',
                        'input[placeholder*="タイトル"]',
                        '[aria-label*="タイトル"]',
                    ),
                    timeout_ms=8000,
                )
                if title_input is None:
                    raise RuntimeError("note.com エディタのタイトル入力欄が見つかりませんでした。")
                title_input.click()
                title_input.fill(title)
                page.wait_for_timeout(400)

            # 2. 本文入力
            if body_text:
                body_editor = _find_first_visible_locator(
                    page,
                    (
                        '.ProseMirror[contenteditable="true"]',
                        '[role="textbox"][contenteditable="true"]',
                        'div[contenteditable="true"]',
                    ),
                    timeout_ms=8000,
                )
                if body_editor is None:
                    raise RuntimeError("note.com エディタの本文入力欄が見つかりませんでした。")
                body_editor.click()
                url_line_re = re.compile(r"^(https://note\.com/benita_pt/n/[a-zA-Z0-9]+)$", re.MULTILINE)
                parts = url_line_re.split(body_text)
                for idx_part, part in enumerate(parts):
                    if not part:
                        continue
                    if idx_part % 2 == 1:
                        page.keyboard.insert_text(part.strip())
                        page.keyboard.press("Enter")
                        page.wait_for_timeout(1200)
                    else:
                        page.keyboard.insert_text(part)
                        page.wait_for_timeout(300)
                page.wait_for_timeout(800)

            # 3. 公開設定画面でハッシュタグ入力（#重複なし＋DOM登録検証）
            tag_result = input_note_hashtags_playwright(page, hashtags)
            page.wait_for_timeout(500)

            # 4. 下書き保存のみ実行（公開厳禁セーフガード）
            save_result = _click_draft_save_safely(page)

            return {
                "saved": save_result["saved"],
                "saved_in_settings_modal": save_result["saved_in_settings_modal"],
                "url": page.url,
                "hashtags": tag_result["verified"],
                "hashtags_formatted": format_hashtags_for_display(tag_result["verified"]),
                "tag_input_detail": tag_result,
            }
        finally:
            if close_browser:
                if context is not None:
                    context.close()
                if browser is not None:
                    browser.close()


# ---------------------------------------------------------------------------
# CLI / ドライランテスト
# ---------------------------------------------------------------------------

def _extract_title_from_markdown(md_text: str) -> str:
    for line in (md_text or "").splitlines():
        m = re.match(r"^\s*#\s+(.+?)\s*$", line)
        if m:
            return m.group(1).strip()
    return ""


SAMPLE_CASES: list[dict[str, Any]] = [
    {
        "name": "運動器系サンプル1：TKA術後の伸展制限と歩行分析",
        "theme": "TKA術後の膝伸展制限と歩行分析・大腿四頭筋トレーニング",
        "title": "TKA術後の膝伸展制限をどう見極めるか？歩行分析と大腿四頭筋への運動療法",
        "body": (
            "人工膝関節全置換術（TKA）後の患者さんで、屈曲角度ばかりに目が行き、"
            "伸展制限を見落としたまま歩行訓練を進めると、立脚期の歩行障害が長引くことがあります。\n\n"
            "## 関節可動域（ROM）とTUGテストの臨床判断\n"
            "ROM測定で膝伸展-5°が残存すると、大腿四頭筋の遠心性収縮が働きにくくなり、"
            "TUGテストの所要時間延長や転倒リスク上昇につながります。\n\n"
            "## ベッドサイドでの運動療法と荷重訓練\n"
            "徒手療法で膝蓋上嚢の滑走性を確認したうえで、大腿四頭筋の筋力トレーニングと歩行分析を組み合わせます。\n"
        ),
        "llm_tags": [
            "#理学療法士",
            "勉強",
            "解説",
            "TKA",
            "TUG",
            "ROM",
            "まとめ",
            "臨床",
            "脳卒中",  # 本文にない語（除外されるべき）
            "若手理学療法士",  # 経験年数禁止語（除外されるべき）
        ],
    },
    {
        "name": "運動器系サンプル2：腰部脊柱管狭窄症（LSS）の間欠性跛行と体幹機能",
        "theme": "LSS（腰部脊柱管狭窄症）の間欠性跛行に対する骨盤前傾制御と体幹機能評価",
        "title": "LSSの間欠性跛行はなぜ起きる？骨盤前傾・体幹機能の評価と運動療法",
        "body": (
            "腰部脊柱管狭窄症（LSS）の患者さんで、連続歩行距離が伸び悩む背景には、"
            "腰椎伸展ストレスを増やす骨盤前傾と体幹機能の低下が関わります。\n\n"
            "## 間欠性跛行と5xSTS・歩行分析の確認\n"
            "5xSTSや歩行分析で立脚後期の股関節伸展不足と代償動作を確認し、"
            "腹横筋・多裂筋の協調性を評価します。\n\n"
            "## 運動療法と負荷設定\n"
            "骨盤後傾方向へのコントロール練習と歩行訓練を段階的に組み立てます。\n"
        ),
        "llm_tags": [
            "LSS",
            "5xSTS",
            "重要",
            "知識",
            "#間欠性跛行",
            "骨盤前傾",
            "中臀筋",  # 本文にない語（除外されるべき）
        ],
    },
]


def run_sample_dry_run() -> int:
    all_ok = True
    for case in SAMPLE_CASES:
        tags = generate_note_hashtags(
            theme=case["theme"],
            article_title=case["title"],
            article_md=case["body"],
            llm_hashtags=case["llm_tags"],
        )
        check = validate_hashtags(tags)
        if not (check["ok"] and check["in_target_range"]):
            all_ok = False
        print("=" * 72)
        print(f"【ケース】{case['name']}")
        print(f"  入力LLM候補（ノイズ・略語・本文外語含む）: {case['llm_tags']}")
        print(f"  抽出・正規化タグ（note入力用・#なし）    : {tags}")
        print(f"  表示用タグ（#付き）                      : {format_hashtags_for_display(tags)}")
        print(
            f"  検証結果: ok={check['ok']}, count={check['count']} "
            f"(固定={check['fixed_count']}, 可変={check['variable_count']}), "
            f"in_range_7_8={check['in_target_range']}"
        )
        if check["errors"]:
            print(f"  エラー  : {check['errors']}")
        if check["warnings"]:
            print(f"  警告    : {check['warnings']}")
    print("=" * 72)
    return 0 if all_ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="note.com 下書き用ハッシュタグ（7〜8個）の自動抽出・正規化・Playwright入力ツール"
    )
    parser.add_argument("--article", type=str, default="", help="記事Markdownファイルのパス")
    parser.add_argument("--theme", type=str, default="", help="記事テーマ")
    parser.add_argument("--title", type=str, default="", help="記事タイトル（未指定時はMarkdownのH1から抽出）")
    parser.add_argument("--llm-tags", type=str, default="", help="カンマ区切りのLLM生成タグ候補")
    parser.add_argument("--out", type=str, default="", help="結果JSONの保存先パス")
    parser.add_argument("--json", action="store_true", help="JSON形式で標準出力へ出力")
    parser.add_argument("--sample", action="store_true", help="運動器系サンプル本文でドライランテストを実行")
    parser.add_argument("--save-note-draft", action="store_true", help="Playwrightでnote.comに下書き保存（公開厳禁）")
    parser.add_argument("--note-url", type=str, default="https://note.com/notes/new", help="noteエディタURL")
    parser.add_argument("--note-cdp-url", type=str, default="", help="接続先Chrome CDP URL")
    parser.add_argument("--note-user-data-dir", type=str, default="", help="Playwright persistent user data dir")
    parser.add_argument("--note-storage-state", type=str, default="", help="Playwright storage_state JSON path")
    parser.add_argument("--headless", action="store_true", help="Playwrightをヘッドレスで起動")
    args = parser.parse_args(argv)

    if args.sample:
        return run_sample_dry_run()

    article_md = ""
    if args.article:
        p = Path(args.article)
        if not p.exists():
            print(f"[ERROR] 記事ファイルが見つかりません: {p}", file=sys.stderr)
            return 1
        article_md = p.read_text(encoding="utf-8")

    title = args.title or _extract_title_from_markdown(article_md)
    llm_tags = [t.strip() for t in args.llm_tags.split(",") if t.strip()] if args.llm_tags else None

    tags = generate_note_hashtags(
        theme=args.theme,
        article_title=title,
        article_md=article_md,
        llm_hashtags=llm_tags,
    )
    validation = validate_hashtags(tags)
    result: dict[str, Any] = {
        "theme": args.theme,
        "title": title,
        "hashtags": tags,
        "hashtags_formatted": format_hashtags_for_display(tags),
        "validation": validation,
    }

    if args.save_note_draft:
        draft_res = save_draft_to_note_playwright(
            title=title,
            body_markdown=article_md,
            hashtags=tags,
            note_editor_url=args.note_url,
            cdp_url=args.note_cdp_url,
            user_data_dir=args.note_user_data_dir,
            storage_state_path=args.note_storage_state,
            headless=args.headless,
        )
        result["note_draft"] = draft_res

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"抽出タグ（{validation['count']}個・note入力用）: {tags}")
        print(f"表示用タグ: {' '.join(result['hashtags_formatted'])}")
        print(f"検証結果: ok={validation['ok']} (固定={validation['fixed_count']}, 可変={validation['variable_count']})")

    return 0 if validation["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
