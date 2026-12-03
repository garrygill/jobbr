"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Logo } from "@/components/logo";
import { Button, ErrorState, Field, Input, Spinner } from "@/components/ui";
import { api, useApi } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const status = useApi<{ has_users: boolean; version: string }>("/status");
  const [mode, setMode] = useState<"login" | "register">("login");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (status.data && !status.data.has_users) setMode("register"); }, [status.data]);
  useEffect(() => { api("/me").then((me) => router.replace(me.onboarded ? "/" : "/onboarding")).catch(() => {}); }, [router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (mode === "register" && form.password.length < 8) return setError("Choose a password of at least 8 characters.");
    setBusy(true);
    try {
      const me = await api(mode === "login" ? "/auth/login" : "/auth/register", { body: form });
      router.replace(me.onboarded ? "/" : "/onboarding");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex justify-center"><Logo size={36} /></div>
        <div className="rounded-2xl border border-line bg-surface p-6 shadow-card">
          {status.isLoading ? <div className="flex justify-center py-10"><Spinner /></div> : status.error ? <ErrorState error={status.error} retry={() => status.mutate()} /> : (
            <form onSubmit={submit} className="space-y-4" noValidate>
              <div>
                <h1 className="text-lg font-semibold tracking-tight">{mode === "login" ? "Sign in" : "Create your account"}</h1>
                <p className="mt-1 text-[13px] text-muted">
                  {mode === "login" ? "Welcome back." : "Your account and data stay on this Jobbr install. No plans, no limits."}
                </p>
              </div>
              {mode === "register" && (
                <Field label="Full name"><Input autoComplete="name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="As it should appear on your résumé" /></Field>
              )}
              <Field label="Email"><Input type="email" autoComplete="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
              <Field label="Password" hint={mode === "register" ? "At least 8 characters." : undefined}>
                <Input type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
              </Field>
              {error && <p role="alert" className="rounded-lg bg-bad-soft px-3 py-2 text-[13px] text-bad">{error}</p>}
              <Button type="submit" variant="primary" loading={busy} className="w-full">{mode === "login" ? "Sign in" : "Create account"}</Button>
              <p className="text-center text-[13px] text-muted">
                {mode === "login" ? "New here? " : "Already have an account? "}
                <button type="button" className="font-medium text-accent-ink hover:underline" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>
                  {mode === "login" ? "Create an account" : "Sign in"}
                </button>
              </p>
            </form>
          )}
        </div>
        <p className="mt-6 text-center text-xs text-faint">Free and open source (MIT). Runs on your machine with open models.</p>
      </div>
    </main>
  );
}
