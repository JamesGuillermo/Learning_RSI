# Evaluator Execution Threat Model & Platform Matrix

- **Status:** Accepted (Ratified by Human — Plan 2, Phase `2.1`)
- **Date:** 2026-12-12
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Plan 2, Phases `2.1`–`2.4`)
- **ADR Reference:** `docs/adr/0001-trust-boundary.md` (§2.1 OS & Sandbox Execution Policy, §2.3 Near-Zero Core Dependencies & License Gate)
- **Scope:** All evaluator invocations routed through `crsi_kit/loop_runner.py` (`run_evaluator`) and `crsi_kit/loop_cli.py` (`snapshot`, `evaluate`, `worktree start`, `worktree evaluate`, `baseline`).

---

## 1. Purpose & Design Principle

`crsi-kit` executes external evaluator commands against candidate code edited by autonomous coding agents. Verification is only trustworthy if the execution boundary is **honest about what the host OS actually isolates** and **fails closed** whenever a requested isolation guarantee cannot be enforced.

This document locks down:

1. What inputs are trusted vs. untrusted.
2. What a compromised candidate patch, dependency, or evaluator can attempt (attacker capabilities).
3. The exact execution modes (`host-argv` (unsandboxed) default, `--sandbox`, `--trusted-exec`) and the **zero silent downgrade** rule.
4. The **Platform Isolation Matrix** and approved V1 backend choice (Linux `bubblewrap` / `bwrap` vs. honest Windows `--trusted-exec` with Win32 Job Objects).
5. The concrete interface and adversarial-test handoff for Phases `2.2`–`2.4`.

---

## 2. Current Execution Baseline (Pre-Plan 2 Audit)

From the read-only trace of `crsi_kit/loop_runner.py` (`run_evaluator()`, lines 101–234) and `crsi_kit/loop_cli.py`:

| Control | Current Behavior (v0.9.x baseline) | Gap Addressed by Plan 2 |
| --- | --- | --- |
| Subprocess invocation | `subprocess.Popen(eval_cmd, shell=True, ...)` | Eliminates implicit `shell=True` by default (`argv` parsing); shell-dependent commands require explicit `--trusted-exec`. |
| Environment variables | Full `os.environ.copy()` + `CI=true`, `PYTHONDONTWRITEBYTECODE=1` | Exposes host API keys, cloud tokens, `CRSI_HOME`, and `CRSI_CONTROLLER_DIR`. Sandbox mode must clear & allowlist env. |
| Filesystem boundary | None (full host user permissions) | Candidate/evaluator can read/write outside `<cwd>`, including `$HOME/.crsi`. Linux `bwrap` binds only `<cwd>` RW. |
| Network egress | Unrestricted | Linux `bwrap --unshare-all` removes network namespace. |
| Process-tree timeout | POSIX `start_new_session=True` + `os.killpg(..., SIGKILL)`; Windows Win32 Job Object (`CreateJobObjectW` + `AssignProcessToJobObject` post-spawn + `TerminateJobObject`) | Job Object assignment failure currently degrades silently to `proc.kill()`; post-spawn assignment has a small race window. |
| Output capture | Unbounded `tempfile.TemporaryFile` read fully into RAM via `out_f.read()` | Vulnerable to stdout/stderr flood causing RAM/disk exhaustion. Must enforce hard byte caps. |
| Mode visibility | No `--sandbox` or `--trusted-exec` flag; no execution-mode banner | CLI output, JSON status, and event logs must explicitly record execution mode and active OS guarantees. |

---

## 3. Trust Boundary: Trusted vs. Untrusted Inputs

### 3.1 Trusted Inputs (Operator-Controlled)

- **Operator CLI invocation & flags:** Subcommand, `--sandbox` / `--trusted-exec`, `--timeout`, `--fast-timeout`, `--controller-dir`, `--verify-against-head-tests`.
- **Off-workspace controller state:** `$CRSI_CONTROLLER_DIR` (default `$HOME/.crsi`), including HMAC keys, controller backup copies, and worktree ownership metadata. Must never be writable (and in sandbox mode, never readable) by the evaluator process.
- **Immutable HEAD test overlay:** When `--verify-against-head-tests` is used in `worktree evaluate`, `eval_suite/` and `tests/` copied from verified `HEAD` are trusted over workspace edits.
- **Host OS kernel & verified sandbox binary:** On Linux, the `bwrap` binary resolved from trusted system `PATH` and kernel user-namespace enforcement.

