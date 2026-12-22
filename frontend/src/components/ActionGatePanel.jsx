"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle,
  XCircle,
  FastForward,
  UserCheck,
  UserX,
  FileSignature,
  DollarSign,
  ShieldAlert,
  Sparkles,
} from "lucide-react";

export default function ActionGatePanel({
  requisition,
  workflow,
  busy,
  onJdApproval,
  onFastForward,
  onInterviewDecision,
  onOfferResponse,
  onRenegotiateApproval,
  onSwitchToPortal,
}) {
  const interrupt = workflow?.pending_interrupt;
  const gate = interrupt?.gate || null;
  const status = requisition?.status;

  const [feedback, setFeedback] = useState("");
  const [counterSalary, setCounterSalary] = useState("");
  const [finalSalary, setFinalSalary] = useState("");
  const [finalBonus, setFinalBonus] = useState("10");

  useEffect(() => {
    setFeedback("");
    if (gate === "offer_response") {
      const base = Number(interrupt?.offer_terms?.salary || 100000);
      setCounterSalary(String(base + 12000));
    }
    if (gate === "renegotiate_approval") {
      setFinalSalary(String(interrupt?.recommended_salary || ""));
      setFinalBonus(String(interrupt?.recommended_bonus_pct ?? 10));
    }
  }, [gate, requisition?.req_id, interrupt]);

  if (!requisition) return null;

  if (!interrupt) {
    if (status === "HIRED_ONBOARDING") {
      return (
        <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-4 flex items-start gap-3">
          <CheckCircle className="w-5 h-5 text-emerald-600 mt-0.5 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-emerald-950">Hire Completed &amp; Onboarding Triggered</h3>
            <p className="text-xs text-emerald-800 mt-1">
              Welcome packet, IT provisioning tasks, and compliance audit trail are saved in PostgreSQL. Check the Agent Trace &amp; Inbox tab.
            </p>
          </div>
        </div>
      );
    }
    if (status === "ESCALATED") {
      return (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 flex items-start gap-3">
          <ShieldAlert className="w-5 h-5 text-amber-600 mt-0.5 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-amber-950">Escalated to HR Operations</h3>
            <p className="text-xs text-amber-800 mt-1">
              The workflow hit a bounded loop guardrail (max 3 JD revisions or modifications) and escalated safely.
            </p>
          </div>
        </div>
      );
    }
    if (status === "CLOSED") {
      return (
        <div className="bg-rose-50 border border-rose-200 rounded-xl p-4 flex items-start gap-3">
          <XCircle className="w-5 h-5 text-rose-600 mt-0.5 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-rose-950">Requisition Closed</h3>
            <p className="text-xs text-rose-800 mt-1">
              Workflow terminated cleanly (cancelled, shortlist exhausted, or offer negotiation ended).
            </p>
          </div>
        </div>
      );
    }
    return null;
  }

  if (gate === "jd_approval") {
    const jd = interrupt.jd_draft || {};
    return (
      <div className="bg-amber-50/70 border border-amber-300 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-amber-700" />
            <h3 className="text-sm font-semibold text-slate-900">
              HITL Gate: Approve JD v{interrupt.jd_version} ({jd.title})
            </h3>
          </div>
          <span className="text-xs font-medium px-2 py-0.5 rounded bg-amber-100 text-amber-800">
            Revision {interrupt.jd_version} of {interrupt.max_revisions}
          </span>
        </div>

        <p className="text-xs text-slate-700 leading-relaxed bg-white border border-amber-200 rounded-lg p-3">
          {jd.summary}
        </p>

        <textarea
          rows={2}
          placeholder="Optional approval note or required revision feedback..."
          value={feedback}
          onChange={(e) => setFeedback(e.target.value)}
          className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs bg-white"
        />

        <div className="flex flex-wrap items-center gap-2">
          <button
            disabled={busy}
            onClick={() => onJdApproval({ approved: true, feedback: feedback || "Approved to post", cancel: false })}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50"
          >
            <CheckCircle className="w-4 h-4" />
            Approve &amp; Post JD
          </button>
          <button
            disabled={busy}
            onClick={() =>
              onJdApproval({
                approved: false,
                feedback: feedback || "Clarify required skills and hybrid expectations",
                cancel: false,
              })
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700 disabled:opacity-50"
          >
            Reject &amp; Revise
          </button>
          <button
            disabled={busy}
            onClick={() => onJdApproval({ approved: false, feedback: feedback || "Requisition cancelled", cancel: true })}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-rose-300 bg-white text-rose-700 text-xs font-semibold hover:bg-rose-50 disabled:opacity-50"
          >
            Cancel Request
          </button>
        </div>
      </div>
    );
  }

  if (gate === "wait_7_days" || gate === "wait_48_hours") {
    const is7d = gate === "wait_7_days";
    return (
      <div className="bg-sky-50 border border-sky-300 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">
            Durable Timer Active: {is7d ? "Wait 7 Days (Initial Sourcing)" : "Wait 48 Hours (Post-JD Modification)"}
          </h3>
          <span className="text-xs font-mono px-2 py-0.5 rounded bg-sky-100 text-sky-900">
            resume_at: {interrupt.resume_at}
          </span>
        </div>
        <p className="text-xs text-slate-700">
          Submit test candidate resumes in the <strong>Candidate Portal</strong> tab first, then fast-forward this timer to trigger the Sourcing &amp; Triage AI Agent.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onSwitchToPortal}
            className="px-3.5 py-2 rounded-lg border border-sky-300 bg-white text-sky-800 text-xs font-semibold hover:bg-sky-100"
          >
            Open Candidate Portal
          </button>
          <button
            disabled={busy}
            onClick={onFastForward}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-sky-600 text-white text-xs font-semibold hover:bg-sky-700 disabled:opacity-50"
          >
            <FastForward className="w-4 h-4" />
            {busy ? "Running Triage Agent..." : `Fast-Forward ${is7d ? "7 Days" : "48 Hours"}`}
          </button>
        </div>
      </div>
    );
  }

  if (gate === "interview_decision") {
    return (
      <div className="bg-indigo-50 border border-indigo-300 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">
            HITL Gate: Interview Panel Decision — {interrupt.candidate_name}
          </h3>
          <div className="flex items-center gap-2 text-xs">
            <span className="px-2 py-0.5 rounded bg-indigo-100 text-indigo-900 font-semibold">
              Rubric Score: {interrupt.rubric_score}/100
            </span>
            <span className="px-2 py-0.5 rounded bg-white border border-indigo-200 text-slate-700">
              Runner-ups queued: {interrupt.remaining_shortlisted}
            </span>
          </div>
        </div>
        <p className="text-xs text-slate-600">
          Scheduled slot (UTC): <span className="font-mono">{interrupt.interview_slot}</span>
        </p>
        <textarea
          rows={2}
          placeholder="Interview rubric feedback..."
          value={feedback}
          onChange={(e) => setFeedback(e.target.value)}
          className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs bg-white"
        />
        <div className="flex flex-wrap items-center gap-2">
          <button
            disabled={busy}
            onClick={() =>
              onInterviewDecision({
                selected: true,
                feedback: feedback || "Strong technical architecture and clear communication.",
              })
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50"
          >
            <UserCheck className="w-4 h-4" />
            Select Candidate &amp; Draft Offer
          </button>
          <button
            disabled={busy}
            onClick={() =>
              onInterviewDecision({
                selected: false,
                feedback: feedback || "Did not meet depth threshold in system design.",
              })
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700 disabled:opacity-50"
          >
            <UserX className="w-4 h-4" />
            Reject (Send Regret &amp; Advance)
          </button>
        </div>
      </div>
    );
  }

  if (gate === "offer_response") {
    const terms = interrupt.offer_terms || {};
    const canRenegotiate = (interrupt.negotiation_rounds_used ?? 0) < (interrupt.max_negotiation_rounds ?? 2);
    return (
      <div className="bg-violet-50 border border-violet-300 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FileSignature className="w-4 h-4 text-violet-700" />
            <h3 className="text-sm font-semibold text-slate-900">
              Candidate e-Sign Gate: Offer Round #{interrupt.offer_round}
            </h3>
          </div>
          <span className="text-xs font-medium px-2 py-0.5 rounded bg-violet-100 text-violet-900">
            Renegotiations used: {interrupt.negotiation_rounds_used}/{interrupt.max_negotiation_rounds}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs bg-white border border-violet-200 rounded-lg p-3">
          <div>
            <span className="text-slate-500 block">Offered Base Salary</span>
            <span className="font-semibold text-slate-900 text-sm">${Number(terms.salary || 0).toLocaleString()}</span>
          </div>
          <div>
            <span className="text-slate-500 block">Target Bonus</span>
            <span className="font-semibold text-slate-900 text-sm">{terms.bonus_pct ?? 10}%</span>
          </div>
          <div>
            <span className="text-slate-500 block">Proposed Start Date</span>
            <span className="font-semibold text-slate-900 text-sm">{terms.start_date}</span>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <label className="text-xs space-y-1">
            <span className="text-slate-600 font-medium">Counter-Offer Salary (if renegotiating)</span>
            <input
              type="number"
              value={counterSalary}
              onChange={(e) => setCounterSalary(e.target.value)}
              className="w-full px-3 py-1.5 border border-slate-300 rounded-lg bg-white text-xs"
            />
          </label>
          <label className="text-xs space-y-1">
            <span className="text-slate-600 font-medium">Candidate Notes</span>
            <input
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              placeholder="Optional note from candidate..."
              className="w-full px-3 py-1.5 border border-slate-300 rounded-lg bg-white text-xs"
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            disabled={busy}
            onClick={() => onOfferResponse({ response: "accepted", notes: feedback || "Accepted offer!" })}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50"
          >
            <CheckCircle className="w-4 h-4" />
            Accept Offer &amp; Onboard
          </button>
          <button
            disabled={busy}
            onClick={() =>
              onOfferResponse({
                response: "renegotiate",
                counter_salary: Number(counterSalary) || undefined,
                notes: feedback || "Requesting compensation adjustment",
              })
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700 disabled:opacity-50"
          >
            <DollarSign className="w-4 h-4" />
            {canRenegotiate ? "Renegotiate Counter-Offer" : "Renegotiate (Hits Cap -> Close)"}
          </button>
          <button
            disabled={busy}
            onClick={() => onOfferResponse({ response: "declined", notes: feedback || "Declined offer" })}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-rose-300 bg-white text-rose-700 text-xs font-semibold hover:bg-rose-50 disabled:opacity-50"
          >
            Decline Offer
          </button>
        </div>
      </div>
    );
  }

  if (gate === "renegotiate_approval") {
    return (
      <div className="bg-amber-50 border border-amber-300 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">
            HITL Gate: HR Compensation Review
          </h3>
          <span className="text-xs font-medium px-2 py-0.5 rounded bg-amber-100 text-amber-900">
            Band: ${Number(interrupt.salary_min || 0).toLocaleString()} – ${Number(interrupt.salary_max || 0).toLocaleString()}
          </span>
        </div>

        <div className="text-xs bg-white border border-amber-200 rounded-lg p-3 space-y-1">
          <div>
            <strong>Candidate Requested:</strong> ${Number(interrupt.candidate_counter_salary || 0).toLocaleString()}
          </div>
          <div>
            <strong>AI Comp Advisor Recommendation:</strong> ${Number(interrupt.recommended_salary || 0).toLocaleString()} + {interrupt.recommended_bonus_pct}% bonus
          </div>
          <p className="text-slate-600 pt-1">{interrupt.rationale}</p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <label className="text-xs space-y-1">
            <span className="text-slate-600 font-medium">Final Salary (clamped to band)</span>
            <input
              type="number"
              value={finalSalary}
              onChange={(e) => setFinalSalary(e.target.value)}
              className="w-full px-3 py-1.5 border border-slate-300 rounded-lg bg-white text-xs"
            />
          </label>
          <label className="text-xs space-y-1">
            <span className="text-slate-600 font-medium">Final Bonus %</span>
            <input
              type="number"
              step="0.5"
              value={finalBonus}
              onChange={(e) => setFinalBonus(e.target.value)}
              className="w-full px-3 py-1.5 border border-slate-300 rounded-lg bg-white text-xs"
            />
          </label>
          <label className="text-xs space-y-1">
            <span className="text-slate-600 font-medium">HR Note</span>
            <input
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              placeholder="Approval rationale..."
              className="w-full px-3 py-1.5 border border-slate-300 rounded-lg bg-white text-xs"
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            disabled={busy}
            onClick={() =>
              onRenegotiateApproval({
                approved: true,
                final_salary: Number(finalSalary) || undefined,
                final_bonus_pct: Number(finalBonus),
                notes: feedback || "Approved counter-offer within band",
                cancel: false,
              })
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50"
          >
            <CheckCircle className="w-4 h-4" />
            Approve &amp; Send Revised Offer
          </button>
          <button
            disabled={busy}
            onClick={() =>
              onRenegotiateApproval({
                approved: false,
                notes: feedback || "Cannot meet counter-offer",
                cancel: true,
              })
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-rose-300 bg-white text-rose-700 text-xs font-semibold hover:bg-rose-50 disabled:opacity-50"
          >
            Decline Counter &amp; Close
          </button>
        </div>
      </div>
    );
  }

  return null;
}
