"""Initialize PostgreSQL + pgvector schema, LangGraph checkpoints, and RAG seed data."""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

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
    print(f"[OK] Schema ready, LangGraph checkpoints initialized, and {count} knowledge docs seeded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
