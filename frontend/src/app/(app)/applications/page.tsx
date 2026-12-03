"use client";

import { Briefcase, Clock, GripVertical } from "lucide-react";
import Link from "next/link";
import React, { useMemo, useState } from "react";
import { STAGE_LABEL, StageBadge } from "@/components/domain";
import { Async, Badge, Confirm, EmptyState, LinkButton, PageHeader, ScoreRing, Select, Tabs, useAction } from "@/components/ui";
import { api, cx, fmtDate, refresh, timeAgo, useApi } from "@/lib/api";

type App = { id: string; stage: string; mode: string; applied_at: string | null; updated_at: string; created_at: string; follow_up_at: string | null; pending: number; job: any };

export default function ApplicationsPage() {
  const apps = useApi<{ items: App[]; stages: { key: string; label: string }[]; transitions: Record<string, string[]> }>("/applications", { refreshInterval: 15000 });
  const [view, setView] = useState<"board" | "table" | "timeline">("board");
  const [move, setMove] = useState<{ app: App; to: string } | null>(null);
  const [drag, setDrag] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const { busy, run } = useAction();

  const doMove = (app: App, to: string, override = false) => run("move", async () => {
    await api(`/applications/${app.id}`, { method: "PATCH", body: { stage: to, override } });
    await refresh("/applications", "/dashboard");
    setMove(null);
  }, `Moved to ${STAGE_LABEL[to]}`);

  const request = (app: App, to: string) => {
    if (to === app.stage) return;
    if (apps.data?.transitions[app.stage]?.includes(to)) doMove(app, to);
    else setMove({ app, to });
  };

  return (
    <>
      <PageHeader title="Applications" subtitle="Every application from discovery to outcome. Drag a card or use its menu to change stage."
        actions={<Tabs value={view} onChange={setView} items={[{ key: "board", label: "Board" }, { key: "table", label: "Table" }, { key: "timeline", label: "Timeline" }]} />} />
      <Async state={apps} rows={6} isEmpty={(d) => d.items.length === 0}
        empty={<EmptyState icon={<Briefcase className="h-5 w-5" />} title="No applications yet" action={<LinkButton size="sm" variant="primary" href="/jobs/recommended">Browse recommended jobs</LinkButton>}>
          Open a job and choose “Prepare application” or “Track only”. Everything the agent prepares shows up here too.</EmptyState>}>
        {(d) => view === "board" ? (
          <div className="scroll-thin -mx-4 overflow-x-auto px-4 pb-3 sm:-mx-6 sm:px-6">
            <div className="flex min-w-max gap-3">
              {d.stages.map((s) => {
                const col = d.items.filter((a) => a.stage === s.key);
                return (
                  <section key={s.key} aria-label={s.label}
                    onDragOver={(e) => { e.preventDefault(); setOver(s.key); }} onDragLeave={() => setOver((o) => (o === s.key ? null : o))}
                    onDrop={(e) => { e.preventDefault(); setOver(null); const a = d.items.find((x) => x.id === drag); if (a) request(a, s.key); setDrag(null); }}
                    className={cx("flex w-[248px] shrink-0 flex-col rounded-xl border bg-raised/60 transition-colors", over === s.key && drag ? "border-accent bg-accent-soft/50" : "border-line")}>
                    <header className="flex items-center justify-between px-3 py-2.5">
                      <h2 className="text-[13px] font-semibold">{s.label}</h2>
                      <span className="tabular rounded bg-line/70 px-1.5 text-2xs text-muted">{col.length}</span>
                    </header>
                    <div className="min-h-[72px] space-y-2 px-2 pb-2">
                      {col.map((a) => (
                        <article key={a.id} draggable onDragStart={() => setDrag(a.id)} onDragEnd={() => { setDrag(null); setOver(null); }}
                          className={cx("rounded-lg border border-line bg-surface p-2.5 shadow-card", drag === a.id && "opacity-50")}>
                          <div className="flex items-start gap-1.5">
                            <GripVertical className="mt-0.5 h-3.5 w-3.5 shrink-0 cursor-grab text-faint" aria-hidden />
                            <Link href={`/applications/${a.id}`} className="min-w-0 flex-1">
                              <p className="truncate text-[13px] font-medium hover:text-accent-ink">{a.job?.title}</p>
                              <p className="truncate text-xs text-muted">{a.job?.company}</p>
                            </Link>
                            {a.job?.match_score != null && <span className="tabular text-xs font-semibold text-muted">{Math.round(a.job.match_score)}</span>}
                          </div>
                          <div className="mt-2 flex items-center gap-1.5">
                            {a.pending > 0 && <Badge tone="warn">Needs you</Badge>}
                            <span className="text-2xs text-faint">{timeAgo(a.updated_at)}</span>
                            <select aria-label={`Move ${a.job?.title} to another stage`} value={a.stage} onChange={(e) => request(a, e.target.value)}
                              className="ml-auto h-6 max-w-[96px] rounded border border-line bg-surface px-1 text-2xs text-muted">
                              {d.stages.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
                            </select>
                          </div>
                        </article>
                      ))}
                    </div>
                  </section>
                );
              })}
            </div>
          </div>
        ) : view === "table" ? <Table items={d.items} /> : <Timeline items={d.items} />}
      </Async>
      <Confirm open={!!move} onClose={() => setMove(null)} busy={busy === "move"} title="Record a manual correction?" confirmLabel="Move anyway"
        onConfirm={() => move && doMove(move.app, move.to, true)}>
        {move && <>“{STAGE_LABEL[move.app.stage]}” does not normally lead straight to “{STAGE_LABEL[move.to]}”. You can still move it; the change is recorded in the timeline as a manual correction.</>}
      </Confirm>
    </>
  );
}

function Table({ items }: { items: App[] }) {
  const [sort, setSort] = useState("updated");
  const rows = useMemo(() => [...items].sort((a, b) => sort === "score" ? (b.job?.match_score || 0) - (a.job?.match_score || 0) : sort === "company" ? (a.job?.company || "").localeCompare(b.job?.company || "") : b.updated_at.localeCompare(a.updated_at)), [items, sort]);
  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-card">
      <div className="flex items-center justify-end border-b border-line px-4 py-2">
        <Select aria-label="Sort" className="w-44" value={sort} onChange={(e) => setSort(e.target.value)}><option value="updated">Recently updated</option><option value="score">Match score</option><option value="company">Company</option></Select>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] text-sm">
          <thead><tr className="border-b border-line text-left text-xs text-muted">
            <th className="px-4 py-2.5 font-medium">Role</th><th className="px-4 py-2.5 font-medium">Stage</th><th className="px-4 py-2.5 font-medium">Match</th>
            <th className="px-4 py-2.5 font-medium">Applied</th><th className="px-4 py-2.5 font-medium">Follow-up</th><th className="px-4 py-2.5 font-medium">Updated</th>
          </tr></thead>
          <tbody className="divide-y divide-line">
            {rows.map((a) => (
              <tr key={a.id} className="hover:bg-raised">
                <td className="px-4 py-3"><Link href={`/applications/${a.id}`} className="font-medium hover:text-accent-ink">{a.job?.title}</Link><p className="text-xs text-muted">{a.job?.company} · {a.job?.location}</p></td>
                <td className="px-4 py-3"><StageBadge stage={a.stage} />{a.pending > 0 && <Badge tone="warn" className="ml-1.5">Needs you</Badge>}</td>
                <td className="px-4 py-3"><ScoreRing score={a.job?.match_score} size={32} /></td>
                <td className="px-4 py-3 text-muted">{fmtDate(a.applied_at)}</td>
                <td className="px-4 py-3 text-muted">{a.follow_up_at ? fmtDate(a.follow_up_at) : "—"}</td>
                <td className="px-4 py-3 text-muted">{timeAgo(a.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Timeline({ items }: { items: App[] }) {
  const groups = useMemo(() => {
    const m = new Map<string, App[]>();
    [...items].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).forEach((a) => {
      const k = new Date(a.updated_at.endsWith("Z") ? a.updated_at : a.updated_at + "Z").toLocaleDateString(undefined, { month: "long", year: "numeric" });
      m.set(k, [...(m.get(k) || []), a]);
    });
    return [...m.entries()];
  }, [items]);
  return (
    <div className="space-y-6">
      {groups.map(([month, list]) => (
        <section key={month}>
          <h2 className="mb-3 text-[13px] font-semibold text-muted">{month}</h2>
          <ol className="relative space-y-3 border-l border-line pl-5">
            {list.map((a) => (
              <li key={a.id} className="relative">
                <span className="absolute -left-[25px] top-4 h-2.5 w-2.5 rounded-full border-2 border-surface bg-accent" />
                <Link href={`/applications/${a.id}`} className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface px-4 py-3 shadow-card hover:border-accent/40">
                  <div className="min-w-0 flex-1"><p className="truncate font-medium">{a.job?.title}</p><p className="truncate text-[13px] text-muted">{a.job?.company}</p></div>
                  <StageBadge stage={a.stage} />
                  <span className="inline-flex items-center gap-1 text-xs text-muted"><Clock className="h-3.5 w-3.5" />{fmtDate(a.updated_at, true)}</span>
                </Link>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}
