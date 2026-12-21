"""コラム生成（tools/build-c-columns.py）の入力検査。WordPress の値は乗っ取りで書き換えられうる前提。
python3 -m unittest discover -s tests -p test_build_c_columns.py"""
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_c_columns", ROOT / "tools" / "build-c-columns.py")
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)


class SafeImageUrl(unittest.TestCase):
    def test_allows_known_hosts(self):
        for u in ("https://cms.contentsx.jp/wp-content/uploads/2026/04/a.webp",
                  "https://contentsx.jp/material/images/og/og-index.webp"):
            self.assertEqual(bc.safe_image_url(u, "FB"), u)

    def test_keeps_empty(self):
        self.assertEqual(bc.safe_image_url("", "FB"), "")

    def test_rejects_breakouts_and_other_hosts(self):
        for u in ('https://cms.contentsx.jp/a.webp" onerror="alert(1)',
                  "https://cms.contentsx.jp/a.webp') ; background:url('x",
                  "https://cms.contentsx.jp/a.webp</style><script>alert(1)</script>",
                  "javascript:alert(1)", "http://cms.contentsx.jp/a.webp",
                  "https://evil.example/a.webp", "https://contentsx.jp.evil.example/a.webp",
                  "//cms.contentsx.jp/a.webp", None, 123):
            self.assertEqual(bc.safe_image_url(u, "FB"), "FB", u)


class SafeSlug(unittest.TestCase):
    def test_allows_ascii_and_japanese(self):
        for s in ("manga-plot-guide", "採用マンガとは？4タイプ"):
            self.assertEqual(bc.safe_slug(s), s)

    def test_rejects_path_and_markup(self):
        for s in ("../index", "a/b", 'x"><script>', "a b", "", None, "..", "a%2Fb", "a#b", "a\x01b", "a&quot;b"):
            self.assertEqual(bc.safe_slug(s), "", s)


class JsonForScript(unittest.TestCase):
    def test_cannot_close_script(self):
        out = bc.json_for_script({"title": "</script><script>alert(1)</script> & co"})
        self.assertNotIn("</", out)
        self.assertNotIn("<script", out)
        self.assertEqual(json.loads(out)["title"], "</script><script>alert(1)</script> & co")


