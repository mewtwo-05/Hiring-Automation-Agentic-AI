"""REST API routes with JWT RBAC, ownership enforcement, and sanitized role views."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.auth.security import require_roles
from app.config import get_settings
from app.db.deps import get_repository
from app.db.repository import HiringRepository
from app.models.hiring import (
    AuditEntry,
    CandidateApplicationInput,
    CandidateStage,
    HiringRequestInput,
    UserPublic,
    UserRole,
)
from app.rag.knowledge import query_knowledge, seed_knowledge_base
from app.tools.hiring_tools import HiringToolkit
from app.workflows.service import HiringWorkflowService

router = APIRouter(prefix="/api", tags=["hiring"])

OPEN_POSTING_STATUSES = {"POSTED", "WAITING_SOURCING", "MONITORING"}


class JDApprovalPayload(BaseModel):
    """HITL decision payload for the JD Approved? gate."""

    approved: bool
    feedback: str = Field(default="", max_length=1000)
    cancel: bool = False


class InterviewDecisionPayload(BaseModel):
    """HITL decision payload for the Conduct Interview / Selected? gate."""

    selected: bool
    feedback: str = Field(default="", max_length=2000)


class OfferResponsePayload(BaseModel):
    """Candidate e-Sign / counter-offer payload for Offer Accepted? gate."""

    response: Literal["accepted", "renegotiate", "declined"]
    counter_salary: int | None = Field(default=None, gt=0)
    notes: str = Field(default="", max_length=1000)


class RenegotiationApprovalPayload(BaseModel):
    """HR compensation approval payload for the Renegotiate gate."""

    approved: bool
    final_salary: int | None = Field(default=None, gt=0)
    final_bonus_pct: float | None = Field(default=None, ge=0.0, le=25.0)
    notes: str = Field(default="", max_length=1000)
    cancel: bool = False


def get_workflow_service(
    repo: HiringRepository = Depends(get_repository),
) -> HiringWorkflowService:
    """FastAPI dependency returning the LangGraph workflow orchestration service."""
    return HiringWorkflowService(repo=repo, database_url=get_settings().database_url)


def _actor_label(user: UserPublic) -> str:
    return f"{user.role.value.lower()}:{user.email}"


def _require_req_owner_or_hr(repo: HiringRepository, req_id: str, user: UserPublic) -> dict[str, Any]:
    req = repo.get_requisition(req_id)
    if not req:
        raise HTTPException(status_code=404, detail=f"Requisition '{req_id}' not found")
    if user.role == UserRole.HR_ADMIN:
        return req
    if user.role == UserRole.HIRING_MANAGER:
        owner_id = req.get("created_by_user_id")
        mgr_email = (req.get("request_json") or {}).get("hiring_manager_email", "").lower()
        if owner_id == user.user_id or (owner_id is None and mgr_email == user.email.lower()):
            return req
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You are not authorized to access or modify this requisition",
    )


@router.get("/jobs")
def list_public_jobs(repo: HiringRepository = Depends(get_repository)) -> list[dict[str, Any]]:
    """Public sanitized open job postings (no internal notes, candidates, or audit logs)."""
    return repo.list_open_jobs()


@router.get("/my-applications")
def list_my_applications(
    current_user: UserPublic = Depends(require_roles(UserRole.CANDIDATE)),
    repo: HiringRepository = Depends(get_repository),
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> list[dict[str, Any]]:
    """Candidate-only endpoint returning solely the logged-in candidate's applications."""
    my_cands = repo.list_candidates_for_user(current_user.user_id)
    results: list[dict[str, Any]] = []

    for cand in my_cands:
        req = repo.get_requisition(cand.req_id) or {}
        messages = [
            m.model_dump(mode="json")
            for m in repo.list_inbox_messages(cand.req_id)
            if m.candidate_id == cand.candidate_id
        ]
        offer_interrupt = None
        if cand.stage in {CandidateStage.OFFER_SENT, CandidateStage.RENEGOTIATING}:
            try:
                snap = service.get_workflow_snapshot(cand.req_id)
                intr = snap["workflow"].get("pending_interrupt")
                if (
                    intr
                    and intr.get("gate") == "offer_response"
                    and intr.get("candidate_id") == cand.candidate_id
                ):
                    offer_interrupt = {
                        "gate": intr["gate"],
                        "offer_terms": intr.get("offer_terms"),
                        "offer_round": intr.get("offer_round"),
                        "negotiation_rounds_used": intr.get("negotiation_rounds_used"),
                        "max_negotiation_rounds": intr.get("max_negotiation_rounds"),
                    }
            except Exception:  # noqa: BLE001
                offer_interrupt = None

        results.append(
            {
                "candidate_id": cand.candidate_id,
                "req_id": cand.req_id,
                "job_title": req.get("title", ""),
                "department": req.get("department", ""),
                "seniority": req.get("seniority", ""),
                "requisition_status": req.get("status", ""),
                "stage": cand.stage.value,
                "interview_slot": cand.interview_slot,
                "offer_salary": cand.offer_salary,
                "offer_round": cand.offer_round,
                "created_at": cand.created_at.isoformat(),
                "messages": messages,
                "offer_interrupt": offer_interrupt,
            }
        )
    return results


