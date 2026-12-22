"use client";

import { useState } from "react";
import { Send, ShieldCheck, Globe } from "lucide-react";

const PRESETS = [
  {
    label: "Load Strong Candidate",
    name: "Asha Kulkarni",
    email: "asha.private@example.com",
    phone: "9876543210",
    years_experience: 5,
    resume_text:
      "Asha Kulkarni (asha.private@example.com, 9876543210). 5 years building Python, FastAPI, LangGraph multi-agent workflows, and PostgreSQL pgvector RAG pipelines in production.",
  },
  {
    label: "Load Runner-up Candidate",
    name: "Kabir Sen",
    email: "kabir.private@example.com",
    phone: "9988776655",
    years_experience: 4,
    resume_text:
      "Kabir Sen (kabir.private@example.com). 4 years experience developing Python, FastAPI, LangGraph agents, PostgreSQL schemas, and Dockerized deployments.",
  },
  {
    label: "Load Weak Candidate",
    name: "Rohan Das",
    email: "rohan.private@example.com",
    phone: "9123456789",
    years_experience: 1,
    resume_text:
      "Rohan Das (rohan.private@example.com). 1 year experience in manual spreadsheet data entry and general office administration.",
  },
];

export default function JobPortalTab({ requisition, busy, onApply }) {
  const [form, setForm] = useState(PRESETS[0]);
  const [receipt, setReceipt] = useState(null);
  const [error, setError] = useState("");

  const jd = requisition?.current_jd_json;
  const postingUrls = requisition?.posting_urls || [];

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      const res = await onApply({
        name: form.name,
        email: form.email,
        phone: form.phone,
        years_experience: Number(form.years_experience),
        resume_text: form.resume_text,
      });
      setReceipt(res);
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
        <div className="flex items-center justify-between gap-2 pb-2 border-b border-slate-100">
          <div className="flex items-center gap-2">
            <Globe className="w-4 h-4 text-indigo-600" />
            <h3 className="text-sm font-semibold text-slate-900">Public Job Posting View</h3>
          </div>
          {jd && (
            <span className="text-xs px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 font-medium">
              JD v{jd.version}
            </span>
          )}
        </div>

        {!jd ? (
          <p className="text-xs text-slate-500">No JD draft generated yet.</p>
        ) : (
          <div className="space-y-2.5 text-xs text-slate-700">
            <div className="text-base font-semibold text-slate-900">{jd.title}</div>
            <p className="leading-relaxed">{jd.summary}</p>
            <div>
              <div className="font-semibold text-slate-900 mb-1">Must-Have Skills</div>
              <div className="flex flex-wrap gap-1.5">
                {(jd.must_have_skills || []).map((s, i) => (
                  <span key={i} className="px-2 py-0.5 rounded bg-slate-100 text-slate-800">
                    {s}
                  </span>
                ))}
              </div>
            </div>
            <div>
              <div className="font-semibold text-slate-900 mb-1">Nice-to-Have Skills</div>
              <div className="flex flex-wrap gap-1.5">
                {(jd.nice_to_have_skills || []).map((s, i) => (
                  <span key={i} className="px-2 py-0.5 rounded bg-slate-50 border border-slate-200 text-slate-600">
                    {s}
                  </span>
                ))}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
              <span className="font-semibold text-slate-800">Compensation:</span> {jd.salary_band_text}
            </div>
            {postingUrls.length > 0 && (
              <div className="space-y-1">
                <div className="font-semibold text-slate-800">Active Job Board URLs</div>
                {postingUrls.map((u, idx) => (
                  <div key={idx} className="font-mono text-xs text-indigo-600 truncate">
                    {u}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100">
          <h3 className="text-sm font-semibold text-slate-900">Apply as Candidate (Simulated Portal)</h3>
          <div className="flex flex-wrap gap-1">
            {PRESETS.map((p, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => {
                  setForm(p);
                  setReceipt(null);
                }}
                className="px-2 py-1 rounded border border-slate-200 bg-slate-50 text-xs text-slate-700 hover:bg-slate-100"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          {error && (
            <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-rose-700">{error}</div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <label className="space-y-1">
              <span className="font-medium text-slate-600">Full Name</span>
              <input
                required
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-600">Email</span>
              <input
                required
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-600">Phone</span>
              <input
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-600">Years Experience</span>
              <input
                type="number"
                step="0.5"
                min={0}
                value={form.years_experience}
                onChange={(e) => setForm({ ...form, years_experience: e.target.value })}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </label>
          </div>

          <label className="block space-y-1">
            <span className="font-medium text-slate-600">Resume Text (include PII to see redaction!)</span>
            <textarea
              required
              rows={4}
              value={form.resume_text}
              onChange={(e) => setForm({ ...form, resume_text: e.target.value })}
              className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
            />
          </label>

          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700 disabled:opacity-50"
          >
            <Send className="w-3.5 h-3.5" />
            {busy ? "Submitting..." : "Submit Application"}
          </button>
        </form>

        {receipt && (
          <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 space-y-1.5 text-xs">
            <div className="flex items-center gap-1.5 font-semibold text-emerald-900">
              <ShieldCheck className="w-4 h-4 text-emerald-600" />
              Submitted ({receipt.candidate_id}) — Automatic PII Redaction Preview
            </div>
            <p className="font-mono text-emerald-800 bg-white/80 p-2 rounded border border-emerald-100 break-words">
              {receipt.redacted_resume_preview}
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
