"use client";

import { Bot, CircleStop, FileText, Hand, Monitor, Pause, Play, ShieldCheck, Sparkles, Zap } from "lucide-react";
import Link from "next/link";
import React, { useEffect, useState } from "react";
import { InterventionCard } from "@/components/interventions";
import { Async, Badge, Button, Card, CardTitle, Confirm, EmptyState, Field, Input, Modal, Notice, PageHeader, Select, Tabs, TagInput, Toggle, useAction } from "@/components/ui";
import { api, cx, fileUrl, fmtDate, refresh, timeAgo, titleCase, useApi } from "@/lib/api";

const MODES = [
  { key: "manual", icon: Hand, title: "Manual", text: "Jobbr finds jobs and prepares documents. You fill in and submit every application yourself." },
  { key: "assisted", icon: Sparkles, title: "Assisted", text: "Jobbr also fills in application forms, then always stops for your review before anything is submitted." },
  { key: "autonomous", icon: Zap, title: "Autonomous", text: "Jobbr submits on its own when every rule passes. It still stops for CAPTCHAs, sign-ins, legal declarations and sensitive questions." },
];
const APPROVALS = [
  ["legal_declaration", "A legal declaration or certification is on the form"], ["new_answers", "The form includes newly drafted answers I have not reviewed"],
  ["unknown_salary", "The salary is not stated"], ["unmet_mandatory", "A mandatory requirement appears unmet"], ["suspicious", "The posting has scam warning signs (otherwise it is skipped)"],
];
const PORTALS = ["mock", "greenhouse", "lever", "ashby", "smartrecruiters", "workable", "workday", "generic"];
const PERMS: [string, string, string][] = [
  ["discover_jobs", "Discover jobs", "Fetch postings from your configured sources on a schedule."],
  ["generate_documents", "Generate documents", "Create tailored résumés and cover letters from your profile."],
  ["research_companies", "Research companies", "Read an employer's public pages to inform answers."],
  ["fill_forms", "Fill in application forms", "Open employer application pages in an isolated browser and enter your details."],
  ["submit_applications", "Submit applications", "Press submit without asking, when in autonomous mode and all rules pass."],
  ["read_email", "Read job-related email", "Sync connected mailboxes to detect replies and interview invitations."],
  ["send_email", "Send email", "Lets you send drafts from Jobbr. Each message still needs your click."],
  ["create_calendar_events", "Create calendar events", "Lets you push interview entries to your calendar. Each one still needs your click."],
];
const KIND_STYLE: Record<string, string> = { action: "bg-accent", explanation: "bg-info", decision: "bg-warn", document: "bg-ok", error: "bg-bad" };

