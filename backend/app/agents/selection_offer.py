"""Phase 4 AI Agents: Screening/Shortlist, Interview Coordinator, Comms, Offer & Onboarding."""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel, Field

from app.llm import invoke_structured
from app.models.hiring import AuditEntry, CandidateRecord, CandidateStage, OfferTerms
from app.tools.hiring_tools import HiringToolkit

MAX_NEGOTIATION_ROUNDS = 2


class ShortlistFocus(BaseModel):
    """Per-candidate shortlist ranking justification and interview topics."""

    candidate_id: str
    focus_topics: list[str] = Field(description="2-3 technical or role areas to probe in interview")
    rationale: str = Field(description="Short justification for ranking position")


class ShortlistPlanOutput(BaseModel):
    """Ranked shortlist generated from PII-redacted screening scores."""

    ranked_candidates: list[ShortlistFocus]
    summary: str


class InterviewScheduleOutput(BaseModel):
    """Personalized interview invite and interviewer preparation brief."""

    invite_subject: str
    invite_body: str
    interviewer_brief: str


class RegretEmailOutput(BaseModel):
    """Respectful, constructive post-interview regret email."""

    subject: str
    body: str
    reasoning: str


class OfferDraftOutput(BaseModel):
    """Structured offer package parameters and offer letter copy."""

    proposed_salary: int
    bonus_pct: float = Field(ge=0.0, le=25.0)
    start_date: str
    offer_letter_subject: str
    offer_letter_body: str
    reasoning: str


class RenegotiationProposalOutput(BaseModel):
    """Agent recommendation for candidate counter-offer within approved band."""

    recommended_salary: int
    recommended_bonus_pct: float = Field(ge=0.0, le=25.0)
    strategy_rationale: str
    hr_summary: str


class OnboardingPlanOutput(BaseModel):
    """Welcome communication and provisioning checklist for hired candidate."""

    welcome_subject: str
    welcome_body: str
    it_provisioning_tasks: list[str]
    first_week_checklist: list[str]


GenericStructuredCaller = Callable[[type[Any], str, str], tuple[Any, str]]


def _default_llm_caller(schema: type[Any], system_prompt: str, user_prompt: str) -> tuple[Any, str]:
    result, provider = invoke_structured(schema=schema, system_prompt=system_prompt, user_prompt=user_prompt)
    return result, provider


def _clamp_salary(salary: int, salary_min: int, salary_max: int) -> int:
    return max(salary_min, min(salary, salary_max))


