#!/usr/bin/env python3
"""ContentsX 静的コラム生成ツール
WP API から全コラムを取得し、SEO最適化された静的HTMLを ContentX/column/{slug}.html に生成。

Usage:
  python3 tools/build-c-columns.py
  python3 tools/build-c-columns.py --slug manga-marketing-btob-guide  # 単一slug
"""
import argparse
import html
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from c_html import sanitize_html  # noqa: E402

API_BASE = "https://cms.contentsx.jp/wp-json/contentsx/v1"
SITE = "https://contentsx.jp"
ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = ROOT / "tools" / "templates" / "c-column.html.tpl"
OUT_DIR = ROOT / "column"
LISTING_PATH = ROOT / "column.html"


def fetch_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "ContentsX-BuildBot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def decode_slug(s):
    """WP API はWP管理画面でスラッグ未設定の記事に対しURLエンコード済み日本語を返す。
    GitHub Pages はファイル名のリテラル % を期待しないので、デコードして日本語のまま使う。"""
    if not s:
        return ""
    try:
        return urllib.parse.unquote(s)
    except Exception:
        return s


def fetch_columns_list():
    """ContentsX 表示対象のコラム一覧を取得 (show_site=contentsx または both)"""
    cols = fetch_json(f"{API_BASE}/columns?site=contentsx&per_page=100")
    # スラッグを必ずデコード形式に揃える
    if isinstance(cols, list):
        for c in cols:
            if isinstance(c, dict) and c.get("slug"):
                c["slug"] = decode_slug(c["slug"])
    return cols


def fetch_column_full(col_id):
    """単一コラムの本文付きデータを取得"""
    full = fetch_json(f"{API_BASE}/columns/{col_id}")
    if isinstance(full, dict) and full.get("slug"):
        full["slug"] = decode_slug(full["slug"])
    return full


def truncate_desc(text, length=120):
    """meta description用に本文から装飾を除去して切り詰め"""
    clean = re.sub(r"<[^>]+>", "", text)
    clean = re.sub(r"\s+", " ", clean).strip()
    if len(clean) > length:
        clean = clean[: length - 1] + "…"
    return clean


def escape_meta(s):
    """meta属性値のエスケープ"""
    return html.escape(s, quote=True)


# 編集者が末尾に書いたサイト名（「｜ContentsX」「｜ビズマンガ」など）。サイト名はビルドが付けるので外す
SITE_NAME_TAIL = re.compile(r"(?:\s*[|｜]\s*(?:コラム|ビズマンガ|BizManga|Contents ?X|イチオシ採用))+\s*$", re.IGNORECASE)


def plain_text(value):
    """WP の入力欄の値を1行の文字列にする（タグを外し、保存時に &lt; などへ変わった文字を戻し、空白をまとめる）。
    先に1000字で切る（どの欄も検索結果に出るのは百数十字。極端に長い値で正規表現が遅くなりビルドが止まるのを防ぐ）"""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", (value or "")[:1000])).split())


def json_text(s):
    """JSON-LD の文字列の中身（前後の引用符なし）"""
    return json_for_script(s, indent=None)[1:-1]


# WordPress の値は管理画面の乗っ取りで書き換えられうる前提で扱う（docs/operations/SECURITY.md P1）。
# サムネイルは meta 属性・JSON-LD・CSS url() の3か所にそのまま入るため、エスケープではなく
# 「許可したホストの https で、引用符・括弧・空白・山かっこ・バックスラッシュ・&（文字参照で括弧を作れる）を含まない」URLだけを通す。
SAFE_IMAGE_URL = re.compile(r"^https://(?:cms\.)?contentsx\.jp/[^\s\"'<>\\()&\x00-\x1f\x7f]*\Z")
DEFAULT_THUMB = "https://contentsx.jp/material/images/og/og-index.webp"


def safe_image_url(u, fallback=""):
    """許可した画像URLならそのまま、それ以外は fallback（空文字は空文字のまま）"""
    if not u:
        return u if isinstance(u, str) else fallback
    return u if isinstance(u, str) and SAFE_IMAGE_URL.match(u) else fallback


