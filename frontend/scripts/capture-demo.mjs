// Builds the read-only demo dataset used by the static (GitHub Pages) build.
// It drives a REAL local Jobbr (API + web) with a fictional candidate against the bundled simulated employer portal,
// then records every GET /api response the UI makes into public/demo/ plus src/lib/demo-manifest.json.
//
//   1. start the API with an empty data dir and the web app (see docs/hosting.md)
//   2. node scripts/capture-demo.mjs            (JOBBR_WEB=http://localhost:3000 by default)
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const here = path.dirname(fileURLToPath(import.meta.url));
const WEB = process.env.JOBBR_WEB || "http://localhost:3000";
const OUT = path.join(here, "../public/demo");
const MANIFEST = path.join(here, "../src/lib/demo-manifest.json");
const USER = { name: "Maya Okafor", email: "maya@example.com", password: "demo-only-password" };

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await ctx.newPage();
const rq = ctx.request;
const call = async (method, p, data, multipart) => {
  const r = await rq.fetch(`${WEB}/api${p}`, { method, data, multipart, timeout: 180000 });
  if (!r.ok()) throw new Error(`${method} ${p} -> ${r.status()} ${await r.text()}`);
  return r.headers()["content-type"]?.includes("json") ? r.json() : null;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---- seed -------------------------------------------------------------------------------------------------
let jobs = [];
if (process.env.SKIP_SEED === "1") {
  // re-record an already seeded instance
  await call("POST", "/auth/login", USER);
  const r = await call("GET", "/jobs"); jobs = r.jobs || r.items || r;
} else {
  await call("POST", "/auth/register", USER);
  const imported = await call("POST", "/profile/import", undefined, { file: { name: "resume.txt", mimeType: "text/plain", buffer: fs.readFileSync(path.join(here, "sample-resume.txt")) } });
  await call("PUT", "/profile", { data: imported.parsed, preferences: { desired_titles: ["Backend Engineer", "Data Analyst"], locations: ["Toronto, ON"], work_modes: ["remote", "hybrid"], employment_types: ["full-time"], salary_min: 85000, salary_currency: "CAD" } });
  const agent = await call("GET", "/agent");
  await call("PUT", "/agent/settings", { mode: "assisted", permissions: { ...agent.permissions, fill_forms: true } });
  await call("POST", "/agent/resume");
  await call("PATCH", "/me", { onboarded: true });
  await call("POST", "/discovery/run");
  jobs = [];
  for (let i = 0; i < 40 && !jobs.length; i++) { await sleep(1000); const r = await call("GET", "/jobs"); jobs = r.jobs || r.items || r; }
  const byTitle = (t) => jobs.find((j) => j.title.toLowerCase().includes(t));
  for (const j of jobs.slice(0, 2)) await call("PATCH", `/jobs/${j.id}`, { saved: true });

  // Drive one application to "submitted": answer what the agent asks (as the user would), then approve.
  const DONE = ["applied", "received", "under_review", "interview_scheduled", "offer", "rejected"];
  async function waitFor(appId, skip) {
    // the agent run is asynchronous: wait until it either needs the user or has submitted
    for (let i = 0; i < 120; i++) {
      const app = await call("GET", `/applications/${appId}`);
      const pend = app.interventions.filter((x) => x.status === "pending" && x.id !== skip);
      if (pend.length || DONE.includes(app.stage)) return { app, pend };
      await sleep(1000);
    }
    throw new Error("agent run did not settle");
  }
  async function settle(appId, approve) {
    let skip;
    for (let round = 0; round < 12; round++) {
      const { app, pend } = await waitFor(appId, skip);
      if (!pend.length) return app;
      const iv = pend[0];
      if (iv.kind === "approval") { if (!approve) return app; await call("POST", `/agent/interventions/${iv.id}/resolve`, { action: "approve" }); }
      else if (iv.kind === "unknown_answer" || iv.kind === "sensitive_question") {
        const q = (iv.title + " " + JSON.stringify(iv.detail || {})).toLowerCase();
        const value = /salary|compensation/.test(q) ? "90000" : /sponsor/.test(q) ? "No" : /authori[sz]|eligible|right to work/.test(q) ? "Yes" : /notice|start/.test(q) ? "Two weeks" : null;
        if (!value) return app; // leave genuinely personal questions for the demo to show
        await call("POST", `/agent/interventions/${iv.id}/resolve`, { action: "answer", value, remember: true });
      } else return app;
      skip = iv.id;
    }
    return (await waitFor(appId)).app;
  }
  const first = byTitle("data analyst") || jobs[0];
  const a1 = await call("POST", `/jobs/${first.id}/apply`);
  const done = await settle(a1.application_id, true);
  console.log("application 1:", done.stage);
  const second = byTitle("backend") || jobs.find((j) => j.id !== first.id);
  if (second) { const a2 = await call("POST", `/jobs/${second.id}/apply`); console.log("application 2:", (await settle(a2.application_id, false)).stage); }
  await call("POST", "/emails/import", { subject: `Interview invitation: ${first.title}`, sender: `Talent Team <recruiting@northwindlabs.example>`,
    body: `Hi Maya,\n\nThanks for applying to the ${first.title} role at ${first.company}. We would like to invite you to a 45 minute video interview on Tuesday 15 December 2026 at 2:00 PM Eastern.\n\nPlease reply to confirm.\n\nBest,\nTalent Team` }).catch((e) => console.log("email import skipped:", e.message));
  await call("POST", "/interviews", { application_id: a1.application_id }).catch((e) => console.log("interview prep skipped:", e.message));
  const third = jobs.find((j) => j.id !== first.id && j.id !== second?.id);
  if (third) await call("POST", "/cover-letters/generate", { job_id: third.id }).catch((e) => console.log("letter skipped:", e.message));
  await sleep(2000);
}

// ---- record ------------------------------------------------------------------------------------------------
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });
const manifest = {};
const pending = [];
page.on("response", (res) => {
  const u = new URL(res.url());
  if (!u.pathname.startsWith("/api/") || res.request().method() !== "GET" || res.status() !== 200) return;
  const key = u.pathname.slice(4) + u.search;
  if (manifest[key]) return;
  const type = res.headers()["content-type"] || "";
  const ext = type.includes("json") ? ".json" : type.includes("png") ? ".png" : type.includes("pdf") ? ".pdf" : type.includes("calendar") ? ".ics" : type.includes("word") ? ".docx" : "";
  if (!ext) return;
  const file = key.replace(/^\//, "").replace(/[^A-Za-z0-9._-]+/g, "_").slice(0, 150) + ext;
  manifest[key] = file;
  pending.push(res.body().then((b) => fs.writeFileSync(path.join(OUT, file), b)).catch(() => { delete manifest[key]; }));
});
const visit = async (p) => {
  await page.goto(WEB + p); await page.waitForTimeout(1800);
  const tabs = page.locator('main [role="tab"]');
  for (let i = 0; i < await tabs.count(); i++) { await tabs.nth(i).click().catch(() => {}); await page.waitForTimeout(700); }
};
await page.goto(WEB + "/login"); await page.waitForTimeout(1500);
const apps = await call("GET", "/applications"); const preps = await call("GET", "/interviews");
const list = (x) => (Array.isArray(x) ? x : x.applications || x.items || x.preps || x.interviews || []);
const routes = ["/", "/jobs", "/jobs/recommended", "/jobs/saved", "/applications", "/resume", "/ats", "/cover-letters", "/agent", "/agent/activity", "/inbox", "/interviews", "/career", "/analytics", "/profile", "/integrations", "/models", "/settings",
  ...jobs.map((j) => `/jobs/${j.id}`), ...list(apps).map((a) => `/applications/${a.id}`), ...list(preps).map((p) => `/interviews/${p.id}`)];
for (const r of routes) await visit(r);
// Jobs that only appear in filtered lists (dismissed, duplicates, expired…) need their detail pages too.
await Promise.all(pending);
const seen = new Set(jobs.map((j) => j.id));
for (const [key, file] of Object.entries({ ...manifest })) {
  if (!key.startsWith("/jobs?")) continue;
  const body = JSON.parse(fs.readFileSync(path.join(OUT, file), "utf8"));
  for (const j of body.jobs || body.items || []) if (!seen.has(j.id)) { seen.add(j.id); routes.push(`/jobs/${j.id}`); await visit(`/jobs/${j.id}`); }
}
// Files the UI links to but only fetches on click (downloads, screenshots).
const html = [];
for (const r of routes) { await page.goto(WEB + r); await page.waitForTimeout(900); html.push(...await page.locator('a[href^="/api/"], img[src^="/api/"]').evaluateAll((els) => els.map((e) => e.getAttribute("href") || e.getAttribute("src")))); }
for (const u of [...new Set(html)]) await page.request.get(WEB + u).then(async (res) => {
  if (!res.ok()) return; const key = u.slice(4); if (manifest[key]) return;
  const type = res.headers()["content-type"] || ""; const ext = type.includes("png") ? ".png" : type.includes("pdf") ? ".pdf" : type.includes("word") ? ".docx" : type.includes("calendar") ? ".ics" : type.includes("zip") ? "" : type.includes("json") ? ".json" : "";
  if (!ext) return; const file = key.replace(/^\//, "").replace(/[^A-Za-z0-9._-]+/g, "_").slice(0, 150) + ext;
  manifest[key] = file; fs.writeFileSync(path.join(OUT, file), await res.body());
}).catch(() => {});
await Promise.all(pending);
fs.writeFileSync(MANIFEST, JSON.stringify(Object.fromEntries(Object.entries(manifest).sort()), null, 1) + "\n");
console.log(`captured ${Object.keys(manifest).length} responses into public/demo`);
await browser.close();
