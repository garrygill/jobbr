"use client";

import { Briefcase, CalendarCheck, Check, CircleDashed, FileText, Loader2, Play, Search, Send, Sparkles, TrendingUp } from "lucide-react";
import Link from "next/link";
import React from "react";
import { useMe } from "@/components/shell";
import { Async, Button, Card, CardTitle, EmptyState, LinkButton, Notice, PageHeader, useAction } from "@/components/ui";
import { api, cx, pct, refresh, timeAgo, useApi } from "@/lib/api";

const STEPS = [
  { title: "Finding new opportunities", hint: "Checks your job sources", icon: Search },
  { title: "Matching & analyzing", hint: "Scores each role against your profile", icon: Sparkles },
  { title: "Tailoring resume", hint: "Fact-checked against your profile", icon: FileText },
  { title: "Applying", hint: "Fills forms; pauses when you are needed", icon: Send },
];

function activeStep(run: any): number {
  if (!run) return -1;
  const p = run.progress || 0;
  if (run.kind === "cycle") return p < 0.4 ? 0 : p < 0.75 ? 1 : 2;
  return p < 0.5 ? 2 : 3;
}

function Stat({ icon: Icon, label, value, hint }: { icon: React.ElementType; label: string; value: React.ReactNode; hint?: string }) {
  return (
    <Card className="flex items-center gap-4">
      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent-ink"><Icon className="h-5 w-5" aria-hidden /></span>
      <div className="min-w-0">
        <p className="text-[13px] text-muted">{label}</p>
        <p className="tabular text-2xl font-semibold leading-tight tracking-tight">{value}</p>
        {hint && <p className="text-xs text-faint">{hint}</p>}
      </div>
    </Card>
  );
}

// Colour means status: grey = in progress, blue = interviewing, green = offer, red = rejected. Counts are always printed beside the legend.
const SLICE_BY_KEY: Record<string, string> = {
  applied: "rgb(var(--accent))", under_review: "rgb(var(--faint))", review: "rgb(var(--faint))", assessment: "rgb(var(--warn))",
  interview: "rgb(var(--info))", interviews: "rgb(var(--info))", offer: "rgb(var(--ok))", offers: "rgb(var(--ok))",
  rejected: "rgb(var(--bad))", no_response: "rgb(var(--line))", closed: "rgb(var(--line))", withdrawn: "rgb(var(--line))",
};
const slice = (key: string) => SLICE_BY_KEY[key] || "rgb(var(--muted))";

