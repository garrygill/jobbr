"use client";

import { ArrowRight, Check, Compass, GraduationCap, Route, TrendingUp } from "lucide-react";
import React from "react";
import { ExternalA } from "@/components/domain";
import { Async, Badge, Card, CardTitle, EmptyState, LinkButton, Notice, PageHeader } from "@/components/ui";
import { cx, money, useApi } from "@/lib/api";

function Salary({ s, label }: { s: any; label: string }) {
  if (!s?.n) return <div className="flex justify-between py-2 text-sm"><span>{label}</span><span className="text-muted">No salaries listed</span></div>;
  return (
    <div className="py-2.5">
      <div className="flex items-baseline justify-between gap-3 text-sm"><span className="min-w-0 truncate font-medium">{label}</span><span className="tabular shrink-0">{money(s.median, s.currency)} <span className="text-xs text-muted">median</span></span></div>
      <p className="text-xs text-muted">{money(s.p25, s.currency)} – {money(s.p75, s.currency)} middle range · {s.note}{!s.enough_data && <span className="text-warn"> Too few to rely on.</span>}</p>
    </div>
  );
}

export default function CareerPage() {
  const intel = useApi<any>("/career");
  return (
    <>
      <PageHeader title="Career Intel" subtitle="What the postings you have collected say about demand, pay and where your skills could take you. Everything here is derived from your own discovered jobs." />
      <Async state={intel} rows={8}>
        {(d) => d.sample.jobs_analysed === 0 ? (
          <EmptyState icon={<Compass className="h-5 w-5" />} title="No postings to analyse yet" action={<LinkButton size="sm" variant="primary" href="/jobs">Find jobs</LinkButton>}>Career intelligence is built from the jobs Jobbr discovers for you. Run discovery first.</EmptyState>
        ) : (
          <div className="space-y-5">
            <Notice tone={d.sample.enough_data ? "info" : "warn"}>{d.sample.note}</Notice>
            <div className="grid gap-5 lg:grid-cols-2">
              <Card>
                <CardTitle hint="Share of analysed postings that ask for each skill.">In-demand skills</CardTitle>
                <ul className="space-y-2.5">
                  {d.in_demand_skills.slice(0, 14).map((s: any) => (
                    <li key={s.key} className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3 text-[13px]">
                      <span className="flex min-w-0 items-center gap-1.5"><span className="truncate">{s.skill}</span>{s.you_have_it && <Check className="h-3.5 w-3.5 shrink-0 text-ok" aria-label="You have this skill" />}</span>
                      <span className="h-2 overflow-hidden rounded-full bg-line"><span className={cx("block h-full rounded-full", s.you_have_it ? "bg-accent" : "bg-faint")} style={{ width: `${Math.round(s.share * 100)}%` }} /></span>
                      <span className="tabular w-16 text-right text-muted">{Math.round(s.share * 100)}% · {s.postings}</span>
                    </li>
                  ))}
                </ul>
                <p className="mt-3 flex items-center gap-3 text-xs text-muted"><span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-accent" />In your profile</span><span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-faint" />Not in your profile</span></p>
              </Card>

              <div className="space-y-5">
                <Card>
                  <CardTitle hint="Asked for often in your postings and not found in your profile.">Qualification gaps</CardTitle>
                  {d.qualification_gaps.length === 0 ? <p className="text-sm text-muted">No recurring gaps found in the postings analysed.</p> : (
                    <div className="flex flex-wrap gap-1.5">{d.qualification_gaps.map((g: any) => <Badge key={g.key} tone="warn" className="!text-xs">{g.skill} · {g.postings} postings</Badge>)}</div>
                  )}
                </Card>
                <Card>
                  <CardTitle hint={d.emerging_note}><span className="inline-flex items-center gap-1.5"><TrendingUp className="h-4 w-4 text-accent" />Emerging skills</span></CardTitle>
                  {d.emerging_skills.length === 0 ? <p className="text-sm text-muted">No trend detected yet.</p> : (
                    <ul className="space-y-1.5 text-[13px]">{d.emerging_skills.map((e: any) => <li key={e.skill} className="flex justify-between"><span>{e.skill} {e.you_have_it && <Badge tone="ok">You have it</Badge>}</span><span className="tabular text-muted">{Math.round(e.earlier_share * 100)}% → {Math.round(e.recent_share * 100)}%</span></li>)}</ul>
                  )}
                </Card>
                <Card>
                  <CardTitle hint="An estimate of how skills you have relate to skills employers ask for.">Transferable skills</CardTitle>
                  {d.transferable_skills.length === 0 ? <p className="text-sm text-muted">Nothing to show yet.</p> : (
                    <ul className="space-y-1.5 text-[13px]">{d.transferable_skills.map((t: any, i: number) => (
                      <li key={i} className="flex items-center gap-2"><span className="font-medium">{t.your_skill}</span><ArrowRight className="h-3.5 w-3.5 text-faint" /><span>{t.applies_to}</span><span className="ml-auto text-xs text-muted">{t.family} · {t.postings}×</span></li>))}
                    </ul>
                  )}
                </Card>
              </div>
            </div>

            <div className="grid gap-5 lg:grid-cols-2">
              <Card>
                <CardTitle hint="From salaries stated in your discovered postings, annualised. Not a market survey.">Salary benchmarks</CardTitle>
                <div className="divide-y divide-line">
                  <Salary s={d.salary.overall} label="All your postings" />
                  {d.salary.target_titles.map((t: any) => <Salary key={t.title} s={t} label={t.title} />)}
                </div>
              </Card>
              <Card>
                <CardTitle hint="Titles outside your targets where your profile scores well."><span className="inline-flex items-center gap-1.5"><Route className="h-4 w-4 text-accent" />Alternative paths</span></CardTitle>
                {d.alternative_titles.length === 0 ? <p className="mb-3 text-sm text-muted">No alternative titles stand out in the postings so far.</p> : (
                  <ul className="mb-4 divide-y divide-line">{d.alternative_titles.map((a: any) => (
                    <li key={a.title} className="flex items-center gap-3 py-2 text-sm"><span className="min-w-0 flex-1 truncate">{a.title}</span><Badge tone="accent">avg match {a.average_match}</Badge><span className="text-xs text-muted">{a.postings} posting{a.postings > 1 ? "s" : ""}</span></li>))}
                  </ul>
                )}
                {d.pathways.map((p: any, i: number) => (
                  <div key={i} className="rounded-xl bg-raised p-3 text-[13px]">
                    <p className="font-medium">{p.from} <ArrowRight className="mx-1 inline h-3.5 w-3.5 text-faint" /> {p.to}</p>
                    <p className="mt-0.5 text-muted">{p.basis}</p>
                    {p.close_gaps?.length > 0 && <p className="mt-1 text-muted">Close first: {p.close_gaps.join(", ")}</p>}
                    {p.note && <p className="mt-1 text-muted">{p.note}</p>}
                  </div>
                ))}
              </Card>
            </div>

            <div className="grid gap-5 lg:grid-cols-2">
              <Card>
                <CardTitle hint="Free courses for the gaps above."><span className="inline-flex items-center gap-1.5"><GraduationCap className="h-4 w-4 text-accent" />Courses</span></CardTitle>
                {d.courses.length === 0 ? <p className="text-sm text-muted">No course suggestions; no recurring gaps were found.</p> : (
                  <ul className="divide-y divide-line">{d.courses.map((c: any, i: number) => <li key={i} className="py-2 text-[13px]"><ExternalA href={c.url}>{c.title}</ExternalA><p className="text-xs text-muted">{c.provider} · for {c.skill} · {c.cost}</p></li>)}</ul>
                )}
              </Card>
              <Card>
                <CardTitle hint="Named in, or relevant to, postings you match. Costs are noted honestly.">Certifications</CardTitle>
                {d.certifications.length === 0 ? <p className="text-sm text-muted">None stand out for your postings.</p> : (
                  <ul className="divide-y divide-line">{d.certifications.map((c: any, i: number) => <li key={i} className="flex items-center gap-3 py-2 text-[13px]"><span className="min-w-0 flex-1">{c.name}<span className="block text-xs text-muted">{c.skill} · {c.relevant_because}</span></span><Badge tone={c.cost.startsWith("free") ? "ok" : "neutral"}>{c.cost}</Badge></li>)}</ul>
                )}
              </Card>
            </div>
          </div>
        )}
      </Async>
    </>
  );
}
