"use client";

import { Check, Lock, Pencil, Plus, Trash2, Upload } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { cleanProfile, PreferencesEditor, ProfileEditor } from "@/components/profile-form";
import { Async, Badge, Button, Card, CardTitle, Confirm, Field, Input, Modal, Notice, PageHeader, Tabs, Textarea, useAction } from "@/components/ui";
import { api, refresh, timeAgo, titleCase, useApi } from "@/lib/api";

type Tab = "profile" | "preferences" | "answers";

export default function ProfilePage() {
  const profile = useApi<any>("/profile");
  const [tab, setTab] = useState<Tab>("profile");
  const [data, setData] = useState<any>(null);
  const [prefs, setPrefs] = useState<any>(null);
  const [parsed, setParsed] = useState<any>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const { busy, run } = useAction();

  useEffect(() => { if (profile.data && !data) { setData(profile.data.data); setPrefs(profile.data.preferences); } }, [profile.data, data]);
  const dirty = profile.data && data && (JSON.stringify(data) !== JSON.stringify(profile.data.data) || JSON.stringify(prefs) !== JSON.stringify(profile.data.preferences));
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const save = () => run("save", async () => {
    const r = await api("/profile", { method: "PUT", body: { data: cleanProfile(data), preferences: prefs } });
    setData(r.data); setPrefs(r.preferences);
    await profile.mutate(r, { revalidate: false });
    await refresh("/dashboard", "/jobs");
  }, "Profile saved. Job matches are being refreshed.");
  const upload = (file: File) => run("import", async () => { const fd = new FormData(); fd.append("file", file); setParsed(await api("/profile/import", { form: fd })); });

  return (
    <>
      <PageHeader title="Professional Profile" subtitle="The single source of truth about you. Jobbr tailors from it and never adds anything that is not here."
        actions={<>
          <Tabs value={tab} onChange={setTab} items={[{ key: "profile", label: "Profile" }, { key: "preferences", label: "Job preferences" }, { key: "answers", label: "Approved answers" }]} />
          {tab !== "answers" && <>
            <input ref={fileRef} type="file" accept=".pdf,.docx,.txt,.md" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
            <Button icon={<Upload className="h-4 w-4" />} loading={busy === "import"} onClick={() => fileRef.current?.click()}>Import résumé</Button>
            <Button variant="primary" icon={<Check className="h-4 w-4" />} disabled={!dirty} loading={busy === "save"} onClick={save}>Save changes</Button>
          </>}
        </>} />
      <Async state={profile} rows={8}>
        {(p) => !data ? null : tab === "profile" ? (
          <>
            <p className="mb-4 text-xs text-muted">{p.years_experience} years of experience calculated from your roles · last saved {timeAgo(p.updated_at)}</p>
            <ProfileEditor data={data} onChange={setData} />
          </>
        ) : tab === "preferences" ? (
          <Card><CardTitle hint="Used for discovery searches, match scoring and the agent's rules.">What you are looking for</CardTitle><PreferencesEditor prefs={prefs} onChange={setPrefs} /></Card>
        ) : <Answers />}
      </Async>
      <Confirm open={!!parsed} onClose={() => setParsed(null)} title="Replace your profile with this résumé?" confirmLabel="Use imported data"
        onConfirm={() => { setData({ ...parsed.parsed }); setParsed(null); setTab("profile"); }}>
        {parsed && <>
          Found {parsed.parsed.experience.length} role(s), {parsed.parsed.education.length} education entr{parsed.parsed.education.length === 1 ? "y" : "ies"} and {parsed.parsed.skills.length} skill(s), read with {parsed.engine} ({parsed.method}).
          <span className="mt-2 block">{parsed.note} Nothing is saved until you press “Save changes”.</span>
        </>}
      </Confirm>
    </>
  );
}

