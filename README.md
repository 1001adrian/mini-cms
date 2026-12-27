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
- A `ContentStore` class wraps all SQL; a web layer would sit on top of it.
- Draft/published is an explicit status column, not a separate table.
