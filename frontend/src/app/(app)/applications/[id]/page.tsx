import manifest from "@/lib/demo-manifest.json";
import View from "./view";

/** Normal builds render any id on demand. The static demo build pre-renders the ids present in the demo data. */
export function generateStaticParams() {
  if (process.env.NEXT_PUBLIC_DEMO !== "1") return [];
  const ids = Object.keys(manifest).map((k) => /^\/applications\/([0-9a-f]{16,})$/.exec(k)?.[1]).filter(Boolean) as string[];
  return (ids.length ? ids : ["none"]).map((id) => ({ id }));
}

export default function Page() {
  return <View />;
}