class SeoFields(unittest.TestCase):
    """WP の「SEOタイトル」「SEO説明文」は検索・SNS 向けの欄にだけ使い、見出しは記事タイトルのまま"""

    def build(self, **fields):
        full = dict({"id": 7, "slug": "seo-fields", "title_ja": "記事タイトル", "excerpt_ja": "一覧カードの抜粋",
                     "content": "<p>Body</p>"}, **fields)
        with patch.object(bc, "fetch_column_full", lambda col_id: full):
            return bc.build_one({"id": 7}, [], bc.TEMPLATE_PATH.read_text(encoding="utf-8"))[1]

    def test_prefers_seo_fields(self):
        page = self.build(seo_title="検索用タイトル", seo_description="検索用の<b>説明</b>\r\n文")
        for tag in ("<title>検索用タイトル｜ContentsX</title>",
                    '<meta property="og:title" content="検索用タイトル｜ContentsX">',
                    '<meta name="twitter:title" content="検索用タイトル｜ContentsX">',
                    '<meta name="description" content="検索用の説明 文">',
                    '<meta property="og:description" content="検索用の説明 文">',
                    "<h1>記事タイトル</h1>"):
            self.assertIn(tag, page)
        self.assertIn('"headline": "記事タイトル"', page)
        self.assertNotIn("一覧カードの抜粋", page)

    def test_falls_back_to_title_and_excerpt(self):
        for fields in ({"seo_title": " ", "seo_description": ""}, {}):  # 空欄・API に欄が無いとき
            page = self.build(**fields)
            self.assertIn("<title>記事タイトル｜ContentsX</title>", page)
            self.assertIn('<meta name="description" content="一覧カードの抜粋">', page)

    def test_long_values_are_shortened(self):
        page = self.build(seo_title="あ" * 70, seo_description="い" * 200)
        self.assertIn("<title>" + "あ" * 58 + "…｜ContentsX</title>", page)
        self.assertIn('<meta name="description" content="' + "い" * 128 + '…">', page)

    def test_site_name_written_by_editor_is_not_doubled(self):
        # サイト名はビルドが付ける。B と共有する記事に「｜ビズマンガ」と書かれても C で並べない
        for written in ("検索用｜ContentsX", "検索用 | Contents X", "検索用｜ビズマンガ", "検索用｜コラム｜ビズマンガ"):
            self.assertIn("<title>検索用｜ContentsX</title>", self.build(seo_title=written), written)
        self.assertIn("<title>記事タイトル｜ContentsX</title>", self.build(seo_title="｜ContentsX"))

    def test_saved_entities_are_shown_as_text(self):
        # WP は保存時に単独の「<」を &lt; に変える。検索結果に「&lt;」と出さない
        page = self.build(seo_title="費用&lt;相場", seo_description="A&amp;B &lt; C")
        self.assertIn("<title>費用&lt;相場｜ContentsX</title>", page)
        self.assertIn('<meta name="description" content="A&amp;B &lt; C">', page)

    def test_json_ld_stays_valid(self):
        page = self.build(title_ja='引用"と\\と</script>&', seo_description='説明"と\\と<b>&</b>')
        docs = [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]
        article = next(d for d in docs if d.get("@type") in ("Article", "BlogPosting"))
        self.assertEqual(article["headline"], '引用"と\\と</script>&')
        self.assertEqual(article["description"], '説明"と\\と&')
        self.assertEqual(page.count("</script>"), page.count("<script"))

    def test_huge_values_do_not_stall_the_build(self):
        # 末尾のサイト名を外す正規表現は長い値で遅くなる。先に1000字で切るので一瞬で終わる（切らないと20万字で約20秒）
        page = self.build(seo_title=" | Contents X" * 20000 + "x", seo_description="<" * 200000)
        self.assertIn("<title>| Contents X | Contents X", page)
        self.assertIn('<meta name="description" content="' + "&lt;" * 128 + '…">', page)

    def test_wp_values_are_not_expanded_as_placeholders(self):
        page = self.build(seo_title="{{CONTENT}}", seo_description="{{SLUG}}", content="<p>本文</p>")
        self.assertIn("<title>{{CONTENT}}｜ContentsX</title>", page)
        self.assertIn('<meta name="description" content="{{SLUG}}">', page)



