"use client";

import { RefreshCw } from "lucide-react";
import { ModelsPanel } from "@/components/models-panel";
import { Async, Button, PageHeader } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function ModelsPage() {
  const models = useApi<any>("/models", { refreshInterval: (d: any) => (d?.pulls?.some((p: any) => p.status === "queued" || p.status === "running") ? 2000 : 0) });
  return (
    <>
      <PageHeader title="AI Models" subtitle="Jobbr runs open models on your own hardware through Ollama. Nothing is sent to a paid AI service."
        actions={<Button icon={<RefreshCw className="h-4 w-4" />} onClick={() => models.mutate()}>Check again</Button>} />
      <Async state={models} rows={6}>{(d) => <ModelsPanel data={d} mutate={() => models.mutate()} />}</Async>
    </>
  );
}
