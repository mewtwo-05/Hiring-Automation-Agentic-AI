"""PostgreSQL + pgvector DDL statements and LangGraph checkpointer initialization."""

from langgraph.checkpoint.postgres import PostgresSaver
import psycopg

from app.config import get_settings


def get_schema_statements(embedding_dim: int = 768) -> list[str]:
    """Return idempotent SQL statements for all app, auth, and RAG tables."""
    return [
        "CREATE EXTENSION IF NOT EXISTS vector;",
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS requisitions (
            req_id TEXT PRIMARY KEY,
            thread_id TEXT UNIQUE NOT NULL,
            created_by_user_id TEXT,
            title TEXT NOT NULL,
            department TEXT NOT NULL,
            seniority TEXT NOT NULL,
            status TEXT NOT NULL,
            request_json JSONB NOT NULL,
            current_jd_json JSONB,
            posting_urls JSONB NOT NULL DEFAULT '[]'::jsonb,
            resume_at TIMESTAMPTZ,
            modify_count INT NOT NULL DEFAULT 0,
            jd_revision_count INT NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        "ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS created_by_user_id TEXT;",
        """
        CREATE TABLE IF NOT EXISTS jd_versions (
            id SERIAL PRIMARY KEY,
            req_id TEXT NOT NULL REFERENCES requisitions(req_id) ON DELETE CASCADE,
            version INT NOT NULL,
            jd_json JSONB NOT NULL,
            approval_status TEXT,
            feedback TEXT DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS candidates (
            candidate_id TEXT PRIMARY KEY,
            req_id TEXT NOT NULL REFERENCES requisitions(req_id) ON DELETE CASCADE,
            user_id TEXT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT DEFAULT '',
            resume_text TEXT NOT NULL,
            redacted_resume TEXT NOT NULL,
            years_experience DOUBLE PRECISION NOT NULL DEFAULT 0.0,
            rubric_score INT,
            screening_reasoning TEXT DEFAULT '',
            stage TEXT NOT NULL,
            interview_slot TEXT,
            interview_feedback TEXT,
            interview_decision TEXT,
            offer_salary INT,
            offer_round INT NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        "ALTER TABLE candidates ADD COLUMN IF NOT EXISTS user_id TEXT;",
        """
        CREATE TABLE IF NOT EXISTS inbox_messages (
            message_id TEXT PRIMARY KEY,
            req_id TEXT NOT NULL REFERENCES requisitions(req_id) ON DELETE CASCADE,
            candidate_id TEXT,
            channel TEXT NOT NULL,
            recipient TEXT NOT NULL,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS audit_logs (
            id SERIAL PRIMARY KEY,
            req_id TEXT NOT NULL REFERENCES requisitions(req_id) ON DELETE CASCADE,
            node TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            details JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        f"""
        CREATE TABLE IF NOT EXISTS knowledge_docs (
            doc_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            embedding vector({embedding_dim}) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        """
        CREATE INDEX IF NOT EXISTS idx_knowledge_docs_embedding
        ON knowledge_docs USING hnsw (embedding vector_cosine_ops);
        """,
    ]


def init_database(database_url: str | None = None, embedding_dim: int | None = None) -> None:
    """Create pgvector extension, app tables, and LangGraph checkpoint tables."""
    settings = get_settings()
    dsn = database_url or settings.database_url
    dim = embedding_dim or settings.embedding_dim

    with psycopg.connect(dsn, autocommit=True) as conn:
        for stmt in get_schema_statements(dim):
            conn.execute(stmt)

    with PostgresSaver.from_conn_string(dsn) as checkpointer:
        checkpointer.setup()
