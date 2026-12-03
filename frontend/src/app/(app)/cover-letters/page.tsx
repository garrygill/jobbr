"use client";

import { Download, PenLine, Plus } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import React, { Suspense, useEffect, useState } from "react";
import { Async, Badge, Button, Card, EmptyState, Field, Modal, PageHeader, Select, Textarea, useAction } from "@/components/ui";
import { api, cx, fileUrl, fmtDate, refresh, useApi } from "@/lib/api";

function Letters() {
  const params = useSearchParams();
  const list = useApi<any[]>("/cover-letters");
  const [id, setId] = useState<string | null>(params.get("id"));
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const { busy, run } = useAction();
  const cur = list.data?.find((c) => c.id === id) || null;

  useEffect(() => { if (!id && list.data?.length) setId(list.data[0].id); }, [list.data, id]);
  useEffect(() => { if (cur) setText(cur.text); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [cur?.id]);

  const save = () => run("save", async () => { const r = await api(`/cover-letters/${id}/edit`, { body: { text } }); await list.mutate(); setId(r.id); }, "Saved as a new version");
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;

  return (
    <>
      <PageHeader title="Cover Letter Studio" subtitle="Letters are drafted from facts in your profile and the posting. Edit freely; each save is a new version."
        actions={<Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={() => setOpen(true)}>New cover letter</Button>} />
      <Async state={list} rows={5}
        empty={<EmptyState icon={<PenLine className="h-5 w-5" />} title="No cover letters yet" action={<Button size="sm" variant="primary" onClick={() => setOpen(true)}>Write one for a job</Button>}>Pick a discovered job and Jobbr drafts a letter you can edit.</EmptyState>}>
        {(items) => (
          <div className="grid gap-5 lg:grid-cols-7">
            <Card pad={false} className="h-fit lg:col-span-2">
              <ul className="p-1.5">
                {items.map((c) => (
                  <li key={c.id}>
                    <button onClick={() => setId(c.id)} aria-current={id === c.id} className={cx("w-full rounded-lg px-3 py-2.5 text-left", id === c.id ? "bg-accent-soft" : "hover:bg-raised")}>
                      <p className={cx("truncate text-[13px] font-medium", id === c.id && "text-accent-ink")}>{c.title}</p>
                      <p className="flex items-center gap-1.5 text-xs text-muted">v{c.version} · {fmtDate(c.created_at)}{c.submitted && <Badge tone="ok">Submitted</Badge>}</p>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
            <div className="lg:col-span-5">
              {cur && (
                <Card>
                  <div className="mb-3 flex flex-wrap items-center gap-2">
                    <div className="min-w-0 flex-1"><h2 className="truncate text-[15px] font-semibold">{cur.title}</h2>
                      <p className="text-xs text-muted">Version {cur.version} · drafted by {cur.generated_by === "template" ? "built-in template" : cur.generated_by}{cur.submitted ? " · submitted (locked; edits create a new version)" : ""} · <Link className="text-accent-ink hover:underline" href={`/jobs/${cur.job_id}`}>job</Link></p></div>
                    <a className="inline-flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-[13px] font-medium hover:bg-raised" href={fileUrl(`/cover-letters/${cur.id}/download`)}><Download className="h-3.5 w-3.5" />PDF</a>
                  </div>
                  <Textarea aria-label="Cover letter text" rows={18} className="font-[450] leading-relaxed" value={text} onChange={(e) => setText(e.target.value)} />
                  <div className="mt-3 flex items-center gap-3">
                    <span className={cx("text-xs", words > 400 ? "text-warn" : "text-muted")}>{words} words{words > 400 ? " · most recruiters prefer under 400" : ""}</span>
                    <div className="flex-1" />
                    <Button disabled={text === cur.text} onClick={() => setText(cur.text)}>Reset</Button>
                    <Button variant="primary" loading={busy === "save"} disabled={text === cur.text || text.trim().length < 40} onClick={save}>Save new version</Button>
                  </div>
                </Card>
              )}
            </div>
          </div>
        )}
      </Async>
      <NewLetter open={open} onClose={() => setOpen(false)} onCreated={async (nid) => { await list.mutate(); await refresh("/cover-letters"); setId(nid); setOpen(false); }} />
    </>
  );
}

function NewLetter({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (id: string) => void }) {
  const jobs = useApi<any>(open ? "/jobs?view=all&page_size=100&sort=score" : null);
  const [job, setJob] = useState("");
  const { busy, run } = useAction();
  return (
    <Modal open={open} onClose={onClose} title="New cover letter"
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!job} loading={busy === "gen"} onClick={() => run("gen", async () => { const r = await api("/cover-letters/generate", { body: { job_id: job } }); onCreated(r.id); }, "Cover letter drafted")}>Draft letter</Button></>}>
      <Field label="For which job?" hint={jobs.data && jobs.data.items.length === 0 ? "No jobs discovered yet. Find or add a job first." : "Only facts from your profile are used. Nothing is invented."}>
        <Select value={job} onChange={(e) => setJob(e.target.value)}><option value="">Choose a job…</option>{(jobs.data?.items || []).map((j: any) => <option key={j.id} value={j.id}>{j.title} · {j.company}</option>)}</Select>
      </Field>
    </Modal>
  );
}

export default function CoverLettersPage() {
  return <Suspense><Letters /></Suspense>;
}
