"""Deterministic & agent-callable tools backed by the single PostgreSQL repository."""

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from langchain_core.tools import tool

from app.db.repository import HiringRepository
from app.guardrails.pii import detect_biased_jd_terms, redact_pii
from app.models.hiring import (
    AuditEntry,
    CandidateApplicationInput,
    CandidateRecord,
    CandidateStage,
    InboxMessage,
    RequisitionStatus,
)
from app.rag.knowledge import query_knowledge


class HiringToolkit:
    """Stateful tool suite shared by Phase 2-4 LangGraph agent nodes."""

    def __init__(self, repo: HiringRepository) -> None:
        self.repo = repo

    def search_hr_knowledge(self, query: str, category: str | None = None, limit: int = 3) -> list[dict[str, Any]]:
        return query_knowledge(self.repo, query_text=query, category=category, limit=limit)

    def check_jd_compliance(self, jd_text: str) -> dict[str, Any]:
        flagged = detect_biased_jd_terms(jd_text)
        return {"compliant": len(flagged) == 0, "flagged_terms": flagged}

    def publish_jd_to_boards(self, req_id: str, jd_draft: dict[str, Any], is_update: bool = False) -> list[str]:
        version = int(jd_draft.get("version", 1))
        urls = [
            f"https://careers.company.local/jobs/{req_id}?v={version}",
            f"https://jobs-board.local/listings/{req_id}-v{version}",
        ]
        self.repo.update_requisition(
            req_id,
            status=RequisitionStatus.POSTED.value,
            current_jd_json=jd_draft,
            posting_urls=urls,
        )
        self.repo.add_jd_version(
            req_id=req_id,
            version=version,
            jd_json=jd_draft,
            approval_status="approved",
            feedback="Re-posted updated JD" if is_update else "Initial approved JD posted",
        )
        self.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="repost_jd" if is_update else "post_jd",
                actor="system:job_board_api",
                action="updated_jd_posting" if is_update else "posted_jd",
                details={"urls": urls, "version": version},
            ),
        )
        return urls

    def submit_candidate_application(
        self,
        req_id: str,
        application: CandidateApplicationInput,
        user_id: str | None = None,
    ) -> CandidateRecord:
        redacted = redact_pii(application.resume_text, candidate_name=application.name)
        candidate = self.repo.add_candidate(
            req_id,
            application,
            redacted_resume=redacted,
            user_id=user_id,
        )
        self.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="job_portal",
                actor=f"candidate:{user_id or candidate.candidate_id}",
                action="submitted_application",
                details={"pii_redacted": True, "years_experience": application.years_experience},
            ),
        )
        return candidate

    def get_funnel_metrics(self, req_id: str) -> dict[str, Any]:
        req = self.repo.get_requisition(req_id) or {}
        candidates = self.repo.list_candidates(req_id)
        modify_count = int(req.get("modify_count", 0))
        total = len(candidates)
        scored = [c for c in candidates if c.rubric_score is not None]
        qualified = [c for c in scored if (c.rubric_score or 0) >= 70]
        avg_score = round(sum(c.rubric_score or 0 for c in scored) / len(scored), 2) if scored else 0.0
        simulated_views = max(45, (total + 1) * 35 + modify_count * 40)
        simulated_clicks = max(12, int(simulated_views * 0.25))
        return {
            "views": simulated_views,
            "clicks": simulated_clicks,
            "total_applicants": total,
            "scored_applicants": len(scored),
            "qualified_applicants": len(qualified),
            "avg_rubric_score": avg_score,
        }

    def find_available_interview_slots(self, days_ahead: int = 3) -> list[str]:
        base = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        slots: list[str] = []
        cursor = base + timedelta(days=1)
        while len(slots) < 4 and (cursor - base).days <= days_ahead + 4:
            if cursor.weekday() < 5:  # Mon-Fri only
                for hour in (10, 15):
                    slot = cursor.replace(hour=hour).isoformat()
                    slots.append(slot)
                    if len(slots) >= 4:
                        break
            cursor += timedelta(days=1)
        return slots

    def send_notification(
        self,
        req_id: str,
        recipient: str,
        subject: str,
        body: str,
        channel: str = "email",
        candidate_id: str | None = None,
    ) -> InboxMessage:
        msg = InboxMessage(
            message_id=f"msg_{uuid4().hex[:8]}",
            req_id=req_id,
            candidate_id=candidate_id,
            channel=channel,  # type: ignore[arg-type]
            recipient=recipient,
            subject=subject,
            body=body,
        )
        self.repo.add_inbox_message(msg)
        self.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="comms_tool",
                actor="agent:coordinator",
                action=f"sent_{channel}",
                details={"recipient": recipient, "subject": subject, "candidate_id": candidate_id},
            ),
        )
        return msg


def build_langchain_tools(toolkit: HiringToolkit, req_id: str) -> list:
    """Create LangChain-compatible @tool bindings scoped to a requisition."""

    @tool
    def lookup_hr_knowledge(query: str, category: str = "") -> list[dict[str, Any]]:
        """Search internal JD templates, salary bands, rubrics, and policies via pgvector."""
        return toolkit.search_hr_knowledge(query, category=category or None)

    @tool
    def verify_jd_compliance(jd_text: str) -> dict[str, Any]:
        """Check draft JD text for biased or exclusionary wording."""
        return toolkit.check_jd_compliance(jd_text)

    @tool
    def inspect_funnel_metrics() -> dict[str, Any]:
        """Fetch application counts, views, and qualified applicant statistics for this requisition."""
        return toolkit.get_funnel_metrics(req_id)

    @tool
    def list_interview_slots(days_ahead: int = 3) -> list[str]:
        """Return upcoming weekday UTC interview slots for scheduling."""
        return toolkit.find_available_interview_slots(days_ahead=days_ahead)

    @tool
    def dispatch_email(recipient: str, subject: str, body: str, candidate_id: str = "") -> dict[str, Any]:
        """Send an email notification to a candidate or hiring manager and store it in inbox."""
        msg = toolkit.send_notification(
            req_id=req_id,
            recipient=recipient,
            subject=subject,
            body=body,
            channel="email",
            candidate_id=candidate_id or None,
        )
        return msg.model_dump(mode="json")

    return [
        lookup_hr_knowledge,
        verify_jd_compliance,
        inspect_funnel_metrics,
        list_interview_slots,
        dispatch_email,
    ]
