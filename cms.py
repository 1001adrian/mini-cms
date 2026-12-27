from argparse import ArgumentParser
from sys import argv, stderr

from cms_export import HtmlExportResult, HtmlExporter, JsonCodec
from cms_domain import (
    Body,
    Categories,
    Category,
    FixedClock,
    Page,
    PageRequest,
    Post,
    PostCollection,
    PostIdentifier,
    PublicationStatus,
    PostCreated,
    PostImported,
    PostNotFound,
    PostPublished,
    PostSearch,
    PostUnpublished,
    PublishedPosts,
    SearchQuery,
    SlugAllocator,
    SlugAlreadyTaken,
    Slug,
    SystemClock,
    Tag,
    Tags,
    Taxonomy,
    Timestamp,
    Title,
)
from cms_application import ContentStore, EditorialService
from cms_repository import (
    InMemoryPostRepository,
    PostRepository,
    SqlitePostRepository,
)

__all__ = [
    "Body", "Categories", "Category", "ContentStore", "EditorialService",
    "FixedClock", "HtmlExportResult", "HtmlExporter",
    "InMemoryPostRepository", "JsonCodec", "Page", "PageRequest", "Post",
    "PostCollection", "PostCreated", "PostIdentifier", "PostImported",
    "PostNotFound", "PostPublished", "PostRepository", "PostSearch",
    "PostUnpublished", "PublicationStatus", "PublishedPosts", "SearchQuery",
    "Slug", "SlugAllocator", "SlugAlreadyTaken", "SqlitePostRepository",
    "SystemClock", "Tag", "Tags", "Taxonomy", "Timestamp", "Title", "main",
]


def build_parser():
    parser = ArgumentParser(prog="cms.py", description="Mini CMS study project")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("demo", help="run an in-memory demonstration")

    create = subparsers.add_parser("create", help="create a draft post")
    add_database(create)
    create.add_argument("--title", required=True)
    create.add_argument("--body", required=True)
    create.add_argument("--tag", action="append", default=[])
    create.add_argument("--category", action="append", default=[])
    create.add_argument("--publish", action="store_true")

    listing = subparsers.add_parser("list", help="list posts, paginated")
    add_database(listing)
    listing.add_argument(
        "--status", choices=("draft", "published", "all"), default="published")
    add_pagination(listing)

    show = subparsers.add_parser("show", help="show one post by id or slug")
    add_database(show)
    show.add_argument("--id", type=int)
    show.add_argument("--slug")

    for name in ("publish", "unpublish"):
        command = subparsers.add_parser(name, help=f"{name} a post by id")
        add_database(command)
        command.add_argument("--id", type=int, required=True)

    search = subparsers.add_parser(
        "search", help="search title, body, tags and categories")
    add_database(search)
    search.add_argument("query")
    search.add_argument("--include-drafts", action="store_true")
    add_pagination(search)

    export_html = subparsers.add_parser(
        "export-html", help="export published posts as static HTML")
    add_database(export_html)
    export_html.add_argument("directory")

    export_json = subparsers.add_parser("export-json", help="export posts as JSON")
    add_database(export_json)
    export_json.add_argument("file")
    export_json.add_argument("--published-only", action="store_true")

    import_json = subparsers.add_parser("import-json", help="import posts from JSON")
    add_database(import_json)
    import_json.add_argument("file")
    return parser


def add_database(parser):
    parser.add_argument("--db", default="cms.db", help="SQLite database path")


def add_pagination(parser):
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--per-page", type=int, default=10)


def run_demo():
    store = ContentStore(":memory:")
    post = store.create(
        Title("Welcome to our service"), Body("Hello, citizens!"),
        tags=["announcement"], categories=["News"])
    published = store.publish(post)
    print(published)
    print()
    print(store.published_posts())
    store.close()
    return 0


def run_create(arguments):
    store = ContentStore(arguments.db)
    post = store.create(
        Title(arguments.title), Body(arguments.body),
        tags=arguments.tag, categories=arguments.category)
    if arguments.publish:
        post = store.publish(post)
    print(post)
    store.close()
    return 0


def run_list(arguments):
    store = ContentStore(arguments.db)
    request = PageRequest(arguments.page, arguments.per_page)
    page = store.list_posts(arguments.status, request)
    print(page)
    store.close()
    return 0


def run_show(arguments):
    if arguments.id is None and arguments.slug is None:
        raise ValueError("show requires --id or --slug")
    store = ContentStore(arguments.db)
    post = None
    if arguments.id is not None:
        post = store.find(PostIdentifier(arguments.id))
    if arguments.id is None:
        post = store.find_by_slug(arguments.slug)
    store.close()
    if post is None:
        raise ValueError("post not found")
    print(post)
    return 0


def run_status_change(arguments, publish):
    store = ContentStore(arguments.db)
    post = store.find(PostIdentifier(arguments.id))
    if post is None:
        store.close()
        raise ValueError("post not found")
    updated = store.publish(post) if publish else store.unpublish(post)
    print(updated)
    store.close()
    return 0


def run_search(arguments):
    store = ContentStore(arguments.db)
    request = PageRequest(arguments.page, arguments.per_page)
    page = store.search(
        arguments.query, include_drafts=arguments.include_drafts,
        page_request=request)
    print(page)
    store.close()
    return 0


def run_export_html(arguments):
    store = ContentStore(arguments.db)
    result = store.export_html(arguments.directory)
    print(result)
    store.close()
    return 0


def run_export_json(arguments):
    store = ContentStore(arguments.db)
    path = store.export_json(
        arguments.file, include_drafts=not arguments.published_only)
    print(f"exported JSON to {path}")
    store.close()
    return 0


def run_import_json(arguments):
    store = ContentStore(arguments.db)
    created = store.import_json(arguments.file)
    print(f"imported {len(created)} posts")
    store.close()
    return 0


def dispatch(arguments):
    handlers = {
        "demo": lambda: run_demo(),
        "create": lambda: run_create(arguments),
        "list": lambda: run_list(arguments),
        "show": lambda: run_show(arguments),
        "publish": lambda: run_status_change(arguments, True),
        "unpublish": lambda: run_status_change(arguments, False),
        "search": lambda: run_search(arguments),
        "export-html": lambda: run_export_html(arguments),
        "export-json": lambda: run_export_json(arguments),
        "import-json": lambda: run_import_json(arguments),
    }
    handler = handlers.get(arguments.command)
    if handler is None:
        return None
    return handler()


def main(arguments=None):
    parser = build_parser()
    parsed = parser.parse_args(argv[1:] if arguments is None else arguments)
    if parsed.command is None:
        parser.print_help()
        return 2
    try:
        return dispatch(parsed)
    except (ValueError, OSError) as error:
        print(f"error: {error}", file=stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
