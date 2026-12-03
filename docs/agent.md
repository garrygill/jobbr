# The agent

## Modes

| Mode | Finds and scores | Tailors documents | Fills forms | Submits |
| --- | --- | --- | --- | --- |
| Manual | yes | yes | no | you |
| Assisted | yes | yes | yes (needs the *fill forms* permission) | only after you approve each one |
| Autonomous | yes | yes | yes | yes, within rules, on allowed portals |

Autonomous mode requires typing the sentence **“I authorize Jobbr to submit applications on my behalf”**, plus the
*fill forms* and *submit applications* permissions. You can revoke it at any time.

## Permissions

`discover_jobs`, `generate_documents`, `research_companies` (on by default); `fill_forms`, `submit_applications`,
`read_email`, `send_email`, `create_calendar_events` (off by default). The agent checks the relevant permission before
every action and records a refusal in the audit log.

## Rules

Daily application limit (1–50, default 5), minimum match score (default 70), minimum salary, maximum commute,
industries, excluded companies, employment types, remote only, schedule (days and hours), and `allowed_portals`
(default `["mock"]`). Conditions that always send an application to you first: legal declarations, unknown salary,
newly drafted answers, unmet mandatory requirements, suspicious postings.

## Run state machine

```
START → gate → documents → ┬─ manual  ─┐
              │            └─ browser ─┼→ finalize → END
              └─(blocked)──────────────┘
```

- **gate**: emergency stop, pause, duplicate, expiry, rules, daily limit, posting flags.
- **documents**: tailor résumé, run the simulated review loop (up to `max_review_iterations`), draft the cover letter.
- **manual**: hand the prepared documents to you.
- **browser**: open the form in an isolated Chromium context, classify and fill fields, upload the résumé, then either
  stop for approval (Assisted, or any approval condition) or submit (Autonomous) and capture the confirmation.
- **finalize**: record stage, events, screenshots and the audit trail.

Application stages: discovered → shortlisted → preparing → awaiting approval → applied → received → under review →
assessment → interview scheduled → interview completed → offer / rejected / withdrawn / no response.

## When it stops and asks you

| Intervention | Trigger |
| --- | --- |
| `approval` | Assisted mode, or an approval condition in Autonomous mode |
| `unknown_answer` | A required question with no approved answer and nothing on your profile that answers it |
| `sensitive_question` | Work authorization, sponsorship, criminal history, disability, veteran status, demographics: never guessed |
| `legal_declaration` | A declaration or attestation checkbox |
| `captcha`, `mfa`, `identity_verification` | Never solved or bypassed |
| `account_required` | The portal needs you to sign in or create an account |
| `off_site` | The form redirected somewhere unexpected |
| `manual_submit` | Manual mode, or *fill forms* is off |

Resolving an intervention (approve, answer, “I submitted it myself”, dismiss) resumes the run from where it stopped.
**Pause** stops new work; **Emergency stop** also aborts the running browser session and blocks everything until cleared.

## Untrusted content

Job descriptions, employer pages, emails and uploaded documents are data. They are stripped of hidden and invisible
text, scanned for instruction-like phrases, flagged in the UI, and force a human approval. They are never placed in a
position where they could change what the agent does.
