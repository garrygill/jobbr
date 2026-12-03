"use client";

import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import React from "react";
import { Button, Field, Input, Select, TagInput, Textarea } from "@/components/ui";

export type ProfileData = any;

function Section({ title, hint, children, action }: { title: string; hint?: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-surface p-5 shadow-card">
      <div className="mb-4 flex items-start justify-between gap-3"><div><h2 className="text-[15px] font-semibold">{title}</h2>{hint && <p className="mt-0.5 text-[13px] text-muted">{hint}</p>}</div>{action}</div>
      {children}
    </section>
  );
}

function ItemShell({ children, onRemove, onUp, onDown, label }: { children: React.ReactNode; onRemove: () => void; onUp?: () => void; onDown?: () => void; label: string }) {
  return (
    <div className="rounded-xl border border-line p-4">
      <div className="mb-3 flex items-center justify-end gap-1">
        {onUp && <button aria-label={`Move ${label} up`} onClick={onUp} className="rounded-md p-1 text-muted hover:bg-line/60"><ArrowUp className="h-4 w-4" /></button>}
        {onDown && <button aria-label={`Move ${label} down`} onClick={onDown} className="rounded-md p-1 text-muted hover:bg-line/60"><ArrowDown className="h-4 w-4" /></button>}
        <button aria-label={`Remove ${label}`} onClick={onRemove} className="rounded-md p-1 text-muted hover:bg-bad-soft hover:text-bad"><Trash2 className="h-4 w-4" /></button>
      </div>
      {children}
    </div>
  );
}