class BodyAndDates(unittest.TestCase):
    """本文は許可したタグだけ、日付は YYYY-MM-DD だけを公開ページに出す"""

    def build(self, **fields):
        full = dict({"id": 7, "slug": "body-check", "title_ja": "記事タイトル", "excerpt_ja": "抜粋",
                     "content": "<p>Body</p>"}, **fields)
        with patch.object(bc, "fetch_column_full", lambda col_id: full):
            return bc.build_one({"id": 7}, [], bc.TEMPLATE_PATH.read_text(encoding="utf-8"))[1]

    def test_body_markup_is_reduced_to_the_allowlist(self):
        page = self.build(content=(
            '<h2 onclick="MARK1()">見出しA</h2><p style="x" data-en="&lt;img src=x onerror=MARK2&gt;" data-ja="&lt;">本文</p>'
            '<script>MARK3()</script><img src="x" onerror="MARK4()"><a href="javascript:MARK5()">a</a>'
            '<a href="&#1;javascript:MARK6()">b</a><iframe src="https://example.com/MARK7"></iframe>'
            '<svg onload="MARK8()"></svg><h2>見出しB</h2><a href="https://example.com/ok" class="k">c</a>'))
        for n in range(1, 9):
            self.assertNotIn(f"MARK{n}", page)
        self.assertNotIn("data-en=\"&lt;img", page)
        # 通常の本文と目次は今までどおり
        self.assertIn('<h2 id="sec-1">見出しA</h2>', page)
        self.assertIn('<a href="#sec-2">見出しB</a>', page)
        self.assertIn('<a href="https://example.com/ok" class="k" rel="noopener">c</a>', page)

    def test_ordinary_article_markup_is_kept(self):
        body = ('<h2 id="a">A</h2><p>t <strong>s</strong> <em>e</em></p><ul><li>1</li></ul>'
                '<figure><img src="https://cms.contentsx.jp/a.webp" alt="x" width="10" height="5"/><figcaption>c</figcaption></figure>'
                '<table><thead><tr><th scope="col">h</th></tr></thead><tbody><tr><td colspan="2">d</td></tr></tbody></table>'
                '<blockquote>q</blockquote><h3>B</h3>')
        self.assertEqual(bc.sanitize_html(body), body)

    def test_dates_must_be_real_ymd(self):
        bad = '2026-01-01"><script>MARK9()</script><meta x="'
        page = self.build(date_ymd=bad, modified_ymd=bad, date=bad)
        self.assertNotIn("MARK9", page)
        self.assertIn('content="2026-01-01T09:00:00+09:00"', page)
        page = self.build(date_ymd="2026-05-04", modified_ymd="2026-13-40", date="<b>x</b>")
        self.assertIn('"dateModified": "2026-05-04T09:00:00+09:00"', page)
        self.assertIn("2026.05.04 · ContentsX編集部", page)
        for v in (None, 20260504, "2026-5-4", "2026-02-30", "2026-05-04\n"):
            self.assertEqual(bc.safe_ymd(v, "FB"), "FB", v)
        self.assertEqual(bc.safe_ymd("2026-05-04"), "2026-05-04")

    def test_index_is_not_a_column_slug(self):
        for s in ("index", "Index", "INDEX", "index."):
            self.assertEqual(bc.safe_slug(s), "", s)

    def test_links_always_get_noopener(self):
        self.assertEqual(bc.sanitize_html('<a href="https://example.com" target="_blank" rel="opener nofollow">x</a>'),
                         '<a href="https://example.com" target="_blank" rel="nofollow noopener">x</a>')
        self.assertEqual(bc.sanitize_html('<a href="/x" rel="OPENER">x</a>'), '<a href="/x" rel="noopener">x</a>')

    def test_image_url_cannot_carry_character_references(self):
        self.assertEqual(bc.safe_image_url("https://contentsx.jp/a&#39;&#41;;position:fixed", "FB"), "FB")
        self.assertEqual(bc.safe_image_url("https://contentsx.jp/a.webp\n", "FB"), "FB")
        self.assertEqual(bc.safe_image_url("https://contentsx.jp/a\x01b.webp", "FB"), "FB")


