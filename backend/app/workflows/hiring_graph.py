"""LangGraph StateGraph implementing the stateful, HITL hiring workflow (Phases 2 & 3)."""

from datetime import datetime, timedelta, timezone
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.jd_strategist import JDStrategistAgent
from app.agents.sourcing_triage import MAX_JD_MODIFICATIONS, SourcingTriageAgent
from app.db.repository import HiringRepository
from app.models.hiring import AuditEntry, HiringGraphState, RequisitionStatus
from app.tools.hiring_tools import HiringToolkit

MAX_JD_REVISIONS = 3
TIMER_NODES = ("wait_7_days", "wait_48_hours")


def build_hiring_graph(
    repo: HiringRepository,
    toolkit: HiringToolkit,
    checkpointer: BaseCheckpointSaver[Any],
    jd_agent: JDStrategistAgent | None = None,
    sourcing_agent: SourcingTriageAgent | None = None,
):
    """Compile the hiring StateGraph with HITL interrupts, optimization loops, and durable timers."""
    jd_strategist = jd_agent or JDStrategistAgent(toolkit=toolkit)
    triage_agent = sourcing_agent or SourcingTriageAgent(toolkit=toolkit)

    def _run_escalation(
        req_id: str,
        node_name: str,
        action_name: str,
        subject: str,
        body: str,
        details: dict[str, Any],
    ) -> dict[str, Any]:
        repo.update_requisition(req_id, status=RequisitionStatus.ESCALATED.value)
        toolkit.send_notification(
            req_id=req_id,
            recipient="hr-ops@company.local",
            subject=subject,
            body=body,
            channel="slack",
        )
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node=node_name,
                actor="system:guardrail",
                action=action_name,
                details=details,
            ),
        )
        return {"status": RequisitionStatus.ESCALATED.value}

    def _wait_timer(
        req_id: str,
        gate_name: str,
        delta: timedelta,
        prompt: str,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        resume_at = (datetime.now(timezone.utc) + delta).isoformat()
        repo.update_requisition(
            req_id,
            status=RequisitionStatus.WAITING_SOURCING.value,
            resume_at=resume_at,
        )
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node=gate_name,
                actor="system:durable_timer",
                action="entered_sourcing_wait",
                details={"resume_at": resume_at, **(extra or {})},
            ),
        )

        event = interrupt(
            {
                "gate": gate_name,
                "req_id": req_id,
                "resume_at": resume_at,
                "prompt": prompt,
                **(extra or {}),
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
                node=gate_name,
                actor="system:durable_timer",
                action="timer_completed",
                details={"fast_forwarded": fast_forwarded},
            ),
        )
        return {
            "resume_at": None,
            "status": RequisitionStatus.MONITORING.value,
        }

    def create_jd_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        revision_count = int(state.get("jd_revision_count", 0)) + 1
        feedback = state.get("jd_approval_feedback")

        draft, meta = jd_strategist.create_or_revise_jd(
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
        return _run_escalation(
            req_id=req_id,
            node_name="escalate_jd_limit",
            action_name="escalated_max_jd_revisions",
            subject=f"[Escalation] JD Revision Limit Reached ({req_id})",
            body=(
                f"JD was rejected {MAX_JD_REVISIONS} times. Escalating to HR Operations for alignment. "
                f"Last feedback: {state.get('jd_approval_feedback') or 'N/A'}"
            ),
            details={"max_revisions": MAX_JD_REVISIONS},
        )

    def post_jd_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        jd_draft = state.get("jd_draft") or {}
        urls = toolkit.publish_jd_to_boards(req_id, jd_draft, is_update=False)
        return {
            "posting_urls": urls,
            "status": RequisitionStatus.POSTED.value,
        }

    def wait_7_days_node(state: HiringGraphState) -> dict[str, Any]:
        return _wait_timer(
            req_id=state["req_id"],
            gate_name="wait_7_days",
            delta=timedelta(days=7),
            prompt="Waiting 7 days for applications. Use fast-forward endpoint in demo mode.",
            extra={"duration_days": 7},
        )

    def monitor_applications_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        modify_count = int(state.get("modify_count", 0))
        diagnostics, meta = triage_agent.evaluate_pool(
            req_id=req_id,
            hiring_request=state["hiring_request"],
            current_jd=state.get("jd_draft") or {},
            modify_count=modify_count,
        )
        metrics_dict = diagnostics.model_dump()
        metrics_dict["recommended_modifications"] = meta.get("recommended_modifications", "")
        repo.update_requisition(req_id, status=RequisitionStatus.MONITORING.value)
        return {
            "applicant_metrics": metrics_dict,
            "status": RequisitionStatus.MONITORING.value,
        }

    def modify_jd_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        modify_count = int(state.get("modify_count", 0)) + 1
        previous_jd = state.get("jd_draft") or {}
        next_version = int(previous_jd.get("version", 1)) + 1
        metrics = state.get("applicant_metrics") or {}

        updated_jd, _ = jd_strategist.modify_jd_from_funnel(
            req_id=req_id,
            hiring_request=state["hiring_request"],
            version=next_version,
            previous_jd=previous_jd,
            bottleneck_reason=metrics.get("bottleneck_reason", "Low qualified applicant volume"),
            recommended_modifications=metrics.get(
                "recommended_modifications", "Clarify role impact and distinguish nice-to-have skills."
            ),
        )
        updated_dict = updated_jd.model_dump()
        history = list(state.get("jd_history", []))
        history.append(updated_dict)

        repo.update_requisition(
            req_id,
            status=RequisitionStatus.MODIFYING_JD.value,
            current_jd_json=updated_dict,
            modify_count=modify_count,
        )
        return {
            "jd_draft": updated_dict,
            "jd_history": history,
            "modify_count": modify_count,
            "status": RequisitionStatus.MODIFYING_JD.value,
        }

    def repost_jd_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        jd_draft = state.get("jd_draft") or {}
        urls = toolkit.publish_jd_to_boards(req_id, jd_draft, is_update=True)
        return {
            "posting_urls": urls,
            "status": RequisitionStatus.POSTED.value,
        }

    def wait_48_hours_node(state: HiringGraphState) -> dict[str, Any]:
        modify_count = int(state.get("modify_count", 1))
        return _wait_timer(
            req_id=state["req_id"],
            gate_name="wait_48_hours",
            delta=timedelta(hours=48),
            prompt="Waiting 48 hours after JD update. Use fast-forward endpoint in demo mode.",
            extra={"duration_hours": 48, "modify_count": modify_count},
        )

    def escalate_sourcing_limit_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        metrics = state.get("applicant_metrics") or {}
        return _run_escalation(
            req_id=req_id,
            node_name="escalate_sourcing_limit",
            action_name="escalated_max_jd_modifications",
            subject=f"[Escalation] Sourcing Pool Insufficient After {MAX_JD_MODIFICATIONS} JD Updates ({req_id})",
            body=(
                f"Qualified applicants remained below threshold after {MAX_JD_MODIFICATIONS} JD modifications. "
                f"Bottleneck: {metrics.get('bottleneck_reason', 'N/A')}"
            ),
            details={"max_modifications": MAX_JD_MODIFICATIONS, "metrics": metrics},
        )

    def shortlist_handoff_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        repo.update_requisition(req_id, status=RequisitionStatus.SHORTLISTING.value)
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="shortlist_handoff",
                actor="system:orchestrator",
                action="ready_for_shortlisting",
                details={"metrics": state.get("applicant_metrics") or {}},
            ),
        )
        return {"status": RequisitionStatus.SHORTLISTING.value}

    def route_after_jd_approval(state: HiringGraphState) -> str:
        approval = state.get("jd_approval_status")
        if approval == "approved":
            return "post_jd"
        if approval == "cancelled":
            return END
        if int(state.get("jd_revision_count", 0)) >= MAX_JD_REVISIONS:
            return "escalate_jd_limit"
        return "create_jd"

    def route_after_monitoring(state: HiringGraphState) -> str:
        metrics = state.get("applicant_metrics") or {}
        if metrics.get("enough_qualified"):
            return "shortlist_handoff"
        if int(state.get("modify_count", 0)) >= MAX_JD_MODIFICATIONS:
            return "escalate_sourcing_limit"
        return "modify_jd"

    graph = StateGraph(HiringGraphState)
    graph.add_node("create_jd", create_jd_node)
    graph.add_node("jd_approval_gate", jd_approval_gate_node)
    graph.add_node("escalate_jd_limit", escalate_jd_limit_node)
    graph.add_node("post_jd", post_jd_node)
    graph.add_node("wait_7_days", wait_7_days_node)
    graph.add_node("monitor_applications", monitor_applications_node)
    graph.add_node("modify_jd", modify_jd_node)
    graph.add_node("repost_jd", repost_jd_node)
    graph.add_node("wait_48_hours", wait_48_hours_node)
    graph.add_node("escalate_sourcing_limit", escalate_sourcing_limit_node)
    graph.add_node("shortlist_handoff", shortlist_handoff_node)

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
    graph.add_edge("wait_7_days", "monitor_applications")
    graph.add_conditional_edges(
        "monitor_applications",
        route_after_monitoring,
        {
            "shortlist_handoff": "shortlist_handoff",
            "modify_jd": "modify_jd",
            "escalate_sourcing_limit": "escalate_sourcing_limit",
        },
    )
    graph.add_edge("modify_jd", "repost_jd")
    graph.add_edge("repost_jd", "wait_48_hours")
    graph.add_edge("wait_48_hours", "monitor_applications")
    graph.add_edge("escalate_sourcing_limit", END)
    graph.add_edge("shortlist_handoff", END)

    return graph.compile(checkpointer=checkpointer)
