from datetime import UTC, datetime, timedelta
from re import fullmatch, sub
from unicodedata import category as unicode_category
from unicodedata import normalize

SQLITE_MAX_INTEGER = 9223372036854775807
RESERVED_SLUGS = ("index",)
UNSAFE_CHARACTER_CATEGORIES = ("Cc", "Zl", "Zp")
BIDI_CONTROL_CHARACTERS = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"


def normalized_text(text):
    decomposed = normalize("NFKD", text)
    ascii_bytes = decomposed.encode("ascii", "ignore")
    plain = ascii_bytes.decode()
    return plain.lower()


def slug_text(text):
    lowered = normalized_text(text)
    hyphenated = sub(r"[^a-z0-9]+", "-", lowered)
    return hyphenated.strip("-")


def is_terminal_control(character, allowed_characters=""):
    if character in allowed_characters:
        return False
    if character in BIDI_CONTROL_CHARACTERS:
        return True
    return unicode_category(character) in UNSAFE_CHARACTER_CATEGORIES


def contains_terminal_controls(text, allowed_characters=""):
    return any(
        is_terminal_control(character, allowed_characters)
        for character in text)


def safe_for_terminal(text, allowed_characters="\n\t"):
    characters = []
    for character in text:
        if is_terminal_control(character, allowed_characters):
            characters.append("\ufffd")
        else:
            characters.append(character)
    return "".join(characters)


class Title:
    def __init__(self, text):
        if not isinstance(text, str):
            raise ValueError("title must be a string")
        stripped = text.strip()
        if not stripped:
            raise ValueError("title is required")
        if contains_terminal_controls(stripped):
            raise ValueError("title must not contain control characters")
        self._text = stripped

    def slug(self):
        return Slug(slug_text(self._text) or "untitled")

    def matches(self, query):
        return query.matches_text(self._text)

    def add_to(self, parameters):
        parameters.add(self._text)

    def describe_into(self, description):
        description.add(f"title: {self._text}")

    def as_text(self):
        return self._text


class Body:
    def __init__(self, text):
        if not isinstance(text, str):
            raise ValueError("body must be a string")
        stripped = text.strip()
        if not stripped:
            raise ValueError("body is required")
        if contains_terminal_controls(stripped, "\n\t"):
            raise ValueError("body must not contain control characters")
        self._text = stripped

    def matches(self, query):
        return query.matches_text(self._text)

    def add_to(self, parameters):
        parameters.add(self._text)

    def describe_into(self, description):
        description.add(f"body: {self._text}")

    def as_text(self):
        return self._text


class Slug:
    def __init__(self, value):
        if not isinstance(value, str):
            raise ValueError("slug must be a string")
        if fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", value) is None:
            raise ValueError(f"invalid slug: {value!r}")
        self._value = value

    def with_suffix(self, suffix_number):
        return Slug(f"{self._value}-{suffix_number}")

    def add_to(self, parameters):
        parameters.add(self._value)

    def describe_into(self, description):
        description.add(f"slug: {self._value}")

    def __str__(self):
        return self._value

    def __eq__(self, other):
        if not isinstance(other, Slug):
            return NotImplemented
        return self._value == other._value

    def __hash__(self):
        return hash(self._value)


class Tag:
    def __init__(self, name):
        if not isinstance(name, str):
            raise ValueError("tag must be a string")
        normalized = slug_text(name.strip())
        if not normalized:
            raise ValueError("tag is required")
        self._name = normalized

    def matches(self, query):
        return query.matches_text(self._name)

    def add_to(self, parameters):
        parameters.add(self._name)

    def describe_into(self, description):
        description.add(self._name)

    def as_text(self):
        return self._name

    def __str__(self):
        return self._name

    def __eq__(self, other):
        if not isinstance(other, Tag):
            return NotImplemented
        return self._name == other._name

    def __hash__(self):
        return hash(self._name)


