"use client";

import { useState } from "react";
import { X, Sparkles } from "lucide-react";

const SAMPLE_DEFAULTS = {
  title: "Agentic AI Engineer",
  department: "AI Engineering",
  seniority: "Mid",
  location: "Bengaluru / Remote",
  work_mode: "Hybrid",
  must_have_skills: "Python, FastAPI, LangGraph, PostgreSQL",
  nice_to_have_skills: "pgvector, Docker",
  salary_min: 90000,
  salary_max: 125000,
  hiring_manager_email: "manager@company.local",
  min_qualified_applicants: 2,
  notes: "Build stateful multi-agent hiring workflows with human-in-the-loop safety.",
};

export default function NewRequestModal({ open, onClose, onSubmit, busy }) {
  const [form, setForm] = useState(SAMPLE_DEFAULTS);
  const [error, setError] = useState("");

  if (!open) return null;

  const updateField = (key, value) => setForm((prev) => ({ ...prev, [key]: value }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    const mustHave = form.must_have_skills
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const niceToHave = form.nice_to_have_skills
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    if (mustHave.length === 0) {
      setError("Enter at least one must-have skill.");
      return;
    }
    if (Number(form.salary_max) < Number(form.salary_min)) {
      setError("Salary max must be greater than or equal to salary min.");
      return;
    }

    try {
      await onSubmit({
        title: form.title,
        department: form.department,
        seniority: form.seniority,
        location: form.location,
        work_mode: form.work_mode,
        must_have_skills: mustHave,
        nice_to_have_skills: niceToHave,
        salary_min: Number(form.salary_min),
        salary_max: Number(form.salary_max),
        hiring_manager_email: form.hiring_manager_email,
        min_qualified_applicants: Number(form.min_qualified_applicants),
        notes: form.notes,
      });
      onClose();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
      <div className="bg-white border border-slate-200 rounded-xl w-full max-w-2xl max-h-[90vh] overflow-y-auto shadow-xl">
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
          <div className="flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-indigo-600" />
            <h2 className="text-base font-semibold text-slate-900">Start New Hiring Workflow</h2>
          </div>
          <button onClick={onClose} className="p-1 rounded-md text-slate-500 hover:bg-slate-100">
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-sm">
          {error && (
            <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-xs">
              {error}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-xs font-medium text-slate-600">Role Title</span>
              <input
                required
                value={form.title}
                onChange={(e) => updateField("title", e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
              />
            </label>
            <label className="space-y-1">
              <span className="text-xs font-medium text-slate-600">Department</span>
              <input
                required
                value={form.department}
                onChange={(e) => updateField("department", e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
              />
            </label>
            <label className="space-y-1">
              <span className="text-xs font-medium text-slate-600">Seniority</span>
              <select
                value={form.seniority}
                onChange={(e) => updateField("seniority", e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white"
              >
                <option>Junior</option>
                <option>Mid</option>
                <option>Senior</option>
                <option>Lead</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-xs font-medium text-slate-600">Work Mode</span>
              <select
                value={form.work_mode}
                onChange={(e) => updateField("work_mode", e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white"
              >
                <option>Hybrid</option>
                <option>Remote</option>
                <option>Onsite</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-xs font-medium text-slate-600">Location</span>
              <input
                value={form.location}
                onChange={(e) => updateField("location", e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
              />
            </label>
            <label className="space-y-1">
              <span className="text-xs font-medium text-slate-600">Target Qualified Applicants</span>
              <input
                type="number"
                min={1}
                max={50}
                value={form.min_qualified_applicants}
                onChange={(e) => updateField("min_qualified_applicants", e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
              />
            </label>
            <label className="space-y-1">
              <span className="text-xs font-medium text-slate-600">Salary Min</span>
              <input
                type="number"
                min={1000}
                value={form.salary_min}
                onChange={(e) => updateField("salary_min", e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
              />
            </label>
            <label className="space-y-1">
              <span className="text-xs font-medium text-slate-600">Salary Max</span>
              <input
                type="number"
                min={1000}
                value={form.salary_max}
                onChange={(e) => updateField("salary_max", e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
              />
            </label>
          </div>

          <label className="block space-y-1">
            <span className="text-xs font-medium text-slate-600">Must-Have Skills (comma-separated)</span>
            <input
              required
              value={form.must_have_skills}
              onChange={(e) => updateField("must_have_skills", e.target.value)}
              className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
            />
          </label>

          <label className="block space-y-1">
            <span className="text-xs font-medium text-slate-600">Nice-to-Have Skills (comma-separated)</span>
            <input
              value={form.nice_to_have_skills}
              onChange={(e) => updateField("nice_to_have_skills", e.target.value)}
              className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
            />
          </label>

          <label className="block space-y-1">
            <span className="text-xs font-medium text-slate-600">Hiring Manager Notes</span>
            <textarea
              rows={2}
              value={form.notes}
              onChange={(e) => updateField("notes", e.target.value)}
              className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
            />
          </label>

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-200">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg border border-slate-300 text-slate-700 text-xs font-medium hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="px-4 py-2 rounded-lg bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700 disabled:opacity-50"
            >
              {busy ? "AI Drafting JD..." : "Launch Workflow & Draft JD"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
