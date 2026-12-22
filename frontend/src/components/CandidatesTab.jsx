"use client";

const STAGE_COLORS = {
  APPLIED: "bg-slate-100 text-slate-700",
  SCREENED: "bg-sky-100 text-sky-800",
  SHORTLISTED: "bg-indigo-100 text-indigo-800",
  INTERVIEW_SCHEDULED: "bg-amber-100 text-amber-800",
  INTERVIEWED: "bg-purple-100 text-purple-800",
  SELECTED: "bg-emerald-100 text-emerald-800",
  OFFER_SENT: "bg-violet-100 text-violet-800",
  RENEGOTIATING: "bg-amber-100 text-amber-800",
  HIRED: "bg-emerald-600 text-white",
  REJECTED: "bg-rose-100 text-rose-800",
  WITHDRAWN: "bg-slate-200 text-slate-700",
};

export default function CandidatesTab({ candidates = [] }) {
  if (candidates.length === 0) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-6 text-center text-xs text-slate-500">
        No candidates have applied yet. Switch to the <strong>Candidate Portal</strong> tab to submit applications.
      </div>
    );
  }

  return (
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase">
            <tr>
              <th className="px-4 py-3">Candidate</th>
              <th className="px-4 py-3">Exp</th>
              <th className="px-4 py-3">Score</th>
              <th className="px-4 py-3">Stage</th>
              <th className="px-4 py-3">Interview / Offer</th>
              <th className="px-4 py-3">AI Screening Reasoning</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {candidates.map((c) => (
              <tr key={c.candidate_id} className="hover:bg-slate-50/60 align-top">
                <td className="px-4 py-3">
                  <div className="font-semibold text-slate-900">{c.name}</div>
                  <div className="text-slate-500 font-mono">{c.candidate_id}</div>
                </td>
                <td className="px-4 py-3 whitespace-nowrap text-slate-700">{c.years_experience} yrs</td>
                <td className="px-4 py-3 whitespace-nowrap font-semibold text-slate-900">
                  {c.rubric_score !== null && c.rubric_score !== undefined ? `${c.rubric_score}/100` : "Pending"}
                </td>
                <td className="px-4 py-3 whitespace-nowrap">
                  <span className={`px-2 py-0.5 rounded-full font-semibold ${STAGE_COLORS[c.stage] || "bg-slate-100"}`}>
                    {c.stage}
                  </span>
                </td>
                <td className="px-4 py-3 text-slate-600 space-y-0.5">
                  {c.interview_slot && <div className="font-mono">{c.interview_slot}</div>}
                  {c.offer_salary && (
                    <div className="font-semibold text-slate-800">
                      Offer: ${Number(c.offer_salary).toLocaleString()} (R{c.offer_round})
                    </div>
                  )}
                  {!c.interview_slot && !c.offer_salary && <span>—</span>}
                </td>
                <td className="px-4 py-3 text-slate-600 max-w-md">
                  {c.screening_reasoning || "Awaiting Sourcing & Triage evaluation."}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
