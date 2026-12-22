"""REST API routes for requisitions, workflows, candidate applications, and RAG knowledge."""

from functools import lru_cache
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db.repository import HiringRepository, PostgresHiringRepository
from app.models.hiring import AuditEntry, CandidateApplicationInput, HiringRequestInput
from app.rag.knowledge import query_knowledge, seed_knowledge_base
from app.tools.hiring_tools import HiringToolkit
from app.workflows.service import HiringWorkflowService

router = APIRouter(prefix="/api", tags=["hiring"])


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


@lru_cache
def _default_postgres_repo() -> PostgresHiringRepository:
    return PostgresHiringRepository(get_settings().database_url)


def get_repository() -> HiringRepository:
    """FastAPI dependency returning the configured single-DB repository."""
    return _default_postgres_repo()


def get_workflow_service(
    repo: HiringRepository = Depends(get_repository),
) -> HiringWorkflowService:
    """FastAPI dependency returning the LangGraph workflow orchestration service."""
    return HiringWorkflowService(repo=repo, database_url=get_settings().database_url)


@router.post("/requisitions")
def create_requisition(
    payload: HiringRequestInput,
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Create a new hiring requisition and record initial audit entry."""
    record = repo.create_requisition(payload)
    repo.add_audit_log(
        record["req_id"],
        AuditEntry(
            node="hiring_request",
            actor=f"human:{payload.hiring_manager_email}",
            action="created_requisition",
            details={"title": payload.title, "seniority": payload.seniority},
        ),
    )
    return record


@router.get("/requisitions")
def list_requisitions(repo: HiringRepository = Depends(get_repository)) -> list[dict[str, Any]]:
    """List all hiring requisitions."""
    return repo.list_requisitions()


@router.get("/requisitions/{req_id}")
def get_requisition_detail(
    req_id: str,
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Return requisition state along with candidates, inbox messages, and audit logs."""
    req = repo.get_requisition(req_id)
    if not req:
        raise HTTPException(status_code=404, detail=f"Requisition '{req_id}' not found")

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
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Submit a candidate application with automatic PII redaction prior to AI screening."""
    req = repo.get_requisition(req_id)
    if not req:
        raise HTTPException(status_code=404, detail=f"Requisition '{req_id}' not found")

    toolkit = HiringToolkit(repo)
    candidate = toolkit.submit_candidate_application(req_id, payload)
    return {
        "candidate_id": candidate.candidate_id,
        "req_id": candidate.req_id,
        "stage": candidate.stage.value,
        "redacted_resume_preview": candidate.redacted_resume[:240],
    }


@router.post("/knowledge/seed")
def seed_knowledge(repo: HiringRepository = Depends(get_repository)) -> dict[str, Any]:
    """Seed default JD templates, salary bands, rubrics, and EEO policies into pgvector."""
    settings = get_settings()
    count = seed_knowledge_base(repo, dim=settings.embedding_dim)
    return {"seeded_docs": count}


@router.get("/knowledge/search")
def search_knowledge(
    q: str = Query(..., min_length=2),
    category: str | None = Query(default=None),
    limit: int = Query(default=3, ge=1, le=10),
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Query HR RAG knowledge base using pgvector cosine similarity."""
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
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Start the agentic hiring workflow: drafts JD via RAG and pauses for HITL approval."""
    return service.start_workflow(payload)


@router.get("/workflows/{req_id}")
def get_workflow_status(
    req_id: str,
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Inspect current LangGraph checkpoint state, pending interrupt, inbox, and audits."""
    try:
        return service.get_workflow_snapshot(req_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/jd-approval")
def submit_jd_approval(
    req_id: str,
    payload: JDApprovalPayload,
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Resume the JD Approved? HITL gate (approve, reject with feedback, or cancel)."""
    try:
        return service.submit_jd_approval(
            req_id=req_id,
            approved=payload.approved,
            feedback=payload.feedback,
            cancel=payload.cancel,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/timer/fast-forward")
def fast_forward_workflow_timer(
    req_id: str,
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Simulate Wait 7 Days or Wait 48 Hours durable timer expiration."""
    try:
        return service.fast_forward_timer(req_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/interview-decision")
def submit_interview_decision(
    req_id: str,
    payload: InterviewDecisionPayload,
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Resume conduct_interview_gate with interview panel selection decision."""
    try:
        return service.submit_interview_decision(
            req_id=req_id,
            selected=payload.selected,
            feedback=payload.feedback,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/offer-response")
def submit_offer_response(
    req_id: str,
    payload: OfferResponsePayload,
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Resume offer_response_gate with candidate accepted, renegotiate, or declined response."""
    try:
        return service.submit_offer_response(
            req_id=req_id,
            response=payload.response,
            counter_salary=payload.counter_salary,
            notes=payload.notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/workflows/{req_id}/renegotiate-approval")
def submit_renegotiation_approval(
    req_id: str,
    payload: RenegotiationApprovalPayload,
    service: HiringWorkflowService = Depends(get_workflow_service),
) -> dict[str, Any]:
    """Resume renegotiate gate with HR-approved counter-offer terms or cancellation."""
    try:
        return service.submit_renegotiation_decision(
            req_id=req_id,
            approved=payload.approved,
            final_salary=payload.final_salary,
            final_bonus_pct=payload.final_bonus_pct,
            notes=payload.notes,
            cancel=payload.cancel,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
