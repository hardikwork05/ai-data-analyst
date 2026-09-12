"""Application-wide constants and enumerations.

Values that are fixed at design time and never change at runtime belong here.
This includes string constants, numeric limits, and Python ``Enum`` classes
that represent domain-specific categorical values.

Conventions
-----------
* Module-level string/int constants: ``UPPER_SNAKE_CASE``.
* Enumerations: ``class MyEnum(str, Enum)`` — always inherit from ``str``
  so values serialise correctly in Pydantic models and JSON responses.
* Never import application models or services from this package.

Planned modules (added as needed)
----------------------------------
* ``dataset.py`` — dataset status values, supported file types.
* ``roles.py`` — user role definitions (Owner, Member, Admin, Analyst, Viewer).
* ``limits.py`` — numeric limits (max file size, max panel count, etc.).
"""

from __future__ import annotations