class Listing(unittest.TestCase):
    """一覧ページの差し替えは、WP の値を置換の書式として解釈しない"""

    def test_backslashes_and_ampersands_are_literal(self):
        cols = [{"id": 1, "slug": "a", "title_ja": "Q&A C:\\data", "date_ymd": "2026-02-01"},
                {"id": 3, "slug": "bad slug", "title_ja": "NOPAGE", "date_ymd": "2026-01-02"},
                {"id": 2, "slug": "b", "title_ja": r"\074script\076MARK()\074/script\076 C:\data \g<0>",
                 "excerpt_ja": r"\074b\076", "category": r"\074i\076", "date": r"\074u\076", "date_ymd": "2026-01-01"}]
        d = Path(tempfile.mkdtemp())
        listing = d / "column.html"
        self.addCleanup(lambda: (listing.unlink(), d.rmdir()))
        listing.write_text(bc.LISTING_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        with patch.object(bc, "LISTING_PATH", listing), patch.object(bc, "ROOT", d), patch("builtins.print"):
            bc.update_column_listing(cols)
        out = listing.read_text(encoding="utf-8")
        self.assertNotIn("<script>MARK", out)
        grid = out.split("<!-- BUILD:COLUMN_GRID -->")[1].split("<!-- /BUILD:COLUMN_GRID -->")[0]
        self.assertIn(r"\074script\076MARK()\074/script\076 C:\data \g&lt;0&gt;", grid)
        self.assertNotIn("NOPAGE", out)
        self.assertNotIn('href="/column/"', grid)
        for tag in ("<script", "<b>", "<i>", "<u>"):
            self.assertNotIn(tag, grid)
        data = json.loads(re.search(r'id="cx-column-data">\n(.*?)\n</script>', out, re.S)[1])
        self.assertEqual(data["featured"]["title"], "Q&A C:\\data")


class PruneStalePages(unittest.TestCase):
    """WordPress の一覧から外れたコラムのページを消す。取り違えで全部消さない"""

    def folder(self, names):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink() for p in d.iterdir()] and None or d.rmdir())
        for n in names:
            (d / n).write_text("x", encoding="utf-8")
        return d

    def names(self, d):
        return sorted(p.name for p in d.iterdir())

    def test_removes_only_pages_missing_from_the_list(self):
        d = self.folder(["a.html", "b.html", "c.html", "index.html", "note.txt"])
        self.assertEqual(bc.prune_stale_pages(d, ["a", "b"]), (["c.html"], []))
        self.assertEqual(self.names(d), ["a.html", "b.html", "index.html", "note.txt"])

    def test_empty_list_removes_nothing(self):
        d = self.folder(["a.html", "index.html"])
        self.assertEqual(bc.prune_stale_pages(d, []), ([], []))
        self.assertEqual(self.names(d), ["a.html", "index.html"])

    def test_no_overlap_removes_nothing_without_the_flag(self):
        d = self.folder(["a.html", "b.html", "index.html"])
        self.assertEqual(bc.prune_stale_pages(d, ["zzz"]), ([], ["a.html", "b.html"]))
        self.assertEqual(self.names(d), ["a.html", "b.html", "index.html"])

    def test_same_page_under_another_spelling_is_kept(self):
        import unicodedata
        nfc = unicodedata.normalize("NFC", "マンガ広告ガイド")
        d = self.folder([nfc + ".html", "abc.html", "old.html", "index.html"])
        removed, kept = bc.prune_stale_pages(d, [unicodedata.normalize("NFD", nfc), "ABC"])
        self.assertEqual((removed, kept), (["old.html"], []))

    def test_boundary_of_the_many_rule(self):
        d = self.folder([f"s{i}.html" for i in range(4)] + [f"l{i}.html" for i in range(4)])
        removed, kept = bc.prune_stale_pages(d, [f"l{i}" for i in range(4)])   # 4件・ちょうど半分 → 消す
        self.assertEqual((len(removed), kept), (4, []))

    def test_index_page_is_kept_in_any_case(self):
        d = self.folder(["a.html", "old.html", "Index.html"])
        self.assertEqual(bc.prune_stale_pages(d, ["a"], allow_many=True), (["old.html"], []))

    def test_main_does_not_prune_when_the_list_matches_no_existing_page(self):
        # 一覧の取り違え: 今あるページと1件も重ならない → 新しいページは書くが、今あるページは消さない
        self.assertEqual(self.run_main([], slugs="xy", files=["a.html", "b.html", "index.html"]),
                         ["a.html", "b.html", "index.html", "x.html", "y.html"])

    def run_main(self, argv, fail=(), slugs="abc", files=("a.html", "b.html", "c.html", "old.html", "index.html")):
        d = self.folder(list(files))

        def build_one(col, all_cols, template):
            if col["slug"] in fail:
                raise ValueError("boom")
            return col["slug"], "new"
        cols = [{"id": i, "slug": s} for i, s in enumerate(slugs)]
        with patch.object(bc, "OUT_DIR", d), patch.object(bc, "ROOT", d), patch.object(bc, "fetch_columns_list", lambda: cols), \
                patch.object(bc, "build_one", build_one), patch.object(bc, "update_column_listing", lambda c: None), \
                patch("sys.argv", ["build-c-columns.py"] + argv), patch("builtins.print"):
            bc.main()
        return self.names(d)

    def test_main_prunes_only_after_a_complete_successful_build(self):
        self.assertNotIn("old.html", self.run_main([]))
        self.assertNotIn("old.html", self.run_main(["--skip-listing"]))
        for argv, fail in ((["--slug", "a"], ()), (["--dry-run"], ()), ([], ("b",))):
            self.assertIn("old.html", self.run_main(argv, fail), (argv, fail))

    def test_many_at_once_needs_the_flag(self):
        files = [f"s{i}.html" for i in range(6)] + ["live.html", "index.html"]
        d = self.folder(files)
        removed, kept = bc.prune_stale_pages(d, ["live"])
        self.assertEqual((removed, len(kept)), ([], 6))
        self.assertEqual(self.names(d), sorted(files))
        removed, kept = bc.prune_stale_pages(d, ["live"], allow_many=True)
        self.assertEqual((len(removed), kept), (6, []))
        self.assertEqual(self.names(d), ["index.html", "live.html"])


if __name__ == "__main__":
    unittest.main()