class Category:
    def __init__(self, name):
        if not isinstance(name, str):
            raise ValueError("category must be a string")
        stripped = name.strip()
        if not stripped:
            raise ValueError("category is required")
        if contains_terminal_controls(stripped):
            raise ValueError("category must not contain control characters")
        self._name = stripped

    def key(self):
        return slug_text(self._name) or self._name.casefold()

    def matches(self, query):
        return query.matches_text(self._name)

    def add_to(self, parameters):
        parameters.add(self._name)

    def add_key_to(self, parameters):
        parameters.add(self.key())

    def describe_into(self, description):
        description.add(self._name)

    def as_text(self):
        return self._name

    def __str__(self):
        return self._name

    def __eq__(self, other):
        if not isinstance(other, Category):
            return NotImplemented
        return self.key() == other.key()

    def __hash__(self):
        return hash(self.key())


class Tags:
    def __init__(self, tags=()):
        collected = []
        for item in tags:
            tag = item if isinstance(item, Tag) else Tag(item)
            if tag not in collected:
                collected.append(tag)
        self._tags = collected

    def matches(self, query):
        return any(tag.matches(query) for tag in self._tags)

    def as_list(self):
        return [tag.as_text() for tag in self._tags]

    def describe_into(self, description):
        names = ", ".join(self.as_list())
        description.add(f"tags: {names}")

    def __iter__(self):
        return iter(list(self._tags))

    def __len__(self):
        return len(self._tags)


class Categories:
    def __init__(self, categories=()):
        collected = []
        for item in categories:
            category = item if isinstance(item, Category) else Category(item)
            if category not in collected:
                collected.append(category)
        self._categories = collected

    def matches(self, query):
        return any(category.matches(query) for category in self._categories)

    def as_list(self):
        return [category.as_text() for category in self._categories]

    def describe_into(self, description):
        names = ", ".join(self.as_list())
        description.add(f"categories: {names}")

    def __iter__(self):
        return iter(list(self._categories))

    def __len__(self):
        return len(self._categories)


class Taxonomy:
    def __init__(self, tags=None, categories=None):
        self._tags = tags if tags is not None else Tags()
        self._categories = categories if categories is not None else Categories()

    def matches(self, query):
        tags = self._tags
        categories = self._categories
        return tags.matches(query) or categories.matches(query)

    def tags(self):
        return self._tags

    def categories(self):
        return self._categories

    def describe_into(self, description):
        categories = self._categories
        categories.describe_into(description)
        tags = self._tags
        tags.describe_into(description)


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

    def is_published(self):
        return self._value == "published"

    def add_to(self, parameters):
        parameters.add(self._value)

    def describe_into(self, description):
        description.add(f"status: {self._value}")

    def __str__(self):
        return self._value

    def __eq__(self, other):
        if not isinstance(other, PublicationStatus):
            return NotImplemented
        return self._value == other._value

    def __hash__(self):
        return hash(self._value)


