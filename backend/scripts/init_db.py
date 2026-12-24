"""Initialize PostgreSQL + pgvector schema, LangGraph checkpoints, and RAG seed data."""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth.security import seed_demo_users  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db.repository import PostgresHiringRepository  # noqa: E402
from app.db.schema import init_database  # noqa: E402
from app.rag.knowledge import seed_knowledge_base  # noqa: E402


def main() -> int:
    settings = get_settings()
    print(f"Initializing PostgreSQL + pgvector at: {settings.masked_database_url()}")
    init_database(settings.database_url, settings.embedding_dim)
    repo = PostgresHiringRepository(settings.database_url)
    count = seed_knowledge_base(repo, dim=settings.embedding_dim)
    users_created = seed_demo_users(repo) if settings.app_env == "development" else 0
    print(
        f"[OK] Schema ready, LangGraph checkpoints initialized, {count} knowledge docs seeded, "
        f"and {users_created} new demo user(s) created."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
