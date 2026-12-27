from abc import ABC, abstractmethod
from sqlite3 import IntegrityError, Row, connect

from cms_domain import (
    AffectedRows,
    Body,
    Categories,
    Page,
    Post,
    PostCollection,
    PostContent,
    PostDates,
    PostIdentifier,
    PostNotFound,
    PublicationStatus,
    Slug,
    SlugAlreadyTaken,
    SqlParameters,
    Tags,
    Taxonomy,
    Timestamp,
    Title,
)


class PostRepository(ABC):
    @abstractmethod
    def add(self, blueprint, slug, dates):
        raise NotImplementedError

    @abstractmethod
    def update_publication(self, post):
        raise NotImplementedError

    @abstractmethod
    def find_by_id(self, identifier):
        raise NotImplementedError

    @abstractmethod
    def find_by_slug(self, slug):
        raise NotImplementedError

    @abstractmethod
    def find_all(self, status=None):
        raise NotImplementedError

    @abstractmethod
    def find_published_page(self, request):
        raise NotImplementedError

    @abstractmethod
    def slug_exists(self, slug):
        raise NotImplementedError

    @abstractmethod
    def unit_of_work(self):
        raise NotImplementedError

    def close(self):
        return None


class DatabaseTransaction:
    def __init__(self, database):
        self._database = database

    def __enter__(self):
        database = self._database
        database.begin()
        return database

    def __exit__(self, error_type, error, traceback):
        database = self._database
        database.end(error_type is not None)
        return False


