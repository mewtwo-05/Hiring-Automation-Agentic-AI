"use client";

import { Mail, MessageSquare, FileCheck2, Activity } from "lucide-react";

const CHANNEL_ICON = {
  email: Mail,
  slack: MessageSquare,
  esign: FileCheck2,
};

export default function ObservabilityTab({ inboxMessages = [], auditLogs = [] }) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
        <div className="flex items-center justify-between pb-2 border-b border-slate-100">
          <h3 className="text-sm font-semibold text-slate-900">Simulated Inbox (Email / Slack / e-Sign)</h3>
          <span className="text-xs text-slate-500">{inboxMessages.length} messages</span>
        </div>

        {inboxMessages.length === 0 ? (
          <p className="text-xs text-slate-500">No outbound messages yet.</p>
        ) : (
          <div className="space-y-2.5 max-h-[480px] overflow-y-auto pr-1">
            {inboxMessages.map((m) => {
              const Icon = CHANNEL_ICON[m.channel] || Mail;
              return (
                <div key={m.message_id} className="p-3 rounded-lg border border-slate-200 bg-slate-50/70 space-y-1 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-slate-900">
                      <Icon className="w-3.5 h-3.5 text-indigo-600" />
                      {m.subject}
                    </span>
                    <span className="uppercase px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600 font-mono">
                      {m.channel}
                    </span>
                  </div>
                  <div className="text-slate-500">To: {m.recipient}</div>
                  <p className="text-slate-700 whitespace-pre-line pt-1">{m.body}</p>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
        <div className="flex items-center justify-between pb-2 border-b border-slate-100">
          <div className="flex items-center gap-1.5">
            <Activity className="w-4 h-4 text-emerald-600" />
            <h3 className="text-sm font-semibold text-slate-900">Immutable Audit &amp; Agent Trace</h3>
          </div>
          <span className="text-xs text-slate-500">{auditLogs.length} events</span>
        </div>

        {auditLogs.length === 0 ? (
          <p className="text-xs text-slate-500">No audit entries yet.</p>
        ) : (
          <div className="space-y-2 max-h-[480px] overflow-y-auto pr-1">
            {auditLogs.map((log, idx) => (
              <div key={log.id || idx} className="p-2.5 rounded-lg border border-slate-200 bg-white space-y-1 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span className="font-semibold text-slate-900">
                    {log.node} → <span className="text-indigo-700">{log.action}</span>
                  </span>
                  <span className="font-mono text-slate-500">{log.actor}</span>
                </div>
                {log.details && Object.keys(log.details).length > 0 && (
                  <pre className="text-xs font-mono text-slate-600 bg-slate-50 p-2 rounded overflow-x-auto">
                    {JSON.stringify(log.details, null, 2)}
                  </pre>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
