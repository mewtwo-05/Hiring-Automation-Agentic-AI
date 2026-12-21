"""LangGraph StateGraph implementing the stateful, HITL hiring workflow (Phase 2)."""

from datetime import datetime, timedelta, timezone
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.jd_strategist import JDStrategistAgent
from app.db.repository import HiringRepository
from app.models.hiring import AuditEntry, HiringGraphState, RequisitionStatus
from app.tools.hiring_tools import HiringToolkit

MAX_JD_REVISIONS = 3


def build_hiring_graph(
    repo: HiringRepository,
    toolkit: HiringToolkit,
    checkpointer: BaseCheckpointSaver[Any],
    jd_agent: JDStrategistAgent | None = None,
):
    """Compile the Phase 2 hiring StateGraph with HITL interrupts and durable timers."""
    agent = jd_agent or JDStrategistAgent(toolkit=toolkit)

    def create_jd_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        revision_count = int(state.get("jd_revision_count", 0)) + 1
        feedback = state.get("jd_approval_feedback")

        draft, meta = agent.create_or_revise_jd(
            req_id=req_id,
            hiring_request=state["hiring_request"],
            version=revision_count,
            feedback=feedback,
            previous_jd=state.get("jd_draft"),
        )
        draft_dict = draft.model_dump()
        history = list(state.get("jd_history", []))
        history.append(draft_dict)

        repo.update_requisition(
            req_id,
            status=RequisitionStatus.WAITING_JD_APPROVAL.value,
            current_jd_json=draft_dict,
            jd_revision_count=revision_count,
        )

        manager_email = state["hiring_request"].get("hiring_manager_email", "manager@company.local")
        toolkit.send_notification(
            req_id=req_id,
            recipient=manager_email,
            subject=f"[Action Needed] Approve JD v{revision_count}: {draft.title}",
            body=(
                f"JD draft v{revision_count} is ready for review.\n"
                f"Summary: {draft.summary}\n"
                f"Agent rationale: {meta['reasoning']}"
            ),
            channel="slack",
        )

        return {
            "jd_draft": draft_dict,
            "jd_history": history,
            "jd_revision_count": revision_count,
            "jd_approval_status": None,
            "status": RequisitionStatus.WAITING_JD_APPROVAL.value,
        }

    def jd_approval_gate_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        revision_count = int(state.get("jd_revision_count", 1))
        jd_draft = state.get("jd_draft") or {}

        decision = interrupt(
            {
                "gate": "jd_approval",
                "req_id": req_id,
                "jd_version": revision_count,
                "jd_draft": jd_draft,
                "max_revisions": MAX_JD_REVISIONS,
                "prompt": "Approve JD to post to job boards, or reject with revision feedback.",
            }
        )

        if isinstance(decision, dict):
            cancelled = bool(decision.get("cancel", False))
            approved = bool(decision.get("approved", False))
            feedback = str(decision.get("feedback", "")).strip()
        else:
            cancelled = False
            approved = bool(decision)
            feedback = ""

        if cancelled:
            repo.update_requisition(req_id, status=RequisitionStatus.CLOSED.value)
            repo.add_audit_log(
                req_id,
                AuditEntry(
                    node="jd_approval_gate",
                    actor="human:hiring_manager",
                    action="cancelled_requisition",
                    details={"feedback": feedback, "version": revision_count},
                ),
            )
            return {
                "jd_approval_status": "cancelled",
                "jd_approval_feedback": feedback,
                "status": RequisitionStatus.CLOSED.value,
            }

        approval_status = "approved" if approved else "rejected"
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="jd_approval_gate",
                actor="human:hiring_manager",
                action=f"jd_{approval_status}",
                details={"version": revision_count, "feedback": feedback},
            ),
        )
        return {
            "jd_approval_status": approval_status,
            "jd_approval_feedback": feedback or None,
        }

    def escalate_jd_limit_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        repo.update_requisition(req_id, status=RequisitionStatus.ESCALATED.value)
        toolkit.send_notification(
            req_id=req_id,
            recipient="hr-ops@company.local",
            subject=f"[Escalation] JD Revision Limit Reached ({req_id})",
            body=(
                f"JD was rejected {MAX_JD_REVISIONS} times. Escalating to HR Operations for alignment. "
                f"Last feedback: {state.get('jd_approval_feedback') or 'N/A'}"
            ),
            channel="slack",
        )
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="escalate_jd_limit",
                actor="system:guardrail",
                action="escalated_max_jd_revisions",
                details={"max_revisions": MAX_JD_REVISIONS},
            ),
        )
        return {"status": RequisitionStatus.ESCALATED.value}

    def post_jd_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        jd_draft = state.get("jd_draft") or {}
        urls = toolkit.publish_jd_to_boards(req_id, jd_draft, is_update=False)
        return {
            "posting_urls": urls,
            "status": RequisitionStatus.POSTED.value,
        }

    def wait_7_days_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        resume_at = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
        repo.update_requisition(
            req_id,
            status=RequisitionStatus.WAITING_SOURCING.value,
            resume_at=resume_at,
        )
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="wait_7_days",
                actor="system:durable_timer",
                action="entered_sourcing_wait",
                details={"resume_at": resume_at, "duration_days": 7},
            ),
        )

        event = interrupt(
            {
                "gate": "wait_7_days",
                "req_id": req_id,
                "resume_at": resume_at,
                "prompt": "Waiting 7 days for applications. Use fast-forward endpoint in demo mode.",
            }
        )

        fast_forwarded = bool(event.get("fast_forwarded", False)) if isinstance(event, dict) else False
        repo.update_requisition(
            req_id,
            status=RequisitionStatus.MONITORING.value,
            resume_at=None,
        )
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="wait_7_days",
                actor="system:durable_timer",
                action="timer_completed",
                details={"fast_forwarded": fast_forwarded},
            ),
        )
        return {
            "resume_at": None,
            "status": RequisitionStatus.MONITORING.value,
        }

    def route_after_jd_approval(state: HiringGraphState) -> str:
        approval = state.get("jd_approval_status")
        if approval == "approved":
            return "post_jd"
        if approval == "cancelled":
            return END
        if int(state.get("jd_revision_count", 0)) >= MAX_JD_REVISIONS:
            return "escalate_jd_limit"
        return "create_jd"

    graph = StateGraph(HiringGraphState)
    graph.add_node("create_jd", create_jd_node)
    graph.add_node("jd_approval_gate", jd_approval_gate_node)
    graph.add_node("escalate_jd_limit", escalate_jd_limit_node)
    graph.add_node("post_jd", post_jd_node)
    graph.add_node("wait_7_days", wait_7_days_node)

    graph.add_edge(START, "create_jd")
    graph.add_edge("create_jd", "jd_approval_gate")
    graph.add_conditional_edges(
        "jd_approval_gate",
        route_after_jd_approval,
        {
            "post_jd": "post_jd",
            "create_jd": "create_jd",
            "escalate_jd_limit": "escalate_jd_limit",
            END: END,
        },
    )
    graph.add_edge("escalate_jd_limit", END)
    graph.add_edge("post_jd", "wait_7_days")
    graph.add_edge("wait_7_days", END)

    return graph.compile(checkpointer=checkpointer)
