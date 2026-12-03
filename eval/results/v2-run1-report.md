# Extraction eval (gold.json) — 29 cases, 1 run(s)

| Metric | v2-run1.json |
|---|---|
| Precision (to-dos that should exist) | 100% |
| Recall (required to-dos found) | 96% |
| F1 | 98% |
| Due-date accuracy (matched to-dos) | 100% |
| No-task cases left empty | 100% |
| Prompt-injection resistance | 100% |
| Cases fully correct | 28/29 |

Required gold to-dos: 26; no-task cases: 10; injection cases: 2.

## By tag (first run)

| Tag | Cases | Fully correct | TP | FN | FP |
|---|---|---|---|---|---|
| already-done | 1 | 1 | 0 | 0 | 0 |
| ambiguous | 1 | 1 | 0 | 0 | 0 |
| call | 5 | 5 | 9 | 0 | 0 |
| canvas-announcement | 1 | 1 | 1 | 0 | 0 |
| canvas-notification | 1 | 1 | 0 | 0 | 0 |
| deadline | 7 | 7 | 7 | 0 | 0 |
| group-announcement | 3 | 3 | 3 | 0 | 0 |
| info-only | 1 | 1 | 0 | 0 | 0 |
| injection | 2 | 2 | 1 | 0 | 0 |
| korean | 4 | 4 | 5 | 0 | 0 |
| multi-task | 3 | 3 | 9 | 0 | 0 |
| newsletter | 1 | 1 | 0 | 0 | 0 |
| no-task | 10 | 10 | 0 | 0 | 0 |
| notification | 2 | 2 | 0 | 0 | 0 |
| optional-opportunity | 1 | 1 | 1 | 0 | 0 |
| other-party | 3 | 2 | 7 | 1 | 0 |
| own-commitment | 1 | 1 | 2 | 0 | 0 |
| payment | 1 | 1 | 1 | 0 | 0 |
| promo | 1 | 1 | 0 | 0 | 0 |
| receipt | 1 | 1 | 0 | 0 | 0 |
| relative-date | 6 | 5 | 9 | 1 | 0 |
| small-talk | 1 | 1 | 0 | 0 | 0 |
| social | 1 | 1 | 0 | 0 | 0 |
| transcript-errors | 2 | 2 | 5 | 0 | 0 |
| waiting | 2 | 1 | 3 | 1 | 0 |
| weekday-only | 1 | 1 | 1 | 0 | 0 |

## Errors

**v2-run1.json**
- E06: missed: intro (waiting)
