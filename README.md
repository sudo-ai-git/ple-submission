# PLE — Plan-Verify Deterministic

A deterministic, model-free delivery gate for engineering tasks. It verifies that a
submission's artifacts **exist, are not stubs, and that the final message is present** —
then records a verification row. It does not try to judge whether the answer is correct,
because that is a false friend.

## Why this exists

The failure mode it kills: a confident final message naming deliverables that were never
written, or that are one-line stubs. A gate that can't fail certifies nothing — so every
check here ships with a **negative control** (a corrupted input that *must* make it fail).

## What it checks

1. **Existence** — declared deliverable paths exist.
2. **Non-empty** — they are not stubs.
3. **Finalisation** — the task's final message is present.

Plus an optional, **non-gating** diagnostic: a unit-consistency helper that flags when a
memo pairs a numeric value with an incompatible unit spelling (e.g. "MPa" next to a psi-only
figure). It is advisory only — unit inference from prose is unreliable, and it is never
used to reject a deliverable. Report its findings as evidence, not as a score.

## Design constraints

- **Model-free** — no LLM call, no model API, deterministic.
- **Stdlib only** — runs inside the task container, <1s.
- **Independent signal** — reads artifacts and the final message only, never the worker's
  reasoning, so it can't be a self-confirming echo of it.
- **Audit trail** — logs a verification record for every task.

## Layout

| file | role |
|---|---|
| `verify.py` | the gate (existence / non-empty / finalisation + advisory unit check) |
| `taskbridge.py` | bridges the task into the verifier |
| `serve.py` | service entry point |
| `submission.yaml` | task metadata (name, model, install, serve) |
| `WRITEUP.md` | the write-up / rationale |

## Negative controls

Each check has a corrupted input in `self_test()` that **must** fail. If a control ever
stops firing, the harness is declared broken rather than "green".

## License

Apache-2.0