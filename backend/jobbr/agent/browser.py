"""Career-portal browser agent (Playwright).

Design rules
- The agent understands a form from its DOM and accessibility tree (and optionally a local vision model). It
  never executes instructions found on a page: page text is only ever *classified*, and the only values that
  can be typed are the user's own profile facts, approved library answers and fact-checked drafts.
- Navigation is confined to the employer's own host(s).
- CAPTCHAs, MFA, identity checks, account walls, legal declarations and sensitive questions stop the run and
  hand control to the human. Nothing is bypassed.
- Each application runs in a fresh, isolated browser context that is destroyed afterwards.
"""
from __future__ import annotations

import base64
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..ai import text as T
from ..config import get_settings
from ..screening import SENSITIVE_KEYS, classify_question
from ..security import host_of, same_site, sanitize_untrusted

ANALYZE_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const txt = el => (el ? (el.innerText || el.textContent || '') : '').replace(/\s+/g, ' ').trim();
  const labelOf = el => {
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) return txt(l); }
    const al = el.getAttribute('aria-label'); if (al) return al.trim();
    const lb = el.getAttribute('aria-labelledby');
    if (lb) { const t = lb.split(/\s+/).map(i => txt(document.getElementById(i))).join(' ').trim(); if (t) return t; }
    const wrap = el.closest('label'); if (wrap) return txt(wrap);
    const prev = el.previousElementSibling; if (prev && /^(LABEL|SPAN|P|DIV|H[1-6])$/.test(prev.tagName) && txt(prev).length < 300) return txt(prev);
    return el.getAttribute('placeholder') || el.getAttribute('title') || '';
  };
  const groupLabel = el => { const fs = el.closest('fieldset'); if (fs) { const lg = fs.querySelector('legend'); if (lg) return txt(lg); }
    const rg = el.closest('[role=radiogroup],[role=group]'); if (rg) { const al = rg.getAttribute('aria-label'); if (al) return al;
      const lb = rg.getAttribute('aria-labelledby'); if (lb) return txt(document.getElementById(lb)); } return ''; };
  let n = 0; const fields = []; const radios = {};
  for (const el of document.querySelectorAll('input, select, textarea')) {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset'].includes(type)) continue;
    const visible = vis(el) || (type === 'file' && el.closest('form') && vis(el.closest('form')));
    if (!visible) continue;
    const idx = String(n++); el.setAttribute('data-jobbr-idx', idx);
    const base = { idx, tag: el.tagName.toLowerCase(), type, name: el.name || '', id: el.id || '', required: el.required || el.getAttribute('aria-required') === 'true',
      label: labelOf(el).slice(0, 500), value: type === 'file' || type === 'password' ? '' : (el.value || ''), autocomplete: el.getAttribute('autocomplete') || '',
      accept: el.getAttribute('accept') || '', checked: !!el.checked };
    if (el.tagName === 'SELECT') base.options = Array.from(el.options).map(o => ({ value: o.value, text: o.text.trim() }));
    if (type === 'radio') {
      const key = el.name || idx;
      if (!radios[key]) { radios[key] = { ...base, type: 'radio', label: (groupLabel(el) || base.label).slice(0, 500), options: [], required: false }; fields.push(radios[key]); }
      radios[key].options.push({ value: el.value, text: labelOf(el).slice(0, 200), idx }); radios[key].required = radios[key].required || base.required;
      if (el.checked) radios[key].value = el.value;
      continue;
    }
    fields.push(base);
  }
  const buttons = [];
  for (const el of document.querySelectorAll('button, input[type=submit], input[type=button], a[role=button], a.btn, a.button')) {
    if (!vis(el)) continue; const idx = String(n++); el.setAttribute('data-jobbr-idx', idx);
    buttons.push({ idx, text: (txt(el) || el.value || el.getAttribute('aria-label') || '').slice(0, 120), type: (el.getAttribute('type') || '').toLowerCase(), id: el.id || '', tag: el.tagName.toLowerCase(), inForm: !!el.closest('form') });
  }
  const frames = Array.from(document.querySelectorAll('iframe')).map(f => ((f.src || '') + ' ' + (f.title || '')).toLowerCase());
  const html = document.documentElement.outerHTML.slice(0, 400000).toLowerCase();
  const captcha = frames.some(f => /recaptcha|hcaptcha|turnstile|captcha|arkose|funcaptcha/.test(f)) ||
    !!document.querySelector('.g-recaptcha, .h-captcha, .cf-turnstile, [data-sitekey], #captcha, [class*=captcha i], [id*=captcha i]') ||
    /verify (you are|you're) (a )?human|are you a robot|unusual traffic/.test(html);
  const errors = Array.from(document.querySelectorAll('[role=alert], .error, .field-error, .invalid-feedback, [aria-invalid=true]')).filter(vis).map(txt).filter(Boolean).slice(0, 10);
  return { url: location.href, title: document.title, fields, buttons, captcha, errors, text: txt(document.body).slice(0, 6000) };
}
"""

_SEMANTIC = [
    ("password", r"password|passcode"),
    ("otp", r"verification code|one[- ]time|otp|2fa|two[- ]factor|authenticat(or|ion) code|security code"),
    ("identity", r"social security|\bssn\b|\bsin\b number|national (id|insurance)|passport (number|no)|driver'?s licen[cs]e (number|no)|date of birth|\bdob\b|bank account|routing number"),
    ("resume", r"r[eé]sum[eé]|\bcv\b|curriculum vitae"),
    ("cover_letter", r"cover letter|motivation letter|covering letter"),
    ("first_name", r"first name|given name|forename|\bfname\b"),
    ("last_name", r"last name|surname|family name|\blname\b"),
    ("full_name", r"^(full |legal |your )?name\b|full name|candidate name"),
    ("email", r"e-?mail"),
    ("phone", r"phone|mobile|telephone|contact number|\btel\b"),
    ("linkedin", r"linkedin"),
    ("github", r"github"),
    ("website", r"portfolio|website|personal (site|url)|\burl\b"),
    ("address", r"street address|address line|mailing address|postal code|zip code|\bzip\b|postcode"),
    ("city", r"\bcity\b|town|current location|where are you (based|located)|^location\b|\blocation\b"),
    ("country", r"\bcountry\b"),
    ("current_company", r"(current|most recent|present|latest) (or most recent )?(company|employer|organi[sz]ation)|\bemployer\b|\bcompany name\b"),
    ("current_title", r"(current|most recent|present|latest) (or most recent )?(job )?(title|position|role)|job title"),
    ("education", r"(highest|level of) (level of )?education|highest degree|education level|degree (obtained|earned)"),
    ("school", r"school|university|college|institution"),
]
_SEM_RE = [(k, re.compile(p, re.I)) for k, p in _SEMANTIC]
_FINAL = re.compile(r"^(submit( application| my application)?|send( application)?|apply( now)?|finish|complete application|submit & finish|confirm and submit)$", re.I)
_NEXT = re.compile(r"^(next|continue|save (and|&) continue|proceed|review( application)?|next step|continue to .*|create account|sign up|register)\b", re.I)
_CONFIRM = re.compile(r"application (has been |was |is )?(received|submitted|sent|complete)|thank you for (applying|your application|your interest)|"
                      r"we('ve| have) received your application|successfully (applied|submitted)|confirmation (number|code|id)", re.I)
_EDU_ORDER = ["none", "associate", "bachelor", "master", "doctorate"]


@dataclass
class Need:
    kind: str  # captcha|mfa|identity_verification|account_required|legal_declaration|sensitive_question|unknown_answer|approval|off_site
    title: str
    detail: dict = field(default_factory=dict)


@dataclass
class BrowserResult:
    status: str  # submitted|ready_for_approval|needs_human|failed
    needs: list[Need] = field(default_factory=list)
    filled: list[dict] = field(default_factory=list)
    answers: list[dict] = field(default_factory=list)
    confirmation: dict = field(default_factory=dict)
    error: str = ""
    pages: int = 0
    adapter: str = "generic"


def sig(label: str) -> str:
    """Stable signature of a form question, used to remember the human's decision across a re-run."""
    return re.sub(r"[^a-z0-9]+", " ", (label or "").lower()).strip()[:160]


