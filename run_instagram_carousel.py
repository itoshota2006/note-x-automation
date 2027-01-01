#!/usr/bin/env python3
"""
Instagram Carousel (5 Slides, 4:5 1080x1350px) Draft Generator + Gmail Sender

Generates a complete Instagram carousel draft package from a PUBLISHED note.com article:
  - Slide 1: 4-panel manga script ("導入・臨床あるある") + English image generation prompt
  - Slide 2: 4-panel manga script ("気づき・解決編") + English image generation prompt
  - Slides 3-5: Auto-rendered 4:5 (1080x1350px) dark-navy (#0F172A) summary/save PNGs
  - Caption: 2-line hook, save prompt, published note URL guidance, 7-8 hashtags (incl. #作業療法士)
  - Delivery: Gmail with subject "【Instagram下書き】<記事タイトル>" + 3 PNG attachments (no auto-posting)

Protects existing X automation completely (separate state file, output directory, and workflow).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

JST = timezone(timedelta(hours=9))
BASE_DIR = Path(__file__).resolve().parent
IG_STATE_FILE = BASE_DIR / "ig_rotation_state.json"
IG_OUTPUT_DIR = BASE_DIR / "ig_output"
RECIPIENT = os.environ.get("RECIPIENT_EMAIL", "itoshota2006@gmail.com")

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from ig_carousel_renderer import (  # noqa: E402
    InstagramSlideItem,
    InstagramSlideSpec,
    generate_ig_slide_files,
    resolve_palette_for_article,
)
from run_daily_x import (  # noqa: E402
    ARTICLES,
    has_already_sent_today,
    is_article_published_static,
    load_article_statuses_from_md,
    send_email,
    verify_note_article_published,
)
from theme_cooldown import (  # noqa: E402
    DEFAULT_COOLDOWN_DAYS,
    collect_recent_theme_tags,
    extract_theme_tags,
)
from x_card_renderer import (  # noqa: E402
    _call_llm_text,
    _extract_json_object,
    get_last_llm_error,
    strip_html,
)

# ---------------------------------------------------------------------------
# Fixed Character & Manga Layout Rules (Benita PT)
# ---------------------------------------------------------------------------

BENITA_CHARACTER_SPEC_EN = (
    "Main character Benita (Japanese male physical therapist in his late 20s to early 30s): "
    "center-parted wavy dark brown to black hair with light movement at the tips; "
    "prominent thick black-rimmed Wellington/Boston-style glasses; "
    "dark navy medical scrub (#0F172A); "
    "square orange name patch on the left chest reading 'ベニタ'; "
    "orange smartwatch on the left wrist; "
    "orange patterned neck strap/lanyard; "
    "colored pens clipped in the chest pocket; "
    "small dark stud earring in the left ear; "
    "light chin beard (subtle goatee)."
)

MANGA_LAYOUT_SPEC_EN = (
    "Layout & composition: vertical 4:5 aspect ratio (1080x1350px), "
    "clean modern Japanese clinical manga illustration style, "
    "thick bold black panel borders arranged in a crisp 2x2 four-panel grid "
    "(Panel 1 top-left, Panel 2 top-right, Panel 3 bottom-left, Panel 4 bottom-right). "
    "At the very top, a clean header bar displaying the Japanese title "
    "'理学療法士ベニタの臨床マンガ' next to a circular portrait icon of Benita. "
    "CRITICAL SPEECH BUBBLE RULE: Every single speech bubble in all 4 panels MUST be "
    "completely blank solid white with NO text, NO letters, NO Japanese characters, "
    "and NO symbols inside (empty white speech bubbles only for later manual lettering)."
)

MANDATORY_HASHTAG = "#作業療法士"
DEFAULT_BASE_HASHTAGS = [
    "#理学療法士",
    "#作業療法士",
    "#リハビリテーション",
    "#臨床推論",
    "#理学療法士の勉強",
]

DOMAIN_HASHTAG_RULES: list[tuple[tuple[str, ...], list[str]]] = [
    (("転子部", "頸部骨折", "大腿骨", "骨折", "術後"), ["#整形外科リハ", "#大腿骨近位部骨折", "#早期離床"]),
    (("TKA", "人工膝", "膝OA", "変形性膝"), ["#膝関節リハ", "#整形外科リハ", "#運動療法"]),
    (("BBS", "片脚立位", "バランス", "転倒", "重心"), ["#バランス評価", "#転倒予防", "#動作分析"]),
    (("TUG", "歩行", "起立", "立ち上がり", "座位"), ["#歩行分析", "#動作分析", "#基本動作"]),
    (("Alb", "アルブミン", "CRP", "栄養", "Hb", "貧血"), ["#リスク管理", "#検査値", "#リハ栄養"]),
    (("腰椎", "圧迫骨折", "脊柱管狭窄", "頸椎", "脊髄症"), ["#脊椎リハ", "#神経リハ", "#リスク管理"]),
]


# ---------------------------------------------------------------------------
# State & Past Article Context Helpers
# ---------------------------------------------------------------------------


def load_ig_state(state_path: Path = IG_STATE_FILE) -> dict[str, Any]:
    if state_path.exists():
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("history", [])
                return data
        except Exception:
            pass
    return {
        "description": "Instagramカルーセル（週3回 火・木・土 19:00 JST）配信履歴・ローテーション台帳",
        "timezone": "Asia/Tokyo",
        "schedule_jst": "19:00 (Tue/Thu/Sat)",
        "schedule_cron_utc": "0 10 * * 2,4,6",
        "recipient_email": RECIPIENT,
        "last_sent_date_jst": "",
        "history": [],
    }


def save_ig_state(state: dict[str, Any], state_path: Path = IG_STATE_FILE) -> None:
    state_path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_past_article_detail(base_dir: Path, article_key: str) -> str:
    """Extract the detailed markdown block for `article_key` from past_articles.md."""
    md_path = base_dir / "past_articles.md"
    if not md_path.exists() or not article_key:
        return ""
    text = md_path.read_text(encoding="utf-8")
    sections = re.split(r"\n(?=###\s+)", text)
    for sec in sections:
        if f"`{article_key}`" in sec and sec.lstrip().startswith("###"):
            return sec.strip()[:2600]
    return ""


def _clean_plain(text: Any) -> str:
    return re.sub(r"\s+", " ", strip_html(str(text or ""))).strip()


def _extract_article_source_summary(article: dict[str, Any], detail_md: str) -> str:
    lines: list[str] = [
        f"記事タイトル: {article.get('title', '')}",
        f"公開URL: {article.get('url', '')}",
        f"カテゴリバッジ: {article.get('badge', '')}",
    ]
    if article.get("header_msg"):
        lines.append(f"コアメッセージ: {_clean_plain(article.get('header_msg'))}")
    if article.get("post"):
        lines.append("要約メモ:\n" + str(article.get("post")).strip())
    for k_prefix in ("box1", "box2"):
        t = _clean_plain(article.get(f"{k_prefix}_title"))
        d = _clean_plain(article.get(f"{k_prefix}_desc"))
        p = _clean_plain(article.get(f"{k_prefix}_point"))
        if t or d or p:
            lines.append(f"- {t}: {d} / {p}")
    if article.get("mid_text"):
        lines.append(f"批判的吟味・重要視点: {_clean_plain(article.get('mid_text'))} / {_clean_plain(article.get('mid_note'))}")
    steps = article.get("steps") or []
    if steps:
        lines.append("臨床ステップ:")
        for st in steps:
            if isinstance(st, (list, tuple)) and len(st) >= 3:
                lines.append(f"  * {st[0]} {st[1]}: {_clean_plain(st[2])}")
    x_card = article.get("x_card") or {}
    if isinstance(x_card, dict) and x_card.get("elements"):
        lines.append(f"図解要点({x_card.get('conclusion_title', '')}):")
        for el in x_card.get("elements", []):
            if isinstance(el, dict):
                lines.append(f"  * {el.get('focus', '')}: {el.get('interpretation', '')}")
    if detail_md:
        lines.append("\n--- past_articles.md 詳細 ---\n" + detail_md)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Published-Only Article Selection (Double Guard: Static + Live HTTP)
# ---------------------------------------------------------------------------


def select_next_instagram_article(
    ig_state: dict[str, Any],
    *,
    today_str: str | None = None,
    cooldown_days: int = DEFAULT_COOLDOWN_DAYS,
    verify_live: bool = True,
    article_key: str = "",
    base_dir: Path = BASE_DIR,
) -> dict[str, Any]:
    """
    Select 1 PUBLISHED note article for Instagram carousel generation.
      - Guard 1 (static): ARTICLES.status == 'published' AND not 'draft' in past_articles.md.
      - Guard 2 (live):   HTTP 200 without unpublished/404 markers (when verify_live=True).
      - Rotation:         Never-used published articles first, then oldest delivery date ascending,
                          respecting recent theme cooldown where possible.
    """
    md_statuses = load_article_statuses_from_md(base_dir)

    if article_key:
        target = next((a for a in ARTICLES if a.get("key") == article_key), None)
        if not target:
            raise RuntimeError(f"指定された記事キー '{article_key}' が ARTICLES に見つかりません。")
        ok_static, reason_static = is_article_published_static(target, md_statuses)
        if not ok_static:
            raise RuntimeError(
                f"指定記事 '{article_key}' は下書き/未公開のため除外されました ({reason_static})。"
            )
        if verify_live:
            ok_live, reason_live = verify_note_article_published(str(target.get("url") or ""))
            if not ok_live:
                raise RuntimeError(
                    f"指定記事 '{article_key}' の公開URL検証に失敗しました ({reason_live})。"
                )
        return target

    eligible: list[dict[str, Any]] = []
    for art in ARTICLES:
        ok_static, reason_static = is_article_published_static(art, md_statuses)
        if not ok_static:
            print(f"[ig][status-guard] Skipped unpublished '{art['key']}': {reason_static}")
            continue
        eligible.append(art)

    if not eligible:
        raise RuntimeError("公開済み（status='published'）のnote記事候補が1件も見つかりませんでした。")

    history = ig_state.get("history", [])
    last_used_date = {a["key"]: "0000-00-00" for a in eligible}
    last_used_idx = {a["key"]: -1 for a in eligible}
    for idx, h in enumerate(history):
        if not isinstance(h, dict):
            continue
        k = h.get("key")
        if k in last_used_date:
            d = str(h.get("date") or "0000-00-00")
            if d >= last_used_date[k]:
                last_used_date[k] = d
            last_used_idx[k] = idx

    sorted_articles = sorted(
        eligible,
        key=lambda a: (last_used_date[a["key"]], last_used_idx[a["key"]]),
    )
    recent_tags = collect_recent_theme_tags(
        ig_state,
        today_str=today_str,
        days=cooldown_days,
    )

    live_cache: dict[str, tuple[bool, str]] = {}

    def _is_live(art: dict[str, Any]) -> bool:
        if not verify_live:
            return True
        url = str(art.get("url") or "").strip()
        if url not in live_cache:
            live_cache[url] = verify_note_article_published(url)
        ok, reason = live_cache[url]
        if not ok:
            print(f"[ig][url-guard] Skipped '{art['key']}' ({url}): {reason}")
            return False
        print(f"[ig][url-guard] Verified published '{art['key']}' ({url}): {reason}")
        return True

    for art in sorted_articles:
        art_tags = extract_theme_tags(
            str(art.get("title") or ""),
            str(art.get("badge") or ""),
            str(art.get("header_msg") or ""),
        )
        if art_tags & recent_tags:
            print(
                f"[ig][cooldown] Skipped '{art['key']}' ({art['title'][:28]}): "
                f"overlap with recent tags {sorted(art_tags & recent_tags)}"
            )
            continue
        if _is_live(art):
            return art

    for art in sorted_articles:
        if _is_live(art):
            return art

    raise RuntimeError("公開済み（status='published' かつ HTTP 200）の有効なnote記事候補が見つかりませんでした。")


# ---------------------------------------------------------------------------
# English Image Prompt Builder (Always Enforces Fixed Character & Layout Rules)
# ---------------------------------------------------------------------------


def build_manga_english_prompt(
    slide_number: int,
    role_en: str,
    theme_en: str,
    panels: list[dict[str, Any]],
) -> str:
    panel_lines: list[str] = []
    positions = [
        "Panel 1 (top-left)",
        "Panel 2 (top-right)",
        "Panel 3 (bottom-left)",
        "Panel 4 (bottom-right)",
    ]
    for idx in range(4):
        p = panels[idx] if idx < len(panels) else {}
        scene_en = str(p.get("scene_en") or "").strip()
        expr_en = str(p.get("expression_en") or "").strip()
        if not scene_en:
            scene_en = f"Hospital rehabilitation room clinical scene depicting beat {idx + 1} of {role_en}."
        if expr_en:
            expr_clean = expr_en.rstrip(". ")
            scene_clean = scene_en.rstrip(". ")
            panel_lines.append(f"- {positions[idx]}: {scene_clean}. Expression: {expr_clean}. Include blank white speech bubble(s).")
        else:
            scene_clean = scene_en.rstrip(". ")
            panel_lines.append(f"- {positions[idx]}: {scene_clean}. Include blank white speech bubble(s).")

    return "\n".join(
        [
            f"Japanese 4-panel clinical manga page (Slide {slide_number}/5: {role_en}) about {theme_en}.",
            "",
            f"[Character Design — MUST KEEP CONSISTENT]\n{BENITA_CHARACTER_SPEC_EN}",
            "",
            f"[Page Layout & Bubble Rules — MUST FOLLOW STRICTLY]\n{MANGA_LAYOUT_SPEC_EN}",
            "",
            "[4-Panel Scene Breakdown]",
            *panel_lines,
            "",
            "[Art Style] Crisp clean ink lines, warm hospital rehabilitation lighting, expressive anime/manga faces, subtle cel shading, high readability for Instagram 4:5 mobile feed. No text inside speech bubbles.",
        ]
    )


# ---------------------------------------------------------------------------
# Hashtag Normalization (7-8 tags, MUST include #作業療法士)
# ---------------------------------------------------------------------------


def normalize_hashtags(raw_tags: list[str], article: dict[str, Any]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()

    def _add(tag: str) -> None:
        t = re.sub(r"\s+", "", str(tag or "").strip())
        if not t:
            return
        if not t.startswith("#"):
            t = "#" + t.lstrip("#")
        if len(t) <= 1 or t in seen:
            return
        seen.add(t)
        cleaned.append(t)

    for tag in raw_tags:
        _add(tag)

    if MANDATORY_HASHTAG not in seen:
        cleaned.insert(1 if cleaned else 0, MANDATORY_HASHTAG)
        seen.add(MANDATORY_HASHTAG)

    # Supplement from domain rules and base tags to guarantee 7-8 hashtags
    haystack = " ".join(
        str(article.get(k) or "") for k in ("title", "badge", "header_msg", "post")
    )
    for keywords, tags in DOMAIN_HASHTAG_RULES:
        if any(kw in haystack for kw in keywords):
            for t in tags:
                if len(cleaned) >= 8:
                    break
                _add(t)

    for t in DEFAULT_BASE_HASHTAGS:
        if len(cleaned) >= 8:
            break
        _add(t)

    extra_pool = ["#リハビリ", "#セラピスト", "#PT", "#OT", "#臨床の知恵"]
    for t in extra_pool:
        if len(cleaned) >= 7:
            break
        _add(t)

    # Trim to at most 8 while keeping #作業療法士
    if len(cleaned) > 8:
        trimmed = cleaned[:8]
        if MANDATORY_HASHTAG not in trimmed:
            trimmed[-1] = MANDATORY_HASHTAG
        cleaned = trimmed

    return cleaned


# ---------------------------------------------------------------------------
# LLM Generation & Structured Validation
# ---------------------------------------------------------------------------

IG_CAROUSEL_SYSTEM_PROMPT = """あなたは理学療法士（PT）・作業療法士（OT）向けの臨床教育コンテンツ編集長です。
公開済みnote記事の内容をもとに、Instagramカルーセル（全5枚・4:5サイズ）の投稿素材一式を厳密なJSONで作成してください。