class PostIdentifier:
    def __init__(self, value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("post id must be an integer")
        if value <= 0:
            raise ValueError("post id must be positive")
        if value > SQLITE_MAX_INTEGER:
            raise ValueError("post id is too large")
        self._value = value

    def add_to(self, parameters):
        parameters.add(self._value)

    def describe_into(self, description):
        description.add(f"id: {self._value}")

    def as_int(self):
        return self._value

    def __eq__(self, other):
        if not isinstance(other, PostIdentifier):
            return NotImplemented
        return self._value == other._value

    def __hash__(self):
        return hash(self._value)


class Timestamp:
    def __init__(self, moment):
        if not isinstance(moment, datetime):
            raise ValueError("timestamp must be a datetime")
        if moment.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        try:
            self._moment = moment.astimezone(UTC)
        except OverflowError:
            raise ValueError("timestamp is out of range") from None

    @classmethod
    def from_iso(cls, text):
        if not isinstance(text, str):
            raise ValueError("timestamp must be an ISO 8601 string")
        candidate = text.strip()
        if candidate.endswith(("Z", "z")):
            candidate = candidate[:-1] + "+00:00"
        try:
            moment = datetime.fromisoformat(candidate)
        except ValueError:
            raise ValueError(f"invalid timestamp: {text!r}") from None
        return cls(moment)

    def iso(self):
        return self._moment.isoformat()

    def add_to(self, parameters):
        parameters.add(self.iso())

    def describe_into(self, description, label):
        description.add(f"{label}: {self.iso()}")

    def is_before(self, other):
        return self._moment < other._moment

    def shifted(self, delta):
        try:
            shifted = self._moment + delta
        except OverflowError:
            raise ValueError("timestamp is out of range") from None
        return Timestamp(shifted)

    def __str__(self):
        return self.iso()

    def __eq__(self, other):
        if not isinstance(other, Timestamp):
            return NotImplemented
        return self._moment == other._moment

    def __hash__(self):
        return hash(self._moment)


class SystemClock:
    def now(self):
        return Timestamp(datetime.now(UTC))


class FixedClock:
    def __init__(self, moment):
        self._moment = moment if isinstance(moment, Timestamp) else Timestamp(moment)

    @classmethod
    def at_iso(cls, text):
        return cls(Timestamp.from_iso(text))

    def now(self):
        return self._moment

    def set(self, moment):
        self._moment = moment if isinstance(moment, Timestamp) else Timestamp(moment)

    def advance(self, **keywords):
        self._moment = self._moment.shifted(timedelta(**keywords))


class SearchQuery:
    def __init__(self, text):
        if not isinstance(text, str):
            raise ValueError("search query must be a string")
        normalized = normalized_text(text.strip())
        if not normalized:
            raise ValueError("search query is required")
        self._normalized = normalized

    def matches_text(self, text):
        return self._normalized in normalized_text(text)


class PageRequest:
    def __init__(self, page=1, per_page=10):
        for label, value in (("page", page), ("per_page", per_page)):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{label} must be an integer")
            if value <= 0:
                raise ValueError(f"{label} must be positive")
        if per_page > 100:
            raise ValueError("per_page must be at most 100")
        if (page - 1) * per_page > SQLITE_MAX_INTEGER:
            raise ValueError("page is too large")
        self._page = page
        self._per_page = per_page

    def offset(self):
        return (self._page - 1) * self._per_page

    def add_limit_to(self, parameters):
        parameters.add(self._per_page)
        parameters.add(self.offset())

    def page_number(self):
        return self._page

    def per_page(self):
        return self._per_page

    def slice_of(self, items):
        start = self.offset()
        return items[start:start + self._per_page]


class SqlParameters:
    def __init__(self):
        self._values = []

    def add(self, value):
        self._values.append(value)

    def as_tuple(self):
        return tuple(self._values)


class Description:
    def __init__(self):
        self._lines = []

    def add(self, line):
        self._lines.append(line)

    def __str__(self):
        return "\n".join(self._lines).strip()


class AffectedRows:
    def __init__(self, count):
        self._count = count

    def ensure_any(self):
        if self._count == 0:
            raise PostNotFound("post not found")


class PostIdentity:
    def __init__(self, identifier, slug):
        self._identifier = identifier
        self._slug = slug

    def add_identifier_to(self, parameters):
        identifier = self._identifier
        identifier.add_to(parameters)

    def identifier(self):
        return self._identifier

    def slug(self):
        return self._slug

    def describe_into(self, description):
        identifier = self._identifier
        identifier.describe_into(description)
        slug = self._slug
        slug.describe_into(description)


class PostContent:
    def __init__(self, title, body):
        self._title = title
        self._body = body

    def title(self):
        return self._title

    def body(self):
        return self._body

    def matches(self, query):
        title = self._title
        body = self._body
        return title.matches(query) or body.matches(query)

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


class PostDates:
    def __init__(self, created_at, published_at=None):
        both_present = created_at is not None and published_at is not None
        if both_present and published_at.is_before(created_at):
            raise ValueError("published_at cannot be before created_at")
        self._created_at = created_at
        self._published_at = published_at

    def created_at(self):
        return self._created_at

    def published_at(self):
        return self._published_at

    def with_published_at(self, published_at):
        return PostDates(self._created_at, published_at)

    def without_published_at(self):
        return PostDates(self._created_at, None)

    def describe_into(self, description):
        created = self._created_at
        if created is None:
            description.add("created_at: ")
        if created is not None:
            created.describe_into(description, "created_at")
        published = self._published_at
        if published is None:
            description.add("published_at: ")
        if published is not None:
            published.describe_into(description, "published_at")


class EditorialState:
    def __init__(self, status, dates):
        published_at = dates.published_at()
        if published_at is not None and not status.is_published():
            raise ValueError("draft posts cannot have published_at")
        self._status = status
        self._dates = dates

    def status(self):
        return self._status

    def dates(self):
        return self._dates

    def describe_into(self, description):
        status = self._status
        status.describe_into(description)
        dates = self._dates
        dates.describe_into(description)


class PostEditorial:
    def __init__(self, content, state):
        self._content = content
        self._state = state

    def content(self):
        return self._content

    def state(self):
        return self._state

    def with_state(self, state):
        return PostEditorial(self._content, state)

    def describe_into(self, description):
        content = self._content
        content.describe_into(description)
        state = self._state
        state.describe_into(description)


class PostDetails:
    def __init__(self, editorial, taxonomy):
        self._editorial = editorial
        self._taxonomy = taxonomy

    def editorial(self):
        return self._editorial

    def taxonomy(self):
        return self._taxonomy

    def with_editorial(self, editorial):
        return PostDetails(editorial, self._taxonomy)

    def describe_into(self, description):
        editorial = self._editorial
        editorial.describe_into(description)
        taxonomy = self._taxonomy
        taxonomy.describe_into(description)


class DomainEvent:
    def __init__(self, identifier, slug, occurred_at):
        self._identifier = identifier
        self._slug = slug
        self._occurred_at = occurred_at

    def name(self):
        return type(self).__name__

    def identifier(self):
        return self._identifier

    def slug(self):
        return self._slug

    def occurred_at(self):
        return self._occurred_at

    def __str__(self):
        return f"{self.name()}({self._slug} at {self._occurred_at})"


class PostCreated(DomainEvent):
    pass


class PostImported(DomainEvent):
    pass


class PostPublished(DomainEvent):
    pass


class PostUnpublished(DomainEvent):
    pass


class Post:
    def __init__(self, identity, details, events=()):
        self._identity = identity
        self._details = details
        self._events = tuple(events)

    @classmethod
    def build(cls, identifier, slug, content, status, dates, taxonomy):
        identity = PostIdentity(identifier, slug)
        state = EditorialState(status, dates)
        editorial = PostEditorial(content, state)
        details = PostDetails(editorial, taxonomy)
        return cls(identity, details)

    def identifier(self):
        identity = self._identity
        return identity.identifier()

    def pending_events(self):
        return list(self._events)

    def drained(self):
        return Post(self._identity, self._details)

    def record(self, event):
        return Post(self._identity, self._details, self._events + (event,))

    def publish(self, moment):
        if self.is_published():
            return self
        dates = self.dates().with_published_at(moment)
        published = self.with_state(PublicationStatus.published(), dates)
        event = PostPublished(self.identifier(), self.slug(), moment)
        return published.record(event)

    def unpublish(self, moment):
        if not self.is_published():
            return self
        dates = self.dates().without_published_at()
        draft = self.with_state(PublicationStatus.draft(), dates)
        event = PostUnpublished(self.identifier(), self.slug(), moment)
        return draft.record(event)

    def identity(self):
        return self._identity

    def slug(self):
        identity = self._identity
        return identity.slug()

    def title(self):
        details = self._details
        editorial = details.editorial()
        content = editorial.content()
        return content.title()

    def body(self):
        details = self._details
        editorial = details.editorial()
        content = editorial.content()
        return content.body()

    def taxonomy(self):
        details = self._details
        return details.taxonomy()

    def status(self):
        details = self._details
        editorial = details.editorial()
        state = editorial.state()
        return state.status()

    def dates(self):
        details = self._details
        editorial = details.editorial()
        state = editorial.state()
        return state.dates()

    def is_published(self):
        status = self.status()
        return status.is_published()

    def matches(self, query):
        details = self._details
        editorial = details.editorial()
        content = editorial.content()
        taxonomy = details.taxonomy()
        return content.matches(query) or taxonomy.matches(query)

    def with_state(self, status, dates):
        details = self._details
        editorial = details.editorial()
        updated = editorial.with_state(EditorialState(status, dates))
        return Post(self._identity, details.with_editorial(updated), self._events)

    def describe_into(self, description):
        identity = self._identity
        identity.describe_into(description)
        details = self._details
        details.describe_into(description)

    def to_dict(self):
        dates = self.dates()
        created = dates.created_at()
        published = dates.published_at()
        taxonomy = self.taxonomy()
        tags = taxonomy.tags()
        categories = taxonomy.categories()
        return {
            "slug": str(self.slug()),
            "title": self.title().as_text(),
            "body": self.body().as_text(),
            "status": str(self.status()),
            "categories": categories.as_list(),
            "tags": tags.as_list(),
            "created_at": created.iso() if created is not None else None,
            "published_at": published.iso() if published is not None else None,
        }

    def __str__(self):
        description = Description()
        self.describe_into(description)
        return str(description)


class PostCollection:
    def __init__(self, posts=()):
        self._posts = list(posts)

    def add(self, post):
        self._posts.append(post)

    def as_list(self):
        return list(self._posts)

    def to_dicts(self):
        return [post.to_dict() for post in self._posts]

    def __iter__(self):
        return iter(list(self._posts))

    def __len__(self):
        return len(self._posts)

    def __str__(self):
        description = Description()
        for post in self._posts:
            post.describe_into(description)
            description.add("")
        return str(description)


PublishedPosts = PostCollection


class Page:
    def __init__(self, items, request, total_items):
        self._items = items
        self._request = request
        self._total_items = total_items

    def items(self):
        return self._items

    def total_items(self):
        return self._total_items

    def page_number(self):
        request = self._request
        return request.page_number()

    def per_page(self):
        request = self._request
        return request.per_page()

    def total_pages(self):
        if self._total_items == 0:
            return 0
        per_page = self.per_page()
        return (self._total_items + per_page - 1) // per_page

    def has_next(self):
        return self.page_number() < self.total_pages()

    def has_previous(self):
        return self.page_number() > 1

    def __iter__(self):
        items = self._items
        return iter(items)

    def __len__(self):
        return len(self._items)

    def __str__(self):
        description = Description()
        items = self._items
        text = str(items)
        if text:
            description.add(text)
            description.add("")
        description.add(
            f"page {self.page_number()} of {self.total_pages()} "
            f"({self._total_items} posts)")
        return str(description)


class PostBlueprint:
    def __init__(self, content, taxonomy, status, dates, slug=None):
        self._content = content
        self._taxonomy = taxonomy
        self._status = status
        self._dates = dates
        self._slug = slug

    def content(self):
        return self._content

    def taxonomy(self):
        return self._taxonomy

    def status(self):
        return self._status

    def dates(self):
        return self._dates

    def slug(self):
        return self._slug

    def base_slug(self):
        if self._slug is not None:
            return self._slug
        title = self._content.title()
        return title.slug()

    def completed_dates(self, now):
        created = self._dates.created_at()
        if created is None:
            created = now
        published = self._dates.published_at()
        if self._status.is_published() and published is None:
            published = created
        if not self._status.is_published():
            published = None
        return PostDates(created, published)


class SlugAlreadyTaken(ValueError):
    pass


class PostNotFound(ValueError):
    pass


class SlugAllocator:
    def allocate(self, base_slug, is_taken):
        for attempt in range(100):
            candidate = base_slug if attempt == 0 else base_slug.with_suffix(attempt + 1)
            if str(candidate) in RESERVED_SLUGS:
                continue
            if not is_taken(candidate):
                return candidate
        raise ValueError("could not allocate a unique slug")


class PostSearch:
    def search(self, posts, query):
        return PostCollection(post for post in posts if post.matches(query))

    def by_tag(self, posts, tag):
        return PostCollection(
            post for post in posts if tag in list(post.taxonomy().tags()))

    def by_category(self, posts, category):
        return PostCollection(
            post for post in posts
            if category in list(post.taxonomy().categories()))

