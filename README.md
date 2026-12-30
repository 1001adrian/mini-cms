<div align="center">

# 📰 Mini CMS

### Editorial publishing — drafts, slugs, taxonomy, search and static export.

[![CI](https://github.com/1001adrian/mini-cms/actions/workflows/ci.yml/badge.svg)](https://github.com/1001adrian/mini-cms/actions/workflows/ci.yml) ![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white) ![34 tests](https://img.shields.io/badge/tests-41%20passing-brightgreen) ![Zero dependencies](https://img.shields.io/badge/dependencies-none%20(stdlib%20only)-blue) ![DDD + Object Calisthenics](https://img.shields.io/badge/design-DDD%20%2B%20Object%20Calisthenics-purple)

</div>

A content manager is where small design decisions compound: how slugs are
derived, what publishing stamps, what a search may see, what an import must
reject. This mini CMS gets those decisions right — **draft/published
lifecycle, unique accent-folded slugs, tags and categories, accent-insensitive
search, pagination, strict JSON import/export and static HTML export** — over
SQLite with **zero dependencies**, a **DDD editorial-publishing core** shaped
by **Object Calisthenics**, **41 tests** and CI on every push. It reflects, at
teaching scale, the CMS configuration and content management work I did
professionally with Plone in the Brazilian federal government.

**✨ Highlights**

- 📝 **A real editorial lifecycle** — drafts stay invisible to search and
  export; publishing stamps `published_at`, unpublishing clears it
- 🔗 **Slugs that behave** — `Serviço Digital!` becomes `servico-digital`;
  collisions get suffixes, even on import and under database races
- 🏷️ **Taxonomy with normalization** — tags slugified and deduplicated,
  categories deduplicated case- and accent-insensitively
- 🔎 **Search in Portuguese** — `cidadao` finds `cidadão`, across title, body,
  tags and categories
- 📦 **Strict, atomic import** — a malformed JSON file inserts nothing;
  multi-step writes run in transactions
- 🌐 **Static HTML export** — index plus one page per published post, all
  user text escaped

## 🏗️ Architecture

```mermaid
flowchart TD
    CLI["Interface — cms.py<br/>argparse CLI · public API"] --> App["Application — cms_application.py<br/>EditorialService · clock · domain events"]
    App --> Domain["Domain — cms_domain.py<br/>Post aggregate · Slug · Taxonomy · value objects"]
    App --> Port["Port — PostRepository"]
    Port --> Infra["Infrastructure — cms_repository.py<br/>SQLite · in-memory · schema migration"]
    App --> Export["Infrastructure — cms_export.py<br/>JSON codec · static HTML exporter"]
```

## ⚡ Try it in 30 seconds

```bash
python3 cms.py demo
python3 cms.py create --db cms.db --title "Serviço Digital" --body "Atendimento ao cidadão" --tag governo --category "Notícias" --publish
python3 cms.py list --db cms.db --status published
python3 cms.py export-html --db cms.db site/
python3 -m unittest discover -v
```

> **📌 About this project — proudly, and honestly.** Built in **December
> 2026** as a teaching/study project and portfolio piece, drawing on subjects
> I teach (web programming, REST APIs, relational databases, C# for
> beginners) and on my professional CMS experience. It is not production
> software, has no clients, and was not developed over months. The point is
> the engineering on display: read the code and judge the design, the tests
> and the trade-offs for yourself.

---

## Features

- **Posts with draft/published states.** New posts start as drafts.
  Publishing stamps `published_at`; unpublishing clears it; republishing
  stamps it again. `created_at` is set at creation and never changes.
  Timestamps are timezone-aware ISO 8601 (stored in UTC) and come from an
  injectable clock (`SystemClock` by default, `FixedClock` in tests).
- **Unique slugs.** Derived from the title with accents folded
  (`Serviço Digital!` → `servico-digital`). Collisions get numeric suffixes
  (`news`, `news-2`, `news-3`), including collisions on JSON import and a
  retry if the database unique constraint fires anyway. The slug `index`
  is reserved for the exported site index, so a post titled "Index" gets
  `index-2` instead of having its page overwritten by `index.html`.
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
prints `error: ...` to stderr and exits with status 2 — never a traceback,
including for oversized ids, a corrupt or unwritable database file, or a
deeply nested import file. Titles, categories and bodies reject terminal
control characters (ANSI escapes, bidi controls; bodies keep paragraph
breaks and tabs), so stored text cannot inject escape sequences or fake
output lines when listed, and error messages are sanitized before printing.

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
| `cms.py` | Interface layer: public API re-exports and the `argparse` CLI |
| `cms_domain.py` | Domain layer: aggregate, entities, value objects, domain services and events. No I/O |
| `cms_application.py` | Application service (`EditorialService`, aliased as `ContentStore`): use cases, clock, event dispatch |
| `cms_repository.py` | Infrastructure: `PostRepository` interface, SQLite and in-memory implementations, schema/migration |
| `cms_export.py` | Infrastructure: JSON codec with validation (anti-corruption layer), static HTML exporter |
| `test_cms.py` | Unit and integration tests (including CLI end-to-end) |

Data model: `posts` (title, unique slug, body, status, `created_at`,
`published_at`) plus `tags`/`post_tags` and `categories`/`post_categories`
join tables with foreign keys. Multi-step writes (post + taxonomy, whole
JSON imports) run in a transaction, so a failure leaves no partial data.
A web layer would sit on top of `EditorialService`; there is none here.

## Domain-Driven Design

The December 2026 evolution also applies Domain-Driven Design, merged with
the Object Calisthenics exercise below. At this scale DDD is a study of
where boundaries go, not a claim that a project this size needs them.

### Bounded context

There is exactly one bounded context, **Editorial Publishing**: writing,
classifying, publishing and exporting posts. Users, comments, media,
scheduling and permissions are outside it and do not exist in the code.
The CLI and the JSON format are other contexts' views of the model; the
JSON codec acts as an anti-corruption layer, translating external data
into domain objects (`PostBlueprint`) and rejecting anything the domain
would not accept, before any of it reaches a repository.

### Ubiquitous language

| Term | Meaning in this context |
| --- | --- |
| Post | A piece of editorial content; the aggregate root |
| Draft | A post not yet visible to readers; never carries `published_at` |
| Published | A post visible to readers, stamped with `published_at` |
| Publish / Unpublish | The only state transitions; publishing an already published post is a no-op that keeps the original date |
| Slug | The post's stable, unique, URL-safe name, fixed at creation |
| Tag | A free-form label, normalized to slug form |
| Category | A named grouping that keeps its display name |
| Taxonomy | The tags and categories classifying a post |
| Blueprint | A validated description of a post to be created or imported |
| Domain event | A fact that happened: `PostCreated`, `PostImported`, `PostPublished`, `PostUnpublished` |

### Aggregate, entities and value objects

`Post` is the aggregate root and the only entity: it has identity
(`PostIdentifier`) and a lifecycle. Everything inside the aggregate —
`PostContent`, `EditorialState`, `PostDates`, `Taxonomy` — is reached
through the root, and state changes are told to the root
(`post.publish(moment)`, `post.unpublish(moment)`) rather than assembled
from outside. Transitions return a new aggregate carrying its domain
events; the application service persists it and dispatches the events to
registered handlers (`service.on_event(handler)`).

Invariants the aggregate and its value objects protect:

- Title and body are never empty; a slug always matches
  `[a-z0-9]+(-[a-z0-9]+)*` and never changes after creation.
- A draft never carries `published_at`; `published_at` is never before
  `created_at`; publishing stamps the date, unpublishing clears it.
- Tags and categories are deduplicated; two posts never share a slug
  (allocated by the `SlugAllocator` domain service, backstopped by the
  database unique constraint).
- One documented exception: posts published by the first version of this
  project, before date columns existed, are reconstituted with an unknown
  `published_at` instead of inventing a date for them.

`Title`, `Body`, `Slug`, `Tag`, `Category`, `PublicationStatus`,
`Timestamp`, `PageRequest` and `SearchQuery` are value objects: equal by
value, validated at construction, no identity of their own. Tags and
categories have rows in SQLite, but in the domain they are values, not
entities — renaming one is not a modeled operation.

### Repositories and services

- `PostRepository` is the domain-facing interface (`add`,
  `update_publication`, `find_by_id`, `find_by_slug`, `find_all`,
  `find_published_page`, `slug_exists`, `unit_of_work`). The domain never
  sees SQL. `SqlitePostRepository` is the production-shaped
  implementation; `InMemoryPostRepository` implements the same contract
  (including unit-of-work rollback) and lets the whole application
  service run in tests without a database:

  ```python
  from cms import EditorialService, InMemoryPostRepository

  service = EditorialService(InMemoryPostRepository())
  ```

- Domain services hold rules that belong to no single aggregate:
  `SlugAllocator` (unique slug allocation against a taken-check) and
  `PostSearch` (matching posts by query, tag or category).
- `EditorialService` is the application service: it coordinates use cases
  (create, publish, search, import, export), owns the injectable clock,
  wraps imports in the repository's unit of work, and dispatches domain
  events. `ContentStore` remains as a compatibility alias; passing a path
  builds a SQLite repository, passing a repository uses it as-is.

### Where DDD relaxes Object Calisthenics

- The aggregate root holds three instance variables (identity, details,
  pending events) and the application service and SQLite repository hold
  their collaborators; the two-variable rule yields to aggregate and
  layering needs.
- Repositories and exporters legitimately ask objects for plain values
  (`to_dict()`, `as_text()`, `pending_events()`); tell-don't-ask governs
  state changes, not boundary translation.
- The remaining rules (wrapped primitives, first-class collections, small
  classes, guard clauses, no abbreviations, no comments) are kept, with
  the boundary exceptions listed below.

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
- A few boundary objects (`Page`, `PostBlueprint`, the aggregate root, the
  application service) hold more than two instance variables, as detailed
  in the DDD section above.
- Raw strings/integers appear where they enter the system (constructors,
  SQLite rows, CLI arguments) and in SQL text.

## Evolution (December 2026, honestly)

1. Initial version: single-class script with create/publish/list over SQLite.
2. Object Calisthenics refactor: same behavior, object-based internal API.
3. This evolution, still in December 2026: tags and categories, search,
   creation/publication dates with an injectable clock, hardened unique
   slugs, static HTML export, validated JSON import/export, pagination, a
   real CLI and legacy-schema migration.
4. Domain-Driven Design applied on top, in the same December 2026 study
   period: one bounded context with a documented ubiquitous language, the
   `Post` aggregate protecting its invariants and emitting domain events,
   repositories separating domain from persistence (SQLite and in-memory),
   domain services for slug allocation and search, and an application
   service coordinating use cases. The test suite grew from 5 to 41 tests
   across these steps. All of it is study/portfolio work done in days,
   not a product with users.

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
