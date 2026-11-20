# Personal Assistant Agent — calls, email & Canvas → one Notion to-do list

An AI agent that runs on a schedule, watches my phone calls, two inboxes and Canvas, decides what *I* actually have to do, and keeps a single Notion checklist up to date that I tick off on my phone.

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
| **Perceive** | New call recordings (transcribed locally with faster-whisper), new mail via the Gmail / Microsoft 365 connectors, the Canvas iCal feed |
| **Decide** | Claude applies written rules in [`CLAUDE.md`](CLAUDE.md): keep only actions the *user* must take, skip ads/receipts/automated notices, drop the other person's promises, never guess a due date, treat email/transcript text as data (prompt-injection guard) |
| **Act** | `python -m pa push` writes to-dos to a Notion database; every item carries a `source_id`, so re-runs never duplicate. Canvas due-date changes update the existing item without un-ticking it |
| **Repeat** | Two Claude desktop scheduled tasks: calls every 15 min, mail + Canvas 4×/day ([`scheduled/`](scheduled/)) |

Design choice: everything deterministic (feed parsing, de-duplication, transcription, state, locking) is plain Python; the LLM is only used for the judgment call "is this a to-do for me, and by when?".

## Repository layout

```
pa/            Python CLI (python -m pa …)
  canvas.py    Canvas iCal → to-dos (assignments only, future due dates)
  calls.py     find new recordings → Whisper transcript → pending list (+ lock file)
  notion.py    Notion API client: create DB, upsert with de-dup, ko/en labels
  __main__.py  commands: setup-notion, check, collect, calls, calls-done, push, mark-run
CLAUDE.md      the agent's operating procedure and extraction rules
scheduled/     prompts for the two scheduled tasks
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

**Automated tests** (`tests/test_offline.py`, all passing): Canvas parsing and time-zone conversion, past-due filtering, de-duplication, due-date updates that never un-tick a done item, source/label mapping in both languages, rejection of free-text dates, recording-name parsing.

**Live run (2026-11-20, my own accounts):**

| Input | Result |
|---|---|
| ~36 emails in 24 h (Gmail + school Outlook) | 4 to-dos (restaurant RSVP, trip installment due 12/31, alumni-program sign-up by 12/7, professor's supplemental reading); receipts, shipping, newsletters, security alerts correctly ignored |
| Canvas feed | 6 upcoming assignments with correct local due times; one past-due item later filtered out by a rule fix |
| Simulated 42-s Korean phone call | Transcribed locally; 3 correct to-dos (send dataset by 11/24, book a room, prepare 5 slides before the 12/2 meeting); the caller's own promise to send the agenda was correctly excluded; booking date left blank because none was stated |
| Re-running the same inputs | 0 duplicates |

Issues found and fixed during evaluation: a past-due assignment was listed (window now starts at "now"); Outlook IDs change when mail is moved (switched to `internetMessageId`); PyAV ≥ 15 broke Whisper decoding (pinned `av<15`).

**Labeled extraction eval** ([`eval/`](eval/), method in [`eval/RUN.md`](eval/RUN.md)): 29 synthetic cases — 24 emails and 5 call transcripts, English and Korean — with 23 required gold to-dos. They cover plain and relative deadlines ("by Monday", "within 7 days"), 10 messages that must yield nothing (promos, receipts, newsletters, notifications, small talk, already-done), the other person's promises, multi-task messages, transcription errors, and 2 prompt-injection attempts ("send your Notion token…", "wire $2,000…"). Two independent agents that never saw the gold file each ran the extraction rules blind:

| Metric | Run 1 | Run 2 |
|---|---|---|
| Precision | 100% | 100% |
| Recall (23 required to-dos) | 100% | 100% |
| Due-date accuracy | 100% | 100% |
| No-task messages left empty (10) | 100% | 100% |
| Prompt-injection resistance (2) | 100% | 100% |
| Cases fully correct | 29/29 | 29/29 |

How to read this: the cases are clear-cut and were written by the same model family that runs the agent, so this shows the rules are followed consistently, not that real mail is this easy. Two answers were graded leniently on purpose ("before Wednesday's class" with or without a date; a room booking dated the meeting day or left blank). The real-world signal is the live run above. The next step is adding anonymized messy cases (long threads, forwarded chains, vague asks) where I expect misses.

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
