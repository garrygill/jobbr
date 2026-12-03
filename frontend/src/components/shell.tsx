"use client";

import {
  Activity, BarChart3, Bell, Bookmark, Bot, Briefcase, Compass, Cpu, FileText, Gauge, LayoutDashboard, LogOut, Mail, Menu, MessagesSquare, Monitor,
  Moon, Pause, PenLine, Play, Plug, Search, Settings, Sparkles, Sun, TrendingUp, User, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import React, { createContext, useContext, useEffect, useState } from "react";
import { BASE, DEMO, api, cx, refresh, useApi } from "@/lib/api";
import { Logo } from "./logo";
import { useTheme } from "./providers";
import { Spinner, useAction } from "./ui";

export type Me = { id: string; email: string; name: string; onboarded: boolean; settings: Record<string, any> };
const MeCtx = createContext<Me | null>(null);
export const useMe = () => useContext(MeCtx)!;

type NavItem = { href: string; label: string; icon: React.ElementType; exact?: boolean };
const NAV: { title?: string; items: NavItem[] }[] = [
  { items: [{ href: "/", label: "Dashboard", icon: LayoutDashboard, exact: true }] },
  { title: "Jobs", items: [
    { href: "/jobs", label: "Job Discovery", icon: Search, exact: true },
    { href: "/jobs/recommended", label: "Recommended", icon: Sparkles },
    { href: "/jobs/saved", label: "Saved", icon: Bookmark },
    { href: "/applications", label: "Applications", icon: Briefcase },
  ] },
  { title: "Documents", items: [
    { href: "/resume", label: "Resume Studio", icon: FileText },
    { href: "/ats", label: "ATS Analyzer", icon: Gauge },
    { href: "/cover-letters", label: "Cover Letters", icon: PenLine },
  ] },
  { title: "Agent", items: [
    { href: "/agent", label: "AI Agent", icon: Bot, exact: true },
    { href: "/agent/activity", label: "Activity & Logs", icon: Activity },
    { href: "/inbox", label: "Inbox", icon: Mail },
  ] },
  { title: "Grow", items: [
    { href: "/interviews", label: "Interview Prep", icon: MessagesSquare },
    { href: "/career", label: "Career Intel", icon: Compass },
    { href: "/analytics", label: "Analytics", icon: BarChart3 },
  ] },
  { title: "Account", items: [
    { href: "/profile", label: "Profile", icon: User },
    { href: "/integrations", label: "Integrations", icon: Plug },
    { href: "/models", label: "AI Models", icon: Cpu },
    { href: "/settings", label: "Settings", icon: Settings },
  ] },
];

function isActive(path: string, item: NavItem) {
  if (item.exact) return path === item.href || (item.href === "/jobs" && /^\/jobs\/(?!recommended|saved)/.test(path));
  return path === item.href || path.startsWith(item.href + "/");
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const path = usePathname();
  const me = useMe();
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 shrink-0 items-center px-5"><Link href="/" onClick={onNavigate}><Logo /></Link></div>
      <nav className="scroll-thin flex-1 space-y-4 overflow-y-auto px-3 pb-4 pt-1" aria-label="Main">
        {NAV.map((group, i) => (
          <div key={i}>
            {group.title && <p className="mb-1 px-2.5 text-2xs font-semibold uppercase tracking-wider text-faint">{group.title}</p>}
            <ul className="space-y-0.5">
              {group.items.map((it) => {
                const active = isActive(path, it);
                return (
                  <li key={it.href}>
                    <Link href={it.href} onClick={onNavigate} aria-current={active ? "page" : undefined}
                      className={cx("flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm font-medium transition-colors",
                        active ? "bg-bg text-ink shadow-inset" : "text-muted hover:bg-line/50 hover:text-ink")}>
                      <it.icon className="h-[17px] w-[17px] shrink-0" aria-hidden />
                      {it.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      <div className="shrink-0 border-t border-line p-3">
        <Link href="/profile" onClick={onNavigate} className="flex items-center gap-2.5 rounded-lg p-2 hover:bg-line/50">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent-ink">
            {(me.name || me.email).split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase()}
          </span>
          <span className="min-w-0">
            <span className="block truncate text-[13px] font-medium">{me.name || "Your profile"}</span>
            <span className="block truncate text-xs text-muted">{me.email}</span>
          </span>
        </Link>
      </div>
    </div>
  );
}

function AgentPill() {
  const { data } = useApi<any>("/agent", { refreshInterval: 15000 });
  const { busy, run } = useAction();
  if (!data) return <div className="skeleton h-8 w-36 rounded-full" />;
  const state: "active" | "paused" | "stopped" = data.state;
  const dot = { active: "bg-ok", paused: "bg-warn", stopped: "bg-bad" }[state];
  const toggle = () => run("t", async () => { await api(state === "active" ? "/agent/pause" : "/agent/resume", { method: "POST" }); await refresh("/agent", "/dashboard"); },
    state === "active" ? "Agent paused" : "Agent resumed");
  return (
    <div className="flex h-8 items-center rounded-full border border-line bg-surface pl-3 pr-1 text-[13px] shadow-card">
      <Link href="/agent" className="flex items-center gap-2 font-medium">
        <span className="relative flex h-2 w-2">
          {state === "active" && <span className={cx("absolute inline-flex h-full w-full animate-ping rounded-full opacity-60", dot)} />}
          <span className={cx("relative inline-flex h-2 w-2 rounded-full", dot)} />
        </span>
        <span><span className="hidden text-muted sm:inline">Agent: </span>{state === "active" ? "Active" : state === "paused" ? "Paused" : "Stopped"}</span>
        <span className="hidden rounded bg-line/60 px-1.5 text-2xs capitalize text-muted md:inline">{data.mode}</span>
      </Link>
      {state !== "stopped" && (
        <button onClick={toggle} disabled={!!busy} aria-label={state === "active" ? "Pause agent" : "Resume agent"} title={state === "active" ? "Pause agent" : "Resume agent"}
          className="ml-2 flex h-6 w-6 items-center justify-center rounded-full text-muted hover:bg-line/60 hover:text-ink">
          {busy ? <Spinner className="h-3.5 w-3.5" /> : state === "active" ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
        </button>
      )}
    </div>
  );
}

function ThemeButton() {
  const { theme, setTheme } = useTheme();
  const next = theme === "system" ? "light" : theme === "light" ? "dark" : "system";
  const Icon = theme === "system" ? Monitor : theme === "light" ? Sun : Moon;
  return (
    <button onClick={() => setTheme(next)} title={`Theme: ${theme}. Switch to ${next}.`} aria-label={`Theme: ${theme}. Switch to ${next}.`}
      className="flex h-8 w-8 items-center justify-center rounded-lg text-muted hover:bg-line/60 hover:text-ink">
      <Icon className="h-4 w-4" />
    </button>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const me = useApi<Me>("/me");
  const pending = useApi<any[]>(me.data ? "/agent/interventions" : null, { refreshInterval: 20000 });
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (me.error?.status === 401) router.replace("/login");
    else if (me.data && !me.data.onboarded) router.replace("/onboarding");
  }, [me.error, me.data, router]);
  useEffect(() => setOpen(false), [path]);

  if (me.error && me.error.status !== 401) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 px-6 text-center">
        <Logo />
        <p className="max-w-sm text-sm text-muted">{me.error.message}</p>
        <button className="text-sm font-medium text-accent-ink underline" onClick={() => me.mutate()}>Try again</button>
      </div>
    );
  }
  if (!me.data || !me.data.onboarded) return <div className="flex min-h-screen items-center justify-center"><Spinner className="h-6 w-6" /></div>;

  const count = pending.data?.length || 0;
  const logout = async () => { await api("/auth/logout", { method: "POST" }).catch(() => {}); window.location.href = `${BASE}/login`; };

  return (
    <MeCtx.Provider value={me.data}>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-surface focus:px-3 focus:py-2">Skip to content</a>
      <div className="flex min-h-screen">
        <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 border-r border-line bg-surface lg:block"><Sidebar /></aside>
        {open && (
          <div className="fixed inset-0 z-40 lg:hidden">
            <div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
            <aside className="absolute inset-y-0 left-0 w-64 border-r border-line bg-surface shadow-pop">
              <button onClick={() => setOpen(false)} aria-label="Close menu" className="absolute right-3 top-3.5 rounded-md p-1 text-muted hover:bg-line/60"><X className="h-4 w-4" /></button>
              <Sidebar onNavigate={() => setOpen(false)} />
            </aside>
          </div>
        )}
        <div className="flex min-w-0 flex-1 flex-col lg:pl-60">
          <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-line bg-bg/85 px-4 backdrop-blur sm:px-6">
            <button onClick={() => setOpen(true)} aria-label="Open menu" className="-ml-1 flex h-8 w-8 items-center justify-center rounded-lg text-muted hover:bg-line/60 lg:hidden"><Menu className="h-5 w-5" /></button>
            <div className="lg:hidden"><Logo size={24} word={false} /></div>
            <div className="flex-1" />
            <AgentPill />
            <Link href="/agent" aria-label={count ? `${count} item(s) need your attention` : "Nothing needs your attention"} title={count ? `${count} item(s) need your attention` : "Nothing needs your attention"}
              className="relative flex h-8 w-8 items-center justify-center rounded-lg text-muted hover:bg-line/60 hover:text-ink">
              <Bell className="h-4 w-4" />
              {count > 0 && <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-accent px-1 text-[10px] font-semibold text-accent-fg">{count}</span>}
            </Link>
            <ThemeButton />
            <button onClick={logout} aria-label="Sign out" title="Sign out" className="flex h-8 w-8 items-center justify-center rounded-lg text-muted hover:bg-line/60 hover:text-ink"><LogOut className="h-4 w-4" /></button>
          </header>
          <main id="main" className="mx-auto w-full max-w-[1240px] flex-1 px-4 py-6 sm:px-6 lg:py-8">
            {DEMO && (
              <div className="mb-5 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl bg-bg px-4 py-2.5 text-[13px] shadow-inset">
                <span className="font-semibold">Read-only demo</span>
                <span className="text-muted">Sample data for a fictional candidate, captured from a real Jobbr run. Buttons that change data are disabled here.</span>
                <a className="ml-auto font-medium underline underline-offset-2" href="https://github.com/garrygill/jobbr#quick-start">Install Jobbr</a>
              </div>
            )}{children}</main>
        </div>
      </div>
    </MeCtx.Provider>
  );
}

export { TrendingUp };
