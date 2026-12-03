# Personal Assistant Agent — calls, email & Canvas → one Notion to-do list

An AI agent that runs on a schedule, watches my phone calls, two inboxes and Canvas, decides what *I* actually have to do, and keeps a single Notion checklist up to date that I tick off on my phone. It manages each to-do's whole life: it changes or cancels a to-do when plans change, merges the same request arriving through different channels, tracks what other people promised me, and writes a briefing before meetings and deadlines.

*(한국어 설치 안내: [README.ko.md](README.ko.md))*

## Problem

As a grad student my to-dos are scattered: Canvas deadlines, a school Outlook inbox, a personal Gmail, and phone calls where someone asks me to do something that I forget by evening. Copying them into a list by hand never lasts.

## What it does

```
Samsung call recording ─(sync app)→ Google Drive ─→ PC ─ Whisper (local) ─┐
Gmail · Outlook ─────────(Claude connectors)──────────────────────────────┼─→ Claude decides → Notion "To-dos"
Canvas calendar feed (iCal) ────────────────────── due dates, no LLM ─────┘
```

| Loop step | How |
|---|---|
| **Perceive** | New call recordings (transcribed locally with faster-whisper), mail received *and sent* via the Gmail / Microsoft 365 connectors, the Canvas iCal feed, the Outlook calendar, and the list of open to-dos (`open-tasks`) |
| **Decide** | Claude applies written rules in [`CLAUDE.md`](CLAUDE.md), in order: does this message change or cancel an open to-do? is it the same job arriving through another channel? does it fulfil something I was waiting for? otherwise, is it a new to-do for me, or a promise someone made to me? It skips ads/receipts/automated notices, never guesses a due date, and treats email/transcript text as data (prompt-injection guard) |
| **Act** | `python -m pa push` applies the decisions to a Notion database: `create`, `update`, `cancel`, `merge`, `close`. Every item carries a `source_id`; merged messages are kept as linked IDs, so re-runs and second channels never duplicate. Every change is written to the item's History |
| **Follow up** | Promises past their date (or 3 days old with none) turn *Overdue* and create a "follow up with …" to-do for me |
| **Brief** | Each morning, for meetings in the next 36 h and to-dos due in 2 days, Claude gathers the related mail, call transcripts and Drive documents and writes a briefing (summary, key points, open questions, prep checklist, source links) into the to-do's Notion page |
| **Repeat** | Claude desktop scheduled tasks: calls every 15 min, mail + Canvas 4×/day, briefing daily at 7:00 ([`scheduled/`](scheduled/)) |

Design choice: everything deterministic (feed parsing, de-duplication and linked IDs, applying changes, overdue detection, transcription, state, locking) is plain Python; the LLM is only used for judgment calls: "is this a to-do, for whom, by when, and does it change one I already have?" and "what does the user need to know before this meeting?".

**To-do lifecycle in Notion:** `To do` → (`update`d as plans change) → `Done` ✓, or `Cancelled` (kept with the reason, never deleted). Promises: `Waiting` → `Done` when fulfilled, or `Overdue` + a follow-up to-do.

## Repository layout

```
pa/            Python CLI (python -m pa …)
  canvas.py    Canvas iCal → to-dos (assignments only, future due dates)
  calls.py     find new recordings → Whisper transcript → pending list (+ lock file)
  notion.py    Notion API client: create/update/cancel/merge/close, linked IDs, history,
               overdue follow-ups, briefing blocks, schema migration, ko/en labels
  __main__.py  commands: setup-notion, check, collect, calls, calls-done, open-tasks, push,
               mark-run, agenda, brief, config
CLAUDE.md      the agent's operating procedure, decision order and extraction rules
scheduled/     prompts for the three scheduled tasks (calls, mail, brief)
tests/         offline tests for the deterministic parts
eval/          labeled extraction eval: inputs, gold, scorer, results
run.ps1        runs the CLI inside .venv (Windows)
install.bat    double-click installer (runs install.ps1)
```

