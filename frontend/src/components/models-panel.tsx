"use client";

import { Check, Cpu, Download, ExternalLink, Trash2 } from "lucide-react";
import React from "react";
import { Badge, Bar, Button, Card, CardTitle, Notice, Select, useAction } from "@/components/ui";
import { api, titleCase } from "@/lib/api";

const ROLE_LABEL: Record<string, string> = { reason: "Reasoning and writing", embed: "Embeddings (semantic matching)", vision: "Vision (reading screenshots)" };

/** Model status, hardware recommendation, catalogue and selection. Shared by the Models page and onboarding. */
export function ModelsPanel({ data, mutate, compact }: { data: any; mutate: () => void; compact?: boolean }) {
  const { busy, run } = useAction();
  const running = data.ollama.running;
  const active = data.pulls.filter((p: any) => p.status === "queued" || p.status === "running");
  const failed = data.pulls.find((p: any) => p.status === "failed");
  const pulling = new Set(active.map((p: any) => p.model));
  const pull = (name: string) => run("pull" + name, async () => { await api("/models/pull", { body: { name } }); mutate(); }, `Downloading ${name}`);
  const select = (role: string, name: string) => run("sel" + role, async () => { await api("/models/select", { method: "PUT", body: { [role]: name } }); mutate(); }, "Model selection saved");
  const installed = (role: string) => data.catalog.filter((m: any) => m.role === role && m.installed).map((m: any) => m.name);
  const rec = data.recommended;
  const catalog = compact ? data.catalog.filter((m: any) => [rec.reason, rec.embed, rec.vision].includes(m.name)) : data.catalog;

  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <p className="text-xs font-medium text-muted">Engine in use</p>
          <p className="mt-1 text-lg font-semibold">{data.active_engine}</p>
          <p className="mt-1 text-[13px] text-muted">{running ? `Ollama is running at ${data.ollama.url} with ${data.ollama.models.length} model(s).` : "Ollama is not running."}</p>
        </Card>
        <Card>
          <p className="text-xs font-medium text-muted">This machine</p>
          <p className="mt-1 flex items-center gap-2 text-lg font-semibold"><Cpu className="h-4 w-4 text-muted" />{data.hardware.ram_gb ? `${data.hardware.ram_gb} GB RAM` : "RAM unknown"} · {data.hardware.cpus} CPUs</p>
          <p className="mt-1 text-[13px] text-muted">{data.hardware.gpu ? `GPU: ${data.hardware.gpu}` : "No GPU detected. CPU inference works, just slower."}</p>
        </Card>
        <Card>
          <p className="text-xs font-medium text-muted">Recommended for this hardware</p>
          <p className="mt-1 text-lg font-semibold">{titleCase(rec.tier)} tier</p>
          <p className="mt-1 break-words text-[13px] text-muted">{rec.reason} · {rec.embed}{rec.vision ? ` · ${rec.vision}` : ""}</p>
        </Card>
      </div>

      {!running && (
        <Notice tone="warn" title="No local model is running, so Jobbr is using its built-in rule engine">
          {data.fallback_note} To add a model, install Ollama from ollama.com (free, open source) and start it, or run the <code>ollama</code> service in the Docker Compose stack. Then reload this page.
          {data.ollama.error && <span className="mt-1 block text-xs">Last check: {data.ollama.error}</span>}
        </Notice>
      )}
      {active.map((p: any) => (
        <Card key={p.id}><p className="mb-2 text-sm font-medium">Downloading {p.model}… {Math.round((p.progress || 0) * 100)}%</p><Bar value={(p.progress || 0) * 100} tone="accent" /></Card>
      ))}
      {failed && active.length === 0 && <Notice tone="bad" title={`Download of ${failed.model} failed`}>{failed.error || "Check that Ollama is running and has disk space, then try again."}</Notice>}

      {running && !compact && (
        <Card>
          <CardTitle hint="Switch at any time. Changing the embedding model re-scores all jobs.">Models in use</CardTitle>
          <div className="grid gap-4 sm:grid-cols-3">
            {["reason", "embed", "vision"].map((role) => (
              <label key={role} className="block text-[13px] font-medium">{ROLE_LABEL[role]}
                <Select className="mt-1.5" value={data.selected[role] || ""} disabled={busy === "sel" + role} onChange={(e) => select(role, e.target.value)}>
                  <option value="">{role === "embed" ? "Built-in (no download)" : role === "vision" ? "None" : "Built-in rules"}</option>
                  {Array.from(new Set([...installed(role), data.selected[role]].filter(Boolean))).map((n: any) => <option key={n} value={n}>{n}{installed(role).includes(n) ? "" : " (not installed)"}</option>)}
                </Select>
              </label>
            ))}
          </div>
        </Card>
      )}

      <Card pad={false}>
        <div className="p-5 pb-3"><CardTitle hint="All open-weight models, downloaded once and run locally. No API keys, no usage fees.">{compact ? "Recommended models" : "Model catalogue"}</CardTitle></div>
        <ul className="divide-y divide-line border-t border-line">
          {catalog.map((m: any) => {
            const isRec = [rec.reason, rec.embed, rec.vision].includes(m.name);
            const inUse = data.selected[m.role] === m.name;
            return (
              <li key={m.name} className="flex flex-wrap items-center gap-3 px-5 py-3">
                <div className="min-w-0 flex-1 basis-64">
                  <p className="flex flex-wrap items-center gap-1.5 text-sm font-medium">{m.name}
                    {isRec && <Badge tone="accent">Recommended</Badge>}{m.installed && <Badge tone="ok">Installed</Badge>}{inUse && <Badge tone="info">In use</Badge>}
                    {!m.fits && <Badge tone="warn" title={`Needs about ${m.min_ram_gb} GB RAM`}>May not fit in memory</Badge>}
                  </p>
                  <p className="mt-0.5 text-[13px] text-muted">{ROLE_LABEL[m.role] || m.role} · {m.family} · {m.license} · {m.size_gb} GB download · {m.min_ram_gb} GB RAM</p>
                  {m.note && <p className="mt-0.5 text-xs text-faint">{m.note}</p>}
                </div>
                {m.url && <a href={m.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-muted hover:text-ink">Licence <ExternalLink className="h-3 w-3" /></a>}
                {m.installed ? (<>
                  {!inUse && <Button size="sm" variant="soft" icon={<Check className="h-3.5 w-3.5" />} loading={busy === "sel" + m.role} onClick={() => select(m.role, m.name)}>Use</Button>}
                  {!compact && <Button size="sm" variant="ghost" aria-label={`Delete ${m.name}`} icon={<Trash2 className="h-3.5 w-3.5" />} loading={busy === "del" + m.name}
                    onClick={() => run("del" + m.name, async () => { await api(`/models/${m.name}`, { method: "DELETE" }); mutate(); }, `${m.name} deleted`)}>Delete</Button>}
                </>) : (
                  <Button size="sm" icon={<Download className="h-3.5 w-3.5" />} disabled={!running || pulling.has(m.name)} loading={busy === "pull" + m.name} title={running ? undefined : "Start Ollama first"} onClick={() => pull(m.name)}>
                    {pulling.has(m.name) ? "Downloading" : "Download"}
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      </Card>
    </div>
  );
}
