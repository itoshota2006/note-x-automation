#!/usr/bin/env bash
# ==============================================================================
# scripts/ingest_to_notebooklm.sh
#
# rules.md 第7章準拠：NotebookLM 自動投入・3点要約・一気通貫記事執筆スクリプト
#
# 主な機能:
#   1. nlm 認証確認・セッション自動リフレッシュ (nlm login --check || nlm auth refresh)
#   2. テーマ別の NotebookLM 新規ノートブック作成 (または既存 --notebook-id の利用)
#   3. 一次文献ソースの自動投入 (--file / --url / --deep-research)
#   4. 3点要約（①臨床推論・②評価・③アプローチ）の自動抽出 → notebooklm_summary.md
#   5. (--draft 指定時) rules.md & past_articles.md に準拠した記事下書き自動執筆
#      → article_from_nlm.md & draft_prompt.md
#
# 使用例:
#   # 例1: 既存の下書き・sources.md・PDF を新規ノートブックへ自動投入し3点要約を作成
#   ./scripts/ingest_to_notebooklm.sh \
#     --theme "TKA術後の屈曲制限" \
#     --file "drafts/tka_flexion_limit/TKA屈曲制限_下書き.md"
#
#   # 例2: テーマだけ渡して Deep Research → NotebookLM自動投入 → 3点要約 → 記事執筆を一気通貫実行
#   ./scripts/ingest_to_notebooklm.sh \
#     --theme "大腿骨近位部骨折術後のトレンデレンブルグ歩行に対する中殿筋アプローチの限界と体幹機能評価" \
#     --deep-research \
#     --draft
#
#   # 例3: note-themes.txt の未執筆（最上段）テーマを自動選択して一気通貫実行
#   ./scripts/ingest_to_notebooklm.sh --from-themes --deep-research --draft
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
RULES_FILE="${REPO_ROOT}/rules.md"
PAST_ARTICLES_FILE="${REPO_ROOT}/past_articles.md"
THEMES_FILE="${REPO_ROOT}/note-themes.txt"

# デフォルト設定
THEME=""
FROM_THEMES=0
NOTEBOOK_ID=""
OUT_DIR=""
DEEP_RESEARCH=0
RESEARCH_QUERY=""
DO_DRAFT=0
DRAFT_VIA="auto" # auto | api | nlm
DO_HEADER=0
HEADER_MODE="ai" # ai | hybrid | prompt-only
EXPORT_NOON=1
EXPORT_NOON_LIMIT=2
GIT_PUSH_NOON=0
DRY_RUN=0
RATE_LIMIT_WAIT=2
FILES=()
URLS=()

usage() {
  cat <<'EOF'
使い方:
  ./scripts/ingest_to_notebooklm.sh [オプション] [テーマ名]

オプション:
  --theme <テーマ>          記事テーマ（ノートブック名および検索・要約の軸）
  --from-themes             note-themes.txt から [済] が付いていない最上段のテーマを自動取得
  --file <パス>             投入するローカルファイル（.md / .pdf / .txt 等、複数回指定可）
  --url <URL>               投入するWeb/PubMed URL（複数回指定可）
  --deep-research           NotebookLM 内蔵の Deep Research で一次文献を自動検索・自動取り込み
  --research-query <クエリ> Deep Research 用の英語検索クエリを明示指定
  --notebook-id <UUID>      新規作成せず既存ノートブックIDを使用する
  --out-dir <ディレクトリ>  要約・記事の出力先ディレクトリ
  --draft                   3点要約の後に rules.md 準拠の記事下書き (article_from_nlm.md) も自動生成
  --draft-via <方式>        記事執筆バックエンド: auto (既定) | api | nlm
  --header                  rules.md 第5章準拠の見出し画像 (header.png / 1280x670px) またはプロンプトを自動生成
  --header-mode <方式>      見出し画像生成方式: ai (既定: 一括高精細生成) | hybrid (AI背景+CSS合成) | prompt-only
  --no-export-noon          昼用X投稿向けスピンオフ知見（knowledge/nlm_exported_kb.md）の自動追記を無効化
  --export-noon-limit <件数> 昼用X投稿向けに切り出す別角度知見の件数（既定: 2）
  --git-push-noon           knowledge/nlm_exported_kb.md 追記後に自動で git commit & push origin main
  --dry-run                 nlm コマンドを実行せず、実行予定の手順のみ表示
  -h, --help                このヘルプを表示

例:
  # TKA下書きを投入して3点要約を作成
  ./scripts/ingest_to_notebooklm.sh \
    --theme "TKA術後の屈曲制限" \
    --file "drafts/tka_flexion_limit/TKA屈曲制限_下書き.md"

  # テーマを渡すだけで Deep Research → 自動投入 → 3点要約 → 記事執筆を一気通貫実行
  ./scripts/ingest_to_notebooklm.sh \
    --theme "投球障害肩における胸椎伸展可動域と肩甲上腕リズムの臨床推論" \
    --deep-research \
    --draft
EOF
}

