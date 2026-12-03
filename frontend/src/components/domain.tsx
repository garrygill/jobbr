"use client";

import { AlertTriangle, Bookmark, BookmarkCheck, Building2, ExternalLink, MapPin, ShieldAlert } from "lucide-react";
import Link from "next/link";
import React from "react";
import { api, cx, refresh, salaryText, timeAgo, titleCase } from "@/lib/api";
import { Badge, ScoreRing, useAction } from "./ui";

export type Job = {
  id: string; source: string; url: string; apply_url: string; direct: boolean; company: string; title: string; location: string; work_mode: string;
  employment_type: string; industry: string; salary: any; posted_at: string | null; status: string; match_score: number | null; verdict?: string;
  saved: boolean; dismissed: boolean; flags: Record<string, any>; matched_skills: string[]; missing_required: string[];
  application: { id: string; stage: string } | null;
};

export const STAGE_LABEL: Record<string, string> = {
  discovered: "Discovered", shortlisted: "Shortlisted", preparing: "Preparing application", awaiting_approval: "Awaiting approval", applied: "Applied",
  received: "Application received", under_review: "Under review", assessment: "Assessment requested", interview_scheduled: "Interview scheduled",
  interview_completed: "Interview completed", offer: "Offer received", rejected: "Rejected", withdrawn: "Withdrawn", no_response: "No response",
};

export function stageTone(stage: string): "neutral" | "accent" | "ok" | "warn" | "bad" | "info" {
  if (stage === "offer") return "ok";
  if (stage === "rejected") return "bad";
  if (stage === "awaiting_approval" || stage === "assessment") return "warn";
  if (stage.startsWith("interview")) return "info";
  if (["applied", "received", "under_review", "preparing"].includes(stage)) return "accent";
  return "neutral";
}

export function StageBadge({ stage }: { stage: string }) {
  return <Badge tone={stageTone(stage)}>{STAGE_LABEL[stage] || titleCase(stage)}</Badge>;
}

export function JobFlags({ job }: { job: Pick<Job, "flags" | "status" | "direct"> }) {
  const f = job.flags || {};
  return (
    <>
      {job.direct && <Badge tone="ok" title="Posted by the employer on their own careers system">Direct employer</Badge>}
      {job.status === "suspicious" && <Badge tone="bad"><ShieldAlert className="h-3 w-3" />Possible scam</Badge>}
      {job.status === "expired" && <Badge tone="neutral">Expired</Badge>}
      {job.status === "duplicate" && <Badge tone="neutral">Duplicate</Badge>}
      {f.content_flags?.length > 0 && <Badge tone="warn" title="This posting contains hidden text or instructions aimed at AI tools. Jobbr ignores them and asks for your approval before acting."><AlertTriangle className="h-3 w-3" />Hidden instructions ignored</Badge>}
      {f.also_on?.length > 0 && <Badge tone="neutral" title={f.also_on.map((x: any) => x.source).join(", ")}>Also on {f.also_on.length} other source{f.also_on.length > 1 ? "s" : ""}</Badge>}
    </>
  );
}

export function SaveButton({ job }: { job: Pick<Job, "id" | "saved"> }) {
  const { busy, run } = useAction();
  const Icon = job.saved ? BookmarkCheck : Bookmark;
  return (
    <button aria-label={job.saved ? "Remove from saved" : "Save job"} title={job.saved ? "Remove from saved" : "Save job"} aria-pressed={job.saved} disabled={!!busy}
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); run("s", async () => { await api(`/jobs/${job.id}`, { method: "PATCH", body: { saved: !job.saved } }); await refresh("/jobs"); }); }}
      className={cx("flex h-8 w-8 shrink-0 items-center justify-center rounded-lg transition-colors hover:bg-line/60", job.saved ? "text-accent" : "text-faint hover:text-ink")}>
      <Icon className="h-4 w-4" />
    </button>
  );
}

export function JobRow({ job }: { job: Job }) {
  return (
    <Link href={`/jobs/${job.id}`} className="group flex items-start gap-4 rounded-xl border border-line bg-surface p-4 shadow-card transition-colors hover:border-accent/40">
      <ScoreRing score={job.match_score} label="Match" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <h3 className="truncate font-semibold group-hover:text-accent-ink">{job.title}</h3>
          {job.application && <StageBadge stage={job.application.stage} />}
        </div>
        <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[13px] text-muted">
          <span className="inline-flex items-center gap-1"><Building2 className="h-3.5 w-3.5" />{job.company || "Employer not named"}</span>
          {job.location && <span className="inline-flex items-center gap-1"><MapPin className="h-3.5 w-3.5" />{job.location}</span>}
          {job.work_mode && job.work_mode !== "unknown" && <span className="capitalize">{job.work_mode}</span>}
          <span>{salaryText(job.salary)}</span>
        </p>
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <JobFlags job={job} />
          {job.matched_skills.slice(0, 4).map((s) => <Badge key={s} tone="accent">{s}</Badge>)}
          {job.missing_required.slice(0, 2).map((s) => <Badge key={s} tone="warn" title="Required by the posting, not found in your profile">Missing: {s}</Badge>)}
        </div>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <SaveButton job={job} />
        <span className="text-2xs text-faint">{job.posted_at ? timeAgo(job.posted_at) : ""}</span>
        <span className="text-2xs capitalize text-faint">{job.source}</span>
      </div>
    </Link>
  );
}

export function ExternalA({ href, children }: { href: string; children: React.ReactNode }) {
  return <a href={href} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-accent-ink hover:underline">{children}<ExternalLink className="h-3 w-3" /></a>;
}

/** Poll a background task until it finishes. */
export async function waitTask(id: string, onProgress?: (p: number) => void, timeoutMs = 600000): Promise<any> {
  const start = Date.now();
  for (;;) {
    const t = await api(`/tasks/${id}`);
    onProgress?.(t.progress || 0);
    if (t.status === "done") return t.result;
    if (t.status === "failed") throw new Error(t.error || "The background task failed.");
    if (Date.now() - start > timeoutMs) throw new Error("This is taking longer than expected. It continues in the background.");
    await new Promise((r) => setTimeout(r, 900));
  }
}
