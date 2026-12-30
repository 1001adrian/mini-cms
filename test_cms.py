import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from cms import (
    Body,
    Category,
    ContentStore,
    EditorialService,
    FixedClock,
    InMemoryPostRepository,
    PageRequest,
    PostIdentifier,
    PostNotFound,
    PublicationStatus,
    Slug,
    SlugAllocator,
    Tag,
    Tags,
    Timestamp,
    Title,
)

PROJECT = Path(__file__).resolve().parent


def slugs(posts):
    return [str(post.slug()) for post in posts]


class TestValueObjects(unittest.TestCase):
    def test_slug_from_title_with_accents(self):
        self.assertEqual(str(Title("Serviço Digital!").slug()), "servico-digital")

    def test_slug_falls_back_to_untitled(self):
        self.assertEqual(str(Title("!!!").slug()), "untitled")

    def test_invalid_slug_rejected(self):
        for value in ("", "Has Upper", "a--b", "-a", "a b", "a/b", 42):
            with self.assertRaises(ValueError):
                Slug(value)

    def test_tag_normalization_and_deduplication(self):
        tags = Tags(["Python 3", "python-3", "  Web  ", "web"])
        self.assertEqual(tags.as_list(), ["python-3", "web"])
        self.assertEqual(str(Tag("Serviço")), "servico")
        with self.assertRaises(ValueError):
            Tag("   ")
        with self.assertRaises(ValueError):
            Tag("!!!")

    def test_category_equality_ignores_case_and_accents(self):
        self.assertEqual(Category("Notícias"), Category("noticias"))
        with self.assertRaises(ValueError):
            Category("")

    def test_page_request_validation(self):
        request = PageRequest(3, 10)
        self.assertEqual(request.offset(), 20)
        for arguments in ((0, 10), (1, 0), (1, 101), ("1", 10), (1, True)):
            with self.assertRaises(ValueError):
                PageRequest(*arguments)

    def test_timestamp_requires_timezone_and_parses_z(self):
        with self.assertRaises(ValueError):
            Timestamp(datetime(2026, 12, 27, 10, 0))
        parsed = Timestamp.from_iso("2026-12-27T13:00:00Z")
        self.assertEqual(parsed.iso(), "2026-12-27T13:00:00+00:00")
        shifted = Timestamp.from_iso("2026-12-27T10:00:00-03:00")
        self.assertEqual(shifted, parsed)
        with self.assertRaises(ValueError):
            Timestamp.from_iso("not a date")

    def test_fixed_clock_advances(self):
        clock = FixedClock.at_iso("2026-12-27T10:00:00+00:00")
        clock.advance(hours=2, minutes=30)
        self.assertEqual(clock.now().iso(), "2026-12-27T12:30:00+00:00")

    def test_control_characters_are_rejected(self):
        poisoned = (
            "Evil\x1b[2JTitle",
            "First line\nFAKE LINE",
            "Tabbed\tTitle",
            "Reversed\u202eTitle",
        )
        for value_object in (Title, Category):
            for value in poisoned:
                with self.assertRaises(ValueError):
                    value_object(value)
        for value in ("body\x1b[31mRED", "body\u202eRED"):
            with self.assertRaises(ValueError):
                Body(value)
        title = Title("Memórias Póstumas — edição d'autor")
        self.assertEqual(title.as_text(), "Memórias Póstumas — edição d'autor")
        body = Body("Para um.\n\nPara dois\tcom tab.")
        self.assertIn("\n\n", body.as_text())

    def test_oversized_identifier_and_page_are_rejected(self):
        largest = PostIdentifier(9223372036854775807)
        self.assertEqual(largest.as_int(), 9223372036854775807)
        with self.assertRaises(ValueError):
            PostIdentifier(9223372036854775808)
        with self.assertRaises(ValueError):
            PageRequest(99999999999999999999999, 10)
        self.assertEqual(PageRequest(1000000, 100).offset(), 99999900)

    def test_timestamp_out_of_range_is_rejected(self):
        for value in ("9999-12-31T23:59:59-23:59",
                      "0001-01-01T00:00:00+23:59"):
            with self.assertRaises(ValueError):
                Timestamp.from_iso(value)
        clock = FixedClock.at_iso("9999-12-31T00:00:00+00:00")
        with self.assertRaises(ValueError):
            clock.advance(days=1)

    def test_categories_without_slug_key_do_not_collide(self):
        self.assertNotEqual(Category("!!!"), Category("???"))
        self.assertNotEqual(Category("日本"), Category("中文"))
        self.assertEqual(Category("日本"), Category("日本"))

    def test_validation(self):
        store = ContentStore(":memory:")
        with self.assertRaises(ValueError):
            store.create(Title(""), Body("body"))
        with self.assertRaises(ValueError):
            store.create(Title("News"), Body(""))
        with self.assertRaises(ValueError):
            PublicationStatus("archived")
        post = store.create(Title("News"), Body("one"))
        other_store = ContentStore(":memory:")
        with self.assertRaises(ValueError):
            other_store.publish(post)