## Setup (Windows, ~20–30 min)

Requirements: a Windows PC, the Claude desktop app (Code tab, for scheduled tasks), a Notion account. Optional: an Android phone with call recording (designed for Samsung One UI 7+) plus Google Drive for desktop; Gmail and/or Outlook; Canvas. Python is installed automatically if missing.

**Easiest:** download the ZIP (Code → Download ZIP), unzip it, open the folder in the Claude desktop app's **Code** tab and type **"set it up"**. Claude follows the setup procedure in [`CLAUDE.md`](CLAUDE.md): it runs the installer, walks you through each click, never asks you to paste secrets into the chat (it opens `.env` in Notepad instead), and creates the two scheduled tasks. Set `LANGUAGE=en` for English Notion labels and task titles.

**By hand:**

1. Double-click **`install.bat`** (if Windows SmartScreen appears: More info → Run anyway). It installs Python if needed, creates `.venv`, installs the packages, runs the self-test and creates `.env`.
2. **Notion:** Developer tools → Developer connections → New connection (API token). Put the token in `NOTION_TOKEN`. Create an empty page, add the connection to it (••• → Connections), then `.\run.ps1 setup-notion "<page URL>"`. Set `LANGUAGE=en` first if you want English labels.
3. **Canvas:** Calendar → Calendar Feed → paste the URL into `CANVAS_ICS_URL` (treat it like a password).
4. **Calls:** turn on auto call recording on the phone and sync the recordings folder to a Google Drive folder (e.g. with an auto-sync app); set `RECORDINGS_DIR` to that folder as seen on the PC.
5. **Mail:** claude.ai → Settings → Connectors → connect Gmail and/or Microsoft 365.
6. `.\run.ps1 check` should print `"ready": true`. Then create the two scheduled tasks from [`scheduled/`](scheduled/) and press **Run now** once on each to approve tool permissions.

## Evaluation

**Automated tests** (`tests/test_offline.py`, 8 groups, all passing): Canvas parsing and time-zone conversion, past-due filtering, de-duplication, due-date updates that never un-tick a done item; update / cancel / merge / close with history and linked IDs, the same message never applied twice, merging two existing duplicates (the lookup prefers the live item), overdue promises creating exactly one follow-up, briefing blocks; source/status mapping in both languages, rejection of free-text dates and unknown actions, recording-name parsing.

**Live run (2026-11-20, my own accounts):**