log_info() {
  printf '[INFO] %s\n' "$*"
}

log_warn() {
  printf '[WARN] %s\n' "$*" >&2
}

log_err() {
  printf '[ERROR] %s\n' "$*" >&2
}

die() {
  log_err "$*"
  exit 1
}

# 引数パース（Bash 3.2 互換）
while [ $# -gt 0 ]; do
  case "$1" in
    --theme)
      [ $# -ge 2 ] || die "--theme には値が必要です"
      THEME="$2"
      shift 2
      ;;
    --from-themes)
      FROM_THEMES=1
      shift
      ;;
    --file)
      [ $# -ge 2 ] || die "--file にはファイルパスが必要です"
      FILES+=("$2")
      shift 2
      ;;
    --url)
      [ $# -ge 2 ] || die "--url にはURLが必要です"
      URLS+=("$2")
      shift 2
      ;;
    --deep-research)
      DEEP_RESEARCH=1
      shift
      ;;
    --research-query)
      [ $# -ge 2 ] || die "--research-query にはクエリが必要です"
      RESEARCH_QUERY="$2"
      DEEP_RESEARCH=1
      shift 2
      ;;
    --notebook-id)
      [ $# -ge 2 ] || die "--notebook-id にはUUIDが必要です"
      NOTEBOOK_ID="$2"
      shift 2
      ;;
    --out-dir)
      [ $# -ge 2 ] || die "--out-dir にはディレクトリパスが必要です"
      OUT_DIR="$2"
      shift 2
      ;;
    --draft)
      DO_DRAFT=1
      shift
      ;;
    --draft-via)
      [ $# -ge 2 ] || die "--draft-via には auto / api / nlm のいずれかを指定してください"
      DRAFT_VIA="$2"
      shift 2
      ;;
    --header)
      DO_HEADER=1
      shift
      ;;
    --header-mode)
      [ $# -ge 2 ] || die "--header-mode には ai / hybrid / prompt-only のいずれかを指定してください"
      HEADER_MODE="$2"
      DO_HEADER=1
      shift 2
      ;;
    --no-export-noon)
      EXPORT_NOON=0
      shift
      ;;
    --export-noon-limit)
      [ $# -ge 2 ] || die "--export-noon-limit には件数を指定してください"
      EXPORT_NOON_LIMIT="$2"
      shift 2
      ;;
    --git-push-noon)
      GIT_PUSH_NOON=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      die "不明なオプションです: $1（--help で使い方を確認してください）"
      ;;
    *)
      if [ -z "$THEME" ]; then
        THEME="$1"
      else
        die "余分な位置引数があります: $1"
      fi
      shift
      ;;
  esac
done

case "$DRAFT_VIA" in
  auto|api|nlm) ;;
  *) die "--draft-via は auto / api / nlm のいずれかを指定してください（指定値: $DRAFT_VIA）" ;;
esac

# note-themes.txt から未執筆テーマ取得
if [ "$FROM_THEMES" -eq 1 ] && [ -z "$THEME" ]; then
  [ -f "$THEMES_FILE" ] || die "テーマファイルが見つかりません: $THEMES_FILE"
  THEME="$(python3 - "$THEMES_FILE" <<'PY'
import re, sys
from pathlib import Path
p = Path(sys.argv[1])
done_re = re.compile(r"^\s*[\[［]済[\]］]")
for line in p.read_text(encoding="utf-8").splitlines():
    s = line.strip()
    if s and not done_re.match(s):
        print(s)
        break
PY
)"
  [ -n "$THEME" ] || die "note-themes.txt に未執筆のテーマがありません。"
  log_info "note-themes.txt から未執筆テーマを取得しました: ${THEME}"
fi

# テーマ未指定時、ファイル名から推定（--file が指定されている場合）
if [ -z "$THEME" ] && [ "${#FILES[@]}" -gt 0 ]; then
  first_base="$(basename "${FILES[0]}")"
  THEME="${first_base%.*}"
  log_info "--theme 未指定のためファイル名からテーマを設定しました: ${THEME}"
fi

[ -n "$THEME" ] || die "--theme <テーマ> または --from-themes を指定してください（--help で確認）。"