class TestPosts(unittest.TestCase):
    def setUp(self):
        self.clock = FixedClock.at_iso("2026-12-27T10:00:00+00:00")
        self.store = ContentStore(":memory:", clock=self.clock)

    def create_published(self, title, body="body", **keywords):
        post = self.store.create(Title(title), Body(body), **keywords)
        return self.store.publish(post)

    def test_duplicate_titles_get_unique_slugs(self):
        first = self.store.create(Title("News"), Body("one"))
        second = self.store.create(Title("News"), Body("two"))
        third = self.store.create(Title("News!"), Body("three"))
        self.assertEqual(slugs([first, second, third]),
                         ["news", "news-2", "news-3"])
        self.assertIn("created_at: 2026-12-27T10:00:00+00:00", str(first))
        self.assertIn("published_at: \n", str(first) + "\n")

    def test_reserved_index_slug_gets_suffix(self):
        post = self.create_published("Index", "post body here")
        self.assertEqual(str(post.slug()), "index-2")
        imported = self.store.import_data({"version": 1, "posts": [
            {"slug": "index", "title": "Other", "body": "x",
             "status": "published"}]})
        self.assertEqual(slugs(imported), ["index-3"])

    def test_only_published_are_listed(self):
        post = self.store.create(Title("Draft post"), Body("body"))
        self.assertEqual(len(self.store.published_posts()), 0)
        updated = self.store.publish(post)
        self.assertIn("status: published", str(updated))
        published = self.store.published_posts()
        self.assertEqual(len(published), 1)
        self.assertIn("title: Draft post", str(published))
        self.store.unpublish(post)
        self.assertEqual(len(self.store.published_posts()), 0)

    def test_find_by_identifier_and_slug(self):
        self.store.create(Title("News"), Body("one"))
        self.assertIn("slug: news", str(self.store.find(PostIdentifier(1))))
        self.assertIn("title: News", str(self.store.find_by_slug("news")))
        self.assertIsNone(self.store.find(PostIdentifier(99)))
        self.assertIsNone(self.store.find_by_slug("missing"))

    def test_publication_dates_follow_injected_clock(self):
        post = self.store.create(Title("Timed"), Body("body"))
        self.clock.advance(days=1)
        published = self.store.publish(post)
        self.assertIn("created_at: 2026-12-27T10:00:00+00:00", str(published))
        self.assertIn("published_at: 2026-12-28T10:00:00+00:00", str(published))
        draft = self.store.unpublish(published)
        self.assertIn("published_at: \n", str(draft) + "\n")
        self.clock.advance(days=2)
        republished = self.store.publish(draft)
        self.assertIn("published_at: 2026-12-30T10:00:00+00:00", str(republished))
        stored = self.store.find_by_slug("timed")
        self.assertIn("published_at: 2026-12-30T10:00:00+00:00", str(stored))

    def test_tags_and_categories_are_persisted_and_filterable(self):
        self.create_published(
            "Python news", tags=["Python", "python", "Web"],
            categories=["Notícias", "noticias"], category="Tech")
        self.create_published("Other", tags=["cooking"], categories=["Food"])
        self.store.create(Title("Draft"), Body("x"), tags=["python"])
        found = self.store.find_by_slug("python-news")
        self.assertIn("tags: python, web", str(found))
        self.assertIn("categories: Notícias, Tech", str(found))
        self.assertEqual(slugs(self.store.posts_by_tag("PYTHON")), ["python-news"])
        self.assertEqual(
            slugs(self.store.posts_by_tag("python", include_drafts=True)),
            ["draft", "python-news"])
        self.assertEqual(
            slugs(self.store.posts_by_category("noticias")), ["python-news"])
        self.assertEqual(len(self.store.posts_by_category("missing")), 0)

    def test_search_title_body_tag_and_category_accent_insensitive(self):
        self.create_published(
            "Serviço Digital", "Atendimento ao cidadão",
            tags=["governo"], categories=["Notícias"])
        self.create_published("Cooking", "Recipes for dinner", tags=["food"])
        self.store.create(Title("Serviço rascunho"), Body("governo"))
        self.assertEqual(slugs(self.store.search("servico")), ["servico-digital"])
        self.assertEqual(slugs(self.store.search("CIDADAO")), ["servico-digital"])
        self.assertEqual(slugs(self.store.search("governo")), ["servico-digital"])
        self.assertEqual(slugs(self.store.search("noticias")), ["servico-digital"])
        self.assertEqual(
            slugs(self.store.search("servico", include_drafts=True)),
            ["servico-rascunho", "servico-digital"])
        self.assertEqual(len(self.store.search("absent")), 0)
        with self.assertRaises(ValueError):
            self.store.search("   ")

    def test_pagination_of_published_posts(self):
        for number in range(1, 8):
            self.create_published(f"Post {number}")
            self.clock.advance(hours=1)
        self.store.create(Title("Draft"), Body("x"))
        first = self.store.published_posts(PageRequest(1, 3))
        self.assertEqual(slugs(first), ["post-7", "post-6", "post-5"])
        self.assertEqual(first.total_items(), 7)
        self.assertEqual(first.total_pages(), 3)
        self.assertTrue(first.has_next())
        self.assertFalse(first.has_previous())
        last = self.store.published_posts(PageRequest(3, 3))
        self.assertEqual(slugs(last), ["post-1"])
        self.assertFalse(last.has_next())
        self.assertTrue(last.has_previous())
        beyond = self.store.published_posts(PageRequest(9, 3))
        self.assertEqual(len(beyond), 0)
        self.assertEqual(beyond.total_items(), 7)
        self.assertIn("page 1 of 3 (7 posts)", str(first))

    def test_paginated_search_and_listing(self):
        for number in range(1, 6):
            self.create_published(f"Python {number}", "about python")
        page = self.store.search("python", page_request=PageRequest(2, 2))
        self.assertEqual(len(page), 2)
        self.assertEqual(page.total_items(), 5)
        drafts = self.store.list_posts("draft", PageRequest(1, 10))
        self.assertEqual(drafts.total_items(), 0)
        self.assertEqual(drafts.total_pages(), 0)
        with self.assertRaises(ValueError):
            self.store.list_posts("archived")