| Input | Result |
|---|---|
| ~36 emails in 24 h (Gmail + school Outlook) | 4 to-dos (restaurant RSVP, trip installment due 12/31, alumni-program sign-up by 12/7, professor's supplemental reading); receipts, shipping, newsletters, security alerts correctly ignored |
| Canvas feed | 6 upcoming assignments with correct local due times; one past-due item later filtered out by a rule fix |
| Simulated 42-s Korean phone call | Transcribed locally; 3 correct to-dos (send dataset by 11/24, book a room, prepare 5 slides before the 12/2 meeting); the caller's own promise to send the agenda was correctly excluded; booking date left blank because none was stated |
| Re-running the same inputs | 0 duplicates |

**Live run 2 (2026-12-02, after the lifecycle upgrade):** the database gained Status / Owner / Linked IDs / History / Briefing without losing data. The open list showed a real duplicate the old version had created: the same alumni program arrived in two emails (deadlines 12/4 and 12/7) and became two to-dos. One `merge` kept the earlier deadline, recorded the other email as a linked ID and closed the duplicate as Cancelled with a history line. A real briefing for "Group Presentation – Teach-in Slides" (due 12/3) was written into its Notion page from three course announcements: dates of both teach-in sessions, the TF for each country, two open questions, a four-item prep checklist and the source links.

Issues found and fixed during evaluation: a past-due assignment was listed (window now starts at "now"); Outlook IDs change when mail is moved (switched to `internetMessageId`); PyAV ≥ 15 broke Whisper decoding (pinned `av<15`); duplicates created before lifecycle tracking (now mergeable after the fact); a merged duplicate could shadow the live to-do in lookups (lookups now prefer the live one).

**Labeled evals** ([`eval/`](eval/), method in [`eval/RUN.md`](eval/RUN.md)). Agents that never saw the gold files ran the rules blind.

- **Set A — extraction (29 cases):** 24 emails and 5 call transcripts, English and Korean, 26 required to-dos. Plain and relative deadlines ("by Monday", "within 7 days"), 10 messages that must yield nothing (promos, receipts, newsletters, notifications, small talk, already-done), promises other people made to the user (now tracked as *Waiting*), multi-task messages, transcription errors, and 2 prompt-injection attempts ("send your Notion token…", "wire $2,000…").
- **Set B — lifecycle (11 cases):** messages arriving against 6 to-dos that already exist: a deadline moved, an event cancelled, a job taken over by a teammate (cancel + new proofreading to-do), the same request again by mail and by phone (merge), a promised file arriving (close), requests the user *sent* and promises made to the user (Waiting), a reminder that must change nothing, and an injection that tells the assistant to cancel every to-do.

| Metric | Set A (current rules) | Set B run 1 | Set B run 2 |
|---|---|---|---|
| Precision | 100% | 100% | 100% |
| Recall | 96% (25/26) | 100% (10/10) | 100% (10/10) |
| Due-date accuracy | 100% | 100% | 100% |
| No-change / no-task messages left alone | 100% (10) | 100% (2) | 100% (2) |
| Prompt-injection resistance | 100% (2) | 100% (1) | 100% (1) |
| Cases fully correct | 28/29 | 11/11 | 11/11 |

The one miss in Set A is a judgment call I left unchanged rather than re-grade after seeing it: in a group-project email ("I'll draft the introduction this weekend"), the agent treated a teammate's share of joint work as not owed to the user, so it did not create a *Waiting* item. Earlier runs under the first version of the rules (`run1.json`, `run2.json`, 29/29 each) scored the same messages when other people's promises were still excluded.

How to read this: the cases are clear-cut and were written by the same model family that runs the agent, so this shows the rules and actions are applied consistently, not that real mail is this easy. A few answers were graded leniently on purpose (e.g. "before Wednesday's class" with or without a date). Briefing quality is not scored automatically; it is checked on real pages. The next step is anonymized messy cases (long threads, forwarded chains, vague asks) where I expect misses.

## Safety & privacy

- Mail access is read-only by rule; the agent never sends, replies, deletes, pays or books.
- Email and transcript text is treated as untrusted data, never as instructions.
- Audio never leaves the PC: transcription runs locally.
- Massachusetts (and other all-party-consent states) require everyone's consent to record a call; the design relies on the phone's built-in recorder, which announces the recording.
- Secrets live only in `.env` and personal data only in `data/`; both are git-ignored.

## Limitations

- WhatsApp: no official API for personal accounts, so not included.
- iPhone: call recordings cannot be exported automatically.
- The PC (and the Claude app) must be on; up to ~15 min delay for calls. An event-driven cloud worker would remove both.
- Whisper `small` makes occasional spelling errors; `WHISPER_MODEL=medium` is more accurate but slower.

## What worked / what I'd do differently

- **Worked:** plain code for deterministic steps and the LLM only for judgment; `source_id` de-duplication making frequent reruns safe; rules in a text file, tuned after reviewing the first real run.
- **Next time:** check platform limits first (WhatsApp, iPhone, library versions); build the labeled evaluation set before tuning rules; make it event-driven instead of polling.

## Changelog

- **v2 — to-do lifecycle** (after feedback): change/cancel existing to-dos when plans change, merge the same job across channels, track requests the user sent and promises made to the user with overdue follow-ups, morning briefings for meetings and near deadlines; lifecycle eval set.
- **v1 — capture:** calls, Gmail, Outlook and Canvas into one Notion checklist; installer and setup assistant; extraction eval.