### 3.2 Untrusted or Semi-Trusted Inputs

- **Candidate code in workspace / worktree:** Any source file edited by an autonomous agent (or pulled from an untrusted branch) is imported/executed during tests.
- **Project dependencies & build scripts:** Third-party packages, `conftest.py`, `setup.py`, `package.json` scripts, or test fixtures inside `<cwd>`.
- **Repo-local `[tool.crsi]` config in `pyproject.toml`:** In an unreviewed repository, `eval_cmd` / `fast_eval_cmd` from `[tool.crsi]` is repo-controlled and MUST NOT be executed through an implicit host shell (`shell=True`).
- **Evaluator stdout/stderr:** Untrusted byte streams subject to output caps and strict `crsi.eval.v1` JSON validation (Plan 1).

---

## 4. Attacker Capabilities & Threat Catalog

Assume an attacker (or a buggy/prompt-injected autonomous agent) controls candidate code inside `<cwd>` and/or can influence repo-local test execution. The attacker can execute arbitrary Python/binary code with the privileges of the evaluator process.

| ID | Threat | Attack Vector | Impact if Unmitigated | Target Mitigation | Phase 2.4 Fixture |
| --- | --- | --- | --- | --- | --- |
| **T1** | **Env-secret exfiltration** | Reading `os.environ` (`OPENAI_API_KEY`, `AWS_*`, `GITHUB_TOKEN`, `CRSI_HOME`, etc.) | Credential theft or memory-store discovery | Linux `bwrap`: `--clearenv` + minimal allowlist. Windows/Trusted: explicit warning; no false claim of env isolation unless scrubbed. | Env-secret read test |
| **T2** | **Out-of-workspace FS read/write** | Reading `$HOME/.ssh`, `$HOME/.crsi`, sibling repos, or tampering with backups/ledger outside `<cwd>` | Secret leakage or tampering with CRSI rollback/controller state | Linux `bwrap`: `--tmpfs /`, minimal RO system binds, single RW `--bind <cwd> <cwd>`. Windows: explicit non-guarantee under `--trusted-exec`; `--sandbox` fails closed. | Outside-workspace read/write test |
| **T3** | **Network egress** | Opening TCP/UDP sockets or HTTP requests during evaluation | Exfiltrating workspace data/secrets or pulling remote payloads | Linux `bwrap`: `--unshare-all` (no `--share-net`; loopback-only isolated netns). Windows: explicit non-guarantee under `--trusted-exec`; `--sandbox` fails closed. | Network egress attempt test |
| **T4** | **Child-process escape / orphan persistence** | Forking a detached/background daemon (`setsid`, double-fork, or detached Windows child) that outlives timeout | Persistent background execution or resource drain after evaluator exits | Linux `bwrap`: `--unshare-pid` + `--die-with-parent` + process-group `SIGKILL`. Windows: Win32 Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) + `TerminateJobObject`. | Child-process escape test |
| **T5** | **Stdout / stderr flood** | Emitting tens/hundreds of MB to stdout/stderr | Memory exhaustion (OOM) or disk-fill DoS | Hard byte cap on captured stdout and stderr across all platforms (`MAX_EVAL_OUTPUT_BYTES`), truncating cleanly and failing closed if JSON payload is invalidated. | Stdout flood test |
| **T6** | **Implicit shell injection** | Shell metacharacters (`;`, `&&`, `\|`, `$(...)`, backticks, redirects) in `eval_cmd` or config strings | Arbitrary command chaining outside intended evaluator executable | Default `host-argv` (unsandboxed) execution uses `argv` (`shlex.split` / platform-safe tokenization with `shell=False`). Shell metacharacters are rejected unless explicit `--trusted-exec` (with shell opt-in) is passed. | Policy rejection unit test + timeout test |

### Out-of-Scope Threats (Explicitly Documented)

- **Kernel exploits / container escapes** against Linux user namespaces or `bwrap`.
- **Compromised host OS or malicious operator CLI flags** (if the operator runs a malicious `--eval-cmd` with `--trusted-exec`, the host executes it as instructed).
- **Side-channel attacks** (CPU timing, Spectre/Meltdown).
- **Malicious mutations inside `<cwd>` itself** during a run (mitigated separately by `crsi-run` snapshot rollback, Git worktree isolation, and immutable HEAD test overlays, not by the OS sandbox).

