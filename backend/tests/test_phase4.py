"""Offline Phase 4 tests for Shortlist, Interview HITL, Regret->Next Candidate, Offer->Renegotiate, Onboarding."""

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
from app.auth.security import get_current_user
from app.db.repository import InMemoryHiringRepository
from app.main import app
from app.models.hiring import (
    CandidateApplicationInput,
    CandidateStage,
    HiringRequestInput,
    RequisitionStatus,
    UserPublic,
    UserRole,
)
from app.rag.knowledge import seed_knowledge_base
from app.tools.hiring_tools import HiringToolkit
from app.workflows.service import HiringWorkflowService


def make_mock_selection_llm():
    def _caller(schema, system_prompt: str, user_prompt: str):
        if schema is ShortlistPlanOutput:
            # Parse candidate IDs appearing in prompt in score-descending order
            ids = []
            for line in user_prompt.splitlines():
                if line.startswith("- cand_"):
                    cid = line.split(":", 1)[0].replace("- ", "").strip()
                    ids.append(cid)
            return (
                ShortlistPlanOutput(
                    ranked_candidates=[
                        ShortlistFocus(
                            candidate_id=cid,
                            focus_topics=["System architecture", "LangGraph state design"],
                            rationale="High rubric score",
                        )
                        for cid in ids
                    ],
                    summary="Ranked candidates by rubric score.",
                ),
                "mock-gemini",
            )
        if schema is InterviewScheduleOutput:
            return (
                InterviewScheduleOutput(
                    invite_subject="Interview Invitation: Agentic AI Engineer",
                    invite_body="We would love to invite you to an interview.",
                    interviewer_brief="Probe Python, FastAPI, and LangGraph error recovery.",
                ),
                "mock-groq",
            )
        if schema is RegretEmailOutput:
            return (
                RegretEmailOutput(
                    subject="Thank you for interviewing with us",
                    body="We appreciate your time, though we will not move forward for this role.",
                    reasoning="Polite post-interview closure.",
                ),
                "mock-groq",
            )
        if schema is OfferDraftOutput:
            return (
                OfferDraftOutput(
                    proposed_salary=108000,
                    bonus_pct=10.0,
                    start_date="2027-01-15",
                    offer_letter_subject="Offer of Employment: Agentic AI Engineer",
                    offer_letter_body="Congratulations! We are thrilled to extend this offer.",
                    reasoning="Targeted midpoint of 90k-125k band.",
                ),
                "mock-gemini",
            )
        if schema is RenegotiationProposalOutput:
            # Deliberately return above salary_max to test clamping guardrail
            return (
                RenegotiationProposalOutput(
                    recommended_salary=160000,
                    recommended_bonus_pct=12.0,
                    strategy_rationale="Move to band ceiling plus bonus.",
                    hr_summary="Recommend max approved band + 12% bonus.",
                ),
                "mock-gemini",
            )
        if schema is OnboardingPlanOutput:
            return (
                OnboardingPlanOutput(
                    welcome_subject="Welcome to the Team!",
                    welcome_body="We are excited for your first day on 2027-01-15.",
                    it_provisioning_tasks=["Provision laptop", "Create SSO & GitHub access"],
                    first_week_checklist=["Meet engineering team", "Architecture walkthrough"],
                ),
                "mock-groq",
            )
        raise ValueError(f"Unexpected schema: {schema}")

    return _caller


