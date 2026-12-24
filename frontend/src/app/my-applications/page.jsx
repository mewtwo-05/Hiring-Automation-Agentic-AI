"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle, DollarSign, FileSignature, Mail, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import RoleGuard from "@/components/RoleGuard";

function MyApplicationsContent() {
  const [apps, setApps] = useState([]);
  const [counterSalaries, setCounterSalaries] = useState({});
  const [notes, setNotes] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadApps = useCallback(async () => {
    setError("");
    try {
      const data = await api.listMyApplications();
      setApps(data);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    loadApps();
  }, [loadApps]);

  const sendOfferReply = async (reqId, payload) => {
    setBusy(true);
    setError("");
    try {
      await api.submitOfferResponse(reqId, payload);
      await loadApps();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="max-w-5xl mx-auto px-4 sm:px-6 py-6 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-bold text-slate-900">My Applications &amp; Offers</h1>
          <p className="text-xs text-slate-500">
            Personal application tracker—only your own submissions, messages, and active offers are visible here.
          </p>
        </div>
        <button
          onClick={loadApps}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium hover:bg-slate-50"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
          {error}
        </div>
      )}

      {apps.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-xl p-10 text-center space-y-3 text-xs">
          <div className="text-sm font-semibold text-slate-900">You have not applied to any roles yet.</div>
          <Link
            href="/jobs"
            className="inline-block px-4 py-2 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700"
          >
            Browse Open Jobs
          </Link>
        </div>
      ) : (
        <div className="space-y-4">
          {apps.map((app) => {
            const offerIntr = app.offer_interrupt;
            const terms = offerIntr?.offer_terms || {};
            const defaultCounter = counterSalaries[app.req_id] ?? String(Number(terms.salary || 100000) + 12000);
            const noteVal = notes[app.req_id] ?? "";
            const canRenegotiate =
              (offerIntr?.negotiation_rounds_used ?? 0) < (offerIntr?.max_negotiation_rounds ?? 2);

            return (
              <div key={app.candidate_id} className="bg-white border border-slate-200 rounded-xl p-5 space-y-4 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-100">
                  <div>
                    <h2 className="text-base font-bold text-slate-900">{app.job_title}</h2>
                    <div className="text-xs text-slate-500">
                      {app.department} · {app.seniority} · <span className="font-mono">{app.candidate_id}</span>
                    </div>
                  </div>
                  <span className="px-2.5 py-1 rounded-full bg-indigo-50 border border-indigo-200 text-indigo-800 text-xs font-semibold">
                    Stage: {app.stage}
                  </span>
                </div>

                {app.interview_slot && (
                  <div className="text-xs text-slate-700">
                    <strong>Interview Slot (UTC):</strong>{" "}
                    <span className="font-mono">{app.interview_slot}</span>
                  </div>
                )}

                {offerIntr && (
                  <div className="bg-violet-50 border border-violet-300 rounded-xl p-4 space-y-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 font-semibold text-slate-900 text-sm">
                        <FileSignature className="w-4 h-4 text-violet-700" />
                        Offer Received (Round #{offerIntr.offer_round})
                      </div>
                      <span className="px-2 py-0.5 rounded bg-violet-100 text-violet-900 font-medium">
                        Renegotiations used: {offerIntr.negotiation_rounds_used}/{offerIntr.max_negotiation_rounds}
                      </span>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 bg-white border border-violet-200 rounded-lg p-3">
                      <div>
                        <span className="text-slate-500 block">Base Salary</span>
                        <span className="font-bold text-slate-900 text-sm">
                          ${Number(terms.salary || 0).toLocaleString()}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-500 block">Target Bonus</span>
                        <span className="font-bold text-slate-900 text-sm">{terms.bonus_pct ?? 10}%</span>
                      </div>
                      <div>
                        <span className="text-slate-500 block">Start Date</span>
                        <span className="font-bold text-slate-900 text-sm">{terms.start_date}</span>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <label className="space-y-1">
                        <span className="font-medium text-slate-700">Counter Salary (if renegotiating)</span>
                        <input
                          type="number"
                          value={defaultCounter}
                          onChange={(e) =>
                            setCounterSalaries((p) => ({ ...p, [app.req_id]: e.target.value }))
                          }
                          className="w-full px-3 py-1.5 border border-slate-300 rounded-lg bg-white"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="font-medium text-slate-700">Note</span>
                        <input
                          value={noteVal}
                          onChange={(e) =>
                            setNotes((p) => ({ ...p, [app.req_id]: e.target.value }))
                          }
                          placeholder="Optional message to HR..."
                          className="w-full px-3 py-1.5 border border-slate-300 rounded-lg bg-white"
                        />
                      </label>
                    </div>

                    <div className="flex flex-wrap gap-2">
                      <button
                        disabled={busy}
                        onClick={() =>
                          sendOfferReply(app.req_id, {
                            response: "accepted",
                            notes: noteVal || "Offer accepted!",
                          })
                        }
                        className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 text-white font-semibold hover:bg-emerald-700 disabled:opacity-50"
                      >
                        <CheckCircle className="w-4 h-4" />
                        Accept Offer
                      </button>
                      <button
                        disabled={busy}
                        onClick={() =>
                          sendOfferReply(app.req_id, {
                            response: "renegotiate",
                            counter_salary: Number(defaultCounter) || undefined,
                            notes: noteVal || "Requesting salary review",
                          })
                        }
                        className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-amber-600 text-white font-semibold hover:bg-amber-700 disabled:opacity-50"
                      >
                        <DollarSign className="w-4 h-4" />
                        {canRenegotiate ? "Renegotiate Counter-Offer" : "Renegotiate (Hits Cap -> Close)"}
                      </button>
                      <button
                        disabled={busy}
                        onClick={() =>
                          sendOfferReply(app.req_id, {
                            response: "declined",
                            notes: noteVal || "Declining offer",
                          })
                        }
                        className="px-3.5 py-2 rounded-lg border border-rose-300 bg-white text-rose-700 font-semibold hover:bg-rose-50 disabled:opacity-50"
                      >
                        Decline
                      </button>
                    </div>
                  </div>
                )}

                {app.messages?.length > 0 && (
                  <div className="space-y-2">
                    <div className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
                      <Mail className="w-3.5 h-3.5 text-indigo-600" />
                      Your Messages ({app.messages.length})
                    </div>
                    <div className="space-y-2">
                      {app.messages.map((m) => (
                        <div key={m.message_id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs space-y-1">
                          <div className="flex justify-between font-semibold text-slate-900">
                            <span>{m.subject}</span>
                            <span className="uppercase font-mono text-slate-500">{m.channel}</span>
                          </div>
                          <p className="text-slate-700 whitespace-pre-line">{m.body}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </main>
  );
}

export default function MyApplicationsPage() {
  return (
    <RoleGuard allowedRoles={["CANDIDATE"]}>
      <MyApplicationsContent />
    </RoleGuard>
  );
}
