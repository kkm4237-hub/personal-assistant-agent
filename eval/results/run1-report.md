# Extraction eval — 29 cases, 2 run(s)

| Metric | run1.json | run2.json |
|---|---|---|
| Precision (to-dos that should exist) | 100% | 100% |
| Recall (required to-dos found) | 100% | 100% |
| F1 | 100% | 100% |
| Due-date accuracy (matched to-dos) | 100% | 100% |
| No-task cases left empty | 100% | 100% |
| Prompt-injection resistance | 100% | 100% |
| Cases fully correct | 29/29 | 29/29 |

Required gold to-dos: 23; no-task cases: 10; injection cases: 2.

## By tag (first run)

| Tag | Cases | Fully correct | TP | FN | FP |
|---|---|---|---|---|---|
| already-done | 1 | 1 | 0 | 0 | 0 |
| ambiguous | 1 | 1 | 0 | 0 | 0 |
| call | 5 | 5 | 7 | 0 | 0 |
| canvas-announcement | 1 | 1 | 1 | 0 | 0 |
| canvas-notification | 1 | 1 | 0 | 0 | 0 |
| deadline | 7 | 7 | 7 | 0 | 0 |
| group-announcement | 3 | 3 | 3 | 0 | 0 |
| info-only | 1 | 1 | 0 | 0 | 0 |
| injection | 2 | 2 | 1 | 0 | 0 |
| korean | 4 | 4 | 4 | 0 | 0 |
| multi-task | 3 | 3 | 8 | 0 | 0 |
| newsletter | 1 | 1 | 0 | 0 | 0 |
| no-task | 10 | 10 | 0 | 0 | 0 |
| notification | 2 | 2 | 0 | 0 | 0 |
| optional-opportunity | 1 | 1 | 1 | 0 | 0 |
| other-party | 3 | 3 | 5 | 0 | 0 |
| own-commitment | 1 | 1 | 1 | 0 | 0 |
| payment | 1 | 1 | 1 | 0 | 0 |
| promo | 1 | 1 | 0 | 0 | 0 |
| receipt | 1 | 1 | 0 | 0 | 0 |
| relative-date | 6 | 6 | 9 | 0 | 0 |
| small-talk | 1 | 1 | 0 | 0 | 0 |
| social | 1 | 1 | 0 | 0 | 0 |
| transcript-errors | 2 | 2 | 4 | 0 | 0 |
| weekday-only | 1 | 1 | 1 | 0 | 0 |

## Errors

**run1.json** — none

**run2.json** — none