def _setup_full_service():
    repo = InMemoryHiringRepository()
    seed_knowledge_base(repo, dim=768, allow_remote=False)
    toolkit = HiringToolkit(repo)

    def _jd_llm(schema, system_prompt: str, user_prompt: str):
        return (
            JDAgentOutput(
                title="Agentic AI Engineer",
                summary="Build LangGraph + FastAPI + PostgreSQL agentic systems.",
                responsibilities=["Design stateful graphs", "Integrate pgvector RAG"],
                must_have_skills=["Python", "FastAPI", "LangGraph"],
                nice_to_have_skills=["PostgreSQL"],
                salary_band_text="$90,000 - $125,000",
                inclusive_notes="Equal opportunity employer.",
                reasoning="Grounded in AI template and salary band.",
            ),
            "mock-gemini",
        )

    def _sourcing_llm(schema, system_prompt: str, user_prompt: str):
        if schema is CandidateRubricOutput:
            resume = user_prompt.split("PII-REDACTED RESUME", 1)[-1].lower()
            score = 92 if "principal" in resume else (82 if "fastapi" in resume else 45)
            return (
                CandidateRubricOutput(
                    rubric_score=score,
                    matched_skills=["Python", "FastAPI"] if score >= 70 else ["Excel"],
                    missing_skills=[] if score >= 70 else ["FastAPI", "LangGraph"],
                    reasoning="Matches core stack." if score >= 70 else "Missing core stack.",
                ),
                "mock-groq",
            )
        return (
            FunnelDiagnosisOutput(
                bottleneck_reason="Insufficient qualified applicants.",
                recommended_modifications="Broaden nice-to-have skills.",
            ),
            "mock-groq",
        )

    service = HiringWorkflowService(
        repo=repo,
        checkpointer=InMemorySaver(),
        jd_agent=JDStrategistAgent(toolkit=toolkit, llm_caller=_jd_llm),
        sourcing_agent=SourcingTriageAgent(toolkit=toolkit, llm_caller=_sourcing_llm),
        selection_agent=SelectionOfferAgent(toolkit=toolkit, llm_caller=make_mock_selection_llm()),
    )
    return repo, toolkit, service


def _start_approved_with_candidates(toolkit: HiringToolkit, service: HiringWorkflowService, min_qualified: int = 2):
    started = service.start_workflow(
        HiringRequestInput(
            title="Agentic AI Engineer",
            must_have_skills=["Python", "FastAPI", "LangGraph"],
            salary_min=90000,
            salary_max=125000,
            min_qualified_applicants=min_qualified,
        )
    )
    req_id = started["requisition"]["req_id"]
    service.submit_jd_approval(req_id, approved=True, feedback="Approved")

    c_top = toolkit.submit_candidate_application(
        req_id,
        CandidateApplicationInput(
            name="Asha Kulkarni",
            email="asha@example.com",
            resume_text="Principal Python, FastAPI, LangGraph, PostgreSQL engineer with 7 years experience.",
            years_experience=7.0,
        ),
    )
    c_runner = toolkit.submit_candidate_application(
        req_id,
        CandidateApplicationInput(
            name="Dev Patel",
            email="dev@example.com",
            resume_text="Backend Python and FastAPI developer with 4 years experience.",
            years_experience=4.0,
        ),
    )
    c_weak = toolkit.submit_candidate_application(
        req_id,
        CandidateApplicationInput(
            name="Non Tech",
            email="nontech@example.com",
            resume_text="Manual spreadsheets and office administration experience for 2 years.",
            years_experience=2.0,
        ),
    )
    return req_id, c_top.candidate_id, c_runner.candidate_id, c_weak.candidate_id


