# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR. It may lag live labels until the next one merges. The generated stamp dates the snapshot.

<!-- Maintained automatically by the Guide triage agent. -->
<!-- guide:plan-body:start -->
_Generated: 2026-12-31T00:00:42Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#19**: sim: run the large-signal PVT and standby campaign (spec run 2)

## Important

`loom:important`; taken before unlabelled work.

- **#12**: spec: ratify the rows left proposed by DR-0001 once circuit results exist *(held)*
- **#20**: sim: run the 200-draw mismatch campaign (spec run 3) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

_None._

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

## Proposed

Issues carrying `loom:curated`.

- **#12**: spec: ratify the rows left proposed by DR-0001 once circuit results exist *(curated)* *(held)*
- **#19**: sim: run the large-signal PVT and standby campaign (spec run 2) *(curated)*
- **#20**: sim: run the 200-draw mismatch campaign (spec run 3) *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#33**: Remove four unused helpers from the simulation harness *(hermit)* *(held)*
- **#39**: Extract Pierce transient cycle measurements once *(hermit)*
- **#45**: Read Pierce fleet reports once during collection *(hermit)*
- **#46**: Bound high-ESR peak searches by timestamp *(hermit)*
- **#49**: Remove the unused standalone active-stage AC port builder *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 0 |
| Held, no other bucket | 0 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 3 |
| Architect / Hermit proposals | 5 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
