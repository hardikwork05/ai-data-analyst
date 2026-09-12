"""Request ID middleware.

Attaches a unique UUID4 request ID to every incoming request and includes it
in the ``X-Request-ID`` response header for distributed tracing and log
correlation.

The middleware respects an ``X-Request-ID`` header sent by the client.  If
present, that value is reused; otherwise a new UUID4 is generated.  This
allows upstream gateways and load balancers to propagate trace IDs through
the full request chain.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Attach a unique request ID to every request and response.

    The request ID is:

    * Stored on ``request.state.request_id`` so it is accessible in route
      handlers, services, and structured log entries.
    * Returned in the ``X-Request-ID`` response header so API consumers can
      correlate a response with backend log entries.

    If the incoming request already contains an ``X-Request-ID`` header (e.g.
    forwarded by an API gateway), that value is preserved rather than
    overwritten, ensuring end-to-end trace continuity.
    """

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        """Process the request, injecting a request ID.

        Args:
            request: The incoming HTTP request.
            call_next: The next middleware or route handler in the chain.

        Returns:
            The HTTP response with the ``X-Request-ID`` header attached.
        """
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response
