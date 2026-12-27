import unittest
from cms import ContentStore, slugify

class TestCms(unittest.TestCase):
    def setUp(self):
        self.store = ContentStore(":memory:")
    def test_slugify_accents(self):
        self.assertEqual(slugify("Serviço Digital!"), "servico-digital")
    def test_duplicate_titles_get_unique_slugs(self):
        a = self.store.create("News", "one")
        b = self.store.create("News", "two")
        self.assertEqual((a["slug"], b["slug"]), ("news", "news-2"))
    def test_only_published_are_listed(self):
        post = self.store.create("Draft post", "body")
        self.assertEqual(self.store.list_published(), [])
        self.store.set_status(post["id"], "published")
        self.assertEqual(len(self.store.list_published()), 1)
    def test_validation(self):
        with self.assertRaises(ValueError):
            self.store.create("", "body")
        with self.assertRaises(ValueError):
            self.store.set_status(99, "published")

if __name__ == "__main__":
    unittest.main()