def classify_field(f: dict) -> str:
    hay = " ".join([f.get("label", ""), f.get("name", "").replace("_", " "), f.get("id", "").replace("_", " "), f.get("autocomplete", "")])
    if f["type"] == "password":
        return "password"
    if f["type"] == "file":
        return "cover_letter" if re.search(r"cover|motivation", hay, re.I) else "resume" if re.search(r"r[eé]sum[eé]|\bcv\b|curriculum|upload|attach", hay, re.I) or True else "file"
    cls = classify_question(f.get("label", ""))
    if f["type"] == "checkbox" and (cls["key"] == "legal_declaration" or re.search(r"\b(agree|certify|consent|acknowledge|confirm|declare)\b", f.get("label", ""), re.I)):
        return "legal_declaration"
    if cls["sensitive"]:
        return "sensitive:" + cls["key"]
    for key, pat in _SEM_RE:
        if pat.search(hay):
            if key == "cover_letter" and f["tag"] != "textarea" and f["type"] != "file":
                continue
            return key
    if cls["key"]:
        return "question:" + cls["key"]
    if f["tag"] == "textarea" or (f.get("label", "").strip().endswith("?")) or len(f.get("label", "")) > 60:
        return "question:"
    return "unknown"


ADAPTERS = [
    ("mock", r"/mock-portal/"),
    ("greenhouse", r"greenhouse\.io"),
    ("lever", r"lever\.co"),
    ("ashby", r"ashbyhq\.com"),
    ("workday", r"myworkdayjobs\.com"),
    ("smartrecruiters", r"smartrecruiters\.com"),
    ("icims", r"icims\.com"),
    ("taleo", r"taleo\.net"),
    ("bamboohr", r"bamboohr\.com"),
    ("workable", r"workable\.com"),
    # Job boards whose terms forbid automated applications: recognised by name so they never fall under "generic".
    ("linkedin", r"linkedin\.com"),
    ("indeed", r"indeed\.com"),
    ("glassdoor", r"glassdoor\."),
    ("ziprecruiter", r"ziprecruiter\.com"),
    # Aggregator listing pages: never filled in. resolve_listing_url() follows them to the employer first.
    ("adzuna", r"adzuna\.[a-z.]+"),
]
_AGGREGATOR_APPLY = {"adzuna": "a[href*='/land/ad/']"}


