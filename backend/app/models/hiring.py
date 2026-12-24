"""Pydantic domain models and LangGraph state schema for the Hiring Automation workflow."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field, model_validator


class UserRole(str, Enum):
    CANDIDATE = "CANDIDATE"
    HIRING_MANAGER = "HIRING_MANAGER"
    HR_ADMIN = "HR_ADMIN"


class UserPublic(BaseModel):
    """Public user profile returned to UI and stored in auth context."""

    user_id: str
    email: str
    full_name: str
    role: UserRole
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class UserRegisterInput(BaseModel):
    """Self-service signup payload (always creates CANDIDATE role)."""

    email: str = Field(..., min_length=3, max_length=180)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)


class UserLoginInput(BaseModel):
    """Login credentials payload."""

    email: str = Field(..., min_length=3, max_length=180)
    password: str = Field(..., min_length=1, max_length=128)


class RequisitionStatus(str, Enum):
    INIT = "INIT"
    JD_DRAFTING = "JD_DRAFTING"
    WAITING_JD_APPROVAL = "WAITING_JD_APPROVAL"
    POSTED = "POSTED"
    WAITING_SOURCING = "WAITING_SOURCING"
    MONITORING = "MONITORING"
    MODIFYING_JD = "MODIFYING_JD"
    ESCALATED = "ESCALATED"
    SHORTLISTING = "SHORTLISTING"
    SCHEDULING = "SCHEDULING"
    INTERVIEWING = "INTERVIEWING"
    OFFER_SENT = "OFFER_SENT"
    RENEGOTIATING = "RENEGOTIATING"
    HIRED_ONBOARDING = "HIRED_ONBOARDING"
    CLOSED = "CLOSED"


class CandidateStage(str, Enum):
    APPLIED = "APPLIED"
    SCREENED = "SCREENED"
    SHORTLISTED = "SHORTLISTED"
    INTERVIEW_SCHEDULED = "INTERVIEW_SCHEDULED"
    INTERVIEWED = "INTERVIEWED"
    SELECTED = "SELECTED"
    OFFER_SENT = "OFFER_SENT"
    RENEGOTIATING = "RENEGOTIATING"
    HIRED = "HIRED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"


class HiringRequestInput(BaseModel):
    """Structured headcount intake submitted by a hiring manager."""

    title: str = Field(..., min_length=2, max_length=120)
    department: str = Field(default="Engineering", min_length=2, max_length=80)
    seniority: Literal["Junior", "Mid", "Senior", "Lead"] = "Mid"
    location: str = Field(default="Remote / Hybrid", max_length=120)
    work_mode: Literal["Remote", "Hybrid", "Onsite"] = "Hybrid"
    must_have_skills: list[str] = Field(..., min_length=1)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    salary_min: int = Field(..., gt=0)
    salary_max: int = Field(..., gt=0)
    hiring_manager_email: str = Field(default="manager@company.local")
    min_qualified_applicants: int = Field(default=3, ge=1, le=50)
    notes: str = Field(default="")

    @model_validator(mode="after")
    def validate_salary_range(self) -> "HiringRequestInput":
        """Ensure salary_max is greater than or equal to salary_min."""
        if self.salary_max < self.salary_min:
            raise ValueError("salary_max must be greater than or equal to salary_min")
        return self


class JDDraft(BaseModel):
    """Structured Job Description produced by the JD Strategist agent."""

    version: int = 1
    title: str
    summary: str
    responsibilities: list[str]
    must_have_skills: list[str]
    nice_to_have_skills: list[str] = Field(default_factory=list)
    salary_band_text: str
    inclusive_notes: str = ""


class FunnelDiagnostics(BaseModel):
    """Application funnel health summary from Sourcing & Triage agent."""

    views: int = 0
    clicks: int = 0
    total_applicants: int = 0
    qualified_applicants: int = 0
    avg_rubric_score: float = 0.0
    enough_qualified: bool = False
    bottleneck_reason: str = ""
    recommended_action: Literal["shortlist", "modify_jd", "escalate"] = "modify_jd"


class CandidateApplicationInput(BaseModel):
    """Application submitted via the Job Portal or seeded for simulation."""

    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=3, max_length=180)
    phone: str = Field(default="")
    resume_text: str = Field(..., min_length=20)
    years_experience: float = Field(default=0.0, ge=0.0, le=50.0)


class CandidateScreeningResult(BaseModel):
    """Rubric-based evaluation produced on PII-redacted resume text."""

    candidate_id: str
    rubric_score: int = Field(..., ge=0, le=100)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    reasoning: str
    shortlisted: bool = False


class CandidateRecord(BaseModel):
    """Full candidate state persisted in PostgreSQL."""

    candidate_id: str
    req_id: str
    user_id: str | None = None
    name: str
    email: str
    phone: str = ""
    resume_text: str
    redacted_resume: str
    years_experience: float = 0.0
    rubric_score: int | None = None
    screening_reasoning: str = ""
    stage: CandidateStage = CandidateStage.APPLIED
    interview_slot: str | None = None
    interview_feedback: str | None = None
    interview_decision: Literal["selected", "rejected"] | None = None
    offer_salary: int | None = None
    offer_round: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class OfferTerms(BaseModel):
    """Offer package parameters constrained by requisition salary band."""

    salary: int = Field(..., gt=0)
    bonus_pct: float = Field(default=10.0, ge=0.0, le=50.0)
    start_date: str
    notes: str = ""
    round_number: int = 1


class InboxMessage(BaseModel):
    """Simulated outbound/inbound email or Slack notification stored in DB."""

    message_id: str
    req_id: str
    candidate_id: str | None = None
    channel: Literal["email", "slack", "esign"] = "email"
    recipient: str
    subject: str
    body: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuditEntry(BaseModel):
    """Immutable compliance/observability trace log entry."""

    node: str
    actor: str
    action: str
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class KnowledgeDoc(BaseModel):
    """RAG document stored with pgvector embedding."""

    doc_id: str
    category: Literal["jd_template", "salary_band", "rubric", "policy"]
    title: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class HiringGraphState(TypedDict, total=False):
    """LangGraph shared persistent workflow state matching the Hiring Flowchart."""

    req_id: str
    thread_id: str
    status: str
    hiring_request: dict[str, Any]
    jd_draft: dict[str, Any] | None
    jd_history: list[dict[str, Any]]
    jd_revision_count: int
    jd_approval_status: Literal["approved", "rejected"] | None
    jd_approval_feedback: str | None
    posting_urls: list[str]
    modify_count: int
    resume_at: str | None
    applicant_metrics: dict[str, Any] | None
    shortlisted_queue: list[str]
    active_candidate_id: str | None
    interview_slot: str | None
    interview_feedback: dict[str, Any] | None
    selection_decision: Literal["selected", "rejected"] | None
    offer_terms: dict[str, Any] | None
    offer_round: int
    offer_response: Literal["accepted", "renegotiate", "declined"] | None
    counter_salary: int | None
    counter_offer_notes: str | None
    renegotiate_approved: bool | None
    audit_log: list[dict[str, Any]]
