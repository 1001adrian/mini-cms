from cms_domain import (
    Categories,
    Category,
    Page,
    PostBlueprint,
    PostCollection,
    PostContent,
    PostCreated,
    PostDates,
    PostImported,
    PostSearch,
    PublicationStatus,
    SearchQuery,
    Slug,
    SlugAllocator,
    SlugAlreadyTaken,
    SystemClock,
    Tag,
    Tags,
    Taxonomy,
)
from cms_export import HtmlExporter, JsonCodec
from cms_repository import PostRepository, SqlitePostRepository


class EditorialService:
    def __init__(self, repository="cms.db", clock=None, event_handlers=()):
        if isinstance(repository, PostRepository):
            self._repository = repository
        if not isinstance(repository, PostRepository):
            self._repository = SqlitePostRepository(repository)
        self._clock = clock if clock is not None else SystemClock()
        self._event_handlers = list(event_handlers)
        self._slug_allocator = SlugAllocator()
        self._post_search = PostSearch()

    def on_event(self, handler):
        self._event_handlers.append(handler)

    def dispatch_events(self, post):
        for event in post.pending_events():
            for handler in self._event_handlers:
                handler(event)
        return post.drained()

    def create(self, title, body, tags=(), categories=(), category=None):
        all_categories = list(categories)
        if category is not None:
            all_categories.append(category)
        taxonomy = Taxonomy(Tags(tags), Categories(all_categories))
        content = PostContent(title, body)
        dates = PostDates(self._clock.now(), None)
        blueprint = PostBlueprint(
            content, taxonomy, PublicationStatus.draft(), dates)
        created = self.insert_blueprint(blueprint, PostCreated)
        return self.dispatch_events(created)

    def insert_blueprint(self, blueprint, event_type=PostImported):
        dates = blueprint.completed_dates(self._clock.now())
        base_slug = blueprint.base_slug()
        repository = self._repository
        allocator = self._slug_allocator
        for _attempt in range(100):
            slug = allocator.allocate(base_slug, repository.slug_exists)
            try:
                post = repository.add(blueprint, slug, dates)
            except SlugAlreadyTaken:
                continue
            event = event_type(post.identifier(), post.slug(), self._clock.now())
            return post.record(event)
        raise ValueError("could not allocate a unique slug")

    def find(self, identifier):
        repository = self._repository
        return repository.find_by_id(identifier)

    def find_by_slug(self, slug):
        repository = self._repository
        candidate = slug if isinstance(slug, Slug) else Slug(slug)
        return repository.find_by_slug(candidate)

    def publish(self, post):
        updated = post.publish(self._clock.now())
        return self.save_publication(updated)

    def unpublish(self, post):
        updated = post.unpublish(self._clock.now())
        return self.save_publication(updated)

    def save_publication(self, post):
        repository = self._repository
        repository.update_publication(post)
        return self.dispatch_events(post)

    def published_posts(self, page_request=None):
        repository = self._repository
        if page_request is not None:
            return repository.find_published_page(page_request)
        return repository.find_all(PublicationStatus.published())

    def list_posts(self, status=None, page_request=None):
        repository = self._repository
        candidate = status
        if isinstance(status, str):
            candidate = None if status == "all" else PublicationStatus(status)
        posts = repository.find_all(candidate)
        return self.paginate(posts, page_request)

    def search(self, query, include_drafts=False, page_request=None):
        search_query = query if isinstance(query, SearchQuery) else SearchQuery(query)
        candidates = self.candidates(include_drafts)
        post_search = self._post_search
        matched = post_search.search(candidates, search_query)
        return self.paginate(matched, page_request)

    def posts_by_tag(self, tag, include_drafts=False):
        wanted = tag if isinstance(tag, Tag) else Tag(tag)
        post_search = self._post_search
        return post_search.by_tag(self.candidates(include_drafts), wanted)

    def posts_by_category(self, category, include_drafts=False):
        wanted = category if isinstance(category, Category) else Category(category)
        post_search = self._post_search
        return post_search.by_category(self.candidates(include_drafts), wanted)

    def candidates(self, include_drafts):
        repository = self._repository
        status = None if include_drafts else PublicationStatus.published()
        return repository.find_all(status)

    def paginate(self, posts, page_request):
        if page_request is None:
            return posts
        items = PostCollection(page_request.slice_of(posts.as_list()))
        return Page(items, page_request, len(posts))

    def export_data(self, include_drafts=True):
        posts = self.candidates(include_drafts)
        codec = JsonCodec()
        return codec.encode(posts, self._clock.now())

    def export_json(self, path, include_drafts=True):
        codec = JsonCodec()
        return codec.write(path, self.export_data(include_drafts))

    def import_data(self, data):
        codec = JsonCodec()
        blueprints = codec.decode(data)
        created = PostCollection()
        repository = self._repository
        with repository.unit_of_work():
            for blueprint in blueprints:
                created.add(self.insert_blueprint(blueprint, PostImported))
        drained = PostCollection()
        for post in created:
            drained.add(self.dispatch_events(post))
        return drained

    def import_json(self, path):
        codec = JsonCodec()
        return self.import_data(codec.read(path))

    def export_html(self, directory):
        exporter = HtmlExporter(directory)
        return exporter.export(self.published_posts())

    def close(self):
        repository = self._repository
        repository.close()


ContentStore = EditorialService
