# Mini CMS / Content Manager
> **About this project:** This is a teaching/study project created in December 2026
> as portfolio material. It is based on topics commonly taught in Brazilian
> programming courses and on subjects I teach (web programming, REST APIs,
> relational databases and C# for beginners). It is not production software,
> has no clients, and was not developed over months.

## What it demonstrates
- Content CRUD (create, publish/unpublish, list) over SQLite
- Slug generation and draft vs. published states
- Reflects, at teaching scale, the CMS configuration and content management
  work I did professionally with Plone in the Brazilian federal government
## How to run
```bash
python3 cms.py demo
python3 -m unittest -v
```
## Architecture decisions
- A `ContentStore` facade coordinates a `PostReader` and a `PostWriter`
  over a small `Database` wrapper; a web layer would sit on top of it.
- Draft/published is an explicit status column, not a separate table.

## Object Calisthenics refactor (December 2026)
In December 2026 this study project was refactored following Jeff Bay's
Object Calisthenics rules, as an exercise. Behavior was preserved (slug
generation with de-duplication, draft-by-default, publish/unpublish,
published-only listing in id order, and validation errors), while the
internal API changed to objects: `create(Title, Body)`, `publish(post)` /
`unpublish(post)`, `find(PostIdentifier)` and `published_posts()`.
Rules applied:
1. One level of indentation per method: no nested control structures;
   guard clauses and extracted methods instead.
2. No `else` anywhere.
3. Primitives and strings are wrapped: `Title`, `Body`, `Slug`,
   `PublicationStatus`, `PostIdentifier` and `AffectedRows` validate and
   carry their own behavior (for example, a `Title` produces its `Slug`).
4. First-class collections: `PublishedPosts`, `SqlParameters` and
   `Description` wrap the only lists in the code.
5. One dot per line: collaborators are aliased to a local name before
   being messaged, so calls never chain through attributes.
6. No abbreviations in names (`database_path`, `suffix_number`, `cursor`).
7. Small entities: every class is under 50 lines.
8. At most two instance variables per class; a `Post` is composed of a
   `PostIdentity` (identifier + slug) and a `PostEditorial`
   (content + status), and `PostContent` holds title + body.
9. No getters, setters or public properties: state is private and objects
   are told what to do (`describe_into`, `add_to`, `publish_in`) instead
   of being asked for their data.

Pragmatic exceptions, by common sense rather than purism:
- Python protocol conversions (`__str__`, `__len__`) and
  `SqlParameters.as_tuple()` exist at the boundary with `print`, tests
  and the `sqlite3` driver, which require plain values.
- Raw strings/integers appear only where they enter the system
  (value-object constructors, SQLite rows) and in SQL text.
- Standard-library names keep their spelling (`sqlite3`, `re`), imported
  by function to keep one dot per line.
- The `if __name__ == "__main__"` module guard is not a method.

The trade-off is visible: the exercise version is far more verbose than
the original single-class script. That verbosity is the point of the
study here, not a claim that this style suits every codebase.