def test_phase4_end_to_end_happy_hire_and_onboarding() -> None:
    repo, toolkit, service = _setup_full_service()
    req_id, top_id, runner_id, weak_id = _start_approved_with_candidates(toolkit, service, min_qualified=2)

    # Fast-forward 7d wait -> monitor -> shortlist -> schedule highest-scored -> pause at interview
    after_wait = service.fast_forward_timer(req_id)
    assert after_wait["requisition"]["status"] == RequisitionStatus.INTERVIEWING.value
    assert after_wait["workflow"]["next_nodes"] == ["conduct_interview_gate"]
    assert after_wait["workflow"]["pending_interrupt"]["candidate_id"] == top_id
    assert repo.get_candidate(weak_id).stage == CandidateStage.REJECTED

    # Panel selects top candidate -> send_offer -> pause at offer_response_gate
    after_interview = service.submit_interview_decision(req_id, selected=True, feedback="Strong system design")
    assert after_interview["requisition"]["status"] == RequisitionStatus.OFFER_SENT.value
    assert after_interview["workflow"]["next_nodes"] == ["offer_response_gate"]
    assert after_interview["workflow"]["pending_interrupt"]["offer_terms"]["salary"] == 108000

    # Candidate accepts -> onboarding -> END
    after_accept = service.submit_offer_response(req_id, response="accepted", notes="Excited to join!")
    assert after_accept["requisition"]["status"] == RequisitionStatus.HIRED_ONBOARDING.value
    assert after_accept["workflow"]["next_nodes"] == []
    assert repo.get_candidate(top_id).stage == CandidateStage.HIRED
    assert repo.get_candidate(runner_id).stage == CandidateStage.REJECTED
    assert any("Onboarding Provisioning" in m.subject for m in repo.list_inbox_messages(req_id))


def test_phase4_regret_loops_to_next_shortlisted_then_closes_when_exhausted() -> None:
    repo, toolkit, service = _setup_full_service()
    req_id, top_id, runner_id, _ = _start_approved_with_candidates(toolkit, service, min_qualified=2)

    after_wait = service.fast_forward_timer(req_id)
    assert after_wait["workflow"]["pending_interrupt"]["candidate_id"] == top_id

    # Reject candidate 1 -> sends regret email -> automatically schedules candidate 2!
    r1 = service.submit_interview_decision(req_id, selected=False, feedback="Needs deeper distributed systems")
    assert repo.get_candidate(top_id).stage == CandidateStage.REJECTED
    assert r1["workflow"]["next_nodes"] == ["conduct_interview_gate"]
    assert r1["workflow"]["pending_interrupt"]["candidate_id"] == runner_id

    # Reject candidate 2 -> queue exhausted -> closes requisition cleanly!
    r2 = service.submit_interview_decision(req_id, selected=False, feedback="Not a match for senior scope")
    assert repo.get_candidate(runner_id).stage == CandidateStage.REJECTED
    assert r2["requisition"]["status"] == RequisitionStatus.CLOSED.value
    assert r2["workflow"]["next_nodes"] == []
    assert any("Shortlist Exhausted" in m.subject for m in repo.list_inbox_messages(req_id))


def test_phase4_offer_renegotiation_clamped_within_band_and_max_rounds_cap() -> None:
    repo, toolkit, service = _setup_full_service()
    req_id, top_id, _, _ = _start_approved_with_candidates(toolkit, service, min_qualified=2)

    service.fast_forward_timer(req_id)
    service.submit_interview_decision(req_id, selected=True, feedback="Hire")

    # Round 1 counter-offer -> pauses at renegotiate_approval with salary clamped <= 125000
    neg1 = service.submit_offer_response(
        req_id, response="renegotiate", counter_salary=145000, notes="Seeking higher base"
    )
    assert neg1["requisition"]["status"] == RequisitionStatus.RENEGOTIATING.value
    assert neg1["workflow"]["next_nodes"] == ["renegotiate"]
    assert neg1["workflow"]["pending_interrupt"]["gate"] == "renegotiate_approval"
    assert neg1["workflow"]["pending_interrupt"]["recommended_salary"] == 125000

    # Even if HR types 135000, clamping guardrail restricts to salary_max (125000)
    rev1 = service.submit_renegotiation_decision(
        req_id, approved=True, final_salary=135000, final_bonus_pct=15.0, notes="Maxed base + bonus"
    )
    assert rev1["requisition"]["status"] == RequisitionStatus.OFFER_SENT.value
    assert rev1["workflow"]["next_nodes"] == ["offer_response_gate"]
    assert rev1["workflow"]["pending_interrupt"]["offer_terms"]["salary"] == 125000
    assert rev1["workflow"]["pending_interrupt"]["offer_round"] == 2

    # Round 2 counter-offer (last allowed round)
    service.submit_offer_response(req_id, response="renegotiate", counter_salary=130000, notes="Need sign-on")
    rev2 = service.submit_renegotiation_decision(req_id, approved=True, final_salary=125000, final_bonus_pct=18.0)
    assert rev2["workflow"]["pending_interrupt"]["offer_round"] == 3

    # Round 3 request exceeds MAX_NEGOTIATION_ROUNDS (2) -> closes requisition & marks candidate WITHDRAWN
    capped = service.submit_offer_response(req_id, response="renegotiate", counter_salary=140000)
    assert capped["requisition"]["status"] == RequisitionStatus.CLOSED.value
    assert capped["workflow"]["next_nodes"] == []
    assert repo.get_candidate(top_id).stage == CandidateStage.WITHDRAWN