# 投入ソースが何も指定されていない場合、自動的に Deep Research を有効化
if [ "${#FILES[@]}" -eq 0 ] && [ "${#URLS[@]}" -eq 0 ] && [ "$DEEP_RESEARCH" -eq 0 ]; then
  log_info "ソース（--file / --url）が未指定のため、--deep-research を自動で有効にします。"
  DEEP_RESEARCH=1
fi

# 入力ファイルの存在確認（相対パスはリポジトリルート基準でも解決）
RESOLVED_FILES=()
if [ "${#FILES[@]}" -gt 0 ]; then
  for f in "${FILES[@]}"; do
    if [ -f "$f" ]; then
      RESOLVED_FILES+=("$(cd "$(dirname "$f")" && pwd)/$(basename "$f")")
    elif [ -f "${REPO_ROOT}/${f}" ]; then
      RESOLVED_FILES+=("$(cd "$(dirname "${REPO_ROOT}/${f}")" && pwd)/$(basename "${REPO_ROOT}/${f}")")
    else
      die "指定されたファイルが見つかりません: $f"
    fi
  done
fi

# 日付（JST優先）と出力先ディレクトリ決定
TODAY_JST="$(TZ=Asia/Tokyo date +%Y-%m-%d)"
NOW_JST="$(TZ=Asia/Tokyo date +%Y-%m-%dT%H:%M:%S+09:00)"

if [ -z "$OUT_DIR" ]; then
  if [ "${#RESOLVED_FILES[@]}" -eq 1 ]; then
    file_parent="$(dirname "${RESOLVED_FILES[0]}")"
    case "$file_parent" in
      "${REPO_ROOT}/drafts/"*)
        OUT_DIR="$file_parent"
        ;;
    esac
  fi
fi

if [ -z "$OUT_DIR" ]; then
  SLUG="$(python3 - "$THEME" "$TODAY_JST" <<'PY'
import hashlib, re, sys
theme, today = sys.argv[1], sys.argv[2]
ascii_part = re.sub(r"[^a-zA-Z0-9]+", "_", theme).strip("_").lower()
if len(ascii_part) >= 4:
    print(ascii_part[:40])
else:
    h = hashlib.sha1(theme.encode("utf-8")).hexdigest()[:8]
    print(f"topic_{h}")
PY
)"
  OUT_DIR="${REPO_ROOT}/drafts/${TODAY_JST}_${SLUG}"
fi

NOTEBOOK_TITLE="${TODAY_JST} ${THEME}"
SUMMARY_FILE="${OUT_DIR}/notebooklm_summary.md"
SOURCES_LIST_FILE="${OUT_DIR}/notebooklm_sources.txt"
META_FILE="${OUT_DIR}/notebooklm_meta.json"
PROMPT_FILE="${OUT_DIR}/draft_prompt.md"
ARTICLE_FILE="${OUT_DIR}/article_from_nlm.md"

SUMMARY_PROMPT="投入した一次文献ソースのみを根拠に、経験年数を問わず理学療法士の臨床判断に直結する形で以下の3点に整理してください。

1. ①臨床推論（病態・運動学的メカニズム、因果と相関の区別、鑑別すべき要因）
2. ②評価（具体的な評価項目、カットオフ値・感度/特異度・MDC/MCID・対象集団、評価の限界）
3. ③アプローチ（介入プロトコル・負荷設定・優先順位・再評価指標・適応と限界）

【厳守事項】
- ソースに記載されている事実・数値・論文情報のみを使用してください。
- ソースに明記されていない数値、DOI、カットオフ値、プロトコル細部は絶対に捏造せず『ソース上は未確認』と明記してください。
- 抄録のみ確認できる文献については断定を避けてください。"

log_info "テーマ: ${THEME}"
log_info "出力先: ${OUT_DIR}"
log_info "ノートブック名: ${NOTEBOOK_TITLE}"

