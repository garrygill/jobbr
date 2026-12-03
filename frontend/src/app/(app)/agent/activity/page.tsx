"use client";

import { ChevronDown, ChevronRight, ScrollText } from "lucide-react";
import Link from "next/link";
import React, { useState } from "react";
import { Async, Badge, Button, Card, EmptyState, Input, PageHeader, Select, Spinner, Tabs } from "@/components/ui";
import { cx, fileUrl, fmtDate, timeAgo, titleCase, useApi } from "@/lib/api";

const STATUS: Record<string, "ok" | "warn" | "bad" | "accent" | "neutral"> = { completed: "ok", waiting_human: "warn", failed: "bad", running: "accent", queued: "neutral", stopped: "bad" };

export default function ActivityPage() {
  const [tab, setTab] = useState<"runs" | "audit">("runs");
  return (
    <>
      <PageHeader title="Activity & Logs" subtitle="Every agent run with its reasoning and screenshots, and a complete audit trail of actions taken by you and by the agent."
        actions={<Tabs value={tab} onChange={setTab} items={[{ key: "runs", label: "Agent runs" }, { key: "audit", label: "Audit log" }]} />} />
      {tab === "runs" ? <Runs /> : <Audit />}
    </>
  );
}

function Runs() {
  const [kind, setKind] = useState("");
  const runs = useApi<any[]>(`/agent/runs?limit=60${kind ? `&kind=${kind}` : ""}`, { refreshInterval: 8000 });
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <div className="mb-4"><Select aria-label="Run type" className="w-48" value={kind} onChange={(e) => setKind(e.target.value)}><option value="">All runs</option><option value="cycle">Discovery cycles</option><option value="application">Applications</option></Select></div>
      <Async state={runs} empty={<EmptyState icon={<ScrollText className="h-5 w-5" />} title="No agent runs yet">Runs appear here once the agent starts a cycle or prepares an application.</EmptyState>}>
        {(list) => (
          <div className="space-y-2">
            {list.map((r) => (
              <Card key={r.id} pad={false}>
                <button className="flex w-full items-center gap-3 px-4 py-3 text-left" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
                  {open === r.id ? <ChevronDown className="h-4 w-4 shrink-0 text-muted" /> : <ChevronRight className="h-4 w-4 shrink-0 text-muted" />}
                  <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{r.title}</p><p className="truncate text-xs text-muted">{r.current_step}</p></div>
                  <Badge tone={STATUS[r.status] || "neutral"}>{r.status === "waiting_human" ? "Waiting on you" : titleCase(r.status)}</Badge>
                  <span className="hidden w-20 shrink-0 text-right text-xs text-muted sm:block">{timeAgo(r.created_at)}</span>
                </button>
                {open === r.id && <RunDetail id={r.id} applicationId={r.application_id} />}
              </Card>
            ))}
          </div>
        )}
      </Async>
    </>
  );
}

function RunDetail({ id, applicationId }: { id: string; applicationId?: string }) {
  const run = useApi<any>(`/agent/runs/${id}`);
  if (!run.data) return <div className="flex justify-center border-t border-line py-6"><Spinner /></div>;
  const r = run.data;
  return (
    <div className="border-t border-line px-4 py-4">
      {r.error && <p className="mb-3 rounded-lg bg-bad-soft px-3 py-2 text-[13px] text-bad">{r.error}</p>}
      <ol className="space-y-3">
        {r.steps.map((s: any) => (
          <li key={s.id} className="flex gap-3 text-[13px]">
            <span className="tabular w-6 shrink-0 text-right text-faint">{s.seq}</span>
            <div className="min-w-0 flex-1">
              <p>{s.title} <Badge className="ml-1">{titleCase(s.kind)}</Badge></p>
              <p className="text-2xs text-faint">{fmtDate(s.at, true)}</p>
              {s.detail && Object.keys(s.detail).length > 0 && <details className="mt-1"><summary className="cursor-pointer text-xs text-muted">Details</summary><pre className="scroll-thin mt-1 max-h-56 overflow-auto rounded-lg bg-raised p-2 text-2xs">{JSON.stringify(s.detail, null, 2)}</pre></details>}
              {s.has_screenshot && (
                <a href={fileUrl(`/agent/steps/${s.id}/screenshot`)} target="_blank" rel="noopener noreferrer" className="mt-2 block max-w-md overflow-hidden rounded-lg border border-line">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={fileUrl(`/agent/steps/${s.id}/screenshot`)} alt={`Screenshot at step ${s.seq}`} loading="lazy" className="max-h-48 w-full object-cover object-top" />
                </a>
              )}
            </div>
          </li>
        ))}
      </ol>
      {applicationId && <Link href={`/applications/${applicationId}`} className="mt-4 inline-block text-[13px] font-medium text-accent-ink hover:underline">Open application</Link>}
    </div>
  );
}

function Audit() {
  const [action, setAction] = useState("");
  const [limit, setLimit] = useState(100);
  const [q, setQ] = useState("");
  const log = useApi<any[]>(`/audit?limit=${limit}${action ? `&action=${action}` : ""}`, { keepPreviousData: true });
  const groups = ["agent", "application", "intervention", "resume", "job", "source", "profile", "mail", "calendar", "integration", "models", "auth", "privacy"];
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-2">
        <Select aria-label="Action type" className="w-48" value={action} onChange={(e) => setAction(e.target.value)}><option value="">All actions</option>{groups.map((g) => <option key={g} value={g}>{titleCase(g)}</option>)}</Select>
        <Input aria-label="Filter the log" className="max-w-xs" placeholder="Filter by text" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <Async state={log} rows={8} empty={<EmptyState icon={<ScrollText className="h-5 w-5" />} title="No entries">Nothing has been recorded for this filter.</EmptyState>}>
        {(rows) => {
          const shown = rows.filter((r) => !q || `${r.summary} ${r.action}`.toLowerCase().includes(q.toLowerCase()));
          return (
            <>
              <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-card">
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px] text-[13px]">
                    <thead><tr className="border-b border-line text-left text-xs text-muted"><th className="px-4 py-2.5 font-medium">When</th><th className="px-4 py-2.5 font-medium">Who</th><th className="px-4 py-2.5 font-medium">Action</th><th className="px-4 py-2.5 font-medium">Summary</th></tr></thead>
                    <tbody className="divide-y divide-line">
                      {shown.map((r) => (
                        <tr key={r.id} className={cx(r.action === "agent.stop" && "bg-bad-soft/50")}>
                          <td className="whitespace-nowrap px-4 py-2.5 text-muted">{fmtDate(r.at, true)}</td>
                          <td className="px-4 py-2.5"><Badge tone={r.actor === "agent" ? "accent" : "neutral"}>{titleCase(r.actor)}</Badge></td>
                          <td className="px-4 py-2.5 font-mono text-xs text-muted">{r.action}</td>
                          <td className="px-4 py-2.5">{r.target_type === "application" && r.target_id ? <Link className="hover:text-accent-ink" href={`/applications/${r.target_id}`}>{r.summary}</Link> : r.summary}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              {rows.length >= limit && limit < 500 && <div className="mt-4 flex justify-center"><Button onClick={() => setLimit(Math.min(limit + 200, 500))}>Load more</Button></div>}
            </>
          );
        }}
      </Async>
    </>
  );
}
