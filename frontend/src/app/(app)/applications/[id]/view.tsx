"use client";

import { ArrowLeft, Bot, CalendarPlus, Download, FileText, Mail, MessagesSquare, PenLine, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import React, { useEffect, useState } from "react";
import { ExternalA, STAGE_LABEL, StageBadge } from "@/components/domain";
import { InterventionCard } from "@/components/interventions";
import { Async, Badge, Button, Card, CardTitle, Confirm, Field, Input, KV, LinkButton, ScoreRing, Select, Textarea, useAction } from "@/components/ui";
import { api, fileUrl, fmtDate, refresh, timeAgo, titleCase, useApi } from "@/lib/api";

export default function ApplicationPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const app = useApi<any>(`/applications/${id}`, { refreshInterval: 6000 });
  const { busy, run } = useAction();
  const [notes, setNotes] = useState<string | null>(null);
  const [follow, setFollow] = useState("");
  const [iv, setIv] = useState({ at: "", location: "", interviewer: "", link: "", notes: "" });
  const [del, setDel] = useState(false);
  const [note, setNote] = useState("");

  useEffect(() => {
    if (!app.data) return;
    setNotes((n) => (n === null ? app.data.notes || "" : n));
    setFollow((f) => f || (app.data.follow_up_at || "").slice(0, 10));
    setIv((x) => (x.at || x.location || x.interviewer ? x : { at: "", location: "", interviewer: "", link: "", notes: "", ...(app.data.interview || {}) }));
  }, [app.data]);

  const patch = (key: string, body: any, done: string) => run(key, async () => { await api(`/applications/${id}`, { method: "PATCH", body }); await app.mutate(); await refresh("/applications", "/dashboard", "/calendar"); }, done);

  return (
    <>
      <Link href="/applications" className="mb-4 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="h-3.5 w-3.5" />All applications</Link>
      <Async state={app} rows={8}>
        {(a) => {
          const pending = a.interventions.filter((i: any) => i.status === "pending");
          const activeRun = a.runs.find((r: any) => ["queued", "running"].includes(r.status));
          const canRetry = ["discovered", "shortlisted", "preparing", "awaiting_approval"].includes(a.stage) && !activeRun && pending.length === 0;
          return (
            <div className="space-y-5">
              <Card>
                <div className="flex flex-wrap items-start gap-4">
                  <ScoreRing score={a.job.match_score} size={56} label="Match" />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2"><h1 className="text-xl font-semibold tracking-tight">{a.job.title}</h1><StageBadge stage={a.stage} /><Badge className="capitalize">{a.mode} mode</Badge></div>
                    <p className="mt-1 text-sm text-muted">{a.job.company} · {a.job.location || "Location not listed"}{a.applied_at ? ` · Applied ${fmtDate(a.applied_at)}` : ""}</p>
                    <p className="mt-1.5 flex flex-wrap gap-x-4 text-[13px]"><Link className="font-medium text-accent-ink hover:underline" href={`/jobs/${a.job.id}`}>View job and match report</Link>{a.job.apply_url && <ExternalA href={a.job.apply_url}>Employer page</ExternalA>}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Select aria-label="Change stage" className="w-52" value={a.stage} disabled={busy === "stage"}
                      onChange={(e) => patch("stage", { stage: e.target.value, override: !a.allowed_stages.includes(e.target.value) }, `Moved to ${STAGE_LABEL[e.target.value]}`)}>
                      <option value={a.stage}>{STAGE_LABEL[a.stage]}</option>
                      <optgroup label="Next steps">{a.allowed_stages.map((s: string) => <option key={s} value={s}>{STAGE_LABEL[s]}</option>)}</optgroup>
                      <optgroup label="Manual correction">{Object.keys(STAGE_LABEL).filter((s) => s !== a.stage && !a.allowed_stages.includes(s)).map((s) => <option key={s} value={s}>{STAGE_LABEL[s]}</option>)}</optgroup>
                    </Select>
                  </div>
                </div>
                {(activeRun || canRetry) && (
                  <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4 text-sm">
                    {activeRun ? <><Bot className="h-4 w-4 animate-pulse text-accent" /><span className="text-muted">{activeRun.current_step || "The agent is working on this application"}</span><LinkButton size="sm" href="/agent">Watch live</LinkButton></> : (
                      <Button size="sm" variant="primary" icon={<Bot className="h-4 w-4" />} loading={busy === "apply"}
                        onClick={() => run("apply", async () => { await api(`/jobs/${a.job.id}/apply`, { method: "POST" }); await app.mutate(); }, "The agent picked this application up again")}>Continue with agent</Button>
                    )}
                  </div>
                )}
              </Card>

              {pending.map((p: any) => <InterventionCard key={p.id} iv={p} showJob={false} onDone={() => app.mutate()} />)}

              <div className="grid gap-5 lg:grid-cols-5">
                <div className="space-y-5 lg:col-span-3">
                  <Card>
                    <CardTitle hint="The exact versions tied to this application.">Documents</CardTitle>
                    <ul className="divide-y divide-line">
                      <li className="flex flex-wrap items-center gap-3 py-2.5">
                        <FileText className="h-4 w-4 text-muted" />
                        {a.resume ? <><div className="min-w-0 flex-1"><Link href={`/resume?id=${a.resume.id}`} className="font-medium hover:text-accent-ink">{a.resume.title} · v{a.resume.version}</Link>
                          <p className="text-xs text-muted">Simulated review score {a.resume.score != null ? Math.round(a.resume.score) : "—"}{a.resume.submitted ? " · submitted" : ""}</p></div>
                          <a className="inline-flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-[13px] font-medium hover:bg-raised" href={fileUrl(`/resumes/${a.resume.id}/download?format=pdf`)}><Download className="h-3.5 w-3.5" />PDF</a>
                          <a className="inline-flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-[13px] font-medium hover:bg-raised" href={fileUrl(`/resumes/${a.resume.id}/download?format=docx`)}><Download className="h-3.5 w-3.5" />DOCX</a></>
                          : <span className="flex-1 text-sm text-muted">No résumé prepared yet.</span>}
                      </li>
                      <li className="flex flex-wrap items-center gap-3 py-2.5">
                        <PenLine className="h-4 w-4 text-muted" />
                        {a.cover_letter ? <><div className="min-w-0 flex-1"><Link href={`/cover-letters?id=${a.cover_letter.id}`} className="font-medium hover:text-accent-ink">Cover letter · v{a.cover_letter.version}</Link></div>
                          <a className="inline-flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-[13px] font-medium hover:bg-raised" href={fileUrl(`/cover-letters/${a.cover_letter.id}/download`)}><Download className="h-3.5 w-3.5" />PDF</a></>
                          : <span className="flex-1 text-sm text-muted">No cover letter prepared yet.</span>}
                      </li>
                    </ul>
                    {a.confirmation?.number || a.confirmation?.text ? (
                      <div className="mt-3 rounded-xl border border-ok/25 bg-ok-soft p-3 text-[13px]">
                        <p className="font-medium text-ok">Submission confirmed{a.confirmation.number ? ` · ${a.confirmation.number}` : ""}</p>
                        <p className="mt-0.5 text-ink/80">{a.confirmation.text}</p>
                        {a.has_confirmation_screenshot && <a className="mt-1 inline-block font-medium text-accent-ink hover:underline" href={fileUrl(`/applications/${id}/confirmation.png`)} target="_blank" rel="noopener noreferrer">View confirmation screenshot</a>}
                      </div>
                    ) : null}
                  </Card>

                  {a.answers?.length > 0 && (
                    <Card>
                      <CardTitle hint="What was entered on the employer's form, and where each value came from.">Answers on the form</CardTitle>
                      <dl className="divide-y divide-line">
                        {a.answers.map((x: any, i: number) => (
                          <div key={i} className="grid gap-1 py-2.5 sm:grid-cols-5 sm:gap-4">
                            <dt className="text-[13px] text-muted sm:col-span-2">{x.field}</dt>
                            <dd className="text-[13px] sm:col-span-3"><span className="whitespace-pre-wrap">{x.value}</span> <Badge tone={x.source?.includes("draft") ? "warn" : "neutral"}>{x.source}</Badge></dd>
                          </div>
                        ))}
                      </dl>
                    </Card>
                  )}

                  <Card>
                    <CardTitle>Timeline</CardTitle>
                    <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (note.trim()) run("note", async () => { await api(`/applications/${id}/notes`, { body: { text: note } }); setNote(""); await app.mutate(); }); }}>
                      <Input aria-label="Add a note to the timeline" placeholder="Add a note (call with recruiter, referral, …)" value={note} onChange={(e) => setNote(e.target.value)} />
                      <Button type="submit" loading={busy === "note"} disabled={!note.trim()}>Add</Button>
                    </form>
                    <ol className="relative space-y-4 border-l border-line pl-5">
                      {a.events.map((e: any) => (
                        <li key={e.id} className="relative">
                          <span className="absolute -left-[25px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-surface bg-accent" />
                          <p className="text-sm">{e.summary}</p>
                          <p className="text-xs text-muted">{fmtDate(e.at, true)} · <span className="capitalize">{e.actor}</span>{e.detail?.manual_correction ? " · manual correction" : ""}</p>
                        </li>
                      ))}
                    </ol>
                  </Card>
                </div>

                <div className="space-y-5 lg:col-span-2">
                  <Card>
                    <CardTitle>Notes</CardTitle>
                    <Textarea aria-label="Notes" rows={4} value={notes ?? ""} onChange={(e) => setNotes(e.target.value)} placeholder="Private notes about this application" />
                    <Button className="mt-2" size="sm" loading={busy === "notes"} disabled={(notes ?? "") === (a.notes || "")} onClick={() => patch("notes", { notes }, "Notes saved")}>Save notes</Button>
                  </Card>
                  <Card>
                    <CardTitle hint="Drafts only. Nothing is sent without your action.">Follow-up</CardTitle>
                    <Field label="Remind me on"><Input type="date" value={follow} onChange={(e) => setFollow(e.target.value)} /></Field>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Button size="sm" loading={busy === "follow"} onClick={() => patch("follow", { follow_up_at: follow ? `${follow}T09:00:00` : "" }, follow ? "Reminder set" : "Reminder cleared")}>Save reminder</Button>
                      <Button size="sm" icon={<Mail className="h-3.5 w-3.5" />} loading={busy === "draft"} onClick={() => run("draft", async () => { await api(`/applications/${id}/follow-up`, { method: "POST" }); router.push("/inbox?tab=drafts"); }, "Follow-up drafted")}>Draft follow-up email</Button>
                    </div>
                  </Card>
                  <Card>
                    <CardTitle>Interview</CardTitle>
                    <div className="space-y-3">
                      <Field label="Date and time"><Input type="datetime-local" value={(iv.at || "").slice(0, 16)} onChange={(e) => setIv({ ...iv, at: e.target.value })} /></Field>
                      <Field label="Interviewer"><Input value={iv.interviewer || ""} onChange={(e) => setIv({ ...iv, interviewer: e.target.value })} /></Field>
                      <Field label="Location or link"><Input value={iv.location || ""} onChange={(e) => setIv({ ...iv, location: e.target.value })} /></Field>
                    </div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Button size="sm" loading={busy === "iv"} onClick={() => patch("iv", { interview: iv }, "Interview details saved")}>Save</Button>
                      <Button size="sm" icon={<CalendarPlus className="h-3.5 w-3.5" />} disabled={!iv.at} loading={busy === "cal"}
                        onClick={() => run("cal", async () => { await api("/calendar", { body: { application_id: id, title: `Interview: ${a.job.title} at ${a.job.company}`, starts_at: iv.at, location: iv.location || "", notes: iv.interviewer ? `Interviewer: ${iv.interviewer}` : "" } }); router.push("/inbox?tab=calendar"); }, "Calendar entry prepared")}>Add to calendar</Button>
                      {a.interview_prep_id ? <LinkButton size="sm" href={`/interviews/${a.interview_prep_id}`} icon={<MessagesSquare className="h-3.5 w-3.5" />}>Open prep</LinkButton> : (
                        <Button size="sm" icon={<MessagesSquare className="h-3.5 w-3.5" />} loading={busy === "prep"} onClick={() => run("prep", async () => { const r = await api("/interviews", { body: { application_id: id } }); router.push(`/interviews/${r.id}`); }, "Interview prep ready")}>Prepare</Button>
                      )}
                    </div>
                  </Card>
                  {a.emails.length > 0 && (
                    <Card>
                      <CardTitle>Related email</CardTitle>
                      <ul className="space-y-2">{a.emails.map((e: any) => <li key={e.id}><Link href={`/inbox?email=${e.id}`} className="block rounded-lg px-2 py-1.5 hover:bg-raised"><p className="truncate text-[13px] font-medium">{e.subject}</p><p className="text-xs text-muted">{titleCase(e.category)} · {timeAgo(e.received_at)}</p></Link></li>)}</ul>
                    </Card>
                  )}
                  <Card>
                    <CardTitle>Record</CardTitle>
                    <dl className="divide-y divide-line">
                      <KV label="Created">{fmtDate(a.created_at, true)}</KV><KV label="Last update">{timeAgo(a.updated_at)}</KV><KV label="Agent runs">{a.runs.length ? <Link className="text-accent-ink hover:underline" href="/agent/activity">{a.runs.length}</Link> : 0}</KV>
                    </dl>
                    <Button className="mt-3" size="sm" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={() => setDel(true)}>Remove from tracker</Button>
                  </Card>
                </div>
              </div>
              <Confirm open={del} onClose={() => setDel(false)} danger title="Remove this application?" confirmLabel="Remove" busy={busy === "del"}
                onConfirm={() => run("del", async () => { await api(`/applications/${id}`, { method: "DELETE" }); await refresh("/applications", "/dashboard"); router.push("/applications"); }, "Removed")}>
                The job stays in your discovered jobs. Submitted applications cannot be removed; mark them withdrawn instead.
              </Confirm>
            </div>
          );
        }}
      </Async>
    </>
  );
}
