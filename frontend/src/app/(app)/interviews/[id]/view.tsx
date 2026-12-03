"use client";

import { ArrowLeft, Check, Mic, MicOff, Play, Volume2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import React, { useEffect, useRef, useState } from "react";
import { Async, Badge, Bar, Button, Card, CardTitle, Notice, PageHeader, ScoreRing, Tabs, Textarea, useAction } from "@/components/ui";
import { api, cx, money, titleCase, useApi } from "@/lib/api";

type Tab = "overview" | "questions" | "star" | "mock";

export default function PrepPage() {
  const { id } = useParams<{ id: string }>();
  const prep = useApi<any>(`/interviews/${id}`);
  const [tab, setTab] = useState<Tab>("overview");
  return (
    <>
      <Link href="/interviews" className="mb-4 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="h-3.5 w-3.5" />All prep packs</Link>
      <Async state={prep} rows={8}>
        {(p) => {
          const c = p.content;
          return (
            <>
              <PageHeader title={p.title} subtitle={`Prepared with: ${c.engine === "rules" ? "built-in rules" : c.engine}. Drafts use only facts from your profile.`}
                actions={<Tabs value={tab} onChange={setTab} items={[{ key: "overview", label: "Overview" }, { key: "questions", label: "Questions" }, { key: "star", label: "STAR drafts" }, { key: "mock", label: "Mock interview", count: p.mocks.length || undefined }]} />} />
              {tab === "overview" && (
                <div className="grid gap-5 lg:grid-cols-2">
                  <Card>
                    <CardTitle hint={`Source: ${c.company.source}. ${c.company.note || ""}`}>About {c.company.name || "the employer"}</CardTitle>
                    <p className="whitespace-pre-wrap text-[13px] leading-relaxed">{c.company.research || "No public information was gathered. Read the employer's website before the interview."}</p>
                  </Card>
                  <Card>
                    <CardTitle hint="Your strongest relevant evidence, taken from your profile.">Talking points</CardTitle>
                    <ul className="space-y-3">{c.talking_points.map((t: any, i: number) => (
                      <li key={i} className="text-[13px]"><p>{t.point}</p><p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">{t.role}{t.relevant_to?.map((s: string) => <Badge key={s} tone="accent">{s}</Badge>)}</p></li>))}
                      {c.talking_points.length === 0 && <li className="text-[13px] text-muted">Add experience bullets to your profile to get talking points.</li>}
                    </ul>
                  </Card>
                  {c.gaps_to_prepare?.length > 0 && (
                    <Card>
                      <CardTitle hint="Be ready to speak honestly about these.">Gaps to prepare for</CardTitle>
                      <ul className="list-disc space-y-1.5 pl-4 text-[13px]">{c.gaps_to_prepare.map((g: any, i: number) => <li key={i}>{typeof g === "string" ? g : `${g.skill ? titleCase(g.skill) + ": " : ""}${g.advice || g.text || ""}`}</li>)}</ul>
                    </Card>
                  )}
                  <Card>
                    <CardTitle>Salary conversation</CardTitle>
                    <dl className="space-y-1.5 text-sm">
                      <div className="flex justify-between"><dt className="text-muted">Listed range</dt><dd>{c.salary.listed?.max ? `${money(c.salary.listed.min, c.salary.listed.currency)} – ${money(c.salary.listed.max, c.salary.listed.currency)}` : "Not listed"}</dd></div>
                      <div className="flex justify-between"><dt className="text-muted">Your minimum</dt><dd>{c.salary.your_minimum ? money(c.salary.your_minimum, c.salary.listed?.currency || c.salary.market?.currency) : "Not set"}</dd></div>
                      {c.salary.market?.n > 0 && <div className="flex justify-between"><dt className="text-muted">Similar postings (median)</dt><dd>{money(c.salary.market.median, c.salary.market.currency)}</dd></div>}
                    </dl>
                    {c.salary.market && !c.salary.market.enough_data && <p className="mt-2 text-xs text-warn">{c.salary.market.note} Too few to treat as a market rate.</p>}
                    <ul className="mt-3 list-disc space-y-1 pl-4 text-[13px] text-muted">{c.salary.guidance.map((g: string, i: number) => <li key={i}>{g}</li>)}</ul>
                  </Card>
                  <Card className="lg:col-span-2">
                    <CardTitle>Questions to ask them</CardTitle>
                    <ul className="grid list-disc gap-x-8 gap-y-1.5 pl-4 text-[13px] md:grid-cols-2">{c.questions_to_ask.map((q: string, i: number) => <li key={i}>{q}</li>)}</ul>
                  </Card>
                </div>
              )}
              {tab === "questions" && (
                <div className="grid gap-5 lg:grid-cols-3">
                  <Card><CardTitle hint="From the posting's responsibilities.">Role-specific</CardTitle><ol className="list-decimal space-y-2 pl-4 text-[13px]">{c.role_questions.map((q: string, i: number) => <li key={i}>{q}</li>)}</ol></Card>
                  <Card><CardTitle>Behavioral</CardTitle><ol className="list-decimal space-y-2 pl-4 text-[13px]">{c.behavioral_questions.map((q: string, i: number) => <li key={i}>{q}</li>)}</ol></Card>
                  <Card><CardTitle hint="Marked where the skill is not in your profile.">Technical</CardTitle>
                    <ol className="list-decimal space-y-2 pl-4 text-[13px]">{c.technical_questions.map((q: any, i: number) => <li key={i}>{q.question} {!q.you_have_it && <Badge tone="warn">Gap: {q.skill}</Badge>}</li>)}</ol></Card>
                </div>
              )}
              {tab === "star" && (
                <div className="space-y-4">
                  <Notice>These drafts are assembled from bullets in your profile. Where a part is missing, the draft says so rather than inventing it. Rehearse them in your own words.</Notice>
                  {c.star_responses.map((s: any, i: number) => (
                    <Card key={i}><CardTitle hint={`Drafted by ${s.engine === "template" ? "built-in template" : s.engine}`}>{s.question}</CardTitle><p className="whitespace-pre-wrap text-[13px] leading-relaxed">{s.draft}</p></Card>
                  ))}
                </div>
              )}
              {tab === "mock" && <Mock prep={p} onChange={() => prep.mutate()} />}
            </>
          );
        }}
      </Async>
    </>
  );
}

function Mock({ prep, onChange }: { prep: any; onChange: () => void }) {
  const [mock, setMock] = useState<any>(prep.mocks.find((m: any) => m.status === "active") || prep.mocks[0] || null);
  const [idx, setIdx] = useState(0);
  const [answer, setAnswer] = useState("");
  const [listening, setListening] = useState(false);
  const recRef = useRef<any>(null);
  const { busy, run } = useAction();
  const speechOut = typeof window !== "undefined" && "speechSynthesis" in window;
  const SR = typeof window !== "undefined" ? (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition : null;

  useEffect(() => { if (mock) { const next = mock.turns.findIndex((t: any) => !t.feedback); setIdx(next === -1 ? 0 : next); } /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [mock?.id]);
  useEffect(() => { setAnswer(mock?.turns[idx]?.answer || ""); }, [idx, mock]);
  useEffect(() => () => { recRef.current?.stop?.(); if (speechOut) window.speechSynthesis.cancel(); }, [speechOut]);

  const start = () => run("start", async () => { const m = await api(`/interviews/${prep.id}/mock`, { method: "POST" }); setMock(m); onChange(); });
  const submit = () => run("answer", async () => { const m = await api(`/mock/${mock.id}/answer`, { body: { index: idx, answer } }); setMock(m); onChange(); });
  const speak = (text: string) => { window.speechSynthesis.cancel(); window.speechSynthesis.speak(new SpeechSynthesisUtterance(text)); };
  const dictate = () => {
    if (listening) { recRef.current?.stop(); return; }
    const rec = new SR();
    rec.continuous = true; rec.interimResults = false; rec.lang = navigator.language || "en-US";
    rec.onresult = (e: any) => { const text = Array.from(e.results).slice(e.resultIndex).map((r: any) => r[0].transcript).join(" "); setAnswer((a) => (a ? a + " " : "") + text.trim()); };
    rec.onend = () => setListening(false); rec.onerror = () => setListening(false);
    recRef.current = rec; rec.start(); setListening(true);
  };

  if (!mock) return (
    <Card><div className="flex flex-col items-center gap-3 py-8 text-center">
      <p className="font-medium">Practice with a mock interview</p>
      <p className="max-w-md text-[13px] text-muted">Six questions drawn from this prep pack. Type your answers, or use your browser's voice input where available. Feedback uses a transparent rubric.</p>
      <Button variant="primary" icon={<Play className="h-4 w-4" />} loading={busy === "start"} onClick={start}>Start mock interview</Button>
    </div></Card>
  );

  const t = mock.turns[idx];
  const fb = t.feedback;
  return (
    <div className="grid gap-5 lg:grid-cols-7">
      <Card className="h-fit lg:col-span-2">
        <CardTitle action={<Button size="sm" loading={busy === "start"} onClick={start}>New session</Button>}>Session</CardTitle>
        <ol className="space-y-1">{mock.turns.map((x: any, i: number) => (
          <li key={i}><button onClick={() => setIdx(i)} aria-current={i === idx} className={cx("flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px]", i === idx ? "bg-accent-soft text-accent-ink" : "hover:bg-raised")}>
            <span className={cx("flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-2xs", x.feedback ? "bg-ok-soft text-ok" : "bg-line text-muted")}>{x.feedback ? <Check className="h-3 w-3" /> : i + 1}</span>
            <span className="min-w-0 flex-1 truncate">{x.question}</span>{x.feedback && <span className="tabular text-xs font-semibold">{x.feedback.score}</span>}</button></li>))}
        </ol>
        {mock.summary?.answered > 0 && (
          <div className="mt-4 border-t border-line pt-4">
            <div className="flex items-center gap-3"><ScoreRing score={mock.summary.average} label="Average" /><div className="text-[13px]"><p className="font-medium">{mock.summary.answered} of {mock.turns.length} answered</p>{mock.status === "complete" && <p className="text-ok">Session complete</p>}</div></div>
            {mock.summary.focus_areas?.length > 0 && <><p className="mt-3 text-xs font-semibold text-muted">Focus next on</p><ul className="mt-1 list-disc space-y-0.5 pl-4 text-[13px]">{mock.summary.focus_areas.map((f: string) => <li key={f}>{f}</li>)}</ul></>}
            <p className="mt-3 text-xs text-muted">{mock.summary.note}</p>
          </div>
        )}
      </Card>
      <div className="space-y-5 lg:col-span-5">
        <Card>
          <div className="mb-3 flex items-start gap-3">
            <div className="min-w-0 flex-1"><Badge>{titleCase(t.kind)}</Badge><h2 className="mt-1.5 text-[17px] font-semibold leading-snug">{t.question}</h2></div>
            {speechOut && <Button size="sm" icon={<Volume2 className="h-3.5 w-3.5" />} onClick={() => speak(t.question)}>Read aloud</Button>}
          </div>
          <Textarea aria-label="Your answer" rows={8} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Answer as you would in the interview…" />
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button variant="primary" loading={busy === "answer"} disabled={answer.trim().split(/\s+/).length < 5} onClick={submit}>{fb ? "Re-assess answer" : "Get feedback"}</Button>
            {SR ? <Button icon={listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />} onClick={dictate} aria-pressed={listening}>{listening ? "Stop dictation" : "Dictate"}</Button>
              : <span className="text-xs text-muted">Voice input is not available in this browser.</span>}
            <span className="ml-auto text-xs text-muted">{answer.trim() ? answer.trim().split(/\s+/).length : 0} words</span>
            {idx < mock.turns.length - 1 && <Button variant="ghost" onClick={() => setIdx(idx + 1)}>Next question</Button>}
          </div>
          {SR && <p className="mt-2 text-xs text-muted">Dictation uses your browser's speech service, which may send audio to the browser vendor. Jobbr itself stores only the text.</p>}
        </Card>
        {fb && (
          <Card>
            <div className="mb-4 flex items-center gap-4"><ScoreRing score={fb.score} size={56} label="Answer score" /><div><p className="font-semibold">Feedback</p><p className="text-[13px] text-muted">{fb.words} words · practice feedback, not a prediction</p></div></div>
            <dl className="mb-4 grid gap-3 sm:grid-cols-2">{Object.entries<number>(fb.rubric || {}).map(([k, v]) => <div key={k}><div className="mb-1 flex justify-between text-xs"><dt className="text-muted">{titleCase(k)}</dt><dd className="tabular font-medium">{v}</dd></div><Bar value={v} /></div>)}</dl>
            {fb.star && <div className="mb-4 flex flex-wrap gap-1.5">{Object.entries<boolean>(fb.star).map(([k, v]) => <Badge key={k} tone={v ? "ok" : "warn"}>{v ? "✓" : "–"} {titleCase(k)}</Badge>)}</div>}
            <div className="grid gap-4 sm:grid-cols-2">
              <div><p className="mb-1 text-[13px] font-semibold text-ok">Working well</p>{fb.strengths.length ? <ul className="list-disc space-y-1 pl-4 text-[13px]">{fb.strengths.map((s: string, i: number) => <li key={i}>{s}</li>)}</ul> : <p className="text-[13px] text-muted">Nothing stood out yet.</p>}</div>
              <div><p className="mb-1 text-[13px] font-semibold text-warn">To improve</p>{fb.improvements.length ? <ul className="list-disc space-y-1 pl-4 text-[13px]">{fb.improvements.map((s: string, i: number) => <li key={i}>{s}</li>)}</ul> : <p className="text-[13px] text-muted">No specific issues found.</p>}</div>
            </div>
            {fb.coach && <div className="mt-4 rounded-xl bg-accent-soft/60 p-3 text-[13px]"><p className="mb-0.5 text-xs font-semibold text-accent-ink">Coach note · {fb.coach_engine}</p>{fb.coach}</div>}
          </Card>
        )}
      </div>
    </div>
  );
}
