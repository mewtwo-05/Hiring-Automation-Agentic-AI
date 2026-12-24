"""LangGraph StateGraph implementing the full end-to-end stateful, HITL hiring workflow."""

from datetime import datetime, timedelta, timezone
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.jd_strategist import JDStrategistAgent
from app.agents.selection_offer import MAX_NEGOTIATION_ROUNDS, SelectionOfferAgent, _clamp_salary
from app.agents.sourcing_triage import (
    MAX_JD_MODIFICATIONS,
    QUALIFIED_SCORE_THRESHOLD,
    SourcingTriageAgent,
)
from app.db.repository import HiringRepository
from app.models.hiring import AuditEntry, CandidateStage, HiringGraphState, RequisitionStatus
from app.tools.hiring_tools import HiringToolkit

MAX_JD_REVISIONS = 3
TIMER_NODES = ("wait_7_days", "wait_48_hours")


def build_hiring_graph(
    repo: HiringRepository,
    toolkit: HiringToolkit,
    checkpointer: BaseCheckpointSaver[Any],
    jd_agent: JDStrategistAgent | None = None,
    sourcing_agent: SourcingTriageAgent | None = None,
    selection_agent: SelectionOfferAgent | None = None,
):
    """Compile the end-to-end hiring StateGraph across all 4 workflow phases."""
    jd_strategist = jd_agent or JDStrategistAgent(toolkit=toolkit)
    triage_agent = sourcing_agent or SourcingTriageAgent(toolkit=toolkit)
    selector = selection_agent or SelectionOfferAgent(toolkit=toolkit)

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
        timer_actor = (
            str(event.get("_actor")) if isinstance(event, dict) and event.get("_actor") else "system:durable_timer"
        )
        repo.update_requisition(
            req_id,
            status=RequisitionStatus.MONITORING.value,
            resume_at=None,
        )
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node=gate_name,
                actor=timer_actor,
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
            actor = str(decision.get("_actor") or "human:hiring_manager")
        else:
            cancelled = False
            approved = bool(decision)
            feedback = ""
            actor = "human:hiring_manager"

        if cancelled:
            repo.update_requisition(req_id, status=RequisitionStatus.CLOSED.value)
            repo.add_audit_log(
                req_id,
                AuditEntry(
                    node="jd_approval_gate",
                    actor=actor,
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
                actor=actor,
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

    def shortlist_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        candidates = repo.list_candidates(req_id)
        qualified = [
            c
            for c in candidates
            if c.stage == CandidateStage.SCREENED and (c.rubric_score or 0) >= QUALIFIED_SCORE_THRESHOLD
        ]
        ordered_ids, _ = selector.rank_shortlist(req_id, state["hiring_request"], qualified)
        repo.update_requisition(req_id, status=RequisitionStatus.SHORTLISTING.value)
        return {
            "shortlisted_queue": ordered_ids,
            "status": RequisitionStatus.SHORTLISTING.value,
        }

    def schedule_interview_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        queue = list(state.get("shortlisted_queue", []))
        active_id = queue[0]
        remaining = queue[1:]
        cand = repo.get_candidate(active_id)
        if not cand:
            raise ValueError(f"Shortlisted candidate '{active_id}' not found")

        slot = selector.schedule_candidate_interview(
            req_id=req_id,
            hiring_request=state["hiring_request"],
            candidate=cand,
            jd_draft=state.get("jd_draft") or {},
        )
        repo.update_requisition(req_id, status=RequisitionStatus.INTERVIEWING.value)
        return {
            "active_candidate_id": active_id,
            "shortlisted_queue": remaining,
            "interview_slot": slot,
            "interview_feedback": None,
            "selection_decision": None,
            "offer_terms": None,
            "offer_round": 0,
            "offer_response": None,
            "counter_salary": None,
            "counter_offer_notes": None,
            "renegotiate_approved": None,
            "status": RequisitionStatus.INTERVIEWING.value,
        }

    def conduct_interview_gate_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        active_id = state.get("active_candidate_id") or ""
        cand = repo.get_candidate(active_id)
        decision = interrupt(
            {
                "gate": "interview_decision",
                "req_id": req_id,
                "candidate_id": active_id,
                "candidate_name": cand.name if cand else "",
                "rubric_score": cand.rubric_score if cand else None,
                "interview_slot": state.get("interview_slot"),
                "remaining_shortlisted": len(state.get("shortlisted_queue", [])),
                "prompt": "Submit interview rubric feedback and select or reject candidate.",
            }
        )

        if isinstance(decision, dict):
            selected = bool(decision.get("selected", False))
            feedback = str(decision.get("feedback", "")).strip()
            actor = str(decision.get("_actor") or "human:interview_panel")
        else:
            selected = bool(decision)
            feedback = ""
            actor = "human:interview_panel"

        outcome = "selected" if selected else "rejected"
        repo.update_candidate(
            active_id,
            interview_feedback=feedback,
            interview_decision=outcome,
            stage=CandidateStage.SELECTED if selected else CandidateStage.INTERVIEWED,
        )
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="conduct_interview_gate",
                actor=actor,
                action=f"interview_{outcome}",
                details={"candidate_id": active_id, "feedback": feedback},
            ),
        )
        return {
            "selection_decision": outcome,
            "interview_feedback": {"feedback": feedback, "selected": selected},
        }

    def regret_email_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        active_id = state.get("active_candidate_id") or ""
        cand = repo.get_candidate(active_id)
        if cand:
            selector.send_personalized_regret(req_id, state["hiring_request"], cand)
        return {"active_candidate_id": None}

    def close_unfilled_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        repo.update_requisition(req_id, status=RequisitionStatus.CLOSED.value)
        toolkit.send_notification(
            req_id=req_id,
            recipient=state["hiring_request"].get("hiring_manager_email", "manager@company.local"),
            subject=f"[Closed - Unfilled] Shortlist Exhausted ({req_id})",
            body="All shortlisted candidates have been evaluated without a hire. Requisition closed.",
            channel="slack",
        )
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="close_unfilled",
                actor="system:orchestrator",
                action="closed_pool_exhausted",
                details={},
            ),
        )
        return {"status": RequisitionStatus.CLOSED.value}

    def send_offer_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        active_id = state.get("active_candidate_id") or ""
        cand = repo.get_candidate(active_id)
        if not cand:
            raise ValueError(f"Selected candidate '{active_id}' not found")

        next_round = int(state.get("offer_round", 0)) + 1
        approved_terms = state.get("offer_terms") if state.get("renegotiate_approved") else None
        offer = selector.draft_and_send_offer(
            req_id=req_id,
            hiring_request=state["hiring_request"],
            candidate=cand,
            offer_round=next_round,
            approved_terms=approved_terms,
        )
        repo.update_requisition(req_id, status=RequisitionStatus.OFFER_SENT.value)
        return {
            "offer_terms": offer.model_dump(),
            "offer_round": next_round,
            "offer_response": None,
            "renegotiate_approved": None,
            "status": RequisitionStatus.OFFER_SENT.value,
        }

    def offer_response_gate_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        active_id = state.get("active_candidate_id") or ""
        offer_round = int(state.get("offer_round", 1))
        decision = interrupt(
            {
                "gate": "offer_response",
                "req_id": req_id,
                "candidate_id": active_id,
                "offer_terms": state.get("offer_terms") or {},
                "offer_round": offer_round,
                "negotiation_rounds_used": max(0, offer_round - 1),
                "max_negotiation_rounds": MAX_NEGOTIATION_ROUNDS,
                "prompt": "Candidate response: accepted, renegotiate (with counter_salary), or declined.",
            }
        )

        if isinstance(decision, dict):
            response = str(decision.get("response", "declined")).lower()
            counter_salary = decision.get("counter_salary")
            notes = str(decision.get("notes", "")).strip()
            actor = str(decision.get("_actor") or f"candidate:{active_id}")
        else:
            response = "accepted" if decision else "declined"
            counter_salary = None
            notes = ""
            actor = f"candidate:{active_id}"

        if response not in {"accepted", "renegotiate", "declined"}:
            response = "declined"

        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="offer_response_gate",
                actor=actor,
                action=f"offer_{response}",
                details={"offer_round": offer_round, "counter_salary": counter_salary, "notes": notes},
            ),
        )
        return {
            "offer_response": response,
            "counter_salary": int(counter_salary) if counter_salary is not None else None,
            "counter_offer_notes": notes,
        }

    def renegotiate_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        active_id = state.get("active_candidate_id") or ""
        cand = repo.get_candidate(active_id)
        if not cand:
            raise ValueError(f"Candidate '{active_id}' not found")

        salary_min = int(state["hiring_request"].get("salary_min", 60000))
        salary_max = int(state["hiring_request"].get("salary_max", 120000))

        proposal = selector.propose_renegotiation(
            req_id=req_id,
            hiring_request=state["hiring_request"],
            candidate=cand,
            current_offer=state.get("offer_terms") or {},
            counter_salary=state.get("counter_salary"),
            counter_notes=state.get("counter_offer_notes") or "",
        )
        repo.update_requisition(req_id, status=RequisitionStatus.RENEGOTIATING.value)

        hr_decision = interrupt(
            {
                "gate": "renegotiate_approval",
                "req_id": req_id,
                "candidate_id": active_id,
                "offer_round": state.get("offer_round", 1),
                "candidate_counter_salary": state.get("counter_salary"),
                "recommended_salary": proposal["recommended_salary"],
                "recommended_bonus_pct": proposal["recommended_bonus_pct"],
                "salary_min": salary_min,
                "salary_max": salary_max,
                "rationale": proposal["strategy_rationale"],
                "prompt": "Approve or adjust counter-offer within band, or reject/cancel to close.",
            }
        )

        if isinstance(hr_decision, dict):
            cancelled = bool(hr_decision.get("cancel", False))
            approved = bool(hr_decision.get("approved", False)) and not cancelled
            raw_salary = hr_decision.get("final_salary")
            raw_bonus = hr_decision.get("final_bonus_pct")
            notes = str(hr_decision.get("notes", "")).strip()
            actor = str(hr_decision.get("_actor") or "human:hr_comp")
        else:
            approved = bool(hr_decision)
            raw_salary = None
            raw_bonus = None
            notes = ""
            actor = "human:hr_comp"

        if not approved:
            repo.add_audit_log(
                req_id,
                AuditEntry(
                    node="renegotiate",
                    actor=actor,
                    action="renegotiation_rejected",
                    details={"candidate_id": active_id, "notes": notes},
                ),
            )
            return {
                "renegotiate_approved": False,
                "status": RequisitionStatus.RENEGOTIATING.value,
            }

        final_salary = _clamp_salary(
            int(raw_salary) if raw_salary is not None else proposal["recommended_salary"],
            salary_min,
            salary_max,
        )
        final_bonus = (
            float(raw_bonus) if raw_bonus is not None else float(proposal["recommended_bonus_pct"])
        )
        final_bonus = max(0.0, min(final_bonus, 25.0))

        updated_terms = dict(state.get("offer_terms") or {})
        updated_terms["salary"] = final_salary
        updated_terms["bonus_pct"] = final_bonus

        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="renegotiate",
                actor=actor,
                action="approved_counter_offer",
                details={"final_salary": final_salary, "final_bonus_pct": final_bonus, "notes": notes},
            ),
        )
        return {
            "offer_terms": updated_terms,
            "renegotiate_approved": True,
            "status": RequisitionStatus.RENEGOTIATING.value,
        }

    def close_declined_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        active_id = state.get("active_candidate_id")
        if active_id:
            repo.update_candidate(active_id, stage=CandidateStage.WITHDRAWN)
        repo.update_requisition(req_id, status=RequisitionStatus.CLOSED.value)
        toolkit.send_notification(
            req_id=req_id,
            recipient=state["hiring_request"].get("hiring_manager_email", "manager@company.local"),
            subject=f"[Closed - Offer Declined] Requisition {req_id}",
            body="Candidate declined or negotiation cap reached without agreement. Requisition closed.",
            channel="slack",
            candidate_id=active_id,
        )
        repo.add_audit_log(
            req_id,
            AuditEntry(
                node="close_declined",
                actor="system:orchestrator",
                action="closed_offer_declined",
                details={"candidate_id": active_id, "offer_round": state.get("offer_round")},
            ),
        )
        return {"status": RequisitionStatus.CLOSED.value}

    def onboarding_node(state: HiringGraphState) -> dict[str, Any]:
        req_id = state["req_id"]
        active_id = state.get("active_candidate_id") or ""
        cand = repo.get_candidate(active_id)
        if not cand:
            raise ValueError(f"Hired candidate '{active_id}' not found")

        selector.trigger_onboarding(
            req_id=req_id,
            hiring_request=state["hiring_request"],
            hired_candidate=cand,
            offer_terms=state.get("offer_terms") or {},
        )
        repo.update_requisition(req_id, status=RequisitionStatus.HIRED_ONBOARDING.value)
        return {"status": RequisitionStatus.HIRED_ONBOARDING.value}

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
            return "shortlist"
        if int(state.get("modify_count", 0)) >= MAX_JD_MODIFICATIONS:
            return "escalate_sourcing_limit"
        return "modify_jd"

    def route_after_shortlist(state: HiringGraphState) -> str:
        return "schedule_interview" if state.get("shortlisted_queue") else "close_unfilled"

    def route_after_interview(state: HiringGraphState) -> str:
        return "send_offer" if state.get("selection_decision") == "selected" else "regret_email"

    def route_after_regret(state: HiringGraphState) -> str:
        return "schedule_interview" if state.get("shortlisted_queue") else "close_unfilled"

    def route_after_offer_response(state: HiringGraphState) -> str:
        resp = state.get("offer_response")
        if resp == "accepted":
            return "onboarding"
        if resp == "renegotiate" and int(state.get("offer_round", 1)) <= MAX_NEGOTIATION_ROUNDS:
            return "renegotiate"
        return "close_declined"

    def route_after_renegotiate(state: HiringGraphState) -> str:
        return "send_offer" if state.get("renegotiate_approved") else "close_declined"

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
    graph.add_node("shortlist", shortlist_node)
    graph.add_node("schedule_interview", schedule_interview_node)
    graph.add_node("conduct_interview_gate", conduct_interview_gate_node)
    graph.add_node("regret_email", regret_email_node)
    graph.add_node("close_unfilled", close_unfilled_node)
    graph.add_node("send_offer", send_offer_node)
    graph.add_node("offer_response_gate", offer_response_gate_node)
    graph.add_node("renegotiate", renegotiate_node)
    graph.add_node("close_declined", close_declined_node)
    graph.add_node("onboarding", onboarding_node)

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
            "shortlist": "shortlist",
            "modify_jd": "modify_jd",
            "escalate_sourcing_limit": "escalate_sourcing_limit",
        },
    )
    graph.add_edge("modify_jd", "repost_jd")
    graph.add_edge("repost_jd", "wait_48_hours")
    graph.add_edge("wait_48_hours", "monitor_applications")
    graph.add_edge("escalate_sourcing_limit", END)
    graph.add_conditional_edges(
        "shortlist",
        route_after_shortlist,
        {"schedule_interview": "schedule_interview", "close_unfilled": "close_unfilled"},
    )
    graph.add_edge("schedule_interview", "conduct_interview_gate")
    graph.add_conditional_edges(
        "conduct_interview_gate",
        route_after_interview,
        {"send_offer": "send_offer", "regret_email": "regret_email"},
    )
    graph.add_conditional_edges(
        "regret_email",
        route_after_regret,
        {"schedule_interview": "schedule_interview", "close_unfilled": "close_unfilled"},
    )
    graph.add_edge("close_unfilled", END)
    graph.add_edge("send_offer", "offer_response_gate")
    graph.add_conditional_edges(
        "offer_response_gate",
        route_after_offer_response,
        {"onboarding": "onboarding", "renegotiate": "renegotiate", "close_declined": "close_declined"},
    )
    graph.add_conditional_edges(
        "renegotiate",
        route_after_renegotiate,
        {"send_offer": "send_offer", "close_declined": "close_declined"},
    )
    graph.add_edge("close_declined", END)
    graph.add_edge("onboarding", END)

    return graph.compile(checkpointer=checkpointer)
