# Mini CMS / Content Manager

> **About this project:** This is a teaching/study project created and evolved
> in December 2026 as portfolio material. It is based on topics commonly
> taught in Brazilian programming courses and on subjects I teach (web
> programming, REST APIs, relational databases and C# for beginners). It is
> not production software, has no clients, and was not developed over months.

A small content manager over SQLite, written with the Python standard
library only (no third-party dependencies). It reflects, at teaching scale,
the CMS configuration and content management work I did professionally with
Plone in the Brazilian federal government.

## Features

- **Posts with draft/published states.** New posts start as drafts.
  Publishing stamps `published_at`; unpublishing clears it; republishing
  stamps it again. `created_at` is set at creation and never changes.
  Timestamps are timezone-aware ISO 8601 (stored in UTC) and come from an
  injectable clock (`SystemClock` by default, `FixedClock` in tests).
- **Unique slugs.** Derived from the title with accents folded
  (`Serviço Digital!` → `servico-digital`). Collisions get numeric suffixes
  (`news`, `news-2`, `news-3`), including collisions on JSON import and a
  retry if the database unique constraint fires anyway.
- **Tags and categories.** Many-to-many, persisted in join tables. Tags are
  normalized to slug form and deduplicated (`Python 3` → `python-3`);
  categories keep their display name but deduplicate case/accent-insensitively
  (`Notícias` = `noticias`). Posts can be filtered by tag or category.
- **Search.** Case- and accent-insensitive substring search over title, body,
  tags and categories. Drafts are excluded unless explicitly requested.
- **Pagination.** `PageRequest(page, per_page)` (per page capped at 100)
  returns a `Page` with items, total count, total pages and
  next/previous indicators. Published listing is ordered most recently
  published first.
- **Static HTML export.** Writes an `index.html` plus one `<slug>.html` page
  per published post. All user text is HTML-escaped; body paragraphs are
  split on blank lines. Drafts never appear.
- **JSON import/export.** Versioned format (see below) with strict
  validation: unknown fields, wrong types, invalid slugs/statuses,
  naive or out-of-order timestamps and drafts carrying `published_at` are
  all rejected, and a rejected import inserts nothing. Export can include
  drafts (backup) or published posts only.
- **Legacy databases.** Opening a database created by the first version
  (without the date columns) migrates it in place.
- **CLI.** Create, list, show, publish/unpublish, search, and HTML/JSON
  export/import from the command line.

## How to run

Requires Python 3.10+ (developed on 3.12). No installation step.

```bash
python3 cms.py demo
python3 -m unittest -v
```

## CLI examples

```bash
python3 cms.py create --db cms.db \
    --title "Serviço Digital" --body "Atendimento ao cidadão" \
    --tag governo --tag atendimento --category "Notícias" --publish

python3 cms.py create --db cms.db --title "Rascunho" --body "Texto em revisão"

python3 cms.py list --db cms.db --status published --page 1 --per-page 10
python3 cms.py list --db cms.db --status all
python3 cms.py show --db cms.db --slug servico-digital
python3 cms.py search --db cms.db cidadao
python3 cms.py search --db cms.db governo --include-drafts
python3 cms.py publish --db cms.db --id 2
python3 cms.py unpublish --db cms.db --id 1

python3 cms.py export-html --db cms.db site/
python3 cms.py export-json --db cms.db posts.json
python3 cms.py export-json --db cms.db published.json --published-only
python3 cms.py import-json --db other.db posts.json
```

Invalid input (empty title, unknown post, malformed JSON, bad page numbers)
prints `error: ...` to stderr and exits with status 2.

## Python API example

```python
from cms import Body, ContentStore, FixedClock, PageRequest, Title

clock = FixedClock.at_iso("2026-12-27T10:00:00+00:00")
store = ContentStore("cms.db", clock=clock)

post = store.create(
    Title("Serviço Digital"), Body("Atendimento ao cidadão"),
    tags=["governo"], categories=["Notícias"])
store.publish(post)

page = store.published_posts(PageRequest(page=1, per_page=10))
print(page.total_items(), page.total_pages(), page.has_next())
print(store.search("cidadao"))
print(store.posts_by_tag("governo"))
store.export_html("site/")
store.export_json("posts.json")
store.close()
```

## JSON format

```json
{
  "version": 1,
  "exported_at": "2026-12-27T10:00:00+00:00",
  "posts": [
    {
      "slug": "servico-digital",
      "title": "Serviço Digital",
      "body": "Atendimento ao cidadão",
      "status": "published",
      "categories": ["Notícias"],
      "tags": ["governo"],
      "created_at": "2026-12-27T10:00:00+00:00",
      "published_at": "2026-12-27T13:00:00+00:00"
    }
  ]
}
```

On import, `slug`, `status`, `categories`, `tags` and the dates are
optional: a missing slug is derived from the title, a missing status means
draft, a missing `created_at` means "now" (from the store's clock), and a
published post without `published_at` inherits its `created_at`. Post ids
are not preserved; imported posts receive new ids, and slug collisions are
resolved with suffixes instead of failing.

## Architecture

| File | Responsibility |
| --- | --- |
| `cms.py` | Public API re-exports and the `argparse` CLI |
| `cms_models.py` | Value objects (`Title`, `Slug`, `Tag`, `Category`, `Timestamp`, `PageRequest`, …), clocks, `Post` and first-class collections |
| `cms_store.py` | SQLite schema/migration, reader/writer, `ContentStore` facade (CRUD, search, pagination, import/export) |
| `cms_export.py` | JSON codec with validation, static HTML exporter |
| `test_cms.py` | Unit and integration tests (including CLI end-to-end) |

Data model: `posts` (title, unique slug, body, status, `created_at`,
`published_at`) plus `tags`/`post_tags` and `categories`/`post_categories`
join tables with foreign keys. Multi-step writes (post + taxonomy, whole
JSON imports) run in a transaction, so a failure leaves no partial data.
A web layer would sit on top of `ContentStore`; there is none here.

### Object Calisthenics, kept as a guide

The December 2026 refactor followed Jeff Bay's Object Calisthenics rules as
an exercise, and this evolution keeps the spirit: wrapped primitives that
validate themselves, first-class collections (`Tags`, `Categories`,
`PostCollection`), guard clauses instead of `else` blocks, small classes,
composition instead of wide objects (`Post` = identity + details), and no
comments in the code. Pragmatic exceptions grew at the boundaries, by common
sense rather than purism:

- Conditional expressions (`a if condition else b`) for small value choices.
- Plain-value accessors (`as_text()`, `to_dict()`, `Page.total_items()`, …)
  where JSON, HTML, the CLI and tests genuinely need data out of an object.
- A few boundary objects (`Page`, `PostBlueprint`, `ContentStore`) hold more
  than two instance variables.
- Raw strings/integers appear where they enter the system (constructors,
  SQLite rows, CLI arguments) and in SQL text.

## Evolution (December 2026, honestly)

1. Initial version: single-class script with create/publish/list over SQLite.
2. Object Calisthenics refactor: same behavior, object-based internal API.
3. This evolution, still in December 2026: tags and categories, search,
   creation/publication dates with an injectable clock, hardened unique
   slugs, static HTML export, validated JSON import/export, pagination, a
   real CLI, legacy-schema migration, and a test suite grown from 5 to 27
   tests. All of it is study/portfolio work done in days, not a product
   with users.

## Limitations

- No web server, authentication, authorization, or multi-user support.
- No edit or delete operation; correct a post by unpublishing and creating
  a new one, or by editing the JSON export and importing into a fresh DB.
- Search loads candidate posts and matches in Python (accent folding is not
  something SQLite `LIKE` does); fine at study scale, not for large corpora.
- HTML export writes plain, unstyled pages and does not delete stale files
  for posts that were unpublished after a previous export.
- Body text is plain text with paragraph breaks, not Markdown.
- SQLite file locking means one writer process at a time in practice.