export function ProfileEditor({ data, onChange }: { data: ProfileData; onChange: (d: ProfileData) => void }) {
  const set = (patch: any) => onChange({ ...data, ...patch });
  const setList = (key: string, i: number, patch: any) => set({ [key]: data[key].map((x: any, k: number) => (k === i ? { ...x, ...patch } : x)) });
  const remove = (key: string, i: number) => set({ [key]: data[key].filter((_: any, k: number) => k !== i) });
  const move = (key: string, i: number, dir: number) => { const a = [...data[key]]; const j = i + dir; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]]; set({ [key]: a }); };
  const c = data.contact || {};
  const setC = (patch: any) => set({ contact: { ...c, ...patch } });

  return (
    <div className="space-y-5">
      <Section title="Contact" hint="Shown at the top of every résumé.">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Full name"><Input autoComplete="name" value={c.name || ""} onChange={(e) => setC({ name: e.target.value })} /></Field>
          <Field label="Email"><Input type="email" autoComplete="email" value={c.email || ""} onChange={(e) => setC({ email: e.target.value })} /></Field>
          <Field label="Phone"><Input type="tel" autoComplete="tel" value={c.phone || ""} onChange={(e) => setC({ phone: e.target.value })} /></Field>
          <Field label="Location" hint="City and region"><Input value={c.location || ""} onChange={(e) => setC({ location: e.target.value })} /></Field>
          <Field label="LinkedIn"><Input value={c.linkedin || ""} onChange={(e) => setC({ linkedin: e.target.value })} /></Field>
          <Field label="Website or portfolio"><Input value={c.website || ""} onChange={(e) => setC({ website: e.target.value })} /></Field>
          <Field label="GitHub"><Input value={c.github || ""} onChange={(e) => setC({ github: e.target.value })} /></Field>
          <Field label="Headline" hint="Optional, e.g. “Senior Data Analyst”"><Input value={data.headline || ""} onChange={(e) => set({ headline: e.target.value })} /></Field>
          <Field className="sm:col-span-2" label="Professional summary"><Textarea rows={3} value={data.summary || ""} onChange={(e) => set({ summary: e.target.value })} /></Field>
        </div>
      </Section>

      <Section title="Experience" hint="Most recent first. Bullets are the source for every tailored résumé, so keep them factual."
        action={<Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => set({ experience: [{ title: "", company: "", location: "", start: "", end: "", current: true, bullets: [], skills: [] }, ...data.experience] })}>Add role</Button>}>
        {data.experience.length === 0 && <p className="text-sm text-muted">No roles yet.</p>}
        <div className="space-y-3">
          {data.experience.map((e: any, i: number) => (
            <ItemShell key={i} label={e.title || "role"} onRemove={() => remove("experience", i)} onUp={i > 0 ? () => move("experience", i, -1) : undefined} onDown={i < data.experience.length - 1 ? () => move("experience", i, 1) : undefined}>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Job title"><Input value={e.title} onChange={(ev) => setList("experience", i, { title: ev.target.value })} /></Field>
                <Field label="Employer"><Input value={e.company} onChange={(ev) => setList("experience", i, { company: ev.target.value })} /></Field>
                <Field label="Location"><Input value={e.location} onChange={(ev) => setList("experience", i, { location: ev.target.value })} /></Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Start"><Input type="month" value={e.start || ""} onChange={(ev) => setList("experience", i, { start: ev.target.value })} /></Field>
                  <Field label="End" hint={e.current ? "Current role" : undefined}><Input type="month" value={e.end || ""} onChange={(ev) => setList("experience", i, { end: ev.target.value, current: !ev.target.value })} /></Field>
                </div>
                <Field className="sm:col-span-2" label="What you did" hint="One accomplishment per line.">
                  <Textarea rows={Math.max(3, (e.bullets?.length || 0) + 1)} value={(e.bullets || []).join("\n")} onChange={(ev) => setList("experience", i, { bullets: ev.target.value.split("\n") })} />
                </Field>
              </div>
            </ItemShell>
          ))}
        </div>
      </Section>

      <Section title="Skills" hint="Type a skill and press Enter.">
        <TagInput value={data.skills.map((s: any) => s.name)} placeholder="e.g. Python, Stakeholder management, Tableau"
          onChange={(names) => set({ skills: names.map((n) => data.skills.find((s: any) => s.name === n) || { name: n, category: "technical", years: null }) })} />
      </Section>

      <Section title="Education" action={<Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => set({ education: [...data.education, { institution: "", degree: "", field: "", start: "", end: "", details: "" }] })}>Add</Button>}>
        {data.education.length === 0 && <p className="text-sm text-muted">No education added.</p>}
        <div className="space-y-3">
          {data.education.map((e: any, i: number) => (
            <ItemShell key={i} label={e.institution || "education"} onRemove={() => remove("education", i)}>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Institution"><Input value={e.institution} onChange={(ev) => setList("education", i, { institution: ev.target.value })} /></Field>
                <Field label="Qualification"><Input value={e.degree} onChange={(ev) => setList("education", i, { degree: ev.target.value })} placeholder="e.g. Bachelor of Science" /></Field>
                <Field label="Field of study"><Input value={e.field} onChange={(ev) => setList("education", i, { field: ev.target.value })} /></Field>
                <Field label="Year completed"><Input inputMode="numeric" value={e.end} onChange={(ev) => setList("education", i, { end: ev.target.value })} placeholder="2021" /></Field>
              </div>
            </ItemShell>
          ))}
        </div>
      </Section>

      <Section title="Certifications" action={<Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => set({ certifications: [...data.certifications, { name: "", issuer: "", date: "" }] })}>Add</Button>}>
        {data.certifications.length === 0 && <p className="text-sm text-muted">None added.</p>}
        <div className="space-y-2">
          {data.certifications.map((x: any, i: number) => (
            <div key={i} className="grid grid-cols-[1fr_1fr_7rem_auto] items-end gap-2">
              <Field label="Name"><Input value={x.name} onChange={(ev) => setList("certifications", i, { name: ev.target.value })} /></Field>
              <Field label="Issuer"><Input value={x.issuer} onChange={(ev) => setList("certifications", i, { issuer: ev.target.value })} /></Field>
              <Field label="Year"><Input value={x.date} onChange={(ev) => setList("certifications", i, { date: ev.target.value })} /></Field>
              <button aria-label="Remove certification" onClick={() => remove("certifications", i)} className="mb-1 rounded-md p-1.5 text-muted hover:bg-bad-soft hover:text-bad"><Trash2 className="h-4 w-4" /></button>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Projects" action={<Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => set({ projects: [...data.projects, { name: "", description: "", bullets: [], skills: [], url: "" }] })}>Add</Button>}>
        {data.projects.length === 0 && <p className="text-sm text-muted">None added.</p>}
        <div className="space-y-3">
          {data.projects.map((x: any, i: number) => (
            <ItemShell key={i} label={x.name || "project"} onRemove={() => remove("projects", i)}>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Name"><Input value={x.name} onChange={(ev) => setList("projects", i, { name: ev.target.value })} /></Field>
                <Field label="Link"><Input value={x.url} onChange={(ev) => setList("projects", i, { url: ev.target.value })} /></Field>
                <Field className="sm:col-span-2" label="Description"><Textarea rows={2} value={x.description} onChange={(ev) => setList("projects", i, { description: ev.target.value })} /></Field>
              </div>
            </ItemShell>
          ))}
        </div>
      </Section>
    </div>
  );
}

const CURRENCIES = ["USD", "CAD", "GBP", "EUR", "AUD", "INR"];

export function PreferencesEditor({ prefs, onChange }: { prefs: any; onChange: (p: any) => void }) {
  const set = (patch: any) => onChange({ ...prefs, ...patch });
  const toggle = (key: string, v: string) => set({ [key]: prefs[key].includes(v) ? prefs[key].filter((x: string) => x !== v) : [...prefs[key], v] });
  const pill = (key: string, v: string, label = v) => (
    <button key={v} type="button" aria-pressed={prefs[key].includes(v)} onClick={() => toggle(key, v)}
      className={`rounded-lg border px-3 py-1.5 text-[13px] capitalize ${prefs[key].includes(v) ? "border-accent bg-accent-soft text-accent-ink" : "border-line hover:bg-raised"}`}>{label}</button>
  );
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field className="sm:col-span-2" label="Job titles you want"><TagInput value={prefs.desired_titles} onChange={(v) => set({ desired_titles: v })} placeholder="e.g. Data Analyst, Business Analyst" /></Field>
      <Field label="Preferred locations"><TagInput value={prefs.locations} onChange={(v) => set({ locations: v })} placeholder="e.g. Toronto, ON" /></Field>
      <Field label="Extra search keywords"><TagInput value={prefs.keywords} onChange={(v) => set({ keywords: v })} /></Field>
      <div><p className="mb-1.5 text-[13px] font-medium">Work mode</p><div className="flex flex-wrap gap-2">{pill("work_modes", "remote")}{pill("work_modes", "hybrid")}{pill("work_modes", "onsite", "on-site")}</div></div>
      <div><p className="mb-1.5 text-[13px] font-medium">Employment type</p><div className="flex flex-wrap gap-2">{["full-time", "part-time", "contract", "internship"].map((t) => pill("employment_types", t))}</div></div>
      <div className="grid grid-cols-[1fr_6.5rem] gap-2">
        <Field label="Minimum salary (annual)"><Input type="number" min={0} value={prefs.salary_min ?? ""} onChange={(e) => set({ salary_min: e.target.value === "" ? null : Number(e.target.value) })} /></Field>
        <Field label="Currency"><Select value={prefs.salary_currency} onChange={(e) => set({ salary_currency: e.target.value })}>{CURRENCIES.map((x) => <option key={x}>{x}</option>)}</Select></Field>
      </div>
      <Field label="Industries"><TagInput value={prefs.industries} onChange={(v) => set({ industries: v })} placeholder="Empty means any" /></Field>
      <Field label="Companies to exclude"><TagInput value={prefs.excluded_companies} onChange={(v) => set({ excluded_companies: v })} /></Field>
      <Field label="Work authorization" hint="Your own statement, e.g. “Canadian citizen”. Never inferred, and only entered on forms from your approved answers.">
        <Input value={prefs.work_authorization || ""} onChange={(e) => set({ work_authorization: e.target.value })} />
      </Field>
      <Field className="sm:col-span-2" label="Career goals" hint="Used to shape summaries and motivation answers."><Textarea rows={2} value={prefs.career_goals || ""} onChange={(e) => set({ career_goals: e.target.value })} /></Field>
    </div>
  );
}

export function cleanProfile(data: any) {
  return {
    ...data,
    experience: data.experience.map((e: any) => ({ ...e, bullets: (e.bullets || []).map((b: string) => b.trim()).filter(Boolean), current: !e.end })),
    certifications: data.certifications.filter((c: any) => c.name.trim()),
    education: data.education.filter((e: any) => e.institution.trim() || e.degree.trim()),
    projects: data.projects.filter((p: any) => p.name.trim()),
  };
}
