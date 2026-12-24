"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Briefcase, ShieldCheck, Users, Sparkles } from "lucide-react";
import { homePathForRole, useAuth } from "@/context/AuthContext";

export default function HomePage() {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && user) {
      router.replace(homePathForRole(user.role));
    }
  }, [loading, user, router]);

  return (
    <main className="max-w-5xl mx-auto px-4 sm:px-6 py-12 space-y-8">
      <div className="bg-white border border-slate-200 rounded-2xl p-6 sm:p-10 text-center space-y-4 shadow-sm">
        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-indigo-50 text-indigo-700 text-xs font-semibold">
          <Sparkles className="w-3.5 h-3.5" />
          Stateful Human-in-the-Loop Agentic AI
        </div>
        <h1 className="text-2xl sm:text-3xl font-bold text-slate-900">
          Role-Secured Hiring Automation Platform
        </h1>
        <p className="text-sm text-slate-600 max-w-2xl mx-auto leading-relaxed">
          Multi-agent orchestration powered by LangGraph, FastAPI, PostgreSQL (pgvector), Gemini, and Groq—with separated workspaces for Candidates, Hiring Managers, and HR Operations.
        </p>
        <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
          <Link
            href="/jobs"
            className="px-5 py-2.5 rounded-lg bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700"
          >
            Browse Open Positions
          </Link>
          <Link
            href="/login"
            className="px-5 py-2.5 rounded-lg border border-slate-300 bg-white text-slate-800 text-xs font-semibold hover:bg-slate-50"
          >
            Sign In (Demo &amp; Role Access)
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
          <Briefcase className="w-5 h-5 text-sky-600" />
          <h2 className="text-sm font-semibold text-slate-900">Candidate Portal</h2>
          <p className="text-slate-600 leading-relaxed">
            View approved postings, submit PII-protected applications, track your status, and respond to offers securely.
          </p>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
          <Users className="w-5 h-5 text-indigo-600" />
          <h2 className="text-sm font-semibold text-slate-900">Hiring Manager Console</h2>
          <p className="text-slate-600 leading-relaxed">
            Submit headcount intake, review RAG-grounded JDs, and enter interview panel decisions for your owned requisitions.
          </p>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
          <ShieldCheck className="w-5 h-5 text-amber-600" />
          <h2 className="text-sm font-semibold text-slate-900">HR Ops &amp; Audit Console</h2>
          <p className="text-slate-600 leading-relaxed">
            Approve counter-offers within comp bands, resolve escalations, manage durable timers, and inspect full audit traces.
          </p>
        </div>
      </div>
    </main>
  );
}