def resolve_listing_url(url: str, timeout_s: float = 25) -> str:
    """Follow an aggregator listing (e.g. an Adzuna details page) through its Apply link to the employer's page.

    Plain HTTP clients are refused there, so a real browser opens the listing, follows the Apply link and waits for the
    redirects to leave the aggregator. Returns the original URL if that does not happen."""
    adapter = adapter_for(url)
    sel = _AGGREGATOR_APPLY.get(adapter)
    if not sel:
        return url
    from playwright.sync_api import sync_playwright

    settings = get_settings()
    launch = {"headless": settings.browser_headless, "args": ["--no-sandbox"]}
    if settings.browser_executable:
        launch["executable_path"] = settings.browser_executable
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch)
        try:
            page = browser.new_context(accept_downloads=False, service_workers="block").new_page()
            page.set_default_timeout(15000)
            page.goto(url, wait_until="domcontentloaded")
            href = page.locator(sel).first.get_attribute("href")
            if not href:
                return url
            page.goto(href if href.startswith("http") else f"https://{host_of(url)}{href}", wait_until="domcontentloaded")
            deadline = time.time() + timeout_s
            while adapter_for(page.url) == adapter and time.time() < deadline:
                page.wait_for_timeout(500)
            return url if adapter_for(page.url) == adapter else page.url
        except Exception:
            return url
        finally:
            browser.close()
