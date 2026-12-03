"use client";

import { Calendar, KeyRound, Mail, Plug, Trash2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import React, { Suspense, useState } from "react";
import { Async, Badge, Button, Card, CardTitle, Confirm, Field, Input, Modal, Notice, PageHeader, Toggle, useAction } from "@/components/ui";
import { api, timeAgo, useApi } from "@/lib/api";

const SCOPE_LABEL: Record<string, string> = { read: "Read email", send: "Send email", calendar: "Calendar" };
const OAUTH_MSG: Record<string, string> = { cancelled: "Connection was cancelled. Nothing was changed.", failed: "The provider rejected the connection. Check the OAuth client settings and try again.", session: "That sign-in belonged to a different Jobbr session. Try again." };

function Inner() {
  const state = useApi<any>("/integrations");
  const params = useSearchParams();
  const [imap, setImap] = useState(false);
  const [oauth, setOauth] = useState<any>(null);
  const [remove, setRemove] = useState<any>(null);
  const { busy, run } = useAction();
  const err = params.get("error");
  const ok = params.get("connected");

  return (
    <>
      <PageHeader title="Integrations" subtitle="Optional connections. Jobbr works without any of them, and each one only gets the access you choose." />
      {err && <div className="mb-4"><Notice tone="bad">{OAUTH_MSG[err] || "Connection failed."}</Notice></div>}
      {ok && <div className="mb-4"><Notice tone="ok">Connected. Jobbr will check this mailbox for replies to your applications.</Notice></div>}
      <Async state={state} rows={5}>
        {(d) => (
          <div className="space-y-5">
            <Card>
              <CardTitle>Connected accounts</CardTitle>
              {d.connected.length === 0 ? <p className="text-sm text-muted">Nothing connected yet. You can also paste or forward emails into the Inbox by hand.</p> : (
                <ul className="divide-y divide-line">
                  {d.connected.map((c: any) => (
                    <li key={c.id} className="flex flex-wrap items-center gap-3 py-3">
                      <Mail className="h-4 w-4 text-muted" />
                      <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{c.account}</p>
                        <p className="text-xs text-muted">{d.providers.find((p: any) => p.key === c.provider)?.label || c.provider} · {c.last_sync_at ? `synced ${timeAgo(c.last_sync_at)}` : "not synced yet"}</p></div>
                      {c.scopes.map((s: string) => <Badge key={s} tone={s === "read" ? "neutral" : "warn"}>{SCOPE_LABEL[s] || s}</Badge>)}
                      <Badge tone={c.status === "active" ? "ok" : "bad"}>{c.status}</Badge>
                      <Button size="sm" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={() => setRemove(c)}>Disconnect</Button>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <div className="grid gap-4 lg:grid-cols-3">
              {d.providers.map((p: any) => (
                <Card key={p.key} className="flex flex-col">
                  <div className="flex items-center gap-2">{p.key === "imap" ? <KeyRound className="h-4 w-4 text-accent" /> : <Plug className="h-4 w-4 text-accent" />}<h3 className="text-[15px] font-semibold">{p.label}</h3></div>
                  <p className="mt-2 flex-1 text-[13px] text-muted">
                    {p.type === "oauth" ? (p.configured ? "Sign in with the provider. Jobbr never sees your password and you choose the access level." : p.setup) : p.setup}
                  </p>
                  {p.type === "oauth" && !p.configured && <p className="mt-2 break-all rounded-lg bg-raised px-2.5 py-2 font-mono text-2xs text-muted">Redirect URI: {p.redirect_uri}</p>}
                  <div className="mt-4">
                    {p.type === "oauth"
                      ? <Button variant={p.configured ? "primary" : "secondary"} disabled={!p.configured} onClick={() => setOauth(p)}>{p.configured ? "Connect" : "Needs setup"}</Button>
                      : <Button variant="primary" onClick={() => setImap(true)}>Connect mailbox</Button>}
                  </div>
                </Card>
              ))}
            </div>

            <Card>
              <CardTitle hint="Free government and aggregator job APIs that need a (free) key, set in the server's .env file.">Job source API keys</CardTitle>
              <ul className="space-y-2 text-sm">
                <li className="flex items-center justify-between gap-3"><span>USAJOBS <span className="text-muted">· JOBBR_USAJOBS_KEY, JOBBR_USAJOBS_EMAIL</span></span><Badge tone={d.job_api_keys.usajobs ? "ok" : "neutral"}>{d.job_api_keys.usajobs ? "Configured" : "Not set"}</Badge></li>
                <li className="flex items-center justify-between gap-3"><span>Adzuna <span className="text-muted">· JOBBR_ADZUNA_APP_ID, JOBBR_ADZUNA_APP_KEY</span></span><Badge tone={d.job_api_keys.adzuna ? "ok" : "neutral"}>{d.job_api_keys.adzuna ? "Configured" : "Not set"}</Badge></li>
              </ul>
              <p className="mt-3 text-xs text-muted">Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee and the remote-job feeds need no key. Add company boards from Job Discovery → Sources.</p>
            </Card>
          </div>
        )}
      </Async>

      <OAuthModal provider={oauth} onClose={() => setOauth(null)} />
      <ImapModal open={imap} onClose={() => setImap(false)} onDone={() => { setImap(false); state.mutate(); }} />
      <Confirm open={!!remove} onClose={() => setRemove(null)} danger title="Disconnect this account?" confirmLabel="Disconnect" busy={busy === "rm"}
        onConfirm={() => run("rm", async () => { await api(`/integrations/${remove.id}`, { method: "DELETE" }); setRemove(null); state.mutate(); }, "Disconnected and stored credentials deleted")}>
        Jobbr deletes the stored credentials for {remove?.account}. Emails already imported stay in your inbox until you delete them.
      </Confirm>
    </>
  );
}

function OAuthModal({ provider, onClose }: { provider: any; onClose: () => void }) {
  const [send, setSend] = useState(false);
  const [cal, setCal] = useState(false);
  const { busy, run } = useAction();
  if (!provider) return null;
  const go = () => run("go", async () => {
    const scopes = ["read", send && "send", cal && "calendar"].filter(Boolean).join(",");
    const r = await api(`/integrations/oauth/${provider.key}/start?scopes=${scopes}`);
    window.location.href = r.url;
  });
  return (
    <Modal open onClose={onClose} title={`Connect ${provider.label}`} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy === "go"} onClick={go}>Continue to sign in</Button></>}>
      <div className="space-y-4">
        <p className="text-sm text-muted">Reading mail is always included so Jobbr can spot replies, interview invitations and rejections. The rest is up to you.</p>
        <Toggle checked={send} onChange={setSend} label="Allow sending email" hint="Only drafts you approve are sent, and only while the “send email” agent permission is on." />
        <Toggle checked={cal} onChange={setCal} label="Allow calendar access" hint={<span className="inline-flex items-center gap-1"><Calendar className="h-3 w-3" />Events are created only after you confirm each one.</span>} />
      </div>
    </Modal>
  );
}

function ImapModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState({ host: "", port: 993, username: "", password: "", smtp_host: "", smtp_port: 465, allow_send: false });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setError(""); setBusy(true);
    try { await api("/integrations/imap", { body: f }); setF({ ...f, password: "" }); onDone(); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not connect."); }
    finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="Connect a mailbox over IMAP" footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!f.host || !f.username || !f.password} onClick={submit}>Test and connect</Button></>}>
      <div className="grid gap-3 sm:grid-cols-[1fr_6rem]">
        <Field label="IMAP server"><Input value={f.host} onChange={(e) => setF({ ...f, host: e.target.value.trim() })} placeholder="imap.example.com" /></Field>
        <Field label="Port"><Input type="number" value={f.port} onChange={(e) => setF({ ...f, port: Number(e.target.value) })} /></Field>
        <Field className="sm:col-span-2" label="Email address"><Input type="email" autoComplete="off" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} /></Field>
        <Field className="sm:col-span-2" label="App password" hint="Create an app-specific password with your mail provider. It is encrypted before it is stored."><Input type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
        <div className="sm:col-span-2"><Toggle checked={f.allow_send} onChange={(v) => setF({ ...f, allow_send: v })} label="Also allow sending (SMTP)" hint="Only approved drafts are ever sent." /></div>
        {f.allow_send && <>
          <Field label="SMTP server"><Input value={f.smtp_host} onChange={(e) => setF({ ...f, smtp_host: e.target.value.trim() })} placeholder="smtp.example.com" /></Field>
          <Field label="Port"><Input type="number" value={f.smtp_port} onChange={(e) => setF({ ...f, smtp_port: Number(e.target.value) })} /></Field>
        </>}
        {error && <p role="alert" className="rounded-lg bg-bad-soft px-3 py-2 text-[13px] text-bad sm:col-span-2">{error}</p>}
      </div>
    </Modal>
  );
}

export default function IntegrationsPage() {
  return <Suspense><Inner /></Suspense>;
}