@router.post("/requisitions")
def create_requisition(
    payload: HiringRequestInput,
    current_user: UserPublic = Depends(require_roles(UserRole.HIRING_MANAGER, UserRole.HR_ADMIN)),
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Create a new hiring requisition owned by the authenticated manager or HR admin."""
    record = repo.create_requisition(payload, created_by_user_id=current_user.user_id)
    repo.add_audit_log(
        record["req_id"],
        AuditEntry(
            node="hiring_request",
            actor=_actor_label(current_user),
            action="created_requisition",
            details={"title": payload.title, "seniority": payload.seniority},
        ),
    )
    return record


@router.get("/requisitions")
def list_requisitions(
    current_user: UserPublic = Depends(require_roles(UserRole.HIRING_MANAGER, UserRole.HR_ADMIN)),
    repo: HiringRepository = Depends(get_repository),
) -> list[dict[str, Any]]:
    """List requisitions scoped to owner manager (or all requisitions for HR Admin)."""
    if current_user.role == UserRole.HR_ADMIN:
        return repo.list_requisitions()
    all_reqs = repo.list_requisitions()
    return [
        r
        for r in all_reqs
        if r.get("created_by_user_id") == current_user.user_id
        or (
            r.get("created_by_user_id") is None
            and (r.get("request_json") or {}).get("hiring_manager_email", "").lower()
            == current_user.email.lower()
        )
    ]


@router.get("/requisitions/{req_id}")
def get_requisition_detail(
    req_id: str,
    current_user: UserPublic = Depends(require_roles(UserRole.HIRING_MANAGER, UserRole.HR_ADMIN)),
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Return requisition state along with candidates, inbox messages, and audit logs."""
    req = _require_req_owner_or_hr(repo, req_id, current_user)
    toolkit = HiringToolkit(repo)
    return {
        "requisition": req,
        "funnel_metrics": toolkit.get_funnel_metrics(req_id),
        "candidates": [c.model_dump(mode="json") for c in repo.list_candidates(req_id)],
        "inbox_messages": [m.model_dump(mode="json") for m in repo.list_inbox_messages(req_id)],
        "audit_logs": repo.list_audit_logs(req_id),
    }


@router.post("/requisitions/{req_id}/apply")
def submit_application(
    req_id: str,
    payload: CandidateApplicationInput,
    current_user: UserPublic = Depends(require_roles(UserRole.CANDIDATE)),
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Submit a candidate application (CANDIDATE only, open jobs only) with automatic PII redaction."""
    req = repo.get_requisition(req_id)
    if not req:
        raise HTTPException(status_code=404, detail=f"Requisition '{req_id}' not found")
    if req.get("status") not in OPEN_POSTING_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Requisition '{req_id}' is not currently accepting applications (status={req.get('status')}).",
        )

    toolkit = HiringToolkit(repo)
    candidate = toolkit.submit_candidate_application(
        req_id, payload, user_id=current_user.user_id
    )
    return {
        "candidate_id": candidate.candidate_id,
        "req_id": candidate.req_id,
        "stage": candidate.stage.value,
        "redacted_resume_preview": candidate.redacted_resume[:240],
    }


@router.post("/knowledge/seed")
def seed_knowledge(
    _: UserPublic = Depends(require_roles(UserRole.HR_ADMIN)),
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Seed HR templates, salary bands, rubrics, and EEO policies into pgvector (HR Admin only)."""
    settings = get_settings()
    count = seed_knowledge_base(repo, dim=settings.embedding_dim)
    return {"seeded_docs": count}


@router.get("/knowledge/search")
def search_knowledge(
    q: str = Query(..., min_length=2),
    category: str | None = Query(default=None),
    limit: int = Query(default=3, ge=1, le=10),
    _: UserPublic = Depends(require_roles(UserRole.HR_ADMIN)),
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Query HR RAG knowledge base using pgvector cosine similarity (HR Admin only)."""
    settings = get_settings()
    results = query_knowledge(
        repo=repo,
        query_text=q,
        category=category,
        limit=limit,
        dim=settings.embedding_dim,
    )
    return {"query": q, "results": results}


@router.post("/workflows/start")
def start_hiring_workflow(
    payload: HiringRequestInput,
    current_user: UserPublic = Depends(require_roles(UserRole.HIRING_MANAGER, UserRole.HR_ADMIN)),
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Start the agentic hiring workflow owned by the authenticated manager or HR admin."""
    return service.start_workflow(
        payload,
        created_by_user_id=current_user.user_id,
        actor=_actor_label(current_user),
    )


@router.get("/workflows/{req_id}")
def get_workflow_status(
    req_id: str,
    current_user: UserPublic = Depends(require_roles(UserRole.HIRING_MANAGER, UserRole.HR_ADMIN)),
    repo: HiringRepository = Depends(get_repository),
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Inspect current LangGraph checkpoint state, pending interrupt, inbox, and audits."""
    _require_req_owner_or_hr(repo, req_id, current_user)
    try:
        return service.get_workflow_snapshot(req_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/jd-approval")
def submit_jd_approval(
    req_id: str,
    payload: JDApprovalPayload,
    current_user: UserPublic = Depends(require_roles(UserRole.HIRING_MANAGER, UserRole.HR_ADMIN)),
    repo: HiringRepository = Depends(get_repository),
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Resume the JD Approved? HITL gate (owning Hiring Manager or HR Admin)."""
    _require_req_owner_or_hr(repo, req_id, current_user)
    try:
        return service.submit_jd_approval(
            req_id=req_id,
            approved=payload.approved,
            feedback=payload.feedback,
            cancel=payload.cancel,
            actor=_actor_label(current_user),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/timer/fast-forward")
def fast_forward_workflow_timer(
    req_id: str,
    current_user: UserPublic = Depends(require_roles(UserRole.HR_ADMIN)),
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Simulate Wait 7 Days or Wait 48 Hours durable timer expiration (HR Admin only)."""
    try:
        return service.fast_forward_timer(req_id, actor=_actor_label(current_user))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/interview-decision")
def submit_interview_decision(
    req_id: str,
    payload: InterviewDecisionPayload,
    current_user: UserPublic = Depends(require_roles(UserRole.HIRING_MANAGER, UserRole.HR_ADMIN)),
    repo: HiringRepository = Depends(get_repository),
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Resume conduct_interview_gate with interview panel selection decision."""
    _require_req_owner_or_hr(repo, req_id, current_user)
    try:
        return service.submit_interview_decision(
            req_id=req_id,
            selected=payload.selected,
            feedback=payload.feedback,
            actor=_actor_label(current_user),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/offer-response")
def submit_offer_response(
    req_id: str,
    payload: OfferResponsePayload,
    current_user: UserPublic = Depends(require_roles(UserRole.CANDIDATE)),
    repo: HiringRepository = Depends(get_repository),
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Resume offer_response_gate strictly for the candidate who owns the active offer."""
    try:
        snap = service.get_workflow_snapshot(req_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    intr = snap["workflow"].get("pending_interrupt")
    if not intr or intr.get("gate") != "offer_response":
        raise HTTPException(
            status_code=409,
            detail=f"Requisition '{req_id}' is not paused at offer_response_gate.",
        )

    active_cand = repo.get_candidate(str(intr.get("candidate_id", "")))
    if not active_cand or active_cand.user_id != current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the candidate receiving this offer can respond to it",
        )

    try:
        return service.submit_offer_response(
            req_id=req_id,
            response=payload.response,
            counter_salary=payload.counter_salary,
            notes=payload.notes,
            actor=_actor_label(current_user),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/renegotiate-approval")
def submit_renegotiation_approval(
    req_id: str,
    payload: RenegotiationApprovalPayload,
    current_user: UserPublic = Depends(require_roles(UserRole.HR_ADMIN)),
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Resume renegotiate gate with HR-approved counter-offer terms (HR Admin only)."""
    try:
        return service.submit_renegotiation_decision(
            req_id=req_id,
            approved=payload.approved,
            final_salary=payload.final_salary,
            final_bonus_pct=payload.final_bonus_pct,
            notes=payload.notes,
            cancel=payload.cancel,
            actor=_actor_label(current_user),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
