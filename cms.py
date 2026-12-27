from re import sub
from sqlite3 import Row, connect
from sys import argv
from unicodedata import normalize


class Title:
    def __init__(self, text):
        stripped = text.strip()
        if not stripped:
            raise ValueError("title is required")
        self._text = stripped

    def slug(self):
        text = self._text
        normalized = normalize("NFKD", text)
        ascii_bytes = normalized.encode("ascii", "ignore")
        plain = ascii_bytes.decode()
        lowered = plain.lower()
        hyphenated = sub(r"[^a-z0-9]+", "-", lowered)
        trimmed = hyphenated.strip("-")
        return Slug(trimmed or "untitled")

    def add_to(self, parameters):
        text = self._text
        parameters.add(text)

    def describe_into(self, description):
        text = self._text
        description.add(f"title: {text}")


class Body:
    def __init__(self, text):
        stripped = text.strip()
        if not stripped:
            raise ValueError("body is required")
        self._text = stripped

    def add_to(self, parameters):
        text = self._text
        parameters.add(text)

    def describe_into(self, description):
        text = self._text
        description.add(f"body: {text}")


class Slug:
    def __init__(self, value):
        self._value = value

    def with_suffix(self, suffix_number):
        value = self._value
        return Slug(f"{value}-{suffix_number}")

    def add_to(self, parameters):
        value = self._value
        parameters.add(value)

    def describe_into(self, description):
        value = self._value
        description.add(f"slug: {value}")

    def __str__(self):
        return self._value


class PublicationStatus:
    def __init__(self, value):
        if value not in ("draft", "published"):
            raise ValueError("invalid status")
        self._value = value

    @classmethod
    def draft(cls):
        return cls("draft")

    @classmethod
    def published(cls):
        return cls("published")

    def add_to(self, parameters):
        value = self._value
        parameters.add(value)

    def describe_into(self, description):
        value = self._value
        description.add(f"status: {value}")


class PostIdentifier:
    def __init__(self, value):
        self._value = value

    def add_to(self, parameters):
        value = self._value
        parameters.add(value)

    def describe_into(self, description):
        value = self._value
        description.add(f"id: {value}")


class SqlParameters:
    def __init__(self):
        self._values = []

    def add(self, value):
        values = self._values
        values.append(value)

    def as_tuple(self):
        values = self._values
        return tuple(values)


class Description:
    def __init__(self):
        self._lines = []

    def add(self, line):
        lines = self._lines
        lines.append(line)

    def __str__(self):
        lines = self._lines
        joined = "\n".join(lines)
        return joined.strip()


class AffectedRows:
    def __init__(self, count):
        self._count = count

    def ensure_any(self):
        if self._count == 0:
            raise ValueError("post not found")


class PostIdentity:
    def __init__(self, identifier, slug):
        self._identifier = identifier
        self._slug = slug

    def add_identifier_to(self, parameters):
        identifier = self._identifier
        identifier.add_to(parameters)

    def describe_into(self, description):
        identifier = self._identifier
        identifier.describe_into(description)
        slug = self._slug
        slug.describe_into(description)


class PostContent:
    def __init__(self, title, body):
        self._title = title
        self._body = body

    def add_to(self, parameters):
        title = self._title
        title.add_to(parameters)
        body = self._body
        body.add_to(parameters)

    def describe_into(self, description):
        title = self._title
        title.describe_into(description)
        body = self._body
        body.describe_into(description)


class PostEditorial:
    def __init__(self, content, status):
        self._content = content
        self._status = status

    def with_status(self, status):
        content = self._content
        return PostEditorial(content, status)

    def describe_into(self, description):
        content = self._content
        content.describe_into(description)
        status = self._status
        status.describe_into(description)


class Post:
    def __init__(self, identity, editorial):
        self._identity = identity
        self._editorial = editorial

    @classmethod
    def from_row(cls, row):
        identifier = PostIdentifier(row["id"])
        slug = Slug(row["slug"])
        identity = PostIdentity(identifier, slug)
        title = Title(row["title"])
        body = Body(row["body"])
        content = PostContent(title, body)
        status = PublicationStatus(row["status"])
        editorial = PostEditorial(content, status)
        return cls(identity, editorial)

    def publish_in(self, writer):
        status = PublicationStatus.published()
        return self.change_status_in(writer, status)

    def unpublish_in(self, writer):
        status = PublicationStatus.draft()
        return self.change_status_in(writer, status)

    def change_status_in(self, writer, status):
        identity = self._identity
        writer.update_status(identity, status)
        editorial = self._editorial
        updated_editorial = editorial.with_status(status)
        return Post(identity, updated_editorial)

    def describe_into(self, description):
        identity = self._identity
        identity.describe_into(description)
        editorial = self._editorial
        editorial.describe_into(description)

    def __str__(self):
        description = Description()
        self.describe_into(description)
        return str(description)


