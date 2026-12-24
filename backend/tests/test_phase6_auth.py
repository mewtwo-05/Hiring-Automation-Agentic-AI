"""Phase 6 tests for real JWT authentication, RBAC permissions, resource ownership, and sanitized routes."""

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agents.jd_strategist import JDAgentOutput, JDStrategistAgent
from app.agents.selection_offer import (
    InterviewScheduleOutput,
    OfferDraftOutput,
    OnboardingPlanOutput,
    RegretEmailOutput,
    RenegotiationProposalOutput,
    SelectionOfferAgent,
    ShortlistFocus,
    ShortlistPlanOutput,
)
from app.agents.sourcing_triage import (
    CandidateRubricOutput,
    FunnelDiagnosisOutput,
    SourcingTriageAgent,
)
from app.api.routes import get_repository, get_workflow_service
from app.auth.security import hash_password, seed_demo_users
from app.db.repository import InMemoryHiringRepository
from app.main import app
from app.models.hiring import UserRole
from app.rag.knowledge import seed_knowledge_base
from app.tools.hiring_tools import HiringToolkit
from app.workflows.service import HiringWorkflowService


def _setup_auth_env():
    repo = InMemoryHiringRepository()
    seed_knowledge_base(repo, dim=768, allow_remote=False)
    seed_demo_users(repo)
    # Create a second manager and second candidate for ownership isolation tests
    repo.create_user(
        email="other_manager@company.local",
        password_hash=hash_password("DemoPass123!"),
        full_name="Other Manager",
        role=UserRole.HIRING_MANAGER,
    )
    repo.create_user(
        email="other_candidate@example.com",
        password_hash=hash_password("DemoPass123!"),
        full_name="Other Candidate",
        role=UserRole.CANDIDATE,
    )
    toolkit = HiringToolkit(repo)

    def _jd_llm(schema, system_prompt, user_prompt):
        return (
            JDAgentOutput(
                title="Agentic AI Engineer",
                summary="Build stateful LangGraph workflows.",
                responsibilities=["Build FastAPI APIs", "Design LangGraph agents"],
                must_have_skills=["Python", "FastAPI", "LangGraph"],
                nice_to_have_skills=["pgvector"],
                salary_band_text="$90,000 - $125,000",
                inclusive_notes="Equal opportunity employer.",
                reasoning="Matched AI template.",
            ),
            "mock-gemini",
        )

    def _sourcing_llm(schema, system_prompt, user_prompt):
        if schema is CandidateRubricOutput:
            return (
                CandidateRubricOutput(
                    rubric_score=91,
                    matched_skills=["Python", "FastAPI", "LangGraph"],
                    missing_skills=[],
                    reasoning="Strong match.",
                ),
                "mock-groq",
            )
        return (
            FunnelDiagnosisOutput(
                bottleneck_reason="Low pool.",
                recommended_modifications="Broaden skills.",
            ),
            "mock-groq",
        )

    def _selection_llm(schema, system_prompt, user_prompt):
        if schema is ShortlistPlanOutput:
            ids = [
                line.split(":", 1)[0].replace("- ", "").strip()
                for line in user_prompt.splitlines()
                if line.startswith("- cand_")
            ]
            return (
                ShortlistPlanOutput(
                    ranked_candidates=[
                        ShortlistFocus(candidate_id=cid, focus_topics=["LangGraph"], rationale="Top score")
                        for cid in ids
                    ],
                    summary="Ranked",
                ),
                "mock-gemini",
            )
        if schema is InterviewScheduleOutput:
            return (
                InterviewScheduleOutput(
                    invite_subject="Interview Invite",
                    invite_body="Please join our interview.",
                    interviewer_brief="Assess system design.",
                ),
                "mock-groq",
            )
        if schema is RegretEmailOutput:
            return RegretEmailOutput(subject="Update", body="Thank you.", reasoning="Polite."), "mock-groq"
        if schema is OfferDraftOutput:
            return (
                OfferDraftOutput(
                    proposed_salary=110000,
                    bonus_pct=10.0,
                    start_date="2027-02-01",
                    offer_letter_subject="Offer Letter",
                    offer_letter_body="Congratulations!",
                    reasoning="Midpoint.",
                ),
                "mock-gemini",
            )
        if schema is RenegotiationProposalOutput:
            return (
                RenegotiationProposalOutput(
                    recommended_salary=120000,
                    recommended_bonus_pct=12.0,
                    strategy_rationale="Within band.",
                    hr_summary="Recommend 120k.",
                ),
                "mock-gemini",
            )
        return (
            OnboardingPlanOutput(
                welcome_subject="Welcome!",
                welcome_body="See you soon!",
                it_provisioning_tasks=["Laptop"],
                first_week_checklist=["Setup"],
            ),
            "mock-groq",
        )

    service = HiringWorkflowService(
        repo=repo,
        checkpointer=InMemorySaver(),
        jd_agent=JDStrategistAgent(toolkit=toolkit, llm_caller=_jd_llm),
        sourcing_agent=SourcingTriageAgent(toolkit=toolkit, llm_caller=_sourcing_llm),
        selection_agent=SelectionOfferAgent(toolkit=toolkit, llm_caller=_selection_llm),
    )
    return repo, service


