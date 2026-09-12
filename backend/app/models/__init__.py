"""SQLAlchemy ORM models.

All tenant-scoped models must inherit from TenantBase (defined in
app.models.base) to ensure organization_id is present on every table.
Models are imported here once they are implemented so Alembic autogenerate
can detect schema changes.
"""