class PublishedPosts:
    def __init__(self):
        self._posts = []

    def add(self, post):
        posts = self._posts
        posts.append(post)

    def __len__(self):
        posts = self._posts
        return len(posts)

    def __str__(self):
        description = Description()
        posts = self._posts
        for post in posts:
            post.describe_into(description)
            description.add("")
        return str(description)


class Database:
    def __init__(self, database_path):
        connection = connect(database_path)
        connection.row_factory = Row
        self._connection = connection
        self.create_table()

    def create_table(self):
        connection = self._connection
        connection.execute("""CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, slug TEXT UNIQUE NOT NULL,
            body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft','published')))""")
        connection.commit()

    def execute(self, statement, parameters):
        values = parameters.as_tuple()
        connection = self._connection
        cursor = connection.execute(statement, values)
        connection.commit()
        return cursor


class PostReader:
    def __init__(self, database):
        self._database = database

    def slug_exists(self, slug):
        parameters = SqlParameters()
        slug.add_to(parameters)
        database = self._database
        cursor = database.execute("SELECT 1 FROM posts WHERE slug=?", parameters)
        row = cursor.fetchone()
        return row is not None

    def find(self, identifier):
        parameters = SqlParameters()
        identifier.add_to(parameters)
        database = self._database
        cursor = database.execute("SELECT * FROM posts WHERE id=?", parameters)
        row = cursor.fetchone()
        if row is None:
            return None
        return Post.from_row(row)

    def published_posts(self):
        parameters = SqlParameters()
        database = self._database
        cursor = database.execute(
            "SELECT * FROM posts WHERE status='published' ORDER BY id", parameters)
        rows = cursor.fetchall()
        published = PublishedPosts()
        for row in rows:
            post = Post.from_row(row)
            published.add(post)
        return published


class PostWriter:
    def __init__(self, database):
        self._database = database

    def insert(self, content, slug):
        parameters = SqlParameters()
        slug.add_to(parameters)
        content.add_to(parameters)
        database = self._database
        cursor = database.execute(
            "INSERT INTO posts(slug, title, body) VALUES (?,?,?)", parameters)
        return PostIdentifier(cursor.lastrowid)

    def update_status(self, identity, status):
        parameters = SqlParameters()
        status.add_to(parameters)
        identity.add_identifier_to(parameters)
        database = self._database
        cursor = database.execute(
            "UPDATE posts SET status=? WHERE id=?", parameters)
        affected = AffectedRows(cursor.rowcount)
        affected.ensure_any()


class ContentStore:
    def __init__(self, database_path="cms.db"):
        database = Database(database_path)
        self._reader = PostReader(database)
        self._writer = PostWriter(database)

    def create(self, title, body):
        writer = self._writer
        slug = self.unique_slug(title)
        content = PostContent(title, body)
        identifier = writer.insert(content, slug)
        identity = PostIdentity(identifier, slug)
        status = PublicationStatus.draft()
        editorial = PostEditorial(content, status)
        return Post(identity, editorial)

    def unique_slug(self, title):
        base_slug = title.slug()
        candidate = base_slug
        suffix_number = 2
        while self.slug_taken(candidate):
            candidate = base_slug.with_suffix(suffix_number)
            suffix_number += 1
        return candidate

    def slug_taken(self, slug):
        reader = self._reader
        return reader.slug_exists(slug)

    def find(self, identifier):
        reader = self._reader
        return reader.find(identifier)

    def publish(self, post):
        writer = self._writer
        return post.publish_in(writer)

    def unpublish(self, post):
        writer = self._writer
        return post.unpublish_in(writer)

    def published_posts(self):
        reader = self._reader
        return reader.published_posts()


def main():
    if len(argv) <= 1:
        return
    if argv[1] != "demo":
        return
    store = ContentStore(":memory:")
    title = Title("Welcome to our service")
    body = Body("Hello, citizens!")
    post = store.create(title, body)
    store.publish(post)
    published = store.published_posts()
    print(published)


if __name__ == "__main__":
    main()