def _login_headers(client: TestClient, email: str, password: str = "DemoPass123!") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_unauthenticated_and_registration_role_guard() -> None:
    repo, service = _setup_auth_env()
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_workflow_service] = lambda: service
    client = TestClient(app)

    try:
        # Public open jobs endpoint works without auth
        assert client.get("/api/jobs").status_code == 200

        # Protected endpoints reject unauthenticated calls with 401
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/api/requisitions").status_code == 401
        assert client.get("/api/my-applications").status_code == 401
        assert client.post("/api/workflows/start", json={}).status_code == 401

        # Public registration always forces role=CANDIDATE (even if caller sends extra role field)
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "new.seeker@example.com",
                "full_name": "New Seeker",
                "password": "StrongPassword1!",
                "role": "HR_ADMIN",
            },
        )
        assert reg.status_code == 200
        assert reg.json()["user"]["role"] == "CANDIDATE"
        assert "hiring_access_token" in reg.cookies

        # Cookie auth works on /api/auth/me without Authorization header
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "new.seeker@example.com"
        assert me.json()["role"] == "CANDIDATE"
    finally:
        app.dependency_overrides.clear()


def test_full_rbac_ownership_and_authenticated_lifecycle() -> None:
    repo, service = _setup_auth_env()
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_workflow_service] = lambda: service
    client = TestClient(app)

    try:
        mgr1_hdr = _login_headers(client, "manager@company.local")
        mgr2_hdr = _login_headers(client, "other_manager@company.local")
        hr_hdr = _login_headers(client, "hr@company.local")
        cand1_hdr = _login_headers(client, "candidate@example.com")
        cand2_hdr = _login_headers(client, "other_candidate@example.com")

        # Manager 1 starts workflow (Candidate cannot start)
        req_payload = {
            "title": "Agentic AI Engineer",
            "must_have_skills": ["Python", "FastAPI", "LangGraph"],
            "salary_min": 90000,
            "salary_max": 125000,
            "min_qualified_applicants": 1,
            "notes": "Confidential budget note",
        }
        assert client.post("/api/workflows/start", json=req_payload, headers=cand1_hdr).status_code == 403
        started = client.post("/api/workflows/start", json=req_payload, headers=mgr1_hdr)
        assert started.status_code == 200
        req_id = started.json()["requisition"]["req_id"]

        # Unposted job is NOT visible in public /api/jobs, and Candidate cannot apply yet (409)
        assert client.get("/api/jobs").json() == []
        assert (
            client.post(
                f"/api/requisitions/{req_id}/apply",
                json={
                    "name": "Asha",
                    "email": "candidate@example.com",
                    "resume_text": "5 yrs Python, FastAPI, LangGraph experience.",
                    "years_experience": 5,
                },
                headers=cand1_hdr,
            ).status_code
            == 409
        )

        # Manager 2 cannot view or approve Manager 1's requisition (403)
        assert client.get(f"/api/workflows/{req_id}", headers=mgr2_hdr).status_code == 403
        assert (
            client.post(
                f"/api/workflows/{req_id}/jd-approval",
                json={"approved": True},
                headers=mgr2_hdr,
            ).status_code
            == 403
        )
        assert client.get("/api/requisitions", headers=mgr2_hdr).json() == []

        # Manager 1 approves JD -> job appears on public /api/jobs WITHOUT confidential notes
        assert (
            client.post(
                f"/api/workflows/{req_id}/jd-approval",
                json={"approved": True, "feedback": "Approved"},
                headers=mgr1_hdr,
            ).status_code
            == 200
        )
        jobs = client.get("/api/jobs").json()
        assert len(jobs) == 1
        assert "notes" not in jobs[0]

        # Candidate 1 applies; Manager cannot call /apply (403)
        assert (
            client.post(
                f"/api/requisitions/{req_id}/apply",
                json={"name": "M", "email": "m@c.com", "resume_text": "Python FastAPI LangGraph", "years_experience": 3},
                headers=mgr1_hdr,
            ).status_code
            == 403
        )
        apply_res = client.post(
            f"/api/requisitions/{req_id}/apply",
            json={
                "name": "Asha Candidate",
                "email": "candidate@example.com",
                "resume_text": "5 yrs Python, FastAPI, LangGraph, PostgreSQL experience.",
                "years_experience": 5,
            },
            headers=cand1_hdr,
        )
        assert apply_res.status_code == 200

        # Manager cannot fast-forward timer (HR_ADMIN only -> 403)
        assert client.post(f"/api/workflows/{req_id}/timer/fast-forward", headers=mgr1_hdr).status_code == 403
        assert client.post(f"/api/workflows/{req_id}/timer/fast-forward", headers=hr_hdr).status_code == 200

        # Manager 1 selects candidate -> offer sent
        assert (
            client.post(
                f"/api/workflows/{req_id}/interview-decision",
                json={"selected": True, "feedback": "Hire"},
                headers=mgr1_hdr,
            ).status_code
            == 200
        )

        # Candidate 2 sees NO applications and CANNOT respond to Candidate 1's offer (403)
        assert client.get("/api/my-applications", headers=cand2_hdr).json() == []
        assert (
            client.post(
                f"/api/workflows/{req_id}/offer-response",
                json={"response": "accepted"},
                headers=cand2_hdr,
            ).status_code
            == 403
        )

        # Candidate 1 sees active offer_interrupt in /my-applications and renegotiates
        my_apps = client.get("/api/my-applications", headers=cand1_hdr).json()
        assert len(my_apps) == 1
        assert my_apps[0]["offer_interrupt"]["gate"] == "offer_response"
        assert (
            client.post(
                f"/api/workflows/{req_id}/offer-response",
                json={"response": "renegotiate", "counter_salary": 120000, "notes": "Higher base please"},
                headers=cand1_hdr,
            ).status_code
            == 200
        )

        # Manager 1 CANNOT approve HR compensation renegotiation (HR_ADMIN only -> 403)
        assert (
            client.post(
                f"/api/workflows/{req_id}/renegotiate-approval",
                json={"approved": True, "final_salary": 120000},
                headers=mgr1_hdr,
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/workflows/{req_id}/renegotiate-approval",
                json={"approved": True, "final_salary": 120000, "final_bonus_pct": 12.0},
                headers=hr_hdr,
            ).status_code
            == 200
        )

        # Candidate 1 accepts revised offer -> HIRED_ONBOARDING
        final_acc = client.post(
            f"/api/workflows/{req_id}/offer-response",
            json={"response": "accepted", "notes": "Deal!"},
            headers=cand1_hdr,
        )
        assert final_acc.status_code == 200
        assert final_acc.json()["requisition"]["status"] == "HIRED_ONBOARDING"

        # Verify audit_logs captured real authenticated user emails across roles
        snap = client.get(f"/api/workflows/{req_id}", headers=hr_hdr).json()
        actors = {log["actor"] for log in snap["audit_logs"]}
        assert "hiring_manager:manager@company.local" in actors
        assert "hr_admin:hr@company.local" in actors
        assert "candidate:candidate@example.com" in actors
    finally:
        app.dependency_overrides.clear()
