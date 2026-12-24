"""Offline Phase 2 tests for JD Strategist Agent, LangGraph HITL interrupts, revision loop, and durable timer."""

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agents.jd_strategist import JDAgentOutput, JDStrategistAgent
from app.agents.sourcing_triage import (
    CandidateRubricOutput,
    FunnelDiagnosisOutput,
    SourcingTriageAgent,
)
from app.api.routes import get_repository, get_workflow_service
from app.auth.security import get_current_user
from app.db.repository import InMemoryHiringRepository
from app.main import app
from app.models.hiring import HiringRequestInput, RequisitionStatus, UserPublic, UserRole
from app.rag.knowledge import seed_knowledge_base
from app.tools.hiring_tools import HiringToolkit
from app.workflows.service import HiringWorkflowService


def _make_fake_llm(include_biased_term: bool = False):
    calls: list[dict] = []

    def _caller(schema: type[JDAgentOutput], system_prompt: str, user_prompt: str) -> tuple[JDAgentOutput, str]:
        calls.append({"system": system_prompt, "user": user_prompt})
        revision_note = "Updated with manager feedback." if "REVISION FEEDBACK" in user_prompt else "Initial draft."
        summary = (
            "Seeking a rockstar Python backend engineer to build FastAPI and LangGraph services."
            if include_biased_term
            else f"Build scalable Python backend services with FastAPI and PostgreSQL. ({revision_note})"
        )
        output = JDAgentOutput(
            title="Mid-Level Python Backend Engineer",
            summary=summary,
            responsibilities=[
                "Design FastAPI REST services",
                "Build stateful LangGraph workflows",
                "Optimize PostgreSQL + pgvector queries",
                "Write automated pytest suites",
            ],
            must_have_skills=["Python", "FastAPI", "PostgreSQL"],
            nice_to_have_skills=["LangGraph", "Docker"],
            salary_band_text="$90,000 - $125,000 per year",
            inclusive_notes="We are an equal opportunity employer.",
            reasoning="Aligned draft with internal backend template and salary band.",
        )
        return output, "mock-llm"

    return _caller, calls


def _fake_sourcing_llm(schema, system_prompt: str, user_prompt: str):
    if schema is CandidateRubricOutput:
        return CandidateRubricOutput(
            rubric_score=80,
            matched_skills=["Python", "FastAPI"],
            missing_skills=[],
            reasoning="Solid Python backend match.",
        ), "mock-llm"
    return FunnelDiagnosisOutput(
        bottleneck_reason="Insufficient applicants in initial window.",
        recommended_modifications="Broaden nice-to-have skills and emphasize remote flexibility.",
    ), "mock-llm"


def _setup_service(include_biased_term: bool = False):
    repo = InMemoryHiringRepository()
    seed_knowledge_base(repo, dim=768, allow_remote=False)
    toolkit = HiringToolkit(repo)
    fake_llm, llm_calls = _make_fake_llm(include_biased_term=include_biased_term)
    agent = JDStrategistAgent(toolkit=toolkit, llm_caller=fake_llm)
    sourcing_agent = SourcingTriageAgent(toolkit=toolkit, llm_caller=_fake_sourcing_llm)
    checkpointer = InMemorySaver()
    service = HiringWorkflowService(
        repo=repo,
        checkpointer=checkpointer,
        jd_agent=agent,
        sourcing_agent=sourcing_agent,
    )
    return repo, service, llm_calls


def _sample_request() -> HiringRequestInput:
    return HiringRequestInput(
        title="Python Backend Engineer",
        department="Engineering",
        seniority="Mid",
        must_have_skills=["Python", "FastAPI", "PostgreSQL"],
        nice_to_have_skills=["LangGraph"],
        salary_min=90000,
        salary_max=125000,
        hiring_manager_email="lead@company.local",
    )


