"use client";

import { ArrowLeft, ArrowRight, Check, FileUp, Hand, PenLine, Rocket, ShieldCheck, Sparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import React, { useEffect, useRef, useState } from "react";
import { Logo } from "@/components/logo";
import { ModelsPanel } from "@/components/models-panel";
import { cleanProfile, PreferencesEditor, ProfileEditor } from "@/components/profile-form";
import { Button, ErrorState, Notice, Spinner, useAction } from "@/components/ui";
import { api, cx, refresh, useApi } from "@/lib/api";

const STEPS = ["Your résumé", "Review profile", "Preferences", "AI model", "Agent mode"];

const MODES = [
  { key: "manual", icon: Hand, title: "Manual", text: "Jobbr finds and scores jobs and prepares documents. You start every application yourself." },
  { key: "assisted", icon: Sparkles, title: "Assisted", text: "Jobbr prepares each application and fills in the form, then stops for your approval before anything is submitted. Choosing this turns on the “fill forms” permission.", recommended: true },
  { key: "autonomous", icon: Rocket, title: "Autonomous", text: "Jobbr applies on its own within your rules and daily limit. It needs a separate written authorization, which you can give later on the AI Agent page." },
];

export default function Onboarding() {
  const router = useRouter();
  const me = useApi<any>("/me");
  const profile = useApi<any>(me.data ? "/profile" : null);
  const [step, setStep] = useState(0);
  const [data, setData] = useState<any>(null);
  const [prefs, setPrefs] = useState<any>(null);
  const [mode, setMode] = useState("assisted");
  const [importNote, setImportNote] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const { busy, run } = useAction();
  const models = useApi<any>(step === 3 ? "/models" : null, { refreshInterval: (d: any) => (d?.pulls?.some((p: any) => p.status === "queued" || p.status === "running") ? 2000 : 0) });

  useEffect(() => { if (me.error?.status === 401) router.replace("/login"); }, [me.error, router]);
  useEffect(() => {
    if (profile.data && !data) {
      const d = profile.data.data;
      if (!d.contact?.name && me.data) d.contact = { ...d.contact, name: me.data.name, email: d.contact?.email || me.data.email };
      setData(d); setPrefs(profile.data.preferences);
    }
  }, [profile.data, data, me.data]);

  const upload = (file: File) => run("import", async () => {
    const fd = new FormData(); fd.append("file", file);
    const r = await api("/profile/import", { form: fd });
    setData(r.parsed); setImportNote(r.note); setStep(1);
  });
  const saveProfile = (next: number) => run("save", async () => {
    const r = await api("/profile", { method: "PUT", body: { data: cleanProfile(data), preferences: prefs } });
    setData(r.data); setPrefs(r.preferences); setStep(next);
  });
  const finish = () => run("finish", async () => {
    const agent = await api("/agent");
    // Choosing Assisted (or Autonomous, which starts as Assisted until separately authorized) is the consent to fill forms. Submitting stays off.
    await api("/agent/settings", { method: "PUT", body: { mode: mode === "manual" ? "manual" : "assisted", permissions: { ...agent.permissions, fill_forms: mode !== "manual" } } });
    if (mode !== "manual") await api("/agent/resume", { method: "POST" });
    await api("/me", { method: "PATCH", body: { onboarded: true } });
    api("/discovery/run", { method: "POST" }).catch(() => {});
    await refresh("/me");
    router.replace(mode === "autonomous" ? "/agent" : "/");
  });

  if (me.isLoading || profile.isLoading || !data) {
    return <main className="flex min-h-screen items-center justify-center">{me.error && me.error.status !== 401 ? <ErrorState error={me.error} retry={() => me.mutate()} /> : profile.error ? <ErrorState error={profile.error} retry={() => profile.mutate()} /> : <Spinner />}</main>;
  }
  const hasBasics = !!data.contact?.name?.trim() && (data.experience.length > 0 || data.education.length > 0 || data.skills.length > 0);

  return (
    <main className="mx-auto min-h-screen max-w-3xl px-4 pb-28 pt-8 sm:px-6">
      <div className="mb-8 flex items-center justify-between"><Logo size={30} /><span className="text-xs text-muted">Step {step + 1} of {STEPS.length}</span></div>
      <ol className="mb-8 flex gap-1.5" aria-label="Setup progress">
        {STEPS.map((s, i) => (
          <li key={s} className="flex-1" aria-current={i === step ? "step" : undefined}>
            <div className={cx("h-1 rounded-full", i <= step ? "bg-accent" : "bg-line")} />
            <span className={cx("mt-1.5 hidden text-xs sm:block", i === step ? "font-medium text-ink" : "text-faint")}>{s}</span>
          </li>
        ))}
      </ol>

      {step === 0 && (
        <section>
          <h1 className="text-2xl font-semibold tracking-tight">Start with what you have already done</h1>
          <p className="mt-2 text-muted">Jobbr builds every tailored résumé from your real history and never invents experience, skills or numbers. Give it your current résumé, or enter the details yourself.</p>
          <input ref={fileRef} type="file" accept=".pdf,.docx,.txt,.md" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
          <div className="mt-6 grid gap-4 sm:grid-cols-2">
            <button onClick={() => fileRef.current?.click()} disabled={busy === "import"} className="rounded-2xl border border-line bg-surface p-6 text-left shadow-card transition hover:border-accent">
              {busy === "import" ? <Spinner /> : <FileUp className="h-6 w-6 text-accent" />}
              <p className="mt-3 font-semibold">{busy === "import" ? "Reading your résumé…" : "Upload a résumé"}</p>
              <p className="mt-1 text-[13px] text-muted">PDF, DOCX or text. It is parsed on this server and you review everything before it is saved.</p>
            </button>
            <button onClick={() => setStep(1)} className="rounded-2xl border border-line bg-surface p-6 text-left shadow-card transition hover:border-accent">
              <PenLine className="h-6 w-6 text-accent" />
              <p className="mt-3 font-semibold">Enter it by hand</p>
              <p className="mt-1 text-[13px] text-muted">Fill in roles, education and skills. The AI Builder in Resume Studio can help you word them later.</p>
            </button>
          </div>
        </section>
      )}

      {step === 1 && (
        <section>
          <h1 className="text-2xl font-semibold tracking-tight">Check your profile</h1>
          <p className="mb-5 mt-2 text-muted">This is the only source Jobbr writes from. Fix anything the import got wrong.</p>
          {importNote && <div className="mb-5"><Notice>{importNote}</Notice></div>}
          <ProfileEditor data={data} onChange={setData} />
        </section>
      )}

      {step === 2 && (
        <section>
          <h1 className="text-2xl font-semibold tracking-tight">What are you looking for?</h1>
          <p className="mb-5 mt-2 text-muted">These drive job discovery and the match score. You can change them at any time.</p>
          <div className="rounded-2xl border border-line bg-surface p-5 shadow-card"><PreferencesEditor prefs={prefs} onChange={setPrefs} /></div>
        </section>
      )}

      {step === 3 && (
        <section>
          <h1 className="text-2xl font-semibold tracking-tight">Choose an AI model</h1>
          <p className="mb-5 mt-2 text-muted">Optional. Jobbr works straight away with its built-in engine; a local open model makes written text more natural. Nothing here costs money.</p>
          {models.error ? <ErrorState error={models.error} retry={() => models.mutate()} /> : !models.data ? <div className="flex justify-center py-10"><Spinner /></div> : <ModelsPanel compact data={models.data} mutate={() => models.mutate()} />}
        </section>
      )}

      {step === 4 && (
        <section>
          <h1 className="text-2xl font-semibold tracking-tight">How much should Jobbr do on its own?</h1>
          <p className="mb-5 mt-2 text-muted">You can switch modes, pause the agent or hit the emergency stop whenever you like.</p>
          <div role="radiogroup" aria-label="Agent mode" className="space-y-3">
            {MODES.map((m) => (
              <button key={m.key} role="radio" aria-checked={mode === m.key} onClick={() => setMode(m.key)}
                className={cx("flex w-full items-start gap-4 rounded-2xl border bg-surface p-5 text-left shadow-card", mode === m.key ? "border-accent ring-2 ring-accent/20" : "border-line")}>
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent-ink"><m.icon className="h-5 w-5" /></span>
                <span className="flex-1"><span className="flex items-center gap-2 font-semibold">{m.title}{m.recommended && <span className="rounded-full bg-accent-soft px-2 py-0.5 text-2xs font-medium text-accent-ink">Recommended</span>}</span>
                  <span className="mt-1 block text-[13px] text-muted">{m.text}</span></span>
                {mode === m.key && <Check className="h-5 w-5 text-accent" />}
              </button>
            ))}
          </div>
          <div className="mt-5"><Notice tone="ok" title="What Jobbr will never do">
            <span className="flex items-start gap-2"><ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" />Guess answers about work authorization, criminal history, disability or legal declarations; solve CAPTCHAs or get around a site's protections; send email or create calendar events without your say-so. It stops and asks you instead.</span>
          </Notice></div>
        </section>
      )}

      <div className="fixed inset-x-0 bottom-0 border-t border-line bg-surface/95 backdrop-blur">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <Button variant="ghost" icon={<ArrowLeft className="h-4 w-4" />} disabled={step === 0} onClick={() => setStep(step - 1)}>Back</Button>
          {step === 0 && <span className="text-xs text-muted">Choose an option above</span>}
          {step === 1 && <Button variant="primary" loading={busy === "save"} disabled={!hasBasics} title={hasBasics ? undefined : "Add your name and at least one role, qualification or skill"} onClick={() => saveProfile(2)}>Save and continue <ArrowRight className="h-4 w-4" /></Button>}
          {step === 2 && <Button variant="primary" loading={busy === "save"} onClick={() => saveProfile(3)}>Save and continue <ArrowRight className="h-4 w-4" /></Button>}
          {step === 3 && <Button variant="primary" onClick={() => setStep(4)}>{models.data?.ollama.running ? "Continue" : "Continue with built-in engine"} <ArrowRight className="h-4 w-4" /></Button>}
          {step === 4 && <Button variant="primary" loading={busy === "finish"} onClick={finish}>Finish setup</Button>}
        </div>
      </div>
    </main>
  );
}
