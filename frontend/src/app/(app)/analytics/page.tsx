"use client";

import { BarChart3, Info } from "lucide-react";
import React, { useState } from "react";
import { Async, Badge, Card, CardTitle, EmptyState, LinkButton, PageHeader, Tabs } from "@/components/ui";
import { cx, pct, titleCase, useApi } from "@/lib/api";

const SEG: { key: string; label: string }[] = [
  { key: "source", label: "Source" }, { key: "title", label: "Job title" }, { key: "industry", label: "Industry" }, { key: "work_mode", label: "Work mode" },
  { key: "match_band", label: "Match score" }, { key: "resume_score", label: "Résumé review score" },
];

function Tile({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return <Card><p className="text-[13px] text-muted">{label}</p><p className="tabular mt-1 text-2xl font-semibold tracking-tight">{value}</p>{hint && <p className="mt-0.5 text-xs text-faint">{hint}</p>}</Card>;
}

export default function AnalyticsPage() {
  const a = useApi<any>("/analytics");
  const [seg, setSeg] = useState("source");
  return (
    <>
      <PageHeader title="Analytics" subtitle="What is working across your applications. Small samples are labelled and never drive recommendations." />
      <Async state={a} rows={8}>
        {(d) => {
          const t = d.totals;
          const rows: any[] = d.segments[seg] || [];
          const max = Math.max(1, ...rows.map((r) => r.applications));
          return (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
                <Tile label="Submitted" value={t.applications} />
                <Tile label="Response rate" value={pct(t.response_rate)} hint={`${t.responses} response${t.responses === 1 ? "" : "s"}`} />
                <Tile label="Interview rate" value={pct(t.interview_rate)} hint={`${t.interviews} interview${t.interviews === 1 ? "" : "s"}`} />
                <Tile label="Offers" value={t.offers} hint={`${t.rejections} rejection${t.rejections === 1 ? "" : "s"}`} />
                <Tile label="Median reply time" value={d.response_time_days.median != null ? `${d.response_time_days.median}d` : "—"} hint={d.response_time_days.n ? `${d.response_time_days.n} repl${d.response_time_days.n === 1 ? "y" : "ies"}${d.response_time_days.enough_data ? "" : " · small sample"}` : "No replies yet"} />
              </div>

              <Card>
                <CardTitle hint={`A finding is only called a signal when both groups have at least ${d.min_sample} applications and their 95% intervals do not overlap.`}>Findings</CardTitle>
                <ul className="space-y-2.5">
                  {d.findings.map((f: any, i: number) => (
                    <li key={i} className="flex items-start gap-2.5 text-sm">
                      {f.level === "signal" ? <Badge tone="ok">Signal</Badge> : f.level === "weak" ? <Badge tone="warn">Inconclusive</Badge> : <Info className="mt-0.5 h-4 w-4 shrink-0 text-info" />}
                      <span>{f.text}</span>
                    </li>
                  ))}
                  {d.findings.length === 0 && <li className="text-sm text-muted">No differences between groups stand out yet.</li>}
                </ul>
              </Card>

              {t.applications === 0 ? (
                <EmptyState icon={<BarChart3 className="h-5 w-5" />} title="No submitted applications yet" action={<LinkButton size="sm" variant="primary" href="/jobs/recommended">See recommended jobs</LinkButton>}>Breakdowns by source, title, industry and résumé score appear after you apply.</EmptyState>
              ) : (
                <Card>
                  <CardTitle action={<Tabs value={seg} onChange={setSeg} items={SEG.map((s) => ({ key: s.key, label: s.label }))} />}>Breakdown</CardTitle>
                  {rows.length === 0 ? <p className="py-6 text-center text-sm text-muted">Nothing to break down by {SEG.find((s) => s.key === seg)?.label.toLowerCase()} yet.</p> : (
                    <div className="overflow-x-auto">
                      <table className="w-full min-w-[620px] text-[13px]">
                        <thead><tr className="border-b border-line text-left text-xs text-muted">
                          <th className="py-2 pr-4 font-medium">{SEG.find((s) => s.key === seg)?.label}</th><th className="w-[30%] py-2 pr-4 font-medium">Applications</th>
                          <th className="py-2 pr-4 font-medium">Responses</th><th className="py-2 pr-4 font-medium">Interview rate</th><th className="py-2 font-medium">95% interval</th>
                        </tr></thead>
                        <tbody className="divide-y divide-line">
                          {rows.map((r) => (
                            <tr key={r.name} className={cx(!r.enough_data && "text-muted")}>
                              <td className="py-2.5 pr-4 font-medium text-ink">{titleCase(String(r.name || "Unknown"))} {!r.enough_data && <Badge tone="warn">Not enough data</Badge>}</td>
                              <td className="py-2.5 pr-4"><div className="flex items-center gap-2"><span className="h-2 rounded-full bg-accent" style={{ width: `${(r.applications / max) * 100}%`, minWidth: 4 }} /><span className="tabular">{r.applications}</span></div></td>
                              <td className="tabular py-2.5 pr-4">{r.responses} ({pct(r.response_rate)})</td>
                              <td className="tabular py-2.5 pr-4">{pct(r.interview_rate)}</td>
                              <td className="tabular py-2.5">{pct(r.interval[0])} – {pct(r.interval[1])}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </Card>
              )}

              {d.skills_in_interviews.length > 0 && (
                <Card>
                  <CardTitle hint="Skills that appeared in applications which led to interviews. Correlation, not proof.">Skills present when you got interviews</CardTitle>
                  <div className="flex flex-wrap gap-1.5">{d.skills_in_interviews.map((s: any) => <Badge key={s.skill} tone="accent" className="!text-xs">{s.skill} · {s.interviews}/{s.applications}</Badge>)}</div>
                </Card>
              )}
            </div>
          );
        }}
      </Async>
    </>
  );
}
