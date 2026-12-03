"use client";

import { ArrowLeft, Bot, Building2, CheckCircle2, CircleAlert, EyeOff, FileText, HelpCircle, MapPin, MessagesSquare, PenLine, RefreshCw, ShieldAlert, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import React from "react";
import { ExternalA, JobFlags, SaveButton, StageBadge } from "@/components/domain";
import { Async, Badge, Bar, BasisTag, Button, Card, CardTitle, Chips, KV, LinkButton, Notice, ScoreRing, useAction } from "@/components/ui";
import { api, fmtDate, refresh, salaryText, titleCase, useApi } from "@/lib/api";

const COMPONENT_LABEL: Record<string, string> = { skills: "Skills", experience: "Experience", education: "Education", salary: "Salary", location: "Location" };
const VERDICT: Record<string, { label: string; tone: "ok" | "accent" | "warn" | "bad" }> = {
  strong: { label: "Strong match", tone: "ok" }, good: { label: "Good match", tone: "accent" }, stretch: { label: "Stretch", tone: "warn" }, weak: { label: "Weak match", tone: "bad" },
};
const REASON: Record<string, string> = {
  asks_for_payment: "Asks applicants to pay money", requests_financial_identity_data: "Asks for bank or identity details up front",
  off_platform_contact: "Directs you to a messaging app", cheque_or_crypto_scheme: "Mentions cheques, wire transfers, gift cards or crypto payment",
  unrealistic_earnings: "Pay looks unrealistic for the work", pressure_tactics: "Pressure to act immediately or no interview", personal_email_contact: "Uses a personal email address for hiring",
  url_shortener: "Uses shortened links", very_short_description: "Very short description", no_company_name: "No employer named", implausible_salary_for_level: "Salary is implausible for the level",
};

export default function JobPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const job = useApi<any>(`/jobs/${id}`);
  const agent = useApi<any>("/agent");
  const { busy, run } = useAction();

  const act = (key: string, fn: () => Promise<any>, done?: string) => run(key, async () => { const r = await fn(); await refresh("/jobs", "/dashboard", "/applications"); return r; }, done);

  return (
    <>
      <Link href="/jobs" className="mb-4 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="h-3.5 w-3.5" />All jobs</Link>
      <Async state={job} rows={8}>
        {(j) => {
          const m = j.match || {};
          const overall = m.overall?.score ?? j.match_score;
          const v = VERDICT[m.verdict] || null;
          const mode = agent.data?.mode || "manual";
          const applied = j.application && !["discovered", "shortlisted"].includes(j.application.stage);
          const applyLabel = mode === "manual" ? "Prepare application" : mode === "assisted" ? "Prepare and fill for my review" : "Apply with agent";
          return (
            <div className="space-y-5">
              <Card>
                <div className="flex flex-wrap items-start gap-5">
                  <ScoreRing score={overall} size={72} label="Match" />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h1 className="text-xl font-semibold tracking-tight">{j.title}</h1>
                      {v && <Badge tone={v.tone}>{v.label}</Badge>}
                      {j.application && <Link href={`/applications/${j.application.id}`}><StageBadge stage={j.application.stage} /></Link>}
                    </div>
                    <p className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
                      <span className="inline-flex items-center gap-1.5"><Building2 className="h-4 w-4" />{j.company || "Employer not named"}</span>
                      {j.location && <span className="inline-flex items-center gap-1.5"><MapPin className="h-4 w-4" />{j.location}</span>}
                      {j.work_mode !== "unknown" && <span className="capitalize">{j.work_mode}</span>}
                      {j.employment_type && <span className="capitalize">{j.employment_type}</span>}
                      <span>{salaryText(j.salary)}</span>
                    </p>
                    <div className="mt-2.5 flex flex-wrap items-center gap-1.5"><JobFlags job={j} /><Badge>{titleCase(j.source)}</Badge>{j.posted_at && <span className="text-xs text-faint">Posted {fmtDate(j.posted_at)}</span>}</div>
                  </div>
                  <SaveButton job={j} />
                </div>
                <div className="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
                  {applied ? <LinkButton variant="primary" href={`/applications/${j.application.id}`}>Open application</LinkButton> : (
                    <Button variant="primary" icon={<Bot className="h-4 w-4" />} loading={busy === "apply"} disabled={j.status === "expired"}
                      onClick={() => act("apply", async () => { const r = await api(`/jobs/${id}/apply`, { method: "POST" }); router.push(`/applications/${r.application_id}`); }, "Application started")}>
                      {applyLabel}
                    </Button>
                  )}
                  <Button icon={<FileText className="h-4 w-4" />} loading={busy === "tailor"}
                    onClick={() => act("tailor", async () => { const r = await api("/resumes/tailor", { body: { job_id: id } }); router.push(`/resume?id=${r.id}`); }, "Tailored résumé created")}>Tailor résumé</Button>
                  <Button icon={<PenLine className="h-4 w-4" />} loading={busy === "letter"}
                    onClick={() => act("letter", async () => { const r = await api("/cover-letters/generate", { body: { job_id: id } }); router.push(`/cover-letters?id=${r.id}`); }, "Cover letter drafted")}>Cover letter</Button>
                  <Button icon={<MessagesSquare className="h-4 w-4" />} loading={busy === "prep"}
                    onClick={() => act("prep", async () => { const r = await api("/interviews", { body: { job_id: id } }); router.push(`/interviews/${r.id}`); }, "Interview prep ready")}>Interview prep</Button>
                  {!j.application && <Button loading={busy === "track"} onClick={() => act("track", async () => { await api(`/jobs/${id}/track`, { method: "POST" }); await job.mutate(); }, "Added to your tracker")}>Track only</Button>}
                  <div className="flex-1" />
                  <Button variant="ghost" icon={<RefreshCw className="h-4 w-4" />} loading={busy === "match"} title="Re-run the match analysis"
                    onClick={() => act("match", async () => { await api(`/jobs/${id}/match`, { body: { use_llm: true } }); await job.mutate(); }, "Match report refreshed")}>Re-analyse</Button>
                  <Button variant="ghost" icon={<EyeOff className="h-4 w-4" />} loading={busy === "dismiss"}
                    onClick={() => act("dismiss", async () => { await api(`/jobs/${id}`, { method: "PATCH", body: { dismissed: !j.dismissed } }); await job.mutate(); }, j.dismissed ? "Restored" : "Dismissed")}>{j.dismissed ? "Restore" : "Dismiss"}</Button>
                </div>
                {j.url && <p className="mt-3 text-[13px]"><ExternalA href={j.apply_url || j.url}>Open the original posting</ExternalA></p>}
              </Card>

              {j.status === "suspicious" && (
                <Notice tone="bad" title="This posting shows scam warning signs.">
                  {(j.flags.fraud_reasons || []).map((r: string) => REASON[r] || titleCase(r)).join(" · ")}. Never pay to apply or share bank details. The agent will not apply to it.
                </Notice>
              )}
              {j.flags.content_flags?.length > 0 && (
                <Notice tone="warn" title="Hidden or instruction-like text was found in this posting.">Jobbr removed it and treats the rest strictly as data. Any application here needs your approval before submission.</Notice>
              )}

              <div className="grid gap-5 lg:grid-cols-5">
                <div className="space-y-5 lg:col-span-3">
                  <Card>
                    <CardTitle hint={m.overall?.explanation}>Match report</CardTitle>
                    {!m.components ? <p className="text-sm text-muted">Not scored yet. Add your profile, then use Re-analyse.</p> : (
                      <ul className="space-y-4">
                        {Object.entries<any>(m.components).map(([k, c]) => (
                          <li key={k}>
                            <div className="mb-1 flex items-center gap-2">
                              <span className="text-sm font-medium">{COMPONENT_LABEL[k] || titleCase(k)}</span>
                              <BasisTag basis={c.basis} />
                              <span className="tabular ml-auto text-sm font-semibold">{c.score == null ? "—" : Math.round(c.score)}</span>
                            </div>
                            {c.score != null && <Bar value={c.score} />}
                            <p className="mt-1.5 text-[13px] text-muted">{c.explanation}</p>
                          </li>
                        ))}
                      </ul>
                    )}
                    {m.semantic && <p className="mt-4 border-t border-line pt-3 text-xs text-muted">Text similarity {Math.round(m.semantic.similarity * 100)}% via {m.semantic.engine} (an estimate; it nudges the score slightly). Analysis method: {m.analysis_method}.</p>}
                  </Card>

                  <Card>
                    <CardTitle hint="Required and preferred qualifications are kept separate. Only required ones can lower your score.">Skills</CardTitle>
                    <div className="space-y-4">
                      <SkillGroup icon={<CheckCircle2 className="h-4 w-4 text-ok" />} label="You have" items={m.matched_skills} tone="ok" empty="No overlapping skills found yet." />
                      <SkillGroup icon={<XCircle className="h-4 w-4 text-bad" />} label="Required, not in your profile" items={m.missing_required} tone="bad" empty="None missing." />
                      <SkillGroup icon={<CircleAlert className="h-4 w-4 text-warn" />} label="Preferred, not in your profile" items={m.missing_preferred} tone="warn" empty="None missing." />
                      {m.transferable?.length > 0 && (
                        <div>
                          <p className="mb-1.5 flex items-center gap-1.5 text-[13px] font-medium"><HelpCircle className="h-4 w-4 text-info" />Transferable <BasisTag basis="estimate" /></p>
                          <ul className="space-y-1 text-[13px] text-muted">
                            {m.transferable.map((t: any, i: number) => <li key={i}>Your <span className="font-medium text-ink">{t.your_skill}</span> relates to <span className="font-medium text-ink">{t.job_skill}</span> ({t.family}){t.required ? "" : " — preferred only"}</li>)}
                          </ul>
                        </div>
                      )}
                    </div>
                  </Card>

                  <Card>
                    <CardTitle>Description</CardTitle>
                    <div className="prose-doc max-h-[520px] overflow-y-auto scroll-thin text-ink/90">{j.description || "No description was provided."}</div>
                  </Card>
                </div>

                <div className="space-y-5 lg:col-span-2">
                  {m.mandatory?.length > 0 && (
                    <Card>
                      <CardTitle hint="Jobbr never guesses these. Confirm them yourself.">Mandatory requirements</CardTitle>
                      <ul className="space-y-3">
                        {m.mandatory.map((x: any, i: number) => (
                          <li key={i} className="text-[13px]">
                            <div className="flex items-start gap-2">
                              {x.status === "likely_met" ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-ok" /> : x.status === "not_met" ? <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-bad" /> : <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-warn" />}
                              <div><p>{x.text}</p>{x.note && <p className="mt-0.5 text-muted">{x.note}</p>}</div>
                            </div>
                          </li>
                        ))}
                      </ul>
                    </Card>
                  )}
                  {m.improvements?.length > 0 && (
                    <Card>
                      <CardTitle hint="Only ever suggests showing what is already true about you.">Suggested improvements</CardTitle>
                      <ul className="list-disc space-y-2 pl-4 text-[13px] text-muted">{m.improvements.map((s: string, i: number) => <li key={i}>{s}</li>)}</ul>
                    </Card>
                  )}
                  <Card>
                    <CardTitle>What the posting asks for</CardTitle>
                    <dl className="divide-y divide-line">
                      <KV label="Experience">{j.analysis?.years_required ? `${j.analysis.years_required}+ years` : "Not stated"}</KV>
                      <KV label="Education">{j.analysis?.degree?.level && j.analysis.degree.level !== "none" ? `${titleCase(j.analysis.degree.level)}${j.analysis.degree.flexible ? " or equivalent" : ""}` : "Not stated"}</KV>
                      <KV label="Seniority"><span className="capitalize">{j.analysis?.seniority || "—"}</span></KV>
                      <KV label="Industry">{j.industry || "—"}</KV>
                    </dl>
                    {j.analysis?.keywords?.length > 0 && <div className="mt-3"><p className="mb-1.5 text-xs text-muted">Employer's terms</p><Chips items={j.analysis.keywords} max={12} /></div>}
                    {j.analysis?.responsibilities?.length > 0 && (
                      <div className="mt-4"><p className="mb-1.5 text-xs text-muted">Responsibilities</p><ul className="list-disc space-y-1 pl-4 text-[13px]">{j.analysis.responsibilities.slice(0, 6).map((r: string, i: number) => <li key={i}>{r}</li>)}</ul></div>
                    )}
                  </Card>
                </div>
              </div>
            </div>
          );
        }}
      </Async>
    </>
  );
}

function SkillGroup({ icon, label, items, tone, empty }: { icon: React.ReactNode; label: string; items?: string[]; tone: "ok" | "bad" | "warn"; empty: string }) {
  return (
    <div>
      <p className="mb-1.5 flex items-center gap-1.5 text-[13px] font-medium">{icon}{label}</p>
      {items?.length ? <Chips items={items} tone={tone} /> : <p className="text-[13px] text-muted">{empty}</p>}
    </div>
  );
}
