"use client";

import { Check, ExternalLink, FileSignature, HelpCircle, KeyRound, Lock, ScanFace, Send, ShieldQuestion, X } from "lucide-react";
import Link from "next/link";
import React, { useState } from "react";
import { Badge, Button, Card, Input, Textarea, useAction } from "@/components/ui";
import { api, fileUrl, refresh, timeAgo } from "@/lib/api";

const META: Record<string, { label: string; icon: React.ElementType; why: string }> = {
  approval: { label: "Approval", icon: Send, why: "The form is filled in. Nothing is sent until you approve." },
  manual_submit: { label: "Ready for you", icon: Send, why: "Your documents are ready. Submit on the employer's site yourself, or turn on the “fill forms” permission (AI Agent → Permissions) to have Jobbr fill the form for your review." },
  legal_declaration: { label: "Legal declaration", icon: FileSignature, why: "Only you can make a legal statement. Read it before confirming." },
  sensitive_question: { label: "Sensitive question", icon: ShieldQuestion, why: "Jobbr never guesses answers about eligibility, background, health or identity." },
  unknown_answer: { label: "Needs your input", icon: HelpCircle, why: "Jobbr could not answer this accurately from your profile." },
  captcha: { label: "CAPTCHA", icon: ScanFace, why: "Jobbr does not solve or bypass CAPTCHAs. Complete the application on the site yourself." },
  mfa: { label: "Verification code", icon: KeyRound, why: "A one-time code is required. Jobbr does not handle verification codes." },
  identity_verification: { label: "Identity check", icon: ScanFace, why: "Identity details must come from you directly." },
  account_required: { label: "Account required", icon: Lock, why: "This site needs a login. Jobbr does not create accounts or handle passwords." },
  off_site: { label: "Left employer site", icon: ExternalLink, why: "The form tried to navigate to a different site, so the agent stopped." },
};

export function InterventionCard({ iv, showJob = true, onDone }: { iv: any; showJob?: boolean; onDone?: () => void }) {
  const meta = META[iv.kind] || META.unknown_answer;
  const d = iv.detail || {};
  const needsValue = (iv.kind === "sensitive_question" || iv.kind === "unknown_answer") && d.sig;
  const [value, setValue] = useState("");
  const [remember, setRemember] = useState(iv.kind === "sensitive_question");
  const [agree, setAgree] = useState(false);
  const { busy, run } = useAction();
  const url = d.url || d.apply_url || iv.job?.apply_url;

  const resolve = (action: string, done: string) => run(action, async () => {
    const r = await api(`/agent/interventions/${iv.id}/resolve`, { body: { action, value: needsValue && action !== "dismiss" ? value : undefined, remember } });
    await refresh("/agent", "/applications", "/dashboard", "/answers");
    onDone?.();
    return r;
  }, (r: any) => (r?.resumed ? `${done} The agent is continuing.` : done));

  return (
    <Card className="border-accent/30">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent-ink"><meta.icon className="h-[18px] w-[18px]" /></span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="accent">{meta.label}</Badge>
            <span className="text-xs text-faint">{timeAgo(iv.created_at)}</span>
          </div>
          <p className="mt-1 font-medium">{iv.title}</p>
          {showJob && iv.job && <p className="text-[13px] text-muted">{iv.job.title} · {iv.job.company} {iv.application_id && <Link className="text-accent-ink hover:underline" href={`/applications/${iv.application_id}`}>Open application</Link>}</p>}
          <p className="mt-1 text-[13px] text-muted">{d.reason || meta.why}</p>

          {iv.kind === "approval" && d.reasons?.length > 0 && (
            <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[13px]">{d.reasons.map((r: string) => <li key={r}>Approval needed because it {r}.</li>)}</ul>
          )}
          {iv.kind === "legal_declaration" && (
            <div className="mt-3 rounded-lg border border-line bg-raised p-3 text-[13px]">
              <p className="mb-2 italic">“{d.text || d.field}”</p>
              <label className="flex cursor-pointer items-start gap-2"><input type="checkbox" className="mt-0.5 accent-[rgb(var(--accent))]" checked={agree} onChange={(e) => setAgree(e.target.checked)} /><span>I have read this declaration and confirm it myself.</span></label>
            </div>
          )}
          {needsValue && (
            <div className="mt-3 space-y-2">
              <p className="text-sm font-medium">{d.field}</p>
              {d.options?.length ? (
                <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={d.field}>
                  {d.options.map((o: string) => (
                    <button key={o} role="radio" aria-checked={value === o} onClick={() => setValue(o)}
                      className={`rounded-lg border px-3 py-1.5 text-sm ${value === o ? "border-accent bg-accent-soft text-accent-ink" : "border-line hover:bg-raised"}`}>{o}</button>
                  ))}
                </div>
              ) : (d.field || "").length > 60 ? <Textarea aria-label={d.field} rows={3} value={value} onChange={(e) => setValue(e.target.value)} placeholder="Your answer" />
                : <Input aria-label={d.field} value={value} onChange={(e) => setValue(e.target.value)} placeholder="Your answer" />}
              <label className="flex cursor-pointer items-center gap-2 text-[13px] text-muted"><input type="checkbox" className="accent-[rgb(var(--accent))]" checked={remember} onChange={(e) => setRemember(e.target.checked)} />Save to my approved answers and reuse it for this question</label>
            </div>
          )}
          {iv.has_screenshot && (
            <a href={fileUrl(`/agent/interventions/${iv.id}/screenshot`)} target="_blank" rel="noopener noreferrer" className="mt-3 block overflow-hidden rounded-lg border border-line">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={fileUrl(`/agent/interventions/${iv.id}/screenshot`)} alt="What the agent sees on the employer's page" className="max-h-56 w-full object-cover object-top" loading="lazy" />
            </a>
          )}
          {d.errors?.length > 0 && <ul className="mt-2 list-disc pl-4 text-[13px] text-bad">{d.errors.map((e: string) => <li key={e}>{e}</li>)}</ul>}

          <div className="mt-4 flex flex-wrap gap-2">
            {iv.kind === "approval" && <Button variant="primary" size="sm" icon={<Send className="h-3.5 w-3.5" />} loading={busy === "approve"} onClick={() => resolve("approve", "Approved.")}>Approve and submit</Button>}
            {iv.kind === "legal_declaration" && <Button variant="primary" size="sm" disabled={!agree} loading={busy === "approve"} onClick={() => resolve("approve", "Declaration confirmed.")}>Confirm declaration</Button>}
            {needsValue && <Button variant="primary" size="sm" disabled={!value.trim()} loading={busy === "answer"} onClick={() => resolve("answer", "Answer saved.")}>Use this answer</Button>}
            {url && <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-[13px] font-medium hover:bg-raised"><ExternalLink className="h-3.5 w-3.5" />Open employer page</a>}
            {!["approval", "legal_declaration"].includes(iv.kind) && !needsValue && (
              <Button size="sm" variant={iv.kind === "manual_submit" ? "primary" : "secondary"} icon={<Check className="h-3.5 w-3.5" />} loading={busy === "mark_applied"} onClick={() => resolve("mark_applied", "Marked as applied.")}>I submitted it myself</Button>
            )}
            <Button size="sm" variant="ghost" icon={<X className="h-3.5 w-3.5" />} loading={busy === "dismiss"} onClick={() => resolve("dismiss", "Dismissed.")}>Dismiss</Button>
          </div>
        </div>
      </div>
    </Card>
  );
}