def safe_slug(s):
    """URL パス用のスラッグ。区切り・引用符・山かっこを含むものは使わない"""
    # index は一覧ページ（column/index.html）と重なるので使わない
    if not isinstance(s, str) or not s or re.search(r"[\s/\\\"'<>?#%&\x00-\x1f\x7f]", s) or s in (".", "..") or s.lower().rstrip(".") == "index":
        return ""
    return s


YMD = re.compile(r"\d{4}-\d{2}-\d{2}")


def safe_ymd(value, fallback=""):
    """実在する YYYY-MM-DD の日付だけを通す（meta 属性・JSON-LD にそのまま入るので、それ以外の形は使わない）"""
    if isinstance(value, str) and YMD.fullmatch(value):
        try:
            date.fromisoformat(value)
            return value
        except ValueError:
            pass
    return fallback


def existing_pages(out_dir):
    """片付けの対象になりうるページ（out_dir 直下の .html。index.html は除く）"""
    return sorted(p for p in out_dir.glob("*.html") if p.is_file() and p.name.lower() != "index.html")


def prune_stale_pages(out_dir, live_slugs, *, allow_many=False, before=None):
    """WordPress の一覧から外れたコラムのページを消す（取り下げた記事を公開し続けない）。

    消すのは out_dir 直下の .html だけで、index.html は残す。一覧が空のとき（取得の失敗・設定の誤り）は何も消さない。
    今あるページと一覧が1件も重ならないとき・一度に消す数が多いとき（3件を超え、かつ今あるページの半分を超える）は、一覧の取り違えで全部消す事故を防ぐため、
    allow_many が無ければ消さずに警告だけ出す。before は今回のビルドが書き込む前にあったページ（existing_pages の結果。
    省くと今のフォルダの中身）で、「重ならない」「半分を超える」はこれと比べる。戻り値は (消したファイル名, 消さずに残したファイル名)。
    """
    def key(name):
        # macOS とLinux でファイル名の扱い（濁点の表し方・大文字小文字）が違っても、同じページを別物と見なさない
        return unicodedata.normalize("NFC", name).lower()

    live = {key(f"{slug}.html") for slug in live_slugs}
    if not live:
        return [], []
    pages = existing_pages(out_dir) if before is None else [p for p in before if p.is_file()]
    stale = [p for p in pages if key(p.name) not in live]
    if not stale:
        return [], []
    # 今あるページと一覧が1件も重ならないのは、一覧の取り違えの疑いが強いので、数が少なくても消さない
    if len(stale) == len(pages) and not allow_many:
        return [], [p.name for p in stale]
    if len(stale) > 3 and len(stale) * 2 > len(pages) and not allow_many:
        return [], [p.name for p in stale]
    for p in stale:
        p.unlink()
    return [p.name for p in stale], []


