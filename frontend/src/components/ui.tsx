"use client";

import { AlertTriangle, Check, ChevronDown, Info, Loader2, X } from "lucide-react";
import Link from "next/link";
import React, { createContext, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import { ApiError, cx } from "@/lib/api";

// ---------------------------------------------------------------- buttons

type Variant = "primary" | "secondary" | "ghost" | "danger" | "soft";
const VARIANT: Record<Variant, string> = {
  primary: "bg-accent text-accent-fg hover:bg-accent-strong shadow-sm active:shadow-none",
  secondary: "bg-surface text-ink shadow-sm hover:text-ink/80 active:shadow-inset",
  ghost: "text-muted hover:text-ink hover:bg-line/50",
  danger: "bg-bad text-white hover:opacity-90",
  soft: "bg-accent-soft text-accent-ink hover:bg-accent/15 active:shadow-inset",
};

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md"; loading?: boolean; icon?: React.ReactNode };

export function Button({ variant = "secondary", size = "md", loading, icon, className, children, disabled, ...rest }: BtnProps) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      className={cx(
        "inline-flex select-none items-center justify-center gap-1.5 whitespace-nowrap rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-8 px-2.5 text-[13px]" : "h-9 px-3.5 text-sm",
        VARIANT[variant],
        className,
      )}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
}

export function LinkButton({ href, variant = "secondary", size = "md", icon, children, className, external }: { href: string; variant?: Variant; size?: "sm" | "md"; icon?: React.ReactNode; children: React.ReactNode; className?: string; external?: boolean }) {
  const cls = cx("inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg font-medium transition-colors", size === "sm" ? "h-8 px-2.5 text-[13px]" : "h-9 px-3.5 text-sm", VARIANT[variant], className);
  return external ? (
    <a href={href} target="_blank" rel="noopener noreferrer" className={cls}>{icon}{children}</a>
  ) : (
    <Link href={href} className={cls}>{icon}{children}</Link>
  );
}

// ---------------------------------------------------------------- layout

export function Card({ className, children, pad = true }: { className?: string; children: React.ReactNode; pad?: boolean }) {
  return <section className={cx("rounded-2xl border border-line/40 bg-surface shadow-card", pad && "p-5", className)}>{children}</section>;
}

export function CardTitle({ children, action, hint }: { children: React.ReactNode; action?: React.ReactNode; hint?: React.ReactNode }) {
  return (
    <div className="mb-4 flex items-start justify-between gap-3">
      <div className="min-w-0">
        <h2 className="text-[15px] font-semibold tracking-tight">{children}</h2>
        {hint && <p className="mt-0.5 text-[13px] text-muted">{hint}</p>}
      </div>
      {action && <div className="flex shrink-0 items-center gap-2">{action}</div>}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-[22px] font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 max-w-2xl text-sm text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

// ---------------------------------------------------------------- small pieces

type Tone = "neutral" | "accent" | "ok" | "warn" | "bad" | "info";
const TONE: Record<Tone, string> = {
  neutral: "bg-line/60 text-muted", accent: "bg-accent-soft text-accent-ink", ok: "bg-ok-soft text-ok", warn: "bg-warn-soft text-warn",
  bad: "bg-bad-soft text-bad", info: "bg-info-soft text-info",
};

export function Badge({ tone = "neutral", children, className, title }: { tone?: Tone; children: React.ReactNode; className?: string; title?: string }) {
  return <span title={title} className={cx("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-2xs font-medium", TONE[tone], className)}>{children}</span>;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx("h-4 w-4 animate-spin text-muted", className)} aria-label="Loading" />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton", className)} aria-hidden />;
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className={cx("h-12", i % 2 ? "w-11/12" : "w-full")} />)}
    </div>
  );
}