---

## 5. Execution Modes & Fail-Closed Rules

Plan 2 introduces explicit, mutually exclusive execution policies with **zero silent downgrade**:

| Mode | How Selected | `shell=True` Allowed? | OS FS/Net Isolation | Behavior When Isolation Unavailable | Visibility Requirement |
| --- | --- | --- | --- | --- | --- |
| **`host-argv` (unsandboxed)** _(Default)_ | Default when neither `--sandbox` nor `--trusted-exec` is passed (for `shell=False` commands) | **No** (`shell=False`) | **None** (host user privileges; timeout + process-tree + output cap only) | Rejects shell metacharacters (pipes, `&&`, `;`, subshells) with clear remediation message pointing to `argv` form or explicit `--trusted-exec`. | Mandatory visible `"NO FS/net isolation"` banner in stderr/CLI output, JSON status, and event log. |
| **Sandboxed (`--sandbox`)** | Explicit `--sandbox` flag (or `[tool.crsi]` `execution_mode = "sandbox"`) | **No** (`shell=False`) | **Required** (Linux `bwrap` only in V1) | **FAIL CLOSED** immediately (exit nonzero / Rejected verdict, zero subprocess execution). **Never** silently falls back to `host-argv` or `--trusted-exec`. | Emits `execution_mode=sandbox`, `backend=bwrap`, active guarantees. |
| **Trusted (`--trusted-exec`)** | Explicit `--trusted-exec` CLI flag (required for any `shell=True` command, or when explicitly opting into unsandboxed execution in strict mode) | Only when command requires shell syntax (or explicit shell opt-in); still prefers `argv` when possible | **None** (host user privileges; timeout + process-tree + output cap only) | N/A (operator explicitly accepted host-level execution). | Mandatory visible warning in stderr/CLI output, JSON result, and event log stating **NO filesystem or network isolation**. |

### Non-Negotiable Policy Invariants

1. **No Implicit `shell=True`:** `run_evaluator()` MUST NOT invoke `shell=True` by default; `host-argv` (unsandboxed) executes `shell=False` only, and any `shell=True` command requires explicit `--trusted-exec`.
2. **No Silent Downgrade:** If `--sandbox` is requested on Windows, macOS, or a Linux host where `bwrap` or unprivileged user namespaces are unavailable, `crsi-kit` MUST fail closed with an explicit diagnostic reason and NEVER downgrade to `host-argv` or `--trusted-exec`.
3. **Repo-Config Precedence (Tighten-Only):** Repo-local `[tool.crsi]` configuration in `pyproject.toml` may **only tighten** execution policy (e.g., setting `execution_mode = "sandbox"`) and can **NEVER** enable `--trusted-exec` or `shell=True`.
4. **Mode Provenance in State & Logs:** Snapshot/worktree session state, CLI output, and structured event logs MUST record `execution_mode`, `sandbox_backend` (or `null`), and `isolation_guarantees` so post-hoc audits never confuse a `host-argv` or `--trusted-exec` run with a sandboxed run.

---

## 6. Platform Isolation Matrix & Approved Backend Choice

### 6.1 Approved V1 Backend Choice

- **Linux:** `bubblewrap` (`bwrap`) — optional OS-level CLI binary (`LGPL-2.1-or-later`, v0.12+ recommended; permitted by ADR 0001 §2.3 for optional OS-level CLI tools; adds **zero** Python runtime dependencies and keeps base `crsi-kit` 100% Python 3.11+ stdlib).
- **Windows:** **No fake OS sandbox in V1.** Enforce process-tree termination, timeout, and output caps via Win32 Job Objects; `host-argv` (unsandboxed) is allowed by default for `shell=False` commands with a mandatory visible `"NO FS/net isolation"` banner, while `--trusted-exec` is explicitly required for any `shell=True` command (or strict-mode opt-in). Any request for `--sandbox` on Windows MUST fail closed.
- **macOS / Other POSIX:** Unverified for OS sandboxing in V1 (`sandbox-exec` is deprecated by Apple). `--sandbox` MUST fail closed; `host-argv` (unsandboxed) and `--trusted-exec` enforce process-group `SIGKILL` on timeout and output caps with mandatory visible `"NO FS/net isolation"` warnings.

