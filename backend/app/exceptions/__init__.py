"""Custom application exception classes.

All domain-specific exceptions are defined here.  Using typed exceptions
rather than bare ``HTTPException`` makes error handling testable and keeps
HTTP status code decisions out of the service layer.

Exception hierarchy (to be implemented)
-----------------------------------------
::

    AppException (base)
    |- NotFoundError          -> 404
    |- AuthenticationError    -> 401
    |- AuthorizationError     -> 403
    |- ValidationError        -> 422
    |- ConflictError          -> 409
    |- StorageError           -> 500
    |- LLMProviderError       -> 502

Design principle
----------------
Services raise ``AppException`` subclasses.  A global exception handler in
``app.main`` (registered via ``_register_exception_handlers``) maps each
exception type to the appropriate HTTP response — keeping HTTP concerns out of
the service layer entirely.

Implementation status
---------------------
Exception classes are added starting in Phase 2 as each domain is built.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Base exception (implemented when first domain raises a typed error)
# ---------------------------------------------------------------------------
# class AppException(Exception):
#     """Base class for all application-specific exceptions.
#
#     Args:
#         message: Human-readable error description.
#         code: Machine-readable error code for API consumers.
#     """
#
#     def __init__(self, message: str, code: str = "app_error") -> None:
#         self.message = message
#         self.code = code
#         super().__init__(message)