if [ "$DRY_RUN" -eq 1 ]; then
  log_info "[DRY-RUN] 以下を実行予定:"
  echo "  1) nlm login --check || nlm auth refresh"
  if [ -n "$NOTEBOOK_ID" ]; then
    echo "  2) 既存ノートブック使用: ${NOTEBOOK_ID}"
  else
    echo "  2) nlm notebook create \"${NOTEBOOK_TITLE}\""
  fi
  if [ "${#RESOLVED_FILES[@]}" -gt 0 ]; then
    for rf in "${RESOLVED_FILES[@]}"; do
      echo "  3) nlm source add <NOTEBOOK_ID> --file \"${rf}\" --wait"
    done
  fi
  if [ "${#URLS[@]}" -gt 0 ]; then
    for u in "${URLS[@]}"; do
      echo "  3) nlm source add <NOTEBOOK_ID> --url \"${u}\" --wait"
    done
  fi
  if [ "$DEEP_RESEARCH" -eq 1 ]; then
    q="${RESEARCH_QUERY:-${THEME} physical therapy rehabilitation latest clinical practice guideline systematic review RCT MDC MCID cutoff limitations}"
    echo "  3) nlm research start \"${q}\" --notebook-id <NOTEBOOK_ID> --mode deep --auto-import"
  fi
  echo "  4) nlm source list <NOTEBOOK_ID> > \"${SOURCES_LIST_FILE}\""
  echo "  5) nlm notebook query <NOTEBOOK_ID> <3点要約プロンプト> > \"${SUMMARY_FILE}\""
  if [ "$DO_DRAFT" -eq 1 ]; then
    echo "  6) 記事執筆 (--draft-via ${DRAFT_VIA}) -> \"${ARTICLE_FILE}\""
  fi
  if [ "$EXPORT_NOON" -eq 1 ]; then
    echo "  7) 昼用X投稿スピンオフ知見抽出 -> \"${REPO_ROOT}/knowledge/nlm_exported_kb.md\" (limit=${EXPORT_NOON_LIMIT}, git_push=${GIT_PUSH_NOON})"
  fi
  exit 0
fi

# 依存コマンド確認
if ! command -v nlm >/dev/null 2>&1; then
  die "'nlm' コマンドが見つかりません。Mac上で以下を実行してインストールしてください:
  uv tool install notebooklm-mcp-cli
  nlm login --storage protected"
fi

mkdir -p "$OUT_DIR"

# ==============================================================================
# Step 1: 認証確認とセッション自動リフレッシュ
# ==============================================================================
log_info "Step 1/5: NotebookLM 認証状態を確認しています..."
if ! nlm login --check >/dev/null 2>&1; then
  log_warn "セッションが未確認または期限切れの可能性があります。nlm auth refresh を試行します..."
  if ! nlm auth refresh; then
    die "NotebookLM の認証更新に失敗しました。Mac のターミナルで 'nlm login --storage protected' を実行して再ログインしてください。"
  fi
fi
log_info "認証 OK"

# ==============================================================================
# Step 2: ノートブック作成（または既存ID使用）
# ==============================================================================
if [ -z "$NOTEBOOK_ID" ]; then
  log_info "Step 2/5: 新規ノートブックを作成しています..."
  CREATE_OUT="$(nlm notebook create "$NOTEBOOK_TITLE")"
  printf '%s\n' "$CREATE_OUT"
  NOTEBOOK_ID="$(printf '%s\n' "$CREATE_OUT" | grep -Eo '[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}' | head -1 || true)"
  if [ -z "$NOTEBOOK_ID" ]; then
    sleep "$RATE_LIMIT_WAIT"
    NOTEBOOK_ID="$(nlm notebook list --quiet | head -1 || true)"
  fi
  [ -n "$NOTEBOOK_ID" ] || die "作成されたノートブックの UUID を取得できませんでした。出力を確認してください。"
  log_info "ノートブック作成完了: ID=${NOTEBOOK_ID}"
  sleep "$RATE_LIMIT_WAIT"
else
  log_info "Step 2/5: 指定された既存ノートブックを使用します: ID=${NOTEBOOK_ID}"
fi

# ==============================================================================
# Step 3: 一次文献ソースの自動投入
# ==============================================================================
log_info "Step 3/5: 一次文献ソースを NotebookLM へ投入しています..."

if [ "${#RESOLVED_FILES[@]}" -gt 0 ]; then
  for rf in "${RESOLVED_FILES[@]}"; do
    log_info "  ファイル投入: ${rf}"
    nlm source add "$NOTEBOOK_ID" --file "$rf" --wait
    sleep "$RATE_LIMIT_WAIT"
  done
fi

if [ "${#URLS[@]}" -gt 0 ]; then
  for u in "${URLS[@]}"; do
    log_info "  URL投入: ${u}"
    nlm source add "$NOTEBOOK_ID" --url "$u" --wait
    sleep "$RATE_LIMIT_WAIT"
  done
fi

if [ "$DEEP_RESEARCH" -eq 1 ]; then
  if [ -z "$RESEARCH_QUERY" ]; then
    RESEARCH_QUERY="${THEME} physical therapy rehabilitation latest clinical practice guideline systematic review RCT MDC MCID cutoff limitations"
  fi
  log_info "  Deep Research 実行＆自動取り込み: ${RESEARCH_QUERY}"
  nlm research start "$RESEARCH_QUERY" --notebook-id "$NOTEBOOK_ID" --mode deep --auto-import
  sleep "$RATE_LIMIT_WAIT"