export default function AgentPage() {
  const [tab, setTab] = useState<"live" | "rules" | "permissions">("live");
  const live = useApi<any>("/agent/live", { refreshInterval: (d: any) => (d?.run && ["running", "queued"].includes(d.run.status) ? 1500 : 6000) });
  const { busy, run } = useAction();
  const [authOpen, setAuthOpen] = useState(false);
  const [stopOpen, setStopOpen] = useState(false);

  const control = (action: string, done: string) => run(action, async () => { await api(`/agent/${action}`, { method: "POST" }); await refresh("/agent", "/dashboard"); }, done);
  const setMode = (mode: string) => {
    if (mode === "autonomous" && !live.data?.agent.autonomous_authorized_at) return setAuthOpen(true);
    run("mode", async () => { await api("/agent/settings", { method: "PUT", body: { mode } }); await refresh("/agent", "/dashboard"); }, `Mode set to ${mode}`);
  };

  return (
    <>
      <PageHeader title="AI Agent" subtitle="Watch what the agent is doing, decide what only you can decide, and set the rules it works within."
        actions={<Tabs value={tab} onChange={setTab} items={[{ key: "live", label: "Workspace", count: live.data?.interventions.length || undefined }, { key: "rules", label: "Rules & schedule" }, { key: "permissions", label: "Permissions" }]} />} />
      <Async state={live} rows={8}>
        {(d) => {
          const a = d.agent;
          const running = d.run && ["running", "queued"].includes(d.run.status);
          return (
            <div className="space-y-5">
              <Card>
                <div className="flex flex-wrap items-center gap-3">
                  <span className={cx("flex h-10 w-10 items-center justify-center rounded-xl", a.state === "active" ? "bg-ok-soft text-ok" : a.state === "paused" ? "bg-warn-soft text-warn" : "bg-bad-soft text-bad")}><Bot className="h-5 w-5" /></span>
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold">{a.state === "active" ? "Agent is active" : a.state === "paused" ? "Agent is paused" : "Emergency stop is active"}</p>
                    <p className="text-[13px] text-muted">
                      <span className="capitalize">{a.mode}</span> mode · {a.applications_today}/{a.rules.daily_application_limit} applications today · {a.last_cycle_at ? `last cycle ${timeAgo(a.last_cycle_at)}` : "no cycle yet"}
                      {a.schedule.enabled ? ` · schedule ${a.within_schedule ? "open now" : "closed now"}` : " · runs only when you start it"}
                    </p>
                  </div>
                  {a.state === "stopped" ? <Button onClick={() => control("clear-stop", "Emergency stop cleared. The agent stays paused until you resume.")} loading={busy === "clear-stop"}>Clear emergency stop</Button> : (
                    <>
                      <Button variant="primary" icon={<Play className="h-4 w-4" />} loading={busy === "run"} disabled={running} onClick={() => control("run", "Agent cycle started")}>Run a cycle now</Button>
                      {a.state === "active" ? <Button icon={<Pause className="h-4 w-4" />} loading={busy === "pause"} onClick={() => control("pause", "Agent paused")}>Pause</Button>
                        : <Button icon={<Play className="h-4 w-4" />} loading={busy === "resume"} onClick={() => control("resume", "Agent resumed")}>Resume</Button>}
                      <Button variant="danger" icon={<CircleStop className="h-4 w-4" />} onClick={() => setStopOpen(true)}>Emergency stop</Button>
                    </>
                  )}
                </div>
              </Card>

              {tab === "live" && (
                <>
                  <div className="grid gap-3 md:grid-cols-3" role="radiogroup" aria-label="Operating mode">
                    {MODES.map((m) => (
                      <button key={m.key} role="radio" aria-checked={a.mode === m.key} disabled={busy === "mode"} onClick={() => a.mode !== m.key && setMode(m.key)}
                        className={cx("rounded-2xl border p-4 text-left transition-colors", a.mode === m.key ? "border-accent bg-accent-soft/60" : "border-line bg-surface hover:border-accent/40")}>
                        <div className="flex items-center gap-2"><m.icon className="h-4 w-4 text-accent" /><span className="font-semibold">{m.title}</span>{a.mode === m.key && <Badge tone="accent">Current</Badge>}</div>
                        <p className="mt-1.5 text-[13px] text-muted">{m.text}</p>
                      </button>
                    ))}
                  </div>
                  {a.autonomous_authorized_at && (
                    <p className="flex flex-wrap items-center gap-2 text-[13px] text-muted"><ShieldCheck className="h-4 w-4 text-ok" />You authorized autonomous submission on {fmtDate(a.autonomous_authorized_at, true)} for: {a.rules.allowed_portals.map(titleCase).join(", ") || "no portals"}.
                      <button className="font-medium text-accent-ink hover:underline" onClick={() => control("revoke", "Authorization revoked")}>Revoke</button></p>
                  )}

                  {d.interventions.length > 0 && (
                    <section className="space-y-3">
                      <h2 className="text-[15px] font-semibold">Waiting on you <span className="text-muted">({d.interventions.length})</span></h2>
                      <WithJobs items={d.interventions} onDone={() => live.mutate()} />
                    </section>
                  )}

                  <div className="grid gap-5 lg:grid-cols-5">
                    <Card className="lg:col-span-3" pad={false}>
                      <div className="flex items-center gap-2 border-b border-line px-5 py-3">
                        <Monitor className="h-4 w-4 text-muted" /><h2 className="text-[15px] font-semibold">Browser preview</h2>
                        {d.run?.site && <span className="ml-auto truncate rounded-md bg-line/60 px-2 py-0.5 text-xs text-muted">{d.run.site}</span>}
                      </div>
                      <div className="p-4">
                        {d.screenshot_step_id ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img key={d.screenshot_step_id} src={fileUrl(`/agent/steps/${d.screenshot_step_id}/screenshot`)} alt="Latest view of the employer page the agent is working on" className="w-full rounded-lg border border-line" />
                        ) : (
                          <EmptyState icon={<Monitor className="h-5 w-5" />} title="No browser session yet">When the agent opens an employer's application page, you see what it sees here. The browser session is isolated and discarded after each application.</EmptyState>
                        )}
                      </div>
                    </Card>
                    <div className="space-y-5 lg:col-span-2">
                      <Card>
                        <CardTitle hint={d.run ? `${titleCase(d.run.status)}${d.queued ? ` · ${d.queued} queued` : ""}` : undefined}>{d.run ? d.run.title : "Current task"}</CardTitle>
                        {!d.run ? <p className="text-sm text-muted">Nothing has run yet. Start a cycle, or open a job and choose “Prepare application”.</p> : (
                          <>
                            <div className="mb-4 h-1.5 overflow-hidden rounded-full bg-line"><div className={cx("h-full rounded-full transition-all duration-700", d.run.status === "failed" ? "bg-bad" : "bg-accent")} style={{ width: `${Math.round((d.run.progress || 0) * 100)}%` }} /></div>
                            {d.run.error && <div className="mb-3"><Notice tone="bad">{d.run.error}</Notice></div>}
                            <ol className="scroll-thin max-h-[380px] space-y-3 overflow-y-auto pr-1" aria-live="polite">
                              {d.steps.map((s: any) => (
                                <li key={s.id} className="flex gap-2.5 text-[13px]">
                                  <span className={cx("mt-1.5 h-2 w-2 shrink-0 rounded-full", KIND_STYLE[s.kind] || "bg-faint")} title={s.kind} />
                                  <div className="min-w-0"><p>{s.title}</p><p className="text-2xs text-faint">{titleCase(s.kind)} · {timeAgo(s.at)}</p></div>
                                </li>
                              ))}
                            </ol>
                          </>
                        )}
                      </Card>
                      {d.documents.length > 0 && (
                        <Card>
                          <CardTitle>Documents in use</CardTitle>
                          <ul className="space-y-1.5">{d.documents.map((x: any) => <li key={x.id}><Link href={x.type === "resume" ? `/resume?id=${x.id}` : `/cover-letters?id=${x.id}`} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-raised"><FileText className="h-4 w-4 text-muted" />{x.title}</Link></li>)}</ul>
                        </Card>
                      )}
                    </div>
                  </div>
                </>
              )}
              {tab === "rules" && <Rules agent={a} />}
              {tab === "permissions" && <Permissions agent={a} onAuthorize={() => setAuthOpen(true)} />}
            </div>
          );
        }}
      </Async>
      <AuthorizeModal open={authOpen} onClose={() => setAuthOpen(false)} phrase={live.data?.agent.authorization_phrase || ""} portals={live.data?.agent.rules.allowed_portals || []} />
      <Confirm open={stopOpen} onClose={() => setStopOpen(false)} danger title="Stop everything now?" confirmLabel="Emergency stop" busy={busy === "stop"}
        onConfirm={async () => { await control("stop", "Emergency stop engaged. All queued work was cancelled."); setStopOpen(false); }}>
        Cancels all queued agent work and blocks any new activity, including scheduled cycles, until you clear the stop. A form the agent is filling right now is abandoned without submitting.
      </Confirm>
    </>
  );
}

function WithJobs({ items, onDone }: { items: any[]; onDone: () => void }) {
  const full = useApi<any[]>("/agent/interventions");
  const byId = new Map((full.data || []).map((i) => [i.id, i]));
  return <>{items.map((iv) => <InterventionCard key={iv.id} iv={byId.get(iv.id) || iv} onDone={() => { onDone(); full.mutate(); }} />)}</>;
}

function AuthorizeModal({ open, onClose, phrase, portals }: { open: boolean; onClose: () => void; phrase: string; portals: string[] }) {
  const [text, setText] = useState("");
  const { busy, run } = useAction();
  useEffect(() => { if (!open) setText(""); }, [open]);
  const ok = text.trim().replace(/\.$/, "").toLowerCase() === phrase.toLowerCase();
  return (
    <Modal open={open} onClose={onClose} title="Authorize autonomous submission"
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!ok} loading={busy === "auth"}
        onClick={() => run("auth", async () => { await api("/agent/authorize", { body: { phrase: text } }); await api("/agent/settings", { method: "PUT", body: { mode: "autonomous" } }); await refresh("/agent", "/dashboard"); onClose(); }, "Autonomous mode is on")}>Authorize</Button></>}>
      <div className="space-y-3 text-sm">
        <p>In autonomous mode Jobbr submits applications in your name without asking each time, when a job passes all of your rules.</p>
        <ul className="list-disc space-y-1 pl-5 text-[13px] text-muted">
          <li>It only submits on portal types you allow. Currently: <span className="font-medium text-ink">{portals.map(titleCase).join(", ") || "none"}</span>. “Mock” is the built-in simulated employer for safe testing.</li>
          <li>It always stops for CAPTCHAs, sign-ins, verification codes, legal declarations and sensitive questions.</li>
          <li>Many employers and job sites restrict automated applications. You are responsible for enabling a portal only where that is permitted.</li>
          <li>You can pause, stop or revoke this at any time. Every action is in the audit log.</li>
        </ul>
        <Field label={`Type: ${phrase}`}><Input value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" placeholder={phrase} /></Field>
      </div>
    </Modal>
  );
}