【絶対ルール】
1. 出力はJSONオブジェクトのみ（前後に説明文やコードフェンス以外の文字を入れない）。
2. 1枚目（manga_slide_1）は「導入・臨床あるある」の4コマ、2枚目（manga_slide_2）は「気づき・解決編」の4コマとして明確に役割を分ける。
3. 各コマ（panel 1〜4）には以下を含める：
   - panel: 1〜4の整数
   - scene_ja: 日本語の情景・構図描写（1〜2文）
   - scene_en: 英語の画像生成用シーン描写（Benitaと患者/後輩の動作・構図を具体的に、セリフ文字は入れない）
   - dialogue_ja: 吹き出しに入れる自然な日本語セリフ（キャラクター名付き、短くテンポよく）
   - expression_ja: 日本語の表情描写
   - expression_en: 英語の表情描写
4. 3〜5枚目（slides_3_to_5）はスマホで見やすい簡潔なまとめスライド構成にする：
   - slide_3 (layout_type="compare"): 評価の視点・よくある落とし穴（itemsは2〜3個、toneは"ng"/"ok"/"gold"を使い分け）
   - slide_4 (layout_type="steps"): 臨床で使える実践ステップ（itemsは3個、各stepのheadingは14文字以内目安、bodyは36文字以内目安）
   - slide_5 (layout_type="summary"): 保存版まとめ（itemsは3個、note_hintは枠なしシンプルテキスト2行以内）
   - いずれも1項目あたりの文字を詰め込みすぎず、スマホで一目で読める短さに抑える。
