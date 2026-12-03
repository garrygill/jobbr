# Interface

## Pages

Onboarding · Dashboard · Job Discovery · Recommended · Saved · Job detail (match report) · Applications (board, table,
timeline) · Application detail · Resume Studio (résumés, AI Builder, AI Enhancer) · ATS Analyzer · Cover Letters ·
AI Agent workspace (live preview, rules and schedule, permissions) · Activity & Logs · Inbox (email, drafts, calendar) ·
Interview Prep and mock interview · Career Intel · Analytics · Profile (profile, preferences, approved answers) ·
Integrations · AI Models · Settings.

## Visual language

Monochrome and softly neumorphic: one grey family for background and surfaces, depth from paired light and dark
shadows (raised cards and buttons, pressed inputs and tracks), black as the only accent in light mode and white in
dark mode. **Colour is reserved for status**: green for success and offers, amber for waiting on you, red for
rejections and errors, blue for interviews and information. Status is never shown by colour alone; every badge has a
label.

Tokens live in `frontend/src/app/globals.css` as CSS variables for light and dark, mapped in `tailwind.config.ts`.
Theme follows the system by default and can be set in Settings.

## Principles

- The dashboard answers three questions: what is the agent doing, where do my applications stand, what is waiting on me.
- Anything the agent decides is explained, and estimates are labelled as estimates.
- Destructive or outward-facing actions ask first; long actions show progress; errors say what to do next.
- Keyboard reachable, visible focus, labelled controls, reduced-motion respected, responsive down to phone width.
