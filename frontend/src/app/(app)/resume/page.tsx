"use client";

import { Check, Download, FileText, Hammer, Lightbulb, Pencil, Plus, Sparkles, Upload, Wand2, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { ReviewPanel, TextDiff } from "@/components/review";
import { Async, Badge, Button, Card, CardTitle, EmptyState, Field, Input, LinkButton, Modal, Notice, PageHeader, ScoreRing, Select, Tabs, TagInput, Textarea, useAction } from "@/components/ui";
import { api, cx, fileUrl, fmtDate, refresh, useApi } from "@/lib/api";

type Tab = "documents" | "builder" | "enhancer";

function Studio() {
  const params = useSearchParams();
  const router = useRouter();
  const [tab, setTab] = useState<Tab>((params.get("tab") as Tab) || "documents");
  return (
    <>
      <PageHeader title="Resume Studio" subtitle="Build your master résumé, improve it, and keep every tailored version. Jobbr only rephrases and reorders what is true in your profile."
        actions={<Tabs value={tab} onChange={(t) => { setTab(t); router.replace(`/resume?tab=${t}`); }} items={[{ key: "documents", label: "Résumés" }, { key: "builder", label: "AI Builder" }, { key: "enhancer", label: "AI Enhancer" }]} />} />
      {tab === "documents" && <Documents selected={params.get("id")} />}
      {tab === "builder" && <Builder onDone={() => setTab("documents")} />}
      {tab === "enhancer" && <Enhancer />}
    </>
  );
}

export default function ResumePage() {
  return <Suspense><Studio /></Suspense>;
}

// ------------------------------------------------------------------ documents

function Documents({ selected }: { selected: string | null }) {
  const list = useApi<any[]>("/resumes");
  const [id, setId] = useState<string | null>(selected);
  const { busy, run } = useAction();
  useEffect(() => { if (!id && list.data?.length) setId(list.data[0].id); }, [list.data, id]);
  useEffect(() => { if (selected) setId(selected); }, [selected]);
  const groups = useMemo(() => {
    const m = new Map<string, { label: string; items: any[] }>();
    (list.data || []).forEach((r) => {
      const k = r.kind === "master" ? "master" : r.job_id || r.id;
      if (!m.has(k)) m.set(k, { label: r.kind === "master" ? "Master résumé" : r.job ? `${r.job.title} · ${r.job.company}` : r.title, items: [] });
      m.get(k)!.items.push(r);
    });
    return [...m.entries()].sort(([a], [b]) => (a === "master" ? -1 : b === "master" ? 1 : 0));
  }, [list.data]);

  return (
    <Async state={list} rows={6}
      empty={<EmptyState icon={<FileText className="h-5 w-5" />} title="No résumés yet"
        action={<><Button size="sm" variant="primary" loading={busy === "master"} onClick={() => run("master", async () => { const r = await api("/resume/builder/master", { method: "POST" }); await list.mutate(); setId(r.id); }, "Master résumé created")}>Create from my profile</Button><LinkButton size="sm" href="/profile">Import or edit profile</LinkButton></>}>
        Your master résumé is generated from your profile. Tailored versions are created per job and kept as numbered versions.</EmptyState>}>
      {() => (
        <div className="grid gap-5 lg:grid-cols-7">
          <div className="space-y-4 lg:col-span-2">
            <Button className="w-full" icon={<Plus className="h-4 w-4" />} loading={busy === "master"}
              onClick={() => run("master", async () => { const r = await api("/resume/builder/master", { method: "POST" }); await list.mutate(); setId(r.id); }, "New master version created from your profile")}>New master version from profile</Button>
            {groups.map(([k, g]) => (
              <Card key={k} pad={false}>
                <p className="truncate border-b border-line px-4 py-2.5 text-[13px] font-semibold">{g.label}</p>
                <ul className="p-1.5">
                  {g.items.map((r) => (
                    <li key={r.id}>
                      <button onClick={() => setId(r.id)} aria-current={id === r.id}
                        className={cx("flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px]", id === r.id ? "bg-accent-soft text-accent-ink" : "hover:bg-raised")}>
                        <span className="font-medium">v{r.version}</span>
                        <span className="min-w-0 flex-1 truncate text-muted">{fmtDate(r.created_at)}</span>
                        {r.submitted && <Badge tone="ok">Submitted</Badge>}
                        {r.score != null && <span className="tabular text-xs font-semibold">{Math.round(r.score)}</span>}
                      </button>
                    </li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>
          <div className="lg:col-span-5">{id ? <Viewer id={id} onNew={(nid) => { list.mutate(); setId(nid); }} /> : null}</div>
        </div>
      )}
    </Async>
  );
}

function Viewer({ id, onNew }: { id: string; onNew: (id: string) => void }) {
  const r = useApi<any>(`/resumes/${id}`);
  const [tab, setTab] = useState<"preview" | "review" | "compare">("preview");
  const [edit, setEdit] = useState(false);
  return (
    <Async state={r} rows={8}>
      {(d) => (
        <Card>
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <ScoreRing score={d.score} label="Simulated review score" />
            <div className="min-w-0 flex-1">
              <h2 className="truncate text-[15px] font-semibold">{d.title}</h2>
              <p className="text-[13px] text-muted">Version {d.version} · {fmtDate(d.created_at, true)}{d.submitted ? " · submitted to employer (locked)" : ""}{d.job_id && <> · <Link className="text-accent-ink hover:underline" href={`/jobs/${d.job_id}`}>job</Link></>}</p>
            </div>
            <Button size="sm" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setEdit(true)}>Edit</Button>
            <a className="inline-flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-[13px] font-medium hover:bg-raised" href={fileUrl(`/resumes/${id}/download?format=pdf`)}><Download className="h-3.5 w-3.5" />PDF</a>
            <a className="inline-flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-[13px] font-medium hover:bg-raised" href={fileUrl(`/resumes/${id}/download?format=docx`)}><Download className="h-3.5 w-3.5" />DOCX</a>
          </div>
          <Tabs className="mb-4" value={tab} onChange={setTab} items={[{ key: "preview", label: "Preview" }, { key: "review", label: "Simulated review" }, { key: "compare", label: d.parent ? `Compare with v${d.parent.version}` : "Compare with master" }]} />
          {tab === "preview" && (
            <>
              {d.changes?.length > 0 && <div className="mb-3 rounded-xl bg-accent-soft/60 p-3"><p className="mb-1 text-xs font-semibold text-accent-ink">Changes in this version</p><ul className="list-disc space-y-0.5 pl-4 text-[13px]">{d.changes.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></div>}
              <div className="prose-doc scroll-thin max-h-[640px] overflow-y-auto rounded-xl border border-line bg-raised p-5 font-[450]">{d.text}</div>
              <p className="mt-2 text-xs text-muted">Single-column layout with standard headings and real text, so applicant tracking systems can read it. No hidden text is ever added.</p>
            </>
          )}
          {tab === "review" && <ReviewPanel review={d.review} />}
          {tab === "compare" && <TextDiff before={d.parent?.text || d.master_text} after={d.text} />}
          {edit && <EditModal doc={d} onClose={() => setEdit(false)} onSaved={(nid) => { setEdit(false); onNew(nid); }} />}
        </Card>
      )}
    </Async>
  );
}

function EditModal({ doc, onClose, onSaved }: { doc: any; onClose: () => void; onSaved: (id: string) => void }) {
  const [c, setC] = useState<any>(() => JSON.parse(JSON.stringify(doc.content)));
  const { busy, run } = useAction();
  const save = () => run("save", async () => { const r = await api(`/resumes/${doc.id}/edit`, { body: { content: c, note: "Edited by you" } }); await refresh("/resumes"); onSaved(r.id); }, "Saved as a new version");
  return (
    <Modal open onClose={onClose} title="Edit résumé" wide footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy === "save"} onClick={save}>Save as new version</Button></>}>
      <div className="space-y-4">
        <Notice>Edits create a new version; earlier versions, including any sent to an employer, never change. To change facts everywhere, edit your <Link href="/profile" className="font-medium underline">profile</Link>.</Notice>
        <Field label="Summary"><Textarea rows={3} value={c.summary || ""} onChange={(e) => setC({ ...c, summary: e.target.value })} /></Field>
        <Field label="Skills"><TagInput value={c.skills || []} onChange={(v) => setC({ ...c, skills: v })} /></Field>
        {(c.experience || []).map((e: any, i: number) => (
          <Field key={i} label={`${e.title} · ${e.company}`} hint="One bullet per line">
            <Textarea rows={Math.max(3, e.bullets.length + 1)} value={e.bullets.join("\n")}
              onChange={(ev) => { const exp = [...c.experience]; exp[i] = { ...e, bullets: ev.target.value.split("\n") }; setC({ ...c, experience: exp }); }}
              onBlur={() => { const exp = [...c.experience]; exp[i] = { ...e, bullets: e.bullets.map((b: string) => b.trim()).filter(Boolean) }; setC({ ...c, experience: exp }); }} />
          </Field>
        ))}
      </div>
    </Modal>
  );
}

// ------------------------------------------------------------------ AI builder

function Builder({ onDone }: { onDone: () => void }) {
  const profile = useApi<any>("/profile");
  const fileRef = useRef<HTMLInputElement>(null);
  const [role, setRole] = useState("new");
  const [form, setForm] = useState({ title: "", company: "", start: "", end: "", notes: "" });
  const [bullets, setBullets] = useState<string[] | null>(null);
  const [engine, setEngine] = useState("");
  const { busy, run } = useAction();

  const exp: any[] = profile.data?.data.experience || [];
  const current = role === "new" ? null : exp[Number(role)];
  const title = current ? current.title : form.title, company = current ? current.company : form.company;

  const generate = () => run("gen", async () => {
    const r = await api("/resume/builder/bullets", { body: { notes: form.notes, title, company } });
    setBullets(r.bullets);
    setEngine(r.engine);
  });
  const addToProfile = () => run("add", async () => {
    const data = JSON.parse(JSON.stringify(profile.data.data));
    const clean = (bullets || []).map((b) => b.trim()).filter(Boolean);
    if (current) data.experience[Number(role)].bullets = [...data.experience[Number(role)].bullets, ...clean];
    else data.experience.unshift({ title: form.title, company: form.company, location: "", start: form.start, end: form.end, current: !form.end, bullets: clean, skills: [] });
    await api("/profile", { method: "PUT", body: { data } });
    await profile.mutate();
    setBullets(null);
    setForm({ title: "", company: "", start: "", end: "", notes: "" });
  }, "Added to your profile");
  const importFile = (file: File) => run("import", async () => {
    const fd = new FormData();
    fd.append("file", file);
    const r = await api("/profile/import", { form: fd });
    await api("/profile", { method: "PUT", body: { data: r.parsed } });
    await profile.mutate();
  }, "Résumé imported into your profile. Review it under Profile.");

  return (
    <Async state={profile} rows={6}>
      {(p) => (
        <div className="grid gap-5 lg:grid-cols-5">
          <div className="space-y-5 lg:col-span-3">
            <Card>
              <CardTitle hint="Describe a job in your own words. Jobbr turns the notes into résumé bullets using only what you wrote.">1. Turn notes into bullets</CardTitle>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field className="sm:col-span-2" label="Role">
                  <Select value={role} onChange={(e) => { setRole(e.target.value); setBullets(null); }}>
                    <option value="new">A role not yet in my profile</option>
                    {exp.map((e, i) => <option key={i} value={i}>{e.title} · {e.company}</option>)}
                  </Select>
                </Field>
                {role === "new" && <>
                  <Field label="Job title"><Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
                  <Field label="Employer"><Input value={form.company} onChange={(e) => setForm({ ...form, company: e.target.value })} /></Field>
                  <Field label="Start" hint="Month and year"><Input type="month" value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value })} /></Field>
                  <Field label="End" hint="Leave empty if current"><Input type="month" value={form.end} onChange={(e) => setForm({ ...form, end: e.target.value })} /></Field>
                </>}
                <Field className="sm:col-span-2" label="What did you do there?" hint="Plain notes are fine: tasks, tools, results, numbers you know are true.">
                  <Textarea rows={6} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder={"ran the weekly sales report in excel\nmoved reporting to tableau, saved the team about 5 hours a week\ntrained 3 new analysts"} />
                </Field>
              </div>
              <Button className="mt-3" variant="primary" icon={<Wand2 className="h-4 w-4" />} loading={busy === "gen"} disabled={form.notes.trim().length < 12 || (role === "new" && !form.title.trim())} onClick={generate}>Write bullets</Button>
            </Card>

            {bullets && (
              <Card>
                <CardTitle hint={`Written by: ${engine === "rules" ? "built-in rules (no model running)" : engine}. Edit freely. Add real numbers yourself where you have them.`}>2. Review and add</CardTitle>
                {bullets.length === 0 ? <p className="text-sm text-muted">Nothing usable came out of those notes. Add a little more detail.</p> : (
                  <ul className="space-y-2">
                    {bullets.map((b, i) => (
                      <li key={i} className="flex gap-2">
                        <Textarea aria-label={`Bullet ${i + 1}`} rows={2} className="min-h-0" value={b} onChange={(e) => setBullets(bullets.map((x, k) => (k === i ? e.target.value : x)))} />
                        <button aria-label="Remove bullet" className="rounded-lg p-2 text-muted hover:bg-bad-soft hover:text-bad" onClick={() => setBullets(bullets.filter((_, k) => k !== i))}><X className="h-4 w-4" /></button>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="mt-3 flex gap-2"><Button variant="primary" loading={busy === "add"} disabled={!bullets.some((b) => b.trim())} onClick={addToProfile}>Add to my profile</Button><Button onClick={() => setBullets(null)}>Discard</Button></div>
              </Card>
            )}
          </div>

          <div className="space-y-5 lg:col-span-2">
            <Card>
              <CardTitle hint="Already have a résumé? Import it and skip the typing.">Start from a file</CardTitle>
              <input ref={fileRef} type="file" accept=".pdf,.docx,.txt,.md" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) importFile(f); e.target.value = ""; }} />
              <Button icon={<Upload className="h-4 w-4" />} loading={busy === "import"} onClick={() => fileRef.current?.click()}>Import PDF, DOCX or text</Button>
              <p className="mt-2 text-xs text-muted">Importing replaces the experience, education and skills in your profile with what is found in the file.</p>
            </Card>
            <Card>
              <CardTitle>Your profile so far</CardTitle>
              <dl className="space-y-1.5 text-sm">
                <Row label="Roles" value={exp.length} /><Row label="Bullets" value={exp.reduce((n, e) => n + (e.bullets?.length || 0), 0)} />
                <Row label="Skills" value={p.data.skills.length} /><Row label="Education" value={p.data.education.length} /><Row label="Experience" value={`${p.years_experience} years`} />
              </dl>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button variant="primary" icon={<Hammer className="h-4 w-4" />} loading={busy === "master"} disabled={!p.complete}
                  onClick={() => run("master", async () => { await api("/resume/builder/master", { method: "POST" }); await refresh("/resumes"); onDone(); }, "Master résumé built")}>3. Build master résumé</Button>
                <LinkButton href="/profile">Edit full profile</LinkButton>
              </div>
            </Card>
          </div>
        </div>
      )}
    </Async>
  );
}

const Row = ({ label, value }: { label: string; value: React.ReactNode }) => <div className="flex justify-between"><dt className="text-muted">{label}</dt><dd className="tabular font-medium">{value}</dd></div>;

// ------------------------------------------------------------------ AI enhancer

function Enhancer() {
  const [target, setTarget] = useState("");
  const [res, setRes] = useState<any>(null);
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [summary, setSummary] = useState<string | null>(null);
  const [skills, setSkills] = useState<string[]>([]);
  const { busy, run } = useAction();

  const analyse = () => run("go", async () => {
    const r = await api("/resume/enhance", { body: { target_title: target } });
    setRes(r);
    setPicked(Object.fromEntries(r.suggestions.filter((s: any) => s.suggestion).map((s: any) => [s.id, s.suggestion])));
    setSummary(r.summary?.suggestion || null);
    setSkills(r.skills.map((s: any) => s.name));
  });
  useEffect(() => { analyse(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, []);

  const count = Object.keys(picked).length + (summary ? 1 : 0) + skills.length;
  const apply = () => run("apply", async () => {
    const bullets = res.suggestions.filter((s: any) => picked[s.id]?.trim()).map((s: any) => ({ path: s.path, text: picked[s.id].trim() }));
    await api("/resume/enhance/apply", { body: { bullets, summary: summary ?? undefined, add_skills: skills } });
    await refresh("/profile", "/resumes");
    await analyse();
  }, "Improvements applied. A new master version was saved.");

  if (!res) return busy ? <Card><div className="space-y-3"><div className="skeleton h-10" /><div className="skeleton h-24" /><div className="skeleton h-24" /></div></Card>
    : <EmptyState icon={<Sparkles className="h-5 w-5" />} title="Nothing to enhance yet" action={<LinkButton size="sm" variant="primary" href="/resume?tab=builder">Open the builder</LinkButton>}>Add experience to your profile first, then come back.</EmptyState>;

  const withFix = res.suggestions.filter((s: any) => s.suggestion);
  const questions = res.suggestions.filter((s: any) => !s.suggestion && s.questions?.length);
  return (
    <div className="space-y-5">
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <Field className="min-w-[220px] flex-1" label="Target role (optional)" hint="Focuses the advice on a kind of job."><Input value={target} onChange={(e) => setTarget(e.target.value)} placeholder="e.g. Senior Data Analyst" /></Field>
          <Button icon={<Sparkles className="h-4 w-4" />} loading={busy === "go"} onClick={analyse}>Analyse again</Button>
          <Button variant="primary" icon={<Check className="h-4 w-4" />} loading={busy === "apply"} disabled={count === 0} onClick={apply}>Apply {count || ""} selected</Button>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-line pt-4 text-center sm:grid-cols-5">
          {[["Bullets", res.stats.bullets], ["With numbers", res.stats.with_numbers], ["Weak openers", res.stats.weak_openers], ["Words", res.stats.words], ["Engine", res.engine]].map(([k, v]) => (
            <div key={k as string}><dd className="tabular text-lg font-semibold">{v}</dd><dt className="text-xs text-muted">{k}</dt></div>
          ))}
        </dl>
      </Card>
      <Notice>The enhancer only rewrites wording. It cannot add numbers, tools, employers or results that are not already in your profile; every suggestion is fact-checked against it. Where a result is missing, it asks you instead.</Notice>

      {res.structure?.length > 0 && <Card><CardTitle>Structure</CardTitle><ul className="list-disc space-y-1 pl-4 text-[13px]">{res.structure.map((s: any, i: number) => <li key={i}>{typeof s === "string" ? s : s.text || s.message}</li>)}</ul></Card>}

      {res.summary?.suggestion && (
        <Card>
          <CardTitle action={<Pick on={summary !== null} onChange={(v) => setSummary(v ? res.summary.suggestion : null)} />}>Summary</CardTitle>
          <Compare original={res.summary.original || "(no summary yet)"} value={summary ?? res.summary.suggestion} onChange={setSummary} disabled={summary === null} reasons={res.summary.reasons} />
        </Card>
      )}

      {withFix.length > 0 && (
        <Card>
          <CardTitle hint="Tick the ones you want. You can edit the wording before applying.">Bullet rewrites ({withFix.length})</CardTitle>
          <ul className="space-y-4">
            {withFix.map((s: any) => (
              <li key={s.id} className="rounded-xl border border-line p-3.5">
                <div className="mb-2 flex items-center justify-between gap-3"><span className="truncate text-xs text-muted">{s.role} · via {s.source}</span>
                  <Pick on={s.id in picked} onChange={(v) => setPicked((p) => { const n = { ...p }; if (v) n[s.id] = s.suggestion; else delete n[s.id]; return n; })} /></div>
                <Compare original={s.original} value={picked[s.id] ?? s.suggestion} disabled={!(s.id in picked)} onChange={(v) => setPicked((p) => ({ ...p, [s.id]: v }))} reasons={s.reasons} />
              </li>
            ))}
          </ul>
        </Card>
      )}

      {res.skills.length > 0 && (
        <Card>
          <CardTitle hint="Found in your experience but missing from your skills list.">Skills to list</CardTitle>
          <div className="flex flex-wrap gap-2">
            {res.skills.map((s: any) => {
              const on = skills.includes(s.name);
              return <button key={s.name} aria-pressed={on} title={s.reason} onClick={() => setSkills(on ? skills.filter((x) => x !== s.name) : [...skills, s.name])}
                className={cx("inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[13px]", on ? "border-accent bg-accent-soft text-accent-ink" : "border-line text-muted hover:bg-raised")}>{on && <Check className="h-3.5 w-3.5" />}{s.name}<span className="text-2xs opacity-70">×{s.mentions}</span></button>;
            })}
          </div>
        </Card>
      )}

      {questions.length > 0 && (
        <Card>
          <CardTitle hint="These bullets would be stronger with a result. Only you know it. Add it in your profile if it is true.">Questions for you</CardTitle>
          <ul className="space-y-3">
            {questions.map((s: any) => (
              <li key={s.id} className="flex gap-2.5 text-[13px]"><Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-warn" /><div><p>“{s.original}”</p><p className="text-muted">{s.questions.join(" ")}</p></div></li>
            ))}
          </ul>
          <LinkButton className="mt-3" size="sm" href="/profile">Edit in profile</LinkButton>
        </Card>
      )}
      {withFix.length === 0 && !res.summary?.suggestion && res.skills.length === 0 && <Notice tone="ok">No wording fixes to suggest right now. Your bullets already lead with clear actions.</Notice>}
    </div>
  );
}

function Pick({ on, onChange }: { on: boolean; onChange: (v: boolean) => void }) {
  return <label className="flex shrink-0 cursor-pointer items-center gap-1.5 text-[13px] font-medium"><input type="checkbox" className="accent-[rgb(var(--accent))]" checked={on} onChange={(e) => onChange(e.target.checked)} />Use</label>;
}

function Compare({ original, value, onChange, reasons, disabled }: { original: string; value: string; onChange: (v: string) => void; reasons?: string[]; disabled?: boolean }) {
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <div><p className="mb-1 text-2xs font-semibold uppercase tracking-wide text-faint">Current</p><p className="rounded-lg bg-raised p-2.5 text-[13px] text-muted">{original}</p></div>
      <div><p className="mb-1 text-2xs font-semibold uppercase tracking-wide text-accent-ink">Suggested</p>
        <Textarea aria-label="Suggested wording" rows={2} className="min-h-0" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} />
        {reasons && reasons.length > 0 && <p className="mt-1 text-xs text-muted">{reasons.join(" ")}</p>}</div>
    </div>
  );
}
