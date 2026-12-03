"use client";

import { CalendarDays, CalendarPlus, ClipboardCopy, Download, Inbox, Mail, RefreshCw, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import React, { Suspense, useEffect, useState } from "react";
import { STAGE_LABEL, StageBadge, waitTask } from "@/components/domain";
import { Async, Badge, Button, Card, CardTitle, EmptyState, Field, Input, LinkButton, Modal, Notice, PageHeader, Select, Tabs, Textarea, useAction, useToast } from "@/components/ui";
import { api, cx, fileUrl, fmtDate, refresh, timeAgo, titleCase, useApi } from "@/lib/api";

type Tab = "inbox" | "drafts" | "calendar";
const CAT_TONE: Record<string, "ok" | "bad" | "info" | "warn" | "accent" | "neutral"> = { confirmation: "accent", rejection: "bad", interview: "info", assessment: "warn", offer: "ok", info_request: "warn", recruiter: "accent", job_alert: "neutral", other: "neutral" };

function InboxPage() {
  const params = useSearchParams();
  const router = useRouter();
  const [tab, setTab] = useState<Tab>((params.get("tab") as Tab) || "inbox");
  return (
    <>
      <PageHeader title="Inbox" subtitle="Job-related email, classified and linked to your applications. Replies are drafts until you send them; calendar entries are yours to create."
        actions={<Tabs value={tab} onChange={(t) => { setTab(t); router.replace(`/inbox?tab=${t}`); }} items={[{ key: "inbox", label: "Email" }, { key: "drafts", label: "Drafts" }, { key: "calendar", label: "Calendar" }]} />} />
      {tab === "inbox" && <Emails initial={params.get("email")} />}
      {tab === "drafts" && <Drafts />}
      {tab === "calendar" && <Calendar />}
    </>
  );
}

export default function Page() {
  return <Suspense><InboxPage /></Suspense>;
}

function Emails({ initial }: { initial: string | null }) {
  const [cat, setCat] = useState("");
  const list = useApi<any>(`/emails${cat ? `?category=${cat}` : ""}`, { keepPreviousData: true });
  const [id, setId] = useState<string | null>(initial);
  const [paste, setPaste] = useState(false);
  const { busy, run } = useAction();
  const sync = () => run("sync", async () => { const { task_id } = await api("/emails/sync", { method: "POST" }); const r = await waitTask(task_id); await refresh("/emails", "/applications", "/calendar", "/drafts"); return r; },
    (r: any) => `Sync finished${r?.new != null ? `: ${r.new} new message(s)` : ""}`);

  return (
    <Async state={list} rows={6}>
      {(d) => (
        <>
          {!d.connected && (
            <div className="mb-4"><Notice title="No mailbox connected.">Connect Gmail, Outlook or any IMAP mailbox under <Link className="font-medium underline" href="/integrations">Integrations</Link> (read-only by default), or paste a single email to have it classified.</Notice></div>
          )}
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <Select aria-label="Category" className="w-52" value={cat} onChange={(e) => setCat(e.target.value)}>
              <option value="">All job-related</option>
              {Object.entries<number>(d.counts).map(([k, n]) => <option key={k} value={k}>{titleCase(k)} ({n})</option>)}
            </Select>
            <div className="flex-1" />
            <Button onClick={() => setPaste(true)}>Paste an email</Button>
            <Button variant="primary" icon={<RefreshCw className="h-4 w-4" />} disabled={!d.connected} loading={busy === "sync"} onClick={sync}>Sync now</Button>
          </div>
          {d.items.length === 0 ? (
            <EmptyState icon={<Inbox className="h-5 w-5" />} title="No job-related email yet">Confirmations, rejections, interview invitations, assessments, offers and recruiter messages appear here once a mailbox is synced.</EmptyState>
          ) : (
            <div className="grid gap-5 lg:grid-cols-5">
              <Card pad={false} className="h-fit lg:col-span-2">
                <ul className="scroll-thin max-h-[70vh] divide-y divide-line overflow-y-auto">
                  {d.items.map((e: any) => (
                    <li key={e.id}>
                      <button onClick={() => setId(e.id)} aria-current={id === e.id} className={cx("w-full px-4 py-3 text-left", id === e.id ? "bg-accent-soft/70" : "hover:bg-raised")}>
                        <div className="flex items-center gap-2"><Badge tone={CAT_TONE[e.category]}>{titleCase(e.category)}</Badge><span className="ml-auto text-2xs text-faint">{timeAgo(e.received_at)}</span></div>
                        <p className={cx("mt-1 truncate text-[13px]", e.read ? "font-medium" : "font-semibold")}>{e.subject || "(no subject)"}</p>
                        <p className="truncate text-xs text-muted">{e.from}</p>
                      </button>
                    </li>
                  ))}
                </ul>
              </Card>
              <div className="lg:col-span-3">{id ? <EmailDetail id={id} /> : <Card><EmptyState icon={<Mail className="h-5 w-5" />} title="Select a message">Choose an email to see how it was classified and what it changed.</EmptyState></Card>}</div>
            </div>
          )}
          <PasteModal open={paste} onClose={() => setPaste(false)} onDone={(eid) => { setPaste(false); list.mutate(); setId(eid); }} />
        </>
      )}
    </Async>
  );
}

function EmailDetail({ id }: { id: string }) {
  const em = useApi<any>(`/emails/${id}`);
  const apps = useApi<any>("/applications");
  const { busy, run } = useAction();
  const patch = (key: string, body: any, done: string) => run(key, async () => { await api(`/emails/${id}`, { method: "PATCH", body }); await em.mutate(); await refresh("/applications", "/emails", "/dashboard"); }, done);
  return (
    <Async state={em} rows={6}>
      {(e) => {
        const x = e.extracted || {};
        return (
          <Card>
            <h2 className="text-[15px] font-semibold">{e.subject || "(no subject)"}</h2>
            <p className="mt-0.5 text-[13px] text-muted">{e.from} · {fmtDate(e.received_at, true)}</p>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px]">
              <Badge tone={CAT_TONE[e.category]}>{titleCase(e.category)}</Badge>
              <span className="text-muted">Classification confidence {Math.round((e.confidence || 0) * 100)}%</span>
              {x.evidence && <span className="text-muted">· evidence: “{String(x.evidence).slice(0, 90)}”</span>}
            </div>
            {x.content_flags?.length > 0 && <div className="mt-3"><Notice tone="warn">This message contains hidden text or instruction-like content. It is treated as data only and cannot change an application's status automatically.</Notice></div>}

            <div className="mt-4 rounded-xl border border-line p-3.5">
              <p className="mb-2 text-xs font-semibold text-muted">Linked application</p>
              <div className="flex flex-wrap items-center gap-2">
                <Select aria-label="Linked application" className="w-72 max-w-full" value={e.application_id || ""} onChange={(ev) => patch("link", { application_id: ev.target.value }, ev.target.value ? "Linked" : "Unlinked")}>
                  <option value="">Not linked</option>
                  {(apps.data?.items || []).map((a: any) => <option key={a.id} value={a.id}>{a.job?.title} · {a.job?.company}</option>)}
                </Select>
                {e.application && <><StageBadge stage={e.application.stage} /><Link className="text-[13px] font-medium text-accent-ink hover:underline" href={`/applications/${e.application.id}`}>Open</Link></>}
              </div>
              {x.match_reason && <p className="mt-1.5 text-xs text-muted">Matched by {x.match_reason} ({Math.round((x.match_confidence || 0) * 100)}% confidence).</p>}
              {x.status_updated && <p className="mt-2 text-[13px] text-ok">Status was updated to “{STAGE_LABEL[x.status_updated]}” from this email.</p>}
              {x.status_suggested && e.application_id && (
                <div className="mt-2 flex flex-wrap items-center gap-2 text-[13px]">
                  <span>Suggests “{STAGE_LABEL[x.status_suggested]}”. Not applied automatically: {x.not_applied_reason}.</span>
                  <Button size="sm" variant="soft" loading={busy === "stage"} onClick={() => patch("stage", { apply_suggested_stage: true }, "Status updated")}>Apply this status</Button>
                </div>
              )}
            </div>
            {x.interview && (x.interview.at || x.interview.link) && (
              <div className="mt-3 rounded-xl border border-info/25 bg-info-soft p-3.5 text-[13px]">
                <p className="font-medium text-info">Interview details found</p>
                <p className="mt-0.5">{x.interview.at ? fmtDate(x.interview.at, true) : "Time not detected"}{x.interview.link ? ` · ${x.interview.link}` : ""}</p>
                <p className="mt-0.5 text-muted">Verify against the message before relying on it. A calendar entry was prepared under Calendar.</p>
              </div>
            )}
            <div className="prose-doc scroll-thin mt-4 max-h-[420px] overflow-y-auto rounded-xl bg-raised p-4">{e.body}</div>
            {e.drafts?.length > 0 && <p className="mt-3 text-[13px]"><Link className="font-medium text-accent-ink hover:underline" href="/inbox?tab=drafts">A reply draft is ready for your review →</Link></p>}
          </Card>
        );
      }}
    </Async>
  );
}

function PasteModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: (id: string) => void }) {
  const [f, setF] = useState({ sender: "", subject: "", body: "" });
  const { busy, run } = useAction();
  return (
    <Modal open={open} onClose={onClose} title="Paste an email"
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={f.body.trim().length < 20} loading={busy === "go"}
        onClick={() => run("go", async () => { const r = await api("/emails/import", { body: f }); await refresh("/emails", "/applications", "/calendar", "/drafts"); setF({ sender: "", subject: "", body: "" }); onDone(r.id); }, "Email classified")}>Classify</Button></>}>
      <div className="space-y-3">
        <Field label="From"><Input value={f.sender} onChange={(e) => setF({ ...f, sender: e.target.value })} placeholder="recruiting@company.com" /></Field>
        <Field label="Subject"><Input value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field>
        <Field label="Message"><Textarea rows={8} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function Drafts() {
  const list = useApi<any[]>("/drafts");
  const [id, setId] = useState<string | null>(null);
  const [f, setF] = useState({ to: "", subject: "", body: "" });
  const { busy, run } = useAction();
  const toast = useToast();
  const cur = list.data?.find((d) => d.id === id) || null;
  useEffect(() => { if (!id && list.data?.length) setId(list.data[0].id); }, [list.data, id]);
  useEffect(() => { if (cur) setF({ to: cur.to || "", subject: cur.subject, body: cur.body }); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [cur?.id]);
  const save = async () => { await api(`/drafts/${id}`, { method: "PATCH", body: f }); await list.mutate(); };

  return (
    <Async state={list} rows={5} empty={<EmptyState icon={<Mail className="h-5 w-5" />} title="No drafts">Jobbr drafts replies to interview invitations, information requests and offers, and follow-ups you ask for. Nothing is ever sent on its own.</EmptyState>}>
      {(items) => (
        <div className="grid gap-5 lg:grid-cols-5">
          <Card pad={false} className="h-fit lg:col-span-2">
            <ul className="divide-y divide-line">{items.map((d) => (
              <li key={d.id}><button onClick={() => setId(d.id)} aria-current={id === d.id} className={cx("w-full px-4 py-3 text-left", id === d.id ? "bg-accent-soft/70" : "hover:bg-raised")}>
                <div className="flex items-center gap-2"><Badge tone={d.status === "sent" ? "ok" : "neutral"}>{d.status === "sent" ? "Sent" : titleCase(d.kind)}</Badge><span className="ml-auto text-2xs text-faint">{timeAgo(d.created_at)}</span></div>
                <p className="mt-1 truncate text-[13px] font-medium">{d.subject}</p><p className="truncate text-xs text-muted">{d.to || "No recipient yet"}</p></button></li>))}
            </ul>
          </Card>
          <div className="lg:col-span-3">
            {cur && (
              <Card>
                {cur.status === "sent" ? <Notice tone="ok">Sent {fmtDate(cur.sent_at, true)}.</Notice> : <Notice>This is a draft. It leaves your account only when you press Send, and only if sending is enabled in the agent permissions.</Notice>}
                <div className="mt-4 space-y-3">
                  <Field label="To"><Input type="email" disabled={cur.status === "sent"} value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} placeholder="recipient@company.com" /></Field>
                  <Field label="Subject"><Input disabled={cur.status === "sent"} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field>
                  <Field label="Message"><Textarea rows={12} disabled={cur.status === "sent"} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
                </div>
                {cur.status !== "sent" && (
                  <div className="mt-4 flex flex-wrap gap-2">
                    <Button variant="primary" icon={<Send className="h-4 w-4" />} loading={busy === "send"} disabled={!/\S+@\S+\.\S+/.test(f.to)}
                      onClick={() => run("send", async () => { await save(); await api(`/drafts/${id}/send`, { method: "POST" }); await list.mutate(); await refresh("/applications"); }, "Email sent")}>Send</Button>
                    <Button loading={busy === "save"} onClick={() => run("save", save, "Draft saved")}>Save draft</Button>
                    <Button icon={<ClipboardCopy className="h-4 w-4" />} onClick={async () => { try { await navigator.clipboard.writeText(`${f.subject}\n\n${f.body}`); toast("Copied to clipboard"); } catch { toast("Copy is not available in this browser.", "bad"); } }}>Copy</Button>
                    <div className="flex-1" />
                    <Button variant="ghost" icon={<Trash2 className="h-4 w-4" />} loading={busy === "del"} onClick={() => run("del", async () => { await api(`/drafts/${id}`, { method: "PATCH", body: { status: "discarded" } }); setId(null); await list.mutate(); }, "Draft discarded")}>Discard</Button>
                  </div>
                )}
              </Card>
            )}
          </div>
        </div>
      )}
    </Async>
  );
}

function Calendar() {
  const cal = useApi<any>("/calendar");
  const { busy, run } = useAction();
  return (
    <Async state={cal} rows={5}>
      {(d) => (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card>
            <CardTitle hint="Prepared from emails and your interview details. Nothing is added to your calendar until you choose to.">Interview events</CardTitle>
            {d.events.length === 0 ? <EmptyState icon={<CalendarDays className="h-5 w-5" />} title="No events">Interview invitations detected in email, or dates you enter on an application, appear here.</EmptyState> : (
              <ul className="space-y-3">{d.events.map((e: any) => (
                <li key={e.id} className="rounded-xl border border-line p-3.5">
                  <div className="flex flex-wrap items-center gap-2"><p className="min-w-0 flex-1 font-medium">{e.title}</p><Badge tone={e.status === "created" ? "ok" : "neutral"}>{e.status === "created" ? `In ${titleCase(e.provider || "calendar")}` : "Not in a calendar yet"}</Badge></div>
                  <p className="mt-0.5 text-[13px] text-muted">{fmtDate(e.starts_at, true)}{e.location ? ` · ${e.location}` : ""}</p>
                  {e.notes && <p className="mt-1 text-xs text-muted">{e.notes}</p>}
                  <div className="mt-3 flex flex-wrap gap-2">
                    <a className="inline-flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-[13px] font-medium hover:bg-raised" href={fileUrl(`/calendar/${e.id}/ics`)}><Download className="h-3.5 w-3.5" />.ics file</a>
                    {e.status !== "created" && <Button size="sm" icon={<CalendarPlus className="h-3.5 w-3.5" />} loading={busy === "c" + e.id} onClick={() => run("c" + e.id, async () => { await api(`/calendar/${e.id}/create`, { method: "POST" }); await cal.mutate(); }, "Added to your calendar")}>Add to my calendar</Button>}
                    {e.application_id && <LinkButton size="sm" variant="ghost" href={`/applications/${e.application_id}`}>Application</LinkButton>}
                    <Button size="sm" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} loading={busy === "d" + e.id} onClick={() => run("d" + e.id, async () => { await api(`/calendar/${e.id}`, { method: "DELETE" }); await cal.mutate(); }, "Removed")}>Remove</Button>
                  </div>
                </li>))}
              </ul>
            )}
          </Card>
          <Card>
            <CardTitle hint="Set a date on any application to be reminded here.">Follow-up reminders</CardTitle>
            {d.reminders.length === 0 ? <p className="py-6 text-center text-sm text-muted">No reminders set.</p> : (
              <ul className="divide-y divide-line">{d.reminders.map((r: any) => (
                <li key={r.application_id}><Link href={`/applications/${r.application_id}`} className="flex items-center gap-3 py-2.5 hover:text-accent-ink">
                  <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{r.title}</p><p className="truncate text-xs text-muted">{r.company}</p></div>
                  <Badge tone={r.due ? "warn" : "neutral"}>{r.due ? "Due" : fmtDate(r.follow_up_at)}</Badge></Link></li>))}
              </ul>
            )}
          </Card>
        </div>
      )}
    </Async>
  );
}
