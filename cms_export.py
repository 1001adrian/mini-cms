from html import escape
from json import dump, load
from pathlib import Path

from cms_domain import (
    Body,
    Categories,
    PostBlueprint,
    PostContent,
    PostDates,
    PublicationStatus,
    Slug,
    Tags,
    Taxonomy,
    Timestamp,
    Title,
)


class JsonCodec:
    def encode(self, posts, exported_at):
        return {
            "version": 1,
            "exported_at": exported_at.iso(),
            "posts": posts.to_dicts(),
        }

    def write(self, path, data):
        target = Path(path)
        parent = target.parent
        parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as stream:
            dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        return target

    def read(self, path):
        target = Path(path)
        try:
            with target.open(encoding="utf-8") as stream:
                return load(stream)
        except FileNotFoundError:
            raise ValueError(f"file not found: {path}") from None
        except RecursionError:
            raise ValueError(
                f"invalid JSON in {path}: nesting too deep") from None
        except ValueError as error:
            raise ValueError(f"invalid JSON in {path}: {error}") from None

    def decode(self, data):
        if not isinstance(data, dict):
            raise ValueError("import data must be a JSON object")
        unknown = set(data) - {"version", "exported_at", "posts"}
        if unknown:
            names = ", ".join(sorted(unknown))
            raise ValueError(f"unknown top-level fields: {names}")
        version = data.get("version")
        if isinstance(version, bool) or version != 1:
            raise ValueError("unsupported import version, expected 1")
        exported_at = data.get("exported_at")
        if exported_at is not None:
            Timestamp.from_iso(exported_at)
        posts = data.get("posts")
        if not isinstance(posts, list):
            raise ValueError("posts must be a list")
        return [self.decode_post(item, index) for index, item in enumerate(posts)]

    def decode_post(self, item, index):
        label = f"posts[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{label} must be an object")
        allowed = {"slug", "title", "body", "status", "categories",
                   "tags", "created_at", "published_at"}
        unknown = set(item) - allowed
        if unknown:
            names = ", ".join(sorted(unknown))
            raise ValueError(f"{label} has unknown fields: {names}")
        for required in ("title", "body"):
            if required not in item:
                raise ValueError(f"{label} is missing {required}")
        try:
            return self.build_blueprint(item)
        except ValueError as error:
            raise ValueError(f"{label}: {error}") from None

    def build_blueprint(self, item):
        title = Title(item["title"])
        body = Body(item["body"])
        content = PostContent(title, body)
        tags = Tags(self.string_list(item, "tags"))
        categories = Categories(self.string_list(item, "categories"))
        taxonomy = Taxonomy(tags, categories)
        status = PublicationStatus(item.get("status", "draft"))
        created = self.optional_timestamp(item, "created_at")
        published = self.optional_timestamp(item, "published_at")
        self.check_dates(status, created, published)
        slug = self.optional_slug(item)
        dates = PostDates(created, published)
        return PostBlueprint(content, taxonomy, status, dates, slug)

    def string_list(self, item, field):
        value = item.get(field, [])
        if not isinstance(value, list):
            raise ValueError(f"{field} must be a list of strings")
        for entry in value:
            if not isinstance(entry, str):
                raise ValueError(f"{field} must be a list of strings")
        return value

    def optional_timestamp(self, item, field):
        value = item.get(field)
        if value is None:
            return None
        return Timestamp.from_iso(value)

    def optional_slug(self, item):
        value = item.get("slug")
        if value is None:
            return None
        return Slug(value)

    def check_dates(self, status, created, published):
        if published is not None and not status.is_published():
            raise ValueError("draft posts cannot have published_at")
        if created is not None and published is not None and published.is_before(created):
            raise ValueError("published_at cannot be before created_at")


class HtmlExportResult:
    def __init__(self, directory, filenames):
        self._directory = directory
        self._filenames = filenames

    def directory(self):
        return self._directory

    def filenames(self):
        return list(self._filenames)

    def index_path(self):
        directory = self._directory
        return directory / "index.html"

    def page_count(self):
        return len(self._filenames)

    def __str__(self):
        return f"exported {self.page_count()} pages to {self._directory}"


class HtmlExporter:
    def __init__(self, directory):
        self._directory = Path(directory)

    def export(self, posts):
        published = [post for post in posts if post.is_published()]
        if any(str(post.slug()) == "index" for post in published):
            raise ValueError(
                "a published post uses the reserved slug 'index'; "
                "unpublish it before exporting")
        directory = self._directory
        directory.mkdir(parents=True, exist_ok=True)
        filenames = []
        for post in published:
            filename = f"{post.slug()}.html"
            page = directory / filename
            page.write_text(self.render_post(post), encoding="utf-8")
            filenames.append(filename)
        index = directory / "index.html"
        index.write_text(self.render_index(published), encoding="utf-8")
        return HtmlExportResult(directory, filenames)

    def render_index(self, posts):
        lines = [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            "<title>Mini CMS</title>",
            "</head>",
            "<body>",
            "<h1>Mini CMS</h1>",
            "<ul>",
        ]
        for post in posts:
            lines.append(self.render_index_item(post))
        lines.extend(["</ul>", "</body>", "</html>", ""])
        return "\n".join(lines)

    def render_index_item(self, post):
        slug = escape(str(post.slug()), quote=True)
        title = escape(post.title().as_text())
        date = self.render_date(post)
        suffix = f" ({date})" if date else ""
        return f'<li><a href="{slug}.html">{title}</a>{suffix}</li>'

    def render_post(self, post):
        title = escape(post.title().as_text())
        lines = [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            f"<title>{title}</title>",
            "</head>",
            "<body>",
            '<p><a href="index.html">Back to index</a></p>',
            f"<h1>{title}</h1>",
        ]
        meta = self.render_meta(post)
        if meta:
            lines.append(f"<p>{meta}</p>")
        lines.extend(self.render_body(post))
        lines.extend(["</body>", "</html>", ""])
        return "\n".join(lines)

    def render_meta(self, post):
        taxonomy = post.taxonomy()
        categories = taxonomy.categories()
        tags = taxonomy.tags()
        parts = []
        date = self.render_date(post)
        if date:
            parts.append(f"Published: {date}")
        category_names = categories.as_list()
        if category_names:
            joined = ", ".join(escape(name) for name in category_names)
            parts.append(f"Categories: {joined}")
        tag_names = tags.as_list()
        if tag_names:
            joined = ", ".join(escape(name) for name in tag_names)
            parts.append(f"Tags: {joined}")
        return " | ".join(parts)

    def render_date(self, post):
        dates = post.dates()
        published = dates.published_at()
        if published is None:
            return ""
        return escape(published.iso())

    def render_body(self, post):
        text = post.body().as_text()
        paragraphs = []
        for block in text.split("\n\n"):
            stripped = block.strip()
            if stripped:
                paragraphs.append(self.render_paragraph(stripped))
        return paragraphs

    def render_paragraph(self, block):
        escaped = escape(block)
        with_breaks = escaped.replace("\n", "<br>\n")
        return f"<p>{with_breaks}</p>"