### 6.2 Platform Matrix

| Platform | Approved V1 Backend | FS Isolation | Net Isolation | Env Scrubbing | PID / Process-Tree Cleanup | Output Cap & Timeout | `--sandbox` Behavior | `host-argv` (Default) / `--trusted-exec` Behavior |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Linux (with `bwrap` + userns)** | `bubblewrap` (`bwrap`) | **Yes** (`--tmpfs /`, RO system binds, RW `<cwd>` only) | **Yes** (`--unshare-all`, no `--share-net`) | **Yes** (`--clearenv` + allowlist) | **Yes** (`--unshare-pid`, `--die-with-parent`, `SIGKILL` pgid) | **Yes** | Enforces `bwrap` isolation | `host-argv` (`shell=False`) allowed by default with visible `"NO FS/net isolation"` banner; `--trusted-exec` required for `shell=True` (or strict-mode opt-in) |
| **Linux (no `bwrap` or userns blocked)** | None | **No** | **No** | N/A | N/A | N/A | **FAIL CLOSED** (preflight error, zero execution) | `host-argv` (`shell=False`) allowed with visible `"NO FS/net isolation"` banner; `--trusted-exec` required for `shell=True`; process-group `SIGKILL` + output cap |
| **Windows (CI & local)** | None (Win32 Job Objects for process-tree/timeout only) | **No** (honest non-guarantee) | **No** (honest non-guarantee) | **No** (unless opt-in scrubbed) | **Yes** (Win32 Job Object + `TerminateJobObject`) | **Yes** | **FAIL CLOSED** (honest error: Windows Job Objects do not isolate FS/net) | `host-argv` (`shell=False`) allowed by default with mandatory visible `"NO FS/net isolation"` banner; `--trusted-exec` explicitly required for `shell=True` (or strict-mode unsandboxed opt-in) |
| **macOS / Other POSIX** | None in V1 | **No** | **No** | **No** | **Yes** (`start_new_session=True` + `os.killpg`) | **Yes** | **FAIL CLOSED** (no verified V1 backend) | `host-argv` (`shell=False`) allowed with visible `"NO FS/net isolation"` banner; `--trusted-exec` required for `shell=True` |

---

## 7. Linux `bwrap` Specification & Fail-Closed Preflight Checks

When `--sandbox` is requested on Linux, `crsi_kit/sandbox_adapter.py` (Phase 2.3) MUST construct the invocation with the following minimal privilege set:

### 7.1 Required `bwrap` Flags & Mount Layout

```text
bwrap
  --unshare-all            # Unshare user, ipc, pid, net, uts, cgroup namespaces (no --share-net)
  --die-with-parent        # Kernel PR_SET_PDEATHSIG kills sandboxed tree if parent exits
  --new-session            # Prevent TIOCSTI terminal injection into controlling TTY
  --clearenv               # Drop all host environment variables (prevents T1 secret leak)
  --setenv PATH /usr/bin:/bin
  --setenv CI true
  --setenv PYTHONDONTWRITEBYTECODE 1
  --setenv HOME /tmp
  --setenv TMPDIR /tmp
  --tmpfs /                # Empty root filesystem (blocks host root & $HOME visibility)
  --proc /proc             # Scoped /proc for isolated PID namespace
  --dev /dev               # Minimal /dev (null, zero, random, urandom)
  --tmpfs /tmp             # Writable ephemeral /tmp inside sandbox
  --ro-bind /usr /usr      # Read-only system binaries & libraries (only existing paths bound)
  --ro-bind /bin /bin      # (or symlinked /bin -> /usr/bin where applicable)
  --ro-bind /lib /lib      # (plus /lib64 if present on host)
  --ro-bind <base_prefix> <base_prefix>  # If active Python sys.base_prefix is outside /usr
  --ro-bind <venv_root> <venv_root>      # If active venv is outside <cwd> and /usr
  --bind <cwd> <cwd>       # Single read-write mount: the target workspace or worktree
  --ro-bind <cwd>/.venv <cwd>/.venv      # If active venv is inside <cwd>, bind RO AFTER --bind <cwd> so it is not shadowed
  --chdir <cwd>
  -- <argv...>
```