export function EmptyState({ icon, title, children, action }: { icon?: React.ReactNode; title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-line px-6 py-10 text-center">
      {icon && <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-accent-soft text-accent-ink">{icon}</div>}
      <p className="font-medium">{title}</p>
      {children && <div className="mt-1 max-w-md text-[13px] text-muted">{children}</div>}
      {action && <div className="mt-4 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <div role="alert" className="flex items-start gap-3 rounded-xl border border-bad/30 bg-bad-soft px-4 py-3 text-sm text-bad">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1">{msg}</div>
      {retry && <button onClick={retry} className="shrink-0 font-medium underline underline-offset-2">Try again</button>}
    </div>
  );
}

export function Notice({ tone = "info", children, title }: { tone?: "info" | "warn" | "ok" | "bad"; children: React.ReactNode; title?: string }) {
  const Icon = tone === "warn" || tone === "bad" ? AlertTriangle : tone === "ok" ? Check : Info;
  const cls = { info: "border-info/25 bg-info-soft text-info", warn: "border-warn/30 bg-warn-soft text-warn", ok: "border-ok/25 bg-ok-soft text-ok", bad: "border-bad/30 bg-bad-soft text-bad" }[tone];
  return (
    <div className={cx("flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-[13px]", cls)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0 text-ink/90">{title && <span className="font-semibold">{title} </span>}{children}</div>
    </div>
  );
}

/** Loading / error / empty wrapper for SWR results. */
export function Async<T>({ state, children, empty, rows = 4, isEmpty }: {
  state: { data?: T; error?: ApiError; isLoading: boolean; mutate: () => any };
  children: (data: T) => React.ReactNode; empty?: React.ReactNode; rows?: number; isEmpty?: (d: T) => boolean;
}) {
  if (state.error && state.data === undefined) return <ErrorState error={state.error} retry={() => state.mutate()} />;
  if (state.data === undefined) return <SkeletonRows rows={rows} />;
  if (empty && (isEmpty ? isEmpty(state.data) : Array.isArray(state.data) && state.data.length === 0)) return <>{empty}</>;
  return <>{children(state.data)}</>;
}

// ---------------------------------------------------------------- form controls

const fieldCls = "w-full rounded-lg border border-transparent bg-bg px-3 text-sm text-ink placeholder:text-faint transition-colors hover:border-line focus:border-accent/60 focus:outline-none focus:ring-2 focus:ring-accent/20 disabled:opacity-60";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...p }, ref) {
  return <input ref={ref} {...p} className={cx(fieldCls, "h-9", className)} />;
});

export function Textarea({ className, ...p }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...p} className={cx(fieldCls, "min-h-[88px] py-2 leading-relaxed", className)} />;
}

export function Select({ className, children, ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <span className={cx("relative inline-block", className?.includes("w-") ? "" : "w-full")}>
      <select {...p} className={cx(fieldCls, "h-9 appearance-none pr-8", className)}>{children}</select>
      <ChevronDown className="pointer-events-none absolute right-2.5 top-2.5 h-4 w-4 text-faint" aria-hidden />
    </span>
  );
}

export function Field({ label, hint, error, children, className }: { label: string; hint?: React.ReactNode; error?: string; children: React.ReactElement; className?: string }) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block text-[13px] font-medium">{label}</label>
      {React.cloneElement(children as React.ReactElement<any>, { id, "aria-invalid": !!error || undefined })}
      {error ? <p className="mt-1 text-xs text-bad">{error}</p> : hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </div>
  );
}

export function Toggle({ checked, onChange, label, hint, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: React.ReactNode; disabled?: boolean }) {
  return (
    <label className={cx("flex cursor-pointer items-start justify-between gap-4 py-2", disabled && "cursor-not-allowed opacity-60")}>
      <span className="min-w-0">
        <span className="block text-sm font-medium">{label}</span>
        {hint && <span className="block text-[13px] text-muted">{hint}</span>}
      </span>
      <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
        className={cx("relative mt-0.5 h-5 w-9 shrink-0 rounded-full transition-colors", checked ? "bg-accent" : "bg-raised shadow-inset")}>
        <span className={cx("absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all", checked ? "left-[18px]" : "left-0.5")} />
      </button>
    </label>
  );
}

