# Security and privacy

- **Local first.** Profile, documents, screenshots, mail and logs are stored in your own database and data directory.
  Nothing is sent to an AI provider: models run in your Ollama.
- **What leaves the machine.** Requests to the job sources you enable, the mail/calendar providers you connect, and the
  employer forms you apply to. Personal data goes only into those forms.
- **Accounts.** Passwords are hashed with scrypt; sessions are random tokens stored hashed, in an HttpOnly SameSite=Lax
  cookie (`JOBBR_COOKIE_SECURE=true` behind HTTPS). Sign-in attempts are rate limited.
- **Credentials at rest.** OAuth tokens and IMAP passwords are encrypted with Fernet (`JOBBR_SECRET_KEY`, or a key
  generated into the data directory with mode 600). Logs redact tokens and passwords.
- **Least privilege.** Mail starts read-only; sending and calendar access are separate scopes and separate agent
  permissions, and each send or event still needs your approval.
- **Browser isolation.** Each application runs in a fresh Chromium context that is discarded afterwards. The agent does
  not store employer-site passwords and does not create accounts.
- **Untrusted input.** See [agent.md](agent.md#untrusted-content). SSRF guard on URL import (no private or loopback
  addresses, except the bundled simulated portal).
- **Honest output.** Generated text is fact-checked against the master profile. ATS scores are labelled simulated.
- **Your data.** Settings → export everything as a zip, choose a retention window, or delete the account and all files.
- **Audit log.** Every agent action, permission change, authorization, send and export is recorded with actor and time.

Report vulnerabilities privately through GitHub security advisories on this repository.
