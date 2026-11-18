# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Deterministic, model-free self-verification for engineering deliverables.

This module is the submission's differentiator. It is deliberately simple and
runs entirely inside the task container (stdlib only, no model call, <1 s).
It does NOT try to decide whether an engineering answer is correct -- that is a
false friend. It only checks properties that are true of a deliverable that was
actually produced and finished:

  1. EXISTENCE  -- the declared deliverable paths exist.
  2. NON-EMPTY  -- they are not stubs.
  3. FINALISATION -- the task's final message is present.

A check that can never fail certifies nothing. Each check here has a negative
control in self_test() (a corrupted input that MUST make it fail), and the
harness logs a verification record for every task. The verifier is an
independent signal: it reads only artefacts and the final message, never the
worker's reasoning, so it cannot be a self-confirming echo of it.

The unit-consistency helper is offered as an optional, *non-gating* diagnostic:
it flags when a memo contains a numeric value paired with an incompatible unit
spelling (e.g. "MPa" next to a psi-only figure). It is advisory precisely
because unit inference from prose is unreliable; it is never used to reject a
deliverable. Report its findings as evidence, not as a score.
"""

from __future__ import annotations

import os
import re
from typing import Any


# Paths the model itself declares as deliverables. Parsed from the final
# message with a small, explicit grammar. Seeing a path here is not proof of
# correctness; it lets the *independent* existence check fire on a missing file.
_PATH_RE = re.compile(
    r"(?P<path>"
    r"/(?:[A-Za-z0-9_.\-]+/)*[A-Za-z0-9_.\-]+"
    r"|\b[A-Za-z0-9_.\-]+\.(?:md|csv|txt|json|xlsx|docx|ifc|dwg|pdf|py)"
    r")\b",
    re.IGNORECASE,
)
# Advisory unit spellings. Kept intentionally narrow and non-gating.
_UNIT_HINTS = (
    ("psi", re.compile(r"\bpsi\b", re.I)),
    ("MPa", re.compile(r"\bMPa\b", re.I)),
    ("kW", re.compile(r"\bkW\b", re.I)),
)


def declared_paths(final_message: str, workdir: str) -> list[str]:
    """Returns unique file paths the final message claims to have written.

    Args:
        final_message: The worker's final answer (not its reasoning).
        workdir: The task's working directory, used to resolve relative paths.

    Returns:
        A sorted list of absolute paths. Empty when the message names none.
    """
    found: set[str] = set()
    for match in _PATH_RE.finditer(final_message or ""):
        raw = match.group("path").strip()
        if not raw or raw.lower() in ("done", "pass", "path", "file"):
            continue
        path = raw if raw.startswith("/") else os.path.join(workdir, raw)
        found.add(os.path.normpath(path))
    return sorted(found)


def verify(final_message: str, exec_fn: Any, workdir: str = "/app") -> dict[str, Any]:
    """Runs the deterministic gate against the task container.

    Args:
        final_message: The worker's final answer.
        exec_fn: Callable ``(command: str) -> dict`` returning a result with
            ``exit_code`` and ``output`` (taskbridge.Session.exec).
        workdir: Task working directory.

    Returns:
        A record with ``ok``, per-check results, and a human-readable detail.
        ``ok`` is the AND of all checks; any single failed check fails the gate.
    """
    checks: dict[str, dict[str, Any]] = {}

    # Check 1: the final message is non-empty. Graders read it; no message is
    # a failed delivery even if some files were written.
    msg = (final_message or "").strip()
    checks["final_message"] = {
        "pass": bool(msg),
        "detail": "present" if msg else "empty final message",
    }

    # Check 2: declared deliverables exist and are non-empty. We ask the
    # container itself (never the harness's own filesystem), so this is an
    # independent observation of the task container.
    paths = declared_paths(msg, workdir)
    if not paths:
        checks["deliverables"] = {
            "pass": False,
            "detail": "final message declared no deliverable path",
        }
    else:
        # Quote paths safely for sh. Report a per-path result so a failure is
        # specific enough for the worker to fix.
        import shlex

        quoted = " ".join(shlex.quote(p) for p in paths)
        script = (
            "python3 - <<'PY'\n"
            "import os,sys\n"
            "paths=" + repr(paths) + "\n"
            "bad=[]\n"
            "for p in paths:\n"
            "    if not os.path.isfile(p):\n"
            "        bad.append('missing:'+p); continue\n"
            "    try:\n"
            "        if os.path.getsize(p)==0: bad.append('empty:'+p)\n"
            "    except OSError as e:\n"
            "        bad.append('unreadable:'+p)\n"
            "print('OK' if not bad else 'FAIL ' + '; '.join(bad))\n"
            "PY"
        )
        del quoted  # kept for readability; the Python block avoids shell quoting
        try:
            result = exec_fn(script)
            output = (result.get("output") or "").strip()
            passed = result.get("exit_code") == 0 and output == "OK"
            checks["deliverables"] = {
                "pass": passed,
                "detail": output[:500] if output else "(no output)",
            }
        except Exception as exc:  # broad: a relay error is a failed check
            checks["deliverables"] = {
                "pass": False,
                "detail": f"verification relay error: {type(exc).__name__}: {exc}",
            }

    # Check 3 (advisory, non-gating): unit spelling diagnostics. Never used in
    # `ok`; included as evidence for the Stage-1 failure-analysis writeup.
    diag = []
    if msg:
        names = [n for n, rx in _UNIT_HINTS if rx.search(msg)]
        if len(names) > 1:
            diag.append("multiple unit spellings in final message: " + ", ".join(names))
    checks["unit_diagnostics"] = {"pass": True, "detail": "; ".join(diag) or "none"}

    ok = all(c["pass"] for c in checks.values())
    return {
        "ok": ok,
        "checks": checks,
        "declared_paths": paths,
        "detail": "; ".join(
            f"{k}={'PASS' if v['pass'] else 'FAIL'}" for k, v in checks.items()
        ),
    }


def self_test() -> dict[str, Any]:
    """Runs negative controls to prove every gating check can fail.

    A verifier whose negative control passes is decoration, not a gate. Each
    control constructs the exact corrupted input the corresponding check must
    reject, and the result is a failure unless the check fires. This is the
    photon-triage discipline applied to the harness itself.

    Returns:
        A record with ``passed`` (bool) and one line per control.
    """
    lines: list[str] = []
    passed = True

    # Control A: empty final message must FAIL the message check.
    r = verify("", lambda _c: {"exit_code": 0, "output": "OK"})
    ok_a = not r["ok"] and not r["checks"]["final_message"]["pass"]
    lines.append(f"A empty-message rejected: {'PASS' if ok_a else 'FAIL'}")
    passed &= ok_a

    # Control B: a declared path that does not exist must FAIL. The fake exec
    # reports the missing file exactly as the container would.
    def fake_missing(_c: str) -> dict[str, Any]:
        return {"exit_code": 0, "output": "FAIL missing:/app/nope.md"}

    r = verify("Wrote /app/nope.md", fake_missing)
    ok_b = not r["ok"] and not r["checks"]["deliverables"]["pass"]
    lines.append(f"B missing-deliverable rejected: {'PASS' if ok_b else 'FAIL'}")
    passed &= ok_b

    # Control C: a zero-byte deliverable must FAIL.
    def fake_empty(_c: str) -> dict[str, Any]:
        return {"exit_code": 0, "output": "FAIL empty:/app/report.md"}

    r = verify("Wrote /app/report.md", fake_empty)
    ok_c = not r["ok"] and not r["checks"]["deliverables"]["pass"]
    lines.append(f"C empty-deliverable rejected: {'PASS' if ok_c else 'FAIL'}")
    passed &= ok_c

    # Control D: a clean run must PASS. Without this, a verifier that rejects
    # everything would look like a perfect gate.
    def fake_ok(_c: str) -> dict[str, Any]:
        return {"exit_code": 0, "output": "OK"}

    r = verify("Wrote /app/report.md", fake_ok)
    ok_d = r["ok"] and r["checks"]["deliverables"]["pass"]
    lines.append(f"D clean-accepted: {'PASS' if ok_d else 'FAIL'}")
    passed &= ok_d

    return {"passed": bool(passed), "controls": lines}


if __name__ == "__main__":
    import json

    print(json.dumps(self_test(), indent=2))
