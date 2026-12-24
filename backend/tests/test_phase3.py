"""Offline Phase 3 tests for Sourcing & Triage, Modify->Repost->Wait48h loop, and Escalation."""

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agents.jd_strategist import JDAgentOutput, JDStrategistAgent
from app.agents.selection_offer import (
    InterviewScheduleOutput,
    SelectionOfferAgent,
    ShortlistPlanOutput,
)
from app.agents.sourcing_triage import (
    CandidateRubricOutput,
    FunnelDiagnosisOutput,
    SourcingTriageAgent,
)
from app.api.routes import get_repository, get_workflow_service
from app.auth.security import get_current_user
from app.db.repository import InMemoryHiringRepository
from app.main import app
from app.models.hiring import CandidateApplicationInput, HiringRequestInput, RequisitionStatus, UserPublic, UserRole
from app.rag.knowledge import seed_knowledge_base
from app.tools.hiring_tools import HiringToolkit
from app.workflows.service import HiringWorkflowService


def _make_phase3_service():
    repo = InMemoryHiringRepository()
    seed_knowledge_base(repo, dim=768, allow_remote=False)
    toolkit = HiringToolkit(repo)
    scoring_prompts: list[str] = []

    def _jd_llm(schema: type[JDAgentOutput], system_prompt: str, user_prompt: str):
        is_mod = "SOURCING FUNNEL DIAGNOSTICS" in user_prompt
        return (
            JDAgentOutput(
                title="Python & LangGraph Engineer",
                summary="Modified JD focusing on core Python API skills." if is_mod else "Initial JD.",
                responsibilities=["Build FastAPI services", "Build LangGraph workflows"],
                must_have_skills=["Python", "FastAPI"],
                nice_to_have_skills=["LangGraph", "pgvector"],
                salary_band_text="$90,000 - $125,000",
                inclusive_notes="Equal opportunity employer.",
                reasoning="Moved optional skills to nice-to-have." if is_mod else "Initial draft.",
            ),
            "mock-gemini",
        )

    def _sourcing_llm(schema, system_prompt: str, user_prompt: str):
        if schema is CandidateRubricOutput:
            scoring_prompts.append(user_prompt)
            resume_section = user_prompt.split("PII-REDACTED RESUME", 1)[-1].lower()
            has_core = "fastapi" in resume_section and "langgraph" in resume_section
            return (
                CandidateRubricOutput(
                    rubric_score=86 if has_core else 48,
                    matched_skills=["Python", "FastAPI", "LangGraph"] if has_core else ["Python"],
                    missing_skills=[] if has_core else ["FastAPI", "LangGraph"],
                    reasoning="Strong match." if has_core else "Missing core FastAPI/LangGraph.",
                ),
                "mock-groq",
            )
        return (
            FunnelDiagnosisOutput(
                bottleneck_reason="Too few applicants meet strict FastAPI + LangGraph criteria.",
                recommended_modifications="Clarify core Python requirements and make LangGraph nice-to-have.",
            ),
            "mock-groq",
        )

    def _selection_llm(schema, system_prompt: str, user_prompt: str):
        if schema is ShortlistPlanOutput:
            return ShortlistPlanOutput(ranked_candidates=[], summary="Ranked by score."), "mock-gemini"
        return (
            InterviewScheduleOutput(
                invite_subject="Interview Invite",
                invite_body="Please join our interview.",
                interviewer_brief="Assess core backend skills.",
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
    return repo, toolkit, service, scoring_prompts


def _req_input(min_qualified: int = 2) -> HiringRequestInput:
    return HiringRequestInput(
        title="Agentic AI Backend Engineer",
        department="AI Engineering",
        seniority="Mid",
        must_have_skills=["Python", "FastAPI", "LangGraph"],
        salary_min=90000,
        salary_max=125000,
        min_qualified_applicants=min_qualified,
    )


def test_phase3_low_pool_triggers_modify_repost_wait48_then_succeeds() -> None:
    repo, toolkit, service, scoring_prompts = _make_phase3_service()

    started = service.start_workflow(_req_input(min_qualified=2))
    req_id = started["requisition"]["req_id"]
    service.submit_jd_approval(req_id, approved=True, feedback="Approved")

    # Apply 1 strong candidate (with PII that must stay hidden from agent!) and 1 weak candidate
    toolkit.submit_candidate_application(
        req_id,
        CandidateApplicationInput(
            name="Ananya Rao",
            email="ananya.secret@example.com",
            phone="9876543210",
            resume_text="Ananya Rao (ananya.secret@example.com) - 4 yrs Python, FastAPI, LangGraph, PostgreSQL.",
            years_experience=4.0,
        ),
    )
    toolkit.submit_candidate_application(
        req_id,
        CandidateApplicationInput(
            name="Vikram Mehta",
            email="vikram.secret@example.com",
            resume_text="Vikram Mehta - 1 yr Excel and manual QA testing.",
            years_experience=1.0,
        ),
    )

    # Expire initial 7-day wait -> 1 qualified < 2 -> Modify JD -> Re-post -> Wait 48h
    cycle1 = service.fast_forward_timer(req_id)
    assert cycle1["requisition"]["modify_count"] == 1
    assert cycle1["requisition"]["status"] == RequisitionStatus.WAITING_SOURCING.value
    assert cycle1["workflow"]["next_nodes"] == ["wait_48_hours"]
    assert any("?v=2" in url for url in cycle1["requisition"]["posting_urls"])
    assert len(scoring_prompts) == 2
    assert all("ananya.secret@example.com" not in p and "vikram.secret@example.com" not in p for p in scoring_prompts)

    # Apply 1 more strong candidate while paused at wait_48_hours
    toolkit.submit_candidate_application(
        req_id,
        CandidateApplicationInput(
            name="Kabir Sen",
            email="kabir@example.com",
            resume_text="Kabir Sen - 5 yrs FastAPI, LangGraph, pgvector, Docker.",
            years_experience=5.0,
        ),
    )

    # Expire 48h wait -> only 1 newly added candidate is scored -> 2 qualified >= 2 -> SHORTLIST -> INTERVIEWING!
    cycle2 = service.fast_forward_timer(req_id)
    assert len(scoring_prompts) == 3  # Previous 2 were NOT re-scored
    assert cycle2["requisition"]["status"] == RequisitionStatus.INTERVIEWING.value
    assert cycle2["workflow"]["next_nodes"] == ["conduct_interview_gate"]
    assert cycle2["workflow"]["values"]["applicant_metrics"]["enough_qualified"] is True


def test_phase3_max_jd_modifications_escalates_to_hr() -> None:
    repo, _, service, _ = _make_phase3_service()
    started = service.start_workflow(_req_input(min_qualified=2))
    req_id = started["requisition"]["req_id"]
    service.submit_jd_approval(req_id, approved=True, feedback="Approved")

    # Initial 7d wait + two 48h waits -> modify_count reaches 3
    c1 = service.fast_forward_timer(req_id)
    assert c1["requisition"]["modify_count"] == 1
    c2 = service.fast_forward_timer(req_id)
    assert c2["requisition"]["modify_count"] == 2
    c3 = service.fast_forward_timer(req_id)
    assert c3["requisition"]["modify_count"] == 3
    assert c3["workflow"]["next_nodes"] == ["wait_48_hours"]

    # 4th check hits modify_count >= 3 -> escalates to HR and terminates cleanly
    c4 = service.fast_forward_timer(req_id)
    assert c4["requisition"]["status"] == RequisitionStatus.ESCALATED.value
    assert c4["workflow"]["next_nodes"] == []
    assert any("Sourcing Pool Insufficient" in m.subject for m in repo.list_inbox_messages(req_id))


def test_phase3_fastapi_apply_and_shortlist_handoff() -> None:
    repo, _, service, _ = _make_phase3_service()
    hr_user = UserPublic(user_id="usr_hr", email="hr@company.local", full_name="HR Admin", role=UserRole.HR_ADMIN)
    cand_user = UserPublic(user_id="usr_cand", email="cand@example.com", full_name="Cand", role=UserRole.CANDIDATE)
    active_user = [hr_user]

    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_workflow_service] = lambda: service
    app.dependency_overrides[get_current_user] = lambda: active_user[0]
    client = TestClient(app)

    try:
        start = client.post("/api/workflows/start", json=_req_input(min_qualified=2).model_dump())
        req_id = start.json()["requisition"]["req_id"]
        client.post(f"/api/workflows/{req_id}/jd-approval", json={"approved": True})

        active_user[0] = cand_user
        for idx in range(2):
            resp = client.post(
                f"/api/requisitions/{req_id}/apply",
                json={
                    "name": f"Candidate {idx}",
                    "email": f"cand{idx}@example.com",
                    "resume_text": "Built FastAPI + LangGraph + PostgreSQL agentic systems for 3 years.",
                    "years_experience": 3.0,
                },
            )
            assert resp.status_code == 200

        active_user[0] = hr_user
        ff = client.post(f"/api/workflows/{req_id}/timer/fast-forward")
        assert ff.status_code == 200
        assert ff.json()["requisition"]["status"] == "INTERVIEWING"
        assert ff.json()["workflow"]["pending_interrupt"]["gate"] == "interview_decision"

        snap = client.get(f"/api/workflows/{req_id}").json()
        assert snap["funnel_metrics"]["qualified_applicants"] == 2
        assert {c["stage"] for c in snap["candidates"]} == {"INTERVIEW_SCHEDULED", "SHORTLISTED"}
    finally:
        app.dependency_overrides.clear()
