"use client";

import { Link2, Plus, RefreshCw, Search, Settings2, SlidersHorizontal, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import React, { useEffect, useState } from "react";
import { type Job, JobRow, waitTask } from "@/components/domain";
import { Async, Badge, Button, EmptyState, Field, Input, LinkButton, Modal, Notice, PageHeader, Select, Tabs, Textarea, Toggle, useAction } from "@/components/ui";
import { api, refresh, timeAgo, titleCase, useApi } from "@/lib/api";

type View = "all" | "recommended" | "saved" | "suspicious" | "expired" | "duplicate" | "dismissed";

const COPY: Record<string, { title: string; subtitle: string; emptyTitle: string; empty: string }> = {
  all: { title: "Job Discovery", subtitle: "Postings gathered from your sources, de-duplicated, with direct employer listings preferred.", emptyTitle: "No jobs yet",
    empty: "Run discovery to pull postings from your sources, or add a job by URL." },
  recommended: { title: "Recommended Jobs", subtitle: "Active roles at or above your minimum match score.", emptyTitle: "No recommendations yet",
    empty: "Recommendations appear once jobs are discovered and your profile has experience and skills. You can lower the minimum score in the agent rules." },
  saved: { title: "Saved Opportunities", subtitle: "Roles you bookmarked to come back to.", emptyTitle: "Nothing saved", empty: "Use the bookmark on any job to keep it here." },
};

export function JobsView({ fixed }: { fixed?: "recommended" | "saved" }) {
  const [view, setView] = useState<View>(fixed || "all");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("");
  const [source, setSource] = useState("");
  const [sort, setSort] = useState("score");
  const [page, setPage] = useState(1);
  const [addOpen, setAddOpen] = useState(false);
  const [srcOpen, setSrcOpen] = useState(false);
  const { busy, run } = useAction();

  useEffect(() => { const t = setTimeout(() => { setQuery(q); setPage(1); }, 250); return () => clearTimeout(t); }, [q]);
  const params = new URLSearchParams({ view, sort, page: String(page), page_size: "20" });
  if (query) params.set("q", query);
  if (mode) params.set("work_mode", mode);
  if (source) params.set("source", source);
  const jobs = useApi<{ items: Job[]; total: number; counts: Record<string, number>; sources: string[]; page_size: number }>(`/jobs?${params}`, { keepPreviousData: true });
  const copy = COPY[fixed || "all"];

  const discover = () => run("discover", async () => {
    const { task_id } = await api("/discovery/run", { method: "POST" });
    const res = await waitTask(task_id);
    await refresh("/jobs", "/dashboard", "/sources");
    return res;
  }, (r: any) => r ? `Discovery finished: ${r.new ?? 0} new, ${r.duplicates ?? 0} duplicates merged, ${r.suspicious ?? 0} flagged` : "Discovery finished");

  const c = jobs.data?.counts;
  const filtered = !!(query || mode || source);
  return (
    <>
      <PageHeader title={copy.title} subtitle={copy.subtitle}
        actions={<>
          <Button icon={<Settings2 className="h-4 w-4" />} onClick={() => setSrcOpen(true)}>Sources</Button>
          <Button icon={<Plus className="h-4 w-4" />} onClick={() => setAddOpen(true)}>Add a job</Button>
          <Button variant="primary" loading={busy === "discover"} icon={<RefreshCw className="h-4 w-4" />} onClick={discover}>Find jobs now</Button>
        </>} />

      {!fixed && (
        <Tabs className="mb-4" value={view} onChange={(v) => { setView(v); setPage(1); }} items={[
          { key: "all", label: "Active", count: c?.active }, { key: "suspicious", label: "Suspicious", count: c?.suspicious },
          { key: "duplicate", label: "Duplicates", count: c?.duplicate }, { key: "expired", label: "Expired", count: c?.expired }, { key: "dismissed", label: "Dismissed" },
        ]} />
      )}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-faint" aria-hidden />
          <Input aria-label="Search jobs" placeholder="Search title, company or location" className="pl-9" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Select aria-label="Work mode" className="w-36" value={mode} onChange={(e) => { setMode(e.target.value); setPage(1); }}>
          <option value="">Any work mode</option><option value="remote">Remote</option><option value="hybrid">Hybrid</option><option value="onsite">On-site</option>
        </Select>
        <Select aria-label="Source" className="w-40" value={source} onChange={(e) => { setSource(e.target.value); setPage(1); }}>
          <option value="">All sources</option>
          {(jobs.data?.sources || []).map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
        </Select>
        <Select aria-label="Sort" className="w-40" value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="score">Best match</option><option value="newest">Newest posted</option><option value="added">Recently found</option>
        </Select>
      </div>

      {view === "suspicious" && <div className="mb-4"><Notice tone="warn">These postings show scam warning signs (requests for payment, messaging-app contact, unrealistic pay). The agent never applies to them.</Notice></div>}

      <Async state={jobs} rows={5} isEmpty={(d) => d.items.length === 0}
        empty={filtered || (view !== "all" && !fixed) ? <EmptyState icon={<SlidersHorizontal className="h-5 w-5" />} title="Nothing matches">Try clearing the search or filters.</EmptyState> : (
          <EmptyState icon={<Search className="h-5 w-5" />} title={copy.emptyTitle}
            action={fixed === "saved" ? <LinkButton size="sm" variant="primary" href="/jobs">Browse jobs</LinkButton> : <><Button size="sm" variant="primary" loading={busy === "discover"} onClick={discover}>Find jobs now</Button><Button size="sm" onClick={() => setSrcOpen(true)}>Manage sources</Button></>}>
            {copy.empty}
          </EmptyState>
        )}>
        {(d) => (
          <>
            <div className="space-y-3">{d.items.map((j) => <JobRow key={j.id} job={j} />)}</div>
            {d.total > d.page_size && (
              <div className="mt-5 flex items-center justify-between text-[13px] text-muted">
                <span>{(page - 1) * d.page_size + 1}–{Math.min(page * d.page_size, d.total)} of {d.total}</span>
                <div className="flex gap-2">
                  <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
                  <Button size="sm" disabled={page * d.page_size >= d.total} onClick={() => setPage(page + 1)}>Next</Button>
                </div>
              </div>
            )}
          </>
        )}
      </Async>

      <AddJobModal open={addOpen} onClose={() => setAddOpen(false)} />
      <SourcesModal open={srcOpen} onClose={() => setSrcOpen(false)} />
    </>
  );
}

function AddJobModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [tab, setTab] = useState<"url" | "paste">("url");
  const [f, setF] = useState({ url: "", title: "", company: "", location: "", description: "" });
  const { busy, run } = useAction();
  const submit = () => run("add", async () => {
    const job = await api("/jobs/import", { body: tab === "url" ? { url: f.url } : f });
    await refresh("/jobs", "/dashboard");
    onClose();
    router.push(`/jobs/${job.id}`);
  }, "Job added and scored");
  const valid = tab === "url" ? /^https?:\/\/\S+\.\S+/.test(f.url) : f.title.trim() && f.description.trim().length > 40;
  return (
    <Modal open={open} onClose={onClose} title="Add a job"
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!valid} loading={busy === "add"} onClick={submit}>Add job</Button></>}>
      <Tabs className="mb-4" value={tab} onChange={setTab} items={[{ key: "url", label: "From a link" }, { key: "paste", label: "Paste the description" }]} />
      {tab === "url" ? (
        <div className="space-y-3">
          <Field label="Job posting URL" hint="Works with any public posting that publishes standard job metadata, including LinkedIn, Indeed, Workday, iCIMS and Taleo pages you open yourself.">
            <Input type="url" placeholder="https://…" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
          </Field>
          <p className="text-xs text-muted">Jobbr reads the single page you point it at. It does not log in, crawl or bypass any access control. If a site blocks the request, paste the description instead.</p>
        </div>
      ) : (
        <div className="space-y-3">
          <Field label="Job title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Company"><Input value={f.company} onChange={(e) => setF({ ...f, company: e.target.value })} /></Field>
            <Field label="Location"><Input value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} /></Field>
          </div>
          <Field label="Link (optional)"><Input type="url" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></Field>
          <Field label="Description"><Textarea rows={8} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="Paste the full posting text" /></Field>
        </div>
      )}
    </Modal>
  );
}

function SourcesModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const src = useApi<any>(open ? "/sources" : null);
  const { busy, run } = useAction();
  const [kind, setKind] = useState("greenhouse");
  const [cfg, setCfg] = useState<Record<string, string>>({});
  const [detectUrl, setDetectUrl] = useState("");
  const [detectMsg, setDetectMsg] = useState("");
  const spec = src.data?.catalog.find((c: any) => c.kind === kind);

  const add = () => run("add", async () => { await api("/sources", { body: { kind, config: cfg } }); setCfg({}); await src.mutate(); }, "Source added. Run discovery to fetch its jobs.");
  const detect = () => run("detect", async () => {
    const r = await api("/sources/detect", { body: { url: detectUrl } });
    if (r.detected && r.supported) { setKind(r.detected.kind); setCfg(r.detected.config); setDetectMsg(`Recognised a ${titleCase(r.detected.kind)} board. Review and add it below.`); }
    else setDetectMsg(r.message || "No supported board recognised.");
  });
  const LABEL: Record<string, string> = { token: "Board identifier", host: "Workday host", tenant: "Tenant", site: "Site", key: "API key", app_id: "App ID", app_key: "App key", email: "Contact email", country: "Country code", company: "Company name" };

  return (
    <Modal open={open} onClose={onClose} title="Job sources" wide footer={<Button onClick={onClose}>Done</Button>}>
      <Async state={src}>
        {(d) => (
          <div className="space-y-6">
            <div>
              <h3 className="mb-2 text-sm font-semibold">Your sources</h3>
              {d.configured.length === 0 ? <p className="text-[13px] text-muted">No sources yet. Add an employer board or a public feed below.</p> : (
                <ul className="divide-y divide-line rounded-xl border border-line">
                  {d.configured.map((s: any) => (
                    <li key={s.id} className="flex items-center gap-3 px-3 py-2.5">
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">{s.label} <Badge>{titleCase(s.kind)}</Badge></p>
                        <p className="truncate text-xs text-muted">{s.last_sync_at ? `Last checked ${timeAgo(s.last_sync_at)} · ${s.last_status === "ok" ? `${s.last_count} postings` : s.last_status}` : "Not checked yet"}</p>
                      </div>
                      <Toggle label={`Enable ${s.label}`} checked={s.enabled} onChange={(v) => run("t" + s.id, async () => { await api(`/sources/${s.id}`, { method: "PATCH", body: { enabled: v } }); await src.mutate(); })} />
                      <button aria-label={`Remove ${s.label}`} className="rounded-md p-1.5 text-muted hover:bg-bad-soft hover:text-bad"
                        onClick={() => run("d" + s.id, async () => { await api(`/sources/${s.id}`, { method: "DELETE" }); await src.mutate(); }, "Source removed")}><Trash2 className="h-4 w-4" /></button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div>
              <h3 className="mb-2 text-sm font-semibold">Add a source</h3>
              <div className="mb-3 flex gap-2">
                <Input aria-label="Careers page URL" placeholder="Paste a company careers URL to detect its job board" value={detectUrl} onChange={(e) => setDetectUrl(e.target.value)} />
                <Button loading={busy === "detect"} disabled={!detectUrl.trim()} icon={<Link2 className="h-4 w-4" />} onClick={detect}>Detect</Button>
              </div>
              {detectMsg && <p className="mb-3 text-[13px] text-muted">{detectMsg}</p>}
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Type">
                  <Select value={kind} onChange={(e) => { setKind(e.target.value); setCfg({}); }}>
                    <optgroup label="Employer boards (direct)">{d.catalog.filter((c: any) => c.type === "employer").map((c: any) => <option key={c.kind} value={c.kind}>{c.label}</option>)}</optgroup>
                    <optgroup label="Public feeds and government">{d.catalog.filter((c: any) => c.type !== "employer").map((c: any) => <option key={c.kind} value={c.kind}>{c.label}{c.needs_key ? " (free key)" : ""}</option>)}</optgroup>
                  </Select>
                </Field>
                {(spec?.needs || []).map((n: string) => (
                  <Field key={n} label={LABEL[n] || titleCase(n)} hint={n === "token" ? "The short name in the careers URL, e.g. “acme” in boards.greenhouse.io/acme" : undefined}>
                    <Input value={cfg[n] || ""} onChange={(e) => setCfg({ ...cfg, [n]: e.target.value })} />
                  </Field>
                ))}
              </div>
              <Button className="mt-3" variant="primary" loading={busy === "add"} disabled={(spec?.needs || []).some((n: string) => !cfg[n]?.trim())} onClick={add}>Add source</Button>
            </div>

            <div>
              <h3 className="mb-2 text-sm font-semibold">Sites Jobbr does not scrape</h3>
              <p className="mb-2 text-[13px] text-muted">These sites have no public job API and their terms prohibit automated collection. Jobbr respects that and supports them in permitted ways:</p>
              <ul className="space-y-1.5 text-[13px]">
                {d.restricted.map((r: any) => <li key={r.site}><span className="font-medium capitalize">{r.site}:</span> <span className="text-muted">{r.how}</span></li>)}
              </ul>
            </div>
          </div>
        )}
      </Async>
    </Modal>
  );
}
