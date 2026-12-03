"use client";

import { ArrowRight } from "lucide-react";
import React from "react";
import { Badge, Bar, BasisTag, ScoreRing, SimulatedNote } from "@/components/ui";
import { titleCase } from "@/lib/api";

/** Before/after panel for the simulated ATS and reviewer agents. */
export function ReviewPanel({ review }: { review: any }) {
  if (!review?.after) return <p className="text-sm text-muted">No review has been run for this document.</p>;
  const before = review.before, after = review.after;
  const beforeBy = new Map<string, any>((before?.agents || []).map((a: any) => [a.agent, a]));
  const changed = before && Math.round(before.overall) !== Math.round(after.overall);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-4">
        {changed && <><div className="text-center"><ScoreRing score={before.overall} size={56} label="Before" /><p className="mt-1 text-2xs text-muted">Before</p></div><ArrowRight className="h-4 w-4 text-faint" /></>}
        <div className="text-center"><ScoreRing score={after.overall} size={changed ? 68 : 60} label="Simulated score" /><p className="mt-1 text-2xs text-muted">{changed ? "After" : "Simulated"}</p></div>
        <div className="min-w-0 flex-1 text-[13px] text-muted">
          <p><span className="font-medium text-ink">{review.profile?.label}</span> profile · {review.iterations ?? 0} revision round(s) · stopped: {review.stop_reason}</p>
          <p className="mt-0.5">{review.profile?.basis}</p>
          <p className="mt-0.5">Engine: {review.engine}</p>
        </div>
      </div>
      <ul className="space-y-4">
        {after.agents.map((a: any) => {
          const b = beforeBy.get(a.agent);
          const delta = b ? Math.round(a.score - b.score) : 0;
          return (
            <li key={a.agent} className="rounded-xl border border-line p-3.5">
              <div className="mb-1.5 flex flex-wrap items-center gap-2">
                <span className="text-sm font-semibold">{a.label}</span><BasisTag basis={a.basis} />
                {delta !== 0 && <Badge tone={delta > 0 ? "ok" : "bad"}>{delta > 0 ? "+" : ""}{delta}</Badge>}
                <span className="tabular ml-auto text-sm font-semibold">{Math.round(a.score)}</span>
              </div>
              <Bar value={a.score} />
              <p className="mt-1.5 text-xs text-muted">{a.method}</p>
              {a.checks && (
                <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3">
                  {Object.entries<any>(a.checks).map(([k, v]) => <div key={k} className="flex justify-between gap-2"><dt className="truncate text-muted">{titleCase(k)}</dt><dd className="tabular font-medium">{typeof v === "number" ? Math.round(v) : String(v)}</dd></div>)}
                </dl>
              )}
              {a.issues?.length > 0 && <ul className="mt-2 list-disc space-y-1 pl-4 text-[13px]">{a.issues.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>}
              {a.notes && <p className="mt-2 text-[13px] italic text-muted">{a.notes}</p>}
            </li>
          );
        })}
      </ul>
      {review.changes?.length > 0 && (
        <div><p className="mb-1.5 text-sm font-semibold">What changed</p><ul className="list-disc space-y-1 pl-4 text-[13px] text-muted">{review.changes.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></div>
      )}
      <SimulatedNote text={review.disclaimer} />
    </div>
  );
}

/** Line-level comparison of two plain-text documents. */
export function TextDiff({ before, after }: { before: string; after: string }) {
  const a = new Set(before.split("\n").map((l) => l.trim()).filter(Boolean));
  const b = new Set(after.split("\n").map((l) => l.trim()).filter(Boolean));
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {[{ title: "Before", text: before, other: b, cls: "bg-bad-soft" }, { title: "After", text: after, other: a, cls: "bg-ok-soft" }].map((side) => (
        <div key={side.title}>
          <p className="mb-1.5 text-xs font-semibold text-muted">{side.title}</p>
          <div className="scroll-thin max-h-[480px] overflow-y-auto rounded-xl border border-line bg-raised p-3 text-[12.5px] leading-relaxed">
            {side.text.split("\n").map((line, i) => <div key={i} className={line.trim() && !side.other.has(line.trim()) ? `${side.cls} -mx-1 rounded px-1` : ""}>{line || " "}</div>)}
          </div>
        </div>
      ))}
    </div>
  );
}