def json_for_script(data, indent=2):
    """<script> 内に置く JSON。値に </script> があっても閉じないよう < > & を \\u 表記にする"""
    return (json.dumps(data, ensure_ascii=False, indent=indent)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


H2_PATTERN = re.compile(r"<h2(\s[^>]*)?>(.*?)</h2>", re.DOTALL | re.IGNORECASE)
H2_ID_ATTR = re.compile(r'\bid\s*=\s*"([^"]+)"', re.IGNORECASE)


def build_toc_and_inject_ids(content_html):
    """本文HTMLの <h2> を走査し id を付与し、目次HTMLを返す。

    h2 が 2 つ未満なら目次は出さない（空文字を返す）。
    Returns: (toc_html, content_with_ids)
    """
    if not content_html:
        return "", content_html or ""

    matches = list(H2_PATTERN.finditer(content_html))
    if len(matches) < 2:
        return "", content_html

    items = []
    pieces = []
    last_end = 0

    for i, m in enumerate(matches, start=1):
        attrs = m.group(1) or ""
        inner = m.group(2) or ""
        existing = H2_ID_ATTR.search(attrs)
        if existing:
            sec_id = existing.group(1)
            new_h2 = m.group(0)
        else:
            sec_id = f"sec-{i}"
            new_h2 = f'<h2{attrs} id="{sec_id}">{inner}</h2>'

        toc_text = re.sub(r"<[^>]+>", "", inner).strip()
        if not toc_text:
            continue

        items.append((sec_id, toc_text))
        pieces.append(content_html[last_end:m.start()])
        pieces.append(new_h2)
        last_end = m.end()

    pieces.append(content_html[last_end:])
    content_with_ids = "".join(pieces)

    if len(items) < 2:
        return "", content_html

    li_html = "".join(
        f'        <li><a href="#{escape_meta(sid)}">{escape_meta(text)}</a></li>\n'
        for sid, text in items
    )
    toc_html = (
        '    <nav class="cx-col-toc" aria-label="この記事の目次">\n'
        '      <p class="cx-col-toc-label">この記事の目次</p>\n'
        '      <ol class="cx-col-toc-list">\n'
        f'{li_html}'
        '      </ol>\n'
        '    </nav>\n'
    )
    return toc_html, content_with_ids


def build_related_cards(current_id, all_cols, category):
    """同一カテゴリから最大3本の関連記事カードHTMLを生成"""
    related = [c for c in all_cols if c["id"] != current_id and c.get("category") == category]
    # 足りなければ他カテゴリから補充
    if len(related) < 3:
        others = [c for c in all_cols if c["id"] != current_id and c.get("category") != category]
        related.extend(others[: 3 - len(related)])
    related = related[:3]

    cards = []
    for c in related:
        slug = safe_slug(c.get("slug", ""))
        if not slug:
            continue
        title = escape_meta(c.get("title_ja", "").strip())
        cat = escape_meta(c.get("category", ""))
        thumb = safe_image_url(c.get("thumbnail", ""))
        cards.append(f"""      <a href="/column/{slug}" class="cx-col-related-card">
        <div class="cx-col-related-card-img"><img src="{thumb}" alt="{title}" loading="lazy" width="400" height="225"></div>
        <div class="cx-col-related-card-body">
          <div class="cx-col-related-card-cat">{cat}</div>
          <div class="cx-col-related-card-title">{title}</div>
        </div>
      </a>""")
    return "\n".join(cards)


def build_one(col, all_cols, template):
    """1コラムの静的HTMLを生成"""
    col_id = col["id"]
    full = fetch_column_full(col_id)
    slug = safe_slug(full.get("slug", ""))
    if not slug:
        raise ValueError(f"unsafe or empty slug for column id={col_id}")
    title = full.get("title_ja", "").strip()
    title_en = full.get("title_en", "").strip()
    excerpt = full.get("excerpt_ja", "").strip()
    # 本文は許可したタグ・属性だけにする（script・イベント属性・javascript: の URL などは公開ページに出さない）
    content_html = sanitize_html(full.get("content"))
    category = full.get("category", "コラム")
    thumbnail = safe_image_url(full.get("thumbnail", DEFAULT_THUMB), DEFAULT_THUMB)
    # 日付は meta 属性・JSON-LD・本文にそのまま入るので、YYYY-MM-DD の形だけを使う
    date_ymd = safe_ymd(full.get("date_ymd"), "2026-01-01")
    modified_ymd = safe_ymd(full.get("modified_ymd"), date_ymd)
    date_display = date_ymd.replace("-", ".")

    def shorten(text):
        return text if len(text) <= 60 else text[:58] + "…"

    # 見出し h1・構造化データの headline・パンくずは記事タイトル
    title_short = shorten(title)
    # 検索結果・SNS 向けのタイトルと説明文は、WP の「SEOタイトル」「SEO説明文」を優先する（空なら記事タイトル・抜粋）
    seo_title = f"{shorten(SITE_NAME_TAIL.sub('', plain_text(full.get('seo_title'))) or title)}｜ContentsX"

    # description: SEO説明文 > 抜粋 > 本文先頭
    desc = plain_text(full.get("seo_description")) or excerpt or truncate_desc(content_html, 110)
    if len(desc) > 130:
        desc = desc[:128] + "…"

    # ISO 日付
    date_iso = f"{date_ymd}T09:00:00+09:00"
    modified_iso = f"{modified_ymd}T09:00:00+09:00"

    # 目次生成 + h2 に id を付与
    toc_html, content_with_ids = build_toc_and_inject_ids(content_html)

    # 関連記事カード
    related_cards = build_related_cards(col_id, all_cols, category)

    # プレースホルダ置換
    replacements = {
        "{{TITLE}}": escape_meta(seo_title),
        "{{TITLE_SHORT}}": escape_meta(title_short),
        "{{DESCRIPTION}}": escape_meta(desc),
        "{{SLUG}}": slug,
        "{{CATEGORY}}": escape_meta(category),
        "{{THUMBNAIL}}": thumbnail,
        "{{DATE_PUBLISHED}}": date_iso,
        "{{DATE_MODIFIED}}": modified_iso,
        "{{DATE_DISPLAY}}": date_display,
        "{{TOC}}": toc_html,
        "{{CONTENT}}": content_with_ids,
        "{{RELATED_CARDS}}": related_cards,
        # JSON-LD の中は HTML ではなく JSON の書き方で入れる
        "{{TITLE_SHORT_JSON}}": json_text(title_short),
        "{{DESCRIPTION_JSON}}": json_text(desc),
        "{{CATEGORY_JSON}}": json_text(category),
    }

    # 1回でまとめて置き換える（先に入れた WP の値の中の {{…}} を、後の置き換えで展開しない）
    output = re.sub(r"\{\{[A-Z_]+\}\}", lambda m: str(replacements.get(m.group(0), m.group(0))), template)

    return slug, output


def build_card(col):
    """1枚分のカードHTMLを生成 (column.html のグリッド用)"""
    slug = safe_slug(col.get("slug", ""))
    title = escape_meta(col.get("title_ja", "").strip())
    excerpt = escape_meta(col.get("excerpt_ja", "").strip())
    cat = escape_meta(col.get("category", "コラム"))
    thumb = safe_image_url(col.get("thumbnail", DEFAULT_THUMB), DEFAULT_THUMB)
    date_display = escape_meta(col.get("date", col.get("date_ymd", "")).replace("-", "."))
    return f"""          <a class="cx-col-card" href="/column/{slug}" data-category="{cat}">
            <div class="cx-col-card-img"><img src="{thumb}" alt="{title}" loading="lazy" width="400" height="225"></div>
            <div class="cx-col-card-body">
              <span class="cx-col-card-cat">{cat}</span>
              <h3 class="cx-col-card-title">{title}</h3>
              <p class="cx-col-card-meta">{date_display}</p>
            </div>
          </a>
"""


def update_column_listing(columns):
    """column.html のグリッド・カテゴリ・Featured・JSON-LD を再生成"""
    if not LISTING_PATH.exists():
        print(f"SKIP: {LISTING_PATH} not found")
        return
    s = LISTING_PATH.read_text(encoding="utf-8")

    # 日付降順 (date_ymd)
    # URL にできないスラッグの記事はページが作られないので、一覧にも出さない
    columns = [c for c in columns if safe_slug(c.get("slug", ""))]
    sorted_cols = sorted(columns, key=lambda c: c.get("date_ymd", ""), reverse=True)
    featured = sorted_cols[0] if sorted_cols else None
    rest = sorted_cols[1:] if featured else sorted_cols

    # カードHTML
    cards = "".join(build_card(c) for c in rest)
    start = "<!-- BUILD:COLUMN_GRID -->"
    end = "<!-- /BUILD:COLUMN_GRID -->"
    block = f"{start}\n{cards}          {end}"
    pattern = re.compile(re.escape(start) + r"[\s\S]*?" + re.escape(end))
    if pattern.search(s):
        s = pattern.sub(lambda m: block, s)  # 関数で渡す（WP の値の中の \\ を置換の書式として解釈させない）

    # カテゴリ集計
    cat_counts = {}
    for c in sorted_cols:
        k = c.get("category") or "その他"
        cat_counts[k] = cat_counts.get(k, 0) + 1
    sorted_cats = sorted(
        [{"name": k, "count": v} for k, v in cat_counts.items()],
        key=lambda x: (x["name"] == "その他", -x["count"]),
    )

    # cx-column-data JSON
    data_payload = {
        "total": len(sorted_cols),
        "categories": sorted_cats,
        "featured": {
            "slug": featured.get("slug", ""),
            "title": featured.get("title_ja", ""),
            "excerpt": featured.get("excerpt_ja", ""),
            "thumbnail": safe_image_url(featured.get("thumbnail"), DEFAULT_THUMB) or DEFAULT_THUMB,
            "category": featured.get("category") or "",
            "date": featured.get("date", ""),
        } if featured else None,
    }
    data_tag = (
        '<script type="application/json" id="cx-column-data">\n'
        + json_for_script(data_payload)
        + "\n</script>"
    )
    data_pattern = re.compile(
        r'<script type="application/json" id="cx-column-data">[\s\S]*?</script>'
    )
    if data_pattern.search(s):
        s = data_pattern.sub(lambda m: data_tag, s)

    # ItemList JSON-LD
    ld = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "ContentsX コラム一覧",
        "numberOfItems": len(sorted_cols),
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i,
                "url": f"{SITE}/column/{c.get('slug', '')}",
                "name": c.get("title_ja") or str(c.get("id")),
            }
            for i, c in enumerate(sorted_cols, start=1)
        ],
    }
    ld_tag = (
        '<script type="application/ld+json" id="column-itemlist-ld">\n'
        + json_for_script(ld)
        + "\n</script>"
    )
    ld_pattern = re.compile(
        r'<script type="application/ld\+json" id="column-itemlist-ld">[\s\S]*?</script>'
    )
    if ld_pattern.search(s):
        s = ld_pattern.sub(lambda m: ld_tag, s)

    LISTING_PATH.write_text(s, encoding="utf-8")
    print(f"  ✓ {LISTING_PATH.relative_to(ROOT)} 更新（{len(sorted_cols)}本・{len(sorted_cats)}カテゴリ）")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--slug", help="特定 slug のみ再生成", default=None)
    parser.add_argument("--dry-run", action="store_true", help="ファイル書き込みせず出力のみ")
    parser.add_argument("--skip-listing", action="store_true", help="column.html 一覧の更新をスキップ")
    parser.add_argument("--allow-mass-prune", action="store_true",
                        help="一覧に無いページが多くても消す（既定は、数が多いと消さずに警告する）")
    args = parser.parse_args()

    if not TEMPLATE_PATH.exists():
        print(f"ERROR: テンプレート未設置 {TEMPLATE_PATH}", file=sys.stderr)
        sys.exit(1)

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print("→ WP API からコラム一覧を取得中...")
    all_cols = fetch_columns_list()
    print(f"  {len(all_cols)}件のコラムを発見")

    if args.slug:
        all_cols_filtered = [c for c in all_cols if c.get("slug") == args.slug]
        if not all_cols_filtered:
            print(f"ERROR: slug '{args.slug}' が見つかりません", file=sys.stderr)
            sys.exit(1)
        targets = all_cols_filtered
    else:
        targets = all_cols

    before = existing_pages(OUT_DIR)
    generated = []
    failed = 0
    for col in targets:
        try:
            slug, html_out = build_one(col, all_cols, template)
            out_path = OUT_DIR / f"{slug}.html"
            if args.dry_run:
                print(f"  [dry-run] {out_path.relative_to(ROOT)}  ({len(html_out)} chars)")
            else:
                out_path.write_text(html_out, encoding="utf-8")
                print(f"  ✓ {out_path.relative_to(ROOT)}  ({len(html_out)} chars)")
            generated.append(slug)
        except Exception as e:
            failed += 1
            print(f"  × {col.get('slug', col.get('id'))}: {e}", file=sys.stderr)

    print(f"\n{len(generated)}本生成完了")

    # 一覧から外れたコラムのページを消す（全件のビルドがすべて成功したときだけ。一部でも失敗した回は消さない）
    if not args.slug and not args.dry_run:
        if failed:
            print(f"::warning::{failed}本の生成に失敗したため、古いページの片付けは行いません", file=sys.stderr)
        else:
            removed, kept = prune_stale_pages(OUT_DIR, generated, allow_many=args.allow_mass_prune, before=before)
            for name in removed:
                print(f"  − column/{name} を削除（WordPress の一覧に無い）")
            if kept:
                print(f"::warning::WordPress の一覧に無いページが {len(kept)} 件あります（数が多い、または一覧と1件も重ならないので消していません）。"
                      "消してよければ --allow-mass-prune を付けて実行してください", file=sys.stderr)

    # 一覧ページ更新（slug指定なし、dry-runでなく、skipされていない場合）
    if not args.slug and not args.dry_run and not args.skip_listing:
        print("\n→ column.html (一覧) を更新中...")
        update_column_listing(all_cols)

    return 0


if __name__ == "__main__":
    sys.exit(main())
