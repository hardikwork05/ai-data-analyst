"""Utility functions and helpers.

General-purpose utilities that do not belong to any specific domain service
are organised here.  Each utility module should have a single clear focus.

Conventions
-----------
* Module names must be descriptive nouns: ``formatting.py``, ``slugify.py``,
  ``pagination.py``.
* Utilities must be pure functions with no side effects where possible.
* Do not import application models or services from this package — utilities
  must have zero upward dependencies within the application.

Planned modules (added as needed)
----------------------------------
* ``formatting.py`` — number, date, and string formatting helpers.
* ``pagination.py`` — cursor and offset pagination helpers.
* ``slugify.py`` — URL-safe slug generation.
"""

from __future__ import annotations