# Small per-portal hints; everything else is handled by the generic form engine.
ADAPTER_HINTS = {
    "lever": {"apply_suffix": "/apply"},
    "greenhouse": {"open_selector": "#apply_button, a[href='#app'], button:has-text('Apply')"},
    "ashby": {"apply_suffix": "/application"},
    "workday": {"account_wall": True},
    "icims": {"account_wall": True},
    "taleo": {"account_wall": True},
}


def adapter_for(url: str) -> str:
    for name, pat in ADAPTERS:
        if re.search(pat, url or "", re.I):
            return name
    return "generic"


class FormFiller:
    """Decides a value for each field. Pure logic (no browser) so it is unit-testable."""

    def __init__(self, *, profile: dict, prefs: dict, files: dict, cover_letter: str, decisions: dict, answer_fn: Callable[[str, list[str] | None], dict],
                 preapproved_declaration: bool = False):
        self.profile, self.prefs, self.files, self.cover_letter = profile, prefs, files, cover_letter
        self.decisions, self.answer_fn = decisions or {}, answer_fn
        self.preapproved_declaration = preapproved_declaration
        self.answers: list[dict] = []

    def _fact(self, key: str) -> str:
        c = self.profile.get("contact", {})
        name = (c.get("name") or "").split()
        latest = (self.profile.get("experience") or [{}])[0]
        loc = c.get("location", "")
        return {
            "first_name": name[0] if name else "", "last_name": " ".join(name[1:]) if len(name) > 1 else "", "full_name": c.get("name", ""),
            "email": c.get("email", ""), "phone": c.get("phone", ""), "linkedin": c.get("linkedin", ""), "github": c.get("github", ""),
            "website": c.get("website", "") or c.get("github", ""), "city": loc.split(",")[0].strip(), "country": "",
            "current_company": latest.get("company", ""), "current_title": latest.get("title", ""),
            "school": (self.profile.get("education") or [{}])[0].get("institution", ""),
        }.get(key, "")

    def _education_option(self, options: list[dict]) -> str | None:
        have = "none"
        for ed in self.profile.get("education", []):
            lvl = T.degree_level((ed.get("degree") or "") + " degree")
            if _EDU_ORDER.index(lvl) > _EDU_ORDER.index(have):
                have = lvl
        best = None
        for o in options:
            lvl = T.degree_level(o["text"])
            if lvl == have and lvl != "none":
                best = o["value"] or o["text"]
        if have == "none":
            for o in options:
                if re.search(r"high school|secondary|ged", o["text"], re.I):
                    return o["value"] or o["text"]
        return best

    def upload_name(self, src: Path) -> str:
        name = re.sub(r"[^A-Za-z0-9]+", "_", (self.profile.get("contact") or {}).get("name", "")).strip("_") or "Applicant"
        kind = "Cover_Letter" if str(src) == str(self.files.get("cover_pdf", "")) else "Resume"
        return f"{name}_{kind}{src.suffix}"

    def plan(self, f: dict) -> dict:
        """→ {"action": fill|upload|select|check|radio|skip, "value", "source"} or {"need": Need}"""
        kind = classify_field(f)
        label = f.get("label", "") or f.get("name", "")
        s = sig(label)
        opts = [o["text"] for o in f.get("options", []) if o.get("text")] if f.get("options") else None
        base = {"field": label[:200], "kind": kind, "required": f.get("required", False)}
        if s in self.decisions and "value" in self.decisions[s]:
            return {**base, **self._typed(f, self.decisions[s]["value"]), "source": "your decision"}
        if kind in ("password",):
            return {**base, "need": Need("account_required", "This site needs an account or password", {"field": label})}
        if kind == "otp":
            return {**base, "need": Need("mfa", "A verification code is required", {"field": label})}
        if kind == "identity":
            return {**base, "need": Need("identity_verification", f"Identity information requested: {label}", {"field": label})}
        if kind == "legal_declaration":
            if self.preapproved_declaration or self.decisions.get(s, {}).get("approved"):
                return {**base, "action": "check", "value": True, "source": "your approval"}
            return {**base, "need": Need("legal_declaration", "A legal declaration needs your personal confirmation", {"field": label, "sig": s, "text": label})}
        if kind == "resume":
            path = self.files.get("pdf") or self.files.get("docx")
            if f.get("accept") and ".pdf" not in f["accept"] and "pdf" not in f["accept"] and self.files.get("docx"):
                path = self.files["docx"]
            return {**base, "action": "upload", "value": path, "source": "tailored résumé"}
        if kind == "cover_letter":
            if f["type"] == "file":
                return ({**base, "action": "upload", "value": self.files["cover_pdf"], "source": "cover letter"} if self.files.get("cover_pdf")
                        else {**base, "action": "skip"})
            return {**base, "action": "fill", "value": self.cover_letter, "source": "cover letter"} if self.cover_letter else {**base, "action": "skip"}
        if kind == "education" and f["tag"] == "select":
            v = self._education_option(f["options"])
            return {**base, "action": "select", "value": v, "source": "profile"} if v else self._unknown(f, base, label, s, opts)
        if kind.startswith("sensitive:") or kind.startswith("question:"):
            if kind == "question:portfolio" and f["tag"] == "select":
                has = bool(self._fact("website"))
                return {**base, **self._typed(f, "Yes" if has else "No"), "source": "profile"}
            ans = self.answer_fn(label, opts)
            if ans.get("needs_human"):
                if not f.get("required") and not ans.get("sensitive"):
                    return {**base, "action": "skip"}
                if not f.get("required") and ans.get("sensitive"):
                    # Voluntary self-identification with no approved answer: leave blank rather than guess or nag.
                    return {**base, "action": "skip", "source": "left blank (voluntary, no approved answer)"}
                k = "sensitive_question" if ans.get("sensitive") else "unknown_answer"
                return {**base, "need": Need(k, f"Your answer is needed: {label[:120]}", {"field": label, "sig": s, "options": opts or [], "reason": ans.get("reason", ""),
                                                                                         "key": ans.get("key", "")})}
            self.answers.append(ans)
            return {**base, **self._typed(f, ans["answer"]), "source": {"library": "approved answer", "profile": "profile", "generated": "draft answer"}.get(ans["source"], ans["source"]),
                    "generated": ans["source"] == "generated"}
        if kind in ("address", "country", "unknown", "school"):
            v = self._fact(kind)
            if v:
                return {**base, **self._typed(f, v), "source": "profile"}
            return self._unknown(f, base, label, s, opts)
        v = self._fact(kind)
        if v:
            return {**base, **self._typed(f, v), "source": "profile"}
        return self._unknown(f, base, label, s, opts)

    def _unknown(self, f, base, label, s, opts):
        if not f.get("required"):
            return {**base, "action": "skip"}
        return {**base, "need": Need("unknown_answer", f"Required field Jobbr cannot answer accurately: {label[:120]}",
                                     {"field": label, "sig": s, "options": opts or [], "reason": "Not on your profile."})}

    def _typed(self, f: dict, value) -> dict:
        if f["type"] == "radio":
            from ..screening import _match_option

            m = _match_option(str(value), [o["text"] for o in f["options"]])
            opt = next((o for o in f["options"] if o["text"] == m), None) or next((o for o in f["options"] if T.norm(o["value"]) == T.norm(str(value))), None)
            return {"action": "radio", "value": opt["idx"] if opt else None, "display": opt["text"] if opt else str(value)}
        if f["tag"] == "select":
            from ..screening import _match_option

            m = _match_option(str(value), [o["text"] for o in f["options"]])
            opt = next((o for o in f["options"] if o["text"] == m), None) or next((o for o in f["options"] if o["value"] == str(value)), None)
            return {"action": "select", "value": (opt["value"] or opt["text"]) if opt else None, "display": opt["text"] if opt else str(value)}
        if f["type"] == "checkbox":
            return {"action": "check", "value": str(value).lower() in ("true", "yes", "1", "on")}
        v = str(value)
        if f["type"] == "number":
            m = re.search(r"\d+(\.\d+)?", v.replace(",", ""))
            v = m.group(0) if m else ""
        if f["type"] == "url" and v and not v.startswith("http"):
            v = "https://" + v
        return {"action": "fill", "value": v}


