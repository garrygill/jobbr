"use client";

import manifest from "./demo-manifest.json";
import useSWR, { mutate as globalMutate, type SWRConfiguration } from "swr";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** Static demo build (GitHub Pages): no backend, GET requests are served from captured JSON, writes are refused. */
export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";
export const BASE = process.env.NEXT_PUBLIC_BASE_PATH || "";
const DEMO_FILES = manifest as Record<string, string>;
function demoFile(path: string): string | null {
  const f = DEMO_FILES[path] ?? DEMO_FILES[path.split("?")[0]];
  return f ? `${BASE}/demo/${f}` : null;
}
async function demoApi<T>(path: string, method: string): Promise<T> {
  if (method !== "GET") throw new ApiError(403, "This is the read-only demo. Install Jobbr (free) to do this with your own data.");
  const f = demoFile(path);
  if (!f) throw new ApiError(404, "This view is not part of the demo data.");
  const res = await fetch(f);
  if (!res.ok) throw new ApiError(res.status, "Demo data could not be loaded.");
  return (await res.json()) as T;
}

type Opts = { method?: string; body?: unknown; form?: FormData };

function detailOf(data: any, status: number): string {
  const d = data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d.length) {
    return d.map((e: any) => `${(e.loc || []).filter((x: any) => x !== "body").join(".") || "input"}: ${e.msg}`).join("; ");
  }
  if (status === 502 || status === 503 || status === 504) return "The Jobbr API is not reachable. Check that the backend is running.";
  return `Request failed (${status})`;
}

export async function api<T = any>(path: string, opts: Opts = {}): Promise<T> {
  const init: RequestInit = { method: opts.method || (opts.body || opts.form ? "POST" : "GET"), credentials: "same-origin" };
  if (opts.form) init.body = opts.form;
  else if (opts.body !== undefined) {
    init.body = JSON.stringify(opts.body);
    init.headers = { "Content-Type": "application/json" };
  }
  if (DEMO) return demoApi<T>(path, init.method || "GET");
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, "Network error. Check that Jobbr is running and try again.");
  }
  const type = res.headers.get("content-type") || "";
  const data = type.includes("json") ? await res.json().catch(() => null) : null;
  if (!res.ok) throw new ApiError(res.status, detailOf(data, res.status));
  return data as T;
}

export function useApi<T = any>(path: string | null, config?: SWRConfiguration) {
  return useSWR<T, ApiError>(path, (p: string) => api<T>(p), { revalidateOnFocus: false, shouldRetryOnError: false, ...config });
}

/** Revalidate every cached request whose path starts with one of the prefixes. */
export function refresh(...prefixes: string[]) {
  return globalMutate((key) => typeof key === "string" && prefixes.some((p) => key.startsWith(p)));
}

export const fileUrl = (path: string) => (DEMO ? demoFile(path) || "#" : `/api${path}`);

// ---- formatting helpers -------------------------------------------------

export function timeAgo(iso?: string | null): string {
  if (!iso) return "";
  const then = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z").getTime();
  const s = Math.round((Date.now() - then) / 1000);
  if (s < 0) return fmtDate(iso);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)}d ago`;
  return fmtDate(iso);
}

export function fmtDate(iso?: string | null, withTime = false): string {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") || iso.length <= 10 ? iso : iso + "Z");
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, withTime ? { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" } : { month: "short", day: "numeric", year: "numeric" });
}

export function money(n?: number | null, currency = "USD"): string {
  if (n == null) return "—";
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(n);
  } catch {
    return `${Math.round(n).toLocaleString()} ${currency}`;
  }
}

export function salaryText(s?: { min?: number | null; max?: number | null; currency?: string; period?: string } | null): string {
  if (!s || !s.max) return "Salary not listed";
  const per = s.period && s.period !== "year" ? ` / ${s.period}` : "";
  return s.min && s.min !== s.max ? `${money(s.min, s.currency)} – ${money(s.max, s.currency)}${per}` : `${money(s.max, s.currency)}${per}`;
}

export const pct = (x?: number | null) => (x == null ? "—" : `${Math.round(x * 100)}%`);
export const titleCase = (s: string) => s.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");
