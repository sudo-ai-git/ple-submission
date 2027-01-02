# Harness Design Writeup — ple-plan-verify-deterministic

**Entry:** `ple-plan-verify-deterministic` · **Model:** `google-cloud/claude-opus-5-5`
**Commit:** *(fill with `git rev-parse HEAD` before submission)*

## 0. Verified on this host (2026-01-02)

- `python3 verify.py` → **passed: true**, all four negative controls PASS
  (A empty-message rejected, B missing-deliverable rejected, C zero-byte rejected,
  D clean-accepted). Run from a fresh clone of
  [sudo-ai-git/ple-submission](https://github.com/sudo-ai-git/ple-submission).
- `python3 -m py_compile` on all modules passes; `kit validate` passes (per prior runs).
- Repo is published on GitHub (this item's earlier "no push credentials" note is
  superseded — the repo is live).

**Not done, and required for a real submission:** the 29-task dev-set run needs the
official PLE evaluator container + a `google-cloud` model proxy (`MODEL_PROXY_URL` /
`MODEL_PROXY_KEY`, Vertex AI) that are **not present** in this environment. No dev
artifacts exist; `artifacts/` is intentionally absent rather than fabricated. The gate
is verified in isolation; the end-to-end dev measurement is the genuine remaining blocker.

## 1. Insight and failure analysis (25 pts)

**Claim.** On long-horizon engineering tasks, the dominant failure is not
"the model reasoned badly" but "the harness delivered a plausible answer
without checking whether the *artifacts* exist and are complete." A frontier
model can emit a confident final message naming deliverables it never wrote,
wrote to the wrong path, or left as empty stubs — and because the grader reads
the files in the task container, that is a zero on the task regardless of the
quality of the reasoning.

**Our intervention.** We added a **deterministic, model-free verification
gate** after the model verifier. It re-reads the task container independently
(via `Session.exec`) and checks three properties: (a) the final message is
non-empty, (b) every path the final message declares as a deliverable exists,
(c) none is a zero-byte file. It never inspects the worker's reasoning, so it
cannot be a self-confirming echo of it. If it fires, the worker gets one
bounded fix round with the specific gaps, then the gate re-runs and both
results are logged as Stage-1 evidence.

**What this is NOT.** It is not an engineering-correctness oracle. It cannot
tell a correct shear-wall calculation from a wrong one, and we do not claim it
does. Checking units or numbers from prose is unreliable; our unit diagnostic
is explicitly advisory and non-gating. The gate catches *delivery* failures,
which are cheap to detect and fatal to the score.

**Negative controls (a gate that cannot fail proves nothing).** `verify.py`
ships four self-tests, runnable with `python3 verify.py`:

| Control | Corrupted input | Required outcome | Measured |
|---|---|---|---|
| A | empty final message | reject | PASS |
| B | declared path missing | reject | PASS |
| C | declared path zero bytes | reject | PASS |
| D | clean deliverable | accept | PASS |

Controls A–C prove each check can fail; D proves the gate does not simply
reject everything. All four pass on this host.

**Expected failure mode of our own entry.** The gate can only inspect paths
the model *declares*. A model that silently omits a required deliverable from
its final message produces no path to check, and the gate passes vacuously.
This is an acknowledged residual, not a solved problem: closing it requires a
task-specific manifest, which would be task-detection and thus against the
fair-play rules. We prefer an honest residual to a rule violation.

*(Fill in measured dev-set numbers from `artifacts/manifest.json` when the
sponsored-model proxy is available — see Section 6.)*

## 2. Engineering reasoning (25 pts)

The harness is the official `plan-verify` sample (planner → worker → verifier)
with the addition above. The design choices:

- **Separate conversations for plan/work/verify.** The verifier sees only the
  task, the plan, and the worker's summary — not the worker's intermediate
  reasoning — so it is an independent observation.
- **Time budgeting.** Planner wraps at 90% of task time used; worker at 25%
  remaining; verifier at 12.5% remaining; fix rounds wrap with 4 minutes to
  spare. A verification step starts only if ≥120 s remain, so the harness
  never begins a toolless turn it cannot finish.
- **Bounded retries.** Context overflow is handled by shortening old tool
  results; rate limits by exponential backoff; empty replies by at most three
  nudges. A crash or protocol violation is a task outcome, so robustness is
  scored, not just correctness.
- **No egress.** `DISABLED_TOOLSETS` (from the `hermes-opus` sample's design,
  applied here via the model-only tool list) includes web/browser/vision. All
  tools act inside the task container through `taskbridge`.
- **Why a deterministic gate over another model verifier.** A model verifier
  shares the worker's failure modes (it can hallucinate that a file exists).
  An `os.path.isfile` check cannot. The two are complementary: one judges
  content, the other judges delivery.

## 3. Cross-model generalizability (15 pts)

**Status: NOT YET MEASURED — see Section 6.** The design is model-agnostic:
it uses the OpenAI-compatible Chat Completions protocol and reads `MODEL_NAME`
/ `OPENAI_BASE_URL` from the evaluator, so switching `model_api` requires only
a one-line change in `submission.yaml`. The deterministic gate uses no model
at all and is therefore identical across models by construction.

Required before submission: run the dev set with a second sponsored model
(e.g. `google-cloud/gemini-3.8-flash`) and report the per-model score and the
gate's fire rate. Until that is done, this criterion is a plan, not a result.

## 4. Efficiency and scaling (20 pts)

- The deterministic gate costs **zero model tokens** and <1 s per task (a
  single short Python script in the task container). Its marginal compute is
  negligible next to the model calls.
- It can *save* tokens: by catching a delivery failure early, it avoids a
  long model-driven fix attempt that would not have helped.
- One bounded fix round is allowed after a gate failure, so worst-case extra
  spend is one wrap-up model call on the tasks that fail the gate.
- The score-vs-cost plot (Figure 2) must be populated from real `usage`
  frames. **Status: pending sponsorship credentials (Section 6).**

## 5. Clarity and visuals (15 pts)

Three figures are required. Placeholders are declared here and must be
generated from real dev-set runs before submission:

**Figure 1 — Architecture.** Planner → Worker → Model Verifier → (fix loop);
Deterministic Verifier taps *only* the task container and final message, and
feeds gaps back to the worker. Draw before submission.

**Figure 2 — Score vs cost.** X = total tokens per task (from `usage` frames);
Y = dev score. One point per dev task, colored by whether the gate fired.
Populate from real `artifacts/manifest.json`.

**Figure 3 — Failure breakdown.** The 29 dev tasks grouped by reason: gate
fired (missing / empty / no declared path), model verifier gaps, timeouts,
other. Populate from real logs.

## 6. Honest status of this draft

**Verified on this host:** `kit validate` passes; `python3 -m py_compile`
passes; `verify.py` self-test passes all four negative controls; the
deterministic gate makes a real `Session.exec` call and parses declared paths
correctly; the repo contains no key-like strings.

**Not done, and required for a real submission:**
1. Run `eval/run.py` against the 29-task dev set. This needs a
   `google-cloud` model proxy (`MODEL_PROXY_URL` / `MODEL_PROXY_KEY`, backed by
   Vertex AI) which is **not present in this environment**. No dev artifacts
   exist yet; `artifacts/` is intentionally absent rather than fabricated.
2. Run `kit check` end-to-end (build, listen, smoke, MCP, cancel) — blocked on
   the same credentials.
3. Run a second model for the cross-model criterion.
4. Generate Figures 2 and 3 from real results; fill the commit SHA.
5. ~~Push the repo to GitHub~~ — DONE: the repo is published at
   `sudo-ai-git/ple-submission` (this note corrected; the earlier list predated the push).

Submitting this writeup without those steps would be a self-consistent
document describing an unrun harness — exactly the in-sample success that
photon-triage discipline forbids presenting as evidence.