class TestJsonExchange(unittest.TestCase):
    def setUp(self):
        self.clock = FixedClock.at_iso("2026-12-27T10:00:00+00:00")
        self.store = ContentStore(":memory:", clock=self.clock)

    def test_json_round_trip_preserves_everything(self):
        post = self.store.create(
            Title("Serviço <Digital>"), Body("Linha um\n\nLinha dois"),
            tags=["governo"], categories=["Notícias"])
        self.clock.advance(hours=3)
        self.store.publish(post)
        self.store.create(Title("Draft"), Body("secret"), tags=["wip"])
        data = self.store.export_data()
        self.assertEqual(data["version"], 1)
        self.assertEqual(len(data["posts"]), 2)
        target = ContentStore(":memory:")
        created = target.import_data(data)
        self.assertEqual(len(created), 2)
        imported = target.find_by_slug("servico-digital")
        self.assertEqual(imported.to_dict(), data["posts"][1])
        self.assertEqual(len(target.published_posts()), 1)
        published_only = self.store.export_data(include_drafts=False)
        self.assertEqual(len(published_only["posts"]), 1)

    def test_import_slug_collisions_get_suffixes(self):
        self.store.create(Title("News"), Body("existing"))
        data = {"version": 1, "posts": [
            {"slug": "news", "title": "Imported", "body": "one"},
            {"slug": "news", "title": "Imported again", "body": "two"},
            {"title": "News", "body": "three"},
        ]}
        created = self.store.import_data(data)
        self.assertEqual(slugs(created), ["news-2", "news-3", "news-4"])

    def test_import_published_without_date_uses_creation_date(self):
        data = {"version": 1, "posts": [{
            "title": "Old post", "body": "body", "status": "published",
            "created_at": "2020-01-02T03:04:05+00:00"}]}
        created = self.store.import_data(data)
        self.assertIn("published_at: 2020-01-02T03:04:05+00:00",
                      str(created.as_list()[0]))

    def test_import_validation_rejects_bad_payloads_atomically(self):
        payloads = [
            [],
            {"version": 2, "posts": []},
            {"version": 1},
            {"version": 1, "posts": {}, },
            {"version": 1, "posts": [], "extra": True},
            {"version": 1, "posts": [{"body": "x"}]},
            {"version": 1, "posts": [{"title": "x"}]},
            {"version": 1, "posts": [{"title": " ", "body": "x"}]},
            {"version": 1, "posts": [{"title": "x", "body": "y", "slug": "Bad Slug"}]},
            {"version": 1, "posts": [{"title": "x", "body": "y", "status": "archived"}]},
            {"version": 1, "posts": [{"title": "x", "body": "y", "tags": "python"}]},
            {"version": 1, "posts": [{"title": "x", "body": "y", "tags": [1]}]},
            {"version": 1, "posts": [{"title": "x", "body": "y", "unknown": 1}]},
            {"version": 1, "posts": [{"title": "x", "body": "y",
                                      "created_at": "yesterday"}]},
            {"version": 1, "posts": [{"title": "x", "body": "y",
                                      "created_at": "2026-01-01T00:00:00"}]},
            {"version": 1, "posts": [{"title": "x", "body": "y",
                                      "published_at": "2026-01-01T00:00:00+00:00"}]},
            {"version": 1, "posts": [{
                "title": "x", "body": "y", "status": "published",
                "created_at": "2026-01-02T00:00:00+00:00",
                "published_at": "2026-01-01T00:00:00+00:00"}]},
            {"version": 1, "posts": [
                {"title": "good", "body": "y"},
                {"title": "", "body": "y"}]},
        ]
        for payload in payloads:
            with self.assertRaises(ValueError, msg=repr(payload)):
                self.store.import_data(payload)
            self.assertEqual(len(self.store.list_posts("all")), 0)

    def test_json_file_round_trip_and_errors(self):
        self.store.create(Title("News"), Body("one"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "posts.json"
            self.store.export_json(path)
            decoded = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(decoded["posts"][0]["slug"], "news")
            target = ContentStore(":memory:")
            self.assertEqual(len(target.import_json(path)), 1)
            broken = Path(directory) / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                target.import_json(broken)
            with self.assertRaises(ValueError):
                target.import_json(Path(directory) / "missing.json")


class TestHtmlExport(unittest.TestCase):
    def setUp(self):
        self.clock = FixedClock.at_iso("2026-12-27T10:00:00+00:00")
        self.store = ContentStore(":memory:", clock=self.clock)

    def test_static_export_escapes_html_and_skips_drafts(self):
        post = self.store.create(
            Title('<script>alert("x")</script> & News'),
            Body("First <b>paragraph</b>\nsecond line\n\n"
                 "Another & paragraph"),
            tags=["a&b"], categories=["<News>"])
        self.store.publish(post)
        self.store.create(Title("Secret draft"), Body("hidden"))
        with tempfile.TemporaryDirectory() as directory:
            result = self.store.export_html(Path(directory) / "site")
            self.assertEqual(result.page_count(), 1)
            index = result.index_path().read_text(encoding="utf-8")
            self.assertIn('href="script-alert-x-script-news.html"', index)
            self.assertNotIn("<script>", index)
            self.assertNotIn("Secret draft", index)
            page_path = result.directory() / result.filenames()[0]
            page = page_path.read_text(encoding="utf-8")
            self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", page)
            self.assertIn("First &lt;b&gt;paragraph&lt;/b&gt;<br>", page)
            self.assertIn("<p>Another &amp; paragraph</p>", page)
            self.assertIn("Categories: &lt;News&gt;", page)
            self.assertIn("Tags: a-b", page)
            self.assertIn("2026-12-27T10:00:00+00:00", page)
            self.assertNotIn("hidden", page)

    def test_empty_export_still_writes_index(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.store.export_html(directory)
            self.assertEqual(result.page_count(), 0)
            self.assertTrue(result.index_path().exists())


class TestMigrationAndCli(unittest.TestCase):
    def test_legacy_database_without_date_columns_is_migrated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.db"
            connection = sqlite3.connect(path)
            connection.execute(
                "CREATE TABLE posts (id INTEGER PRIMARY KEY, "
                "title TEXT NOT NULL, slug TEXT UNIQUE NOT NULL, "
                "body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft' "
                "CHECK (status IN ('draft','published')))")
            connection.execute(
                "INSERT INTO posts(title, slug, body, status) "
                "VALUES ('Old', 'old', 'body', 'published')")
            connection.commit()
            connection.close()
            store = ContentStore(str(path))
            old = store.find_by_slug("old")
            self.assertIn("title: Old", str(old))
            created = store.create(Title("Old"), Body("new"), tags=["fresh"])
            self.assertEqual(str(created.slug()), "old-2")
            self.assertEqual(len(store.published_posts()), 1)
            store.close()

    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "cms.py", *arguments], cwd=PROJECT,
            capture_output=True, text=True, timeout=30)

    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = str(root / "cms.db")
            created = self.run_cli(
                "create", "--db", database, "--title", "Serviço Digital",
                "--body", "Atendimento <online>", "--tag", "governo",
                "--category", "Notícias", "--publish")
            self.assertEqual(created.returncode, 0, created.stderr)
            self.assertIn("slug: servico-digital", created.stdout)
            self.run_cli("create", "--db", database, "--title", "Draft",
                         "--body", "hidden")
            listing = self.run_cli("list", "--db", database,
                                   "--page", "1", "--per-page", "10")
            self.assertIn("Serviço Digital", listing.stdout)
            self.assertNotIn("hidden", listing.stdout)
            self.assertIn("page 1 of 1 (1 posts)", listing.stdout)
            search = self.run_cli("search", "--db", database, "governo")
            self.assertIn("servico-digital", search.stdout)
            site = root / "site"
            exported = self.run_cli("export-html", "--db", database, str(site))
            self.assertEqual(exported.returncode, 0, exported.stderr)
            self.assertTrue((site / "index.html").exists())
            self.assertIn("&lt;online&gt;",
                          (site / "servico-digital.html").read_text("utf-8"))
            dump = root / "posts.json"
            self.run_cli("export-json", "--db", database, str(dump))
            other = str(root / "other.db")
            imported = self.run_cli("import-json", "--db", other, str(dump))
            self.assertIn("imported 2 posts", imported.stdout)
            shown = self.run_cli("show", "--db", other, "--slug", "draft")
            self.assertIn("status: draft", shown.stdout)
            unpublished = self.run_cli("unpublish", "--db", other, "--id", "1")
            self.assertIn("status: draft", unpublished.stdout)
            republished = self.run_cli("publish", "--db", other, "--id", "1")
            self.assertIn("status: published", republished.stdout)

    def test_cli_errors_return_nonzero(self):
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "cms.db")
            missing = self.run_cli("show", "--db", database, "--id", "99")
            self.assertEqual(missing.returncode, 2)
            self.assertIn("post not found", missing.stderr)
            invalid = self.run_cli(
                "create", "--db", database, "--title", " ", "--body", "x")
            self.assertEqual(invalid.returncode, 2)
            no_command = self.run_cli()
            self.assertEqual(no_command.returncode, 2)


    def test_poisoned_input_and_bad_database_never_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = str(root / "cms.db")
            poisoned = self.run_cli(
                "create", "--db", database,
                "--title", "Evil\x1b[2JTitle\nFAKE LINE", "--body", "x")
            self.assertEqual(poisoned.returncode, 2)
            self.assertNotIn("\x1b", poisoned.stderr)
            self.assertNotIn("Traceback", poisoned.stderr)
            unknown = self.run_cli("evil\x1b[2Jcommand")
            self.assertEqual(unknown.returncode, 2)
            self.assertNotIn("\x1b", unknown.stderr)
            oversized = self.run_cli(
                "show", "--db", database, "--id", "99999999999999999999999")
            self.assertEqual(oversized.returncode, 2)
            self.assertNotIn("Traceback", oversized.stderr)
            largest = self.run_cli(
                "show", "--db", database, "--id", "9223372036854775807")
            self.assertEqual(largest.returncode, 2)
            self.assertIn("post not found", largest.stderr)
            for bad_database in (directory, str(root / "missing" / "x.db")):
                result = self.run_cli("list", "--db", bad_database)
                self.assertEqual(result.returncode, 2, bad_database)
                self.assertIn("database error", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
            corrupt = root / "corrupt.db"
            corrupt.write_bytes(b"not a database at all" * 10)
            result = self.run_cli("list", "--db", str(corrupt))
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
            payload = root / "import.json"
            payload.write_text(json.dumps(
                {"version": 1, "posts": [], "evil\x1b[2J\nFAKE": 1}))
            result = self.run_cli("import-json", "--db", database, str(payload))
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("\x1b", result.stderr)
            self.assertNotIn("FAKE\nerror", result.stderr)
            payload.write_text(json.dumps({"version": 1, "posts": [{
                "title": "T", "body": "B", "status": "published",
                "created_at": "9999-12-31T23:59:59-23:59",
                "published_at": "9999-12-31T23:59:59-23:59"}]}))
            result = self.run_cli("import-json", "--db", database, str(payload))
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
            payload.write_text(
                '{"version":1,"posts":' + "[" * 10000 + "]" * 10000 + "}")
            result = self.run_cli("import-json", "--db", database, str(payload))
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
            created = self.run_cli(
                "create", "--db", database, "--title", "Memórias",
                "--body", "Para um.\n\nPara dois.", "--publish")
            self.assertEqual(created.returncode, 0, created.stderr)
            listing = self.run_cli("list", "--db", database)
            self.assertIn("Para dois.", listing.stdout)

    def test_export_refuses_legacy_reserved_slug(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = str(root / "cms.db")
            store = ContentStore(database)
            store.close()
            connection = sqlite3.connect(database)
            connection.execute(
                "INSERT INTO posts(title, slug, body, status, created_at, "
                "published_at) VALUES ('Index', 'index', 'body', "
                "'published', '2026-12-27T10:00:00+00:00', "
                "'2026-12-27T10:00:00+00:00')")
            connection.commit()
            connection.close()
            site = root / "site"
            result = self.run_cli("export-html", "--db", database, str(site))
            self.assertEqual(result.returncode, 2)
            self.assertIn("reserved slug", result.stderr)
            self.assertFalse(site.exists())


class TestDomainDrivenDesign(unittest.TestCase):
    def setUp(self):
        self.clock = FixedClock.at_iso("2026-12-27T10:00:00+00:00")
        self.repository = InMemoryPostRepository()
        self.events = []
        self.service = EditorialService(
            self.repository, clock=self.clock,
            event_handlers=[self.events.append])

    def test_application_service_runs_on_in_memory_repository(self):
        post = self.service.create(
            Title("Serviço Digital"), Body("Atendimento"),
            tags=["governo"], categories=["Notícias"])
        self.service.publish(post)
        self.assertEqual(slugs(self.service.search("servico")),
                         ["servico-digital"])
        self.assertEqual(slugs(self.service.posts_by_tag("governo")),
                         ["servico-digital"])
        page = self.service.published_posts(PageRequest(1, 10))
        self.assertEqual(page.total_items(), 1)
        data = self.service.export_data()
        other = EditorialService(InMemoryPostRepository(), clock=self.clock)
        self.assertEqual(len(other.import_data(data)), 1)
        self.assertEqual(slugs(other.published_posts()), ["servico-digital"])

    def test_domain_events_are_dispatched_once(self):
        post = self.service.create(Title("News"), Body("one"))
        published = self.service.publish(post)
        self.service.publish(published)
        draft = self.service.unpublish(published)
        self.service.unpublish(draft)
        names = [event.name() for event in self.events]
        self.assertEqual(names, ["PostCreated", "PostPublished",
                                 "PostUnpublished"])
        self.assertEqual(str(self.events[0].slug()), "news")
        imported = self.service.import_data(
            {"version": 1, "posts": [{"title": "Old", "body": "x"}]})
        self.assertEqual(len(imported), 1)
        self.assertEqual(self.events[-1].name(), "PostImported")

    def test_aggregate_protects_publication_invariants(self):
        post = self.service.create(Title("News"), Body("one"))
        self.clock.advance(days=1)
        published = self.service.publish(post)
        self.clock.advance(days=5)
        republished = self.service.publish(published)
        self.assertIn("published_at: 2026-12-28T10:00:00+00:00",
                      str(republished))
        draft = self.service.unpublish(republished)
        still_draft = self.service.unpublish(draft)
        self.assertIn("status: draft", str(still_draft))
        moment = Timestamp.from_iso("2026-12-27T10:00:00+00:00")
        aggregate = self.service.find_by_slug("news")
        transitioned = aggregate.publish(moment)
        self.assertEqual(
            [event.name() for event in transitioned.pending_events()],
            ["PostPublished"])
        self.assertEqual(aggregate.pending_events(), [])

    def test_invalid_editorial_state_cannot_be_constructed(self):
        with self.assertRaises(ValueError):
            self.service.import_data({"version": 1, "posts": [{
                "title": "x", "body": "y",
                "published_at": "2026-01-01T00:00:00+00:00"}]})
        with self.assertRaises(ValueError):
            self.service.import_data({"version": 1, "posts": [{
                "title": "x", "body": "y", "status": "published",
                "created_at": "2026-01-02T00:00:00+00:00",
                "published_at": "2026-01-01T00:00:00+00:00"}]})

    def test_slug_allocator_is_a_domain_service(self):
        allocator = SlugAllocator()
        taken = {Slug("news"), Slug("news-2")}
        allocated = allocator.allocate(Slug("news"), taken.__contains__)
        self.assertEqual(str(allocated), "news-3")
        free = allocator.allocate(Slug("fresh"), taken.__contains__)
        self.assertEqual(str(free), "fresh")

    def test_in_memory_unit_of_work_rolls_back(self):
        self.service.create(Title("Kept"), Body("one"))
        with self.assertRaises(RuntimeError), self.repository.unit_of_work():
            self.service.create(Title("Rolled back"), Body("two"))
            raise RuntimeError("boom")
        self.assertIsNone(self.service.find_by_slug("rolled-back"))
        self.assertIsNotNone(self.service.find_by_slug("kept"))

    def test_publishing_unknown_post_raises_post_not_found(self):
        other = EditorialService(InMemoryPostRepository(), clock=self.clock)
        post = self.service.create(Title("News"), Body("one"))
        with self.assertRaises(PostNotFound):
            other.publish(post)


if __name__ == "__main__":
    unittest.main()
