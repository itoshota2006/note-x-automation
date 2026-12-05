#!/usr/bin/env python3
"""
Theme / Disease / Assessment-Scale / Series Cooldown Utility (7-day window)

Shared by:
- run_daily_x.py (Night note-intro rotation)
- noon_post_generator.py (Next Morning & Next Noon clinical pearl rotation)

Extracts canonical clinical theme tags (disease names, assessment scales,
series identifiers) from titles, topics, keywords, domains, and references,
and prevents selecting candidates whose tags overlap with entries delivered
within the recent cooldown window (default: 7 days) across BOTH
`x_rotation_state.json` and `x_noon_history.json`.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

JST = timezone(timedelta(hours=9))
DEFAULT_COOLDOWN_DAYS = 7

# Canonical theme/disease/scale/series keyword groups.
# Any match of a keyword in a group maps to that group's canonical tag.
THEME_KEYWORD_GROUPS: dict[str, tuple[str, ...]] = {
    # Assessment scales & outcome measures
    "scale_bbs": ("bbs", "berg balance", "fbs", "バーグバランス", "バランススケール"),
    "scale_tug": ("tug", "timed up and go"),
    "scale_mini_bestest": ("mini-bestest", "minibestest", "bestest"),
    "scale_sls": ("片脚立位", "片足立位", "sls"),
    "scale_arat": ("arat", "action research arm"),
    "scale_cop": ("足圧中心", "cop計測"),
    # Hip & femur fractures / hip joint
    "hip_trochanteric_fx": ("大腿骨転子部骨折", "転子部骨折"),
    "hip_neck_fx": ("大腿骨頸部骨折", "大腿骨頚部骨折", "頸部骨折", "頚部骨折", "人工骨頭", "bha"),
    "hip_fai": ("fai", "股関節インピンジメント", "インピンジメント", "鼠径部痛"),
    "hip_gtps": ("gtps", "大転子部痛", "外側股関節痛"),
    "hip_gait_rotation": ("股関節回旋", "股関節伸展だけで"),
    # Knee
    "knee_oa": ("変形性膝関節症", "膝oa", "膝関節症"),
    "knee_tka": ("tka", "人工膝関節"),
    "knee_pfps": ("膝蓋大腿関節痛", "pfps", "膝前面痛"),
    "knee_meniscus": ("半月板", "fidelity"),
    "knee_acl": ("acl", "前十字靭帯"),
    "knee_osgood": ("オスグッド", "osgood"),
    # Spine & neuro
    "spine_lss": ("腰部脊柱管狭窄症", "脊柱管狭窄症", "狭窄症", "lss", "間欠性跛行"),
    "spine_lumbar_comp_fx": ("腰椎圧迫骨折", "圧迫骨折", "椎体骨折"),
    "spine_csm": ("頸椎症性脊髄症", "頚椎症性脊髄症", "脊髄症", "csm"),
    "spine_cervical_radic": ("頚椎神経根症", "頸椎神経根症", "wainner", "spurling"),
    "spine_lumbar_radic": ("腰椎神経根症", "椎間板ヘルニア", "crossed slr", "slr"),
    "spine_nslbp": ("非特異的腰痛", "start back"),
    # Basic movements & posture
    "move_sit_to_stand": ("起立動作", "立ち上がり", "離殿"),
    "move_sitting_shift": ("座位重心移動", "免荷座位", "座位で「大きく重心移動」", "座位で大きく重心移動"),
    "move_bridge_glute": ("片脚ブリッジ", "大臀筋機能"),
    # Foot & ankle & lower leg
    "ankle_cai": ("足関節捻挫", "足関節外側靭帯", "慢性足関節不安定症", "cai", "wblt"),
    "foot_achilles": ("アキレス腱", "ヒールドロップ"),
    "foot_plantar_heel": ("足底腱膜炎", "足底踵部痛", "windlass"),
    "leg_mtss": ("シンスプリント", "mtss", "脛骨疲労骨折"),
    "thigh_hamstring": ("ハムストリングス", "肉離れ", "askling"),
    # Shoulder & upper limb
    "shoulder_frozen": ("凍結肩", "肩関節周囲炎", "五十肩", "irritability"),
    "shoulder_rcrsp": ("腱板関連肩痛", "rcrsp", "ssmp", "腱板"),
    "shoulder_prox_humerus": ("上腕骨近位端骨折", "振り子運動", "codman"),
    "elbow_lateral_epi": ("外側上顆炎", "テニス肘", "pain-free grip"),
    "wrist_drf": ("橈骨遠位端骨折", "crps"),
    "wrist_cts": ("手根管症候群", "cts"),
    # Lab values, nutrition & internal medicine
    "lab_alb_nutrition": ("アルブミン", "alb", "crp", "glim", "低栄養", "栄養評価", "運動療法と栄養"),
    "lab_hb_anemia": ("hb低値", "ヘモグロビン", "貧血"),
    "internal_cardiac": ("心不全", "虚血性心疾患", "長軸ストレイン"),
    "internal_respiratory": ("気道クリアランス", "咳嗽"),
}

# Short ASCII tokens that require word-boundary matching to avoid false positives
_ASCII_BOUNDARY_TOKENS = {
    "bbs", "fbs", "tug", "sls", "arat", "bha", "fai", "gtps", "tka", "pfps",
    "acl", "lss", "csm", "slr", "cai", "wblt", "mtss", "rcrsp", "ssmp",
    "crps", "cts", "alb", "crp", "glim", "hb",
}


def _normalize_for_match(text: str) -> str:
    s = unicodedata.normalize("NFKC", text or "").lower()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_theme_tags(*texts: str) -> set[str]:
    """Extract canonical clinical theme tags from one or more text fields."""
    combined = _normalize_for_match(" ".join(t for t in texts if t))
    if not combined:
        return set()

    tags: set[str] = set()
    for tag, keywords in THEME_KEYWORD_GROUPS.items():
        for kw in keywords:
            kw_norm = _normalize_for_match(kw)
            if kw_norm in _ASCII_BOUNDARY_TOKENS:
                if re.search(rf"(?<![a-z0-9]){re.escape(kw_norm)}(?![a-z0-9])", combined):
                    tags.add(tag)
                    break
            else:
                if kw_norm in combined:
                    tags.add(tag)
                    break
    return tags


def _parse_date(date_str: str) -> datetime | None:
    if not date_str:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(date_str).strip())
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=JST)
    except ValueError:
        return None


def collect_recent_theme_tags(
    *states: dict[str, Any] | None,
    today_str: str | None = None,
    days: int = DEFAULT_COOLDOWN_DAYS,
) -> set[str]:
    """
    Collect all canonical theme tags used within the last `days` days (inclusive)
    across `x_rotation_state.json` and `x_noon_history.json`.
    """
    ref_dt = _parse_date(today_str or "") or datetime.now(JST)
    cutoff_dt = (ref_dt - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)

    recent_tags: set[str] = set()
    for st in states:
        if not st or not isinstance(st, dict):
            continue
        for entry in st.get("history", []):
            if not isinstance(entry, dict):
                continue
            ed = _parse_date(str(entry.get("date") or ""))
            if ed is None or ed < cutoff_dt:
                continue
            entry_tags = extract_theme_tags(
                str(entry.get("title") or ""),
                str(entry.get("topic") or ""),
                str(entry.get("domain") or ""),
                str(entry.get("reference") or ""),
            )
            recent_tags.update(entry_tags)
    return recent_tags