class SelectionOfferAgent:
    """Executes Phase 4 cognitive tasks across screening, scheduling, offers, and onboarding."""

    def __init__(
        self,
        toolkit: HiringToolkit,
        llm_caller: GenericStructuredCaller | None = None,
    ) -> None:
        self.toolkit = toolkit
        self.llm_caller = llm_caller or _default_llm_caller

    def rank_shortlist(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        qualified_candidates: list[CandidateRecord],
    ) -> tuple[list[str], dict[str, Any]]:
        """Rank qualified candidates using PII-redacted summaries and mark non-qualified rejected."""
        all_candidates = self.toolkit.repo.list_candidates(req_id)
        qualified_ids = {c.candidate_id for c in qualified_candidates}

        for cand in all_candidates:
            if cand.candidate_id not in qualified_ids and cand.stage == CandidateStage.SCREENED:
                self.toolkit.repo.update_candidate(cand.candidate_id, stage=CandidateStage.REJECTED)
                self.toolkit.send_notification(
                    req_id=req_id,
                    recipient=cand.email,
                    subject=f"Application Update: {hiring_request.get('title', 'Role')}",
                    body=(
                        f"Hi {cand.name},\n\nThank you for applying. At this stage we are moving forward "
                        "with other candidates whose experience aligns more closely with our core criteria."
                    ),
                    channel="email",
                    candidate_id=cand.candidate_id,
                )

        if not qualified_candidates:
            return [], {"provider": "system", "summary": "No qualified candidates to shortlist."}

        candidate_lines = "\n".join(
            f"- {c.candidate_id}: score={c.rubric_score}, years={c.years_experience}, "
            f"notes={c.screening_reasoning}"
            for c in sorted(qualified_candidates, key=lambda x: x.rubric_score or 0, reverse=True)
        )
        system_prompt = (
            "You are the Screening AI Agent. Order qualified candidates strongest-first and identify "
            "2-3 focused interview topics for each based strictly on score and rubric notes."
        )
        user_prompt = (
            f"ROLE: {hiring_request.get('title')} ({hiring_request.get('seniority')})\n"
            f"MUST-HAVE SKILLS: {hiring_request.get('must_have_skills', [])}\n"
            f"QUALIFIED CANDIDATES (PII-MASKED):\n{candidate_lines}"
        )
        plan, provider = self.llm_caller(ShortlistPlanOutput, system_prompt, user_prompt)

        ordered_ids: list[str] = []
        seen: set[str] = set()
        for item in plan.ranked_candidates:
            if item.candidate_id in qualified_ids and item.candidate_id not in seen:
                ordered_ids.append(item.candidate_id)
                seen.add(item.candidate_id)

        for cand in sorted(qualified_candidates, key=lambda x: x.rubric_score or 0, reverse=True):
            if cand.candidate_id not in seen:
                ordered_ids.append(cand.candidate_id)

        for cid in ordered_ids:
            self.toolkit.repo.update_candidate(cid, stage=CandidateStage.SHORTLISTED)

        self.toolkit.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="shortlist",
                actor=f"agent:screening ({provider})",
                action="ranked_shortlist",
                details={"shortlisted_queue": ordered_ids, "summary": plan.summary},
            ),
        )
        return ordered_ids, {"provider": provider, "summary": plan.summary}

    def schedule_candidate_interview(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        candidate: CandidateRecord,
        jd_draft: dict[str, Any],
    ) -> str:
        """Pick an available weekday interview slot and dispatch invite + panel brief."""
        slots = self.toolkit.find_available_interview_slots()
        chosen_slot = slots[0]

        system_prompt = (
            "You are the Interview Coordinator AI Agent. Draft a clear candidate interview invitation "
            "and a concise interviewer prep brief based on the screening notes."
        )
        user_prompt = (
            f"ROLE: {jd_draft.get('title', hiring_request.get('title'))}\n"
            f"CANDIDATE: {candidate.name} (rubric_score={candidate.rubric_score})\n"
            f"SCREENING NOTES: {candidate.screening_reasoning}\n"
            f"SELECTED SLOT (UTC): {chosen_slot}"
        )
        sched, provider = self.llm_caller(InterviewScheduleOutput, system_prompt, user_prompt)

        self.toolkit.repo.update_candidate(
            candidate.candidate_id,
            stage=CandidateStage.INTERVIEW_SCHEDULED,
            interview_slot=chosen_slot,
        )
        self.toolkit.send_notification(
            req_id=req_id,
            recipient=candidate.email,
            subject=sched.invite_subject,
            body=sched.invite_body,
            channel="email",
            candidate_id=candidate.candidate_id,
        )
        manager_email = hiring_request.get("hiring_manager_email", "manager@company.local")
        self.toolkit.send_notification(
            req_id=req_id,
            recipient=manager_email,
            subject=f"[Interview Brief] {candidate.name} @ {chosen_slot}",
            body=sched.interviewer_brief,
            channel="slack",
            candidate_id=candidate.candidate_id,
        )
        self.toolkit.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="schedule_interview",
                actor=f"agent:coordinator ({provider})",
                action="scheduled_interview",
                details={"candidate_id": candidate.candidate_id, "slot": chosen_slot},
            ),
        )
        return chosen_slot

    def send_personalized_regret(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        candidate: CandidateRecord,
    ) -> None:
        """Send respectful post-interview regret email and mark candidate REJECTED."""
        system_prompt = (
            "You are the Candidate Communications AI Agent. Write a respectful, appreciative, "
            "professional post-interview regret email without making legally risky promises."
        )
        user_prompt = (
            f"ROLE: {hiring_request.get('title')}\n"
            f"CANDIDATE NAME: {candidate.name}\n"
            f"INTERVIEW FEEDBACK SUMMARY: {candidate.interview_feedback or 'Strong competition for this role.'}"
        )
        regret, provider = self.llm_caller(RegretEmailOutput, system_prompt, user_prompt)

        self.toolkit.repo.update_candidate(candidate.candidate_id, stage=CandidateStage.REJECTED)
        self.toolkit.send_notification(
            req_id=req_id,
            recipient=candidate.email,
            subject=regret.subject,
            body=regret.body,
            channel="email",
            candidate_id=candidate.candidate_id,
        )
        self.toolkit.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="regret_email",
                actor=f"agent:comms ({provider})",
                action="sent_post_interview_regret",
                details={"candidate_id": candidate.candidate_id, "reasoning": regret.reasoning},
            ),
        )

    def draft_and_send_offer(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        candidate: CandidateRecord,
        offer_round: int,
        approved_terms: dict[str, Any] | None = None,
    ) -> OfferTerms:
        """Generate a band-compliant offer letter and dispatch via e-Sign channel."""
        salary_min = int(hiring_request.get("salary_min", 60000))
        salary_max = int(hiring_request.get("salary_max", 120000))
        bands = self.toolkit.search_hr_knowledge(
            f"{hiring_request.get('title')} compensation band", category="salary_band", limit=1
        )
        band_context = bands[0]["content"] if bands else f"Approved range: {salary_min}-{salary_max}"
        default_start = (datetime.now(timezone.utc) + timedelta(days=21)).strftime("%Y-%m-%d")

        system_prompt = (
            "You are the Offer & Compensation AI Agent. Draft a clear offer package and letter. "
            "Target the band midpoint on initial offers and respect approved negotiation ceilings."
        )
        terms_hint = (
            f"HR-APPROVED REVISED TERMS: {approved_terms}"
            if approved_terms
            else f"INITIAL OFFER: target midpoint around {(salary_min + salary_max) // 2}"
        )
        user_prompt = (
            f"ROLE: {hiring_request.get('title')} ({hiring_request.get('seniority')})\n"
            f"CANDIDATE: {candidate.name}\n"
            f"APPROVED SALARY BAND: {salary_min} - {salary_max}\n"
            f"DEFAULT START DATE: {default_start}\n"
            f"OFFER ROUND: {offer_round}\n"
            f"{terms_hint}\n"
            f"COMP POLICY (RAG): {band_context}"
        )
        draft, provider = self.llm_caller(OfferDraftOutput, system_prompt, user_prompt)

        target_salary = (
            int(approved_terms["salary"])
            if approved_terms and "salary" in approved_terms
            else draft.proposed_salary
        )
        clamped_salary = _clamp_salary(target_salary, salary_min, salary_max)
        bonus_pct = (
            float(approved_terms["bonus_pct"])
            if approved_terms and "bonus_pct" in approved_terms
            else float(draft.bonus_pct)
        )
        bonus_pct = max(0.0, min(bonus_pct, 25.0))

        offer = OfferTerms(
            salary=clamped_salary,
            bonus_pct=bonus_pct,
            start_date=draft.start_date or default_start,
            notes=draft.reasoning,
            round_number=offer_round,
        )

        self.toolkit.repo.update_candidate(
            candidate.candidate_id,
            stage=CandidateStage.OFFER_SENT,
            offer_salary=offer.salary,
            offer_round=offer_round,
        )
        self.toolkit.send_notification(
            req_id=req_id,
            recipient=candidate.email,
            subject=draft.offer_letter_subject,
            body=(
                f"{draft.offer_letter_body}\n\n"
                f"Base Salary: {offer.salary} | Target Bonus: {offer.bonus_pct}% | Start Date: {offer.start_date}"
            ),
            channel="esign",
            candidate_id=candidate.candidate_id,
        )
        self.toolkit.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="send_offer",
                actor=f"agent:offer ({provider})",
                action="sent_offer_letter",
                details={
                    "candidate_id": candidate.candidate_id,
                    "offer_round": offer_round,
                    "salary": offer.salary,
                    "bonus_pct": offer.bonus_pct,
                },
            ),
        )
        return offer

    def propose_renegotiation(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        candidate: CandidateRecord,
        current_offer: dict[str, Any],
        counter_salary: int | None,
        counter_notes: str,
    ) -> dict[str, Any]:
        """Analyze counter-offer against approved comp band and prepare HR approval options."""
        salary_min = int(hiring_request.get("salary_min", 60000))
        salary_max = int(hiring_request.get("salary_max", 120000))
        bands = self.toolkit.search_hr_knowledge("compensation negotiation", category="salary_band", limit=1)
        band_context = bands[0]["content"] if bands else ""

        system_prompt = (
            "You are the Compensation Negotiation AI Advisor. Analyze the candidate's counter-offer "
            "against internal salary bands and recommend a sustainable counter-proposal for HR approval."
        )
        user_prompt = (
            f"ROLE: {hiring_request.get('title')}\n"
            f"CURRENT OFFER: {current_offer}\n"
            f"CANDIDATE COUNTER SALARY: {counter_salary}\n"
            f"CANDIDATE NOTES: {counter_notes}\n"
            f"APPROVED BAND: {salary_min} - {salary_max}\n"
            f"COMP POLICY (RAG): {band_context}"
        )
        proposal, provider = self.llm_caller(RenegotiationProposalOutput, system_prompt, user_prompt)
        recommended_salary = _clamp_salary(proposal.recommended_salary, salary_min, salary_max)
        recommended_bonus = max(0.0, min(float(proposal.recommended_bonus_pct), 25.0))

        self.toolkit.repo.update_candidate(candidate.candidate_id, stage=CandidateStage.RENEGOTIATING)
        self.toolkit.send_notification(
            req_id=req_id,
            recipient=hiring_request.get("hiring_manager_email", "manager@company.local"),
            subject=f"[Approval Needed] Counter-Offer Review for {candidate.name}",
            body=(
                f"Candidate counter: {counter_salary or 'See notes'} ({counter_notes}).\n"
                f"Agent recommends: salary={recommended_salary}, bonus={recommended_bonus}%.\n"
                f"Rationale: {proposal.strategy_rationale}"
            ),
            channel="slack",
            candidate_id=candidate.candidate_id,
        )
        self.toolkit.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="renegotiate",
                actor=f"agent:comp_advisor ({provider})",
                action="proposed_counter_offer",
                details={
                    "candidate_id": candidate.candidate_id,
                    "candidate_counter_salary": counter_salary,
                    "recommended_salary": recommended_salary,
                    "recommended_bonus_pct": recommended_bonus,
                    "rationale": proposal.strategy_rationale,
                },
            ),
        )
        return {
            "recommended_salary": recommended_salary,
            "recommended_bonus_pct": recommended_bonus,
            "strategy_rationale": proposal.strategy_rationale,
            "hr_summary": proposal.hr_summary,
        }

    def trigger_onboarding(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        hired_candidate: CandidateRecord,
        offer_terms: dict[str, Any],
    ) -> dict[str, Any]:
        """Trigger welcome packet, IT/HRIS provisioning, and close out remaining shortlist."""
        system_prompt = (
            "You are the Onboarding Coordinator AI Agent. Create an enthusiastic welcome email "
            "and structured IT/HRIS provisioning checklist."
        )
        user_prompt = (
            f"ROLE: {hiring_request.get('title')} ({hiring_request.get('department')})\n"
            f"NEW HIRE: {hired_candidate.name}\n"
            f"START DATE: {offer_terms.get('start_date')}\n"
            f"WORK MODE: {hiring_request.get('work_mode', 'Hybrid')}"
        )
        plan, provider = self.llm_caller(OnboardingPlanOutput, system_prompt, user_prompt)

        self.toolkit.repo.update_candidate(hired_candidate.candidate_id, stage=CandidateStage.HIRED)

        # Notify remaining un-rejected shortlist candidates politely so nobody is ghosted.
        for cand in self.toolkit.repo.list_candidates(req_id):
            if cand.candidate_id != hired_candidate.candidate_id and cand.stage in {
                CandidateStage.SHORTLISTED,
                CandidateStage.INTERVIEWED,
                CandidateStage.INTERVIEW_SCHEDULED,
            }:
                self.toolkit.repo.update_candidate(cand.candidate_id, stage=CandidateStage.REJECTED)
                self.toolkit.send_notification(
                    req_id=req_id,
                    recipient=cand.email,
                    subject=f"Update on {hiring_request.get('title')} Application",
                    body=(
                        f"Hi {cand.name},\n\nThank you for your interest in {hiring_request.get('title')}. "
                        "We have filled this position and will keep your profile in mind for future openings."
                    ),
                    channel="email",
                    candidate_id=cand.candidate_id,
                )

        self.toolkit.send_notification(
            req_id=req_id,
            recipient=hired_candidate.email,
            subject=plan.welcome_subject,
            body=plan.welcome_body,
            channel="email",
            candidate_id=hired_candidate.candidate_id,
        )
        self.toolkit.send_notification(
            req_id=req_id,
            recipient="it-hris-ops@company.local",
            subject=f"[Onboarding Provisioning] {hired_candidate.name} - {hiring_request.get('title')}",
            body=(
                "IT Tasks: " + "; ".join(plan.it_provisioning_tasks)
                + "\nWeek 1 Checklist: " + "; ".join(plan.first_week_checklist)
            ),
            channel="slack",
            candidate_id=hired_candidate.candidate_id,
        )
        self.toolkit.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="onboarding",
                actor=f"agent:onboarding ({provider})",
                action="triggered_onboarding",
                details={
                    "hired_candidate_id": hired_candidate.candidate_id,
                    "it_tasks": plan.it_provisioning_tasks,
                    "week1_checklist": plan.first_week_checklist,
                },
            ),
        )
        return plan.model_dump()
