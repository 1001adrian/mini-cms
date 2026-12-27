"""Mini CMS: content CRUD over SQLite."""
import re, sqlite3, sys, unicodedata

def slugify(title):
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "untitled"

class ContentStore:
    def __init__(self, db="cms.db"):
        self.conn = sqlite3.connect(db)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, slug TEXT UNIQUE NOT NULL,
            body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft','published')))""")
    def create(self, title, body):
        if not title.strip() or not body.strip():
            raise ValueError("title and body are required")
        slug, base, n = slugify(title), slugify(title), 2
        while self.conn.execute("SELECT 1 FROM posts WHERE slug=?", (slug,)).fetchone():
            slug = f"{base}-{n}"; n += 1
        cur = self.conn.execute(
            "INSERT INTO posts(title, slug, body) VALUES (?,?,?)", (title.strip(), slug, body.strip()))
        self.conn.commit()
        return self.get(cur.lastrowid)
    def get(self, post_id):
        row = self.conn.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        return dict(row) if row else None
    def set_status(self, post_id, status):
        if status not in ("draft", "published"):
            raise ValueError("invalid status")
        cur = self.conn.execute("UPDATE posts SET status=? WHERE id=?", (status, post_id))
        self.conn.commit()
        if cur.rowcount == 0:
            raise ValueError("post not found")
        return self.get(post_id)
    def list_published(self):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM posts WHERE status='published' ORDER BY id")]

if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "demo":
    store = ContentStore(":memory:")
    post = store.create("Welcome to our service", "Hello, citizens!")
    store.set_status(post["id"], "published")
    print(store.list_published())
