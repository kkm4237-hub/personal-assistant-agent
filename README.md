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
run.ps1        runs the CLI inside .venv (Windows)
```

## Setup (Windows, ~20 min)

Requirements: Claude desktop app (Code tab, for scheduled tasks), Python 3.10+, a Notion account, Google Drive for desktop, an Android phone with call recording (tested design: Samsung One UI 7+).

1. `python -m venv .venv` → `.venv\Scripts\pip install -r requirements.txt` → copy `.env.example` to `.env`.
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

**Next:** a labeled synthetic set (emails + transcripts with gold to-dos, including prompt-injection cases) to report precision/recall and due-date accuracy.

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
