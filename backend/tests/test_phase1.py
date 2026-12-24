"""Offline Phase 1 unit tests for schemas, PII guardrails, RAG, tools, and FastAPI routes."""

from fastapi.testclient import TestClient
import pytest

from app.api.routes import get_repository
from app.auth.security import get_current_user
from app.db.repository import InMemoryHiringRepository
from app.db.schema import get_schema_statements
from app.guardrails.pii import detect_biased_jd_terms, redact_pii
from app.main import app
from app.models.hiring import CandidateApplicationInput, HiringRequestInput, RequisitionStatus, UserPublic, UserRole
from app.rag.knowledge import query_knowledge, seed_knowledge_base
from app.tools.hiring_tools import HiringToolkit, build_langchain_tools


def test_hiring_request_salary_validation() -> None:
    with pytest.raises(ValueError, match="salary_max"):
        HiringRequestInput(
            title="Python Developer",
            must_have_skills=["Python", "FastAPI"],
            salary_min=120000,
            salary_max=90000,
        )


def test_pii_redaction_and_jd_bias_check() -> None:
    raw_resume = (
        "Aarav Sharma\n"
        "Email: aarav.sharma@example.com | Phone: +91 9876543210\n"
        "GitHub: https://github.com/aaravsharma\n"
        "Gender: Male\n"
        "Experience: 4 years building FastAPI, LangGraph, and PostgreSQL systems."
    )
    redacted = redact_pii(raw_resume, candidate_name="Aarav Sharma")
    assert "aarav.sharma@example.com" not in redacted
    assert "9876543210" not in redacted
    assert "https://github.com" not in redacted
    assert "Male" not in redacted
    assert "Aarav" not in redacted and "Sharma" not in redacted
    assert "FastAPI" in redacted and "PostgreSQL" in redacted

    flagged = detect_biased_jd_terms("Looking for a rockstar Python ninja for our team!")
    assert set(flagged) == {"rockstar", "ninja"}


def test_schema_statements_include_pgvector_and_hnsw() -> None:
    stmts = "\n".join(get_schema_statements(768))
    assert "CREATE EXTENSION IF NOT EXISTS vector;" in stmts
    assert "embedding vector(768)" in stmts
    assert "vector_cosine_ops" in stmts


def test_rag_seed_and_similarity_search_offline() -> None:
    repo = InMemoryHiringRepository()
    seeded = seed_knowledge_base(repo, dim=768, allow_remote=False)
    assert seeded >= 6

    results = query_knowledge(
        repo,
        query_text="LangGraph stateful multi-agent workflow RAG engineer",
        category="jd_template",
        limit=2,
        dim=768,
        allow_remote=False,
    )
    assert len(results) == 2
    assert results[0]["doc_id"] == "jd_tpl_ai_agent"


def test_toolkit_and_langchain_tools_end_to_end() -> None:
    repo = InMemoryHiringRepository()
    seed_knowledge_base(repo, dim=768, allow_remote=False)
    req = repo.create_requisition(
        HiringRequestInput(
            title="Agentic AI Engineer",
            must_have_skills=["Python", "LangGraph", "PostgreSQL"],
            salary_min=90000,
            salary_max=130000,
        ),
        req_id="req_test01",
    )
    toolkit = HiringToolkit(repo)

    urls = toolkit.publish_jd_to_boards(
        req["req_id"],
        {"version": 1, "title": "Agentic AI Engineer"},
    )
    assert len(urls) == 2

    candidate = toolkit.submit_candidate_application(
        req["req_id"],
        CandidateApplicationInput(
            name="Priya Nair",
            email="priya@example.com",
            resume_text="Priya Nair - 5 yrs Python, LangGraph, FastAPI, pgvector.",
            years_experience=5.0,
        ),
    )
    assert "[REDACTED_NAME]" in candidate.redacted_resume
    assert "LangGraph" in candidate.redacted_resume

    tools = build_langchain_tools(toolkit, req["req_id"])
    assert len(tools) == 5
    metrics = next(t for t in tools if t.name == "inspect_funnel_metrics").invoke({})
    assert metrics["total_applicants"] == 1
    assert len(toolkit.find_available_interview_slots()) == 4


def test_phase1_fastapi_routes_with_repo_override() -> None:
    repo = InMemoryHiringRepository()
    hr_user = UserPublic(user_id="usr_hr", email="hr@company.local", full_name="HR Admin", role=UserRole.HR_ADMIN)
    cand_user = UserPublic(user_id="usr_cand", email="rohan@example.com", full_name="Rohan", role=UserRole.CANDIDATE)
    active_user = [hr_user]

    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_current_user] = lambda: active_user[0]
    client = TestClient(app)

    try:
        seed_resp = client.post("/api/knowledge/seed")
        assert seed_resp.status_code == 200
        assert seed_resp.json()["seeded_docs"] >= 6

        req_resp = client.post(
            "/api/requisitions",
            json={
                "title": "Backend Engineer",
                "must_have_skills": ["Python", "FastAPI", "PostgreSQL"],
                "salary_min": 85000,
                "salary_max": 120000,
            },
        )
        assert req_resp.status_code == 200
        req_id = req_resp.json()["req_id"]
        repo.update_requisition(req_id, status=RequisitionStatus.POSTED.value)

        active_user[0] = cand_user
        apply_resp = client.post(
            f"/api/requisitions/{req_id}/apply",
            json={
                "name": "Rohan Verma",
                "email": "rohan@example.com",
                "resume_text": "Rohan Verma, phone 9876543210. Skilled in Python, FastAPI, SQL.",
                "years_experience": 3.5,
            },
        )
        assert apply_resp.status_code == 200
        assert "rohan@example.com" not in apply_resp.json()["redacted_resume_preview"]

        active_user[0] = hr_user
        detail = client.get(f"/api/requisitions/{req_id}")
        assert detail.status_code == 200
        assert len(detail.json()["candidates"]) == 1
        assert len(detail.json()["audit_logs"]) == 2

        rag = client.get("/api/knowledge/search", params={"q": "FastAPI PostgreSQL backend"})
        assert rag.status_code == 200
        assert len(rag.json()["results"]) >= 1
    finally:
        app.dependency_overrides.clear()
