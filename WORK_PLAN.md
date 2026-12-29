# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR. It may lag live labels until the next one merges. The generated stamp dates the snapshot.

<!-- Maintained automatically by the Guide triage agent. -->
<!-- guide:plan-body:start -->
_Generated: 2026-12-29T19:58:38Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#12**: spec: ratify the rows left proposed by DR-0001 once circuit results exist *(held)*
- **#16**: sim: qualify a transient method that meets the halved-step and settled-value rules
- **#19**: sim: run the large-signal PVT and standby campaign (spec run 2) *(held)*
- **#20**: sim: run the 200-draw mismatch campaign (spec run 3) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#16**: sim: qualify a transient method that meets the halved-step and settled-value rules

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#24**: sim: paired-step periodic orbit of N and H (record 2026-12-29-03, partial #16)

## Proposed

Issues carrying `loom:curated`.

- **#12**: spec: ratify the rows left proposed by DR-0001 once circuit results exist *(curated)* *(held)*
- **#16**: sim: qualify a transient method that meets the halved-step and settled-value rules *(curated)*
- **#18**: sim: run the ten seeded high-ESR transients to finish spec run 1 *(curated)* *(held)*
- **#19**: sim: run the large-signal PVT and standby campaign (spec run 2) *(curated)* *(held)*
- **#20**: sim: run the 200-draw mismatch campaign (spec run 3) *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#8**: Share the simulation grid verdict between disposable and recorded runs *(hermit)*
- **#13**: Reuse one ngspice batch launcher and error check *(hermit)*
- **#25**: Share Pierce fleet request generation across campaign commands *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 0 |
| Important | 4 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 0 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 5 |
| Architect / Hermit proposals | 3 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
