"""RAG knowledge base powered by Gemini free embeddings with local offline fallback."""

import hashlib
import math
import re

from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.config import get_settings
from app.db.repository import HiringRepository
from app.llm import _is_configured
from app.models.hiring import KnowledgeDoc

DEFAULT_KNOWLEDGE_DOCS: list[KnowledgeDoc] = [
    KnowledgeDoc(
        doc_id="jd_tpl_backend",
        category="jd_template",
        title="Backend Software Engineer JD Template",
        content=(
            "Role Summary: Build reliable APIs, data pipelines, and distributed services. "
            "Responsibilities: Design REST/async services, optimize database queries, write automated tests, "
            "and collaborate across product and AI engineering teams. "
            "Required: Python/FastAPI or Node.js, relational databases (PostgreSQL), Git, CI/CD."
        ),
        metadata={"department": "Engineering", "role_family": "backend"},
    ),
    KnowledgeDoc(
        doc_id="jd_tpl_ai_agent",
        category="jd_template",
        title="Agentic AI Engineer JD Template",
        content=(
            "Role Summary: Architect stateful multi-agent workflows with tool calling, RAG, and human-in-the-loop safety. "
            "Responsibilities: Build LangGraph pipelines, design structured Pydantic schemas, implement pgvector retrieval, "
            "and instrument prompt/eval observability. "
            "Required: Python, LLM orchestration (LangGraph/LangChain), vector search, API design."
        ),
        metadata={"department": "AI Engineering", "role_family": "ai"},
    ),
    KnowledgeDoc(
        doc_id="jd_tpl_fullstack",
        category="jd_template",
        title="Fullstack React/Python Engineer JD Template",
        content=(
            "Role Summary: Deliver end-to-end user-facing workflow apps combining React/Next.js UIs with Python backends. "
            "Responsibilities: Build responsive TypeScript components, integrate FastAPI endpoints, manage state cleanly, "
            "and maintain accessible UI patterns."
        ),
        metadata={"department": "Engineering", "role_family": "fullstack"},
    ),
    KnowledgeDoc(
        doc_id="sal_band_eng",
        category="salary_band",
        title="Engineering Compensation Bands & Negotiation Guardrails",
        content=(
            "Junior: 60000-85000 | Mid: 85000-125000 | Senior: 125000-170000 | Lead: 165000-210000. "
            "Renegotiation rule: Initial offers target the midpoint; counter-offers may increase up to band maximum "
            "or substitute a sign-on bonus up to 10% with HR approval. Never exceed approved requisition salary_max."
        ),
        metadata={"currency": "USD", "max_rounds": 2},
    ),
    KnowledgeDoc(
        doc_id="rubric_screening",
        category="rubric",
        title="Resume Screening Rubric (0-100)",
        content=(
            "Score 0-100: Core must-have skills match (50 pts), relevant project/production experience (25 pts), "
            "nice-to-have skills & architecture depth (15 pts), clarity & impact evidence (10 pts). "
            "Threshold >= 70 qualifies for shortlist. Ignore redacted PII placeholders."
        ),
        metadata={"threshold": 70},
    ),
    KnowledgeDoc(
        doc_id="policy_eeo",
        category="policy",
        title="Fair Hiring & EEO Compliance Policy",
        content=(
            "All JDs must state transparent salary bands and avoid exclusionary buzzwords (e.g., rockstar, ninja). "
            "Screening agents must evaluate only PII-redacted resumes. Final selection and offer terms require "
            "explicit human-in-the-loop approval and an immutable audit log."
        ),
        metadata={"mandatory": True},
    ),
]


def _local_hash_embedding(text: str, dim: int = 768) -> list[float]:
    """Deterministic lightweight vector fallback when offline or without GOOGLE_API_KEY."""
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9_]+", text.lower())
    if not tokens:
        vec[0] = 1.0
        return vec

    for i, token in enumerate(tokens):
        features = [token]
        if i + 1 < len(tokens):
            features.append(f"{token}_{tokens[i + 1]}")
        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def embed_text(text: str, dim: int | None = None, allow_remote: bool = True) -> list[float]:
    """Generate a normalized embedding using Gemini free tier or local deterministic fallback."""
    settings = get_settings()
    target_dim = dim or settings.embedding_dim

    if allow_remote and _is_configured(settings.google_api_key):
        try:
            embedder = GoogleGenerativeAIEmbeddings(
                model=settings.gemini_embedding_model,
                google_api_key=settings.google_api_key,
                output_dimensionality=target_dim,
            )
            vec = embedder.embed_query(text)
            if len(vec) == target_dim:
                return vec
        except Exception:
            # Fall back to deterministic embedding if free quota/network fails.
            pass

    return _local_hash_embedding(text, target_dim)


def seed_knowledge_base(
    repo: HiringRepository,
    docs: list[KnowledgeDoc] | None = None,
    dim: int | None = None,
    allow_remote: bool = True,
) -> int:
    """Upsert default HR templates, salary bands, rubrics, and policies into pgvector."""
    items = docs or DEFAULT_KNOWLEDGE_DOCS
    for doc in items:
        vec = embed_text(f"{doc.title}\n{doc.content}", dim=dim, allow_remote=allow_remote)
        repo.upsert_knowledge_doc(doc, vec)
    return len(items)


def query_knowledge(
    repo: HiringRepository,
    query_text: str,
    category: str | None = None,
    limit: int = 3,
    dim: int | None = None,
    allow_remote: bool = True,
) -> list[dict]:
    """Retrieve top-k relevant knowledge documents via cosine similarity."""
    query_vec = embed_text(query_text, dim=dim, allow_remote=allow_remote)
    return repo.search_knowledge_docs(query_vec, category=category, limit=limit)