def test_phase2_happy_path_create_approve_post_wait_fast_forward() -> None:
    repo, service, llm_calls = _setup_service()

    started = service.start_workflow(_sample_request())
    req_id = started["requisition"]["req_id"]
    assert len(llm_calls) == 1
    assert started["requisition"]["status"] == RequisitionStatus.WAITING_JD_APPROVAL.value
    assert started["workflow"]["next_nodes"] == ["jd_approval_gate"]
    assert started["workflow"]["pending_interrupt"]["gate"] == "jd_approval"
    assert len(repo.list_inbox_messages(req_id)) == 1

    approved = service.submit_jd_approval(req_id, approved=True, feedback="Looks great")
    assert approved["requisition"]["status"] == RequisitionStatus.WAITING_SOURCING.value
    assert len(approved["requisition"]["posting_urls"]) == 2
    assert approved["requisition"]["resume_at"] is not None
    assert approved["workflow"]["next_nodes"] == ["wait_7_days"]
    assert approved["workflow"]["pending_interrupt"]["gate"] == "wait_7_days"

    resumed = service.fast_forward_timer(req_id)
    assert resumed["requisition"]["status"] == RequisitionStatus.WAITING_SOURCING.value
    assert resumed["requisition"]["modify_count"] == 1
    assert resumed["requisition"]["resume_at"] is not None
    assert resumed["workflow"]["next_nodes"] == ["wait_48_hours"]
    assert resumed["workflow"]["pending_interrupt"]["gate"] == "wait_48_hours"


def test_phase2_jd_revision_loop_and_max_escalation() -> None:
    repo, service, llm_calls = _setup_service()
    started = service.start_workflow(_sample_request())
    req_id = started["requisition"]["req_id"]

    # Rejection 1 -> loops back to create_jd (v2)
    r1 = service.submit_jd_approval(req_id, approved=False, feedback="Highlight pgvector experience")
    assert r1["requisition"]["jd_revision_count"] == 2
    assert r1["workflow"]["next_nodes"] == ["jd_approval_gate"]
    assert "Highlight pgvector experience" in llm_calls[1]["user"]

    # Rejection 2 -> loops back to create_jd (v3)
    r2 = service.submit_jd_approval(req_id, approved=False, feedback="Clarify hybrid policy")
    assert r2["requisition"]["jd_revision_count"] == 3
    assert r2["workflow"]["next_nodes"] == ["jd_approval_gate"]

    # Rejection 3 -> hits MAX_JD_REVISIONS (3) -> escalates to HR and terminates
    r3 = service.submit_jd_approval(req_id, approved=False, feedback="Still not aligned")
    assert r3["requisition"]["status"] == RequisitionStatus.ESCALATED.value
    assert r3["workflow"]["next_nodes"] == []
    assert any("Escalation" in m.subject for m in repo.list_inbox_messages(req_id))


def test_phase2_jd_cancellation_and_bias_sanitization() -> None:
    repo, service, _ = _setup_service(include_biased_term=True)
    started = service.start_workflow(_sample_request())
    req_id = started["requisition"]["req_id"]

    summary = started["requisition"]["current_jd_json"]["summary"]
    assert "rockstar" not in summary.lower()
    assert "skilled" in summary.lower()

    cancelled = service.submit_jd_approval(req_id, approved=False, feedback="Headcount frozen", cancel=True)
    assert cancelled["requisition"]["status"] == RequisitionStatus.CLOSED.value
    assert cancelled["workflow"]["next_nodes"] == []


def test_phase2_fastapi_workflow_endpoints() -> None:
    repo, service, _ = _setup_service()
    hr_user = UserPublic(user_id="usr_hr", email="hr@company.local", full_name="HR Admin", role=UserRole.HR_ADMIN)
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_workflow_service] = lambda: service
    app.dependency_overrides[get_current_user] = lambda: hr_user
    client = TestClient(app)

    try:
        start_resp = client.post("/api/workflows/start", json=_sample_request().model_dump())
        assert start_resp.status_code == 200
        req_id = start_resp.json()["requisition"]["req_id"]

        # Calling fast-forward before JD is approved returns 409 conflict
        bad_ff = client.post(f"/api/workflows/{req_id}/timer/fast-forward")
        assert bad_ff.status_code == 409

        approve_resp = client.post(
            f"/api/workflows/{req_id}/jd-approval",
            json={"approved": True, "feedback": "Ship it"},
        )
        assert approve_resp.status_code == 200
        assert approve_resp.json()["requisition"]["status"] == "WAITING_SOURCING"

        ff_resp = client.post(f"/api/workflows/{req_id}/timer/fast-forward")
        assert ff_resp.status_code == 200
        assert ff_resp.json()["requisition"]["modify_count"] == 1
        assert ff_resp.json()["workflow"]["pending_interrupt"]["gate"] == "wait_48_hours"

        snap = client.get(f"/api/workflows/{req_id}")
        assert snap.status_code == 200
        assert len(snap.json()["audit_logs"]) >= 5
    finally:
        app.dependency_overrides.clear()