def test_phase4_fastapi_full_lifecycle_http() -> None:
    repo, _, service = _setup_full_service()
    hr_user = UserPublic(user_id="usr_hr", email="hr@company.local", full_name="HR Admin", role=UserRole.HR_ADMIN)
    cand_user = UserPublic(user_id="usr_meera", email="meera@example.com", full_name="Meera Nair", role=UserRole.CANDIDATE)
    active_user = [hr_user]

    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_workflow_service] = lambda: service
    app.dependency_overrides[get_current_user] = lambda: active_user[0]
    client = TestClient(app)

    try:
        start = client.post(
            "/api/workflows/start",
            json={
                "title": "Agentic AI Engineer",
                "must_have_skills": ["Python", "FastAPI", "LangGraph"],
                "salary_min": 90000,
                "salary_max": 125000,
                "min_qualified_applicants": 1,
            },
        )
        req_id = start.json()["requisition"]["req_id"]
        client.post(f"/api/workflows/{req_id}/jd-approval", json={"approved": True})

        # Calling interview-decision prematurely yields 409 Conflict
        bad_gate = client.post(f"/api/workflows/{req_id}/interview-decision", json={"selected": True})
        assert bad_gate.status_code == 409

        active_user[0] = cand_user
        client.post(
            f"/api/requisitions/{req_id}/apply",
            json={
                "name": "Meera Nair",
                "email": "meera@example.com",
                "resume_text": "Principal FastAPI and LangGraph engineer for 6 years.",
                "years_experience": 6.0,
            },
        )

        active_user[0] = hr_user
        ff = client.post(f"/api/workflows/{req_id}/timer/fast-forward")
        assert ff.json()["workflow"]["pending_interrupt"]["gate"] == "interview_decision"

        sel = client.post(
            f"/api/workflows/{req_id}/interview-decision",
            json={"selected": True, "feedback": "Excellent architecture depth"},
        )
        assert sel.json()["workflow"]["pending_interrupt"]["gate"] == "offer_response"

        active_user[0] = cand_user
        neg = client.post(
            f"/api/workflows/{req_id}/offer-response",
            json={"response": "renegotiate", "counter_salary": 120000, "notes": "Match competing offer"},
        )
        assert neg.json()["workflow"]["pending_interrupt"]["gate"] == "renegotiate_approval"

        active_user[0] = hr_user
        hr_ok = client.post(
            f"/api/workflows/{req_id}/renegotiate-approval",
            json={"approved": True, "final_salary": 120000, "final_bonus_pct": 12.0},
        )
        assert hr_ok.json()["workflow"]["pending_interrupt"]["offer_terms"]["salary"] == 120000

        active_user[0] = cand_user
        acc = client.post(
            f"/api/workflows/{req_id}/offer-response",
            json={"response": "accepted", "notes": "Signed!"},
        )
        assert acc.status_code == 200
        assert acc.json()["requisition"]["status"] == "HIRED_ONBOARDING"
        assert acc.json()["workflow"]["next_nodes"] == []
    finally:
        app.dependency_overrides.clear()