Notes on minimal binds & Python virtual environments:
- Never bind `$HOME`, `$CRSI_HOME`, `$CRSI_CONTROLLER_DIR`, `/etc/shadow`, or host `/tmp`.
- Only bind host paths that actually exist (e.g., `/lib64` if present, `/etc/alternatives` or minimal `/etc/ld.so.cache` if required by dynamic linker — never full writable `/etc`).
- **Active Python venv handling:** When running inside a Python virtual environment, `sandbox_adapter.py` MUST also RO-bind `sys.base_prefix` (if outside `/usr`), prepend `<venv_root>/bin` to `PATH` (or invoke absolute interpreter paths), and apply any in-workspace `.venv` RO bind **after** `--bind <cwd> <cwd>` so the RW workspace mount does not shadow the RO venv protection.
- Do **not** pass `--share-net`.
- Pass explicit `--setenv` only for a strict allowlist (`PATH`, `CI`, `PYTHONDONTWRITEBYTECODE`, `HOME=/tmp`, `TMPDIR=/tmp`, `LANG=C.UTF-8`, plus any explicitly declared non-secret runtime vars).

### 7.2 Mandatory Fail-Closed Preflight Probe

Before running any evaluator under `--sandbox` on Linux, `sandbox_adapter.py` MUST run a deterministic preflight check:

1. **Binary & version check:** Locate `bwrap` via `shutil.which("bwrap")`. If missing -> fail closed (`sandbox_unavailable: bwrap binary not found on PATH`). Run `bwrap --version` and parse the semantic version: if `< 0.12.0`, emit a visible security warning (without hard-failing CI) citing `CVE-2026-87766` and recommending `bubblewrap >= 0.12.0` (`LGPL-2.1-or-later`).
2. **User-namespace & capability probe:** Execute a lightweight probe (short timeout, e.g., 5s):
   `bwrap --unshare-all --die-with-parent --tmpfs / --ro-bind /usr /usr --ro-bind /bin /bin -- /bin/true`
   (adjusting RO binds for merged-`/usr` vs. split-`/bin` hosts).
3. **Failure causes that MUST fail closed (never downgrade):**
   - `kernel.unprivileged_userns_clone=0`
   - Ubuntu/Debian AppArmor `kernel.apparmor_restrict_unprivileged_userns=1` blocking `bwrap`
   - Nested container / seccomp policy disallowing `CLONE_NEWUSER` or `mount()`
   - Nonzero exit code or timeout from the preflight probe
4. **Actionable diagnostic:** Surface the exact probe stderr and remediation hint (e.g., install `bubblewrap`, check user-namespace sysctl/AppArmor profile, or re-run explicitly with `--trusted-exec` if the operator intentionally accepts host-level execution).

---

## 8. Windows Honesty Specification

Windows is a first-class CI and local development platform for `crsi-kit`, so its security boundaries must be stated with complete honesty:

