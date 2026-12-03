"use client";

import { MessagesSquare, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useState } from "react";
import { StageBadge } from "@/components/domain";
import { Async, Button, Card, EmptyState, Field, Modal, PageHeader, Select, useAction } from "@/components/ui";
import { api, fmtDate, useApi } from "@/lib/api";

export default function InterviewsPage() {
  const router = useRouter();
  const list = useApi<any[]>("/interviews");
  const [open, setOpen] = useState(false);
  const { busy, run } = useAction();
  return (
    <>
      <PageHeader title="Interview Prep" subtitle="Company notes, likely questions, STAR drafts from your real experience, and mock interviews with structured feedback."
        actions={<Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={() => setOpen(true)}>New prep pack</Button>} />
      <Async state={list} rows={4}
        empty={<EmptyState icon={<MessagesSquare className="h-5 w-5" />} title="No prep packs yet" action={<Button size="sm" variant="primary" onClick={() => setOpen(true)}>Prepare for a job</Button>}>
          A prep pack is created automatically when an interview is scheduled. You can also create one for any job.</EmptyState>}>
        {(items) => (
          <div className="grid gap-4 md:grid-cols-2">
            {items.map((p) => (
              <Card key={p.id} className="flex flex-col">
                <div className="flex items-start gap-2">
                  <Link href={`/interviews/${p.id}`} className="min-w-0 flex-1"><h2 className="truncate font-semibold hover:text-accent-ink">{p.title}</h2></Link>
                  <button aria-label={`Delete prep for ${p.title}`} className="rounded-md p-1.5 text-muted hover:bg-bad-soft hover:text-bad" disabled={busy === p.id}
                    onClick={() => run(p.id, async () => { await api(`/interviews/${p.id}`, { method: "DELETE" }); await list.mutate(); }, "Prep pack deleted")}><Trash2 className="h-4 w-4" /></button>
                </div>
                <p className="mt-1 flex flex-wrap items-center gap-2 text-[13px] text-muted">
                  {p.stage && <StageBadge stage={p.stage} />}
                  {p.interview?.at ? <span>Interview {fmtDate(p.interview.at, true)}</span> : <span>Created {fmtDate(p.created_at)}</span>}
                  <span>· {p.mock_sessions} mock session{p.mock_sessions === 1 ? "" : "s"}</span>
                </p>
                <div className="mt-4 flex gap-2"><Button size="sm" variant="soft" onClick={() => router.push(`/interviews/${p.id}`)}>Open prep</Button></div>
              </Card>
            ))}
          </div>
        )}
      </Async>
      <NewPrep open={open} onClose={() => setOpen(false)} onCreated={(id) => router.push(`/interviews/${id}`)} />
    </>
  );
}

function NewPrep({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (id: string) => void }) {
  const jobs = useApi<any>(open ? "/jobs?view=all&page_size=100&sort=score" : null);
  const [job, setJob] = useState("");
  const { busy, run } = useAction();
  return (
    <Modal open={open} onClose={onClose} title="New prep pack"
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!job} loading={busy === "go"} onClick={() => run("go", async () => { const r = await api("/interviews", { body: { job_id: job } }); onCreated(r.id); }, "Prep pack ready")}>Create</Button></>}>
      <Field label="Which job?" hint={jobs.data && jobs.data.items.length === 0 ? "No jobs discovered yet." : undefined}>
        <Select value={job} onChange={(e) => setJob(e.target.value)}><option value="">Choose a job…</option>{(jobs.data?.items || []).map((j: any) => <option key={j.id} value={j.id}>{j.title} · {j.company}</option>)}</Select>
      </Field>
    </Modal>
  );
}
