"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Globe, Send, ShieldCheck, Briefcase } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

const RESUME_PRESETS = [
  {
    label: "Strong Match",
    years_experience: 5,
    resume_text:
      "5 years building Python, FastAPI, LangGraph multi-agent workflows, and PostgreSQL pgvector RAG pipelines in production. Contact: +91 9876543210.",
  },
  {
    label: "Mid Match",
    years_experience: 3.5,
    resume_text:
      "3.5 years developing Python, FastAPI REST APIs, PostgreSQL databases, and Docker deployments.",
  },
  {
    label: "Non-Tech / Weak",
    years_experience: 1,
    resume_text:
      "1 year experience in manual spreadsheet data entry and office administration.",
  },
];

export default function JobsPage() {
  const { user } = useAuth();
  const [jobs, setJobs] = useState([]);
  const [selectedJob, setSelectedJob] = useState(null);
  const [phone, setPhone] = useState("9876543210");
  const [yearsExp, setYearsExp] = useState(5);
  const [resumeText, setResumeText] = useState(RESUME_PRESETS[0].resume_text);
  const [receipt, setReceipt] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadJobs = useCallback(async () => {
    try {
      const list = await api.listPublicJobs();
      setJobs(list);
      if (list.length > 0 && !selectedJob) {
        setSelectedJob(list[0]);
      }
    } catch (err) {
      setError(err.message);
    }
  }, [selectedJob]);

  useEffect(() => {
    loadJobs();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleApply = async (e) => {
    e.preventDefault();
    if (!selectedJob) return;
    setBusy(true);
    setError("");
    setReceipt(null);
    try {
      const res = await api.applyCandidate(selectedJob.req_id, {
        name: user.full_name,
        email: user.email,
        phone,
        years_experience: Number(yearsExp),
        resume_text: `${user.full_name} (${user.email}). ${resumeText}`,
      });
      setReceipt(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-slate-900">Open Positions</h1>
          <p className="text-xs text-slate-500">
            Approved job postings currently accepting candidate applications.
          </p>
        </div>
        {user?.role === "CANDIDATE" && (
          <Link
            href="/my-applications"
            className="px-3.5 py-2 rounded-lg border border-indigo-200 bg-indigo-50 text-indigo-700 text-xs font-semibold hover:bg-indigo-100"
          >
            Track My Applications
          </Link>
        )}
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
          {error}
        </div>
      )}

      {jobs.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-xl p-10 text-center space-y-2">
          <Briefcase className="w-7 h-7 text-slate-400 mx-auto" />
          <div className="text-sm font-semibold text-slate-900">No Open Jobs Published Yet</div>
          <p className="text-xs text-slate-500">
            A Hiring Manager must submit a request and approve its JD before it appears on Careers.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Job List */}
          <div className="lg:col-span-4 space-y-2">
            {jobs.map((job) => {
              const active = selectedJob?.req_id === job.req_id;
              return (
                <button
                  key={job.req_id}
                  onClick={() => {
                    setSelectedJob(job);
                    setReceipt(null);
                  }}
                  className={`w-full text-left p-4 rounded-xl border transition space-y-1.5 ${
                    active
                      ? "border-indigo-400 bg-indigo-50/60 shadow-sm"
                      : "border-slate-200 bg-white hover:bg-slate-50"
                  }`}
                >
                  <div className="text-sm font-semibold text-slate-900">{job.jd?.title || job.title}</div>
                  <div className="text-xs text-slate-600">
                    {job.department} · {job.seniority} · {job.work_mode || job.location}
                  </div>
                  <div className="text-xs font-mono text-slate-500">{job.req_id}</div>
                </button>
              );
            })}
          </div>

          {/* Selected Job + Apply */}
          {selectedJob && (
            <div className="lg:col-span-8 space-y-4">
              <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100">
                  <div className="flex items-center gap-2">
                    <Globe className="w-4 h-4 text-indigo-600" />
                    <h2 className="text-base font-bold text-slate-900">
                      {selectedJob.jd?.title || selectedJob.title}
                    </h2>
                  </div>
                  <span className="px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 font-medium">
                    JD v{selectedJob.jd?.version || 1}
                  </span>
                </div>

                <p className="text-slate-700 text-sm leading-relaxed">{selectedJob.jd?.summary}</p>

                <div>
                  <div className="font-semibold text-slate-900 mb-1">Responsibilities</div>
                  <ul className="list-disc pl-5 space-y-1 text-slate-700">
                    {(selectedJob.jd?.responsibilities || []).map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>

                <div>
                  <div className="font-semibold text-slate-900 mb-1">Must-Have Skills</div>
                  <div className="flex flex-wrap gap-1.5">
                    {(selectedJob.jd?.must_have_skills || []).map((s, i) => (
                      <span key={i} className="px-2 py-0.5 rounded bg-slate-100 text-slate-800">
                        {s}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <strong>Compensation:</strong> {selectedJob.jd?.salary_band_text}
                </div>
              </div>

              {/* Apply Form */}
              <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
                <h3 className="text-sm font-semibold text-slate-900">Submit Application</h3>

                {!user ? (
                  <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 flex flex-wrap items-center justify-between gap-3">
                    <span className="text-slate-700">
                      Sign in or register as a <strong>Candidate</strong> to apply and track offers.
                    </span>
                    <div className="flex gap-2">
                      <Link
                        href="/login?next=/jobs"
                        className="px-3.5 py-2 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700"
                      >
                        Sign In to Apply
                      </Link>
                      <Link
                        href="/register"
                        className="px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-slate-700 font-semibold hover:bg-slate-50"
                      >
                        Register
                      </Link>
                    </div>
                  </div>
                ) : user.role !== "CANDIDATE" ? (
                  <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-800">
                    Signed in as <strong>{user.role}</strong>. Switch to a <strong>CANDIDATE</strong> account to submit applications.
                  </div>
                ) : (
                  <form onSubmit={handleApply} className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-slate-600">
                        Applying as <strong>{user.full_name}</strong> ({user.email})
                      </span>
                      <div className="flex flex-wrap gap-1">
                        {RESUME_PRESETS.map((p, idx) => (
                          <button
                            key={idx}
                            type="button"
                            onClick={() => {
                              setYearsExp(p.years_experience);
                              setResumeText(p.resume_text);
                            }}
                            className="px-2 py-1 rounded border border-slate-200 bg-slate-50 hover:bg-slate-100"
                          >
                            Preset: {p.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      <label className="space-y-1">
                        <span className="font-medium text-slate-600">Phone</span>
                        <input
                          value={phone}
                          onChange={(e) => setPhone(e.target.value)}
                          className="w-full px-3 py-1.5 border border-slate-300 rounded-lg"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="font-medium text-slate-600">Years Experience</span>
                        <input
                          type="number"
                          step="0.5"
                          min={0}
                          value={yearsExp}
                          onChange={(e) => setYearsExp(e.target.value)}
                          className="w-full px-3 py-1.5 border border-slate-300 rounded-lg"
                        />
                      </label>
                    </div>

                    <label className="block space-y-1">
                      <span className="font-medium text-slate-600">Resume / Experience Summary</span>
                      <textarea
                        required
                        rows={4}
                        value={resumeText}
                        onChange={(e) => setResumeText(e.target.value)}
                        className="w-full px-3 py-2 border border-slate-300 rounded-lg"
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
                )}

                {receipt && (
                  <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-900">
                        <ShieldCheck className="w-4 h-4 text-emerald-600" />
                        Applied ({receipt.candidate_id}) — PII Masked Before AI Screening
                      </span>
                      <Link href="/my-applications" className="text-indigo-700 font-semibold hover:underline">
                        View My Applications →
                      </Link>
                    </div>
                    <p className="font-mono text-emerald-800 bg-white p-2 rounded border border-emerald-100 break-words">
                      {receipt.redacted_resume_preview}
                    </p>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </main>
  );
}