1. **What Win32 Job Objects DO enforce:**
   - **Process-tree termination:** Assigning the evaluator process to a Job Object configured with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` and invoking `TerminateJobObject` on timeout ensures child processes spawned by the evaluator are terminated together.
   - **Wall-clock timeout & hard output byte caps:** Enforced by the runner.
2. **What Win32 Job Objects DO NOT enforce:**
   - **No filesystem isolation:** The evaluator can read/write any path accessible to the current Windows user (including `%USERPROFILE%\.crsi` and sibling repositories).
   - **No network isolation:** The evaluator can open outbound/inbound sockets.
   - **No registry or credential isolation:** User-scoped environment variables and credential stores remain accessible unless explicitly scrubbed.
3. **Operational rules on Windows:**
   - Requesting `--sandbox` on Windows MUST **fail closed** with an explicit message explaining that Windows Job Objects do not provide filesystem/network isolation and no verified Windows OS sandbox backend is enabled in V1.
   - `host-argv` (unsandboxed) is allowed by default for `shell=False` commands with a mandatory visible `"NO FS/net isolation"` banner in CLI output, JSON status, and event logs.
   - `--trusted-exec` is explicitly required for any `shell=True` command (or when explicitly opting into unsandboxed execution in strict mode), also emitting the mandatory visible warning.
   - **Implementation hardening note for Phase 2.2/2.3:** Configure `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` via `SetInformationJobObject` on the Win32 Job Object and log/handle `AssignProcessToJobObject` failure explicitly rather than silently swallowing it.

---

## 9. Output Cap, Timeout, and Process-Tree Termination Contract

Applies uniformly across **all** platforms and execution modes (`host-argv`, `--sandbox`, `--trusted-exec`):

- **Hard output cap (deadlock-free drain):** Cap captured stdout and stderr independently (e.g., default `MAX_EVAL_OUTPUT_BYTES = 4 * 1024 * 1024` / 4 MiB per stream, configurable for tests) during streaming/reading so a malicious or runaway evaluator cannot OOM the runner or exhaust disk.
  - Once stdout or stderr reaches `MAX_EVAL_OUTPUT_BYTES`, the capture reader MUST **continue draining and discarding excess bytes** until EOF (rather than stopping reads on a live pipe) so the evaluator cannot block on a full OS pipe buffer and deadlock until timeout.
  - Record `stdout_truncated: bool` and `stderr_truncated: bool` in metadata/logs.
  - If truncation corrupts the JSON payload, strict `crsi.eval.v1` parsing naturally fails closed (Rejected).
- **Hard timeout:** Enforce `--timeout` (Tier 2, default 300s) and `--fast-timeout` (Tier 1, default 30s). On expiry, terminate the entire process tree (POSIX `SIGKILL` to process group + `bwrap --die-with-parent`; Windows `TerminateJobObject` + `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`), return exit code `124` and `failure_signatures=["evaluator_timeout"]`.

---

## 10. Handoff Contract for Phases 2.2–2.4

This threat model directly governs the next three sub-phases of Plan 2:

- **Phase 2.2 (`loop_cli.py` + `loop_runner.py`):**
  - Replace implicit `shell=True` with `host-argv` (unsandboxed, `shell=False`) execution by default.
  - Add `--trusted-exec` and `--sandbox` CLI flags (mutually exclusive) across `snapshot`, `evaluate`, `worktree start`, `worktree evaluate`, and `baseline`.
  - Enforce tighten-only `[tool.crsi]` config precedence (repo config can request `sandbox`, never `--trusted-exec` or `shell=True`).
  - Print visible execution-mode and `"NO FS/net isolation"` warnings in CLI output, JSON status, and event logs.
  - Enforce zero silent downgrade when `--sandbox` is requested without a verified backend.
- **Phase 2.3 (new `crsi_kit/sandbox_adapter.py`, <450 lines):**
  - Single-purpose module exposing preflight capability probing, Linux `bwrap` command builder, Windows Job Object lifecycle (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`), bounded stdout/stderr capture, and fail-closed error types.
  - Unit tests verifying fail-closed behavior when `bwrap` is absent, user namespaces are blocked, or `--sandbox` is requested on Windows/macOS.
- **Phase 2.4 (`tests/test_evaluator_execution_policy.py`):**
  - Adversarial tests in disposable temp fixtures only covering all 6 threats:
    1. Env-secret read (T1)
    2. Outside-workspace read/write (T2)
    3. Network egress attempt (T3)
    4. Child-process escape / orphan persistence (T4)
    5. Stdout flood (T5)
    6. Timeout + implicit shell-injection rejection (T6)
  - On Linux with `bwrap` + userns available, assert T1–T3 are actively blocked inside `--sandbox`; on Windows or hosts without `bwrap`, assert `--sandbox` fails closed while T4–T6 (process-tree cleanup, stdout cap, timeout, shell-injection rejection) are actively enforced and verified.

---

## 11. Human Ratification Checklist (`[HUMAN GATE]`)

Before advancing `docs/plans/ACTIVE_PLAN.json` to Phase `2.2`, human review confirms:

- [x] Trusted vs. untrusted input boundary (§3) and 6-threat catalog (§4) are complete and accurate.
- [x] Approved V1 backend choice (§6.1): Linux `bubblewrap` (`bwrap`) optional OS CLI + honest Windows `--trusted-exec` (Win32 Job Objects for process-tree/timeout only, `--sandbox` fails closed).
- [x] Zero silent downgrade rule (§5) and mandatory visible `--trusted-exec` warnings are approved.
- [x] Handoff contract for Phases `2.2`–`2.4` (§10) matches desired CLI UX and test scope.
