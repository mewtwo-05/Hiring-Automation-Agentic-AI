"""Sourcing & Triage AI Agent: evaluates PII-redacted applicants and diagnoses funnel gaps."""

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from app.llm import invoke_structured
from app.models.hiring import AuditEntry, CandidateStage, FunnelDiagnostics
from app.tools.hiring_tools import HiringToolkit

MAX_JD_MODIFICATIONS = 3
QUALIFIED_SCORE_THRESHOLD = 70


class CandidateRubricOutput(BaseModel):
    """Structured rubric evaluation of one PII-redacted resume."""

    rubric_score: int = Field(ge=0, le=100, description="Overall rubric score 0-100")
    matched_skills: list[str] = Field(description="Required or preferred skills clearly evidenced")
    missing_skills: list[str] = Field(description="Important JD skills not demonstrated")
    reasoning: str = Field(description="Concise 1-2 sentence score justification")


class FunnelDiagnosisOutput(BaseModel):
    """Agent diagnosis when qualified applicants fall below the target threshold."""

    bottleneck_reason: str = Field(description="Root cause of low qualified applicant volume")
    recommended_modifications: str = Field(
        description="Specific JD adjustments (title clarity, skill tiers, comp visibility) to improve funnel"
    )


GenericStructuredCaller = Callable[[type[Any], str, str], tuple[Any, str]]


def _default_llm_caller(schema: type[Any], system_prompt: str, user_prompt: str) -> tuple[Any, str]:
    result, provider = invoke_structured(schema=schema, system_prompt=system_prompt, user_prompt=user_prompt)
    return result, provider


class SourcingTriageAgent:
    """Monitors incoming applications, scores redacted resumes, and evaluates pool sufficiency."""

    def __init__(
        self,
        toolkit: HiringToolkit,
        llm_caller: GenericStructuredCaller | None = None,
    ) -> None:
        self.toolkit = toolkit
        self.llm_caller = llm_caller or _default_llm_caller

    def evaluate_pool(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        current_jd: dict[str, Any],
        modify_count: int = 0,
    ) -> tuple[FunnelDiagnostics, dict[str, Any]]:
        """Score unscored candidates using PII-redacted resumes and evaluate threshold."""
        rubric_docs = self.toolkit.search_hr_knowledge("resume screening rubric", category="rubric", limit=1)
        rubric_text = rubric_docs[0]["content"] if rubric_docs else "Score 0-100; >= 70 qualifies."

        candidates = self.toolkit.repo.list_candidates(req_id)
        newly_scored: list[str] = []
        last_provider = "system"

        score_system_prompt = (
            "You are the Sourcing & Triage AI Agent. Evaluate candidate resumes strictly on skills, "
            "experience, and project impact using the company rubric. Resumes are PII-redacted; "
            "ignore placeholders like [REDACTED_NAME] or [REDACTED_EMAIL]."
        )

        for cand in candidates:
            if cand.rubric_score is not None:
                continue
            score_user_prompt = (
                f"RUBRIC:\n{rubric_text}\n\n"
                f"JOB DESCRIPTION:\n"
                f"- Title: {current_jd.get('title', hiring_request.get('title'))}\n"
                f"- Must-have skills: {current_jd.get('must_have_skills', hiring_request.get('must_have_skills', []))}\n"
                f"- Nice-to-have skills: {current_jd.get('nice_to_have_skills', hiring_request.get('nice_to_have_skills', []))}\n\n"
                f"PII-REDACTED RESUME (years_experience={cand.years_experience}):\n{cand.redacted_resume}"
            )
            scored, provider = self.llm_caller(CandidateRubricOutput, score_system_prompt, score_user_prompt)
            last_provider = provider
            self.toolkit.repo.update_candidate(
                cand.candidate_id,
                rubric_score=scored.rubric_score,
                screening_reasoning=scored.reasoning,
                stage=CandidateStage.SCREENED,
            )
            newly_scored.append(cand.candidate_id)

        funnel = self.toolkit.get_funnel_metrics(req_id)
        min_qualified = int(hiring_request.get("min_qualified_applicants", 3))
        qualified = int(funnel["qualified_applicants"])
        enough = qualified >= min_qualified

        recommended_modifications = ""
        if enough:
            bottleneck = "Qualified applicant threshold met; ready to shortlist."
            action = "shortlist"
        else:
            diag_system = (
                "You are the Sourcing & Triage AI Agent diagnosing why a job posting has too few "
                "qualified applicants. Recommend concrete, realistic JD refinements."
            )
            diag_user = (
                f"ROLE: {current_jd.get('title', hiring_request.get('title'))}\n"
                f"MUST-HAVE SKILLS: {current_jd.get('must_have_skills', [])}\n"
                f"TARGET QUALIFIED APPLICANTS: {min_qualified}\n"
                f"FUNNEL METRICS: {funnel}\n"
                f"PRIOR JD MODIFICATIONS USED: {modify_count}/{MAX_JD_MODIFICATIONS}"
            )
            diag, provider = self.llm_caller(FunnelDiagnosisOutput, diag_system, diag_user)
            last_provider = provider
            bottleneck = diag.bottleneck_reason
            recommended_modifications = diag.recommended_modifications
            action = "escalate" if modify_count >= MAX_JD_MODIFICATIONS else "modify_jd"

        diagnostics = FunnelDiagnostics(
            views=funnel["views"],
            clicks=funnel["clicks"],
            total_applicants=funnel["total_applicants"],
            qualified_applicants=qualified,
            avg_rubric_score=funnel["avg_rubric_score"],
            enough_qualified=enough,
            bottleneck_reason=bottleneck,
            recommended_action=action,  # type: ignore[arg-type]
        )

        self.toolkit.repo.add_audit_log(
            req_id,
            AuditEntry(
                node="monitor_applications",
                actor=f"agent:sourcing_triage ({last_provider})",
                action="evaluated_applicant_pool",
                details={
                    "newly_scored_candidates": newly_scored,
                    "qualified_applicants": qualified,
                    "min_qualified": min_qualified,
                    "enough_qualified": enough,
                    "recommended_action": action,
                    "bottleneck_reason": bottleneck,
                    "recommended_modifications": recommended_modifications,
                },
            ),
        )
        return diagnostics, {
            "provider": last_provider,
            "recommended_modifications": recommended_modifications,
            "newly_scored": newly_scored,
        }
