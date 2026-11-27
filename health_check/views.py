import base64
import contextlib
import datetime
import hashlib
import typing
from concurrent.futures import Executor
from importlib.resources import files

from django import http
from django.conf import settings
from django.db import transaction
from django.utils.cache import patch_cache_control, patch_vary_headers
from django.utils.crypto import constant_time_compare
from django.utils.csp import CSP
from django.utils.decorators import method_decorator
from django.utils.feedgenerator import Atom1Feed, Rss201rev2Feed
from django.utils.module_loading import import_string
from django.views.decorators.csp import csp_override
from django.views.generic import TemplateView

from py_health_check.report import MediaType, negotiate, run_checks  # noqa: F401 (MediaType re-exported)

from health_check.base import HealthCheck


class HealthCheckView(TemplateView):
    """Perform health checks and return results in various formats."""

    template_name = "health_check/index.html"
    feed_author = "Django Health Check"

    accept_formats: typing.Mapping[str, str] = {
        "text/plain": "text",
        "text/html": "html",
        "application/xhtml+xml": "html",
        "text/*": "html",
        "*/*": "html",
        "application/json": "json",
        "application/*": "json",
        "application/atom+xml": "atom",
        "application/rss+xml": "rss",
        "application/openmetrics-text": "openmetrics",
    }
    """Media types from the Accept header mapped to the response format."""

    max_age: datetime.timedelta = datetime.timedelta(0)
    """Longest time a shared cache may reuse a response.

    Sent as `max-age`. Zero disables caching.
    """

    auth_token: str | None = None
    """Secret bearer token that authenticates a request and skips the cache."""

    allow_anonymous: bool = False
    """Admit requests without an Authorization header when a token is configured.

    A request with a wrong token still receives HTTP 403.
    """

    checks: typing.Iterable[
        type[HealthCheck] | str | tuple[type[HealthCheck] | str, dict[str, typing.Any]]
    ] = (
        "health_check.checks.Cache",
        "health_check.checks.Database",
        "health_check.checks.DNS",
        "health_check.checks.Mail",
        "health_check.checks.Storage",
    )
    stylesheet = (
        files("health_check").joinpath("status.css").read_text(encoding="utf-8")
    )
    stylesheet_hash = base64.b64encode(
        hashlib.sha256(stylesheet.encode()).digest()
    ).decode()
    csp_config = {
        "default-src": [CSP.NONE],
        "style-src": [f"'sha256-{stylesheet_hash}'"],
    }

    @method_decorator(transaction.non_atomic_requests)
    async def dispatch(self, request, *args, **kwargs):
        if self.is_authorized(request):
            response = await super().dispatch(request, *args, **kwargs)
            patch_vary_headers(response, ["Accept"])
            if self.get_auth_token():
                patch_vary_headers(response, ["Authorization"])
            response = self.patch_cache_headers(request, response)
        else:
            response = http.HttpResponseForbidden(
                "Authentication failed", content_type="text/plain; charset=utf-8"
            )
            patch_vary_headers(response, ["Authorization"])
        return response

    def patch_cache_headers(
        self, request: http.HttpRequest, response: http.HttpResponseBase
    ) -> http.HttpResponseBase:
        """Set cache headers for a shared cache."""
        max_age_seconds = max(0, int(self.max_age.total_seconds()))
        cacheable = (
            response.status_code in (200, 500)
            and max_age_seconds
            and request.method in ("GET", "HEAD")
            and "Authorization" not in request.headers
        )
        if cacheable:
            patch_cache_control(response, public=True, max_age=max_age_seconds)
        else:
            patch_cache_control(response, no_store=True)
        return response

    def get_auth_token(self) -> str | None:
        """Return the bearer token from the view or the settings."""
        return self.auth_token or getattr(settings, "HEALTH_CHECK_AUTH_TOKEN", None)

    def is_authorized(self, request: http.HttpRequest) -> bool:
        """Return whether the request may access the view."""
        if auth_token := self.get_auth_token():
            scheme, _, token = request.headers.get("Authorization", "").partition(" ")
            return (
                scheme.lower() == "bearer" and constant_time_compare(token, auth_token)
            ) or (self.allow_anonymous and "Authorization" not in request.headers)
        return True

    async def get(self, request, *args, **kwargs):
        with self.get_executor() as executor:
            self.report = await run_checks(self.get_checks(), executor)
        self.results = self.report.results
        status_code = self.report.status_code

        response = self.render_for_format(request.GET.get("format"), status_code)
        if response is None:
            response = self.render_for_accept_header(
                request.headers.get("accept", "*/*"), status_code, **kwargs
            )
        return response

    def render_for_format(self, format_override, status_code):
        """Return the response for an explicit format override, if supported."""
        match format_override:
            case "json":
                return self.render_to_response_json(status_code)
            case "text":
                return self.render_to_response_text(status_code)
            case "atom":
                return self.render_to_response_atom()
            case "rss":
                return self.render_to_response_rss()
            case "openmetrics":
                return self.render_to_response_openmetrics()
        return None

    def render_for_accept_header(self, accept_header, status_code, **kwargs):
        """Return the response matching the Accept header, defaulting to 406."""
        match negotiate(accept_header, self.accept_formats):
            case "text":
                return self.render_to_response_text(status_code)
            case "html":
                context = self.get_context_data(**kwargs)
                return self.render_to_response(context, status=status_code)
            case "json":
                return self.render_to_response_json(status_code)
            case "atom":
                return self.render_to_response_atom()
            case "rss":
                return self.render_to_response_rss()
            case "openmetrics":
                return self.render_to_response_openmetrics()
        return http.HttpResponse(
            "Not Acceptable: Supported content types: text/plain, text/html, application/json, application/atom+xml, application/rss+xml, application/openmetrics-text",
            status=406,
            content_type="text/plain",
        )

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "results": self.results,
            "errors": any(result.error for result in self.results),
            "stylesheet": self.stylesheet,
        }

    def render_to_response(self, context, **response_kwargs):
        render = csp_override(self.csp_config)(super().render_to_response)
        return render(context, **response_kwargs)

    def get_executor(self) -> contextlib.AbstractContextManager[Executor | None]:
        """
        Return a context manager providing an executor for synchronous checks.

        Return a context manager that yields ``None`` to use the event loop's
        default executor.

        Example:
            def get_executor(self):
                return ThreadPoolExecutor(max_workers=5)

        """
        return contextlib.nullcontext(None)

    def render_to_response_json(self, status):
        """Return JSON response with health check results."""
        return http.JsonResponse(self.report.to_dict(), status=status)

    def render_to_response_text(self, status):
        """Return a plain text response with health check results."""
        return http.HttpResponse(
            self.report.to_text(),
            content_type="text/plain; charset=utf-8",
            status=status,
        )

    def render_to_response_atom(self):
        """Return Atom feed response with health check results."""
        return self._render_feed(Atom1Feed)

    def render_to_response_rss(self):
        """Return RSS 2.0 feed response with health check results."""
        return self._render_feed(Rss201rev2Feed)

    def render_to_response_openmetrics(self):
        """Return OpenMetrics response with health check results."""
        return http.HttpResponse(
            self.report.to_openmetrics(prefix="django_health_check"),
            content_type="application/openmetrics-text; version=1.0.0; charset=utf-8",
            status=200,  # Prometheus expects 200 even if checks fail
        )

    def _render_feed(self, feed_class):
        """Generate RSS or Atom feed with health check results."""
        feed = feed_class(
            title="Health Check Status",
            link=self.request.build_absolute_uri(self.request.path),
            description="Current status of system health checks",
            feed_url=self.request.build_absolute_uri(),
        )

        for result in self.results:
            published_at = (
                result.error.timestamp
                if result.error
                else datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC)
            )
            feed.add_item(
                title=repr(result.check),
                link=self.request.build_absolute_uri(self.request.path),
                description=str(result.error) if result.error else "OK",
                pubdate=published_at,
                updateddate=published_at,
                author_name=self.feed_author,
                categories=["error", "unhealthy"] if result.error else ["healthy"],
            )

        return http.HttpResponse(
            feed.writeString("utf-8"),
            content_type=feed.content_type,
            status=200,  # Feed readers expect 200 even if checks fail
        )

    def get_checks(
        self,
    ) -> typing.Generator[HealthCheck]:
        """Yield instantiated health check callables."""
        for check in self.checks:
            try:
                check, options = check
            except ValueError, TypeError:
                options = {}
            if isinstance(check, str):
                check = import_string(check)
            yield check(**options)