5. caption は以下を満たす：
   - hook_lines: 冒頭2行の文字列配列（必ず2要素。臨床のリアルな疑問・ハッとする気づきで興味を引く）
   - body_lines: 2〜4行の短い振り返り・臨床ポイント
   - save_cta: 保存を促す自然な1文
   - note_cta: 公開note記事への誘導文（URL自体は後で差し込むので文章のみ）
   - hashtags: 7〜8個の関連ハッシュタグ配列（必ず "#作業療法士" を含める）
6. 医学的事実・数値は必ず提供された記事情報のみに基づき、記事にない数値やエビデンスを捏造しない。
"""


def _build_llm_user_prompt(article: dict[str, Any], source_summary: str) -> str:
    return f"""以下の公開済みnote記事から、Instagramカルーセル（全5枚）の投稿セットJSONを生成してください。

{source_summary}

出力JSONスキーマ:
{{
  "theme_en": "short English topic phrase for manga prompt",
  "manga_slide_1": {{
    "subtitle_ja": "1枚目の短いテーマ（導入・臨床あるある）",
    "panels": [
      {{
        "panel": 1,
        "scene_ja": "...",
        "scene_en": "...",
        "dialogue_ja": "後輩PT「...」",
        "expression_ja": "...",
        "expression_en": "..."
      }}
    ]
  }},
  "manga_slide_2": {{
    "subtitle_ja": "2枚目の短いテーマ（気づき・解決編）",
    "panels": [
      {{
        "panel": 1,
        "scene_ja": "...",
        "scene_en": "...",
        "dialogue_ja": "ベニタ「...」",
        "expression_ja": "...",
        "expression_en": "..."
      }}
    ]
  }},
  "slides_3_to_5": [
    {{
      "slide_number": 3,
      "role_badge": "評価の視点",
      "title": "スマホで見やすい短めタイトル",
      "lead": "短い補足1行",
      "layout_type": "compare",
      "items": [
        {{"tag": "よくある落とし穴", "heading": "...", "body": "...", "tone": "ng", "icon": "shield"}},
        {{"tag": "見るべき視点", "heading": "...", "body": "...", "tone": "ok", "icon": "target"}}
      ]
    }},
    {{
      "slide_number": 4,
      "role_badge": "臨床ステップ",
      "title": "...",
      "lead": "...",
      "layout_type": "steps",
      "items": [
        {{"tag": "確認1", "heading": "...", "body": "...", "tone": "ok", "icon": "check"}},
        {{"tag": "確認2", "heading": "...", "body": "...", "tone": "ok", "icon": "activity"}},
        {{"tag": "確認3", "heading": "...", "body": "...", "tone": "gold", "icon": "chart"}}
      ]
    }},
    {{
      "slide_number": 5,
      "role_badge": "保存版まとめ",
      "title": "...",
      "lead": "...",
      "layout_type": "summary",
      "items": [
        {{"tag": "要点1", "heading": "...", "body": "...", "tone": "gold", "icon": "check"}},
        {{"tag": "要点2", "heading": "...", "body": "...", "tone": "ok", "icon": "check"}},
        {{"tag": "要点3", "heading": "...", "body": "...", "tone": "ok", "icon": "book"}}
      ],
      "note_hint": "明日の評価前に見返せるよう保存してお使いください\\n詳しい根拠・解説はプロフィールのnote記事へ"
    }}
  ],
  "caption": {{
    "hook_lines": ["1行目フック", "2行目フック"],
    "body_lines": ["本文1", "本文2", "本文3"],
    "save_cta": "保存を促す一文",
    "note_cta": "公開note記事への誘導文",
    "hashtags": ["#理学療法士", "#作業療法士", "...（合計7〜8個）"]
  }}
}}
"""


def _validate_llm_plan(data: dict[str, Any] | None) -> bool:
    if not isinstance(data, dict):
        return False
    for key in ("manga_slide_1", "manga_slide_2"):
        m = data.get(key)
        if not isinstance(m, dict):
            return False
        panels = m.get("panels")
        if not isinstance(panels, list) or len(panels) != 4:
            return False
        for p in panels:
            if not isinstance(p, dict):
                return False
            if not str(p.get("scene_ja") or "").strip() or not str(p.get("dialogue_ja") or "").strip():
                return False
    slides = data.get("slides_3_to_5")
    if not isinstance(slides, list) or len(slides) != 3:
        return False
    for s in slides:
        if not isinstance(s, dict) or not str(s.get("title") or "").strip():
            return False
        items = s.get("items")
        if not isinstance(items, list) or len(items) < 2:
            return False
    cap = data.get("caption")
    if not isinstance(cap, dict):
        return False
    hooks = cap.get("hook_lines")
    if not isinstance(hooks, list) or len(hooks) < 2:
        return False
    return True


def _short_title(text: str, max_len: int = 24) -> str:
    clean = re.sub(r"^【[^】]+】", "", _clean_plain(text)).strip()
    for sep in ("｜", "|", "？", "?"):
        if sep in clean:
            head = clean.split(sep)[0].strip()
            if sep in ("？", "?"):
                head += "？"
            if 6 <= len(head) <= max_len + 4:
                clean = head
                break
            elif len(head) > max_len + 4:
                clean = head
                break
    if len(clean) > max_len:
        # Prefer cutting at punctuation/space if near max_len
        for cut in ("、", "・", " "):
            pos = clean.rfind(cut, 0, max_len)
            if pos >= max_len // 2:
                return clean[:pos]
        return clean[: max_len - 1] + "…"
    return clean


def _clean_heading(text: str, max_len: int = 20) -> str:
    s = _clean_plain(text)
    s = re.sub(r"^[①②③④⑤\d]+[\.\)）\s]*", "", s).strip()
    # Drop trailing parenthetical English if it causes truncation
    if len(s) > max_len:
        no_paren = re.sub(r"[（(][A-Za-z0-9\s\-/]+[）)]", "", s).strip()
        if no_paren:
            s = no_paren
    if len(s) > max_len:
        return s[: max_len - 1] + "…"
    return s


def _trim_sentence(text: str, max_len: int = 56) -> str:
    s = _clean_plain(text)
    if len(s) <= max_len:
        return s
    # Try to keep complete first sentence if within limit
    pos = s.rfind("。", 0, max_len + 1)
    if pos >= max_len // 2:
        return s[: pos + 1]
    pos_comma = s.rfind("、", 0, max_len)
    if pos_comma >= max_len // 2:
        return s[:pos_comma] + "。"
    return s[: max_len - 1] + "…"


def _infer_theme_en(article: dict[str, Any]) -> str:
    haystack = " ".join(str(article.get(k) or "") for k in ("title", "badge", "header_msg"))
    mapping = [
        (("転子部", "頸部骨折", "大腿骨"), "postoperative hip fracture rehabilitation, early mobilization vs weight-bearing"),
        (("TKA", "人工膝"), "postoperative total knee arthroplasty rehabilitation and gait evaluation"),
        (("膝OA", "変形性膝"), "knee osteoarthritis clinical reasoning and exercise therapy"),
        (("BBS", "片脚立位", "バランス"), "balance assessment and fall-risk clinical reasoning"),
        (("TUG", "歩行"), "gait analysis and Timed Up and Go clinical observation"),
        (("起立", "立ち上がり", "座位"), "sit-to-stand and trunk control biomechanics"),
        (("Alb", "アルブミン", "CRP", "栄養"), "clinical nutrition assessment using Albumin, CRP, and GLIM criteria"),
        (("Hb", "貧血"), "hemoglobin level interpretation and exercise load management"),
        (("腰椎", "圧迫骨折", "脊柱管狭窄", "頸椎", "脊髄症"), "spinal disorder bedside evaluation and clinical safety management"),
    ]
    for kws, en in mapping:
        if any(kw in haystack for kw in kws):
            return en
    return "evidence-based physical therapy evaluation and clinical reasoning"


def _short_cat(badge: str) -> str:
    b = _clean_plain(badge)
    if "｜" in b:
        return b.split("｜")[0].strip()
    return b or "理学療法士の臨床整理"


def build_fallback_carousel_plan(article: dict[str, Any]) -> dict[str, Any]:
    """
    Deterministic high-quality fallback when LLM API keys are unset or unavailable
    (e.g., local dry-run without secrets). Builds article-specific content from ARTICLES metadata.
    """
    title = str(article.get("title") or "").strip()
    short_t = _short_title(title, 26)
    short_topic = short_t.rstrip("？?！")
    core_msg = _clean_plain(article.get("header_msg") or "").strip("「」『』")
    post_lines = [ln.strip() for ln in str(article.get("post") or "").splitlines() if ln.strip()]
    hook_line_1 = post_lines[0] if post_lines else f"「{short_t}」、臨床で迷っていませんか？"
    bullets = [ln.lstrip("・•- ").strip() for ln in post_lines if ln.startswith(("・", "•", "-"))]

    box1_t = _clean_heading(article.get("box1_title") or "まず切り分けたい基本視点", 20)
    box1_d = _trim_sentence(article.get("box1_desc") or (bullets[0] if len(bullets) > 0 else "単一の数値や印象だけで即断しない。"), 58)
    box2_t = _clean_heading(article.get("box2_title") or "併せて確認したい臨床条件", 20)
    box2_d = _trim_sentence(article.get("box2_desc") or (bullets[1] if len(bullets) > 1 else "背景因子と制限因子をセットで確認する。"), 58)
    mid_t = _clean_plain(article.get("mid_text") or core_msg or "個別評価と再評価の軸を持って判断する")

    raw_steps = article.get("steps") or []
    step_items: list[dict[str, str]] = []
    icons = ["check", "activity", "chart"]
    for idx, st in enumerate(raw_steps[:3]):
        if isinstance(st, (list, tuple)) and len(st) >= 3:
            step_items.append(
                {
                    "tag": str(st[0]),
                    "heading": _clean_heading(str(st[1]), 20),
                    "body": _trim_sentence(str(st[2]), 58),
                    "tone": "gold" if idx == 2 else "ok",
                    "icon": icons[idx],
                }
            )

    if len(step_items) < 3:
        x_card = article.get("x_card") or {}
        elems = x_card.get("elements") if isinstance(x_card, dict) else []
        for idx, el in enumerate(elems or []):
            if len(step_items) >= 3:
                break
            if isinstance(el, dict):
                step_items.append(
                    {
                        "tag": f"POINT {len(step_items) + 1}",
                        "heading": _clean_heading(str(el.get("focus") or f"確認ポイント{idx + 1}"), 20),
                        "body": _trim_sentence(str(el.get("interpretation") or ""), 58),
                        "tone": "gold" if len(step_items) == 2 else "ok",
                        "icon": icons[len(step_items) % len(icons)],
                    }
                )

    while len(step_items) < 3:
        n = len(step_items) + 1
        fallback_b = bullets[n - 1] if n - 1 < len(bullets) else mid_t
        step_items.append(
            {
                "tag": f"STEP {n}",
                "heading": _clean_heading(fallback_b, 20),
                "body": _trim_sentence(fallback_b, 58),
                "tone": "gold" if n == 3 else "ok",
                "icon": icons[n - 1],
            }
        )

    b1 = bullets[0] if len(bullets) > 0 else box1_t
    b2 = bullets[1] if len(bullets) > 1 else box2_t
    b3 = bullets[2] if len(bullets) > 2 else step_items[2]["heading"]

    return {
        "theme_en": _infer_theme_en(article),
        "manga_slide_1": {
            "subtitle_ja": f"導入・臨床あるある｜{short_t}",
            "panels": [
                {
                    "panel": 1,
                    "scene_ja": "病棟リハビリ室。カルテを前に焦った様子の若手PTが、先輩PTベニタに相談しに来る引きの構図。",
                    "scene_en": "Hospital rehabilitation room wide shot. A flustered junior physical therapist approaches Benita holding a patient chart.",
                    "dialogue_ja": f"若手PT「ベニタ先輩！『{short_t}』って臨床でいつも迷ってしまって…」",
                    "expression_ja": "若手PTは不安で焦った表情、ベニタは穏やかに話を聞く表情。",
                    "expression_en": "Junior PT looks anxious and hurried; Benita listens calmly with a gentle attentive expression",
                },
                {
                    "panel": 2,
                    "scene_ja": "若手PTのアップ。現場でよくある思い込み（単一の基準や焦り）をそのまま口にしている場面。",
                    "scene_en": "Close-up on the junior PT gesturing nervously while explaining a common clinical assumption.",
                    "dialogue_ja": "若手PT「ガイドラインでも早期が大事って聞くし、どんどん進めて大丈夫ですよね？」",
                    "expression_ja": "少し焦りながらも確認を求める真剣な表情。",
                    "expression_en": "Earnest yet flustered expression, seeking quick reassurance",
                },
                {
                    "panel": 3,
                    "scene_ja": "ベニタのバストアップ。太い黒縁メガネを軽く押し上げながら、優しくストップをかける構図。",
                    "scene_en": "Medium close-up of Benita raising one hand gently to pause, adjusting his thick black-rimmed glasses.",
                    "dialogue_ja": "ベニタ「ちょっと待って！そこをひとまとめにすると判断がズレやすいんだよ」",
                    "expression_ja": "落ち着いたプロフェッショナルな笑顔と鋭い視点。",
                    "expression_en": "Calm, confident smile with sharp clinical insight behind thick black-rimmed glasses",
                },
                {
                    "panel": 4,
                    "scene_ja": "ハッとして固まる若手PTと、カルテを指さすベニタのツーショット。次のスライドへ引き込むコマ。",
                    "scene_en": "Two-shot: the junior PT freezes in surprise with a lightbulb moment pending, while Benita points calmly at the clinical chart.",
                    "dialogue_ja": f"ベニタ「大事なのは『{core_msg or '評価の順番を切り分けること'}』。一緒に整理しよう！」",
                    "expression_ja": "若手PTは驚いた表情、ベニタは頼もしく微笑む表情。",
                    "expression_en": "Junior PT looks surprised and curious; Benita has an encouraging, reliable smile",
                },
            ],
        },
        "manga_slide_2": {
            "subtitle_ja": f"気づき・解決編｜{short_t}",
            "panels": [
                {
                    "panel": 1,
                    "scene_ja": "リハビリ室のテーブルで、ベニタがメモ用紙に評価の視点を書き出しながら解説する構図。",
                    "scene_en": "At a rehabilitation desk, Benita sketches two clinical viewpoints on a notepad while explaining to the junior PT.",
                    "dialogue_ja": f"ベニタ「まず『{b1}』を押さえて、状況を切り分けるのが先決だよ」",
                    "expression_ja": "ベニタは丁寧に噛み砕いて説明する表情、若手PTは前のめりでメモを取る。",
                    "expression_en": "Benita explains clearly and warmly; junior PT leans forward taking notes eagerly",
                },
                {
                    "panel": 2,
                    "scene_ja": "ベニタが指を2本立てて、2つ目の重要な確認ポイントを提示するミディアムショット。",
                    "scene_en": "Medium shot of Benita holding up two fingers, highlighting the second key clinical check with his orange smartwatch visible.",
                    "dialogue_ja": f"ベニタ「次に『{b2}』を確認して、制限因子を見落とさないようにしよう」",
                    "expression_ja": "確信を持って分かりやすく伝える表情。",
                    "expression_en": "Clear, reassuring, knowledgeable expression",
                },
                {
                    "panel": 3,
                    "scene_ja": "若手PTの顔がパッと明るくなり、腑に落ちた様子で頷くアップ構図（背景にひらめきの光）。",
                    "scene_en": "Close-up of the junior PT smiling brightly with an 'aha' realization sparkle in the background, nodding enthusiastically.",
                    "dialogue_ja": f"若手PT「なるほど！『{b3}』までつなげて見れば、次の一手が明確になりますね！」",
                    "expression_ja": "モヤモヤが晴れてスッキリした明るい笑顔。",
                    "expression_en": "Bright, relieved smile of sudden clinical clarity",
                },
                {
                    "panel": 4,
                    "scene_ja": "病棟へ笑顔で向かう2人の後ろ姿〜斜め前ショット。ベニタが親指を立てて送り出す締めコマ。",
                    "scene_en": "Dynamic three-quarter shot of Benita giving a friendly thumbs-up as the junior PT heads to the ward with confidence.",
                    "dialogue_ja": "ベニタ「その調子！3〜5枚目に評価のまとめを置いたから、明日前に保存して見返してね」",
                    "expression_ja": "2人とも前向きで爽やかな笑顔。",
                    "expression_en": "Both Benita and the junior PT share upbeat, confident smiles",
                },
            ],
        },
        "slides_3_to_5": [
            {
                "slide_number": 3,
                "role_badge": "評価の視点",
                "title": f"{short_t}\n見落とさない評価の視点",
                "lead": f"鉄則：{core_msg}" if core_msg else "思い込みを外し、評価の軸を切り分ける",
                "layout_type": "compare",
                "items": [
                    {
                        "tag": "よくある落とし穴",
                        "heading": "単一の印象や数値だけで即断",
                        "body": _trim_sentence(hook_line_1, 56),
                        "tone": "ng",
                        "icon": "shield",
                    },
                    {
                        "tag": "視点 01",
                        "heading": box1_t,
                        "body": box1_d,
                        "tone": "ok",
                        "icon": "target",
                    },
                    {
                        "tag": "視点 02",
                        "heading": box2_t,
                        "body": box2_d,
                        "tone": "gold",
                        "icon": "chart",
                    },
                ],
            },
            {
                "slide_number": 4,
                "role_badge": "臨床ステップ",
                "title": "明日の臨床で使える3ステップ",
                "lead": "評価から介入・再評価まで迷わない確認順",
                "layout_type": "steps",
                "items": step_items[:3],
            },
            {
                "slide_number": 5,
                "role_badge": "保存版まとめ",
                "title": "今日の臨床ポイントまとめ",
                "lead": f"{short_topic}の判断軸",
                "layout_type": "summary",
                "items": [
                    {
                        "tag": "要点 1",
                        "heading": _clean_heading(b1, 22),
                        "body": "まずは前提条件と評価の軸を切り分けて確認する。",
                        "tone": "gold",
                        "icon": "check",
                    },
                    {
                        "tag": "要点 2",
                        "heading": _clean_heading(b2, 22),
                        "body": "背景因子・制限因子をセットで評価し見落としを防ぐ。",
                        "tone": "ok",
                        "icon": "check",
                    },
                    {
                        "tag": "要点 3",
                        "heading": _clean_heading(b3, 22),
                        "body": "介入前後の反応を追って負荷やアプローチを調整する。",
                        "tone": "ok",
                        "icon": "book",
                    },
                ],
                "note_hint": "明日の評価前に見返せるよう保存してご活用ください\n詳しい解説・参考文献はプロフィールのnote記事へ",
            },
        ],
        "caption": {
            "hook_lines": [
                hook_line_1,
                f"「{core_msg or '評価の順番'}」を押さえるだけで、明日の臨床判断がグッとクリアになります。",
            ],
            "body_lines": [
                f"今回は公開中のnote記事『{short_t}』から、現場で迷いやすいポイントを4コマ漫画＋まとめ図解で整理しました。",
                f"・{b1}",
                f"・{b2}",
                f"・{b3}",
            ],
            "save_cta": "明日の評価・カンファレンス前にすぐ見返せるよう、右下の【保存】ボタンからストックしておいてください。",
            "note_cta": "具体的な評価フローや一次文献の詳しい解説は、公開中のnote本編にまとめています（プロフィール欄のリンクからもご覧いただけます）。",
            "hashtags": normalize_hashtags([], article),
        },
    }


def generate_carousel_plan(article: dict[str, Any], detail_md: str) -> tuple[dict[str, Any], str]:
    """Generate the structured carousel plan via LLM, falling back cleanly if API is unavailable."""
    source_summary = _extract_article_source_summary(article, detail_md)
    raw = _call_llm_text(IG_CAROUSEL_SYSTEM_PROMPT, _build_llm_user_prompt(article, source_summary))
    if raw:
        parsed = _extract_json_object(raw)
        if _validate_llm_plan(parsed):
            assert parsed is not None
            return parsed, "llm"
        print("[ig][llm] LLM JSON failed validation; using structured fallback.")
    else:
        err = get_last_llm_error()
        print(f"[ig][llm] LLM unavailable ({err}); using structured fallback.")
    return build_fallback_carousel_plan(article), "fallback"


# ---------------------------------------------------------------------------
# Slide Spec Builder & Caption Formatter
# ---------------------------------------------------------------------------


def build_slide_specs(plan: dict[str, Any], article: dict[str, Any]) -> list[InstagramSlideSpec]:
    palette_id = resolve_palette_for_article(article)
    cat_label = _short_cat(str(article.get("badge") or ""))
    specs: list[InstagramSlideSpec] = []
    default_layouts = {3: "compare", 4: "steps", 5: "summary"}
    default_roles = {3: "評価の視点", 4: "臨床ステップ", 5: "保存版まとめ"}

    for idx, raw_slide in enumerate(plan.get("slides_3_to_5", [])[:3]):
        slide_num = int(raw_slide.get("slide_number") or (idx + 3))
        items: list[InstagramSlideItem] = []
        for raw_item in raw_slide.get("items", []):
            items.append(
                InstagramSlideItem(
                    tag=str(raw_item.get("tag") or "").strip(),
                    heading=str(raw_item.get("heading") or "").strip(),
                    body=str(raw_item.get("body") or "").strip(),
                    tone=str(raw_item.get("tone") or "ok").strip(),
                    icon=str(raw_item.get("icon") or "check").strip(),
                )
            )
        specs.append(
            InstagramSlideSpec(
                slide_number=slide_num,
                total_slides=5,
                role_badge=str(raw_slide.get("role_badge") or default_roles.get(slide_num, "まとめ")).strip(),
                category_badge=cat_label,
                title=str(raw_slide.get("title") or "").strip(),
                lead=str(raw_slide.get("lead") or "").strip(),
                layout_type=str(raw_slide.get("layout_type") or default_layouts.get(slide_num, "steps")).strip(),
                items=items,
                note_hint=str(raw_slide.get("note_hint") or "").strip() if slide_num == 5 else "",
                palette_id=palette_id,
            )
        )
    return specs


def format_instagram_caption(plan: dict[str, Any], article: dict[str, Any]) -> tuple[str, list[str]]:
    cap = plan.get("caption") or {}
    hooks = [str(x).strip() for x in (cap.get("hook_lines") or []) if str(x).strip()][:2]
    while len(hooks) < 2:
        hooks.append("評価の視点を少し整理するだけで、明日の臨床判断がグッと変わります。")
    body_lines = [str(x).strip() for x in (cap.get("body_lines") or []) if str(x).strip()]
    save_cta = str(cap.get("save_cta") or "あとで見返せるよう、保存してご活用ください。").strip()
    note_cta = str(cap.get("note_cta") or "詳しい解説と一次文献は公開中のnote記事にまとめています。").strip()
    hashtags = normalize_hashtags(list(cap.get("hashtags") or []), article)
    url = str(article.get("url") or "").strip()

    parts = [
        hooks[0],
        hooks[1],
        "",
        *body_lines,
        "",
        f"📌 {save_cta}",
        "",
        f"📖 {note_cta}",
        f"▼ 公開note記事：{article.get('title', '')}",
        url,
        "",
        " ".join(hashtags),
    ]
    return "\n".join(parts).strip(), hashtags


def _format_manga_section(
    slide_number: int,
    role_ja: str,
    manga_data: dict[str, Any],
    english_prompt: str,
) -> str:
    subtitle = str(manga_data.get("subtitle_ja") or "").strip()
    lines = [
        f"■ {slide_number}枚目（{role_ja}）4コマ台本",
        f"サブテーマ：{subtitle}",
        "",
    ]
    for p in manga_data.get("panels", [])[:4]:
        p_num = p.get("panel", "")
        lines.extend(
            [
                f"【コマ{p_num}】",
                f"・描写　：{str(p.get('scene_ja') or '').strip()}",
                f"・セリフ：{str(p.get('dialogue_ja') or '').strip()}",
                f"・表情　：{str(p.get('expression_ja') or '').strip()}",
                "",
            ]
        )
    lines.extend(
        [
            f"■ {slide_number}枚目 英語画像生成プロンプト（そのままコピペ用）",
            "---",
            english_prompt,
            "---",
        ]
    )
    return "\n".join(lines)


def build_email_body(
    *,
    today_str: str,
    article: dict[str, Any],
    plan: dict[str, Any],
    prompt_1: str,
    prompt_2: str,
    slide_specs: list[InstagramSlideSpec],
    caption_text: str,
    hashtags: list[str],
    generation_mode: str,
    attachments: list[Path],
) -> str:
    sep = "=" * 60
    slide_summary_lines: list[str] = []
    for spec, att in zip(slide_specs, attachments):
        slide_summary_lines.append(
            f"・{spec.slide_number}枚目 [{spec.role_badge}] {spec.title}  → 添付ファイル: {att.name} (1080×1350px)"
        )
        for it in spec.items:
            slide_summary_lines.append(f"    - [{it.tag}] {it.heading}：{it.body}")

    sections = [
        f"【Instagram カルーセル投稿セット（全5枚・4:5 1080×1350px）】",
        f"作成日（JST）：{today_str}",
        f"生成モード　：{generation_mode}",
        f"対象note記事：{article.get('title', '')}",
        f"公開URL　　 ：{article.get('url', '')}",
        f"記事キー　　：{article.get('key', '')}（公開済み確認済み）",
        "",
        "※自動投稿は行いません。1〜2枚目の英語プロンプトで漫画画像を生成し、",
        "  添付の3〜5枚目PNG（1080×1350px）とキャプションを合わせて手動投稿してください。",
        "",
        sep,
        "【1〜2枚目：漫画パート（台本＋英語画像生成プロンプト）】",
        sep,
        "",
        _format_manga_section(1, "導入・臨床あるある", plan["manga_slide_1"], prompt_1),
        "",
        sep,
        "",
        _format_manga_section(2, "気づき・解決編", plan["manga_slide_2"], prompt_2),
        "",
        sep,
        "【3〜5枚目：まとめ・保存パート（添付PNG 3枚・4:5 1080×1350px）】",
        sep,
        "",
        *slide_summary_lines,
        "",
        sep,
        f"【Instagram キャプション（そのままコピペ用｜ハッシュタグ {len(hashtags)}個）】",
        sep,
        "",
        caption_text,
        "",
    ]
    return "\n".join(sections)


# ---------------------------------------------------------------------------
# CLI & Main Entrypoint
# ---------------------------------------------------------------------------


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate 5-slide Instagram carousel draft package from a published note article and send via Gmail."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Skip Gmail sending and ig_rotation_state.json updates; write outputs locally for inspection.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass the same-day already-sent guard.",
    )
    parser.add_argument(
        "--article-key",
        default="",
        help="Explicitly specify a PUBLISHED note article key (draft keys are rejected).",
    )
    parser.add_argument(
        "--no-verify-live",
        action="store_true",
        help="Skip live HTTP 200 verification against note.com (static published guard still enforced).",
    )
    parser.add_argument(
        "--skip-render",
        action="store_true",
        help="Skip Headless Chrome PNG rendering (HTML/text outputs only).",
    )
    parser.add_argument(
        "--output-dir",
        default=str(IG_OUTPUT_DIR),
        help="Directory to store generated draft text, HTML, JSON, and PNG slides.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    now_jst = datetime.now(JST)
    today_str = now_jst.strftime("%Y-%m-%d")
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    ig_state = load_ig_state()
    if not args.dry_run and not args.force and has_already_sent_today(ig_state, today_str):
        print(f"[ig] Already sent Instagram draft today ({today_str} JST). Use --force to override.")
        return

    article = select_next_instagram_article(
        ig_state,
        today_str=today_str,
        verify_live=not args.no_verify_live,
        article_key=args.article_key.strip(),
        base_dir=BASE_DIR,
    )
    print(f"[ig] Selected published article: {article['key']} | {article['title']}")

    detail_md = load_past_article_detail(BASE_DIR, str(article.get("key") or ""))
    plan, gen_mode = generate_carousel_plan(article, detail_md)

    theme_en = str(plan.get("theme_en") or f"physical therapy clinical reasoning ({article['key']})").strip()
    prompt_1 = build_manga_english_prompt(
        1,
        "Introduction & Relatable Clinical Situation (導入・臨床あるある)",
        theme_en,
        plan["manga_slide_1"]["panels"],
    )
    prompt_2 = build_manga_english_prompt(
        2,
        "Clinical Insight & Solution (気づき・解決編)",
        theme_en,
        plan["manga_slide_2"]["panels"],
    )

    slide_specs = build_slide_specs(plan, article)
    attachments: list[Path] = []
    rendered_meta: list[dict[str, Any]] = []
    for spec in slide_specs:
        html_path = out_dir / f"ig_slide_{spec.slide_number}.html"
        png_path = out_dir / f"ig_slide_{spec.slide_number}.png"
        meta = generate_ig_slide_files(
            spec,
            html_path,
            png_path,
            render=not args.skip_render,
        )
        rendered_meta.append(meta)
        attachments.append(png_path)
        print(f"[ig] Generated slide {spec.slide_number}: {png_path} (rendered={not args.skip_render})")

    caption_text, hashtags = format_instagram_caption(plan, article)
    subject = f"【Instagram下書き】{article['title']}"
    mail_body = build_email_body(
        today_str=today_str,
        article=article,
        plan=plan,
        prompt_1=prompt_1,
        prompt_2=prompt_2,
        slide_specs=slide_specs,
        caption_text=caption_text,
        hashtags=hashtags,
        generation_mode=gen_mode,
        attachments=attachments,
    )

    mail_path = out_dir / "ig_mail_draft.txt"
    mail_path.write_text(mail_body, encoding="utf-8")

    plan_dump_path = out_dir / "ig_carousel_plan.json"
    plan_dump_path.write_text(
        json.dumps(
            {
                "date_jst": today_str,
                "subject": subject,
                "article_key": article["key"],
                "article_title": article["title"],
                "article_url": article["url"],
                "generation_mode": gen_mode,
                "manga_prompt_1_en": prompt_1,
                "manga_prompt_2_en": prompt_2,
                "slides": rendered_meta,
                "hashtags": hashtags,
                "caption": caption_text,
                "plan": plan,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    if args.dry_run:
        delivery_mode = "dry_run_skipped"
        print(f"[ig][dry-run] Subject: {subject}")
        print(f"[ig][dry-run] Mail draft saved: {mail_path}")
        print(f"[ig][dry-run] Plan JSON saved:  {plan_dump_path}")
        print("[ig][dry-run] Skipped Gmail delivery and ig_rotation_state.json update.")
        return

    delivery_mode = send_email(subject, mail_path, attachments)
    print(f"[ig] Sent email '{subject}' via {delivery_mode}")

    ig_state["last_sent_date_jst"] = today_str
    ig_state.setdefault("history", []).append(
        {
            "date": today_str,
            "key": article["key"],
            "title": article["title"],
            "url": article["url"],
            "subject": subject,
            "generation_mode": gen_mode,
            "attachments": [str(p.name) for p in attachments],
            "email_sent": True,
            "delivery_mode": delivery_mode,
        }
    )
    save_ig_state(ig_state)
    print(f"[ig] Updated {IG_STATE_FILE}")


if __name__ == "__main__":
    main()
