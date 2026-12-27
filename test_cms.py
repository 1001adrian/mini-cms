import unittest

from cms import Body, ContentStore, PostIdentifier, PublicationStatus, Title


class TestCms(unittest.TestCase):
    def setUp(self):
        self._store = ContentStore(":memory:")

    def test_slug_from_title_with_accents(self):
        title = Title("Serviço Digital!")
        slug = title.slug()
        self.assertEqual(str(slug), "servico-digital")

    def test_duplicate_titles_get_unique_slugs(self):
        store = self._store
        first = store.create(Title("News"), Body("one"))
        second = store.create(Title("News"), Body("two"))
        self.assertEqual(
            str(first),
            "id: 1\nslug: news\ntitle: News\nbody: one\nstatus: draft")
        self.assertEqual(
            str(second),
            "id: 2\nslug: news-2\ntitle: News\nbody: two\nstatus: draft")

    def test_only_published_are_listed(self):
        store = self._store
        post = store.create(Title("Draft post"), Body("body"))
        published = store.published_posts()
        self.assertEqual(len(published), 0)
        updated = store.publish(post)
        self.assertIn("status: published", str(updated))
        published = store.published_posts()
        self.assertEqual(len(published), 1)
        self.assertIn("title: Draft post", str(published))
        store.unpublish(post)
        published = store.published_posts()
        self.assertEqual(len(published), 0)

    def test_find_by_identifier(self):
        store = self._store
        store.create(Title("News"), Body("one"))
        found = store.find(PostIdentifier(1))
        self.assertIn("slug: news", str(found))
        missing = store.find(PostIdentifier(99))
        self.assertIsNone(missing)


class TestValidation(unittest.TestCase):
    def setUp(self):
        self._store = ContentStore(":memory:")

    def test_validation(self):
        store = self._store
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


if __name__ == "__main__":
    unittest.main()
