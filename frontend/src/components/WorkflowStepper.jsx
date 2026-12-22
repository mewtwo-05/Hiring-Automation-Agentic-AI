"use client";

import { CheckCircle2, Clock, AlertTriangle, XCircle, CircleDot } from "lucide-react";

const STAGES = [
  { key: "jd", label: "Create & Approve JD", statuses: ["INIT", "JD_DRAFTING", "WAITING_JD_APPROVAL"] },
  { key: "post", label: "Post & Wait 7d", statuses: ["POSTED", "WAITING_SOURCING"] },
  { key: "monitor", label: "Monitor & Modify JD", statuses: ["MONITORING", "MODIFYING_JD"] },
  { key: "interview", label: "Shortlist & Interview", statuses: ["SHORTLISTING", "SCHEDULING", "INTERVIEWING"] },
  { key: "offer", label: "Offer & Renegotiate", statuses: ["OFFER_SENT", "RENEGOTIATING"] },
  { key: "done", label: "Onboarding / Closed", statuses: ["HIRED_ONBOARDING", "CLOSED", "ESCALATED"] },
];

function getStageIndex(status, gate) {
  if (gate === "jd_approval") return 0;
  if (gate === "wait_7_days") return 1;
  if (gate === "wait_48_hours") return 2;
  if (gate === "interview_decision") return 3;
  if (gate === "offer_response" || gate === "renegotiate_approval") return 4;
  const idx = STAGES.findIndex((s) => s.statuses.includes(status));
  return idx >= 0 ? idx : 0;
}

export default function WorkflowStepper({ requisition, workflow }) {
  const status = requisition?.status || "INIT";
  const gate = workflow?.pending_interrupt?.gate || null;
  const activeIdx = getStageIndex(status, gate);
  const isTerminal = ["HIRED_ONBOARDING", "CLOSED", "ESCALATED"].includes(status);

  return (
    <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          LangGraph Workflow Stage
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
          <span className="px-2 py-0.5 rounded bg-slate-100 font-medium">
            JD Revisions: {requisition?.jd_revision_count ?? 0}/3
          </span>
          <span className="px-2 py-0.5 rounded bg-slate-100 font-medium">
            JD Optimizations: {requisition?.modify_count ?? 0}/3
          </span>
          <span className="px-2 py-0.5 rounded bg-slate-100 font-medium">
            Offer Round: {workflow?.values?.offer_round ?? 0}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
        {STAGES.map((stage, idx) => {
          const completed = idx < activeIdx || (isTerminal && idx === activeIdx && status === "HIRED_ONBOARDING");
          const current = idx === activeIdx && !completed;
          let icon = <span className="w-4 h-4 rounded-full border-2 border-slate-300 inline-block" />;
          let boxStyle = "border-slate-200 bg-slate-50 text-slate-500";

          if (completed) {
            icon = <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />;
            boxStyle = "border-emerald-200 bg-emerald-50 text-emerald-900";
          } else if (current) {
            if (status === "ESCALATED") {
              icon = <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />;
              boxStyle = "border-amber-300 bg-amber-50 text-amber-900";
            } else if (status === "CLOSED") {
              icon = <XCircle className="w-4 h-4 text-rose-600 shrink-0" />;
              boxStyle = "border-rose-300 bg-rose-50 text-rose-900";
            } else if (gate === "wait_7_days" || gate === "wait_48_hours") {
              icon = <Clock className="w-4 h-4 text-sky-600 shrink-0" />;
              boxStyle = "border-sky-300 bg-sky-50 text-sky-900";
            } else {
              icon = <CircleDot className="w-4 h-4 text-indigo-600 shrink-0" />;
              boxStyle = "border-indigo-300 bg-indigo-50 text-indigo-900";
            }
          }

          return (
            <div key={stage.key} className={`border rounded-lg px-2.5 py-2 flex items-center gap-2 text-xs font-medium ${boxStyle}`}>
              {icon}
              <span className="leading-tight">{stage.label}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