export function TagInput({ value, onChange, placeholder, id }: { value: string[]; onChange: (v: string[]) => void; placeholder?: string; id?: string }) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const t = draft.trim().replace(/,$/, "");
    if (t && !value.some((v) => v.toLowerCase() === t.toLowerCase())) onChange([...value, t]);
    setDraft("");
  };
  return (
    <div className="flex min-h-9 flex-wrap items-center gap-1.5 rounded-lg border border-transparent bg-bg px-2 py-1.5 shadow-inset focus-within:border-accent/60 focus-within:ring-2 focus-within:ring-accent/20">
      {value.map((t) => (
        <span key={t} className="inline-flex items-center gap-1 rounded-md bg-accent-soft px-1.5 py-0.5 text-xs font-medium text-accent-ink">
          {t}
          <button type="button" aria-label={`Remove ${t}`} onClick={() => onChange(value.filter((x) => x !== t))} className="opacity-70 hover:opacity-100"><X className="h-3 w-3" /></button>
        </span>
      ))}
      <input id={id} value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={add} placeholder={value.length ? "" : placeholder}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
          else if (e.key === "Backspace" && !draft && value.length) onChange(value.slice(0, -1));
        }}
        className="min-w-[120px] flex-1 bg-transparent text-sm outline-none placeholder:text-faint" />
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, items, className }: { value: T; onChange: (v: T) => void; items: { key: T; label: string; count?: number }[]; className?: string }) {
  return (
    <div role="tablist" className={cx("inline-flex max-w-full gap-0.5 overflow-x-auto rounded-lg bg-bg p-1 shadow-inset", className)}>
      {items.map((t) => (
        <button key={t.key} role="tab" aria-selected={value === t.key} onClick={() => onChange(t.key)}
          className={cx("flex h-7 items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 text-[13px] font-medium transition-colors", value === t.key ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink")}>
          {t.label}
          {t.count != null && <span className="tabular text-2xs text-faint">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- overlays

export function Modal({ open, onClose, title, children, footer, wide }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; footer?: React.ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    ref.current?.focus();
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = prev; };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 p-0 backdrop-blur-[2px] sm:items-center sm:p-6" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title}
        className={cx("flex max-h-[92vh] w-full flex-col rounded-t-2xl border border-line bg-surface shadow-pop outline-none sm:rounded-2xl", wide ? "sm:max-w-3xl" : "sm:max-w-lg")}>
        <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
          <h2 className="text-[15px] font-semibold">{title}</h2>
          <button onClick={onClose} aria-label="Close" className="rounded-md p-1 text-muted hover:bg-line/60 hover:text-ink"><X className="h-4 w-4" /></button>
        </div>
        <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

type Toast = { id: number; tone: "ok" | "bad" | "info"; text: string };
const ToastCtx = createContext<(text: string, tone?: Toast["tone"]) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, tone: Toast["tone"] = "ok") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x.slice(-3), { id, tone, text }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), tone === "bad" ? 7000 : 3800);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex flex-col items-center gap-2 px-4" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={cx("pointer-events-auto flex max-w-md items-start gap-2 rounded-xl border bg-surface px-3.5 py-2.5 text-sm shadow-pop",
            t.tone === "bad" ? "border-bad/40" : t.tone === "ok" ? "border-ok/40" : "border-line")}>
            {t.tone === "bad" ? <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-bad" /> : t.tone === "ok" ? <Check className="mt-0.5 h-4 w-4 shrink-0 text-ok" /> : <Info className="mt-0.5 h-4 w-4 shrink-0 text-info" />}
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/** Runs an async action with a busy flag and reports failures as a toast. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const run = useCallback(async <T,>(key: string, fn: () => Promise<T>, done?: string | ((r: T) => string | void)): Promise<T | undefined> => {
    setBusy(key);
    try {
      const r = await fn();
      const msg = typeof done === "function" ? done(r) : done;
      if (msg) toast(msg, "ok");
      return r;
    } catch (e) {
      toast(e instanceof Error ? e.message : "Something went wrong.", "bad");
      return undefined;
    } finally {
      setBusy(null);
    }
  }, [toast]);
  return { busy, run };
}

// ---------------------------------------------------------------- data display

export function scoreTone(score?: number | null): Tone {
  if (score == null) return "neutral";
  return score >= 80 ? "ok" : score >= 60 ? "accent" : score >= 40 ? "warn" : "bad";
}

const RING: Record<Tone, string> = { ok: "text-ok", accent: "text-accent", warn: "text-warn", bad: "text-bad", neutral: "text-faint", info: "text-info" };

export function ScoreRing({ score, size = 44, label }: { score?: number | null; size?: number; label?: string }) {
  const r = (size - 6) / 2;
  const c = 2 * Math.PI * r;
  const v = score == null ? 0 : Math.max(0, Math.min(100, score));
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="img" aria-label={`${label || "Score"} ${score == null ? "not available" : Math.round(v) + " out of 100"}`}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={4} className="stroke-line" />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={4} strokeLinecap="round" stroke="currentColor"
          strokeDasharray={c} strokeDashoffset={c - (v / 100) * c} className={cx("transition-all duration-500", RING[scoreTone(score)])} />
      </svg>
      <span className="tabular absolute inset-0 flex items-center justify-center font-semibold" style={{ fontSize: size * 0.3 }}>{score == null ? "–" : Math.round(v)}</span>
    </div>
  );
}

export function Bar({ value, tone, className }: { value: number; tone?: Tone; className?: string }) {
  const t = tone || scoreTone(value);
  const fill = { ok: "bg-ok", accent: "bg-accent", warn: "bg-warn", bad: "bg-bad", neutral: "bg-faint", info: "bg-info" }[t];
  return (
    <div className={cx("h-1.5 w-full overflow-hidden rounded-full bg-raised shadow-inset", className)}>
      <div className={cx("h-full rounded-full transition-all duration-500", fill)} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}

export function BasisTag({ basis }: { basis?: string }) {
  if (!basis) return null;
  return basis === "evidence"
    ? <Badge tone="ok" title="Based on facts found in your profile and the posting">Evidence</Badge>
    : <Badge tone="warn" title="An estimate — treat as a guide, not a fact">Estimate</Badge>;
}

export function Chips({ items, tone = "neutral", max }: { items: string[]; tone?: Tone; max?: number }) {
  const shown = max ? items.slice(0, max) : items;
  return (
    <div className="flex flex-wrap gap-1.5">
      {shown.map((s) => <Badge key={s} tone={tone} className="!text-xs">{s}</Badge>)}
      {max && items.length > max && <span className="text-xs text-muted">+{items.length - max} more</span>}
    </div>
  );
}

export function KV({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-1.5 text-sm">
      <dt className="shrink-0 text-muted">{label}</dt>
      <dd className="min-w-0 text-right">{children}</dd>
    </div>
  );
}

export function SimulatedNote({ text }: { text?: string }) {
  return (
    <p className="flex items-start gap-1.5 text-xs text-muted">
      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
      <span>{text || "Simulated assessment. Jobbr does not have access to any employer's or vendor's screening algorithm; scores estimate general résumé quality and relevance, not an actual screening outcome."}</span>
    </p>
  );
}

export function Confirm({ open, onClose, onConfirm, title, children, confirmLabel = "Confirm", danger, busy }: { open: boolean; onClose: () => void; onConfirm: () => void; title: string; children: React.ReactNode; confirmLabel?: string; danger?: boolean; busy?: boolean }) {
  return (
    <Modal open={open} onClose={onClose} title={title} footer={<><Button onClick={onClose}>Cancel</Button><Button variant={danger ? "danger" : "primary"} loading={busy} onClick={onConfirm}>{confirmLabel}</Button></>}>
      <div className="text-sm text-muted">{children}</div>
    </Modal>
  );
}
