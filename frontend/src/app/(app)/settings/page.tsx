"use client";

import { Download, Monitor, Moon, ShieldCheck, Sun, Trash2 } from "lucide-react";
import React, { useEffect, useState } from "react";
import { type Theme, useTheme } from "@/components/providers";
import { useMe } from "@/components/shell";
import { Async, Badge, Button, Card, CardTitle, Field, Input, LinkButton, Modal, PageHeader, Select, useAction } from "@/components/ui";
import { BASE, api, cx, fileUrl, fmtDate, refresh, titleCase, useApi } from "@/lib/api";

const PERM_LABEL: Record<string, string> = {
  discover_jobs: "Search for jobs", tailor_documents: "Tailor résumés and cover letters", fill_forms: "Fill in application forms",
  submit_applications: "Submit applications", send_email: "Send email", create_calendar_events: "Create calendar events",
};

export default function SettingsPage() {
  const me = useMe();
  const { theme, setTheme } = useTheme();
  const agent = useApi<any>("/agent");
  const profiles = useApi<any>("/ats/profiles");
  const status = useApi<any>("/status");
  const [name, setName] = useState(me.name);
  const [del, setDel] = useState(false);
  const { busy, run } = useAction();
  useEffect(() => setName(me.name), [me.name]);

  const patch = (body: any, msg: string) => run("save", async () => { await api("/me", { method: "PATCH", body }); await refresh("/me"); }, msg);
  const pickTheme = (t: Theme) => { setTheme(t); api("/me", { method: "PATCH", body: { settings: { theme: t } } }).catch(() => {}); };

  return (
    <>
      <PageHeader title="Settings" subtitle="Appearance, privacy and what the agent is allowed to do." />
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardTitle>Account</CardTitle>
          <div className="space-y-3">
            <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="Email" hint="Used to sign in. It never leaves this install."><Input value={me.email} disabled /></Field>
            <Button variant="primary" disabled={!name.trim() || name === me.name} loading={busy === "save"} onClick={() => patch({ name: name.trim() }, "Name updated")}>Save</Button>
          </div>
        </Card>

        <Card>
          <CardTitle>Appearance</CardTitle>
          <div role="radiogroup" aria-label="Theme" className="grid grid-cols-3 gap-2">
            {([["system", "System", Monitor], ["light", "Light", Sun], ["dark", "Dark", Moon]] as const).map(([k, label, Icon]) => (
              <button key={k} role="radio" aria-checked={theme === k} onClick={() => pickTheme(k)}
                className={cx("flex flex-col items-center gap-2 rounded-xl border px-3 py-4 text-[13px] font-medium", theme === k ? "border-accent bg-accent-soft text-accent-ink" : "border-line hover:bg-raised")}>
                <Icon className="h-5 w-5" />{label}
              </button>
            ))}
          </div>
        </Card>

        <Card>
          <CardTitle hint="Used when the agent tailors a résumé without you choosing a profile.">Default ATS simulation profile</CardTitle>
          <Async state={profiles} rows={1}>
            {(d) => (<>
              <Select value={me.settings.ats_profile || "generic"} onChange={(e) => patch({ settings: { ats_profile: e.target.value } }, "Default profile saved")}>
                {d.profiles.map((p: any) => <option key={p.key} value={p.key}>{p.label}</option>)}
              </Select>
              <p className="mt-2 text-xs text-muted">{d.disclaimer}</p>
            </>)}
          </Async>
        </Card>

        <Card>
          <CardTitle action={<LinkButton href="/agent" size="sm">Change</LinkButton>} hint="Nothing outside these permissions happens without asking you.">Agent permissions</CardTitle>
          <Async state={agent} rows={3}>
            {(a) => (
              <ul className="space-y-2 text-sm">
                <li className="flex items-center justify-between"><span>Mode</span><Badge tone="accent">{titleCase(a.mode)}</Badge></li>
                {Object.entries(a.permissions).map(([k, v]) => (
                  <li key={k} className="flex items-center justify-between gap-3"><span>{PERM_LABEL[k] || titleCase(k)}</span><Badge tone={v ? "ok" : "neutral"}>{v ? "Allowed" : "Off"}</Badge></li>
                ))}
                <li className="flex items-center justify-between gap-3"><span>Autonomous submission</span>
                  <Badge tone={a.autonomous_authorized_at ? "warn" : "neutral"}>{a.autonomous_authorized_at ? `Authorized ${fmtDate(a.autonomous_authorized_at)}` : "Not authorized"}</Badge></li>
              </ul>
            )}
          </Async>
        </Card>

        <Card>
          <CardTitle hint="Screenshots, agent run logs and imported emails older than this are deleted automatically.">Data retention</CardTitle>
          <Select value={String(me.settings.retention_days ?? 0)} onChange={(e) => patch({ settings: { retention_days: Number(e.target.value) } }, "Retention saved")}>
            <option value="0">Keep until I delete it</option><option value="30">30 days</option><option value="90">90 days</option><option value="180">180 days</option><option value="365">1 year</option>
          </Select>
          <p className="mt-3 flex items-start gap-2 text-xs text-muted"><ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ok" />Your documents and credentials stay on this server. Mailbox credentials are encrypted at rest, and personal data is only sent to the employer forms you apply to.</p>
        </Card>

        <Card>
          <CardTitle>Your data</CardTitle>
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-3"><div><p className="text-sm font-medium">Export everything</p><p className="text-[13px] text-muted">A zip of your profile, résumés, applications, emails and logs.</p></div>
              <a href={fileUrl("/me/export")} className="inline-flex h-9 shrink-0 items-center gap-2 rounded-lg border border-line bg-surface px-3 text-[13px] font-medium hover:bg-raised"><Download className="h-4 w-4" />Export</a></div>
            <div className="flex items-center justify-between gap-3 border-t border-line pt-3"><div><p className="text-sm font-medium">Delete account</p><p className="text-[13px] text-muted">Removes your account and every file Jobbr holds for you. This cannot be undone.</p></div>
              <Button variant="danger" icon={<Trash2 className="h-4 w-4" />} onClick={() => setDel(true)}>Delete</Button></div>
          </div>
        </Card>
      </div>
      {status.data && <p className="mt-6 text-xs text-faint">Jobbr {status.data.version} · database: {status.data.database} · queue: {status.data.queue} · free and open source, no plans or limits.</p>}
      <DeleteModal open={del} onClose={() => setDel(false)} />
    </>
  );
}

function DeleteModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [pw, setPw] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true); setError("");
    try { await api("/me/delete", { body: { password: pw } }); window.location.href = `${BASE}/login`; }
    catch (e) { setError(e instanceof Error ? e.message : "Could not delete the account."); setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="Delete your account and all data?" footer={<><Button onClick={onClose}>Keep my account</Button><Button variant="danger" loading={busy} disabled={!pw} onClick={go}>Delete everything</Button></>}>
      <p className="mb-3 text-sm text-muted">Your profile, résumés, applications, emails, screenshots, logs and stored credentials are permanently deleted. Export first if you want a copy.</p>
      <Field label="Confirm with your password" error={error}><Input type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
    </Modal>
  );
}