fi

# 投入ソース一覧の保存
log_info "Step 4/5: 投入済みソース一覧を取得しています..."
nlm source list "$NOTEBOOK_ID" | tee "$SOURCES_LIST_FILE"
sleep "$RATE_LIMIT_WAIT"

# ==============================================================================
# Step 4: 3点要約（①臨床推論・②評価・③アプローチ）の自動抽出
# ==============================================================================
log_info "Step 4/5: NotebookLM から3点要約を抽出しています..."
SUMMARY_RAW="$(nlm notebook query "$NOTEBOOK_ID" "$SUMMARY_PROMPT")"
[ -n "$SUMMARY_RAW" ] || die "NotebookLM からの要約レスポンスが空でした。"

cat > "$SUMMARY_FILE" <<EOF
# NotebookLM 3点要約：${THEME}

- **作成日時:** ${NOW_JST}
- **NotebookLM ノート名:** ${NOTEBOOK_TITLE}
- **Notebook ID:** \`${NOTEBOOK_ID}\`

---

${SUMMARY_RAW}
EOF

log_info "3点要約を保存しました: ${SUMMARY_FILE}"

# ==============================================================================
# Step 5: (--draft 指定時) rules.md 準拠の記事下書き自動執筆
# ==============================================================================
ARTICLE_GENERATED="false"
if [ "$DO_DRAFT" -eq 1 ]; then
  log_info "Step 5/5: rules.md 準拠の記事執筆を実行しています（方式: ${DRAFT_VIA}）..."

  # 編集長ルール＋過去記事サマリー＋公開済み記事一覧＋NotebookLM 3点要約を統合したプロンプトを保存
  python3 - "$THEME" "$RULES_FILE" "$PAST_ARTICLES_FILE" "$SUMMARY_FILE" "$PROMPT_FILE" <<'PY'
import re, sys
from pathlib import Path

theme, rules_p, past_p, summary_p, out_p = [Path(x) if i > 0 else x for i, x in enumerate(sys.argv[1:])]
rules_text = rules_p.read_text(encoding="utf-8")[:4500] if rules_p.exists() else ""
past_lines = []
if past_p.exists():
    for line in past_p.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or "タイトル" in line or "切り口" in line:
            past_lines.append(line)
past_summary = "\n".join(past_lines[:120])

# Load published articles catalog (prefer ~/note-project/article-list.md, then <repo>/article-list.md, fallback to past_articles.md)
published_lines = []
article_list_candidates = [
    Path.home() / "note-project" / "article-list.md",
    past_p.parent / "article-list.md",
]
for article_list_p in article_list_candidates:
    if article_list_p.exists() and article_list_p.read_text(encoding="utf-8").strip():
        published_lines = article_list_p.read_text(encoding="utf-8").splitlines()[:120]
        break
if not published_lines and past_p.exists():
    for line in past_p.read_text(encoding="utf-8").splitlines():
        if line.startswith("|") and "公開済み" in line:
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 6:
                key = cells[1].strip("` ")
                tier = cells[3]
                cat = cells[4]
                title = cells[5]
                published_lines.append(f"- [{tier}] {title} ({cat}) | https://note.com/benita_pt/n/{key}")
published_catalog = "\n".join(published_lines) if published_lines else "(公開済み記事一覧なし)"

summary_text = summary_p.read_text(encoding="utf-8")