function Answers() {
  const lib = useApi<any>("/answers");
  const [edit, setEdit] = useState<any>(null);
  const { busy, run } = useAction();
  return (
    <Async state={lib} rows={6}>
      {(d) => (
        <div className="space-y-5">
          <Notice>The agent only enters answers you have approved here. For sensitive topics (work authorization, sponsorship, criminal history, disability, veteran status, demographics) it never drafts or guesses: with no approved answer it stops and asks you.</Notice>
          <Card>
            <CardTitle action={<Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setEdit({ question: "", answer: "", key: "" })}>Add answer</Button>}>Your answers</CardTitle>
            {d.answers.length === 0 ? <p className="py-4 text-center text-sm text-muted">No saved answers yet. Add the common ones below so applications do not stall.</p> : (
              <ul className="divide-y divide-line">
                {d.answers.map((a: any) => (
                  <li key={a.id} className="flex items-start gap-3 py-3">
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium">{a.question}</p>
                      <p className="mt-0.5 whitespace-pre-wrap text-[13px] text-muted">{a.answer}</p>
                      <p className="mt-1 flex flex-wrap items-center gap-1.5">
                        {a.sensitive && <Badge tone="warn"><Lock className="h-3 w-3" />Sensitive</Badge>}
                        {a.approved ? <Badge tone="ok">Approved</Badge> : <Badge tone="neutral">Draft · not used until approved</Badge>}
                        <Badge>{titleCase(a.category || "general")}</Badge><span className="text-2xs text-faint">from {a.source} · {timeAgo(a.updated_at)}</span>
                      </p>
                    </div>
                    {!a.approved && <Button size="sm" variant="soft" loading={busy === "ap" + a.id} onClick={() => run("ap" + a.id, async () => { await api(`/answers/${a.id}`, { method: "PATCH", body: { approved: true } }); await lib.mutate(); }, "Approved")}>Approve</Button>}
                    <button aria-label="Edit answer" className="rounded-md p-1.5 text-muted hover:bg-line/60" onClick={() => setEdit(a)}><Pencil className="h-4 w-4" /></button>
                    <button aria-label="Delete answer" className="rounded-md p-1.5 text-muted hover:bg-bad-soft hover:text-bad" onClick={() => run("del" + a.id, async () => { await api(`/answers/${a.id}`, { method: "DELETE" }); await lib.mutate(); }, "Deleted")}><Trash2 className="h-4 w-4" /></button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          {d.suggested.length > 0 && (
            <Card>
              <CardTitle hint="Questions that appear on most application forms.">Commonly asked</CardTitle>
              <ul className="divide-y divide-line">
                {d.suggested.map((s: any) => (
                  <li key={s.key} className="flex items-center gap-3 py-2.5 text-sm"><span className="min-w-0 flex-1">{s.question}</span>{s.sensitive && <Badge tone="warn"><Lock className="h-3 w-3" />Sensitive</Badge>}
                    <Button size="sm" onClick={() => setEdit({ question: s.question, answer: "", key: s.key })}>Answer</Button></li>
                ))}
              </ul>
            </Card>
          )}
          <AnswerModal item={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); lib.mutate(); }} />
        </div>
      )}
    </Async>
  );
}

function AnswerModal({ item, onClose, onSaved }: { item: any; onClose: () => void; onSaved: () => void }) {
  const [q, setQ] = useState("");
  const [a, setA] = useState("");
  const { busy, run } = useAction();
  useEffect(() => { if (item) { setQ(item.question); setA(item.answer); } }, [item]);
  if (!item) return null;
  const save = () => run("save", async () => {
    if (item.id) await api(`/answers/${item.id}`, { method: "PATCH", body: { answer: a, approved: true } });
    else await api("/answers", { body: { question: q, answer: a, key: item.key || "" } });
    onSaved();
  }, "Answer saved and approved");
  return (
    <Modal open onClose={onClose} title={item.id ? "Edit answer" : "Add an approved answer"} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy === "save"} disabled={!q.trim() || !a.trim()} onClick={save}>Save and approve</Button></>}>
      <div className="space-y-3">
        <Field label="Question"><Input value={q} disabled={!!item.id || !!item.key} onChange={(e) => setQ(e.target.value)} placeholder="As it appears on application forms" /></Field>
        <Field label="Your answer" hint="Entered exactly as written. For yes/no questions, write Yes or No."><Textarea rows={4} value={a} onChange={(e) => setA(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}