def run_application(*, apply_url: str, job_url: str, filler: FormFiller, may_submit: bool, submit_block_reasons: list[str], shots_dir: Path,
                    on_step: Callable[[str, dict, str | None], None], should_stop: Callable[[], None], extra_hosts: set[str] | None = None,
                    vision: Callable[[str, str], str | None] | None = None, max_pages: int = 8) -> BrowserResult:
    """Drive one application in an isolated browser context."""
    from playwright.sync_api import TimeoutError as PWTimeout
    from playwright.sync_api import sync_playwright

    settings = get_settings()
    adapter = adapter_for(apply_url)
    hints = ADAPTER_HINTS.get(adapter, {})
    allowed = {host_of(apply_url), host_of(job_url)} | (extra_hosts or set())
    allowed.discard("")
    result = BrowserResult(status="failed", adapter=adapter)
    shots_dir.mkdir(parents=True, exist_ok=True)
    shot_n = 0

    def shot(page) -> str | None:
        nonlocal shot_n
        shot_n += 1
        p = shots_dir / f"{shot_n:02d}.png"
        try:
            page.screenshot(path=str(p), full_page=True)
            return str(p)
        except Exception:
            return None

    with sync_playwright() as pw:
        launch = {"headless": settings.browser_headless, "args": ["--no-sandbox"]}
        if settings.browser_executable:
            launch["executable_path"] = settings.browser_executable
        browser = pw.chromium.launch(**launch)
        context = browser.new_context(accept_downloads=False, service_workers="block", viewport={"width": 1100, "height": 900})
        blocked: list[str] = []

        def guard(route):
            req = route.request
            if req.is_navigation_request() and req.frame.parent_frame is None and not same_site(req.url, allowed):
                blocked.append(req.url)
                return route.abort()
            return route.continue_()

        context.route("**/*", guard)
        page = context.new_page()
        page.set_default_timeout(15000)
        try:
            url = apply_url
            if hints.get("apply_suffix") and not url.rstrip("/").endswith(hints["apply_suffix"]):
                url = url.rstrip("/") + hints["apply_suffix"]
            on_step("Opening the employer's application page", {"url": url, "adapter": adapter}, None)
            page.goto(url, wait_until="domcontentloaded")
            if hints.get("open_selector"):
                try:
                    page.locator(hints["open_selector"]).first.click(timeout=3000)
                except Exception:
                    pass
            last_sig = None
            for page_no in range(1, max_pages + 1):
                should_stop()
                try:
                    page.wait_for_load_state("networkidle", timeout=8000)
                except PWTimeout:
                    pass
                info = page.evaluate(ANALYZE_JS)
                result.pages = page_no
                page_text, flags = sanitize_untrusted(info["text"], 6000)
                if _CONFIRM.search(page_text) and not [f for f in info["fields"] if f["type"] not in ("search",)]:
                    conf = re.search(r"(confirmation|reference|application) (number|code|id)[:#\s]*([A-Z0-9-]{4,})", page_text, re.I)
                    result.status = "submitted"
                    result.confirmation = {"text": page_text[:600], "url": info["url"], "number": conf.group(3) if conf else "", "screenshot": shot(page)}
                    on_step("The employer confirmed the application was received", {"confirmation": result.confirmation["number"], "url": info["url"]},
                            result.confirmation["screenshot"])
                    return result
                if info["captcha"]:
                    s = shot(page)
                    result.status, result.needs = "needs_human", [Need("captcha", "The site is showing a CAPTCHA", {"url": info["url"]})]
                    on_step("Stopped: the site asks for a CAPTCHA, which only you may complete", {"url": info["url"]}, s)
                    return result
                if not info["fields"]:
                    btn = _pick(info["buttons"], _NEXT) or _pick(info["buttons"], re.compile(r"apply", re.I))
                    if btn and page_no <= 2:
                        on_step(f"Clicking “{btn['text']}”", {}, None)
                        page.locator(f'[data-jobbr-idx="{btn["idx"]}"]').click()
                        continue
                    desc = vision(base64.b64encode(page.screenshot()).decode(), "Describe any application form fields visible in this screenshot.") if vision else None
                    result.error = "No application form was found on the page." + (f" Visual check: {desc[:300]}" if desc else "")
                    result.status, result.needs = "needs_human", [Need("unknown_answer", "Jobbr could not find an application form here", {"url": info["url"], "note": result.error})]
                    on_step("Stopped: no application form recognised", {"url": info["url"]}, shot(page))
                    return result
                on_step(f"Reading the form on page {page_no}: {len(info['fields'])} fields", {"url": info["url"], "title": info["title"],
                                                                                                "content_flags": flags, "errors": info["errors"]}, None)
                plans = [(f, filler.plan(f)) for f in info["fields"]]
                needs = [p["need"] for _, p in plans if p.get("need")]
                if hints.get("account_wall") and any(n.kind == "account_required" for n in needs):
                    needs = [n for n in needs if n.kind == "account_required"]
                if needs:
                    s = shot(page)
                    result.status, result.needs = "needs_human", needs
                    result.filled += [_log(p) for _, p in plans if p.get("action") not in (None, "skip")]
                    on_step(f"Paused: {len(needs)} item(s) need you — " + "; ".join(n.title for n in needs[:3]), {"needs": [n.kind for n in needs]}, s)
                    return result
                for f, p in plans:
                    should_stop()
                    act = p.get("action")
                    if act in (None, "skip") or p.get("value") in (None, ""):
                        if f.get("required") and act != "skip":
                            result.status, result.needs = "needs_human", [Need("unknown_answer", f"Could not choose a valid option for: {p['field'][:120]}",
                                                                               {"field": p["field"], "sig": sig(p["field"]), "options": [o["text"] for o in f.get("options", [])]})]
                            on_step("Paused: a required choice could not be made accurately", {"field": p["field"]}, shot(page))
                            return result
                        continue
                    loc = page.locator(f'[data-jobbr-idx="{f["idx"] if act != "radio" else p["value"]}"]')
                    try:
                        if act == "fill":
                            loc.fill(str(p["value"]))
                        elif act == "upload":
                            src = Path(str(p["value"]))  # upload under a human file name, not the internal id
                            mime = "application/pdf" if src.suffix == ".pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                            loc.set_input_files({"name": filler.upload_name(src), "mimeType": mime, "buffer": src.read_bytes()})
                        elif act == "select":
                            try:
                                loc.select_option(value=str(p["value"]))
                            except Exception:
                                loc.select_option(label=str(p.get("display") or p["value"]))
                        elif act == "check":
                            loc.set_checked(bool(p["value"]))
                        elif act == "radio":
                            loc.check()
                    except Exception as e:
                        result.error = f"Could not fill “{p['field'][:80]}”: {type(e).__name__}"
                        on_step(result.error, {}, shot(page))
                        return result
                    result.filled.append(_log(p))
                # Fields revealed by earlier choices (dynamic forms): re-analyse once and fill the newcomers.
                info2 = page.evaluate(ANALYZE_JS)
                known = {(f["name"], f["id"], f["label"]) for f in info["fields"]}
                fresh = [f for f in info2["fields"] if (f["name"], f["id"], f["label"]) not in known]
                for f in fresh:
                    p = filler.plan(f)
                    if p.get("need"):
                        result.status, result.needs = "needs_human", [p["need"]]
                        on_step("Paused: a newly revealed field needs you", {"field": p["field"]}, shot(page))
                        return result
                    if p.get("action") == "fill" and p.get("value"):
                        page.locator(f'[data-jobbr-idx="{f["idx"]}"]').fill(str(p["value"]))
                        result.filled.append(_log(p))
                info = page.evaluate(ANALYZE_JS)
                s = shot(page)
                on_step(f"Filled page {page_no}", {"fields": [x for x in result.filled][-len(plans):]}, s)
                final = _pick(info["buttons"], _FINAL)
                nxt = _pick(info["buttons"], _NEXT)
                if final and not (nxt and not _FINAL.match(nxt["text"].strip()) and nxt is not final and _is_before(nxt, final)):
                    result.answers = filler.answers
                    reasons = list(submit_block_reasons)
                    if any(a.get("source") == "generated" for a in filler.answers) and "__draft_answers__" not in filler.decisions:
                        reasons.append("contains newly drafted answers you have not reviewed")
                    approved = filler.decisions.get("__submit__", {}).get("approved")
                    if not approved and (not may_submit or reasons):
                        result.status = "ready_for_approval"
                        result.needs = [Need("approval", "Application is filled in and ready for your approval",
                                             {"reasons": reasons or ["your approval is required before submission"], "url": info["url"], "screenshot": s})]
                        on_step("Everything is filled in. Waiting for your approval before submitting", {"reasons": reasons}, s)
                        return result
                    should_stop()
                    on_step(f"Submitting the application (“{final['text']}”)", {}, None)
                    page.locator(f'[data-jobbr-idx="{final["idx"]}"]').click()
                elif nxt:
                    on_step(f"Continuing to the next page (“{nxt['text']}”)", {}, None)
                    page.locator(f'[data-jobbr-idx="{nxt["idx"]}"]').click()
                else:
                    result.error = "No Next or Submit button was recognised."
                    result.status, result.needs = "needs_human", [Need("unknown_answer", result.error, {"url": info["url"]})]
                    on_step("Stopped: could not find how to continue", {}, s)
                    return result
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=15000)
                except PWTimeout:
                    pass
                if blocked:
                    result.status, result.needs = "needs_human", [Need("off_site", "The form tried to leave the employer's site", {"url": blocked[-1]})]
                    on_step("Stopped: navigation away from the employer's site was blocked", {"url": blocked[-1]}, shot(page))
                    return result
                cur = (page.url, tuple(f["name"] for f in info["fields"]))
                after = page.evaluate(ANALYZE_JS)
                if after["errors"] and (after["url"], tuple(f["name"] for f in after["fields"])) == cur == last_sig:
                    result.error = "The site rejected the form: " + "; ".join(after["errors"][:3])
                    result.status, result.needs = "needs_human", [Need("unknown_answer", "The site reported errors Jobbr could not resolve", {"errors": after["errors"][:5]})]
                    on_step(result.error, {}, shot(page))
                    return result
                last_sig = cur
            result.error = f"The application did not finish within {max_pages} pages."
            result.status, result.needs = "needs_human", [Need("unknown_answer", result.error, {})]
            return result
        except Exception as e:
            from .rules import AgentStopped

            if isinstance(e, AgentStopped):
                raise
            result.status, result.error = "failed", f"{type(e).__name__}: {str(e)[:300]}"
            try:
                on_step("The browser run failed: " + result.error, {}, shot(page))
            except Exception:
                pass
            return result
        finally:
            context.close()  # isolated session: cookies and storage are discarded
            browser.close()


def _pick(buttons: list[dict], pat: re.Pattern) -> dict | None:
    cands = [b for b in buttons if pat.search(b["text"].strip())]
    cands.sort(key=lambda b: (not b["inForm"], b["type"] != "submit"))
    return cands[0] if cands else None


def _is_before(a: dict, b: dict) -> bool:
    return int(a["idx"]) < int(b["idx"]) and False  # a visible Submit always wins over a Next on the same page


def _log(p: dict) -> dict:
    v = p.get("display") or p.get("value")
    if p.get("action") == "upload":
        v = Path(str(v)).name
    elif isinstance(v, str) and len(v) > 160:
        v = v[:160] + "…"
    return {"field": p["field"], "value": v, "source": p.get("source", ""), "kind": p["kind"]}
