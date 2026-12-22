"""Workflow orchestration service managing LangGraph execution, HITL resume, and timers."""

from collections.abc import Callable
from contextlib import nullcontext
from typing import Any, TypeVar

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from app.agents.jd_strategist import JDStrategistAgent
from app.agents.sourcing_triage import SourcingTriageAgent
from app.db.repository import HiringRepository
from app.models.hiring import AuditEntry, HiringGraphState, HiringRequestInput
from app.tools.hiring_tools import HiringToolkit
from app.workflows.hiring_graph import TIMER_NODES, build_hiring_graph

T = TypeVar("T")


def _extract_interrupt_state(compiled_graph: Any, config: dict[str, Any]) -> dict[str, Any]:
    snapshot = compiled_graph.get_state(config)
    pending: list[Any] = []
    for task in snapshot.tasks or ():
        for intr in getattr(task, "interrupts", ()) or ():
            pending.append(intr.value)
    return {
        "next_nodes": list(snapshot.next or ()),
        "pending_interrupt": pending[0] if pending else None,
        "values": dict(snapshot.values or {}),
    }


class HiringWorkflowService:
    """Coordinates FastAPI requests with the durable LangGraph hiring workflow."""

    def __init__(
        self,
        repo: HiringRepository,
        database_url: str | None = None,
        checkpointer: BaseCheckpointSaver[Any] | None = None,
        jd_agent: JDStrategistAgent | None = None,
        sourcing_agent: SourcingTriageAgent | None = None,
    ) -> None:
        self.repo = repo
        self.database_url = database_url
        self.checkpointer = checkpointer
        self.toolkit = HiringToolkit(repo)
        self.jd_agent = jd_agent
        self.sourcing_agent = sourcing_agent

    def _run_with_graph(self, fn: Callable[[Any], T]) -> T:
        if self.checkpointer is not None:
            ctx = nullcontext(self.checkpointer)
        elif self.database_url:
            ctx = PostgresSaver.from_conn_string(self.database_url)
        else:
            raise RuntimeError("Either checkpointer or database_url must be configured.")

        with ctx as cp:
            compiled = build_hiring_graph(
                repo=self.repo,
                toolkit=self.toolkit,
                checkpointer=cp,
                jd_agent=self.jd_agent,
                sourcing_agent=self.sourcing_agent,
            )
            return fn(compiled)

    def start_workflow(self, payload: HiringRequestInput) -> dict[str, Any]:
        """Create a hiring requisition and run until the first HITL interrupt (JD approval)."""
        req = self.repo.create_requisition(payload)
        req_id = req["req_id"]
        thread_id = req["thread_id"]

        self.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="hiring_request",
                actor=f"human:{payload.hiring_manager_email}",
                action="created_requisition",
                details={"title": payload.title, "seniority": payload.seniority},
            ),
        )

        initial_state: HiringGraphState = {
            "req_id": req_id,
            "thread_id": thread_id,
            "status": req["status"],
            "hiring_request": payload.model_dump(),
            "jd_history": [],
            "jd_revision_count": 0,
            "modify_count": 0,
            "shortlisted_queue": [],
            "offer_round": 0,
            "audit_log": [],
        }
        config = {"configurable": {"thread_id": thread_id}}

        def _invoke(graph: Any) -> dict[str, Any]:
            graph.invoke(initial_state, config=config)
            return _extract_interrupt_state(graph, config)

        wf_state = self._run_with_graph(_invoke)
        return {
            "requisition": self.repo.get_requisition(req_id),
            "workflow": wf_state,
        }

    def submit_jd_approval(
        self,
        req_id: str,
        approved: bool,
        feedback: str = "",
        cancel: bool = False,
    ) -> dict[str, Any]:
        """Resume the JD Approved? HITL gate with manager decision."""
        req = self.repo.get_requisition(req_id)
        if not req:
            raise KeyError(f"Requisition '{req_id}' not found")

        config = {"configurable": {"thread_id": req["thread_id"]}}

        def _resume(graph: Any) -> dict[str, Any]:
            snapshot = graph.get_state(config)
            if "jd_approval_gate" not in (snapshot.next or ()):
                raise ValueError(
                    f"Requisition '{req_id}' is not paused at jd_approval_gate (next={snapshot.next})."
                )
            graph.invoke(
                Command(resume={"approved": approved, "feedback": feedback, "cancel": cancel}),
                config=config,
            )
            return _extract_interrupt_state(graph, config)

        wf_state = self._run_with_graph(_resume)
        return {
            "requisition": self.repo.get_requisition(req_id),
            "workflow": wf_state,
        }

    def fast_forward_timer(self, req_id: str) -> dict[str, Any]:
        """Simulate durable timer expiration (Wait 7 Days or Wait 48 Hours) for demos and tests."""
        req = self.repo.get_requisition(req_id)
        if not req:
            raise KeyError(f"Requisition '{req_id}' not found")

        config = {"configurable": {"thread_id": req["thread_id"]}}

        def _resume_timer(graph: Any) -> dict[str, Any]:
            snapshot = graph.get_state(config)
            next_nodes = set(snapshot.next or ())
            if not (next_nodes & set(TIMER_NODES)):
                raise ValueError(
                    f"Requisition '{req_id}' is not waiting on a timer (next={snapshot.next})."
                )
            graph.invoke(
                Command(resume={"action": "timer_expired", "fast_forwarded": True}),
                config=config,
            )
            return _extract_interrupt_state(graph, config)

        wf_state = self._run_with_graph(_resume_timer)
        return {
            "requisition": self.repo.get_requisition(req_id),
            "workflow": wf_state,
        }

    def get_workflow_snapshot(self, req_id: str) -> dict[str, Any]:
        """Return persisted requisition, live LangGraph checkpoint state, candidates, inbox, and audits."""
        req = self.repo.get_requisition(req_id)
        if not req:
            raise KeyError(f"Requisition '{req_id}' not found")

        config = {"configurable": {"thread_id": req["thread_id"]}}
        wf_state = self._run_with_graph(lambda graph: _extract_interrupt_state(graph, config))
        return {
            "requisition": req,
            "workflow": wf_state,
            "funnel_metrics": self.toolkit.get_funnel_metrics(req_id),
            "candidates": [c.model_dump(mode="json") for c in self.repo.list_candidates(req_id)],
            "inbox_messages": [m.model_dump(mode="json") for m in self.repo.list_inbox_messages(req_id)],
            "audit_logs": self.repo.list_audit_logs(req_id),
        }
