"use client";

import { Gauge, Play } from "lucide-react";
import Link from "next/link";
import React, { useState } from "react";
import { ReviewPanel, TextDiff } from "@/components/review";
import { Badge, Button, Card, CardTitle, Chips, EmptyState, Field, Input, Notice, PageHeader, Select, SimulatedNote, Tabs, Textarea, Toggle, useAction } from "@/components/ui";
import { api, refresh, useApi } from "@/lib/api";

export default function AtsPage() {
  const profiles = useApi<any>("/ats/profiles");
  const resumes = useApi<any[]>("/resumes");
  const jobs = useApi<any>("/jobs?view=all&page_size=100&sort=score");
  const [rSrc, setRSrc] = useState("profile");
  const [rText, setRText] = useState("");
  const [jSrc, setJSrc] = useState("");
  const [jTitle, setJTitle] = useState("");
  const [jText, setJText] = useState("");
  const [profile, setProfile] = useState("generic");
  const [optimize, setOptimize] = useState(true);
  const [iters, setIters] = useState(3);
  const [res, setRes] = useState<any>(null);
  const [tab, setTab] = useState<"scores" | "diff" | "rounds">("scores");
  const { busy, run } = useAction();

  const pasteJob = jSrc === "paste";
  const ready = (rSrc !== "paste" || rText.trim().length > 80) && (pasteJob ? jText.trim().length > 80 : !!jSrc);
  const analyse = () => run("go", async () => {
    const body: any = { profile, optimize, max_iterations: iters };
    if (rSrc === "paste") body.resume_text = rText; else if (rSrc !== "profile") body.resume_id = rSrc;
    if (pasteJob) { body.job_text = jText; body.job_title = jTitle; } else body.job_id = jSrc;
    const r = await api("/ats/analyze", { body });
    setRes(r);
    setTab("scores");
    if (r.saved_resume_id) await refresh("/resumes");
  });
  const p = profiles.data?.profiles.find((x: any) => x.key === profile);

  return (
    <>
      <PageHeader title="ATS Analyzer" subtitle="Run any résumé past a panel of simulated reviewers for a specific job, see where it falls short, and let Jobbr revise it without inventing anything." />
      <div className="grid gap-5 lg:grid-cols-5">
        <Card className="h-fit lg:col-span-2">
          <CardTitle>Set up the review</CardTitle>
          <div className="space-y-4">
            <Field label="Résumé">
              <Select value={rSrc} onChange={(e) => setRSrc(e.target.value)}>
                <option value="profile">My master profile</option>
                {(resumes.data || []).map((r) => <option key={r.id} value={r.id}>{r.title} · v{r.version}</option>)}
                <option value="paste">Paste résumé text…</option>
              </Select>
            </Field>
            {rSrc === "paste" && <Field label="Résumé text" hint="Checked against your master profile for accuracy."><Textarea rows={7} value={rText} onChange={(e) => setRText(e.target.value)} /></Field>}
            <Field label="Job">
              <Select value={jSrc} onChange={(e) => setJSrc(e.target.value)}>
                <option value="">Choose a job…</option>
                {(jobs.data?.items || []).map((j: any) => <option key={j.id} value={j.id}>{j.title} · {j.company}</option>)}
                <option value="paste">Paste a job description…</option>
              </Select>
            </Field>
            {pasteJob && <><Field label="Job title"><Input value={jTitle} onChange={(e) => setJTitle(e.target.value)} /></Field><Field label="Job description"><Textarea rows={7} value={jText} onChange={(e) => setJText(e.target.value)} /></Field></>}
            <Field label="Reviewer profile" hint={p?.basis}>
              <Select value={profile} onChange={(e) => setProfile(e.target.value)}>{(profiles.data?.profiles || []).map((x: any) => <option key={x.key} value={x.key}>{x.label}</option>)}</Select>
            </Field>
            {p && <div className="flex flex-wrap gap-1.5">{Object.entries<number>(p.weights).map(([k, w]) => <Badge key={k}>{k.replace("_", " ")} {Math.round(w * 100)}%</Badge>)}</div>}
            <Toggle label="Revise and re-review" hint="Reorders and rephrases using only facts in your profile, then reviews again." checked={optimize} onChange={setOptimize} />
            {optimize && <Field label="Maximum revision rounds" hint="Stops earlier when a round brings no meaningful gain."><Select value={iters} onChange={(e) => setIters(Number(e.target.value))}>{[1, 2, 3, 4, 5, 6].map((n) => <option key={n} value={n}>{n}</option>)}</Select></Field>}
            <Button variant="primary" className="w-full" icon={<Play className="h-4 w-4" />} disabled={!ready} loading={busy === "go"} onClick={analyse}>Run simulated review</Button>
            <SimulatedNote text={profiles.data?.disclaimer} />
          </div>
        </Card>

        <div className="lg:col-span-3">
          {!res ? (
            <Card><EmptyState icon={<Gauge className="h-5 w-5" />} title={busy ? "Reviewing…" : "No review yet"}>
              Six agents take part: ATS parsing, AI screening, a human recruiter skim, a hiring manager read, a factual accuracy check and the résumé optimizer. Profiles approximate how different systems weigh things; they are not the vendors' algorithms.</EmptyState></Card>
          ) : (
            <Card>
              <div className="mb-4 flex flex-wrap items-center gap-3">
                <Tabs value={tab} onChange={setTab} items={[{ key: "scores", label: "Scores" }, { key: "diff", label: "Before / after" }, { key: "rounds", label: `Rounds (${res.rounds.length})` }]} />
                {res.saved_resume_id && <Link href={`/resume?id=${res.saved_resume_id}`} className="ml-auto text-[13px] font-medium text-accent-ink hover:underline">Saved as a new tailored version →</Link>}
              </div>
              {tab === "scores" && (
                <>
                  <ReviewPanel review={res} />
                  <div className="mt-5 space-y-3 border-t border-line pt-4">
                    <p className="text-sm font-semibold">What this job asks for</p>
                    {res.requirements.required_skills?.length > 0 && <div><p className="mb-1 text-xs text-muted">Required</p><Chips items={res.requirements.required_skills} tone="accent" /></div>}
                    {res.requirements.preferred_skills?.length > 0 && <div><p className="mb-1 text-xs text-muted">Preferred</p><Chips items={res.requirements.preferred_skills} /></div>}
                  </div>
                </>
              )}
              {tab === "diff" && (res.before_text === res.after_text ? <Notice>No changes were made{optimize ? ": nothing could be improved without adding facts that are not in your profile." : ". Turn on “Revise and re-review” to let Jobbr try."}</Notice> : <TextDiff before={res.before_text} after={res.after_text} />)}
              {tab === "rounds" && (
                <ol className="space-y-3">
                  {res.rounds.map((r: any) => (
                    <li key={r.iteration} className="rounded-xl border border-line p-3.5">
                      <div className="mb-2 flex items-center justify-between"><span className="text-sm font-semibold">{r.iteration === 0 ? "Original" : `After revision ${r.iteration}`}</span><span className="tabular text-sm font-semibold">{Math.round(r.overall)}</span></div>
                      <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-5">{r.agents.map((a: any) => <div key={a.agent} className="flex justify-between gap-2"><span className="truncate text-muted">{a.label.replace(/ (Simulation )?Agent$/, "")}</span><span className="tabular font-medium">{Math.round(a.score)}</span></div>)}</div>
                    </li>
                  ))}
                </ol>
              )}
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