prompt = f"""あなたは理学療法・運動学・臨床推論・文献の批判的吟味に精通した医療系note編集長兼校閲者です。
以下の編集ルール（rules.md）、過去記事サマリー（重複防止）、既存の公開済みnote記事一覧、および NotebookLM 一次文献3点要約のみを根拠に、
経験年数を問わず理学療法士が明日の臨床で使える note 記事の完成下書きを Markdown 形式で執筆してください。

【最優先：読者表記・文体ルール】
A. タイトル・見出し・本文・図解・X告知文に『若手』『新人』『初心者』『1〜5年目』『〇年目』など経験年数を限定する言葉は一切書かない（分かりやすさの内部基準は臨床1〜5年目でも理解できる水準）。
B. 『〜してください』『〜すべきです』『〜するように』『〜しましょう』などの指示口調は使わず、『〜という視点が重要になります』『〜と整理すると臨床で迷いにくくなります』『〜が判断の軸になります』のように、同じ臨床家として思考を共有するフラットで丁寧な文体にする。
C. 導入文は教科書的な一般論ではなく、現場で実際に迷う具体的な臨床場面への共感から始める。
D. 有料構成では `---【ここから先は有料エリア】---` の直前に、この先で手に入るもの（①具体的な判断フロー ②評価チェックリスト ③介入の組み立て方）が一目で分かる3項目の箇条書きを置く。
E. 無料記事の場合は、本文の結びの段落のあと・「参考文献」セクションの直前に、下記の公開済み記事一覧から【第一優先：関連性の高い自分の有料記事 → 第二優先：関連性の高い自分の無料記事】を1記事選定し、選定結果に応じた2〜3行の誘導・紹介文（有料なら『より実践的な評価手順・介入の具体策を知りたい』と感じる誘導文、無料なら『あわせて読むと理解が深まる・臨床の引き出しが増える』紹介文）と、直下に該当記事のURL（https://note.com/benita_pt/n/...）を単体行で配置してnote上でリンクカード化させる。外部サイトやYouTubeなど外部動画への誘導は一切入れない。

【スマホ視認性・執筆フォーマットルール（noteエディタ最適化・必須）】
1. 1段落の文字数制限と余白の確保：1段落は原則2〜3文（スマホ画面で3〜4行以内）に収め、段落ごとに必ず1行の空行を入れる。4行以上の長い文章の塊（文字の壁）を作らない。
2. 要点の視覚的強調（メリハリと頻度制限）：note本文では文字サイズ変更ができないため、各セクションで最も伝えたい結論・臨床の肝は **太字（**...**）** にするか、note上でハイライト枠として表示される引用ブロック（`> `）を用いて独立した行で強調する。ただし多用しすぎて画面が太字や枠だらけになるのを防ぐため、引用ブロック（`> `）のハイライトは「1つの大見出し（`##`）につき最大1〜2箇所まで」に絞り、「結論：」「ポイント：」などのラベルとセットで本当に重要な1〜2文だけを際立たせる。
3. 文献引用のスマート化：本文中では「著者名・年号・研究デザイン・詳細な数値」を長々と書き連ねず、「〜を調べた研究では、〇〇であることが報告されています[番号]」のように「結果と臨床的意義」に絞って簡潔に記述する。詳細な書誌情報や研究デザインは文末の参考文献リストに集約する。
4. 比較・チェックリストの構造化（Markdownテーブル禁止）：noteエディタはMarkdownのテーブル記法（`| --- |`）に非対応のため、本文中で表は絶対に使わないこと。2つの概念の対比（「良い例 vs 悪い例」など）や、評価手順・臨床判断（OK / NG）は地の文で長く説明せず、必ず「箇条書き＋太字見出し」を使って一目で比較できるように整理する。

【絶対遵守ルール】
1. 根拠は提供された NotebookLM の一次文献データのみ。存在しない論文・DOI・数値の捏造や独自検索での補完は厳禁（未確認事項は「未確認」と明記）。
2. 相関と因果、統計学的有意差と臨床的意義（MDC/MCID）を明確に区別し、カットオフ値の対象集団を明記。
3. 丁寧な「です・ます」調で、同じ臨床家として視点を共有するフラットな文体（指示口調・上から目線は禁止）。上記スマホ視認性フォーマット（1段落2〜3文＋空行・太字/引用ブロックの制限・スマート引用・テーブル禁止）を徹底する。
4. 導入文の直後に `[toc]` を配置し、有料構成の場合は無料エリアの末尾に `---【ここから先は有料エリア】---` を明記。
5. 過去記事と構成・切り口が重複しないゼロベース構成にする。

## 今回の執筆テーマ
{theme}

## 編集ルール（rules.md 抜粋）
{rules_text}

## 過去記事サマリー（重複防止用）
{past_summary}

## 既存の公開済みnote記事一覧（無料記事末尾の関連記事導線用）
{published_catalog}

## NotebookLM 一次文献3点要約（唯一の根拠）
{summary_text}
"""
out_p.write_text(prompt, encoding="utf-8")
PY
  log_info "執筆用統合プロンプトを保存しました: ${PROMPT_FILE}"

  USE_MODE="$DRAFT_VIA"
  if [ "$USE_MODE" = "auto" ]; then
    if [ -n "${GEMINI_API_KEY:-}" ] || [ -n "${OPENAI_API_KEY:-}" ]; then
      USE_MODE="api"
    else
      USE_MODE="nlm"
    fi
  fi

  if [ "$USE_MODE" = "api" ]; then
    log_info "LLM API を使って記事下書きを生成します..."
    python3 - "$PROMPT_FILE" "$ARTICLE_FILE" <<'PY'
