"""JD Strategist AI Agent backed by pgvector RAG and EEO compliance checks."""

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from app.guardrails.pii import detect_biased_jd_terms
from app.llm import invoke_structured
from app.models.hiring import AuditEntry, JDDraft
from app.tools.hiring_tools import HiringToolkit


class JDAgentOutput(BaseModel):
    """Structured LLM output for drafting or revising a Job Description."""

    title: str = Field(description="Clear, market-standard job title")
    summary: str = Field(description="2-4 sentence role overview explaining team impact")
    responsibilities: list[str] = Field(description="4-6 concrete responsibilities")
    must_have_skills: list[str] = Field(description="Essential technical and domain skills")
    nice_to_have_skills: list[str] = Field(description="Optional preferred skills")
    salary_band_text: str = Field(description="Transparent compensation range statement")
    inclusive_notes: str = Field(description="EEO / inclusive workplace statement")
    reasoning: str = Field(description="Brief explanation of how RAG context and feedback shaped this draft")


StructuredCaller = Callable[[type[JDAgentOutput], str, str], tuple[JDAgentOutput, str]]


def _default_llm_caller(
    schema: type[JDAgentOutput], system_prompt: str, user_prompt: str
) -> tuple[JDAgentOutput, str]:
    result, provider = invoke_structured(schema=schema, system_prompt=system_prompt, user_prompt=user_prompt)
    return result, provider


class JDStrategistAgent:
    """Drafts and revises inclusive, market-aligned JDs using RAG templates and policies."""

    def __init__(
        self,
        toolkit: HiringToolkit,
        llm_caller: StructuredCaller | None = None,
    ) -> None:
        self.toolkit = toolkit
        self.llm_caller = llm_caller or _default_llm_caller

    def _generate_jd(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        version: int,
        node_name: str,
        action_name: str,
        context_label: str,
        context_body: str,
        approval_status: str,
        feedback_record: str = "",
        previous_jd: dict[str, Any] | None = None,
    ) -> tuple[JDDraft, dict[str, Any]]:
        """Shared RAG-grounded JD generation helper for creation, revision, and optimization."""
        title = hiring_request.get("title", "Software Engineer")
        skills = ", ".join(hiring_request.get("must_have_skills", []))
        query = f"{title} {hiring_request.get('seniority', '')} {skills}"

        templates = self.toolkit.search_hr_knowledge(query, category="jd_template", limit=2)
        bands = self.toolkit.search_hr_knowledge(query, category="salary_band", limit=1)
        policies = self.toolkit.search_hr_knowledge("EEO inclusive hiring", category="policy", limit=1)

        rag_context = "\n\n".join(
            f"[{doc['category']}] {doc['title']}: {doc['content']}"
            for doc in (templates + bands + policies)
        )

        system_prompt = (
            "You are the JD Strategist AI Agent in an enterprise hiring workflow. "
            "Draft clear, accurate, inclusive job descriptions grounded in the company's HR templates, "
            "compensation bands, and EEO compliance policy. Never include biased or exclusionary buzzwords "
            "(such as rockstar, ninja, guru, digital native, or gendered phrasing)."
        )

        extra_block = ""
        if context_body:
            extra_block = (
                f"\n\n{context_label}:\n{context_body}\n"
                f"PRIOR DRAFT SUMMARY:\n{(previous_jd or {}).get('summary', '')}\n"
                "Address every point clearly without exceeding the approved salary band."
            )

        user_prompt = (
            f"HIRING REQUEST:\n"
            f"- Title: {title}\n"
            f"- Department: {hiring_request.get('department', 'Engineering')}\n"
            f"- Seniority: {hiring_request.get('seniority', 'Mid')}\n"
            f"- Location / Mode: {hiring_request.get('location', 'Hybrid')} ({hiring_request.get('work_mode', 'Hybrid')})\n"
            f"- Must-have skills: {hiring_request.get('must_have_skills', [])}\n"
            f"- Nice-to-have skills: {hiring_request.get('nice_to_have_skills', [])}\n"
            f"- Approved salary range: {hiring_request.get('salary_min')} - {hiring_request.get('salary_max')}\n"
            f"- Manager notes: {hiring_request.get('notes', '')}\n"
            f"{extra_block}\n\n"
            f"INTERNAL HR KNOWLEDGE (RAG):\n{rag_context}"
        )

        output, provider = self.llm_caller(JDAgentOutput, system_prompt, user_prompt)

        combined_text = " ".join(
            [output.title, output.summary, *output.responsibilities, output.inclusive_notes]
        )
        flagged = detect_biased_jd_terms(combined_text)
        sanitized_summary = output.summary
        if flagged:
            for term in flagged:
                sanitized_summary = sanitized_summary.replace(term, "skilled").replace(term.title(), "Skilled")

        draft = JDDraft(
            version=version,
            title=output.title,
            summary=sanitized_summary,
            responsibilities=output.responsibilities,
            must_have_skills=output.must_have_skills,
            nice_to_have_skills=output.nice_to_have_skills,
            salary_band_text=output.salary_band_text,
            inclusive_notes=output.inclusive_notes,
        )

        self.toolkit.repo.add_jd_version(
            req_id=req_id,
            version=version,
            jd_json=draft.model_dump(),
            approval_status=approval_status,
            feedback=feedback_record,
        )
        self.toolkit.repo.add_audit_log(
            req_id,
            AuditEntry(
                node=node_name,
                actor=f"agent:jd_strategist ({provider})",
                action=action_name,
                details={
                    "version": version,
                    "rag_docs_used": [d["doc_id"] for d in (templates + bands + policies)],
                    "flagged_terms_sanitized": flagged,
                    "reasoning": output.reasoning,
                },
            ),
        )
        return draft, {"provider": provider, "reasoning": output.reasoning, "flagged_terms": flagged}

    def create_or_revise_jd(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        version: int,
        feedback: str | None = None,
        previous_jd: dict[str, Any] | None = None,
    ) -> tuple[JDDraft, dict[str, Any]]:
        """Retrieve HR RAG context, generate a compliant JD draft, and audit the decision."""
        return self._generate_jd(
            req_id=req_id,
            hiring_request=hiring_request,
            version=version,
            node_name="create_jd",
            action_name="revised_jd" if feedback else "created_jd",
            context_label="REVISION FEEDBACK FROM HIRING MANAGER",
            context_body=feedback or "",
            approval_status="pending",
            feedback_record=feedback or "",
            previous_jd=previous_jd,
        )

    def modify_jd_from_funnel(
        self,
        req_id: str,
        hiring_request: dict[str, Any],
        version: int,
        previous_jd: dict[str, Any],
        bottleneck_reason: str,
        recommended_modifications: str,
    ) -> tuple[JDDraft, dict[str, Any]]:
        """Modify an underperforming JD based on Sourcing & Triage funnel diagnostics."""
        diagnosis_summary = (
            f"Funnel bottleneck: {bottleneck_reason}\n"
            f"Recommended changes: {recommended_modifications}"
        )
        return self._generate_jd(
            req_id=req_id,
            hiring_request=hiring_request,
            version=version,
            node_name="modify_jd",
            action_name="modified_jd_for_sourcing",
            context_label="SOURCING FUNNEL DIAGNOSTICS",
            context_body=diagnosis_summary,
            approval_status="auto_modified",
            feedback_record=diagnosis_summary,
            previous_jd=previous_jd,
        )