function Rules({ agent }: { agent: any }) {
  const [r, setR] = useState<any>(agent.rules);
  const [s, setS] = useState<any>(agent.schedule);
  const { busy, run } = useAction();
  const num = (v: string) => (v === "" ? null : Number(v));
  const toggle = (list: string[], k: string) => (list.includes(k) ? list.filter((x) => x !== k) : [...list, k]);
  const save = () => run("save", async () => { await api("/agent/settings", { method: "PUT", body: { rules: r, schedule: s } }); await refresh("/agent", "/dashboard"); }, "Rules saved");
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardTitle hint="A job must pass all of these before the agent prepares an application.">Which jobs qualify</CardTitle>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Daily application limit" hint="1 to 50. A safety cap, not a quota."><Input type="number" min={1} max={50} value={r.daily_application_limit} onChange={(e) => setR({ ...r, daily_application_limit: Number(e.target.value) })} /></Field>
            <Field label="Minimum match score" hint="0 to 100"><Input type="number" min={0} max={100} value={r.min_match_score} onChange={(e) => setR({ ...r, min_match_score: Number(e.target.value) })} /></Field>
            <Field label="Minimum salary (annual)" hint="Leave empty for no minimum"><Input type="number" min={0} value={r.min_salary ?? ""} onChange={(e) => setR({ ...r, min_salary: num(e.target.value) })} /></Field>
            <Field label="Maximum commute (km)" hint="On-site and hybrid roles only"><Input type="number" min={0} value={r.max_commute_km ?? ""} onChange={(e) => setR({ ...r, max_commute_km: num(e.target.value) })} /></Field>
            <Field className="sm:col-span-2" label="Preferred industries" hint="Empty means any"><TagInput value={r.industries} onChange={(v) => setR({ ...r, industries: v })} placeholder="e.g. Software, Healthcare" /></Field>
            <Field className="sm:col-span-2" label="Excluded companies"><TagInput value={r.excluded_companies} onChange={(v) => setR({ ...r, excluded_companies: v })} placeholder="Never apply to these" /></Field>
          </div>
          <div className="mt-4">
            <p className="mb-2 text-[13px] font-medium">Employment types</p>
            <div className="flex flex-wrap gap-2">
              {["full-time", "part-time", "contract", "internship"].map((t) => (
                <button key={t} aria-pressed={r.employment_types.includes(t)} onClick={() => setR({ ...r, employment_types: toggle(r.employment_types, t) })}
                  className={cx("rounded-lg border px-3 py-1.5 text-[13px] capitalize", r.employment_types.includes(t) ? "border-accent bg-accent-soft text-accent-ink" : "border-line hover:bg-raised")}>{t}</button>
              ))}
              <span className="self-center text-xs text-muted">None selected means any.</span>
            </div>
          </div>
          <div className="mt-3"><Toggle label="Remote roles only" checked={r.remote_only} onChange={(v) => setR({ ...r, remote_only: v })} /></div>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardTitle hint="In assisted mode every application needs approval. These apply in autonomous mode.">Ask me first when…</CardTitle>
            <div className="space-y-2">
              {APPROVALS.map(([k, label]) => (
                <label key={k} className="flex cursor-pointer items-start gap-2.5 text-sm"><input type="checkbox" className="mt-0.5 accent-[rgb(var(--accent))]" checked={r.require_approval.includes(k)} onChange={() => setR({ ...r, require_approval: toggle(r.require_approval, k) })} />{label}</label>
              ))}
            </div>
            <p className="mt-3 text-xs text-muted">Regardless of these settings, the agent always stops for CAPTCHAs, sign-ins, verification codes, sensitive questions without an approved answer, and postings containing hidden instructions.</p>
          </Card>
          <Card>
            <CardTitle hint="Where autonomous mode may press submit. Assisted mode can fill forms on any of them.">Portals for autonomous submission</CardTitle>
            <div className="flex flex-wrap gap-2">
              {PORTALS.map((p) => (
                <button key={p} aria-pressed={r.allowed_portals.includes(p)} onClick={() => setR({ ...r, allowed_portals: toggle(r.allowed_portals, p) })}
                  className={cx("rounded-lg border px-3 py-1.5 text-[13px]", r.allowed_portals.includes(p) ? "border-accent bg-accent-soft text-accent-ink" : "border-line hover:bg-raised")}>{p === "mock" ? "Mock (simulated)" : p === "generic" ? "Other employer sites" : titleCase(p)}</button>
              ))}
            </div>
            {r.allowed_portals.some((p: string) => p !== "mock") && <div className="mt-3"><Notice tone="warn">Check each employer's terms before enabling real portals. Some prohibit automated submissions; where they do, leave the portal off and use assisted mode.</Notice></div>}
          </Card>
        </div>
      </div>

      <Card>
        <CardTitle hint="When enabled, the agent runs a cycle on its own inside this window.">Schedule</CardTitle>
        <Toggle label="Run on a schedule" checked={s.enabled} onChange={(v) => setS({ ...s, enabled: v })} />
        <div className={cx("mt-3 grid gap-4 sm:grid-cols-4", !s.enabled && "pointer-events-none opacity-50")}>
          <div className="sm:col-span-4"><p className="mb-2 text-[13px] font-medium">Days</p><div className="flex flex-wrap gap-2">{days.map((d, i) => (
            <button key={d} aria-pressed={s.days.includes(i)} onClick={() => setS({ ...s, days: s.days.includes(i) ? s.days.filter((x: number) => x !== i) : [...s.days, i].sort() })}
              className={cx("w-12 rounded-lg border py-1.5 text-[13px]", s.days.includes(i) ? "border-accent bg-accent-soft text-accent-ink" : "border-line hover:bg-raised")}>{d}</button>))}</div></div>
          <Field label="From (hour)"><Input type="number" min={0} max={23} value={s.start_hour} onChange={(e) => setS({ ...s, start_hour: Number(e.target.value) })} /></Field>
          <Field label="Until (hour)"><Input type="number" min={1} max={24} value={s.end_hour} onChange={(e) => setS({ ...s, end_hour: Number(e.target.value) })} /></Field>
          <Field label="Time zone" hint="IANA name"><Input value={s.timezone} onChange={(e) => setS({ ...s, timezone: e.target.value })} placeholder="America/Toronto" /></Field>
          <Field label="Every">
            <Select value={s.cycle_minutes} onChange={(e) => setS({ ...s, cycle_minutes: Number(e.target.value) })}>{[30, 60, 120, 240, 480, 1440].map((m) => <option key={m} value={m}>{m < 60 ? `${m} minutes` : m === 60 ? "hour" : m === 1440 ? "day" : `${m / 60} hours`}</option>)}</Select>
          </Field>
        </div>
      </Card>
      <div className="flex justify-end"><Button variant="primary" loading={busy === "save"} onClick={save}>Save rules</Button></div>
    </div>
  );
}

function Permissions({ agent, onAuthorize }: { agent: any; onAuthorize: () => void }) {
  const { run } = useAction();
  const set = (k: string, v: boolean) => {
    if (k === "submit_applications" && v && !agent.autonomous_authorized_at) return onAuthorize();
    run(k, async () => { await api("/agent/settings", { method: "PUT", body: { permissions: { ...agent.permissions, [k]: v } } }); await refresh("/agent"); }, "Permission updated");
  };
  return (
    <Card>
      <CardTitle hint="The agent can only do what is switched on here. Changes take effect immediately and are recorded in the audit log.">What the agent may do</CardTitle>
      <div className="divide-y divide-line">{PERMS.map(([k, label, hint]) => <Toggle key={k} label={label} hint={hint} checked={!!agent.permissions[k]} onChange={(v) => set(k, v)} />)}</div>
    </Card>
  );
}