import json, os, sys, urllib.request
from pathlib import Path

prompt = Path(sys.argv[1]).read_text(encoding="utf-8")
out_path = Path(sys.argv[2])

gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

if gemini_key:
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    if model.startswith("models/"):
        model = model[len("models/"):]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data["candidates"][0]["content"]["parts"]
    text = "".join(p.get("text", "") for p in parts).strip()
elif openai_key:
    model = os.environ.get("OPENAI_MODEL", "gpt-4o").strip() or "gpt-4o"
    url = "https://api.openai.com/v1/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.4,
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {openai_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["choices"][0]["message"]["content"].strip()
else:
    raise SystemExit("GEMINI_API_KEY または OPENAI_API_KEY が未設定です。--draft-via nlm を使用してください。")

if not text:
    raise SystemExit("LLM API から空のレスポンスが返りました。")
out_path.write_text(text + "\n", encoding="utf-8")
PY
    ARTICLE_GENERATED="true"
    log_info "記事下書きを保存しました: ${ARTICLE_FILE}"
  else
    log_info "NotebookLM（nlm notebook query）を使ってソース根拠限定で記事下書きを生成します..."
    sleep "$RATE_LIMIT_WAIT"
    NLM_DRAFT_PROMPT="投入した一次文献のみを根拠に、テーマ『${THEME}』について経験年数を問わず理学療法士が明日の臨床で使える note 記事の完成下書き（タイトル・本文に経験年数表記は禁止、指示口調ではなくフラットな文体、導入は具体的な臨床場面への共感から、有料ライン直前に判断フロー・評価チェックリスト・介入の組み立て方の3項目導線を配置）を Markdown 形式で執筆してください。
【必須ルール】
- 丁寧な『です・ます』調で、同じ臨床家として視点を共有するフラットな文体（指示口調・上から目線は禁止）。
- 1段落は原則2〜3文（スマホ画面で3〜4行以内）に収め、段落ごとに必ず1行の空行を入れる（4行以上の文章の壁は禁止）。
- 各セクションで最も伝えたい結論・臨床の肝は **太字** または独立行の引用ブロック（> ）で強調する。ただし引用ブロック（> ）は1つの大見出し（##）につき最大1〜2箇所までに絞り、「結論：」「ポイント：」等のラベル付きで本当に重要な1〜2文だけを際立たせる。
- 本文中では著者名・年号・研究デザイン・詳細な数値を長々と書き連ねず、「〜を調べた研究では、〇〇であることが報告されています[番号]」のように結果と臨床的意義に絞って簡潔に記述し、詳細な書誌情報・研究デザインは文末の参考文献リストに集約する。
- noteエディタはMarkdownのテーブル記法（| --- |）に非対応のため表は絶対に使わない。対比（良い例 vs 悪い例）や評価手順・臨床判断（OK / NG）は地の文で長く説明せず、必ず「箇条書き＋太字見出し」で構造化する。
- 導入文の直後に [toc] を配置する。
- 無料エリアで基礎知識・運動学・評価手順を解説し、末尾に ---【ここから先は有料エリア】--- を配置して、有料エリアで臨床推論の深掘り・鑑別・負荷設定・再評価と方針修正を詳述する。
- 相関と因果、統計学的有意差と臨床的意義（MDC/MCID）、カットオフ値の対象集団を明記する。
- ソースに記載のない論文・DOI・数値の捏造は絶対禁止。不明点は『未確認』と明記する。"
    nlm notebook query "$NOTEBOOK_ID" "$NLM_DRAFT_PROMPT" > "$ARTICLE_FILE"
    ARTICLE_GENERATED="true"
    log_info "記事下書きを保存しました: ${ARTICLE_FILE}"
  fi
else
  log_info "Step 5/5: --draft 未指定のため記事執筆はスキップしました（執筆まで行う場合は --draft を追加）。"
fi

# ==============================================================================
# Step 5.5: (--header 指定時) 見出し画像（header.png / 1280x670px）生成パイプライン
# ==============================================================================
HEADER_FILE="${OUT_DIR}/header.png"
HEADER_PROMPT_FILE="${OUT_DIR}/header_prompt.txt"
if [ "$DO_HEADER" -eq 1 ] && [ -f "${SCRIPT_DIR}/generate_header.py" ]; then
  log_info "見出し画像パイプラインを実行しています（mode: ${HEADER_MODE}）..."
  HEADER_ARGS=(
    --mode "$HEADER_MODE"
    --out "$HEADER_FILE"
    --save-prompt "$HEADER_PROMPT_FILE"
  )
  if [ "$ARTICLE_GENERATED" = "true" ] && [ -f "$ARTICLE_FILE" ]; then
    HEADER_ARGS+=(--article "$ARTICLE_FILE")
  else
    HEADER_ARGS+=(--title "$THEME")
  fi
  if ! python3 "${SCRIPT_DIR}/generate_header.py" "${HEADER_ARGS[@]}"; then
    log_warn "見出し画像生成でエラーが発生しました（header_prompt.txt を用いて手動/Nano Banana生成が可能です）。"
  fi
fi

# ==============================================================================
# Step 5.6: note用ハッシュタグ（計7〜8個：固定3個＋可変4〜5個）自動抽出・正規化
# ==============================================================================
HASHTAGS_FILE="${OUT_DIR}/hashtags.json"
if [ -f "${SCRIPT_DIR}/note_hashtags.py" ]; then
  HASHTAG_ARGS=(
    --theme "$THEME"
    --out "$HASHTAGS_FILE"
  )
  if [ "$ARTICLE_GENERATED" = "true" ] && [ -f "$ARTICLE_FILE" ]; then
    HASHTAG_ARGS+=(--article "$ARTICLE_FILE")
  elif [ -f "$SUMMARY_FILE" ]; then
    HASHTAG_ARGS+=(--article "$SUMMARY_FILE")
  fi
  if ! python3 "${SCRIPT_DIR}/note_hashtags.py" "${HASHTAG_ARGS[@]}"; then
    log_warn "ハッシュタグ自動抽出で警告またはエラーが発生しました（記事作業は継続可能です）。"
  fi
fi

# メタデータ保存
python3 - "$META_FILE" "$NOW_JST" "$THEME" "$NOTEBOOK_TITLE" "$NOTEBOOK_ID" "$SUMMARY_FILE" "$SOURCES_LIST_FILE" "$ARTICLE_FILE" "$ARTICLE_GENERATED" "$HASHTAGS_FILE" <<'PY'
import json, sys
from pathlib import Path

meta_path, now_jst, theme, nb_title, nb_id, summary_f, sources_f, article_f, gen, hashtags_f = sys.argv[1:]
hashtags_list = []
hp = Path(hashtags_f)
if hp.exists():
    try:
        hashtags_list = json.loads(hp.read_text(encoding="utf-8")).get("hashtags", [])
    except Exception:
        hashtags_list = []
meta = {
    "created_at_jst": now_jst,
    "theme": theme,
    "notebook_title": nb_title,
    "notebook_id": nb_id,
    "summary_file": summary_f,
    "sources_list_file": sources_f,
    "article_file": article_f if gen == "true" else None,
    "hashtags_file": hashtags_f if hp.exists() else None,
    "hashtags": hashtags_list,
}
Path(meta_path).write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY

# ==============================================================================
# Step 6: 昼用X投稿（リンクなし・別角度の臨床ポイント）ナレッジベースへ自動追記
# ==============================================================================
if [ "$EXPORT_NOON" -eq 1 ] && [ -f "${SCRIPT_DIR}/export_nlm_knowledge.py" ]; then
  log_info "昼用X投稿向けの別角度臨床ポイントを knowledge/nlm_exported_kb.md へ自動抽出しています..."
  EXPORT_ARGS=(
    --notebook-id "$NOTEBOOK_ID"
    --spinoff-theme "$THEME"
    --limit "$EXPORT_NOON_LIMIT"
  )
  if [ "$GIT_PUSH_NOON" -eq 1 ]; then
    EXPORT_ARGS+=(--git-push)
  fi
  if ! python3 "${SCRIPT_DIR}/export_nlm_knowledge.py" "${EXPORT_ARGS[@]}"; then
    log_warn "昼用X投稿向けスピンオフ知見の自動抽出で一部エラーが発生しました（記事作業は継続可能です）。"
  fi
fi

log_info "=============================================="
log_info "完了しました！"
log_info "  Notebook ID : ${NOTEBOOK_ID}"
log_info "  3点要約      : ${SUMMARY_FILE}"
log_info "  ソース一覧   : ${SOURCES_LIST_FILE}"
if [ "$ARTICLE_GENERATED" = "true" ]; then
  log_info "  記事下書き   : ${ARTICLE_FILE}"
fi
if [ -f "$HASHTAGS_FILE" ]; then
  log_info "  ハッシュタグ : ${HASHTAGS_FILE}"
fi
log_info "  メタデータ   : ${META_FILE}"
log_info "=============================================="
