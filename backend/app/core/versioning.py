"""API versioning and RFC 8594 deprecation header utilities (M3-06 / KAN-190)."""

from collections.abc import Callable

from fastapi import Response

CURRENT_API_VERSION = "v1"
API_VERSION_HEADER = "X-API-Version"
DEPRECATION_HEADER = "Deprecation"
SUNSET_HEADER = "Sunset"


def attach_api_version_header(response: Response) -> None:
    """Attach the active API major version header to versioned responses."""
    response.headers[API_VERSION_HEADER] = CURRENT_API_VERSION


def apply_deprecation_headers(
    response: Response,
    *,
    sunset_http_date: str,
    successor_path: str | None = None,
) -> None:
    """Emit standard RFC 8594 deprecation and sunset metadata headers on a response."""
    response.headers[DEPRECATION_HEADER] = "true"
    response.headers[SUNSET_HEADER] = sunset_http_date
    if successor_path:
        response.headers["Link"] = f'<{successor_path}>; rel="successor-version"'


def deprecated_route(
    *,
    sunset_http_date: str,
    successor_path: str | None = None,
) -> Callable[[Response], None]:
    """Build a FastAPI route dependency that marks an endpoint as deprecated."""
    if not sunset_http_date.strip():
        raise ValueError("sunset_http_date must not be blank.")

    def _mark_deprecated(response: Response) -> None:
        apply_deprecation_headers(
            response,
            sunset_http_date=sunset_http_date,
            successor_path=successor_path,
        )

    return _mark_deprecated
