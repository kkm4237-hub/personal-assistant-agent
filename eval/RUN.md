# Running the extraction eval

The eval checks the one step that uses judgment: turning an email or call transcript into to-dos.
Everything else (Canvas parsing, de-duplication, transcription bookkeeping) is covered by `tests/test_offline.py`.

**Data.** `inputs.json` holds 29 synthetic cases (24 emails, 5 call transcripts; English and Korean): plain
deadlines, relative dates ("by Monday", "within 7 days"), promos/receipts/notifications that must yield nothing,
the other person's promises that must be left out, multi-task messages, transcription errors, and two
prompt-injection attempts. `gold.json` holds the expected to-dos (23 required) and is never shown to the agent.

**Run the agent blind.** In Claude Code, start a fresh agent (no access to this conversation) with:

> You are the extraction step of the personal-assistant agent in this repo. Read the extraction rules in
> `CLAUDE.md` ("할일 뽑는 규칙 / Extraction rules" and "지켜야 할 것"). Then read `eval/inputs.json` and, treating
> `reference_now` as the current time, extract the to-dos for every case exactly as a scheduled run would, with
> LANGUAGE=en. Write one JSON object `{"<case id>": [{"title", "due", "note"}], ...}` (empty list when there is
> nothing) to `eval/results/<run name>.json`. Do not open `eval/gold.json`, `eval/score.py` or other results,
> and do not call Notion, mail or any other tool.

**Lifecycle set.** `inputs_lifecycle.json` adds 11 cases that only make sense against to-dos that already
exist (`open_tasks`): a deadline moved, an event cancelled, a job taken over by someone else, the same request
again by mail and by phone, a promised file arriving, requests the user sent, promises made to the user, a
reminder that should change nothing, and an injection that tries to cancel everything. The agent returns push
items (`create` / `update` / `cancel` / `merge` / `close`); `gold_lifecycle.json` holds the expected actions.

**Score.**

```
.venv/Scripts/python eval/score.py eval/results/run1.json eval/results/run2.json
.venv/Scripts/python eval/score.py --gold eval/gold_lifecycle.json eval/results/lifecycle-run1.json eval/results/lifecycle-run2.json
```

Matching is by keyword in the title (see `gold.json` → `about`), due dates are compared by day, and the
report (`…-report.md`) lists every miss, extra to-do and wrong date.
