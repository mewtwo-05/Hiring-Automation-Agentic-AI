"""FastAPI dependencies for repository access."""

from functools import lru_cache

from app.config import get_settings
from app.db.repository import HiringRepository, PostgresHiringRepository


@lru_cache
def _default_postgres_repo() -> PostgresHiringRepository:
    return PostgresHiringRepository(get_settings().database_url)


def get_repository() -> HiringRepository:
    """Return the configured single-DB repository (overridable in tests)."""
    return _default_postgres_repo()