class Database:
    def __init__(self, database_path):
        connection = connect(database_path)
        connection.row_factory = Row
        connection.execute("PRAGMA foreign_keys = ON")
        self._connection = connection
        self._transaction_depth = 0
        self.create_schema()

    def create_schema(self):
        connection = self._connection
        connection.execute("""CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL,
            slug TEXT UNIQUE NOT NULL, body TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft','published')),
            created_at TEXT, published_at TEXT)""")
        self.migrate_posts_table()
        connection.execute("""CREATE TABLE IF NOT EXISTS tags (
            id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL)""")
        connection.execute("""CREATE TABLE IF NOT EXISTS post_tags (
            post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            PRIMARY KEY (post_id, tag_id))""")
        connection.execute("""CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL,
            normalized_name TEXT UNIQUE NOT NULL)""")
        connection.execute("""CREATE TABLE IF NOT EXISTS post_categories (
            post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            category_id INTEGER NOT NULL
                REFERENCES categories(id) ON DELETE CASCADE,
            PRIMARY KEY (post_id, category_id))""")
        connection.commit()

    def migrate_posts_table(self):
        connection = self._connection
        cursor = connection.execute("PRAGMA table_info(posts)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "created_at" not in columns:
            connection.execute("ALTER TABLE posts ADD COLUMN created_at TEXT")
        if "published_at" not in columns:
            connection.execute("ALTER TABLE posts ADD COLUMN published_at TEXT")

    def execute(self, statement, parameters=None):
        values = parameters.as_tuple() if parameters is not None else ()
        connection = self._connection
        return connection.execute(statement, values)

    def transaction(self):
        return DatabaseTransaction(self)

    def begin(self):
        self._transaction_depth += 1

    def end(self, failed):
        self._transaction_depth -= 1
        if self._transaction_depth > 0:
            return
        if failed:
            self.rollback()
        if not failed:
            self.commit()

    def commit(self):
        connection = self._connection
        connection.commit()

    def rollback(self):
        connection = self._connection
        connection.rollback()

    def close(self):
        connection = self._connection
        connection.close()


class PostReader:
    def __init__(self, database):
        self._database = database

    def slug_exists(self, slug):
        parameters = SqlParameters()
        slug.add_to(parameters)
        database = self._database
        cursor = database.execute("SELECT 1 FROM posts WHERE slug=?", parameters)
        return cursor.fetchone() is not None

    def find(self, identifier):
        parameters = SqlParameters()
        identifier.add_to(parameters)
        return self.find_one("SELECT * FROM posts WHERE id=?", parameters)

    def find_by_slug(self, slug):
        parameters = SqlParameters()
        slug.add_to(parameters)
        return self.find_one("SELECT * FROM posts WHERE slug=?", parameters)

    def find_one(self, statement, parameters):
        database = self._database
        cursor = database.execute(statement, parameters)
        row = cursor.fetchone()
        if row is None:
            return None
        posts = self.posts_from_rows([row])
        return posts.as_list()[0]

    def posts(self, status=None):
        statement = "SELECT * FROM posts"
        parameters = SqlParameters()
        if status is not None:
            statement += " WHERE status=?"
            status.add_to(parameters)
        statement += " ORDER BY COALESCE(published_at, created_at) DESC, id DESC"
        database = self._database
        cursor = database.execute(statement, parameters)
        return self.posts_from_rows(cursor.fetchall())

    def published_page(self, request):
        database = self._database
        count_cursor = database.execute(
            "SELECT COUNT(*) AS total FROM posts WHERE status='published'")
        total = count_cursor.fetchone()["total"]
        parameters = SqlParameters()
        request.add_limit_to(parameters)
        cursor = database.execute(
            "SELECT * FROM posts WHERE status='published' "
            "ORDER BY COALESCE(published_at, created_at) DESC, id DESC "
            "LIMIT ? OFFSET ?", parameters)
        items = self.posts_from_rows(cursor.fetchall())
        return Page(items, request, total)

    def posts_from_rows(self, rows):
        identifiers = [row["id"] for row in rows]
        tags_by_post = self.tags_by_post(identifiers)
        categories_by_post = self.categories_by_post(identifiers)
        collection = PostCollection()
        for row in rows:
            collection.add(self.post_from_row(
                row,
                tags_by_post.get(row["id"], Tags()),
                categories_by_post.get(row["id"], Categories())))
        return collection

    def post_from_row(self, row, tags, categories):
        created = row["created_at"]
        published = row["published_at"]
        dates = PostDates(
            Timestamp.from_iso(created) if created else None,
            Timestamp.from_iso(published) if published else None)
        content = PostContent(Title(row["title"]), Body(row["body"]))
        return Post.build(
            PostIdentifier(row["id"]), Slug(row["slug"]), content,
            PublicationStatus(row["status"]), dates,
            Taxonomy(tags, categories))

    def tags_by_post(self, identifiers):
        grouped = {}
        if not identifiers:
            return grouped
        placeholders = ", ".join("?" for _ in identifiers)
        parameters = SqlParameters()
        for identifier in identifiers:
            parameters.add(identifier)
        database = self._database
        cursor = database.execute(
            "SELECT post_tags.post_id AS post_id, tags.name AS name "
            "FROM post_tags JOIN tags ON tags.id = post_tags.tag_id "
            f"WHERE post_tags.post_id IN ({placeholders}) "
            "ORDER BY tags.name", parameters)
        for row in cursor.fetchall():
            grouped.setdefault(row["post_id"], []).append(row["name"])
        return {key: Tags(names) for key, names in grouped.items()}

    def categories_by_post(self, identifiers):
        grouped = {}
        if not identifiers:
            return grouped
        placeholders = ", ".join("?" for _ in identifiers)
        parameters = SqlParameters()
        for identifier in identifiers:
            parameters.add(identifier)
        database = self._database
        cursor = database.execute(
            "SELECT post_categories.post_id AS post_id, "
            "categories.name AS name FROM post_categories "
            "JOIN categories ON categories.id = post_categories.category_id "
            f"WHERE post_categories.post_id IN ({placeholders}) "
            "ORDER BY categories.name", parameters)
        for row in cursor.fetchall():
            grouped.setdefault(row["post_id"], []).append(row["name"])
        return {key: Categories(names) for key, names in grouped.items()}


class PostWriter:
    def __init__(self, database):
        self._database = database

    def transaction(self):
        database = self._database
        return database.transaction()

    def insert(self, blueprint, slug, dates):
        parameters = SqlParameters()
        slug.add_to(parameters)
        content = blueprint.content()
        content.add_to(parameters)
        status = blueprint.status()
        status.add_to(parameters)
        created = dates.created_at()
        parameters.add(created.iso() if created is not None else None)
        published = dates.published_at()
        parameters.add(published.iso() if published is not None else None)
        database = self._database
        cursor = database.execute(
            "INSERT INTO posts(slug, title, body, status, created_at, "
            "published_at) VALUES (?,?,?,?,?,?)", parameters)
        identifier = PostIdentifier(cursor.lastrowid)
        self.insert_taxonomy(identifier, blueprint.taxonomy())
        return identifier

    def insert_taxonomy(self, identifier, taxonomy):
        tags = taxonomy.tags()
        for tag in tags:
            tag_id = self.tag_identifier(tag)
            self.link("post_tags", "tag_id", identifier, tag_id)
        categories = taxonomy.categories()
        for category in categories:
            category_id = self.category_identifier(category)
            self.link("post_categories", "category_id", identifier, category_id)

    def tag_identifier(self, tag):
        parameters = SqlParameters()
        tag.add_to(parameters)
        database = self._database
        database.execute(
            "INSERT OR IGNORE INTO tags(name) VALUES (?)", parameters)
        cursor = database.execute(
            "SELECT id FROM tags WHERE name=?", parameters)
        return cursor.fetchone()["id"]

    def category_identifier(self, category):
        parameters = SqlParameters()
        category.add_to(parameters)
        category.add_key_to(parameters)
        database = self._database
        database.execute(
            "INSERT OR IGNORE INTO categories(name, normalized_name) "
            "VALUES (?,?)", parameters)
        lookup = SqlParameters()
        category.add_key_to(lookup)
        cursor = database.execute(
            "SELECT id FROM categories WHERE normalized_name=?", lookup)
        return cursor.fetchone()["id"]

    def link(self, table, column, identifier, related_id):
        parameters = SqlParameters()
        identifier.add_to(parameters)
        parameters.add(related_id)
        database = self._database
        database.execute(
            f"INSERT OR IGNORE INTO {table}(post_id, {column}) VALUES (?,?)",
            parameters)

    def update_status(self, identity, status, published_at):
        parameters = SqlParameters()
        status.add_to(parameters)
        parameters.add(published_at.iso() if published_at is not None else None)
        identity.add_identifier_to(parameters)
        database = self._database
        cursor = database.execute(
            "UPDATE posts SET status=?, published_at=? WHERE id=?", parameters)
        affected = AffectedRows(cursor.rowcount)
        affected.ensure_any()


class SqlitePostRepository(PostRepository):
    def __init__(self, database_path="cms.db"):
        database = Database(database_path)
        self._database = database
        self._reader = PostReader(database)
        self._writer = PostWriter(database)

    def add(self, blueprint, slug, dates):
        writer = self._writer
        try:
            with writer.transaction():
                identifier = writer.insert(blueprint, slug, dates)
        except IntegrityError:
            raise SlugAlreadyTaken(f"slug already taken: {slug}") from None
        return Post.build(
            identifier, slug, blueprint.content(), blueprint.status(),
            dates, blueprint.taxonomy())

    def update_publication(self, post):
        writer = self._writer
        dates = post.dates()
        with writer.transaction():
            writer.update_status(
                post.identity(), post.status(), dates.published_at())

    def find_by_id(self, identifier):
        reader = self._reader
        return reader.find(identifier)

    def find_by_slug(self, slug):
        reader = self._reader
        return reader.find_by_slug(slug)

    def find_all(self, status=None):
        reader = self._reader
        return reader.posts(status)

    def find_published_page(self, request):
        reader = self._reader
        return reader.published_page(request)

    def slug_exists(self, slug):
        reader = self._reader
        return reader.slug_exists(slug)

    def unit_of_work(self):
        writer = self._writer
        return writer.transaction()

    def close(self):
        database = self._database
        database.close()


class InMemoryUnitOfWork:
    def __init__(self, repository):
        self._repository = repository
        self._snapshot = None

    def __enter__(self):
        repository = self._repository
        self._snapshot = repository.snapshot()
        return repository

    def __exit__(self, error_type, error, traceback):
        if error_type is not None:
            repository = self._repository
            repository.restore(self._snapshot)
        return False


class InMemoryPostRepository(PostRepository):
    def __init__(self):
        self._posts = {}
        self._next_identifier = 1

    def snapshot(self):
        return (dict(self._posts), self._next_identifier)

    def restore(self, snapshot):
        self._posts, self._next_identifier = snapshot

    def add(self, blueprint, slug, dates):
        if self.slug_exists(slug):
            raise SlugAlreadyTaken(f"slug already taken: {slug}")
        identifier = PostIdentifier(self._next_identifier)
        self._next_identifier += 1
        post = Post.build(
            identifier, slug, blueprint.content(), blueprint.status(),
            dates, blueprint.taxonomy())
        self._posts[identifier.as_int()] = post
        return post

    def update_publication(self, post):
        identifier = post.identifier()
        if identifier.as_int() not in self._posts:
            raise PostNotFound("post not found")
        self._posts[identifier.as_int()] = post.drained()

    def find_by_id(self, identifier):
        return self._posts.get(identifier.as_int())

    def find_by_slug(self, slug):
        for post in self._posts.values():
            if post.slug() == slug:
                return post
        return None

    def find_all(self, status=None):
        posts = [post for post in self._posts.values()
                 if status is None or post.status() == status]
        posts.sort(key=self.ordering_key, reverse=True)
        return PostCollection(posts)

    def ordering_key(self, post):
        dates = post.dates()
        moment = dates.published_at() or dates.created_at()
        stamp = moment.iso() if moment is not None else ""
        return (stamp, post.identifier().as_int())

    def find_published_page(self, request):
        published = self.find_all(PublicationStatus.published())
        items = PostCollection(request.slice_of(published.as_list()))
        return Page(items, request, len(published))

    def slug_exists(self, slug):
        return self.find_by_slug(slug) is not None

    def unit_of_work(self):
        return InMemoryUnitOfWork(self)
