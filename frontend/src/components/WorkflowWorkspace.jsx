"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Plus, RefreshCw, Database, Cpu, Search, ExternalLink } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import WorkflowStepper from "@/components/WorkflowStepper";
import NewRequestModal from "@/components/NewRequestModal";
import ActionGatePanel from "@/components/ActionGatePanel";
import CandidatesTab from "@/components/CandidatesTab";
import ObservabilityTab from "@/components/ObservabilityTab";

export default function WorkflowWorkspace({ mode = "manager", initialReqId = null }) {
  const { user } = useAuth();
  const isHr = user?.role === "HR_ADMIN";

  const [health, setHealth] = useState(null);
  const [llmStatus, setLlmStatus] = useState(null);
  const [requisitions, setRequisitions] = useState([]);
  const [selectedId, setSelectedId] = useState(initialReqId);
  const [detail, setDetail] = useState(null);
  const [activeTab, setActiveTab] = useState("overview");
  const [modalOpen, setModalOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [ragQuery, setRagQuery] = useState("Agentic AI Python salary band");
  const [ragResults, setRagResults] = useState([]);

  const loadSnapshot = useCallback(async (reqId) => {
    if (!reqId) {
      setDetail(null);
      return;
    }
    try {
      const snap = await api.getWorkflow(reqId);
      setDetail(snap);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  const refreshAll = useCallback(
    async (preferReqId = null) => {
      setError("");
      try {
        const [h, llm, list] = await Promise.all([
          api.getHealth(),
          api.getLlmStatus(),
          api.listRequisitions(),
        ]);
        setHealth(h);
        setLlmStatus(llm);
        setRequisitions(list);

        const targetId = preferReqId || selectedId || list[0]?.req_id || null;
        if (targetId) {
          setSelectedId(targetId);
          await loadSnapshot(targetId);
        }
      } catch (err) {
        setError(err.message);
      }
    },
    [selectedId, loadSnapshot]
  );

  useEffect(() => {
    refreshAll(initialReqId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialReqId]);

  const runAction = async (fn) => {
    setBusy(true);
    setError("");
    try {
      const res = await fn();
      const targetId = res?.requisition?.req_id || selectedId;
      await refreshAll(targetId);
      return res;
    } catch (err) {
      setError(err.message);
      throw err;
    } finally {
      setBusy(false);
    }
  };

  const runRagSearch = async (e) => {
    e.preventDefault();
    setError("");
    try {
      const res = await api.searchKnowledge(ragQuery);
      setRagResults(res.results || []);
    } catch (err) {
      setError(err.message);
    }
  };

  const requisition = detail?.requisition;
  const workflow = detail?.workflow;
  const funnel = detail?.funnel_metrics || {};
  const candidates = detail?.candidates || [];
  const jd = requisition?.current_jd_json;

  const tabs = [
    { id: "overview", label: "Overview & JD" },
    { id: "candidates", label: `Candidates (${candidates.length})` },
    { id: "trace", label: "Agent Trace & Inbox" },
  ];
  if (isHr && mode === "hr") {
    tabs.push({ id: "rag", label: "HR Knowledge (pgvector)" });
  }

  return (
    <main className="max-w-7xl w-full mx-auto px-4 sm:px-6 py-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-slate-900">
            {mode === "hr" ? "HR Operations & Governance Console" : "Hiring Manager Workspace"}
          </h1>
          <p className="text-xs text-slate-500">
            {mode === "hr"
              ? "Cross-organization pipeline, compensation approvals, escalations, RAG policies, and timer controls."
              : "Submit hiring requests, review AI-drafted JDs, and record interview panel selections."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border ${
              health?.database_connected
                ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                : "bg-slate-100 border-slate-200 text-slate-700"
            }`}
          >
            <Database className="w-3.5 h-3.5" />
            {health?.database_connected ? "Supabase pgvector Ready" : "Checking DB"}
          </span>
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-indigo-50 border border-indigo-200 text-indigo-800">
            <Cpu className="w-3.5 h-3.5" />
            {llmStatus ? `${llmStatus.primary_provider} / ${llmStatus.fallback_provider}` : "..."}
          </span>
          <button
            onClick={() => refreshAll()}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          <button
            onClick={() => setModalOpen(true)}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700"
          >
            <Plus className="w-3.5 h-3.5" />
            New Request
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <aside className="lg:col-span-3 bg-white border border-slate-200 rounded-xl p-3 space-y-2 shadow-sm">
          <div className="flex items-center justify-between px-1 pb-2 border-b border-slate-100">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              {isHr ? "All Requisitions" : "My Requisitions"} ({requisitions.length})
            </h2>
          </div>

          {requisitions.length === 0 ? (
            <div className="p-3 text-xs text-slate-500 text-center">
              No requisitions yet. Click <strong>New Request</strong> to start.
            </div>
          ) : (
            <div className="space-y-1.5 max-h-[65vh] overflow-y-auto">
              {requisitions.map((r) => {
                const active = r.req_id === selectedId;
                return (
                  <button
                    key={r.req_id}
                    onClick={() => {
                      setSelectedId(r.req_id);
                      loadSnapshot(r.req_id);
                    }}
                    className={`w-full text-left p-2.5 rounded-lg border text-xs transition ${
                      active
                        ? "border-indigo-400 bg-indigo-50/70"
                        : "border-slate-200 bg-white hover:bg-slate-50"
                    }`}
                  >
                    <div className="font-semibold text-slate-900 truncate">{r.title}</div>
                    <div className="flex items-center justify-between gap-1 mt-1">
                      <span className="font-mono text-slate-500">{r.req_id}</span>
                      <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-medium">
                        {r.status}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </aside>

        <section className="lg:col-span-9 space-y-4 min-w-0">
          {!requisition ? (
            <div className="bg-white border border-slate-200 rounded-xl p-10 text-center space-y-3">
              <h2 className="text-base font-semibold text-slate-900">No Requisition Selected</h2>
              <p className="text-xs text-slate-600 max-w-md mx-auto">
                Launch a new hiring request or select an existing requisition from the sidebar.
              </p>
              <button
                onClick={() => setModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700"
              >
                <Plus className="w-4 h-4" />
                Launch Hiring Workflow
              </button>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 bg-white border border-slate-200 rounded-xl px-4 py-2.5 text-xs">
                <div>
                  <span className="font-semibold text-slate-900 text-sm">{requisition.title}</span>{" "}
                  <span className="text-slate-500 font-mono">({requisition.req_id})</span>
                </div>
                <Link
                  href={`/workflows/${requisition.req_id}`}
                  className="inline-flex items-center gap-1 text-indigo-600 font-medium hover:underline"
                >
                  Direct Link <ExternalLink className="w-3.5 h-3.5" />
                </Link>
              </div>

              <WorkflowStepper requisition={requisition} workflow={workflow} />

              <ActionGatePanel
                requisition={requisition}
                workflow={workflow}
                userRole={user?.role}
                busy={busy}
                onJdApproval={(payload) =>
                  runAction(() => api.submitJdApproval(requisition.req_id, payload))
                }
                onFastForward={() =>
                  runAction(() => api.fastForwardTimer(requisition.req_id))
                }
                onInterviewDecision={(payload) =>
                  runAction(() => api.submitInterviewDecision(requisition.req_id, payload))
                }
                onRenegotiateApproval={(payload) =>
                  runAction(() => api.submitRenegotiationApproval(requisition.req_id, payload))
                }
              />

              <div className="flex items-center gap-1.5 border-b border-slate-200 overflow-x-auto whitespace-nowrap">
                {tabs.map((tab) => {
                  const active = activeTab === tab.id;
                  return (
                    <button
                      key={tab.id}
                      onClick={() => setActiveTab(tab.id)}
                      className={`px-3.5 py-2 text-xs font-semibold border-b-2 transition ${
                        active
                          ? "border-indigo-600 text-indigo-700"
                          : "border-transparent text-slate-600 hover:text-slate-900"
                      }`}
                    >
                      {tab.label}
                    </button>
                  );
                })}
              </div>

              {activeTab === "overview" && (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                    <div className="bg-white border border-slate-200 rounded-xl p-3">
                      <div className="text-slate-500">Views / Clicks</div>
                      <div className="text-base font-bold text-slate-900 mt-0.5">
                        {funnel.views ?? 0} / {funnel.clicks ?? 0}
                      </div>
                    </div>
                    <div className="bg-white border border-slate-200 rounded-xl p-3">
                      <div className="text-slate-500">Total Applicants</div>
                      <div className="text-base font-bold text-slate-900 mt-0.5">
                        {funnel.total_applicants ?? 0}
                      </div>
                    </div>
                    <div className="bg-white border border-slate-200 rounded-xl p-3">
                      <div className="text-slate-500">Qualified (≥ 70)</div>
                      <div className="text-base font-bold text-emerald-700 mt-0.5">
                        {funnel.qualified_applicants ?? 0} / {requisition.request_json?.min_qualified_applicants ?? 2}
                      </div>
                    </div>
                    <div className="bg-white border border-slate-200 rounded-xl p-3">
                      <div className="text-slate-500">Avg Rubric Score</div>
                      <div className="text-base font-bold text-slate-900 mt-0.5">
                        {funnel.avg_rubric_score ?? 0}
                      </div>
                    </div>
                  </div>

                  {jd && (
                    <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100">
                        <h3 className="text-sm font-semibold text-slate-900">
                          Active Job Description (v{jd.version})
                        </h3>
                        <span className="text-slate-500">{jd.salary_band_text}</span>
                      </div>
                      <p className="text-slate-700 leading-relaxed">{jd.summary}</p>
                      <div>
                        <div className="font-semibold text-slate-900 mb-1">Responsibilities</div>
                        <ul className="list-disc pl-5 space-y-1 text-slate-700">
                          {(jd.responsibilities || []).map((item, idx) => (
                            <li key={idx}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {activeTab === "candidates" && <CandidatesTab candidates={candidates} />}

              {activeTab === "trace" && (
                <ObservabilityTab
                  inboxMessages={detail?.inbox_messages || []}
                  auditLogs={detail?.audit_logs || []}
                />
              )}

              {activeTab === "rag" && isHr && (
                <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-slate-900">
                      pgvector HR Knowledge Base Search
                    </h3>
                    <button
                      onClick={() => runAction(() => api.seedKnowledge())}
                      className="px-3 py-1.5 rounded-lg border border-slate-300 bg-slate-50 font-medium hover:bg-slate-100"
                    >
                      Re-seed Default Policies &amp; Bands
                    </button>
                  </div>
                  <form onSubmit={runRagSearch} className="flex gap-2">
                    <input
                      value={ragQuery}
                      onChange={(e) => setRagQuery(e.target.value)}
                      className="flex-1 px-3 py-2 border border-slate-300 rounded-lg"
                      placeholder="Search JD templates, salary bands, rubrics..."
                    />
                    <button
                      type="submit"
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700"
                    >
                      <Search className="w-3.5 h-3.5" />
                      Search
                    </button>
                  </form>
                  <div className="space-y-2">
                    {ragResults.map((doc) => (
                      <div key={doc.doc_id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-1">
                        <div className="flex justify-between font-semibold text-slate-900">
                          <span>[{doc.category}] {doc.title}</span>
                          <span className="font-mono text-indigo-700">sim: {doc.similarity}</span>
                        </div>
                        <p className="text-slate-700">{doc.content}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </section>
      </div>

      <NewRequestModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        busy={busy}
        onSubmit={(payload) => runAction(() => api.startWorkflow(payload))}
      />
    </main>
  );
}