function Donut({ items, total }: { items: { key: string; label: string; count: number }[]; total: number }) {
  const r = 52, c = 2 * Math.PI * r;
  let offset = 0;
  const sum = items.reduce((a, b) => a + b.count, 0);
  return (
    <div className="flex flex-col items-center gap-6 sm:flex-row">
      <div className="relative h-[140px] w-[140px] shrink-0">
        <svg viewBox="0 0 140 140" className="-rotate-90" role="img" aria-label={`Pipeline: ${items.map((i) => `${i.label} ${i.count}`).join(", ")}`}>
          <circle cx="70" cy="70" r={r} fill="none" strokeWidth="16" className="stroke-line/60" />
          {sum > 0 && items.map((it, i) => {
            if (!it.count) return null;
            const len = (it.count / sum) * c;
            const el = <circle key={it.key} cx="70" cy="70" r={r} fill="none" strokeWidth="16" stroke={slice(it.key)} strokeDasharray={`${Math.max(len - 2, 0.5)} ${c}`} strokeDashoffset={-offset} />;
            offset += len;
            return el;
          })}
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="tabular text-2xl font-semibold">{total}</span>
          <span className="text-2xs text-muted">submitted</span>
        </div>
      </div>
      <ul className="w-full min-w-0 flex-1 space-y-1.5">
        {items.map((it, i) => (
          <li key={it.key} className="flex items-center gap-2 text-[13px]">
            <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: slice(it.key) }} />
            <span className="flex-1 text-muted">{it.label}</span>
            <span className="tabular font-medium">{it.count}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

const ACT_ICON: Record<string, React.ElementType> = { application: Briefcase, agent: Play, discovery: Search, resume: FileText, mail: Send, intervention: Check };

export default function DashboardPage() {
  const me = useMe();
  const dash = useApi<any>("/dashboard", { refreshInterval: 5000 });
  const { busy, run } = useAction();
  const first = (me.name || "").split(" ")[0];
  const runNow = () => run("run", async () => { await api("/agent/run", { method: "POST" }); await refresh("/dashboard", "/agent"); }, "Agent cycle started");

  return (
    <>
      <PageHeader title={first ? `Welcome back, ${first}` : "Dashboard"} subtitle="What the agent is doing, where your applications stand, and anything waiting on you." />
      <Async state={dash} rows={6}>
        {(d) => {
          const step = activeStep(d.active_run);
          const a = d.agent;
          return (
            <div className="space-y-5">
              {!d.profile_complete && (
                <Notice tone="warn" title="Your profile is empty.">Matching and tailoring need your experience and skills. <Link className="font-medium underline" href="/profile">Add your profile</Link> or <Link className="font-medium underline" href="/resume">import a résumé</Link>.</Notice>
              )}
              {d.pending_interventions > 0 && (
                <Notice tone="info" title={`${d.pending_interventions} item${d.pending_interventions > 1 ? "s" : ""} waiting on you.`}>
                  The agent paused where only you can decide. <Link className="font-medium underline" href="/agent">Review now</Link>
                </Notice>
              )}
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <Stat icon={Search} label="Jobs Found" value={d.stats.jobs_found} hint="Active, de-duplicated postings" />
                <Stat icon={Send} label="Applications" value={d.stats.applications} hint={d.stats.in_preparation ? `${d.stats.in_preparation} in preparation` : "Submitted so far"} />
                <Stat icon={CalendarCheck} label="Interviews" value={d.stats.interviews} />
                <Stat icon={TrendingUp} label="Response Rate" value={pct(d.stats.response_rate)} hint={d.stats.applications < 8 ? "Small sample — read with care" : "Of submitted applications"} />
              </div>

              <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
                <Card className="lg:col-span-3">
                  <CardTitle hint={d.active_run ? d.active_run.title : a.state === "active" ? (a.last_cycle_at ? `Last cycle ${timeAgo(a.last_cycle_at)}` : "Ready. No cycle has run yet.") : a.state === "paused" ? "Paused. Nothing runs until you resume." : "Emergency stop is active."}
                    action={<><Button size="sm" variant="soft" loading={busy === "run"} disabled={a.state === "stopped" || !!d.active_run} onClick={runNow} icon={<Play className="h-3.5 w-3.5" />}>Run now</Button><LinkButton size="sm" href="/agent">Open workspace</LinkButton></>}>
                    AI Agent
                  </CardTitle>
                  <ol className="space-y-1">
                    {STEPS.map((s, i) => {
                      const state = step === -1 ? "idle" : i < step ? "done" : i === step ? "active" : "todo";
                      return (
                        <li key={s.title} className={cx("flex items-center gap-3 rounded-xl px-3 py-2.5", state === "active" && "bg-accent-soft")}>
                          <span className={cx("flex h-8 w-8 shrink-0 items-center justify-center rounded-full border",
                            state === "done" ? "border-ok/30 bg-ok-soft text-ok" : state === "active" ? "border-accent/30 bg-surface text-accent" : "border-line text-faint")}>
                            {state === "done" ? <Check className="h-4 w-4" /> : state === "active" ? <Loader2 className="h-4 w-4 animate-spin" /> : <s.icon className="h-4 w-4" />}
                          </span>
                          <div className="min-w-0 flex-1">
                            <p className={cx("text-sm font-medium", state === "todo" || state === "idle" ? "text-ink" : "")}>{s.title}</p>
                            <p className="truncate text-xs text-muted">{state === "active" && d.active_run?.current_step ? d.active_run.current_step : s.hint}</p>
                          </div>
                          <span className="text-2xs text-faint">{state === "done" ? "Done" : state === "active" ? "In progress" : ""}</span>
                        </li>
                      );
                    })}
                  </ol>
                  <p className="mt-3 flex items-center gap-1.5 border-t border-line pt-3 text-xs text-muted">
                    <CircleDashed className="h-3.5 w-3.5" />
                    Mode: <span className="font-medium capitalize text-ink">{a.mode}</span> · {a.applications_today}/{a.rules.daily_application_limit} applications today · AI engine: <span className="font-medium text-ink">{d.ai.engine}</span>
                  </p>
                </Card>

                <Card className="lg:col-span-2">
                  <CardTitle action={<LinkButton size="sm" variant="ghost" href="/applications">View all</LinkButton>}>Application Pipeline</CardTitle>
                  {d.pipeline_total === 0 ? (
                    <EmptyState icon={<Briefcase className="h-5 w-5" />} title="No applications submitted yet" action={<LinkButton size="sm" variant="primary" href="/jobs/recommended">See recommended jobs</LinkButton>}>
                      Submitted applications appear here by stage.
                    </EmptyState>
                  ) : <Donut items={d.pipeline} total={d.pipeline_total} />}
                </Card>
              </div>

              <Card>
                <CardTitle action={<LinkButton size="sm" variant="ghost" href="/agent/activity">Full log</LinkButton>}>Recent Activity</CardTitle>
                {d.recent.length === 0 ? <p className="py-4 text-center text-sm text-muted">Nothing yet. Activity from you and the agent is recorded here.</p> : (
                  <ul className="divide-y divide-line">
                    {d.recent.map((r: any) => {
                      const Icon = ACT_ICON[r.action.split(".")[0]] || CircleDashed;
                      const href = r.target_type === "application" && r.target_id ? `/applications/${r.target_id}` : null;
                      const body = (
                        <>
                          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-line/50 text-muted"><Icon className="h-4 w-4" /></span>
                          <span className="min-w-0 flex-1 truncate text-sm">{r.summary || r.action}</span>
                          <span className="shrink-0 text-2xs capitalize text-faint">{r.actor}</span>
                          <span className="w-16 shrink-0 text-right text-xs text-muted">{timeAgo(r.at)}</span>
                        </>
                      );
                      return <li key={r.id}>{href ? <Link href={href} className="flex items-center gap-3 py-2.5 hover:text-accent-ink">{body}</Link> : <div className="flex items-center gap-3 py-2.5">{body}</div>}</li>;
                    })}
                  </ul>
                )}
              </Card>
            </div>
          );
        }}
      </Async>
    </>
  );
}
